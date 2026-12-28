"""Direct tests for the owner-approved local GET publisher; never start a server."""

import json
import os
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import unified_local_runtime as runtime
import uvicorn

from backend.app import main as app_main
from backend.app.application.mcp_session import PublishedBank
from backend.app.core import config
from scripts import phase2_tunnel_host as host


@unittest.skipUnless(
    all(os.environ.get(key) for key in ("SHAHAB_T20_PROFILE", "SHAHAB_T20_APPROVAL", "SHAHAB_T20_BASE")),
    "requires the isolated T20 owner publication and candidate",
)
class PublicationT20(unittest.TestCase):
    def setUp(self):
        self.profile_path = Path(os.environ["SHAHAB_T20_PROFILE"]).resolve(strict=True)
        self.raw = self.profile_path.read_bytes()
        self.profile = runtime.parse(self.raw)
        self.original = Path(os.environ["SHAHAB_T20_APPROVAL"]).read_bytes()
        path = os.environ.get("SHAHAB_STABILITY_180_APPROVAL")
        self.approved = Path(path).read_bytes() if path else self.original
        self.digest = sha256(self.approved).hexdigest()
        self.assertEqual(self.digest, host._STABILITY_180_APPROVAL_SHA256 if path else host._T20_APPROVAL_SHA256)
        self.temp = tempfile.TemporaryDirectory(prefix="t20-publication-")
        self.addCleanup(self.temp.cleanup)
        self.private = Path(self.temp.name).resolve()
        self.file = self.private / "publication.json"
        self.file.write_bytes(self.approved)

    def publish(self, file, digest, raw=None, profile=None):
        return host._published_bank(
            runtime,
            self.raw if raw is None else raw,
            self.profile if profile is None else profile,
            self.private,
            file,
            digest,
        )

    def launch_capture(self, with_publication, expected_seconds=60):
        # Exercise main's actual argument parsing and policy/bank construction.
        # Only app construction and the server boundary are intercepted; no
        # listener, network request, or session is started.
        args = [
            str(host.__file__),
            "--local-owner-20q",
            "--without-state-backends",
            "--runtime-scripts",
            str(Path(runtime.__file__).parent),
            "--runtime-site-packages",
            str(Path(sys.prefix) / "Lib/site-packages"),
            "--runtime-base-site-packages",
            os.environ["SHAHAB_T20_BASE"],
            "--adviser-profile",
            str(self.profile_path),
            "--adviser-private",
            str(self.private),
        ]
        if with_publication:
            args += ["--adviser-publication", str(self.file), "--adviser-publication-sha256", self.digest]
        with (
            patch.object(sys, "argv", args),
            patch.object(sys, "path", list(sys.path)),
            patch.dict(os.environ, {}, clear=False),
            patch.object(config, "get_settings", return_value=SimpleNamespace(environment=config.AppEnvironment.LOCAL)),
            patch.object(app_main, "create_app", return_value=SimpleNamespace(dependency_overrides={})) as create,
            patch.object(uvicorn, "run") as run,
        ):
            self.assertEqual(host.main(), 0)
            run.assert_called_once()
            read = create.call_args.kwargs["adviser_read"]
        self.assertEqual(read.policy.mcp_binding, read.bank.binding())
        self.assertEqual(
            (read.bank.requests, read.bank.calls, read.bank.decoded_bytes, read.bank.seconds),
            (200, 200, 100000000, expected_seconds),
        )
        self.assertEqual(
            (
                read.policy.requests,
                read.policy.byte_limit,
                read.policy.cost_limit,
                read.policy.renewals,
                read.policy.ttl_ns,
            ),
            (200, 100000000, 200, 10, 180000000000 if expected_seconds == 180 else 60000000000),
        )
        return read

    def test_01_approved_publication(self):
        doc = json.loads(self.approved)
        read = self.launch_capture(True, expected_seconds=doc["limits"]["seconds"])
        self.assertEqual(read.bank.catalog_scopes, tuple(doc["catalog_scopes"]))
        self.assertEqual(read.bank.selected_scopes, tuple(doc["selected_scopes"]))
        self.assertEqual(read.bank.artifact, doc["artifact"])
        self.assertEqual(read.bank.code, doc["code"])
        self.assertEqual(read.bank.profile_digest, doc["profile_digest"])
        print("APPROVED_BINDING", read.bank.binding(), "scopes", 3, 1, flush=True)

    def test_10_owner_approved_stability_180(self):
        path = os.environ.get("SHAHAB_STABILITY_180_APPROVAL")
        if not path:
            self.skipTest("requires isolated owner-approved 180-second publication")
        baseline = json.loads(self.original)
        raw = Path(path).read_bytes()
        doc = json.loads(raw)
        baseline["limits"]["seconds"] = 180
        baseline["limits"]["generation_seconds"] = 180
        baseline["approval_ref"] = host._STABILITY_180_APPROVAL_REF
        baseline["backend_app_sha256"] = host._backend_app_digest()
        self.assertEqual(doc, baseline)
        self.digest = sha256(raw).hexdigest()
        self.assertEqual(self.digest, host._STABILITY_180_APPROVAL_SHA256)
        self.file.write_bytes(raw)
        read = self.launch_capture(True, expected_seconds=180)
        self.assertEqual(read.bank.catalog_scopes, tuple(doc["catalog_scopes"]))
        self.assertEqual(read.bank.selected_scopes, tuple(doc["selected_scopes"]))
        # An arbitrary new ceiling cannot self-authorize by hashing a new file.
        doc["limits"]["seconds"] = 181
        altered = json.dumps(doc).encode()
        self.file.write_bytes(altered)
        with self.assertRaisesRegex(ValueError, "approved publication digest"):
            self.publish(self.file, sha256(altered).hexdigest())

    def test_11_session_180_admission_and_generation_bound(self):
        import asyncio
        from dataclasses import replace

        from backend.app.accounts.access import AccountAccess, MockOtpProvider
        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        if not os.environ.get("SHAHAB_STABILITY_180_APPROVAL"):
            self.skipTest("requires isolated owner-approved 180-second publication")
        read = self.launch_capture(True, expected_seconds=180)

        async def issue(bank, policy, allowed):
            # Real SessionV2._issue and Host validation. No worker tool or
            # external connection is made; use a private disposable directory.
            access = AccountAccess(MockOtpProvider())
            token = access.verify_code(access.request_code("local-owner", "127.0.0.1"), "123456")
            access.bind_account(token, policy.actor)
            session = SessionV2.from_backend(
                access, token, lambda _: policy, read.accepted, bank, runtime, self.private, lambda _: None
            )
            with tempfile.TemporaryDirectory(dir=self.private) as path:
                session.scope.claim()
                session.owner = asyncio.current_task()
                session._started_ns = session.scope.clock()
                try:
                    if not allowed:
                        with self.assertRaises(Denied):
                            session._issue(Path(path).resolve())
                        self.assertFalse((Path(path) / "dispatch.started").exists())
                    else:
                        authority, _ = session._issue(Path(path).resolve())
                        session.host = authority
                        self.assertGreater(authority.p["seconds"], 120)
                        self.assertLessEqual(authority.p["seconds"], 180)
                        self.assertGreater(session.operation_remaining(), 120)
                        self.assertLessEqual(session.operation_remaining(), 180)
                finally:
                    session.scope.close()

        # 60-second baseline is exercised separately by the existing suite.
        async def verify_stability():
            await issue(read.bank, read.policy, True)
            too_long = replace(read.bank, seconds=181)
            await issue(too_long, replace(read.policy, mcp_binding=too_long.binding()), False)
            await issue(read.bank, replace(read.policy, plan="other-plan"), False)
            await issue(read.bank, replace(read.policy, ttl_ns=181_000_000_000), False)
            await issue(read.bank, replace(read.policy, ttl_ns=60_000_000_000), False)

        asyncio.run(verify_stability())

    def test_02_legacy_no_implicit_scope(self):
        read = self.launch_capture(False)
        self.assertEqual(read.bank.catalog_scopes, ())
        self.assertEqual(read.bank.selected_scopes, ())
        prior = PublishedBank(
            profile=self.raw,
            profile_digest=read.bank.profile_digest,
            artifact=read.bank.artifact,
            code=read.bank.code,
            requests=200,
            decoded_bytes=100000000,
            seconds=60,
            calls=200,
        )
        self.assertEqual(read.bank.binding(), prior.binding())
        print("LEGACY_BINDING", read.bank.binding(), "scopes", 0, 0, flush=True)

    def test_03_missing_approval(self):
        with self.assertRaisesRegex(ValueError, "approved publication digest"):
            self.publish(self.file, None)

    def test_04_file_digest_mismatch(self):
        self.file.write_bytes(self.approved + b" ")
        with self.assertRaisesRegex(ValueError, "publication digest mismatch"):
            self.publish(self.file, self.digest)

    def test_05_rehashed_broadened_scope(self):
        doc = json.loads(self.approved)
        doc["selected_scopes"][0]["path"] = "/fa/"
        altered = json.dumps(doc).encode()
        self.file.write_bytes(altered)
        with self.assertRaisesRegex(ValueError, "approved publication digest"):
            self.publish(self.file, sha256(altered).hexdigest())

    def test_06_rehashed_increased_limits(self):
        doc = json.loads(self.approved)
        doc["limits"]["requests"] += 1
        altered = json.dumps(doc).encode()
        self.file.write_bytes(altered)
        with self.assertRaisesRegex(ValueError, "approved publication digest"):
            self.publish(self.file, sha256(altered).hexdigest())

    def test_07_mismatched_bank_profile(self):
        changed = dict(self.profile, bank_id="other")
        with self.assertRaisesRegex(ValueError, "publication identity"):
            self.publish(self.file, self.digest, json.dumps(changed).encode(), changed)

    def test_08_mismatched_artifact(self):
        fake = self.private / "altered.whl"
        fake.write_bytes(b"not the approved wheel")
        with patch.object(runtime.get.runner.candidate, "WHEEL", fake):
            with self.assertRaisesRegex(ValueError, "publication identity"):
                self.publish(self.file, self.digest)

    def test_09_mismatched_code(self):
        changed = dict(runtime.code_pins())
        changed["test_host_authority.py"] = "0" * 64
        with patch.object(runtime, "code_pins", return_value=changed):
            with self.assertRaisesRegex(ValueError, "publication identity"):
                self.publish(self.file, self.digest)
