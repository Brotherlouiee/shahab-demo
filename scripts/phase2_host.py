"""Loopback-only foreground lifecycle for the existing Shahab ASGI application."""

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from http.client import HTTPConnection
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"


def check_runtime():
    if sys.version_info[:2] != (3, 12) or sys.prefix == sys.base_prefix or not sys.flags.isolated:
        raise RuntimeError("isolated Python 3.12 venv required")
    for line in (ROOT / "requirements/image-runtime.lock").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith((" ", "#")):
            name, expected = line.split()[0].split("==")
            if version(name) != expected:
                raise RuntimeError(f"pin mismatch: {name}")


def health(port):
    client = HTTPConnection(HOST, port, timeout=2)
    try:
        client.request("GET", "/api/v1/health/live")
        response = client.getresponse()
        return response.status == 200 and json.loads(response.read(256)) == {"status": "ok"}
    except (OSError, ValueError):
        return False
    finally:
        client.close()


async def serve(port, state, diagnostic):
    import uvicorn

    sys.path.insert(0, str(ROOT))
    os.environ["SHAHAB_PROFILE_MOCK_OTP_ENABLED"] = "false"
    os.environ["SHAHAB_DEBUG"] = "false"
    if diagnostic:
        for key in list(os.environ):
            if key.upper().startswith("SHAHAB_"):
                del os.environ[key]
        os.environ["SHAHAB_PROFILE_MOCK_OTP_ENABLED"] = "false"
    elif not os.environ.get("SHAHAB_DATABASE_URL"):
        raise RuntimeError("database configuration unavailable")

    from backend.app.main import app

    settings = app.state.settings
    if settings.api_v1_prefix != "/api/v1" or settings.profile_mock_otp_enabled:
        raise RuntimeError("unsupported application settings")
    config = uvicorn.Config(
        app, host=HOST, port=port, proxy_headers=False, access_log=False, log_level="critical", lifespan="on"
    )
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    try:
        while not server.started:
            if serving.done():
                raise RuntimeError("startup failed")
            await asyncio.sleep(0.05)
        if not diagnostic:
            with app.state.database_engine.connect() as connection:
                if connection.exec_driver_sql("SELECT 1").scalar_one() != 1:
                    raise RuntimeError("database check failed")
        if not await asyncio.to_thread(health, port):
            raise RuntimeError("loopback check failed")
        (state / "ready").touch(exist_ok=False)
        print(f"loopback={HOST}:{port} database={'not-tested' if diagnostic else 'ok'} bank=not-tested", flush=True)
        while not serving.done() and not (state / "stop").exists():
            await asyncio.sleep(0.2)
    finally:
        server.should_exit = True
        await serving


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "health", "stop"))
    parser.add_argument("--port", type=int, default=8769)
    parser.add_argument("--diagnostic", action="store_true", help="No DB or OTP. Never qualifies as live acceptance.")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("invalid port")
    key = hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
    state = Path(sys.prefix) / f".phase2-{key}-{args.port}"
    if state.is_symlink() or state.is_junction():
        return 2
    if args.action == "stop":
        if not state.exists():
            return 0
        (state / "stop").touch()
        for _ in range(100):
            if not state.exists():
                return 0
            time.sleep(0.1)
        return 1
    if args.action == "health" or state.exists():
        if not (state / "ready").is_file() or not health(args.port):
            return 1
        mode = (state / "mode").read_text(encoding="ascii")
        print(f"health=ok mode={mode} bank=not-tested")
        return int(args.action == "start" and (mode == "diagnostic") != args.diagnostic)
    check_runtime()
    state.mkdir(mode=0o700)
    try:
        (state / "mode").write_text("diagnostic" if args.diagnostic else "database", encoding="ascii")
        asyncio.run(serve(args.port, state, args.diagnostic))
    finally:
        for name in ("ready", "mode", "stop"):
            (state / name).unlink(missing_ok=True)
        state.rmdir()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"startup/check failed: {type(exc).__name__}", file=sys.stderr)
        raise SystemExit(1) from None
