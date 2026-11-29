#!/usr/bin/env python3
"""Check what an index serves for a version against the files this run built.

  python scripts/check_uploaded.py --before https://pypi.org 0.1.5 dist/
  python scripts/check_uploaded.py https://pypi.org 0.1.5 dist/

PyPI and TestPyPI accept an upload of a file they already have only when it is
byte-for-byte the same (and then do nothing), and refuse a different file of
that name. So re-running the failed jobs of a run after a partial upload
finishes it, and the index itself keeps files from two builds apart.

--before runs ahead of the upload, to stop early with a plain reason. A
version the index doesn't have yet is fine, and so is a file that isn't there
yet. A file that is there must be the one in dist/, and the index may hold no
file for the version that this run didn't build.

Without --before it runs after the upload: every file in dist/ must be on the
index with the same sha256, and the index may hold no other file for the
version. It retries for up to about five minutes while the
index catches up.
"""

import hashlib
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ATTEMPTS = 10
WAIT_S = 30


def distributions(dist):
    """The wheels and sdists in dist/. The publish action writes a
    NAME.publish.attestation file beside each one, which the index's JSON
    doesn't list as a file, so those are left out."""
    return sorted(p for p in dist.iterdir() if p.is_file() and p.name.endswith((".whl", ".tar.gz")))


def index_files(base, version):
    url = f"{base.rstrip('/')}/pypi/hai-sh/{version}/json"
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.load(resp)
    return {f["filename"]: f["digests"]["sha256"] for f in data.get("urls", [])}


def served_before(base, version):
    """What the index already has for this version; {} if it has nothing yet."""
    try:
        return index_files(base, version)
    except urllib.error.HTTPError as e:
        # It holds the response body; don't leave that to the GC. On Python
        # 3.9 an HTTPError made without a body (fp=None) can't be closed.
        if getattr(e, "fp", None) is not None:
            e.close()
        if e.code == 404:
            return {}
        raise


def compare(built, served):
    """Problems as text; empty when every built file is served unchanged."""
    problems = []
    for name, digest in sorted(built.items()):
        if name not in served:
            problems.append(f"{name} is not on the index")
        elif served[name] != digest:
            problems.append(f"{name} on the index has sha256 {served[name]}, built {digest}")
    return problems


def extras(built, served):
    """Files the index has for this version that this run didn't build."""
    return [f"{name} is on the index but this run didn't build it" for name in sorted(set(served) - set(built))]


def check_before(base, version, built):
    try:
        served = served_before(base, version)
    except (OSError, http.client.HTTPException, ValueError, KeyError) as e:
        print(f"check_uploaded: couldn't read the index: {e}", file=sys.stderr)
        return 1
    already = {name: digest for name, digest in served.items() if name in built}
    problems = compare({n: built[n] for n in already}, already)
    problems += extras(built, served)
    if problems:
        for p in problems:
            print(f"check_uploaded: {p}", file=sys.stderr)
        print(
            "check_uploaded: this version already has different files on the index. "
            "Re-run the failed jobs of the run that uploaded them, or use a new version.",
            file=sys.stderr,
        )
        return 1
    for name in sorted(built):
        state = "already there, same file" if name in already else "not there yet"
        print(f"ok: {name} {state}")
    return 0


def main(argv):
    before = bool(argv) and argv[0] == "--before"
    if before:
        argv = argv[1:]
    if len(argv) != 3 or not argv[0].startswith("https://"):
        print("usage: check_uploaded.py [--before] https://INDEX VERSION DIST_DIR", file=sys.stderr)
        return 2
    base, version, dist = argv[0], argv[1], Path(argv[2])
    built = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in distributions(dist)}
    if not built:
        print(f"check_uploaded: {dist} has no .whl or .tar.gz files", file=sys.stderr)
        return 1
    if before:
        return check_before(base, version, built)
    problems = ["not checked yet"]
    for attempt in range(1, ATTEMPTS + 1):
        try:
            served = index_files(base, version)
            problems = compare(built, served) + extras(built, served)
        except (OSError, http.client.HTTPException, ValueError, KeyError) as e:
            problems = [f"couldn't read the index: {e}"]
        if not problems:
            for name in sorted(built):
                print(f"ok: {name} {built[name]}")
            return 0
        # A different or extra file that is already there won't go away.
        if any("has sha256" in p or "didn't build" in p for p in problems):
            break
        if attempt < ATTEMPTS:
            print(f"try {attempt}: {problems[0]}; waiting {WAIT_S}s")
            time.sleep(WAIT_S)
    for p in problems:
        print(f"check_uploaded: {p}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
