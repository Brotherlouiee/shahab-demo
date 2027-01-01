"""Private trusted Worker control for the existing ordinary browser Host ledger.

One verified UID/context/launch token, ordered metadata only. No headers, body,
cookies, browser storage, arbitrary commands, public RPC or provider activation.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import socket
import stat
import sys
import threading
from pathlib import Path
from typing import Any

from .ordinary_browser_gateway import ConnectAdmission, GatewayDenied, GatewaySession, _peer_uid, _read_frame
from .ordinary_browser_host_authority import ExistingHostConnectAuthority, _HttpGrant

_PROTOCOL = "shahab-ordinary-control-v1"
_SHA = re.compile(r"[a-f0-9]{64}\Z")


class HostBrowserControl:
    """The existing Host's verified context; independent native guard required."""

    def __init__(
        self,
        *,
        authority: ExistingHostConnectAuthority,
        gateway: GatewaySession,
        native_rules_sha256: str,
        chromium_sha256: str,
    ):
        if (
            type(authority) is not ExistingHostConnectAuthority
            or type(gateway) is not GatewaySession
            or authority._context != gateway.context_id
            or gateway._authority is not authority
            or gateway._authority_hash != authority._digest
            or gateway._transport_host != authority._origin
            or gateway._transport_public_ip != authority._ip
            or not isinstance(native_rules_sha256, str)
            or not _SHA.fullmatch(native_rules_sha256)
            or not isinstance(chromium_sha256, str)
            or not _SHA.fullmatch(chromium_sha256)
        ):
            raise GatewayDenied()
        # Recompute from the existing Host's verified signed scope, not a
        # worker claim or a separately minted rules file.
        try:
            from shahab_mcp_core.ordinary_browser_native_guard import compile_native_guard

            scope = authority._host.p["discovery_scope"]["ordinary_browser"]
            plan = compile_native_guard(scope, verified_scope_sha256=authority._digest)
            if plan.rules_sha256 != native_rules_sha256 or scope["worker"]["chromium_sha256"] != chromium_sha256:
                raise GatewayDenied()
        except (ImportError, KeyError, TypeError, ValueError):
            raise GatewayDenied("ordinary_browser_guard_unverified") from None
        self._authority = authority
        self._gateway = gateway
        self._native_rules_sha256 = native_rules_sha256
        self._chromium_sha256 = chromium_sha256
        self._secret = gateway.worker_launch_secret()
        self._lock = threading.RLock()
        self._next = 1
        self._closed = False
        self._ready = False
        self._active: dict[str, Any] = {}
        self._request_meta: dict[str, dict] = {}
        self._settled_documents: dict[str, dict] = {}
        self._projections: dict[str, dict] = {}
        self._seen: set[str] = set()
        self._leased: set[str] = set()
        # Only bounded, data-free audit metadata. The original ledger and
        # positive projection gate remain the sole authority.
        self._root_settlement: dict[str, object] | None = None
        self._root_settlement_count = 0
        self._last_root_request: str | None = None
        self._root_observation: str | None = None
        self._admission_denials: dict[str, int] = {
            "control_not_ready": 0,
            "malformed": 0,
            "effect_denied": 0,
            "outside_signed_scope": 0,
            "request_budget_exhausted": 0,
            "other_authority_denied": 0,
        }

    def __repr__(self):
        return "<ordinary-browser-control redacted>"

    def _record_admission_denial(self, args: object) -> None:
        """Diagnostic classification only, after the actual authority rejected an event."""
        from shahab_mcp_core.ordinary_browser_policy import ordinary_browser_allows_request

        if not self._ready:
            reason = "control_not_ready"
        elif (
            type(args) is not dict
            or set(args) != {"request_id", "url", "method", "resource_type", "has_post_data"}
            or not all(isinstance(args[k], str) for k in ("request_id", "url", "method", "resource_type"))
            or type(args["has_post_data"]) is not bool
        ):
            reason = "malformed"
        elif args["has_post_data"] or args["method"] not in {"GET", "OPTIONS"}:
            reason = "effect_denied"
        else:
            host = self._authority._host
            with host.lock:
                scope = host.p["discovery_scope"]["ordinary_browser"]
                if not ordinary_browser_allows_request(scope, args["url"], args["method"], args["resource_type"]):
                    reason = "outside_signed_scope"
                elif host.requests >= host.p["requests"]:
                    reason = "request_budget_exhausted"
                else:
                    reason = "other_authority_denied"
        self._admission_denials[reason] += 1

    def diagnostic_summary(self) -> dict[str, Any]:
        """Independent receipt metadata; never claims DOM/content success."""
        with self._lock:
            host = self._authority._host
            with host.lock:
                root = host.p["discovery_scope"]["ordinary_browser"]["initial_url"]
                root_sha = hashlib.sha256(root.encode("utf8")).hexdigest()
                return {
                    "root_document": dict(self._root_settlement) if self._root_settlement is not None else None,
                    "root_settlement_count": self._root_settlement_count,
                    "root_observation": self._root_observation,
                    "root_projection_confirmed": any(p["url_sha256"] == root_sha for p in self._projections.values()),
                    "request_budget_remaining": max(0, host.p["requests"] - host.requests),
                    "admission_denials": dict(self._admission_denials),
                }

    def dispatch(self, *, uid: int, frame: dict) -> dict:
        """Only actual kernel-observed UID supplied by the private socket."""
        with self._lock:
            if (
                type(frame) is not dict
                or set(frame) != {"protocol", "context_id", "secret", "sequence", "op", "args"}
                or frame.get("protocol") != _PROTOCOL
                or frame.get("context_id") != self._gateway.context_id
                or type(uid) is not int
                or uid != self._gateway.expected_uid
                or not isinstance(frame.get("secret"), str)
                or not hmac.compare_digest(frame["secret"], self._secret)
            ):
                raise GatewayDenied()
            if (
                self._closed
                or self._gateway.remaining() <= 0
                or type(frame["sequence"]) is not int
                or frame["sequence"] != self._next
                or type(frame["op"]) is not str
            ):
                self._closed = True
                raise GatewayDenied("ordinary_browser_control_unresolved")
            self._next += 1
            op, args = frame["op"], frame["args"]
            try:
                if type(args) is not dict:
                    raise GatewayDenied()
                result = self._operate(op, args)
            except GatewayDenied:
                if op == "admit":
                    try:
                        self._record_admission_denial(args)
                    except Exception:
                        # Diagnostics must never change the existing decision.
                        self._admission_denials["other_authority_denied"] += 1
                if op not in {"admit", "connect"}:
                    self._closed = True
                result = {"ok": False}
            except Exception:
                self._closed = True
                result = {"ok": False}
            return {"sequence": frame["sequence"], **result}

    def _operate(self, op, a):
        if op == "ready" and set(a) == {"scope_sha256", "rules_sha256", "chromium_sha256"}:
            if (
                self._ready
                or a["scope_sha256"] != self._authority._digest
                or a["rules_sha256"] != self._native_rules_sha256
                or a["chromium_sha256"] != self._chromium_sha256
            ):
                raise GatewayDenied("ordinary_browser_guard_unverified")
            # The trusted orchestrator supplies expected values from verified
            # signed policy/compiler and OCI. Worker reads actual native report.
            self._ready = True
            return {"ok": True}
        if not self._ready:
            raise GatewayDenied("ordinary_browser_guard_unverified")
        if op == "admit" and set(a) == {"request_id", "url", "method", "resource_type", "has_post_data"}:
            rid = a["request_id"]
            if not isinstance(rid, str) or not rid or rid in self._seen:
                raise GatewayDenied()
            self._seen.add(rid)
            # No worker-supplied navigation authorization. Future visible
            # intent must be installed by the trusted Host in its context.
            row = self._authority.admit_http(**a)
            if type(row) is not _HttpGrant:
                raise GatewayDenied()
            self._active[rid] = row
            self._request_meta[rid] = {
                "url_sha256": hashlib.sha256(a["url"].encode("utf8")).hexdigest(),
                "resource_type": a["resource_type"],
                "ceiling": row.ceiling,
            }
            return {"ok": True, "ceiling": row.ceiling}
        if op == "connect" and set(a) == {"host"}:
            auth = self._authority
            if a["host"] != auth._origin:
                raise GatewayDenied()
            rid = next((x for x in self._active if x not in self._leased), None)
            if rid is None:
                raise GatewayDenied()
            self._leased.add(rid)
            host = auth._host
            with host.lock:
                state = host.ordinary_browser_bindings[auth._owner]
                scope = host.p["discovery_scope"]["ordinary_browser"]
                ceiling = min(
                    scope["wire_budget"]["per_connection_bytes"],
                    scope["wire_budget"]["total_bytes"] - state["wire_used"] - state["wire_reserved"],
                )
                expiry = min(auth._expires, auth._clock() + host.remaining())
            lease = self._gateway.issue_lease(
                ConnectAdmission(auth._context, auth._digest, rid, auth._origin, auth._ip, expiry, ceiling)
            )
            return {
                "ok": True,
                "lease": {
                    "context_id": auth._context,
                    "lease_id": lease.lease_id,
                    "host": lease.host,
                    "pinned_public_ip": lease.pinned_public_ip,
                    "expires_at": lease.expires_at,
                },
            }
        if op == "record" and set(a) == {"request_id", "sequence", "count"}:
            row = self._active.get(a["request_id"])
            if row is None:
                raise GatewayDenied()
            self._authority.record_http_decoded(row, sequence=a["sequence"], count=a["count"])
            return {"ok": True}
        if op == "settle" and set(a) == {"request_id", "response_bytes", "outcome", "tls_secure", "cached", "status"}:
            row = self._active.get(a["request_id"])
            if (
                row is None
                or type(a["tls_secure"]) is not bool
                or type(a["cached"]) is not bool
                or type(a["status"]) is not int
            ):
                raise GatewayDenied()
            # No positive content merely because a native pinned CONNECT opened.
            if a["outcome"] in {"response", "redirect"} and (
                not a["tls_secure"] or a["cached"] or not 100 <= a["status"] <= 599
            ):
                raise GatewayDenied()
            if a["outcome"] == "redirect" and a["status"] not in {301, 302, 303, 307, 308}:
                raise GatewayDenied()
            self._authority.settle_http(row, response_bytes=a["response_bytes"], outcome=a["outcome"])
            self._active.pop(a["request_id"])
            meta = self._request_meta.pop(a["request_id"])
            root = self._authority._host.p["discovery_scope"]["ordinary_browser"]["initial_url"]
            if (
                meta["resource_type"] == "Document"
                and meta["url_sha256"] == hashlib.sha256(root.encode("utf8")).hexdigest()
            ):
                # Actual Host settlement has succeeded. Store only verified
                # accounting metadata from the trusted Worker; no source body.
                self._root_settlement = {
                    "outcome": a["outcome"],
                    "status": a["status"] if 100 <= a["status"] <= 599 else 0,
                    "tls_secure": a["tls_secure"],
                    "cached": a["cached"],
                    "decoded_bytes": a["response_bytes"],
                }
                self._root_settlement_count += 1
                self._last_root_request = a["request_id"]
                self._root_observation = None
            if (
                a["outcome"] == "response"
                and 200 <= a["status"] < 300
                and a["tls_secure"]
                and not a["cached"]
                and meta["resource_type"] == "Document"
            ):
                self._settled_documents[a["request_id"]] = dict(
                    meta, status=a["status"], response_bytes=a["response_bytes"]
                )
            return {"ok": True}
        if op == "noncontent" and set(a) == {"request_id", "kind"}:
            # Trusted Worker-visible observation, never an independent legal
            # claim. Cross-check the exact current settled native TLS root.
            rid, kind = a["request_id"], a["kind"]
            if (
                not isinstance(rid, str)
                or kind not in {"intermediary", "empty", "no_discovery_links", "interactive_blocked"}
                or rid != self._last_root_request
                or rid not in self._settled_documents
                or rid in self._projections
                or self._active
            ):
                raise GatewayDenied("ordinary_browser_projection_unverified")
            host = self._authority._host
            with host.lock:
                root = host.p["discovery_scope"]["ordinary_browser"]["initial_url"]
                observation_record = self._settled_documents[rid]
                if observation_record["url_sha256"] != hashlib.sha256(root.encode("utf8")).hexdigest():
                    raise GatewayDenied("ordinary_browser_projection_unverified")
                self._root_observation = kind
                remaining = max(0, host.p["requests"] - host.requests)
            # Remaining budget is an observation, not permission to dispatch.
            return {"ok": True, "remaining_requests": remaining}
        if op == "projection" and set(a) == {"request_id", "projection_sha256", "projection_bytes", "visible_links"}:
            rid = a["request_id"]
            record = self._settled_documents.get(rid)
            root = self._authority._host.p["discovery_scope"]["ordinary_browser"]["initial_url"]
            if (
                record is None
                or rid in self._projections
                or record["url_sha256"] != hashlib.sha256(root.encode("utf8")).hexdigest()
                or not isinstance(a["projection_sha256"], str)
                or not _SHA.fullmatch(a["projection_sha256"])
                or type(a["projection_bytes"]) is not int
                or not 0 < a["projection_bytes"] <= record["ceiling"]
                or type(a["visible_links"]) is not int
                or a["visible_links"] <= 0
            ):
                raise GatewayDenied("ordinary_browser_projection_unverified")
            self._projections[rid] = dict(
                record,
                projection_sha256=a["projection_sha256"],
                projection_bytes=a["projection_bytes"],
                visible_links=a["visible_links"],
            )
            return {"ok": True}
        raise GatewayDenied()

    def handle_socket(self, peer: socket.socket) -> None:
        dispatched = False
        with peer:
            try:
                if peer.family != socket.AF_UNIX:
                    raise GatewayDenied()
                peer.settimeout(max(0.001, self._gateway.remaining()))
                reply = self.dispatch(uid=_peer_uid(peer), frame=_read_frame(peer))
                dispatched = True
                peer.sendall(json.dumps(reply, separators=(",", ":")).encode() + b"\n")
            except (OSError, GatewayDenied):
                if dispatched:
                    with self._lock:
                        self._closed = True
                        self._authority._host.failure = (
                            self._authority._host.failure or "ordinary_browser_control_reply_unresolved"
                        )
                return

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._active:
                self._authority._host.failure = self._authority._host.failure or "ordinary_browser_control_unresolved"
                raise GatewayDenied("ordinary_browser_control_unresolved")


class UnixBrowserControlSocket:
    """Private sibling socket inside the same Host and read-only worker mount."""

    def __init__(self, path: Path, control: HostBrowserControl):
        if (
            not sys.platform.startswith("linux")
            or not hasattr(socket, "SO_PEERCRED")
            or type(control) is not HostBrowserControl
            or not isinstance(path, Path)
            or not path.is_absolute()
        ):
            raise GatewayDenied("ordinary_browser_control_unavailable")
        self._path = path
        self._control = control
        self._listener: socket.socket | None = None
        self._peer: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._inode: tuple[int, int] | None = None

    def start(self):
        with self._lock:
            parent = self._path.parent
            uid = self._control._gateway.expected_uid
            st = parent.stat()
            if (
                self._listener is not None
                or self._stop.is_set()
                or self._path.exists()
                or self._path.is_symlink()
                or parent.resolve() != parent
                or not parent.is_dir()
                or st.st_uid != uid
                or st.st_mode & 0o077
                or os.geteuid() != uid
            ):
                raise GatewayDenied("ordinary_browser_control_unavailable")
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                listener.bind(str(self._path))
                os.chmod(self._path, 0o600)
                entry = self._path.lstat()
                if not stat.S_ISSOCK(entry.st_mode) or entry.st_uid != uid:
                    raise GatewayDenied()
                self._inode = (entry.st_dev, entry.st_ino)
                listener.listen()
                listener.settimeout(0.2)
            except Exception:
                listener.close()
                raise GatewayDenied("ordinary_browser_control_unavailable") from None
            self._listener = listener
            self._thread = threading.Thread(target=self._serve, daemon=True)
            self._thread.start()

    def _serve(self):
        listener = self._listener
        if listener is None:
            return
        while not self._stop.is_set() and self._control._gateway.remaining() > 0:
            try:
                peer, _ = listener.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with self._lock:
                if self._stop.is_set():
                    peer.close()
                    break
                self._peer = peer
            try:
                self._control.handle_socket(peer)
            finally:
                with self._lock:
                    self._peer = None
        listener.close()

    def close(self):
        self._stop.set()
        with self._lock:
            for s in (self._peer, self._listener):
                if s is not None:
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    s.close()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=max(0.01, self._control._gateway.remaining()))
        if self._inode is not None:
            try:
                entry = self._path.lstat()
                if stat.S_ISSOCK(entry.st_mode) and (entry.st_dev, entry.st_ino) == self._inode:
                    self._path.unlink()
            except FileNotFoundError:
                pass
        if thread is not None and thread.is_alive():
            raise GatewayDenied("ordinary_browser_control_unresolved")
        self._control.close()
