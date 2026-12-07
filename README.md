# hai

[![Follow on X](https://img.shields.io/twitter/follow/FrankBria18044?style=social)](https://x.com/FrankBria18044)

**A friendly shell assistant powered by LLMs**

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![PyPI version](https://img.shields.io/badge/pypi-v0.1.5-blue.svg)](https://pypi.org/project/hai-sh/)
[![Tests](https://img.shields.io/badge/tests-1147%20passing-brightgreen.svg)](https://github.com/frankbria/hai-sh)
[![Coverage](https://img.shields.io/badge/coverage-85%25-brightgreen.svg)](https://github.com/frankbria/hai-sh)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

`hai` (pronounce like "hi") is a thin, context-aware wrapper around bash that brings natural language command generation directly to your terminal. Stop context-switching to look up git commands, bash syntax, or flags—just ask hai.

## 🎯 Quick Start

```bash
# Install (pipx recommended)
pipx install hai-sh
hai-install-shell

# Check Ollama and the model (hai offers the download on first use)
hai-model status

# Use directly
hai "show me files modified in the last 24 hours"

# Or with keyboard shortcut - type your query then press Ctrl+X Ctrl+H
# (instead of Enter); an @hai prefix is optional and also needs the shortcut
find large files in home directory
# Press Ctrl+X Ctrl+H
```

**Example output (auto-execute with high confidence):**
```
$ find . -type f -mtime -1
./README.md
./src/app.py
./tests/test_app.py

[Explanation: I'll search for files modified in the last 24 hours using find.] (90%)
```

Commands with high confidence (≥85%) execute immediately. The explanation is shown collapsed after execution.

## ✨ Features

### Core Capabilities

- **🎯 Natural Language Interface**: Just describe what you want in plain English
- **💬 Dual Mode Operation**:
  - **Command Mode**: Generate and execute bash commands
  - **Question Mode**: Get answers to your terminal/bash questions without executing anything
- **⚡ Smart Auto-Execute**: High-confidence commands (≥85%) run immediately without confirmation
- **🔄 Dual-Layer Output**: See both the AI's reasoning and the actual command
- **🌍 Context-Aware**: Automatically includes current directory, git state, and environment
- **🔒 Privacy-First**: Supports local Ollama models—no API costs, data stays private
- **⌨️ Multiple Invocation Methods**:
  - Direct command: `hai "query"`
  - Keyboard shortcut: type a query, press `Ctrl+X Ctrl+H` (customizable); an
    optional `@hai` prefix works only with the shortcut
- **🎨 Smart Output Formatting**: ANSI colors with auto-detection for pipes and terminals

### LLM Provider Support

- **OpenAI**: GPT-4, GPT-4o, GPT-4o-mini, GPT-3.5-turbo
- **Anthropic**: Claude Opus 4.5, Claude Sonnet 4.5
- **Ollama**: Local models (default `gemma4:e2b`, or any other Ollama model) - **recommended for daily use**
- **Local Models**: Custom GGUF model support

### Shell Integration

- **Bash**: Keyboard shortcut (Ctrl+X Ctrl+H), with an optional @hai prefix
- **Zsh**: Full feature parity with bash
- **Auto-completion**: Future roadmap item

### Advanced Features

- **Confidence Scoring**: Visual indicators show AI confidence (0-100%)
- **Multi-step Commands**: Handles complex workflows with `&&` chaining
- **Environment Preservation**: Safe environment variable handling
- **Git Integration**: Context-aware git operations
- **Comprehensive Testing**: 1147 tests, 85% coverage

## 🚀 Status

**Current Version:** v0.1.5 (Published on PyPI)

hai follows an agile development approach with frequent version increments.

### What's New in v0.1.5 (2026-12-01)

- ✅ **Anthropic default moved to `claude-sonnet-5-5`**: `claude-sonnet-4-5` was retired on 2026-11-30, and hai warns if your config still names it
- ✅ **`hai-model` command** to list, download and switch tested local models; new configs default to `gemma4:e2b`
- ✅ **Memory that lasts for the terminal and the project**, signed, redacted and cleaned up
- ✅ **Safer command validation**: pipes and `&&` checked per command, and commands outside the allow-list always ask first

Upgrading from v0.1.4? Read the upgrade notes in [CHANGELOG.md](CHANGELOG.md).

### v0.1.4 (2026-02-16)

- ✅ **Gum TUI integration** for enhanced terminal UX (113 new tests)
- ✅ **Three-tier memory system** for enhanced context collection
- ✅ **OpenCode review workflow** integration
- ✅ **OpenAI compatibility fix** for None/empty API responses
- ✅ **httpx pinned** to <0.28 for provider stability
- ✅ 1147 tests passing (85% coverage)

### Previous Releases

**v0.1.3:**
- Shell alias interference fix
- Type hints and debug logging improvements
- Auto-execute and parallel context optimization

**v0.1.0 (Initial PyPI Release):**
- Published to PyPI - install with `pipx install hai-sh`
- Shell integration with Ctrl+X Ctrl+H keyboard shortcut
- Three LLM providers: OpenAI, Anthropic, Ollama
- Dual-layer output formatter with ANSI color support
- Complete documentation suite (INSTALL, CONFIGURATION, USAGE)

### Roadmap

- **v0.1** ✅ - Proof of Concept: Basic invocation, LLM providers, dual-layer output
- **v0.2** 🚧 - Enhanced Context: History, session context, hybrid memory model
- **v0.3** ✅ - Smart Execution: Confidence scoring, auto-execute vs. confirm
- **v0.4** 📋 - Permissions Framework: Granular control over command execution
- **v0.5** 📋 - Error Handling: Automatic retry with model upgrade for debugging
- **v1.0** 📋 - Production Ready: Polished, tested, documented, secure

See [ROADMAP.md](./ROADMAP.md) for complete development plan.

## 📦 Installation

### Prerequisites

- **Python**: 3.9 or higher
- **Shell**: Bash 4.0+ or Zsh 5.0+
- **LLM Provider**: OpenAI API key, Anthropic API key, or Ollama (local)

### Quick Install

```bash
# Install via pipx (recommended)
pipx install hai-sh
hai-install-shell  # Install shell integration

# Or via pip
pip install hai-sh

# Verify installation
hai --version
```

### Development Install

```bash
# Clone repository
git clone https://github.com/frankbria/hai-sh.git
cd hai-sh

# Using uv (recommended)
uv venv
source .venv/bin/activate
uv sync

# Run tests
pytest
```

The development lockfile (`uv.lock`) needs Python 3.9.2 or later; installing hai-sh itself still works on any Python 3.9.

### Shell Integration Setup

**For Bash:**
```bash
# Add to ~/.bashrc
source ~/.hai/bash_integration.sh
```

**For Zsh:**
```bash
# Add to ~/.zshrc
source ~/.hai/zsh_integration.sh
```

**Reload your shell:**
```bash
source ~/.bashrc  # or ~/.zshrc
```

**📖 Full installation guide:** [INSTALL.md](./INSTALL.md)

## 🔧 Configuration

### Quick Setup

On first run, hai creates `~/.hai/config.yaml`:

```yaml
# Default: Use free local Ollama
provider: "ollama"

providers:
  # OpenAI (requires API key)
  openai:
    # Set OPENAI_API_KEY environment variable
    model: "gpt-4o-mini"

  # Anthropic (requires API key)
  anthropic:
    # Set ANTHROPIC_API_KEY environment variable
    model: "claude-sonnet-5-5"

  # Ollama (free, local)
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"

context:
  include_history: true
  include_git_state: true
  include_env_vars: true

output:
  show_conversation: true
  use_colors: true

execution:
  auto_execute: true           # Auto-run high-confidence commands
  auto_execute_threshold: 85   # Minimum confidence for auto-execute (0-100)
  show_explanation: collapsed  # collapsed, expanded, or hidden
  require_confirmation: false  # Always require confirmation if true
```

### Setting Up Ollama (Recommended)

**Why Ollama?**
- ✅ Free (no API costs)
- ✅ Private (data stays local)
- ✅ Fast (no network latency)
- ✅ Offline capable

**Install Ollama:**
```bash
# Linux
curl -fsSL https://ollama.com/install.sh | sh

# macOS
brew install ollama

# Start server
ollama serve

# Download hai's default model (4.6 GB; shows size, free disk and licence first)
hai-model pull gemma4:e2b
```

If the model isn't installed, `hai` offers to download it the first time you
ask something (Enter means No). It never downloads without a yes, never prompts
from the Ctrl+X Ctrl+H binding or a pipe, and never installs Ollama for you.

### Managing Models

```bash
hai-model status          # Is Ollama running? Is the configured model installed?
hai-model list            # hai's tested models, and what you have installed
hai-model pull phi4-mini  # Download a model (asks first; --yes for scripts)
hai-model use phi4-mini   # Make it the default (edits ~/.hai/config.yaml, keeps a .bak)
hai --model phi4-mini "list files"   # Use a model for one question only
```

`hai-model list` shows the models hai has been tested with:

| model | role | download | task accuracy | median latency | licence |
|---|---|---|---|---|---|
| `gemma4:e2b` | default | 4.6 GB | 88% | 4.6 s | Apache 2.0 |
| `qwen2.5-coder:3b` | lighter | 1.9 GB | 91% | 4.8 s | Qwen Research (non-commercial) |
| `phi4-mini` | lighter | 2.5 GB | 83% | 7.2 s | MIT |
| `gemma4:e4b` | stronger | 6.6 GB | 91% | 7.5 s | Apache 2.0 |

The default is always licensed for commercial use. If you use hai at work, set
`models: {licence_policy: commercial}` and hai stops suggesting
`qwen2.5-coder:3b`. See [CONFIGURATION.md](./CONFIGURATION.md#models).

### Setting Up OpenAI

```bash
# Add to ~/.bashrc or ~/.zshrc
export OPENAI_API_KEY="sk-..."

# Update config
provider: "openai"
```

### Execution Behavior

Control how hai executes commands:

```yaml
execution:
  # Enable/disable auto-execution (default: true)
  auto_execute: true

  # Minimum confidence to auto-execute (default: 85)
  auto_execute_threshold: 85

  # How to show explanation: collapsed, expanded, hidden (default: collapsed)
  show_explanation: collapsed

  # Always require confirmation, overrides auto_execute (default: false)
  require_confirmation: false
```

Confidence alone doesn't auto-run a command. hai also needs every command in
it to be a pure reader (`ls`, `cat`, `wc`, `grep`, read-only `git`, …) and
every file it names to exist; otherwise it asks first. See
[CONFIGURATION.md](CONFIGURATION.md#when-hai-runs-a-command-without-asking).

**Example configurations:**

```yaml
# Conservative: Always ask before executing
execution:
  require_confirmation: true
```

```yaml
# Fast: Lower threshold, hide explanations
execution:
  auto_execute_threshold: 70
  show_explanation: hidden
```

```yaml
# Learning: Always show full explanations
execution:
  show_explanation: expanded
```

**📖 Full configuration guide:** [CONFIGURATION.md](./CONFIGURATION.md)

## 📖 Usage

### Invocation Methods

**1. Direct Command (Best for learning)**
```bash
hai "find large files"
hai "show git status"
hai "what's taking up disk space?"
```

**2. Keyboard Shortcut (Best for daily use)**
```bash
# 1. Type your query
show me uncommitted git changes

# 2. Press Ctrl+X Ctrl+H (instead of Enter)
# 3. hai processes and suggests command
```

You can start the line with `@hai` (`@hai list Python files modified
today`), but it's only an optional prefix for the shortcut: hai strips it
and does the same as without it. `@hai …` followed by Enter goes to the
shell as an ordinary command and fails (`@hai: command not found`).

### CLI Flags

```bash
# Force auto-execute (skip confirmation). A command outside hai's
# allow-list (mkdir, mv, rm, ...) still asks, with the reason shown.
hai -y "list all files"
hai --yes "show disk usage"

# Force confirmation (even for high-confidence)
hai --confirm "delete temp files"

# Just show suggestion without executing
hai --suggest-only "find large files"

# Use a different Ollama model for this question only
hai --model phi4-mini "find large files"

# Disable colors
hai --no-color "show status"

# Debug mode
hai --debug "complex query"
```

### Example Queries

**File Operations:**
```bash
hai "find files larger than 100MB"
hai "show files modified in the last 24 hours"
hai "find all TypeScript files that import React"
```

**Git Workflows:**
```bash
hai "show uncommitted changes"
hai "create branch feature/auth and switch to it"
hai "show me what changed in the last commit"
```

**System Information:**
```bash
hai "what's using the most disk space?"
hai "show CPU and memory usage"
hai "find processes using port 8080"
```

**Development Tasks:**
```bash
hai "install Python dependencies from requirements.txt"
hai "run pytest with coverage"
hai "build Docker image and tag as latest"
```

**Asking Questions (No Command Execution):**
```bash
hai "What's the difference between ls -la and ls -lah?"
hai "How does git rebase work?"
hai "When should I use grep vs awk vs sed?"
hai "Explain what the -R flag does in chmod"
hai "Why would I use git merge instead of git rebase?"
```

**📖 20+ examples and tutorials:** [USAGE.md](./USAGE.md)

## 🎯 Understanding Execution Modes

hai operates in two modes automatically based on confidence:

### Auto-Execute Mode (High Confidence ≥85%)

When hai is confident, commands run immediately:

```bash
$ hai "how many files in this directory"
```
```
$ ls | wc -l
42

[Explanation: I'll count the files in the current directory using ls and wc.] (92%)
```

The command executes first, then the explanation appears collapsed below.

### Confirmation Mode (Lower Confidence <85%)

When confidence is lower, or with `--confirm` flag, hai asks before executing:

```bash
$ hai --confirm "find large files"
```
```
I'll search for large files in your home directory and sort them by size.

Command: find ~ -type f -size +100M -exec du -h {} + | sort -rh | head -20
Confidence: 78%

Execute this command? [y/N/e(dit)]:
```

### Question Mode (Informational Questions)

When you ask a question, hai provides a direct answer without generating a command:

```bash
$ hai "What's the difference between rm -rf and rm -r?"
```

```
Both commands remove directories recursively (-r flag), but there's an
important difference in the -f flag:

- rm -r: Recursive removal, prompts for confirmation on write-protected files
- rm -rf: Recursive removal with -f (force), suppresses all prompts

⚠️ Use rm -rf with extreme caution! It will delete everything without asking.

Confidence: 98% [█████████·]
```

**Benefits:**
- **Speed**: High-confidence commands run immediately without interruption
- **Safety**: Lower-confidence commands require confirmation
- **Learning**: Collapsed explanations available when you need them
- **Control**: Use `-y` to always auto-execute, `--confirm` to always ask
- **Knowledge**: Get answers without execution (question mode)

## 🤝 Contributing

Contributions welcome! This project is in active development.

### Development Setup

```bash
git clone https://github.com/frankbria/hai-sh.git
cd hai-sh
uv venv && source .venv/bin/activate
uv sync
pytest
```

The development lockfile (`uv.lock`) needs Python 3.9.2 or later; installing hai-sh itself still works on any Python 3.9.

### Running Tests

```bash
# Run all tests (unit + Ollama integration if available)
pytest

# Run with coverage
pytest --cov=hai_sh --cov-report=html

# Run only unit tests (fast, no external dependencies)
pytest -m unit

# Run only integration tests
pytest -m integration
```

#### Provider-Specific Testing

```bash
# Test OpenAI provider (requires API key)
TEST_OPENAI=1 OPENAI_API_KEY=sk-... pytest -m "integration and openai"

# Test Anthropic provider (requires API key)
TEST_ANTHROPIC=1 ANTHROPIC_API_KEY=sk-ant-... pytest -m "integration and anthropic"

# Test Ollama provider (requires Ollama running locally)
pytest -m "integration and ollama"

# Test all providers simultaneously
TEST_OPENAI=1 TEST_ANTHROPIC=1 pytest -m integration
```

**📖 For detailed testing instructions, see [tests/TESTING.md](tests/TESTING.md)**

### Code Quality

```bash
# Format code
black hai_sh/ tests/

# Lint
ruff hai_sh/ tests/
```

### Current Test Status

- **Total Tests**: 1147 (all passing ✅)
- **Coverage**: 85%
- **Unit Tests**: 1073
- **Integration Tests**: 74 (provider-specific + cross-provider)
- **Providers Tested**: OpenAI, Anthropic, Ollama

## 🎯 Design Philosophy

1. **Seamless Integration** - Feel like a natural extension of bash
2. **Local-First** - Support local/Ollama models for cost-effective daily use
3. **Safety** - Clear permission boundaries, confidence-based execution
4. **Transparency** - Always show what's happening (thinking + doing)
5. **Agile Evolution** - Ship working increments frequently

## 📚 Documentation

- **[INSTALL.md](./INSTALL.md)** - Complete installation guide (792 lines)
  - Prerequisites and system requirements
  - pip and development installation
  - Shell integration (bash/zsh)
  - First-run configuration
  - Troubleshooting guide

- **[CONFIGURATION.md](./CONFIGURATION.md)** - Configuration reference (1272 lines)
  - All configuration options explained
  - Provider setup (OpenAI, Anthropic, Ollama)
  - Context and output settings
  - 7 example configurations
  - Security best practices

- **[USAGE.md](./USAGE.md)** - Usage guide and tutorial (1298 lines)
  - Getting started tutorial
  - 20+ example queries with output
  - Common workflows
  - Tips and best practices
  - Advanced usage patterns

- **[PRD.md](./PRD.md)** - Product requirements and vision
- **[ROADMAP.md](./ROADMAP.md)** - Development roadmap and milestones

## 🔒 Security & Privacy

### API Key Security

**✅ DO:**
- Store API keys in environment variables
- Use `chmod 600` on config files
- Add config files to `.gitignore`

**❌ DON'T:**
- Commit API keys to git
- Share config files with credentials
- Use API keys in public repositories

### Privacy-First Options

Use **Ollama** for complete privacy:
```yaml
provider: "ollama"  # All data stays on your machine
context:
  include_history: false    # Don't send command history
  include_env_vars: false   # Don't send environment
```

With OpenAI or Anthropic, shell history isn't sent unless you opt in with
`context.include_history_for_cloud: true`.

## 🧪 Testing

hai includes comprehensive test coverage:

### Test Categories

- **Unit Tests** (1073): Core functionality, edge cases, error handling
- **Integration Tests** (74): End-to-end workflows with realistic use cases
  - Provider-specific tests (OpenAI, Anthropic, Ollama)
  - Cross-provider scenarios
  - File operations, git workflows, system queries

### Test Infrastructure

- **Framework**: pytest with pytest-cov
- **Mocking**: MockLLMProvider for consistent testing
- **Coverage**: 85% code coverage
- **CI/CD**: Ready (workflows TBD)

## 🐛 Troubleshooting

### Common Issues

**Command not found:**
```bash
# Add to PATH
export PATH="$HOME/.local/bin:$PATH"
```

**Keyboard shortcut not working:**
```bash
# Check integration
_hai_test_integration

# Reload shell
source ~/.bashrc
```

**Ollama connection refused:**
```bash
# Start Ollama server
ollama serve

# Pull model
ollama pull gemma4:e2b
```

**📖 Full troubleshooting guide:** [INSTALL.md](./INSTALL.md#troubleshooting)

## 📝 License

This project is licensed under the **GNU Affero General Public License v3.0** - see [LICENSE](./LICENSE) for details.

## 🔗 Links

- **GitHub**: https://github.com/frankbria/hai-sh
- **Issues**: https://github.com/frankbria/hai-sh/issues
- **Discussions**: https://github.com/frankbria/hai-sh/discussions
- **PyPI**: https://pypi.org/project/hai-sh/

## 🙏 Inspiration & Credits

- Built with a similar agile approach to [parallel-cc](https://github.com/frankbria/parallel-cc)
- Inspired by the philosophy of making AI accessible and private
- Thanks to the open-source community for tools like Ollama, pytest, and pydantic

## 📊 Project Stats

- **Lines of Code**: ~10,000+
- **Tests**: 1147 (100% passing)
- **Coverage**: 85%
- **Documentation**: 3,362 lines (INSTALL, CONFIGURATION, USAGE)
- **Python Version**: 3.9+
- **License**: AGPL-3.0

---

**Status**: 🚧 Under Active Development | v0.1.5

Say "hai" to your new shell assistant! 👋

**Ready to get started?** → [INSTALL.md](./INSTALL.md)
