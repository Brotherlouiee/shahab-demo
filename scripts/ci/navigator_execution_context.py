"""One development execution identity contract; this module grants no authority."""

from __future__ import annotations

import os
import pathlib
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4


@dataclass(frozen=True)
class ExecutionContext:
    mode: str
    run_id: str
    attempt: str

    @classmethod
    def local(cls, run_id: str) -> ExecutionContext:
        if not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{32}", run_id):
            raise ValueError("invalid local execution ID")
        if UUID(hex=run_id).version != 4:
            raise ValueError("local execution ID must be UUID4")
        return cls("local", run_id, "1")

    @classmethod
    def hosted(cls, environment: Mapping[str, str]) -> ExecutionContext:
        run_id = environment.get("GITHUB_RUN_ID", "")
        attempt = environment.get("GITHUB_RUN_ATTEMPT", "")
        if not isinstance(run_id, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", run_id) or attempt != "2":
            raise ValueError("invalid hosted run identity")
        return cls("github", run_id, attempt)

    @property
    def binding(self) -> str:
        return f"{self.mode}:{self.run_id}:{self.attempt}"

    @property
    def private(self) -> pathlib.Path:
        stem = f"shahab-dev54-{self.run_id}" if self.mode == "github" else f"shahab-navigator-local-{self.run_id}"
        return pathlib.Path(tempfile.gettempdir()).resolve(strict=True) / stem

    def verify_bundle(self, bundle: Mapping[str, Any]) -> None:
        # A local bundle has no historical cloud exception; retained cloud
        # schema is accepted only in the explicitly hosted execution mode.
        if str(bundle.get("run_id")) != self.run_id or str(bundle.get("run_attempt")) != self.attempt:
            raise ValueError("signed bundle execution identity mismatch")
        if bundle.get("execution_mode") != self.mode:
            raise ValueError("signed bundle execution mode mismatch")
        if bundle.get("exception_approval") is not None:
            raise ValueError("historical risk exception cannot be reused")

    def verify_signed_assessment(
        self, basis: str, *, backend_head: str, identity: str, evidence: str, worker_evidence: str
    ) -> None:
        if not isinstance(basis, str):
            raise ValueError("missing signed assessment")
        for value, length in ((backend_head, 40), (identity, 64), (evidence, 64), (worker_evidence, 64)):
            if not isinstance(value, str) or not re.fullmatch(rf"[a-f0-9]{{{length}}}", value):
                raise ValueError("invalid reviewed binding digest")
        tokens = basis.split()
        for name, value in (
            ("execution_id", self.binding),
            ("backend_head_sha", backend_head),
            ("host_identity_sha256", identity),
            ("host_security_evidence_sha256", evidence),
            ("worker_security_evidence_sha256", worker_evidence),
        ):
            matches = [t for t in tokens if t.startswith(name + "=")]
            if matches != [f"{name}={value}"]:
                raise ValueError("missing or ambiguous signed binding: " + name)


def new_local_run_id() -> str:
    return uuid4().hex


def verify_explicit_local_mode(environment: Mapping[str, str] | None = None) -> None:
    env = os.environ if environment is None else environment
    # Do not silently relabel a GitHub-hosted run as a locally qualified run.
    if any(env.get(k) for k in ("GITHUB_ACTIONS", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "RUNNER_ENVIRONMENT")):
        raise ValueError("hosted environment cannot select local execution")
