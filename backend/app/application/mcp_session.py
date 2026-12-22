"""R02 local MCP session v2. Backend-only composition, no remote grant inputs."""

import asyncio
import json
import os
import sys
import tempfile
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from backend.app.accounts.access import AccountAccess
from backend.app.accounts.public_read import Denied, PolicyReader, ReadScope, Route


@dataclass(frozen=True)
class PublishedBank:
    """Trusted deployment inputs from the published catalog, never from tool arguments."""

    profile: bytes
    profile_digest: str
    artifact: Mapping[str, str]
    code: Mapping[str, str]
    requests: int
    decoded_bytes: int
    seconds: int
    calls: int
    # One reviewed public read contract for a dedicated POST worker, if applicable.
    read_contract: bytes | None = None
    catalog: tuple[tuple[str, str], ...] = ()
    # Exact published seed for a multi-step public read (not a caller URL).
    seed: str | None = None

    def binding(self) -> str:
        data = dict(
            version=2,
            profile=self.profile_digest,
            artifact=dict(self.artifact),
            code=dict(self.code),
            limits=[self.requests, self.decoded_bytes, self.seconds, self.calls],
            contract=sha256(self.read_contract or b"").hexdigest(),
            catalog=self.catalog,
            seed=self.seed,
        )
        return sha256(encoded(data)).hexdigest()


@dataclass(frozen=True)
class ReceiptV2:
    session: UUID
    bank: str
    profile_digest: str
    calls: int
    requests: int
    decoded_bytes: int
    audit_digest: str
    settled: bool
    completed: bool


def require(condition: object) -> None:
    if not condition:
        raise Denied("mcp_session_denied")


def encoded(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


class SessionV2:
    """One R01 retrieval on the same host as the installed PR31 launcher.

    The caller supplies the trusted unified_local_runtime module, not a path or
    shell command. Only proposals matching the backend's exact catalog enter MCP.
    """

    version = 2

    def __init__(
        self,
        scope: ReadScope,
        accepted: Mapping[Route, int],
        bank: PublishedBank,
        runtime: Any,
        private: Path,
        audit: Callable[[ReceiptV2], None],
    ) -> None:
        self.scope = scope
        self.prices = dict(accepted)
        self.bank = bank
        self.runtime = runtime
        self.private = private
        self.audit = audit
        self.owner: asyncio.Task[Any] | None = None
        self.current: Route | None = None
        self.child: Any = None
        self.host: Any = None
        self.job: Any = None
        self.folder: Path | None = None
        self._temp: tempfile.TemporaryDirectory[str] | None = None
        self.identifier = uuid4()
        self.cancelled = threading.Event()
        self.calls = self.cost = self.sequence = 0
        self._generation_calls = 0
        self._total_requests = self._total_bytes = 0
        self._started_ns: int | None = None
        self.started = self.closed = False
        self.failed = False
        self._wire_limit = 0

    @classmethod
    def from_backend(
        cls,
        access: AccountAccess,
        token: str,
        current: PolicyReader,
        accepted: Mapping[Route, int],
        bank: PublishedBank,
        runtime: Any,
        private: Path,
        audit: Callable[[ReceiptV2], None],
    ) -> "SessionV2":
        """Construct only from the authenticated backend request and published R01 inputs."""
        scope = ReadScope(access, token, current)
        return cls(scope, accepted, bank, runtime, private, audit)

    def cancel(self) -> None:
        """Fence new calls and reserves. Keep accounting alive for in-flight traffic."""
        self.cancelled.set()

    def _check(self, route: Route) -> int:
        require(not self.cancelled.is_set() and not self.failed and not self.closed)
        require(self.owner is not None and not self.owner.cancelling() and not self.owner.done())
        policy, remaining = self.scope.check(route, starting=False)
        require(policy.mcp_binding == self.bank.binding())
        return remaining

    def _authorize(self, args: dict[str, Any]) -> None:
        route = self.current
        if route is None:
            raise Denied("inactive")
        remaining = self._check(route)
        require(args["bank_id"] == route.bank)
        if self.bank.read_contract is None:
            require(args["method"] == "GET")
            try:
                origin = urlsplit(route.destination)
                target = urlsplit(args["exact_url"])
                same_origin = (
                    origin.scheme == target.scheme == "https"
                    and origin.hostname is not None
                    and target.hostname == origin.hostname
                    and origin.port in (None, 443)
                    and target.port in (None, 443)
                    and target.username is None
                    and target.password is None
                    and not target.fragment
                )
            except (TypeError, ValueError):
                same_origin = False
            require(same_origin)
            matches = [
                candidate
                for candidate in self.prices
                if candidate.tool == route.tool
                and candidate.bank == route.bank
                and candidate.service == route.service
                and candidate.capability == route.capability
                and candidate.domain == route.domain
                and candidate.destination == route.destination
                and (not candidate.arguments or dict(candidate.arguments) == dict(route.arguments))
            ]
            require(len(matches) == 1)
            remaining = self._check(matches[0])
        else:
            rule = self.runtime.parse(self.bank.read_contract)
            require(rule["steps"][-1]["url"] == route.destination and args["operation"] == route.tool)
            require(any((s["method"], s["url"]) == (args["method"], args["exact_url"]) for s in rule["steps"]))
        require(0 < args["deadline_seconds"] <= remaining / 1e9)

    def _bind(self, base: type[Any]) -> type[Any]:
        # Called inside Host.serve's lock. Re-enter the backend event loop so
        # identity/policy readers are never called on the worker mailbox thread.
        loop = asyncio.get_running_loop()

        async def verify(args: dict[str, Any]) -> None:
            self._authorize(args)

        def handle(host: Any, owner: str, method: str, args: dict[str, Any]) -> Any:
            if method == "reserve":
                future = asyncio.run_coroutine_threadsafe(verify(args), loop)
                try:
                    future.result(timeout=min(2.0, host.remaining()))
                except Exception:
                    future.cancel()
                    self.cancel()
                    return False
                if self.cancelled.is_set():
                    return False
            # Always allow Host to account already-consumed bytes and settle.
            return base.handle(host, owner, method, args)

        return type("C02BoundHostV2", (base,), {"handle": handle})

    @staticmethod
    def _response_ceiling(profile_limit: int, ceiling: int) -> int:
        require(type(profile_limit) is int and min(profile_limit, ceiling) >= 1024)
        return min(profile_limit, ceiling)

    def _issue(self, folder: Path) -> tuple[Any, dict[Path, str]]:
        runtime, bank = self.runtime, self.bank
        get = runtime.get
        authority = get.authority
        pinned_code = runtime.code_pins()
        require(all(bank.code.get(name) == digest for name, digest in pinned_code.items()))
        require(all(Path(name).name == name for name in bank.code))
        require(sha256(bank.profile).hexdigest() == bank.profile_digest)
        get.runner.verify(**bank.artifact)
        profile = runtime.parse(bank.profile)
        require(isinstance(profile, dict) and self.prices)
        require(all(type(n) is int and n >= 0 for n in self.prices.values()))
        routes = list(self.prices)
        first = routes[0]
        policy, remaining = self.scope.check(first, starting=True)
        for route in routes:
            require(route.bank == first.bank == profile["bank_id"] and route.tool in get.STANDARD)
            require(len(route.arguments) == len(dict(route.arguments)))
            remaining = self._check(route)
        for limit in (bank.requests, bank.decoded_bytes, bank.seconds, bank.calls):
            require(type(limit) is int and limit > 0)
        require(bank.calls <= get.MAX_CALLS and bank.requests <= get.MAX_REQUESTS)
        require(bank.decoded_bytes <= get.MAX_BYTES and bank.seconds <= get.MAX_SECONDS)
        seconds = min(bank.seconds, remaining // 1_000_000_000, int(self._bank_remaining()))
        requests, ceiling = self._generation_limits(policy)
        require(min(seconds, requests, ceiling) > 0)
        session_id = self.scope.session
        if session_id is None:
            raise Denied("session_expired")
        self.identifier = session_id
        self._generation_calls = 0
        self._wire_limit = max(65536, ceiling)
        expires = (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()
        cfg = profile["runtime"]
        cfg["max_response_bytes"] = self._response_ceiling(cfg["max_response_bytes"], ceiling)
        cfg.update(cache_ttl_seconds=0, max_redirects=0, state_dir="state", evidence_dir="evidence")
        require(not cfg.get("replay_directory"))
        domains = profile["official_domains"]
        require(domains and all(not d.endswith((".test", ".invalid", ".localhost", ".example")) for d in domains))
        destinations = {r.destination for r in routes}
        parents = dict(bank.catalog)
        require(len(parents) == len(bank.catalog) and parents.keys() <= destinations)
        seeds = sorted(destinations - parents.keys())
        require(all(parent in seeds for parent in parents.values()))
        reads = []
        version = 1
        if bank.read_contract is not None:
            rule = runtime.parse(bank.read_contract)
            require(len(routes) == 1 and bank.calls == 1 and rule["operation"] == first.tool == "branches")
            require(rule["effect"] == "public_read_only" and rule["evidence"] != "synthetic-search-reviewed")
            require(get.runner.selection(rule) == dict(first.arguments))
            if not bank.seed:
                raise Denied("missing_seed")
            require(not parents and not rule.get("paging") and rule["pages"] == 1)
            seeds = [bank.seed]
            steps = rule["steps"]
            require(steps[-1]["url"] == first.destination and steps[-1]["method"] == "POST")
            require(all(step["method"] == "GET" for step in steps[:-1]))
            require(authority.expiry(rule["expires"]) >= datetime.fromisoformat(expires).timestamp())
            reads = [dict(rule, expires=expires)]
            version = 4 if "resources" in rule else 3
        else:
            require(not profile.get("read_contracts"))
        ref = f"c02-v2-{self.identifier.hex}"
        common = dict(
            run_id=self.identifier.hex,
            mission_id=ref,
            approval_ref=ref,
            module="public_get_session" if not reads else "public_read_contract",
            bank_sha256=authority.digest(get.runner.HERE if reads else get.HERE),
            mode="live",
            status="APPROVED",
        )
        plan = dict(
            **common,
            core_wheel={"sha256": bank.artifact["wheel"]},
            deadline_seconds=seconds,
            authorization_ref=ref,
            read_only_ref=reads[0]["evidence"] if reads else None,
        )
        if version == 4:
            plan["optional_lock_sha256"] = bank.code["requirements-post-optional-v2.lock"]
            if get.runner.legacy_lock(rule):
                plan["legacy_lock_sha256"] = bank.code["requirements-post-legacy.lock"]
        for name, value in (("bank.json", profile), ("plan.json", plan)):
            with (folder / name).open("xb") as stream:
                stream.write(encoded(value))
        doc = dict(
            **common,
            bank_id=first.bank,
            version=version,
            profile_sha256=authority.digest(folder / "bank.json"),
            plan_sha256=authority.digest(folder / "plan.json"),
            launcher_sha256=authority.digest(Path(authority.__file__)),
            core_sha256=bank.artifact["wheel"],
            units="dispatch/decoded_bytes/seconds",
            domains=domains,
            requests=requests,
            total_bytes=ceiling,
            response_bytes=cfg["max_response_bytes"],
            seconds=seconds,
            expires=expires,
            seeds=seeds,
            reads=reads,
            redirects=[],
            cache=[],
            replay=[],
        )
        if parents:
            doc["catalog_reads"] = [
                dict(
                    operation=authority.SEED,
                    method="GET",
                    url=url,
                    parent=parent,
                    parent_evidence="same_session",
                    ref=ref,
                    expires=expires,
                    max_bytes=cfg["max_response_bytes"],
                )
                for url, parent in parents.items()
            ]
        with (folder / "policy.json").open("xb") as stream:
            stream.write(encoded(doc))
        if reads:
            loaded, _, _ = get.runner.inputs(folder, doc, bank.artifact["wheel"])
        else:
            loaded = get.load_profile(folder / "bank.json")
            authority.validate(doc, plan, loaded.profile, folder / "plan.json", folder / "bank.json")
            with (folder / "get-session.json").open("xb") as stream:
                stream.write(encoded(dict(tools=sorted({r.tool for r in routes}), max_calls=bank.calls)))
        for relative in (loaded.profile.runtime.state_dir, loaded.profile.runtime.evidence_dir):
            target = loaded.resolve_project_path(relative)
            require(target.parent == folder and not target.exists())
        pinned_code = runtime.code_pins()
        require(all(bank.code.get(name) == digest for name, digest in pinned_code.items()))
        require(all(Path(name).name == name for name in bank.code))
        pinned = {p: authority.digest(p) for p in folder.iterdir()}
        pinned.update({get.HERE.parent / name: value for name, value in bank.code.items()})
        candidate = get.runner.candidate
        pinned.update({candidate.WHEEL: bank.artifact["wheel"], candidate.MANIFEST: bank.artifact["manifest"]})
        pinned[candidate.LOCK] = bank.artifact["lock"]
        require(all(authority.digest(k) == v for k, v in pinned.items()))
        self._check(first)
        get.runner.mark_dispatch(folder, pinned[folder / "policy.json"])
        pinned[folder / "dispatch.started"] = authority.digest(folder / "dispatch.started")
        host = self._bind(authority.Host)(doc, folder / "audit.jsonl", seconds, loaded=loaded)
        host.pins = pinned
        return host, pinned

    async def _rpc(self, method: str, params: dict[str, Any], *, notify: bool = False) -> dict[str, Any]:
        self.sequence += 1
        request: dict[str, Any] = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            request["id"] = self.sequence
        self.child.stdin.write(encoded(request) + b"\n")
        await self.child.stdin.drain()
        if notify:
            return {}
        raw = await self.child.stdout.readline()
        require(raw.endswith(b"\n"))
        reply = self.runtime.parse(raw)
        require(reply.get("jsonrpc") == "2.0" and "error" not in reply)
        require(type(reply.get("id")) is int and reply["id"] == self.sequence)
        result = reply.get("result")
        if not isinstance(result, dict):
            raise Denied("protocol")
        return result

    async def _start(self, folder: Path) -> None:
        self.host, pins = self._issue(folder)
        launcher = self.runtime.launcher
        mailbox = self.host.channel()
        gate = mailbox / "launcher-ready"
        self.job = launcher.containment_job()
        executable, env = launcher.worker_program()
        inputs = json.dumps({str(k): v for k, v in pins.items()})
        scripts = str(launcher.HERE.parent)
        if self.bank.read_contract is None:
            code = self.runtime.get.WORKER_ENTRY
            args = [scripts, str(folder), str(mailbox), inputs]
        else:
            code = launcher.runner.WORKER
            args = [scripts, str(mailbox), str(folder / "bank.json"), inputs, "approved", ""]
        self.child = await asyncio.create_subprocess_exec(
            executable,
            "-I",
            "-B",
            "-c",
            launcher.WORKER_BOOTSTRAP + code,
            str(os.getpid()),
            str(gate),
            str(Path(sys.prefix).resolve()),
            *args,
            cwd=folder,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=self._wire_limit,
        )
        child = self.child

        class Identity:
            pid = child.pid

            def poll(self) -> int | None:
                return child.returncode

        await asyncio.to_thread(launcher.release_worker, self.job, Identity(), gate, self.host.end)
        hello = await self._rpc(
            "initialize",
            dict(protocolVersion="2025-11-25", capabilities={}, clientInfo=dict(name="shahab-r02", version="2")),
        )
        require(hello.get("protocolVersion") == "2025-11-25" and "tools" in hello["capabilities"])
        await self._rpc("notifications/initialized", {}, notify=True)
        inventory = await self._rpc("tools/list", {})
        self.prefix = self.host.loaded.profile.tool_prefix + "_"
        names = [row["name"] for row in inventory["tools"]]
        require(len(names) == len(set(names)) and set(names) == {self.prefix + n for n in self.runtime.SPECS})
        require(not self.host.requests and not self.host.failure)

    def remaining(self) -> float:
        ttl = min(self._check(route) for route in self.prices) / 1e9
        return min(ttl, float(self.host.remaining()))

    def _generation_limits(self, policy: Any) -> tuple[int, int]:
        """Keep policy and published bank budgets cumulative across worker generations."""
        return (
            min(self.bank.requests - self._total_requests, policy.requests - self._total_requests),
            min(self.bank.decoded_bytes - self._total_bytes, policy.byte_limit - self._total_bytes),
        )

    def _bank_remaining(self) -> float:
        if self._started_ns is None:
            return float(self.bank.seconds)
        until = self._started_ns + self.bank.seconds * 1_000_000_000
        return max(0.0, (until - self.scope.clock()) / 1_000_000_000)

    def operation_remaining(self) -> float:
        """Bound the complete agent decision across policy-permitted generations."""
        policy, remaining = self.scope.check(next(iter(self.prices)), starting=False)
        hard_end = min(policy.consent_until, policy.authority_until)
        hard_remaining = (hard_end - self.scope.clock()) / 1_000_000_000
        current = min(remaining / 1_000_000_000, float(self.host.remaining()))
        additional = max(0, policy.renewals - max(0, self.scope.generation - 1))
        generation_window = min(self.bank.seconds, policy.ttl_ns / 1_000_000_000)
        return min(hard_remaining, self._bank_remaining(), current + additional * generation_window)

    async def _renew(self, route: Route) -> None:
        """Rotate an expired technical worker before dispatching the next chosen call."""
        require(self.current is None and not self.cancelled.is_set() and not self.failed and not self.closed)
        await self._settle(renewing=True)
        if self._temp is not None:
            self._temp.cleanup()
        self.child = self.host = self.job = None
        self.folder = None
        self._temp = tempfile.TemporaryDirectory(dir=self.private, prefix="r02-")
        self.folder = Path(self._temp.name)
        try:
            bank_remaining = self._bank_remaining()
            require(bank_remaining > 0)
            async with asyncio.timeout(bank_remaining):
                await self._start(self.folder)
            self._check(route)
        except BaseException:
            self.failed = True
            raise

    async def __aenter__(self) -> "SessionV2":
        require(not self.started and not self.closed and not self.cancelled.is_set())
        self.scope.claim()
        self.started = True
        self.owner = asyncio.current_task()
        try:
            require(self.private.is_absolute() and self.private.resolve(strict=True) == self.private)
            self._started_ns = self.scope.clock()
            self._temp = tempfile.TemporaryDirectory(dir=self.private, prefix="r02-")
            self.folder = Path(self._temp.name)
            async with asyncio.timeout(self.bank.seconds):
                await self._start(self.folder)
            self._check(next(iter(self.prices)))
            return self
        except BaseException:
            self.failed = True
            await self._finish()
            raise

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Accept only the agent's selection. Do not select or retry a tool."""
        require(self.owner is asyncio.current_task() and not self.closed and self.current is None)
        try:
            choices = [
                route
                for route in self.prices
                if self.prefix + route.tool == tool
                and (not route.arguments or dict(route.arguments) == arguments)
            ]
            require(choices and self.calls < self.bank.calls)
            require(len({(r.service, r.capability, r.domain, self.prices[r]) for r in choices}) == 1)
            route = choices[0]
            args = arguments
            try:
                policy, remaining = self.scope.check(route, starting=False)
            except Denied as error:
                if str(error) != "session_expired":
                    raise
                await self._renew(route)
                policy, remaining = self.scope.check(route, starting=False)
            require(self.cost + self.prices[route] <= policy.cost_limit)
            specs = getattr(self.runtime, "SPECS", None)
            spec = specs.get(route.tool) if isinstance(specs, dict) else None
            if spec is None:
                require(dict(route.arguments) == args)
            else:
                validator = getattr(self.runtime, "Draft202012Validator", None)
                require(validator is not None and validator(spec.json_schema()).is_valid(args))
            self.calls += 1
            self._generation_calls += 1
            self.cost += self.prices[route]
            self.current = route
            self._check(route)
            async with asyncio.timeout(min(self.host.remaining(), remaining / 1e9)):
                result = await self._rpc("tools/call", dict(name=tool, arguments=args))
            self._check(route)
            require(not self.host.failure and not self.host.active and not self.host.reserved)
            require(result.get("isError", False) is False)
            content = result.get("structuredContent")
            if not isinstance(content, dict):
                raise Denied("invalid_response")
            require(content.get("status") in ("ok", "partial", "not_found"))
            require(content.get("freshness") == "live" and content.get("sources"))
            for source in content["sources"]:
                require(source["freshness"] == "live" and source["tls_verification"] == "verified")
                require(200 <= source["status_code"] < 300)
            return dict(content)
        except BaseException:
            self.failed = True
            self.cancel()
            raise
        finally:
            self.current = None

    async def _close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            await self._settle()
            if not self.failed:
                for route in self.prices:
                    self.scope.check(route, starting=False)
                require(not self.cancelled.is_set() and self.owner is not None and not self.owner.cancelling())
        finally:
            self.scope.close()
            self.prices.clear()
            self.owner = None
            if self._temp is not None:
                self._temp.cleanup()

    async def _settle(self, *, renewing: bool = False) -> None:
        child, host = self.child, self.host
        try:
            if child is not None:
                child.stdin.close()
                try:
                    await asyncio.wait_for(child.wait(), 2)
                except TimeoutError:
                    self.failed = True
                    if child.returncode is None:
                        child.kill()
                    await child.wait()
        finally:
            try:
                if self.job is not None:
                    self.job.Close()
            finally:
                if host is not None:
                    await asyncio.to_thread(host.close)
                    settled = not (host.failure or host.active or host.reserved or host.flows)
                    self._total_requests += host.requests
                    self._total_bytes += host.used
                    completed = bool(
                        settled
                        and not self.failed
                        and not self.cancelled.is_set()
                        and child is not None
                        and child.returncode == 0
                        and host.requests
                        and all(self.runtime.get.authority.digest(k) == v for k, v in host.pins.items())
                    )
                    self.audit(
                        ReceiptV2(
                            self.identifier,
                            host.p["bank_id"],
                            self.bank.profile_digest,
                            self._generation_calls,
                            host.requests,
                            host.used,
                            self.runtime.get.authority.digest(host.audit),
                            settled,
                            completed,
                        )
                    )
                    if not (renewing and settled and not host.requests and not self.failed):
                        self.failed |= not completed
                    self.child = self.host = self.job = None

    async def _finish(self) -> None:
        cleanup = asyncio.create_task(self._close())
        cancelled = False
        while not cleanup.done():
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                self.cancel()
                cancelled = True
            except Exception:
                break
        if cancelled:
            if not cleanup.cancelled() and cleanup.exception() is not None:
                self.failed = True
            raise asyncio.CancelledError
        cleanup.result()

    async def __aexit__(self, *exc: object) -> None:
        self.failed |= exc[0] is not None
        try:
            await self._finish()
        except Exception:
            if exc[0] is not asyncio.CancelledError:
                raise
        if exc[0] is None and self.failed:
            raise Denied("incomplete")
