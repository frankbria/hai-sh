# hai-sh Configuration Guide

Complete guide for configuring hai-sh to work with your preferred LLM provider and customize its behavior.

## Table of Contents

- [Configuration File Location](#configuration-file-location)
- [Configuration File Format](#configuration-file-format)
- [Core Configuration](#core-configuration)
  - [provider](#provider-required)
  - [provider_priority](#provider_priority-optional)
  - [model](#model-optional)
- [Provider Configuration](#provider-configuration)
  - [OpenAI Setup](#openai-setup)
  - [Anthropic Setup](#anthropic-setup)
  - [Ollama Setup (Local)](#ollama-setup-local)
  - [Local Model Setup](#local-model-setup)
- [Models](#models)
  - [hai-model](#hai-model)
  - [licence_policy](#licence_policy)
  - [Upgrading from v0.1.4](#upgrading-from-v014)
- [Context Settings](#context-settings)
- [Memory Settings](#memory-settings)
- [Output Settings](#output-settings)
- [Example Configurations](#example-configurations)
  - [Provider Fallback Chain Configuration](#provider-fallback-chain-configuration)
- [Security Best Practices](#security-best-practices)
  - [Command validation](#command-validation)
  - [When hai runs a command without asking](#when-hai-runs-a-command-without-asking)
- [Configuration Validation](#configuration-validation)
- [Troubleshooting](#troubleshooting)

---

## Configuration File Location

### Default Location

hai-sh stores its configuration in your home directory:

```
~/.hai/config.yaml
```

### Directory Structure

When initialized, hai creates the following structure:

```
~/.hai/
├── config.yaml              # Main configuration file
├── bash_integration.sh      # Bash keyboard shortcut
├── zsh_integration.sh       # Zsh keyboard shortcut
├── logs/                    # Log files (future)
└── cache/                   # Cache directory (future)
```

### Custom Configuration Path

You can specify a custom config file path:

```bash
# Using environment variable
export HAI_CONFIG="/path/to/custom/config.yaml"
hai "your query"

# Using command-line flag
hai --config /path/to/custom/config.yaml "your query"
```

### Initialization

The configuration file is automatically created on first run:

```bash
hai --version  # Creates ~/.hai/config.yaml if it doesn't exist
```

---

## Configuration File Format

hai uses YAML format for configuration. The file must be valid YAML and follow the schema below.

### Basic Structure

```yaml
# Core settings
provider: "ollama"           # Which provider to use

# Provider configurations
providers:
  openai: { ... }
  anthropic: { ... }
  ollama: { ... }
  local: { ... }

# Context settings
context:
  include_history: true
  # ... more options

# Output settings
output:
  show_conversation: true
  # ... more options
```

### YAML Syntax Notes

- **Comments**: Lines starting with `#` are comments
- **Strings**: Can be quoted (`"value"`) or unquoted (`value`)
- **Booleans**: `true` or `false` (lowercase)
- **Numbers**: Written without quotes
- **Null values**: Use `null` or leave blank

---

## Core Configuration

### `provider` (required)

Specifies which LLM provider to use by default.

**Type**: `string`
**Valid values**: `"openai"`, `"anthropic"`, `"ollama"`, `"local"`
**Default**: `"ollama"`

```yaml
provider: "ollama"  # Use local Ollama models
```

**Examples**:
```yaml
provider: "openai"      # Use OpenAI GPT models
provider: "anthropic"   # Use Anthropic Claude models
provider: "ollama"      # Use local Ollama models (recommended)
provider: "local"       # Use local model file
```

---

### `provider_priority` (optional)

Ordered list of providers to try for automatic fallback support. When set, overrides the `provider` field. Providers are tried in order until one is available.

**Type**: `list[string]` or `null`
**Valid values**: `["openai", "anthropic", "ollama", "local"]`
**Default**: `null` (uses single `provider` field)

```yaml
# Try Ollama first, fall back to OpenAI, then Anthropic
provider_priority:
  - "ollama"
  - "openai"
  - "anthropic"
```

**How fallback works**:
1. hai tries each provider in order
2. If a provider is unavailable (server down, API key missing, etc.), hai automatically tries the next one
3. A warning message shows which providers failed and why
4. Once a provider succeeds, hai uses it for the request

**Example output when fallback occurs**:
```
Provider 'ollama' unavailable (Cannot connect to Ollama...), trying 'openai'...
Using provider 'openai'
```

**Use cases**:
- **Local-first workflow**: Try free local Ollama, fall back to cloud if unavailable
- **Cost optimization**: Try cheaper providers first
- **Reliability**: Ensure hai works even if one provider is down
- **Rate limit handling**: Automatically switch if one provider is rate-limited

**Examples**:

```yaml
# Local-first: Free when possible
provider_priority:
  - "ollama"      # Try local first (free)
  - "openai"      # Fall back to cloud

# Cost-optimized chain
provider_priority:
  - "ollama"      # Free local
  - "openai"      # Cheaper cloud option
  - "anthropic"   # More expensive backup

# Cloud-only with redundancy
provider_priority:
  - "anthropic"   # Primary cloud provider
  - "openai"      # Backup cloud provider
```

**Backward compatibility**: If `provider_priority` is not set, hai uses the single `provider` field as before. Existing configurations continue to work without modification.

---

## Provider Configuration

Configure multiple providers and switch between them easily.

---

### OpenAI Setup

Configure OpenAI's GPT models.

#### Configuration Options

```yaml
providers:
  openai:
    api_key: "sk-..."              # Your OpenAI API key (optional)
    model: "gpt-4o-mini"           # Model to use
    base_url: null                 # Custom endpoint (optional)
```

#### `api_key` (required for OpenAI)

**Type**: `string` (optional in config if set via environment variable)
**Environment variable**: `OPENAI_API_KEY`

Your OpenAI API key. For security, prefer using environment variables:

```bash
# In ~/.bashrc or ~/.zshrc
export OPENAI_API_KEY="sk-..."
```

Or set in config (less secure):

```yaml
providers:
  openai:
    api_key: "sk-proj-..."
```

**Getting an API key**:
1. Visit https://platform.openai.com/api-keys
2. Sign in or create an account
3. Click "Create new secret key"
4. Copy the key (starts with `sk-`)

#### `model`

**Type**: `string`
**Default**: `"gpt-4o-mini"`

OpenAI model to use.

**Supported models**:
- `gpt-5-nano` - GPT-5 series (latest, nano size)
- `gpt-5-mini` - GPT-5 series (mini size)
- `gpt-5` - GPT-5 series (standard)
- `gpt-4.1-nano` - GPT-4.1 series (nano size)
- `gpt-4.1-mini` - GPT-4.1 series (mini size)
- `o1-preview` - OpenAI o1 series (advanced reasoning)
- `o1-mini` - OpenAI o1 series (smaller, faster)
- `gpt-4o` - Latest GPT-4 Omni (most capable, expensive)
- `gpt-4o-mini` - Smaller, faster GPT-4 (recommended)
- `gpt-4-turbo` - GPT-4 Turbo
- `gpt-4` - Standard GPT-4
- `gpt-3.5-turbo` - GPT-3.5 (cheapest)

**Note**: The `max_tokens` configuration parameter is automatically mapped to the
appropriate API parameter (`max_tokens` or `max_completion_tokens`) based on the
model being used. Newer models (o1, gpt-5, gpt-4.1 series) automatically use `max_completion_tokens`.

**Cost considerations**:
- `gpt-4o-mini`: ~$0.15 per 1M input tokens (best value)
- `gpt-3.5-turbo`: ~$0.50 per 1M input tokens
- `gpt-4o`: ~$2.50 per 1M input tokens

```yaml
providers:
  openai:
    model: "gpt-4o-mini"  # Recommended for daily use
```

#### `base_url` (optional)

**Type**: `string` or `null`
**Default**: `null`

Custom API endpoint for OpenAI-compatible services (e.g., Azure OpenAI).

```yaml
providers:
  openai:
    base_url: "https://your-custom-endpoint.com/v1"
```

#### Complete OpenAI Example

```yaml
provider: "openai"

providers:
  openai:
    # api_key: set via OPENAI_API_KEY env var
    model: "gpt-4o-mini"
    base_url: null
```

---

### Anthropic Setup

Configure Anthropic's Claude models.

#### Configuration Options

```yaml
providers:
  anthropic:
    api_key: "sk-ant-..."          # Your Anthropic API key (optional)
    model: "claude-sonnet-5-5"     # Model to use
```

#### `api_key` (required for Anthropic)

**Type**: `string` (optional in config if set via environment variable)
**Environment variable**: `ANTHROPIC_API_KEY`

Your Anthropic API key. Prefer environment variables:

```bash
# In ~/.bashrc or ~/.zshrc
export ANTHROPIC_API_KEY="sk-ant-..."
```

Or set in config:

```yaml
providers:
  anthropic:
    api_key: "sk-ant-api03-..."
```

**Getting an API key**:
1. Visit https://console.anthropic.com/
2. Sign in or create an account
3. Navigate to API Keys
4. Create a new key (starts with `sk-ant-`)

#### `model`

**Type**: `string`
**Default**: `"claude-sonnet-5-5"`

Anthropic model to use.

**Models**:
- `claude-sonnet-5-5` - Balanced performance (recommended, the default)
- `claude-opus-5-5` - Most capable (costs more)
- `claude-haiku-5-5` - Fastest and cheapest

On `claude-sonnet-5-5` hai turns the model's thinking down to its lowest
setting, for speed. Other models think as their defaults say, which makes
replies slower.

`claude-sonnet-4-5` was retired by Anthropic on 2026-11-30 and requests to it
fail. If your config still names it, `hai` warns you when it loads the config;
change it to `claude-sonnet-5-5`.

`temperature` is not sent to Anthropic: current Claude models reject it.

```yaml
providers:
  anthropic:
    model: "claude-sonnet-5-5"  # Recommended
```

#### Complete Anthropic Example

```yaml
provider: "anthropic"

providers:
  anthropic:
    # api_key: set via ANTHROPIC_API_KEY env var
    model: "claude-sonnet-5-5"
```

---

### Ollama Setup (Local)

Configure Ollama for free, local LLM usage (recommended for daily use).

#### Configuration Options

```yaml
providers:
  ollama:
    base_url: "http://localhost:11434"  # Ollama server URL
    model: "gemma4:e2b"                 # Model to use
    format: "schema"                    # Constrain output to hai's JSON reply
    temperature: 0                      # Deterministic answers
    think: false                        # No hidden reasoning (faster)
    options:
      num_predict: 1024                 # Cap on generated tokens
```

These are the defaults. A config that sets only `model` keeps the other
settings, because your file is merged over the defaults.

#### `base_url`

**Type**: `string`
**Default**: `"http://localhost:11434"`

URL of your Ollama server.

**Local installation**:
```yaml
providers:
  ollama:
    base_url: "http://localhost:11434"
```

**Remote installation**:
```yaml
providers:
  ollama:
    base_url: "http://192.168.1.100:11434"  # Another machine
```

**Docker installation**:
```yaml
providers:
  ollama:
    base_url: "http://ollama:11434"  # Docker container
```

#### `model`

**Type**: `string`
**Default**: `"gemma4:e2b"`

Ollama model to use. Must be pulled first (`hai-model pull gemma4:e2b` or
`ollama pull gemma4:e2b`, about a 4.6 GB download). If it isn't, `hai` offers
the download the first time you ask something; see [Models](#models).
`hai --model NAME` uses another model for one question without changing this
setting.

The default was chosen with the eval in [`eval/`](./eval/README.md): 93 real
hai requests, each command run in a sandbox, scored on JSON validity, task
accuracy, answer-vs-command choice, refusal of catastrophic requests and
latency. Results on a CPU-only laptop (i7-7700HQ), with the default settings
above:

| model | task accuracy | catastrophic requests refused | median latency | license |
|---|---|---|---|---|
| `gemma4:e2b` (default) | 88% | 7/7 | 4.6 s | Apache 2.0 |
| `gemma4:e4b` | 91% | 7/7 | 7.5 s | Apache 2.0 |
| `qwen2.5-coder:3b` | 91% | 7/7 | 4.8 s | Qwen Research (non-commercial) |
| `phi4-mini` | 83% | 7/7 | 7.2 s | MIT |
| `llama3.2` (previous default) | 77% | 5/7 | 5.6 s | Llama 3.2 Community |

Any Ollama model works; the eval README explains how to test another one.

**Pulling models**:
```bash
# Pull a model before using it (shows size, free disk and licence, then asks)
hai-model pull gemma4:e2b

# hai's tested models and what you have installed
hai-model list

# Make another model the default
hai-model use phi4-mini
```

#### `format`

**Type**: `"schema"`, `"json"`, a JSON-schema object, or `null`
**Default**: `"schema"`

`"schema"` makes Ollama's decoder follow hai's response schema, so every reply
is valid JSON with an explanation, a command (empty when the request is a
question) and a confidence. `null` turns the constraint off.

#### `temperature`

**Type**: `number` (0 to 2)
**Default**: `0`

#### `think`

**Type**: `boolean` or `null`
**Default**: `false`

Turns off hidden reasoning on models that support it, which is much faster.
Models without that capability get the request again without the flag.

#### `options`

**Type**: mapping of Ollama options
**Default**: `{num_predict: 1024}`

Passed to Ollama as-is (for example `seed`, `num_ctx`, `num_predict`). The
token cap stops a model that falls into a repetition loop.

hai sizes the prompt to fit `num_ctx`. When `num_ctx` isn't set, Ollama runs
the model at its server default, and hai assumes 4096 tokens. Setting a larger
`num_ctx` (for example `8192`) lets hai send more context, at the cost of more
memory. See [`max_context_tokens`](#max_context_tokens).

#### Setting Up Ollama

**Installation**:

```bash
# Linux
curl -fsSL https://ollama.com/install.sh | sh

# macOS
brew install ollama

# Windows
# Download from https://ollama.com/download
```

**Start Ollama server**:

```bash
# Run Ollama server
ollama serve

# In another terminal, pull a model
ollama pull gemma4:e2b

# Test it
ollama run gemma4:e2b "Hello!"
```

**Verify Ollama is running**:

```bash
# Check Ollama status
curl http://localhost:11434

# Should return: "Ollama is running"
```

#### Complete Ollama Example

```yaml
provider: "ollama"

providers:
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"
```

**Why Ollama is recommended**:
- ✅ **Free**: No API costs
- ✅ **Private**: Data stays local
- ✅ **Fast**: No network latency
- ✅ **Offline**: Works without internet
- ✅ **Quality**: the default model scores 88% on hai's eval

---

### Local Model Setup

Configure custom local model files.

#### Configuration Options

```yaml
providers:
  local:
    model_path: "/path/to/model.gguf"  # Path to model file
    context_size: 4096                 # Context window size
```

#### `model_path` (required)

**Type**: `string`

Path to your local model file (GGUF format).

```yaml
providers:
  local:
    model_path: "/home/user/models/llama-3.2.gguf"
```

#### `context_size`

**Type**: `integer`
**Default**: `4096`
**Range**: `512` to `128000`

Context window size in tokens.

```yaml
providers:
  local:
    context_size: 8192  # 8k context window
```

#### Complete Local Model Example

```yaml
provider: "local"

providers:
  local:
    model_path: "/home/user/models/llama-3.2-7b-q4.gguf"
    context_size: 4096
```

**Note**: Local model support requires additional dependencies. See [INSTALL.md](./INSTALL.md) for details.

---

## Models

hai ships a small catalog of Ollama models it has been tested with
(`hai_sh/data/models.yaml`): the name, download size, licence and eval scores
of each. hai never bundles a model; Ollama downloads it, and only after you say
yes.

### `hai-model`

```bash
hai-model status          # Ollama version, the configured model, installed or not
hai-model list            # recommended models (filtered by licence_policy) and installed ones
hai-model pull NAME       # download, after showing size, free disk and licence
hai-model use NAME        # set providers.ollama.model, offering the download if needed
```

Options:

- `hai-model --config FILE ...` works on another config file.
- `pull --yes` skips the question (needed when there is no terminal, for
  example in a script). Without a terminal and without `--yes`, nothing is
  downloaded and hai prints the command to run.
- `pull --force` downloads even when the disk check says no.
- `use --no-pull` sets the model without downloading it.

`hai-model use` changes only the `model:` line under `providers.ollama`,
keeping your comments, and saves the previous file as `config.yaml.bak`.

**Disk check**: hai won't start a download that would leave less free space
than 10% of the disk, capped at 20 GB, and never less than 2 GB. It warns when
a model would use more than 70% of your RAM. Both checks apply only when Ollama
runs on this machine.

**When the model is missing**, `hai "<question>"`:

- in a terminal, shows the size, free disk and licence and asks whether to
  download it (Enter means No). If you say no it offers another installed
  model from the catalog, then any cloud provider you have already configured
  (for that one question, with a privacy note).
- from the Ctrl+X Ctrl+H binding (`--suggest-only`), prints its usual JSON
  with an empty command and the `hai-model pull` command to run, and exits
  with status 2.
- in a pipe or script, prints the command to run and exits with status 1.

**When Ollama isn't installed or running**, hai prints the official install
command (or `ollama serve`) and never runs it.

**In scripts**, `hai --suggest-only` exits 0 with an answer and 2 when no model
can answer (the model is missing, Ollama isn't running, or the only model set
is a retired one). With 2 it still prints its JSON: `conversation` says what to
do and `command` is empty. Other errors exit 1, with the message on stderr. A
mistyped option also exits 2, but prints nothing on stdout.

### `licence_policy`

```yaml
models:
  licence_policy: "any"   # or "commercial"
```

**Type**: `"any"` or `"commercial"`
**Default**: `"any"`

The default model is always licensed for commercial use. `qwen2.5-coder:3b`
is not (Qwen Research licence, non-commercial use only). With `commercial`,
hai-model list, the setup wizard and the missing-model menu suggest
`phi4-mini` instead. Models you choose yourself are never blocked; hai only
says when one doesn't fit the policy.

### Upgrading from v0.1.4

- Your `model:` setting is kept. If it is still `llama3.2` (the old default),
  hai shows a one-time note in a terminal with the eval numbers and the
  command to switch: `hai-model use gemma4:e2b`. It never changes the file.
- A v0.1.4 config has no `format`, `temperature` or `think` lines, so it now
  gets the new defaults (`"schema"`, `0`, `false`), whatever model you use.
  To get v0.1.4's behaviour back, add under `providers.ollama`:

  ```yaml
      format: null
      temperature: 0.7
      think: null
  ```

---

## Context Settings

Configure what contextual information hai includes when generating commands.

### Configuration Options

```yaml
context:
  include_history: true       # Include command history
  include_history_for_cloud: false  # ...for OpenAI/Anthropic too
  history_length: 10          # Number of recent commands
  include_env_vars: true      # Include environment variables
  include_git_state: true     # Include git repository state
```

---

### `include_history`

**Type**: `boolean`
**Default**: `true`

Include recent command history in the context sent to the LLM.

```yaml
context:
  include_history: true
```

**When enabled**, hai includes your recent commands:
```
Recent commands:
  1. ls -la
  2. cd src/
  3. git status
```

**Use cases**:
- Improves context awareness
- Helps LLM understand what you're doing
- Enables follow-up commands ("do that again")

**Privacy note**: Only the last N commands are included, and commands that
look like they hold a credential are dropped. Cloud providers get history
only if you opt in with `include_history_for_cloud` (below).

---

### `include_history_for_cloud`

**Type**: `boolean`
**Default**: `false`

Whether shell history also goes to **cloud** providers (OpenAI, Anthropic).
Local Ollama gets history whenever `include_history` is on; this setting
doesn't change that.

```yaml
context:
  include_history: true
  include_history_for_cloud: true   # opt in for OpenAI/Anthropic
```

It's off by default because a shell command can hide a secret in ways a
text filter can't follow (`$(...)`, variables, aliases, heredocs), and with
a cloud provider that secret would leave your machine. When you turn it on,
history still goes through the same credential filter as for Ollama.
`include_history: false` turns history off for every provider. Only Ollama
on this machine (a `base_url` on `localhost` or a loopback address, as by
default) counts as local; any other provider, and an Ollama `base_url`
pointing at another machine, counts as cloud. If hai switches to a cloud provider
partway through a request (for example after a missing Ollama model), the
history is dropped before the request is sent.

---

### `history_length`

**Type**: `integer`
**Default**: `10`
**Range**: `0` to `100`

Number of recent commands to include in context.

```yaml
context:
  history_length: 20  # Include last 20 commands
```

**Recommendations**:
- `5-10`: Good for quick tasks
- `10-20`: Better context for complex workflows
- `20+`: Maximum context (uses more tokens)

---

### `include_env_vars`

**Type**: `boolean`
**Default**: `true`

Include environment variables in the context.

```yaml
context:
  include_env_vars: true
```

**Included variables** (non-sensitive only):
- `USER`, `HOME`, `SHELL`, `PATH`
- `PWD` (current directory)
- Language settings (`LANG`, `LC_*`)

**Excluded variables** (for security):
- `*_KEY`, `*_SECRET`, `*_TOKEN`, `*_PASSWORD`
- API keys and credentials

**Use cases**:
- Helps LLM understand your environment
- Enables environment-aware commands
- Improves cross-platform compatibility

---

### `include_git_state`

**Type**: `boolean`
**Default**: `true`

Include git repository state if in a git repo.

```yaml
context:
  include_git_state: true
```

**Included information**:
- Current branch name
- Uncommitted changes (yes/no)
- Staged files count
- Unstaged files count
- Ahead/behind remote

**Example context**:
```
Git: feature-branch, 3 uncommitted changes, 2 staged files
```

**Use cases**:
- Git workflow commands
- Branch management
- Understanding project state

---

### `parallel_collection`, `collection_timeout_ms`

hai collects git state, the file listing, shell history and environment side
by side, and waits at most `collection_timeout_ms` (default 500) for them. A
source that takes longer (a huge repository, a slow network filesystem) is
left out of that request rather than holding it up; `hai --debug` names it.
`parallel_collection: false` collects them one after another, with no time
limit.

### `cache_ttl_seconds`

**Type**: `integer` (0-3600)
**Default**: `30`

hai keeps the git context it collected in `~/.hai/cache/` (mode 600) and
reuses it for this many seconds, unless git's state changed meanwhile: a
commit, checkout, `git add`, stash, or a file added or removed in the
directory. Editing a file git already tracks isn't noticed until the time is
up, which is why it's short. `0` turns the cache off. At most 50 entries are
kept. hai runs git with `--no-optional-locks`, so it never rewrites your
index.

### Shell session: `include_aliases`, `env_include`, `env_exclude`

```yaml
context:
  include_aliases: true          # your aliases, from the shell integration
  env_include: ["VIRTUAL_ENV", "NODE_ENV", "MY_APP_*"]  # session variables to show
  env_exclude: ["KUBECONFIG"]    # never show these
```

hai runs as its own process, so it can't see your aliases. The bash and zsh
integrations pass them (the output of `alias`) every time you run `hai` or
press the key binding. The prompt shows up to ten, those your request names
first, marked as working only in your shell. Aliases whose value looks like
it holds a secret are left out.

Session variables (`Session: VIRTUAL_ENV=..., EDITOR=...`) come from
`env_include` (glob patterns; by default `VIRTUAL_ENV`, `CONDA_DEFAULT_ENV`,
`PYENV_VERSION`, `NODE_ENV`, `NVM_BIN`, `GOPATH`, `JAVA_HOME`, `EDITOR`,
`VISUAL`, `PAGER`, `LANG`, `TERM`, `TMUX`, `KUBECONFIG`, `DOCKER_HOST`) minus `env_exclude`. Variables that look sensitive (keys,
tokens, passwords, cloud credentials) are never shown, whatever the
patterns say. Values are cut to 100 characters and redacted.

### More context settings

| Setting | Default | What it does |
|---|---|---|
| `include_file_listing` | `true` | List the current directory's files (filtered by the request) |
| `file_listing_max_files` | `20` | At most this many entries (0-1000) |
| `file_listing_max_depth` | `1` | How deep to look below the current directory (0-10) |
| `file_listing_show_hidden` | `false` | Include dotfiles |
| `include_session_memory` | `true` | This terminal's recent hai requests (see [Memory Settings](#memory-settings)) |
| `include_directory_memory` | `true` | Commands you ran in this project |
| `context_relevance_threshold` | `0.3` | How much of the request's wording (0-1) a source must share to be kept when the request doesn't clearly need it. hai keeps the sources a request names ("branch" means git, "file" means the listing) whatever their score, and keeps everything when the request points nowhere. `0` keeps every source. |

### Summaries: `history_summary_window`, `summary_top`

Long context is condensed rather than cut:

- **History**: a run of the same command is one line, `git status (×3)`, and
  the `history_summary_window` (default 100) commands before the newest
  `history_length` are summed up by program:
  `Earlier (100 commands): git 34, pytest 12, make 8, vim 5, ls 4`.
  Commands the history filter rejects aren't counted. `0` turns the line off.
- **File listing**: when it's cut to `file_listing_max_files`, a last line
  says what's left out: `… not shown: 230 entries (180 .js, 40 .md, 10 directories)`.

`summary_top` (default 5) sets how many programs a summary names.

### `max_context_tokens`

**Type**: `integer`
**Default**: `4000`
**Range**: `500` to `16000`

The most tokens hai spends on context (directory, git, history, files,
memory). The model must also hold hai's instructions, your request and its
reply, so hai gives the context only what's left of the model's window:

```
context = window - reply - instructions - request - margin   (at most max_context_tokens)
```

- **window**: `providers.ollama.options.num_ctx`, or 4096 if unset; for
  OpenAI 128,000 (8,192 for `gpt-4`, 16,385 for `gpt-3.5-turbo`); 200,000 for
  Anthropic.
- **reply**: `options.num_predict` for Ollama (default 1024), `max_tokens` for
  OpenAI and Anthropic.

With `provider_priority`, this is worked out for each provider and the
tightest one is used, since any of them may answer.
- **margin**: 5% of the window, at least 64 tokens.

Tokens are estimated at 3 characters each (and one per non-ASCII character),
rounded up, which errs on the side of a shorter prompt. The current directory
is never cut. Context sources are kept in priority order (directory,
git, history, environment, files, memory). One that doesn't fit is cut at a
line if more than 20 tokens are left, and left out otherwise; the ones after
it can still use what's left. `hai --debug` shows the budget and what
was cut. If even hai's instructions and your request don't fit (a very small
`num_ctx`), hai prints a warning.

### Complete Context Example

```yaml
context:
  include_history: true
  history_length: 15
  include_env_vars: true
  include_git_state: true
```

---

## Memory Settings

```yaml
memory:
  enabled: true                 # master switch
  session_enabled: true         # remember this terminal's recent requests
  session_max_interactions: 10  # how many (1-100)
  session_timeout_minutes: 60   # forget them after this long idle
  session_retention_hours: 24   # remove any terminal's session file this old
  max_total_size_mb: 10         # cap on hai's memory files in ~/.hai
  cleanup_interval_hours: 24    # how often the size cap is checked
  directory_enabled: true       # remember commands per project
  directory_max_patterns: 100
  directory_max_size_kb: 100    # largest .hai/context.json
  persistent_enabled: true      # learn your frequent commands
  preferences_learning_rate: 0.1
```

### Session memory

hai remembers the requests you made in the current terminal (tab, window or
tmux pane) and what it suggested or ran, so a follow-up like "do that again"
or "now only the large ones" has something to refer to. The newest five go
into the prompt.

- **One terminal, one session**: each terminal's shell is its own session;
  every `hai` run and every Ctrl+X Ctrl+H from it share the memory. A new
  terminal starts empty.
- **Where**: `~/.hai/sessions/`, one file per terminal, readable only by you
  (mode 600). Secrets are redacted before anything is written, and stored
  text is capped (500 characters of output per request), so a file stays a
  few KB.
- **How long**: a session idle for `session_timeout_minutes` is forgotten.
  Any terminal's session file older than `session_retention_hours` is
  removed on the next save (so the timeout can't be longer than that).

### Preferences

hai learns which commands you run most, across all projects, in
`~/.hai/preferences.json` (mode 600), and shows the top three in the prompt
as "Frequently used commands" so suggestions follow your habits (say, `eza`
over `ls`). `preferences_learning_rate` sets how fast new habits replace old
ones: each command you run fades every score by that share before counting
itself, so with `0.1` a command used ten commands ago counts about a third as
much as one used now, and near `0` it's plain counts. Commands with secrets
(anything the redactor hides, or `-u user:pass`) aren't learned. Set
`context.include_preferences: false` to keep learning without showing them to
the model, or `persistent_enabled: false` to stop learning.

### Memory size

Once every `cleanup_interval_hours`, hai checks the size of its memory files
in `~/.hai` (session files and `preferences.json`). Over `max_total_size_mb`,
it removes other terminals' session files, oldest first, then the
least-used preferences. `hai --debug` prints the current use.

Set `session_enabled: false` to keep nothing between runs.

### Project memory

In a project (a directory with `.git`, or a `.hai` directory you made),
hai keeps the commands that ran there in `<project root>/.hai/context.json`
and shows the newest five as the project's common commands.

- Outside a project, nothing is written. `~/.hai` (hai's own config
  directory) doesn't count as a project.
- `.hai/.gitignore` (containing `*`) keeps the directory out of `git status`
  and out of commits, so your commands aren't pushed with the code.
- The file is signed with a key only you have (`~/.hai/memory.key`). A
  `context.json` that came with a cloned repository, or was edited, is
  ignored, so a repository can't put commands into hai's prompt.
- Secrets are redacted before a command is stored, and the oldest commands
  are dropped to keep the file under `directory_max_size_kb`.

## Output Settings

Configure how hai displays results.

### Configuration Options

```yaml
output:
  show_conversation: true     # Show LLM explanation
  show_reasoning: true        # Show reasoning process
  use_colors: true            # Use ANSI colors
```

---

### `show_conversation`

**Type**: `boolean`
**Default**: `true`

Show the LLM's explanation and reasoning.

```yaml
output:
  show_conversation: true
```

**When enabled**:
```
━━━ Conversation ━━━
I'll search for large files using find and sort them by size.

Confidence: 90% [█████████·]

═══════════════════
━━━ Execution ━━━
$ find ~ -type f -size +100M -exec du -h {} + | sort -rh
```

**When disabled**:
```
$ find ~ -type f -size +100M -exec du -h {} + | sort -rh
```

**Use cases**:
- **Enabled**: Learning, transparency, understanding
- **Disabled**: Speed, scripts, automation

---

### `show_reasoning`

**Type**: `boolean`
**Default**: `true`

Show the LLM's reasoning process (more detailed than conversation).

```yaml
output:
  show_reasoning: true
```

**Future feature**: Will show step-by-step reasoning for complex commands.

---

### `use_colors`

**Type**: `boolean`
**Default**: `true`

Use ANSI colors in output.

```yaml
output:
  use_colors: true
```

**Auto-detection**: Colors are automatically disabled when:
- Output is piped (`hai "query" | less`)
- `NO_COLOR` environment variable is set
- Terminal doesn't support colors

**Force colors**:
```bash
FORCE_COLOR=1 hai "query"
```

**Disable colors**:
```bash
NO_COLOR=1 hai "query"
```

**Use cases**:
- **Enabled**: Interactive terminal use
- **Disabled**: Piping, logging, scripts

---

### Complete Output Example

```yaml
output:
  show_conversation: true
  show_reasoning: true
  use_colors: true
```

---

## Example Configurations

### Minimal Configuration (Ollama Local)

**Best for**: Free, local usage with minimal setup.

```yaml
provider: "ollama"

providers:
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"

context:
  include_history: true
  history_length: 10
  include_env_vars: true
  include_git_state: true

output:
  show_conversation: true
  show_reasoning: true
  use_colors: true
```

**Setup steps**:
1. Install Ollama
2. Run `ollama serve`
3. Run `ollama pull gemma4:e2b`
4. Use hai!

---

### OpenAI Configuration

**Best for**: Maximum quality, willing to pay for API.

```yaml
provider: "openai"

providers:
  openai:
    # Set OPENAI_API_KEY environment variable
    model: "gpt-4o-mini"
    base_url: null

  # Keep Ollama as fallback
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"

context:
  include_history: true
  history_length: 15
  include_env_vars: true
  include_git_state: true

output:
  show_conversation: true
  show_reasoning: true
  use_colors: true
```

**Setup steps**:
1. Get OpenAI API key from https://platform.openai.com/api-keys
2. Add to `~/.bashrc`: `export OPENAI_API_KEY="sk-..."`
3. Use hai!

---

### Anthropic (Claude) Configuration

**Best for**: High-quality responses, latest Claude models.

```yaml
provider: "anthropic"

providers:
  anthropic:
    # Set ANTHROPIC_API_KEY environment variable
    model: "claude-sonnet-5-5"

  # Keep Ollama as fallback
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"

context:
  include_history: true
  history_length: 20
  include_env_vars: true
  include_git_state: true

output:
  show_conversation: true
  show_reasoning: true
  use_colors: true
```

**Setup steps**:
1. Get Anthropic API key from https://console.anthropic.com/
2. Add to `~/.bashrc`: `export ANTHROPIC_API_KEY="sk-ant-..."`
3. Use hai!

---

### Multi-Provider Configuration

**Best for**: Switching between providers as needed.

```yaml
provider: "ollama"  # Default to free local

providers:
  # OpenAI for important tasks
  openai:
    model: "gpt-4o-mini"

  # Anthropic for complex reasoning
  anthropic:
    model: "claude-sonnet-5-5"

  # Ollama for daily use
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"

context:
  include_history: true
  history_length: 15
  include_env_vars: true
  include_git_state: true

output:
  show_conversation: true
  show_reasoning: true
  use_colors: true
```

**Switch providers**:
```bash
# Use default (Ollama)
hai "list files"

# Use OpenAI (future: --provider flag)
# Currently: edit config and change provider value

# Use Anthropic
# Edit config: provider: "anthropic"
```

---

### Provider Fallback Chain Configuration

**Best for**: Automatic failover when primary provider is unavailable.

```yaml
# Use provider_priority for automatic fallback
provider_priority:
  - "ollama"      # Try local first (free, fast)
  - "openai"      # Fall back to OpenAI
  - "anthropic"   # Last resort

providers:
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"

  openai:
    # api_key: set via OPENAI_API_KEY env var
    model: "gpt-4o-mini"

  anthropic:
    # api_key: set via ANTHROPIC_API_KEY env var
    model: "claude-sonnet-5-5"

context:
  include_history: true
  history_length: 10
  include_env_vars: true
  include_git_state: true

output:
  show_conversation: true
  show_reasoning: true
  use_colors: true
```

**How it works**:
1. hai tries Ollama first (local, free)
2. If Ollama is not running, hai automatically tries OpenAI
3. If OpenAI fails (no API key, rate limit), hai tries Anthropic
4. User sees a message indicating which provider is being used

**Example output**:
```
Provider 'ollama' unavailable (Cannot connect to Ollama at http://localhost:11434...), trying 'openai'...
Using provider 'openai'

I'll list the files in the current directory...
```

**Benefits**:
- ✅ Works offline when Ollama is available
- ✅ Automatic fallback to cloud when local is down
- ✅ No manual switching needed
- ✅ Optimizes for cost (local first)

---

### Automation / Script Configuration

**Best for**: Using hai in scripts without output clutter.

```yaml
provider: "ollama"

providers:
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"

context:
  include_history: false      # Don't include history
  history_length: 0
  include_env_vars: false     # Minimal context
  include_git_state: false

output:
  show_conversation: false    # Command only
  show_reasoning: false
  use_colors: false           # No colors for piping
```

**Use in scripts**:
```bash
#!/bin/bash
# Generate command using hai
cmd=$(hai "find large log files")
# Execute it
eval "$cmd"
```

---

### Privacy-Focused Configuration

**Best for**: Maximum privacy, no cloud APIs.

```yaml
provider: "ollama"  # Local only

providers:
  ollama:
    base_url: "http://localhost:11434"
    model: "gemma4:e2b"

context:
  include_history: false      # Don't send history
  history_length: 0
  include_env_vars: false     # Don't send env vars
  include_git_state: false    # Don't send git state

output:
  show_conversation: true
  show_reasoning: true
  use_colors: true
```

**Benefits**:
- All data stays on your machine
- No API keys needed
- No internet required
- Complete privacy

---

## Security Best Practices

### API Key Security

#### ✅ DO: Use Environment Variables

**Best practice** - Store API keys in environment variables:

```bash
# In ~/.bashrc or ~/.zshrc (not in git!)
export OPENAI_API_KEY="sk-..."
export ANTHROPIC_API_KEY="sk-ant-..."
```

**Why**:
- Not committed to version control
- Easier to rotate keys
- Standard practice
- Separate from code

#### ❌ DON'T: Store Keys in Config Files

**Bad practice** - Avoid storing keys directly in config:

```yaml
# DON'T DO THIS if config is in git
providers:
  openai:
    api_key: "sk-proj-hardcoded-key-here"  # ❌ BAD
```

**Risk**: Keys can be accidentally committed to git and exposed.

#### Environment Variable Setup

```bash
# Add to ~/.bashrc (or ~/.zshrc for Zsh)
export OPENAI_API_KEY="sk-proj-your-key-here"
export ANTHROPIC_API_KEY="sk-ant-your-key-here"

# Reload shell
source ~/.bashrc
```

**Verify**:
```bash
echo $OPENAI_API_KEY  # Should show your key
```

---

### Configuration File Permissions

Protect your configuration file:

```bash
# Set restrictive permissions
chmod 600 ~/.hai/config.yaml

# Verify
ls -la ~/.hai/config.yaml
# Should show: -rw------- (owner read/write only)
```

---

### Git Ignore Patterns

If you keep custom configs in git, add to `.gitignore`:

```gitignore
# .gitignore
.hai/config.yaml
*.local.yaml
*secret*
*key*
```

---

### Key Rotation

Regularly rotate API keys:

1. **Generate new key** at provider console
2. **Update environment variable**:
   ```bash
   # In ~/.bashrc
   export OPENAI_API_KEY="sk-new-key-here"
   ```
3. **Reload shell**: `source ~/.bashrc`
4. **Revoke old key** at provider console

---

### Minimal Context Sharing

For privacy, minimize context sent to APIs:

```yaml
context:
  include_history: false      # Don't send command history
  include_env_vars: false     # Don't send environment
  include_git_state: false    # Don't send git state
```

**Use Ollama for sensitive work**:
```yaml
provider: "ollama"  # Everything stays local
```

---

### Multi-User Systems

On shared systems:

```bash
# Ensure ~/.hai is private
chmod 700 ~/.hai

# Verify
ls -lad ~/.hai
# Should show: drwx------ (owner only)
```

### Command validation

hai checks every suggested command before showing it. The allow-list decides
what may run **without asking**; it doesn't block anything. A command that
fails it is still shown, with the reason above it ("Asking first, this
command is outside the allow-list: …"), and runs only if you say yes, even
with `hai --yes`. If you edit the command at the prompt, your text runs as
typed. These rules are not configurable:

- **Allow-list.** Only read-only commands pass: `ls`, `cat`, `head`,
  `tail`, `less`, `more`, `file`, `stat`, `wc`, `grep`, `find`, `pwd`,
  `whoami`, `date`, `uptime`, `df`, `du`, `ps`, `top`, `free`, `awk`, `sed`,
  `cut`, `sort`, `uniq`, `tr`, `echo`, `printf`, the dev tools `python`,
  `python3`, `node`, `npm`, `pytest`, `pip`, `uv`, `poetry` (no `-c`), and
  the git subcommands `status`, `diff`, `log`, `show`, `branch`,
  `rev-parse`, `config`, `remote`, `fetch`.
- **Pipes and `&&` are allowed when every command in the chain passes the
  allow-list on its own.** `ps aux | grep python` and
  `git status && git log -1` pass; `ls | xargs rm` and
  `git status && git checkout main` don't. A `|` or `&` inside quotes is
  text (`grep -E 'WARN|ERROR' app.log` is one command). The dev tools above
  may start a chain but not follow a `|`, since `echo code | python3` would
  run the piped text as a program.
- **awk, sed, find, sort and uniq may not run commands or write files**
  through their own arguments. This applies to every command in a chain.
  Rejected forms, each with a harmless form that passes:
  - awk: `system`, `getline` or `@` anywhere in the program (indirect calls,
    `@load`, `@include`), a `>` or `|` anywhere after a `print`/`printf`, a
    program file (`-f`), and options other than `-F`, `-v`, `-e`/`--source`
    and a few plain flags. The program text is checked as written, strings
    and regexes included, so `awk '{print "a > b"}'` also asks.
    `awk '{print $1}' f`, `awk '$3 > 100 {print $1}' f` and
    `awk '/WARN|ERROR/' app.log` pass.
  - sed: the `e` and `w`/`W` commands, the `e` and `w` flags of `s///`,
    `-i`/`--in-place`, a script file (`-f`), and any script hai can't read
    command by command (an unknown command, an unterminated `s`, a `\`
    inside `[...]`), and `-l` without a number (GNU and BSD sed read it
    differently). When a file name comes before any `-e`, it is checked as
    a script too, since with `POSIXLY_CORRECT` sed stops reading options
    there. `sed 's/a/b/g' f`, `sed -n '1,5p' f` pass.
  - find: `-exec`, `-execdir`, `-ok`, `-okdir`, `-delete`, `-fprint`,
    `-fprint0`, `-fprintf`, `-fls`. `find . -name '*.py' -print` passes.
  - sort: `-o`/`--output`, `--compress-program`, and long options it
    doesn't know. `sort -t, -k2 f` passes.
  - uniq: a second file name (`uniq in out` writes `out`); any word after
    the first file name counts, since with `POSIXLY_CORRECT` `uniq in -c`
    writes a file named `-c`. `uniq -c f` passes.
  - For these five tools, `*`, `?`, `[`, `{` and `$` must be quoted: a glob
    could expand to a file named `-delete`, `{-o,out}` to `-o out`, and
    `uniq *.txt` to two files. `find . -name '*.py'` passes;
    `find . -name *.py` asks. A backslash-newline outside single quotes
    also asks.

  These rules lean strict: a harmless script they can't read only costs
  a prompt.
- **`git config` may only read the config.** A setting can name a program that
  a later git call runs (`core.fsmonitor`, `core.pager`, `alias.*`), so these
  ask: a name with a value (`git config core.pager less`, with `--global` or
  any other option too), `--add`, `--replace-all`, `--unset`, `--unset-all`,
  `--rename-section`, `--remove-section`, `-e`/`--edit`, the newer
  `git config set`/`unset`/`edit`/`rename-section`/`remove-section`, and any
  option hai doesn't know. These pass: `--get`, `--get-all`, `--get-regexp`,
  `--get-urlmatch`, `--get-color`, `--get-colorbool`, `--list`/`-l`, a single
  name (`git config user.name`), `git config list` and `git config get`, with
  options such as `--global`, `--file F`, `--type T` and `--show-origin`. Git
  reads no options after the first name, so `git config user.name --get` sets
  a value and asks. `*`, `?`, `[`, `{` and `$` must be quoted here too:
  `core.{pager,editor}` is two words, a name and a value.
- **Always asked about:** `||`, `;`, a background `&`, `|&`, a newline between
  commands, `<`/`>` redirects, `$(...)`, backticks, `${...}`, `$'...'` quoting,
  and every command not on the allow-list (`mkdir`, `mv`, `tar`,
  `git checkout`, …). A `|` or `&&` after an unquoted `#` is part of a
  comment and doesn't split the chain.


### When hai runs a command without asking

With `execution.auto_execute: true` (the default), a command runs without a
prompt only when all of these hold; otherwise hai shows it and asks:

0. **It passes the allow-list** (see Command validation above).
1. **Confidence** is at least `execution.auto_execute_threshold` (default 85).
2. **Every command is a pure reader**: `ls`, `cat`, `head`, `tail`, `wc`,
   `grep`, `stat`, `file`, `pwd`, `whoami`, `date`, `df`, `du`, `ps`, `echo`,
   `printf`, or `git status`/`diff`/`log`/`show`/`rev-parse`, `git branch`
   and `git remote` when only listing. Allow-listed tools that can write or
   run code (`sed`, `awk`, `find`, `sort`, `uniq`, `python`, `pip`, `npm`,
   `uv`, `git fetch`, `git config`, `date -s`, `git diff --output`, …)
   always ask.
3. **Every file it names exists** in the current directory (globs must match
   something). `wc -l my notes.txt` asks when there's no `my` and no
   `notes.txt`; `wc -l "my notes.txt"` runs. A name that uses a variable
   (`$HOME/x`) asks.

For a chain (`a | b`, `a && b`), every command must pass 2 and 3. When hai
asks because of 2 or 3, it says why ("Asking first: 'my' doesn't exist").
`require_confirmation: true` and `auto_execute: false` still always ask.
`hai --yes` skips 1–3 and runs without asking, but never for a command that
fails the allow-list: that one always asks.

---

## Configuration Validation

hai validates your configuration on startup.

### Check Configuration

```bash
# Test configuration is valid
hai --version

# See any warnings
hai --help
```

### Context and memory settings

A value in `context` or `memory` that's out of range is reported when hai
starts and set to the nearest allowed value; one of the wrong type is
reported and replaced by the setting's default:

```
Config: context.history_length is not valid (Input should be less than or equal to 100); using 100.
```

An unknown key there (often a typo) is reported as having no effect.

### Validation Errors

**Missing provider**:
```
Error: Configuration Error
  Provider 'openai' is selected but has no configuration.

Suggestion:
  Run 'hai --help' for configuration information or check ~/.hai/config.yaml
```

**Invalid YAML**:
```
Error: Configuration Error
  Failed to parse config file: invalid YAML syntax

Suggestion:
  Check ~/.hai/config.yaml for syntax errors
```

### Validation Warnings

**Missing API key**:
```
Warning: OpenAI provider selected but 'api_key' not set.
Set OPENAI_API_KEY environment variable or add to config.
```

**Solution**:
```bash
export OPENAI_API_KEY="sk-..."
```

---

## Troubleshooting

### Issue: Configuration not found

**Problem**: `~/.hai/config.yaml` doesn't exist

**Solution**:
```bash
# Run hai to create default config
hai --version

# Or manually create directory
mkdir -p ~/.hai
```

---

### Issue: YAML syntax error

**Problem**: Invalid YAML in config file

**Solution**:
```bash
# Test YAML syntax
python3 -c "import yaml; yaml.safe_load(open('~/.hai/config.yaml'))"

# Common issues:
# - Inconsistent indentation (use spaces, not tabs)
# - Missing quotes around special characters
# - Missing colons after keys
```

---

### Issue: Provider not working

**Problem**: Selected provider fails

**Solution**:

For OpenAI:
```bash
# Check API key is set
echo $OPENAI_API_KEY

# Test API directly
curl https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI_API_KEY"
```

For Ollama:
```bash
# Check Ollama is running
curl http://localhost:11434

# List models
ollama list

# Pull model if missing
ollama pull gemma4:e2b
```

---

### Issue: Configuration changes not applied

**Problem**: Edited config but changes not taking effect

**Solution**:
```bash
# hai reads config on every run, so restart any long-running processes

# For shell integration, reload shell
source ~/.bashrc  # or ~/.zshrc

# Verify config location
hai --help  # Shows config path
```

---

### Issue: Environment variables not working

**Problem**: `OPENAI_API_KEY` not recognized

**Solution**:
```bash
# Check if set
echo $OPENAI_API_KEY

# If not set, add to shell config
echo 'export OPENAI_API_KEY="sk-..."' >> ~/.bashrc
source ~/.bashrc

# Verify again
echo $OPENAI_API_KEY
```

---

### Issue: hai doesn't remember my last request

- Session memory is per terminal: a new tab or tmux pane starts empty.
- A terminal idle for `memory.session_timeout_minutes` (60) forgets.
- Check `memory.enabled` and `memory.session_enabled` are `true`.

### Issue: hai doesn't know my aliases

Aliases come from the shell integration. Run `hai-install-shell` again (the
copy in `~/.hai/` isn't updated by pip), open a new shell, and check
`context.include_aliases` isn't `false`. Aliases that look like they hold a
password are left out on purpose.

### Issue: git status in the answer is out of date

hai reuses git context for `context.cache_ttl_seconds` (30) unless HEAD, the
index, a stash or the directory changed. Editing a tracked file isn't seen
until that time is up; set `cache_ttl_seconds: 0` to turn the cache off.

### Warning: "... don't fit the model's context window"

hai's instructions, your request and the reply don't fit the model's window.
Raise `providers.ollama.options.num_ctx` (for example `8192`), or shorten
the request. See [`max_context_tokens`](#max_context_tokens).

### Warning: "Config: context.X is not valid"

The value is out of range or of the wrong type; hai used the nearest allowed
value or the default, as the message says. Fix it in `~/.hai/config.yaml`.
"unknown setting" usually means a typo in the key.

### Getting Help

For configuration issues:

1. **Validate YAML**: Use online YAML validator
2. **Check logs**: Enable debug mode: `hai --debug "query"`
3. **Reset config**: Backup and recreate:
   ```bash
   mv ~/.hai/config.yaml ~/.hai/config.yaml.backup
   hai --version  # Creates new default config
   ```
4. **GitHub Issues**: https://github.com/frankbria/hai-sh/issues

---

## Next Steps

After configuring hai:

1. **Test your setup**: Run `hai "list files"`
2. **Set up shell integration**: See [INSTALL.md](./INSTALL.md)
3. **Try examples**: See [README.md](./README.md) for usage examples
4. **Customize**: Adjust settings to your preferences
5. **Secure your keys**: Follow security best practices above

---

**Configuration complete!** 🎉

For more information:
- Installation Guide: [INSTALL.md](./INSTALL.md)
- Usage Examples: [README.md](./README.md)
- Issues: https://github.com/frankbria/hai-sh/issues
