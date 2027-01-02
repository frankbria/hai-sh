# Changelog

All notable changes to hai-sh. Versions follow the `version` in
`pyproject.toml`; the newest is at the top.

## Unreleased

### Changed

- **`hai --suggest-only` exits 2 when no model can answer** (#140): the model
  isn't installed, Ollama isn't running, or the only model set is a retired
  one. It exited 0, so `hai --suggest-only … && next_step` went on with no
  command. The JSON it prints is the same, and the Ctrl+X Ctrl+H bindings show
  its message as a normal reply. **Run `hai-install-shell` again** (then open a
  new shell) to update the binding: an older copy in `~/.hai/` shows the same
  message as raw JSON under "Error calling hai".

### Fixed

- **`git config` passes the allow-list only when it reads** (#137). Setting
  `core.fsmonitor`, `core.pager` or an `alias.*` names a program that a later
  `git status` or `git log` runs, yet `hai --yes` set them without asking. Now
  anything that sets, unsets, renames or edits the config shows the reason and
  asks first. `git config --get user.name`, `git config --list` and
  `git config user.name` still pass.

## v0.1.5 (2026-12-01)

### Upgrade notes (from v0.1.4)

- **Anthropic's default model is now `claude-sonnet-5-5`.** Anthropic retired
  `claude-sonnet-4-5`, v0.1.4's default, on 2026-11-30, and every request to it
  fails. hai doesn't edit your config: if `providers.anthropic.model` still
  names it, hai warns when it loads the config, and a failed request says which
  model to set. Change it to `claude-sonnet-5-5`. hai no longer sends
  `temperature` to Anthropic (current models reject it), and on
  `claude-sonnet-5-5` it turns the model's thinking down to its lowest setting
  for speed.
- **Your model setting is kept.** If `providers.ollama.model` is still
  `llama3.2`, the old default, hai shows a one-time note in a terminal:
  llama3.2 scored 77% on hai's eval and refused 5 of 7 dangerous requests,
  against 88% and 7 of 7 for `gemma4:e2b`. To switch:
  `hai-model use gemma4:e2b`. hai never edits your config on its own.
- **Ollama now gets new defaults for settings your config doesn't set**:
  `format: "schema"` (replies always follow hai's JSON shape), `temperature: 0`
  and `think: false`. A v0.1.4 config has none of these lines, so it gets them
  too, whatever model it uses. To keep v0.1.4's behaviour, add under
  `providers.ollama`: `format: null`, `temperature: 0.7`, `think: null`.
- **Run `hai-install-shell` again** (then open a new shell) to get the fixed
  Ctrl+X Ctrl+H binding below, and to let hai see your shell aliases.
  pip doesn't update the copy in `~/.hai/`.
- **New configs default to `gemma4:e2b`** (Apache 2.0, a 4.6 GB download).
  It isn't installed by `pip`; hai offers the download the first time you use
  it, or run `hai-model pull gemma4:e2b`.

### Added

- `hai-model` command: `status`, `list`, `pull` and `use`. It shows the
  download size, free disk space and licence before any download, asks first
  (Enter means No), and needs `--yes` when there is no terminal.
- A catalog of tested models (`hai_sh/data/models.yaml`) with eval scores and
  licences: `gemma4:e2b` (default), `qwen2.5-coder:3b` and `phi4-mini`
  (lighter), `gemma4:e4b` (stronger).
- `models.licence_policy` setting (`any` or `commercial`). With `commercial`,
  hai suggests `phi4-mini` instead of the non-commercial `qwen2.5-coder:3b`.
  The default model is always commercial-safe.
- `hai --model NAME` uses another model for one question (also in `--app-mode`).
- When the configured model isn't installed, `hai` offers to download it in a
  terminal, then another installed model, then a cloud provider you have
  already configured (for that one question, after a privacy note), also
  after "see other models" if you cancel there. From the
  Ctrl+X Ctrl+H binding (`--suggest-only`) it returns the usual JSON with an
  empty `command`, a message with the command to run, and exit status 0
  (v0.1.4 exited 1 with an error); in a pipe it prints the command and exits 1. It never downloads without a yes.
- When Ollama isn't installed or running, hai prints the official install
  command or `ollama serve`. It never runs them.
- The setup wizard lists the catalog models, installed ones first, and offers
  the download for the one you pick. If Ollama isn't running yet you can still
  pick, and hai tells you the command to download it later.
- `hai-model use` keeps a `config.yaml.bak`, keeps comments, and replaces the
  config atomically with mode 600, so a full disk or a Ctrl+C can't leave it
  half written. A symlinked config keeps its link; a symlinked backup is
  replaced, never written through. If the folder doesn't allow that, nothing
  is changed and hai says why.
- With `hai --config FILE`, the commands hai suggests include the same
  `--config FILE`.
- Disk check before a download: refuses one that would leave less than 10% of
  the disk free (capped at 20 GB, never below 2 GB), unless `--force`. It
  checks every place Ollama may keep models and goes by the disk with the
  least room above its own reserve.
  Warns when a model would use over 70% of RAM.
- CI runs the tests on Linux and macOS, Python 3.9 and 3.13, plus a job with
  the newest dependency versions.
- A Publish workflow, started by hand, that uploads to TestPyPI or PyPI with
  trusted publishing (no stored token). A TestPyPI run installs the uploaded
  wheel back on Linux and macOS before it passes. See RELEASING.md.

- **Session memory lasts for the terminal** (#43): hai remembers the
  current terminal's recent requests and what it suggested or ran (10 by
  default, `memory.session_max_interactions`) across runs. Before, it was
  empty on every run. Each terminal tab or tmux pane is its own session,
  found from the shell's session ID, so a new terminal starts empty. Shell
  binding suggestions and answered questions count too. Stored in
  `~/.hai/sessions/` (mode 600, redacted, capped in size) and forgotten
  after `memory.session_timeout_minutes` (default 60) idle. The memory
  limits in the config schema (`session_max_interactions`,
  `directory_max_patterns`, `persistent_max_patterns`) are now honoured;
  hai read other names before.

- **Project memory is safer and stays in the project** (#44):
  `.hai/context.json` is written only at a project root (`.git`, or a
  `.hai` directory), named after it, and never into whatever directory hai
  ran in or into `~/.hai`. `.hai/.gitignore` keeps it out of git. The file
  is signed with a per-user key (`~/.hai/memory.key`), so one that came with
  a cloned repository is ignored instead of feeding its "common commands"
  to the model. Commands are redacted before they're stored, and the file
  is capped at `memory.directory_max_size_kb` (default 100). Project memory
  written by earlier versions is unsigned, so it's ignored once and then
  rebuilt.

- **Learned preferences reach the prompt** (#45): the commands you run most
  (top three, "Frequently used commands") are now part of the context, so
  suggestions follow your habits. Before, they were recorded but never used.
  `memory.preferences_learning_rate` (default 0.1) weights recent use over
  old, `context.include_preferences` and `memory.persistent_enabled` turn
  showing and learning off, and commands with secrets aren't learned.

- **Memory cleans up after itself** (#46): session files of any terminal
  older than `memory.session_retention_hours` (default 24) are removed, and
  once every `memory.cleanup_interval_hours` hai keeps its memory files in
  `~/.hai` under `memory.max_total_size_mb` (default 10) by removing the
  oldest session files, then the least-used preferences. Both settings
  existed in the schema but did nothing. `hai --debug` shows memory use.
  `preferences.json` is now written mode 600.

- **Context is collected side by side, with a time limit** (#50): git
  state, the file listing, history and environment are collected in
  parallel, and a source that isn't back within
  `context.collection_timeout_ms` (default 500) is left out instead of
  holding up the request (a 1 s git call now costs 0.3–0.5 s, not 1 s).
  `context.parallel_collection: false` goes back to one after another.

- **Git context is cached between runs** (#51): asking several things in a
  row in the same directory reuses the git context for up to
  `context.cache_ttl_seconds` (default 30), unless HEAD, the index, a stash
  or the directory changed. Collecting it went from ~7 ms to ~0.5 ms on
  Linux, and saves more on macOS, where each git process costs ~10 ms. hai
  now runs git with `--no-optional-locks`, so `git status` never rewrites
  your index.

- **Shell aliases and session variables in context** (#40): the bash and
  zsh integrations now pass your aliases to hai (a `hai` wrapper function
  and the key binding set `HAI_SHELL_ALIASES`), and the prompt shows up to
  ten (those the request names first), marked as working only in your
  shell. Session variables such as `VIRTUAL_ENV`, `NODE_ENV` and `EDITOR`
  are shown too, chosen by `context.env_include`/`env_exclude` glob
  patterns. Aliases or variables that look like they hold a secret are left
  out. `context.include_aliases: false` turns aliases off.

- **v0.2 settings are checked and documented** (#52): a `context` or
  `memory` value of the wrong type or out of range is reported at startup
  and replaced by its default, and an unknown key there (a typo) is
  reported. Before, the CLI used whatever it found. New configs from
  `hai --init` include the context and memory sections, and
  CONFIGURATION.md documents every context setting.

- **Long context is summarised** (#49): a run of the same command in
  history is one line (`git status (×3)`), the 100 commands before the
  newest ones are summed up by program
  (`Earlier (100 commands): git 34, pytest 12, ...`), and a cut file listing
  says what it left out (`… not shown: 230 entries (180 .js, 40 .md, ...)`).
  `context.history_summary_window` (0 turns it off) and
  `context.summary_top` set the size.

- **The prompt fits the model's context window** (#48): the context budget is
  what's left of the window after hai's instructions, the request, the reply
  (`num_predict`/`max_tokens`) and a 5% margin, capped by
  `max_context_tokens`. The window is Ollama's `options.num_ctx`, or 4096
  when unset (the server default), so gemma4:e2b no longer gets a prompt
  that Ollama silently cuts from the start. Tokens are estimated at 3
  characters each, rounded up. `hai --debug` shows the budget and what was
  trimmed; a window too small for hai's own instructions prints a warning.

- **Context follows what the request needs** (#47): hai reads the request
  for signs of what it's about (git words, file words and patterns like
  `*.py`, "again"/"last" for history, env words) and keeps those sources,
  plus any whose content shares the request's words. A request that points
  nowhere ("what time is it") now keeps all context for the budget to trim;
  before, word overlap alone at a 0.3 threshold dropped nearly everything.
  Stopwords no longer count as overlap. `hai --debug` shows the decision.

- **File listing follows the request** (#41): the listing in the prompt is
  now filtered by the query (it never was), with request words of 3+ letters
  that aren't stopwords, and language words matched to extensions ("python"
  → `.py`). A query that matches no file keeps the plain listing. Scanning
  stops at 1,000 entries, breadth-first, and only listed files are stat'ed:
  a project with a 50,000-file `node_modules` took ~860 ms per query at the
  default depth of 1 and now takes ~3 ms.

- **Git context lists what changed** (#42): the prompt now names the dirty
  files under "Staged", "Unstaged" and "Untracked" (five per list, then
  "+N more") and the newest three stashes with their descriptions. Paths with
  spaces, quotes or renames are exact, and dirty files and ahead/behind come
  from one `git status --porcelain=v2 --branch` call instead of three.

- **hai starts 10× faster** (#56): `hai --version` took ~0.9 s (as in
  v0.1.4), mostly importing the OpenAI and Anthropic SDKs, pydantic and rich
  even on Ollama. They now load when used, and `hai --version` takes
  ~0.09 s. Performance tests hold startup, context collection (<100 ms) and
  memory operations (<20 ms) to their budgets.

- **Docs for v0.2** (#55): USAGE.md has a "What hai Knows When It
  Answers" section (what each request includes, follow-ups, aliases,
  `--debug`, what never leaves your machine), and CONFIGURATION.md's
  troubleshooting covers session memory, aliases, the git cache, the
  context-window warning and config warnings.

- **Pipes and `&&` pass command validation** (#93) when every command in the
  chain passes the allow-list on its own: `ps aux | grep python`,
  `git status && git log -1`. A quoted `|` is no longer read as a pipe
  (`grep -E 'WARN|ERROR' app.log`). `||`, `;`, redirects and write commands
  stay blocked, and so do a background `&`, `|&` and a newline between
  commands, which slipped past before. Dev tools (`python`, `node`, `pip`,
  `uv`, …) may not follow a `|`, and `awk`/`sed` after a `|` may not load a
  program file. On the Nov 27 eval answers, gemma4:e2b's
  correct-but-blocked commands drop from 31 to 26.

- **Auto-run needs more than the model's confidence** (#126). A command now
  runs without asking only when, on top of `auto_execute_threshold`, every
  command in it is a pure reader (`ls`, `cat`, `wc`, `grep`, read-only `git`,
  …) and every file it names exists. `wc -l my notes.txt` (quotes dropped by
  the model) now asks instead of running at 95%; `sed -i`, `pip install`,
  `find -delete`, `git fetch` and other allow-listed writers always ask, and
  hai says why it's asking. `require_confirmation`, `auto_execute: false` and
  `--yes` work as before.

- **Shell history goes to cloud providers only if you opt in** (#107).
  New setting `context.include_history_for_cloud` (default `false`): with
  OpenAI or Anthropic, no shell history is in the prompt unless it's on.
  Local Ollama gets history as before; an Ollama `base_url` on another
  machine counts as cloud. The credential filter still applies
  to both. If hai switches to a cloud provider after collecting context,
  the history is dropped first. The cloud privacy warning says which applies.

### Fixed

- **awk, sed, find, sort and uniq no longer pass the allow-list when they
  can run commands or write files** (#128). The allow-list checked only the
  first word, so `awk 'BEGIN{system("…")}'`, `sed '1e …'`, `sed -i`,
  `sed 's/a/b/w out'`, `find . -delete`, `sort -o out f` and `uniq in out`
  all passed (and ran with `--yes`). Now each of these forms fails it, so hai
  shows why and asks first (#134). A program or script file (`awk -f`,
  `sed -f`) and unquoted globs, braces or `$` for these tools also ask.
  `awk` and `sed` stay on the allow-list; their everyday forms pass as
  before. The rules are listed under "Command validation" in
  CONFIGURATION.md.

- **A command outside the allow-list always asks first, with the reason**
  (#134). The allow-list ran, but nothing used its result: such a command
  was shown with no warning, and `hai --yes` ran it without asking. Now hai
  shows why ("Asking first, this command is outside the allow-list: Command
  'mkdir' is not in the allow-list …") between the explanation and the
  command, and asks, with or without `--yes`. Allow-listed commands keep
  today's `--yes` and auto-run behaviour. A command you edit at the prompt
  runs as typed. The docs no longer say only approved commands can run.

- **Quoted secrets and JSON keys are fully redacted** (#106).
  `PASSWORD="correct horse battery staple"` used to keep everything after
  the first space, and `{"password": "…"}` wasn't redacted at all (the
  closing quote of the key sat before the `:`). The password, token, secret,
  API key, `aws_secret_access_key` and `NAME_KEY=` patterns now accept a
  closing quote after the name, and the value runs like a shell word:
  quoted pieces (within one line; `\"` escapes allowed) and other characters up to whitespace outside quotes, so
  `PASSWORD="first"second` is one value. A value is never cut shorter than
  before: the old first-word patterns still run, and their spans are
  hidden together with the new ones. Private-key blocks are now
  found in linear time too (many `-----BEGIN` lines with no `-----END` used
  to rescan the rest of the output from each one).

- **Redaction no longer slows down on output full of `postgres://` or
  `mongodb://`** (#102). With no usable `@` after them, those two patterns
  rescanned the rest of the output from every prefix: 55 KB took ~120 ms,
  now under 1 ms for those patterns. What gets redacted is unchanged.

- **The docs no longer say `@hai` works on Enter** (#125). README.md,
  USAGE.md, INSTALL.md, `hai --help` and the message `hai-install-shell`
  prints now say what the bash/zsh scripts do: `@hai` is an optional prefix
  for the Ctrl+X Ctrl+H shortcut, and `@hai …` followed by Enter goes to the
  shell and fails. USAGE.md's shortcut example now shows the command landing
  on the prompt instead of a confirmation question.

- **Session memory is kept for follow-ups** (found by #54's integration
  tests): a follow-up like "now only the biggest one" reads as a file
  request, and #47's relevance filter dropped this terminal's recent
  requests for it. Session memory is now always kept, like the current
  directory.

- Two hai processes changing the config at once (two `hai-model use`, or
  `hai-model` while the setup wizard runs) could refuse each other or lose
  a backup (#95). Config changes now take an exclusive lock, one at a time.

- `hai-model pull` crashed on a malformed progress update from Ollama (an
  infinite, NaN, negative or huge count) (#96). The progress fraction is now
  clamped to 0–100% or treated as unknown, and the download continues.

- `hai --app-mode` failed with "Extra inputs are not permitted" whenever the
  config produced a warning (for example a provider without an API key):
  the warnings were left in the config passed to validation (#92). They're
  now shown and taken out.

- **Context is sent once** (#53): the Ollama, OpenAI and Anthropic providers
  appended their own context lines after hai's system prompt, which already
  holds the context, so the model saw the directory twice and a bogus
  "Git branch: unknown". A system prompt is now used as is. A memory store
  that fails to read is skipped instead of failing the whole request.

- **Shell history context** (#39): bash `HISTTIMEFORMAT` timestamp lines
  (`#1700000000`) are no longer sent as commands; a multi-line zsh command is
  one entry; `$HISTFILE` is used when the shell exports it; only the last
  64 KiB of the history file is read, so a 200,000-line history takes a few
  milliseconds instead of ~450 ms; and a command holding anything the output
  redactor hides (API keys, GitHub tokens, `user:pass@` URLs) or `-u user:pass`
  (quoted or not) is filtered out before it can reach the model. When the
  64 KiB window starts inside a multi-line zsh entry, the rest of that entry
  is dropped rather than sent as a command.
- Output redaction took ~11 s on 32 KB of uppercase text (a regex rescanned
  the run from every position). The variable-name part is now bounded to 64
  characters, which gives the same output in linear time.

- The Ctrl+X Ctrl+H binding failed on every query when gum isn't installed:
  hai's "hai is thinking..." line was captured along with the JSON, so the
  shell couldn't parse the reply. `--suggest-only` now writes only the JSON.
- The same binding failed on macOS's system Python 3.9, where urllib3 prints a
  LibreSSL warning on every start. hai now hides that warning; in
  `--suggest-only` it hides all Python warnings.
- The Ctrl+X Ctrl+H binding failed on any reply containing a double quote,
  such as `grep -rn "TODO" .`: it pasted the JSON into Python source, which
  read JSON's `\"` as a Python escape. It now passes the JSON on stdin.
- `hai-install-shell --version` reported 0.1.4 whatever version was
  installed; it now reports the installed version.
- The model catalog (`hai_sh/data/`) is now listed as a package, so newer
  setuptools versions keep shipping it (they warned they would drop it).
- `hai setup` writes its config with mode 600 from the start (it may hold API
  keys) instead of tightening the mode after writing.
- `hai-model use` leaves the config alone, with a clear message, when the file
  isn't valid YAML, isn't laid out the way hai expects, is a link to its own
  `.bak`, or was saved by something else while hai was updating it or
  downloading the model. "Make this your default model?" also leaves it alone
  if the config now points at another Ollama. If the config can't be written
  (for example a link into a read-only dotfiles folder) or is refused at the
  last moment, the previous `.bak` is kept.
- The llama3.2 notice's switch command names the `--config` file hai read.
- `hai-model` and hai's Ollama messages no longer print a `user:password@`
  part of the Ollama address.
- `hai-model` stops with "Cannot read config" when `providers.ollama.base_url`
  is set but empty (for example `${OLLAMA_URL}` with the variable unset),
  instead of using the local Ollama.
- A download finishes as soon as Ollama reports success.
- The setup wizard checks the Ollama address the way hai will use it, with
  `${VAR}` expanded, and stops without saving if the address expands to
  nothing.
- An unfinished Ollama address (such as `http://[::1`), a `models:` setting
  that isn't a section, or an empty `providers:` line no longer crashes
  `hai-model`. A malformed cloud provider section is skipped when hai offers
  a cloud fallback, and an absurd model size from Ollama reads as unknown.
- A config file with a YAML error is reported by line and column without
  quoting the file, so a broken `api_key:` line can't end up on screen.
- `hai-model` stops with "Cannot read config" when `--config` is a link to a
  file that isn't there (for example on an unmounted drive), instead of
  using the defaults.
- In app mode, `--model` now applies to the provider app mode actually uses.
- `hai-model` stops with "Cannot read config" when the config file exists but
  isn't valid, instead of going on with the defaults (and localhost's Ollama).

## v0.1.4 (2026-02-16)

See [README.md](./README.md#whats-new-in-v014-2026-02-16).
