#!/usr/bin/env python3
"""Check an installed hai-sh: run with the Python of the venv it went into.

  /path/to/venv/bin/python -I scripts/check_installed.py 0.1.5rc1

-I keeps the checkout off sys.path, so this tests the installed copy, not the
source tree. It checks that the three commands start and report the expected
version, and that the data files a user needs (the model catalog, the shell
integration scripts) are inside the package. It needs no Ollama or API key.
"""

import subprocess
import sys
from importlib import resources
from pathlib import Path


def fail(msg):
    print(f"check_installed: {msg}", file=sys.stderr)
    sys.exit(1)


def main(argv):
    if len(argv) != 1:
        fail("usage: check_installed.py EXPECTED_VERSION")
    expected = argv[0]
    bindir = Path(sys.executable).parent

    import hai_sh

    if hai_sh.__version__ != expected:
        fail(f"hai_sh.__version__ is {hai_sh.__version__}, expected {expected}")
    if Path(hai_sh.__file__).resolve().parent == Path(__file__).resolve().parents[1] / "hai_sh":
        fail("imported hai_sh from the checkout, not the install (run with -I from another folder)")

    for command, prefix in (("hai", "hai version"), ("hai-model", "hai-model"), ("hai-install-shell", "hai-sh")):
        exe = bindir / command
        if not exe.exists():
            fail(f"{command} isn't installed in {bindir}")
        out = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60, check=False)
        got = (out.stdout or out.stderr).strip()
        if out.returncode != 0 or got != f"{prefix} {expected}":
            fail(f"{command} --version gave {got!r} (exit {out.returncode})")
        print(f"ok: {got}")

    from hai_sh.models import load_catalog

    catalog = load_catalog()
    print(f"ok: catalog has {len(catalog.models)} models, default {catalog.default.name}")

    integrations = resources.files("hai_sh") / "integrations"
    for name in ("bash_integration.sh", "zsh_integration.sh"):
        if not (integrations / name).is_file():
            fail(f"hai_sh/integrations/{name} is missing from the package")
    print("ok: shell integration scripts are packaged")


if __name__ == "__main__":
    main(sys.argv[1:])
