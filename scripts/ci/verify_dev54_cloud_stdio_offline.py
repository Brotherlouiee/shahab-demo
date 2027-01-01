"""Regression: actual local stdio MCP SDK response, empty registry; no source authority."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_dev54_cloud_live import canonical, private_directory_for_run, unpack_result  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def verify_private_directory_binding():
    first = private_directory_for_run("53147857878")
    second = private_directory_for_run("53147857879")
    assert first.parent == Path(tempfile.gettempdir()).resolve()
    assert first != second and first.name == "shahab-dev54-53147857878"
    for invalid in ("", "../escape", "0", "01", "1/2"):
        try:
            private_directory_for_run(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid run identity accepted")


async def main():
    verify_private_directory_binding()
    core = Path(os.environ["SHAHAB_CI_CORE_ROOT"]).resolve()
    site = next(Path(sys.prefix, "lib").glob("python*/site-packages"))
    with tempfile.TemporaryDirectory(prefix="shahab-empty-stdio-") as folder:
        # An ephemeral test fixture key authorizes NOTHING: zero banks and scopes.
        key = Ed25519PrivateKey.generate()
        body = {
            "version": 1,
            "purpose": "shahab-local-owner-publications",
            "revision": 1,
            "banks": [],
            "discovery_scopes": [],
        }
        registry = Path(folder) / "roster.json"
        registry.write_bytes(canonical({"body": body, "signature": key.sign(canonical(body)).hex()}))
        pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        env = {
            k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "LD_LIBRARY_PATH") if k in os.environ
        }
        env["SHAHAB_ENVIRONMENT"] = "local"
        params = StdioServerParameters(
            command=sys.executable,
            cwd=str(ROOT),
            env=env,
            args=[
                "-I",
                "-B",
                str(ROOT / "scripts/phase2_tunnel_host.py"),
                "--runtime-scripts",
                str(core / "scripts"),
                "--runtime-site-packages",
                str(site),
                "--without-state-backends",
                "--local-owner-20q",
                "--adviser-registry",
                str(registry),
                "--adviser-registry-owner-key",
                pub,
                "--host",
                "127.0.0.1",
                "--port",
                "18770",
            ],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                routes = unpack_result(await session.call_tool("list_routes", {}))
                assert routes["mode"] == "BACKEND_V2"
                assert not routes.get("available_banks") and not routes.get("available_discovery_scopes")
                assert routes["get_sessions"] == [] and routes["post_actions"] == []
                print("Actual MCP 2.3 stdio decoder PASS: empty signed fixture, zero source claims or requests.")


if __name__ == "__main__":
    asyncio.run(main())
