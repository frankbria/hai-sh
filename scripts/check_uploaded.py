#!/usr/bin/env python3
"""Check that an index serves exactly the files this run built.

  python scripts/check_uploaded.py https://pypi.org 0.1.5 dist/

The Publish workflow uploads with skip-existing, so a re-run after a partial
upload can finish the release. This check then makes sure every file in dist/
is on the index with the same sha256, so a skipped file can't hide a mismatch
(for example one left by an earlier run built from other code).

Retries for up to about five minutes while the index catches up.
"""

import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ATTEMPTS = 10
WAIT_S = 30


def index_files(base, version):
    url = f"{base.rstrip('/')}/pypi/hai-sh/{version}/json"
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.load(resp)
    return {f["filename"]: f["digests"]["sha256"] for f in data.get("urls", [])}


def compare(built, served):
    """Problems as text; empty when every built file is served unchanged."""
    problems = []
    for name, digest in sorted(built.items()):
        if name not in served:
            problems.append(f"{name} is not on the index")
        elif served[name] != digest:
            problems.append(f"{name} on the index has sha256 {served[name]}, built {digest}")
    return problems


def main(argv):
    if len(argv) != 3 or not argv[0].startswith("https://"):
        print("usage: check_uploaded.py https://INDEX VERSION DIST_DIR", file=sys.stderr)
        return 2
    base, version, dist = argv[0], argv[1], Path(argv[2])
    built = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.iterdir() if p.is_file()}
    if not built:
        print(f"check_uploaded: {dist} is empty", file=sys.stderr)
        return 1
    problems = ["not checked yet"]
    for attempt in range(1, ATTEMPTS + 1):
        try:
            problems = compare(built, index_files(base, version))
        except (urllib.error.URLError, ValueError, KeyError) as e:
            problems = [f"couldn't read the index: {e}"]
        if not problems:
            for name in sorted(built):
                print(f"ok: {name} {built[name]}")
            return 0
        # A different file that is already there won't change; stop at once.
        if any("has sha256" in p for p in problems):
            break
        if attempt < ATTEMPTS:
            print(f"try {attempt}: {problems[0]}; waiting {WAIT_S}s")
            time.sleep(WAIT_S)
    for p in problems:
        print(f"check_uploaded: {p}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
