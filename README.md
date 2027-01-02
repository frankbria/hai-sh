# hai

[![Follow on X](https://img.shields.io/twitter/follow/FrankBria18044?style=social)](https://x.com/FrankBria18044)

> A friendly shell assistant: describe what you want, and hai suggests the bash command, or runs it when that's safe.

[![Tests](https://github.com/frankbria/hai-sh/actions/workflows/tests.yml/badge.svg)](https://github.com/frankbria/hai-sh/actions/workflows/tests.yml)
[![PyPI version](https://img.shields.io/pypi/v/hai-sh.svg)](https://pypi.org/project/hai-sh/)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](./LICENSE)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

`hai` (say "hi") is a thin, context-aware wrapper around bash for people who live in
the terminal but don't remember every `find` flag or `git` incantation. Ask in plain
English; hai looks at where you are (directory, git state, recent commands) and
answers with a command, or with a plain answer if you asked a question. It runs on
a free local model through [Ollama](https://ollama.com) by default, so nothing leaves
your machine unless you choose a cloud provider.

hai is early software (v0.1.5, "Pre-Alpha" on PyPI) and changes often.

```text
$ hai-model list
Recommended (licence policy: any; measured on i7-7700HQ, 8 threads, 31 GiB RAM, CPU-only, Ollama 0.40.18):
  model             role      download  accuracy  median  licence
* gemma4:e2b        default   4.6 GB    88%       4.6 s   Apache 2.0
  qwen2.5-coder:3b  lighter   1.9 GB    91%       4.8 s   Qwen Research, non-commercial use only
  phi4-mini         lighter   2.5 GB    83%       7.2 s   MIT
  gemma4:e4b        stronger  6.6 GB    91%       7.5 s   Apache 2.0
```

<sub>A real run of hai-sh 0.1.5 from PyPI. The accuracy figures are hai's own eval
(93 cases), stored in <code>hai_sh/data/models.yaml</code>.</sub>

## Quick start

```bash
# Install (pipx recommended)
pipx install hai-sh
hai-install-shell        # copies the Ctrl+X Ctrl+H binding to ~/.hai/

# Check Ollama and the model (hai offers the download on first use)
hai-model status

# Ask
hai "how big is this folder"
```

What a run looks like. This example is illustrative: the command, output and
confidence depend on your model and your folder.

```text
$ du -sh .
128M	.

[Explanation: I'll show the total size of the current directory with du.] (92%)
```

This isn't a captured run. hai would run a command like that without asking because
three things hold at the default settings: confidence is at or above 85%, `du` only
reads, and every file it names exists. `du -sh .` and `ls | wc -l` pass all three.
`find` (it can run programs or delete), `mkdir`, `rm`, and any chain with such a command
in it are shown first and wait for your yes.

To use the keyboard shortcut, type your request on the command line and press
**Ctrl+X Ctrl+H** instead of Enter.

## Features

- **Plain-English commands.** Describe the task, get a bash command.
- **Question mode.** Ask "how does `git rebase` work?" and get an answer, with nothing run.
- **Safe auto-run.** A command runs without asking only if confidence clears the
  threshold (85% by default), every command in it only reads (`ls`, `cat`, `grep`,
  `du`, read-only `git`, …) and every file it names exists. Everything else asks first.
- **Command validation.** An allow-list, injection checks and a dangerous-command
  check. `|` and `&&` pass when every part passes on its own. A command with `;`,
  `||`, a redirect or `$(...)` fails: hai still shows it, with the reason, but always
  asks first, even with `--yes`. So does a command matching a dangerous pattern
  (`rm`, `dd if=`, `mkfs`, `chmod 777`, `kill -9`, `shutdown`, …).
- **Context-aware.** Sends the current directory, a file listing, git state, safe
  environment variables and recent shell history to the model. Variables that look
  like secrets are filtered out, and secrets in command output are redacted.
- **Memory.** Remembers this terminal's recent requests and the commands you use in
  each project.
- **Local first.** Ollama by default (`gemma4:e2b`). OpenAI and Anthropic are optional.
  With a cloud provider, shell history isn't sent unless you opt in.
- **Model manager.** `hai-model` lists tested models, downloads them (it shows size,
  free disk and licence and asks first) and switches the default.
- **Shell integration** for bash and zsh, with a configurable key binding.
- **Extras:** a TUI (`hai --app-mode`), a setup wizard (`hai --setup`), and a searchable
  history of past commands (`hai --history`). Install
  [gum](https://github.com/charmbracelet/gum) for nicer prompts; hai works without it.

### Providers

| Provider | Default model | Needs |
|---|---|---|
| Ollama (default) | `gemma4:e2b` | Ollama running locally |
| OpenAI | `gpt-4o-mini` | `OPENAI_API_KEY` |
| Anthropic | `claude-sonnet-5-5` | `ANTHROPIC_API_KEY` |

Other compatible models from the same provider can be set in the config or passed
with `--model`. hai's tested Ollama models are listed by `hai-model list`.

## Installation

### Requirements

- Python 3.9 or later
- Linux or macOS, with bash 4.0+ or zsh 5.0+
- An LLM: [Ollama](https://ollama.com) (local, free), or an OpenAI or Anthropic API key

### Install

```bash
pipx install hai-sh      # or: pip install hai-sh
hai-install-shell        # install the shell integration files to ~/.hai/
hai --version
```

Then add the line `hai-install-shell` prints to your shell's startup file:

```bash
# ~/.bashrc
source ~/.hai/bash_integration.sh

# ~/.zshrc
source ~/.hai/zsh_integration.sh
```

Open a new shell (or `source ~/.bashrc`). Run `_hai_test_integration` to check the
binding. To use a different key, set `HAI_KEY_BINDING` before the `source` line (see
[INSTALL.md](./INSTALL.md)).

After upgrading hai, run `hai-install-shell` again: pip doesn't update the copies in `~/.hai/`.

### Set up Ollama

```bash
# Linux
curl -fsSL https://ollama.com/install.sh | sh
# macOS
brew install ollama

ollama serve

# Download hai's default model (4.6 GB; shows size, free disk and licence first)
hai-model pull gemma4:e2b
```

If the model isn't installed, `hai` offers to download it the first time you ask
something (Enter means No). It never downloads without a yes, never prompts from the
Ctrl+X Ctrl+H binding or a pipe, and never installs Ollama for you.

### Manage models

```bash
hai-model status          # Is Ollama running? Is the configured model installed?
hai-model list            # hai's tested models, and what you have installed
hai-model pull phi4-mini  # Download a model (asks first; --yes for scripts)
hai-model use phi4-mini   # Make it the default (edits ~/.hai/config.yaml, keeps a .bak)
hai --model phi4-mini "list files"   # Use a model for one question only
```

The default model is always licensed for commercial use. If you use hai at work, set
`models: {licence_policy: commercial}` and hai stops suggesting `qwen2.5-coder:3b`.
See [CONFIGURATION.md](./CONFIGURATION.md#models).

### Full guide

[INSTALL.md](./INSTALL.md) covers every option and has a troubleshooting section.

## Usage

```bash
hai "find files larger than 100MB"
hai "show me what changed in the last commit"
hai "what's the difference between ls -la and ls -lah?"   # question mode
```

Or type the request at your prompt and press **Ctrl+X Ctrl+H**. You can start the
line with `@hai`, but it's only an optional prefix for the shortcut: `@hai …` followed
by Enter goes to the shell as an ordinary command and fails.

### When hai asks first

Below the threshold, with `--confirm`, or for any command that isn't a pure reader,
hai shows the explanation and the command and waits. Illustrative:

```text
$ hai --confirm "find files over 100MB in my home folder"

I'll search your home directory for files larger than 100 MB.

Command: find ~ -type f -size +100M
Confidence: 82%

find ~ -type f -size +100M

Execute this command? [y/N/e(dit)]:
```

`e` lets you edit the command before it runs. With [gum](https://github.com/charmbracelet/gum)
installed you get an Execute / Edit / Cancel menu instead.

### Question mode

When you ask a question, hai answers and runs nothing. Illustrative (the answer
depends on your model):

```text
$ hai "What's the difference between rm -rf and rm -r?"

Both remove directories recursively. -f (force) also suppresses prompts,
including for write-protected files, so rm -rf deletes without asking.

Confidence: 95%
```

### Command-line options

| Option | What it does |
|---|---|
| `-y`, `--yes` | Skip the confidence and read-only checks and run without asking. hai still asks first for a command outside the allow-list (with the reason) or one matching a dangerous pattern such as `rm`. |
| `--confirm` | Always ask before running. |
| `--suggest-only` | Suggest without running (prints JSON; used by the shell binding). Exits 2 when no model can answer; the JSON then says why and has an empty `command`. |
| `--model NAME` | Use this model for this question only. |
| `--provider NAME` | Use `openai`, `anthropic` or `ollama` for this question only. |
| `--config FILE` | Use another config file (default `~/.hai/config.yaml`). |
| `--setup` | Interactive setup wizard for provider and API keys. |
| `--history` | Search and re-run commands from hai's history. |
| `--app-mode` | Launch the interactive TUI. |
| `--no-color` | Plain output. `NO_COLOR` and `FORCE_COLOR` are honored too. |
| `--debug` | Debug output. |

More examples and workflows: [USAGE.md](./USAGE.md).

## Configuration

On first run, hai creates `~/.hai/config.yaml`. The main settings:

```yaml
provider: "ollama"            # ollama, openai or anthropic

providers:
  openai:
    model: "gpt-4o-mini"      # key from OPENAI_API_KEY
  anthropic:
    model: "claude-sonnet-5-5"  # key from ANTHROPIC_API_KEY
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"

models:
  licence_policy: "any"       # or "commercial"

context:
  include_history: true
  include_history_for_cloud: false  # send shell history to OpenAI/Anthropic too
  include_git_state: true
  include_env_vars: true

execution:                    # not in the generated file; these are the defaults
  auto_execute: true          # run qualifying commands without asking
  auto_execute_threshold: 85  # minimum confidence (0-100)
  show_explanation: collapsed # collapsed, expanded or hidden
  require_confirmation: false # true = always ask
```

The generated file also has memory, output and more context settings. To use another
config file, pass `--config FILE`. Every option is in
[CONFIGURATION.md](./CONFIGURATION.md), including
[when hai runs a command without asking](./CONFIGURATION.md#when-hai-runs-a-command-without-asking).

### Privacy

For maximum privacy, stay on Ollama and turn off what you don't want sent:

```yaml
provider: "ollama"
context:
  include_history: false
  include_env_vars: false
```

Keep API keys in environment variables rather than the config file. If you do put
them in the file, keep it at `chmod 600` and out of git.

## Troubleshooting

**`hai: command not found`.** pipx installs to `~/.local/bin`; add it to your PATH:
`export PATH="$HOME/.local/bin:$PATH"`.

**The shortcut does nothing.** Run `_hai_test_integration`, check the `source` line is
in your shell's startup file, and open a new shell. After an upgrade, run
`hai-install-shell` again.

**`Ollama: not reachable at http://localhost:11434`.** Start it with `ollama serve`,
then `hai-model status`.

**Anthropic requests fail after an upgrade.** `claude-sonnet-4-5` was retired on
2026-11-30. Set `providers.anthropic.model` to `claude-sonnet-5-5`.

More: [INSTALL.md](./INSTALL.md#troubleshooting).

## Roadmap

From [ROADMAP.md](./ROADMAP.md):

- **v0.1 Proof of concept:** done.
- **v0.2 Enhanced context and memory:** in progress.
- **Local model track** (tested models, `hai-model`): in progress.
- **Planned:** v0.3 smarter execution (basic confidence-based auto-run already ships),
  v0.4 a permissions framework, v0.5 error handling with retry, then v1.0.

Release notes are in [CHANGELOG.md](./CHANGELOG.md).

## Contributing

Contributions are welcome. To set up:

```bash
git clone https://github.com/frankbria/hai-sh.git
cd hai-sh
uv venv && source .venv/bin/activate
uv sync --extra dev
```

The development lockfile (`uv.lock`) needs Python 3.9.2 or later; installing hai-sh
itself still works on any Python 3.9.

### Tests

No test needs an API key or a running Ollama: those tests skip.

```bash
pytest                       # everything (with coverage)
pytest tests/unit            # unit tests only
pytest tests/integration     # integration tests only

# Live provider tests (opt-in; they call the real APIs)
TEST_OPENAI=1 OPENAI_API_KEY=sk-... pytest -m "integration and openai"
TEST_ANTHROPIC=1 ANTHROPIC_API_KEY=sk-ant-... pytest -m "integration and anthropic"
pytest -m "integration and ollama"   # needs Ollama running
```

CI runs the suite on Linux and macOS with Python 3.9 and 3.13, plus a job with the
newest dependency versions. See [tests/TESTING.md](tests/TESTING.md) for more.

### Code style

```bash
black hai_sh/ tests/
ruff check hai_sh/ tests/
```

Releases: [RELEASING.md](./RELEASING.md).

## Documentation

- [INSTALL.md](./INSTALL.md): installation, shell integration, troubleshooting
- [CONFIGURATION.md](./CONFIGURATION.md): every setting, provider setup, examples
- [USAGE.md](./USAGE.md): tutorial, example queries, workflows
- [CHANGELOG.md](./CHANGELOG.md): release notes and upgrade notes
- [PRD.md](./PRD.md) and [ROADMAP.md](./ROADMAP.md): vision and plan

## License

[GNU Affero General Public License v3.0](./LICENSE).

## Links

- PyPI: https://pypi.org/project/hai-sh/
- Issues: https://github.com/frankbria/hai-sh/issues
- Built with a similar approach to [parallel-cc](https://github.com/frankbria/parallel-cc).
