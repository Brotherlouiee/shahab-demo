"""Run unchanged Phase 1 gates; Phase 2 CI uses the pinned installed Core."""

import os
import subprocess
import sys
from pathlib import Path

TEST_BOOTSTRAP = """
import os, sys, unittest
from pathlib import Path
root = Path(os.environ["SHAHAB_CI_CORE_ROOT"])
sys.path[:0] = [str(Path.cwd()), *(str(root / name) for name in ("scripts", "tests_candidate", "tests"))]
loader = unittest.defaultTestLoader
suite = loader.loadTestsFromNames(sys.argv[1:]) if len(sys.argv) > 1 else loader.discover("backend/tests", "test_*.py")
result = unittest.TextTestRunner(verbosity=1).run(suite)
sys.exit(not result.wasSuccessful())
"""


def main() -> int:
    mode, *names = sys.argv[1:]
    core = os.environ.get("SHAHAB_CI_CORE_ROOT")
    python = os.environ.get("SHAHAB_CI_PYTHON")
    if bool(core) != bool(python):
        raise RuntimeError("Both CI Core source and isolated Python must be specified")
    if mode == "typecheck":
        args = ["-m", "mypy", "backend/app"]
        if core and python:
            # Every backend/app file remains an explicit mypy target. Imported
            # dependency types are followed, but diagnostic ownership stays with
            # their separate repositories rather than requiring Core rewrites.
            args += ["--follow-imports=silent", "--follow-untyped-imports"]
            env = dict(os.environ, MYPYPATH=str(Path(core) / "scripts"))
            return subprocess.call([python, *args], env=env)
    elif mode == "test":
        args = (
            ["-m", "unittest", *names]
            if names
            else ["-m", "unittest", "discover", "-s", "backend/tests", "-p", "test_*.py"]
        )
        if core and python:
            return subprocess.call([python, "-I", "-B", "-c", TEST_BOOTSTRAP, *names])
    else:
        raise ValueError(f"Unsupported gate: {mode}")
    return subprocess.call([sys.executable, *args])


if __name__ == "__main__":
    sys.exit(main())
