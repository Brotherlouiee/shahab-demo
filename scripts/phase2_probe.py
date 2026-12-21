"""Read-only local PR31 discovery with the installed SDK. No mission input."""

import asyncio
import json
import os
import sys
from hashlib import sha256
from pathlib import Path

SCRIPTS = (
    "unified_local_runtime.py",
    "local_mission_server.py",
    "public_get_session.py",
    "mission_catalog.py",
    "independent_mcp_launcher.py",
    "run_post_candidate.py",
    "test_host_authority.py",
    "post_candidate.py",
)
CODE = "f3ea22ba5fd2e20a086f0aff47c3826d0e03a046ab6d11c0b893a551238e31b9"
PINS = "171837a3c80650f767bd16166c8a4e1dd3ef2b49ce291a8e7b379bf92591411c"


async def probe():
    if not sys.flags.isolated or sys.prefix == sys.base_prefix or len(sys.argv) != 1:
        raise ValueError("isolated local probe only")
    core = Path(os.environ["SHAHAB_MCP_CORE_DIR"])
    if not core.is_absolute() or core.resolve(strict=True) != core:
        raise ValueError("trusted absolute path required")
    scripts = core / "scripts"
    pins = (core / "dist/public-content-dev15-pins.json").read_bytes()
    code = {name: sha256((scripts / name).read_bytes()).hexdigest() for name in SCRIPTS}
    if sha256(pins).hexdigest() != PINS or sha256(json.dumps(code, sort_keys=True).encode()).hexdigest() != CODE:
        raise ValueError("unexpected checkout")
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from backend.app.application.source_access import launcher_inventory

    sys.path.insert(0, str(scripts))
    import unified_local_runtime as runtime

    runtime.get.runner.verify(**json.loads(pins))
    if runtime.code_pins() != code:
        raise ValueError("runtime changed")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-I", "-B", str(runtime.HERE), "--discovery-only"],
        cwd=str(scripts),
        env=runtime.launcher.worker_environment(),
    )
    async with Client(params, read_timeout_seconds=15) as client:
        tools = [t.name for t in (await client.list_tools()).tools]
        expected = {"list_routes", "open_get", "close_get", "call_get", "call_post"}
        if set(tools) != expected or len(tools) != len(expected):
            raise ValueError("unexpected interface")
        data = launcher_inventory(await client.call_tool("list_routes", {}))
        if (
            data.get("mode") != "DISCOVERY_ONLY"
            or data.get("bank_dispatch_enabled") is not False
            or data.get("standard_tools") != sorted(runtime.SPECS)
            or data["get_sessions"]
            or data["post_actions"]
        ):
            raise ValueError("not isolated")
        print(f"discovery=ok launcher={len(tools)} core={len(runtime.SPECS)} bank=disabled")


if __name__ == "__main__":
    try:
        asyncio.run(asyncio.wait_for(probe(), 30))
    except Exception as exc:
        print(f"probe failed: {type(exc).__name__}", file=sys.stderr)
        raise SystemExit(1) from None
