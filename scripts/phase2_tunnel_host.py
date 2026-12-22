"""Run the Phase 2 Backend and its request-scoped MCP tunnel in one process."""

from __future__ import annotations

import argparse
import importlib
import os
import site
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-scripts", required=True, type=Path)
    parser.add_argument("--runtime-site-packages", required=True, type=Path)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--without-state-backends", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8769, type=int)
    args = parser.parse_args()
    for path in (args.runtime_scripts, args.runtime_site_packages):
        if not path.is_absolute() or not path.is_dir() or path.is_symlink():
            parser.error("runtime paths must be trusted absolute directories")

    sys.path.insert(0, str(ROOT))
    # ``python -I`` intentionally skips site initialization. Add the trusted
    # runtime site directory through site so platform-specific ``.pth`` files
    # (notably pywin32's Windows DLL bootstrap) are applied before MCP imports.
    site.addsitedir(str(args.runtime_site_packages))
    sys.path.insert(0, str(args.runtime_site_packages))
    sys.path.insert(0, str(args.runtime_scripts))
    env_file = args.env_file or ROOT / ".env"
    if args.env_file and (not env_file.is_absolute() or not env_file.is_file() or env_file.is_symlink()):
        parser.error("env file must be a trusted absolute file")
    try:
        from dotenv import load_dotenv

        if env_file.is_file() and not env_file.is_symlink():
            load_dotenv(env_file, override=False)
    except ImportError:
        pass

    if args.without_state_backends:
        os.environ.pop("SHAHAB_DATABASE_URL", None)
        os.environ.pop("SHAHAB_REDIS_URL", None)

    runtime = importlib.import_module("unified_local_runtime")
    from backend.app.core.config import AppEnvironment, get_settings
    from backend.app.main import create_app

    settings = get_settings()
    if settings.environment not in (AppEnvironment.LOCAL, AppEnvironment.TEST):
        parser.error("the local Adviser tunnel is disabled outside local and test environments")
    if not 1024 <= args.port <= 65535:
        parser.error("invalid port")

    import uvicorn

    app = create_app(settings, adviser_runtime=runtime)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
