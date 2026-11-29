# Releasing hai-sh

Releases go out through `.github/workflows/publish.yml`, started by hand.
No API token is stored anywhere: TestPyPI and PyPI each trust that one
workflow file through [trusted publishing](https://docs.pypi.org/trusted-publishers/).

## One-time setup (a project owner, signed in on each index)

### TestPyPI

1. Sign in at https://test.pypi.org with the account that owns `hai-sh` there.
2. Go to **Your projects** (https://test.pypi.org/manage/projects/), click
   **Manage** next to `hai-sh`, then **Publishing** in the sidebar.
3. Under **Add a new publisher**, pick the **GitHub** tab and enter:
   - **Owner:** `frankbria`
   - **Repository name:** `hai-sh`
   - **Workflow name:** `publish.yml`
   - **Environment name:** `testpypi`
4. Click **Add**.

### PyPI (only before the first release made with this workflow)

`hai-sh` already exists on PyPI (0.0.1 to 0.1.4, uploaded by hand), so it is
listed under **Your projects** there. Same steps at
https://pypi.org/manage/projects/, with **Environment name** `pypi`. (For a
project that doesn't exist yet, PyPI's **Publishing** page in your account
settings takes a "pending" publisher instead.) Then, in GitHub, lock the `pypi` environment down under
**Settings > Environments > pypi**:

1. **Deployment branches and tags:** pick **Selected branches and tags**,
   **Add deployment branch or tag rule**, enter `main`, **Add rule**. The
   workflow also refuses PyPI from other branches, but a branch can carry an
   edited copy of the workflow; only this setting stops that copy from getting
   a PyPI upload token.
2. **Required reviewers:** add yourself, so every PyPI upload waits for your
   click. **Save protection rules**.

GitHub creates the `pypi` and `testpypi` environments the first time the
workflow uses them. To set these rules before the first run, create `pypi`
under **Settings > Environments > New environment**.

## A test release on TestPyPI

1. On GitHub: **Actions > Publish > Run workflow**.
2. **Use workflow from:** `main` (or a branch to test).
   **Where to upload:** `testpypi`. **Version:** the next version with a
   pre-release suffix, for example `0.1.5rc1`. Each version can be uploaded
   only once, so a second try is `0.1.5rc2`.
3. **Run workflow.** The run builds, checks the package, runs the full test
   suite, uploads, then downloads the wheel back from TestPyPI, checks it is
   byte-for-byte the one it built, and installs and runs it on Linux and macOS
   with Python 3.9 and 3.13.

The repository is not changed: the version is set in the run's checkout only.

To try it yourself (hai-sh from TestPyPI, its dependencies from PyPI):

```bash
python3 -m venv /tmp/hai-rc && source /tmp/hai-rc/bin/activate
pip download --no-deps --index-url https://test.pypi.org/simple/ hai-sh==0.1.5rc1 -d /tmp/hai-rc-dl
pip install /tmp/hai-rc-dl/hai_sh-0.1.5rc1-py3-none-any.whl
hai --version && hai-model status
```

`--no-deps` matters: anyone can upload to TestPyPI, so only hai-sh itself
should come from there.

## A real release on PyPI

1. Open a PR that sets the version in **both** `pyproject.toml` and
   `hai_sh/__init__.py` (for example `0.1.5`), and renames CHANGELOG.md's
   `## Unreleased` to `## v0.1.5 (YYYY-MM-DD)`. Merge it.
2. **Actions > Publish > Run workflow**, from `main`, **Where to upload:**
   `pypi`, **Version:** empty.
   The run refuses if the two version lines differ, if CHANGELOG.md has no
   `## v0.1.5` section, or if it isn't started from `main`.
3. If the `pypi` environment has required reviewers, approve the run when it
   pauses at **Upload to PyPI**.
4. Tag the release on the merged commit:
   `git tag -a v0.1.5 -m "v0.1.5" && git push origin v0.1.5`,
   then create the GitHub release from that tag.

## If an upload stops halfway

Open the failed run and click **Re-run failed jobs**. That re-uses the files
the run already built. The index accepts the ones it already has as they are
(it takes a file again only if it is byte-for-byte the same) and the rest go
up. A brand-new run of the same version builds new files, so it stops before
uploading anything if the index already has some of that version; use the
next version number instead (for example `0.1.5rc2`, or `0.1.6` on PyPI).

Don't upload files for a version by hand (with `twine`) while a run for that
version is going. The index takes each file on its own, so a hand upload in
the middle of a run could leave one version with files from two builds.

## Checks before a real release

- A TestPyPI release candidate of the same code installed and ran (above).
- The Ctrl+X Ctrl+H binding tried by hand in bash and in zsh after
  `hai-install-shell`.
- A fresh install against a real Ollama: `hai-model status`, `hai-model pull`,
  `hai-model use`, and a first `hai` question with the model missing.
