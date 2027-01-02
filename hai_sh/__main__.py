"""
CLI entry point for hai.
"""

import argparse
import logging
import os
import shlex
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, Optional

from hai_sh import __version__, init_hai_directory
from hai_sh.app_mode import is_app_mode
from hai_sh.config import (
    check_context_and_memory,
    load_config,
    ConfigError as ConfigLoadError,
    get_available_provider,
    retired_model_notice,
)
from hai_sh.context import get_cwd_context, get_git_context, get_env_context, get_file_listing_context
from hai_sh.prompt import build_system_prompt, budget_warnings, generate_with_retry, collect_context, validate_command
from hai_sh.executor import execute_command
from hai_sh import gum
from hai_sh.memory import MemoryManager
from hai_sh.providers.ollama import DEFAULT_OLLAMA_MODEL, OllamaModelNotFoundError
from hai_sh import model_flow
from hai_sh.output import should_use_color
from hai_sh.config import validate_config_dict  # loads the schema when called


def run_app_mode(config, query=None):
    """hai_sh.app_mode.run_app_mode; the TUI loads only in app mode."""
    from hai_sh import app_mode

    return app_mode.run_app_mode(config, query)

# Module logger for debug output
_logger = logging.getLogger(__name__)


# Help text and examples
DESCRIPTION = """
hai - AI-powered terminal assistant

Generate bash commands from natural language descriptions.
hai uses LLMs to translate your intentions into executable commands.
"""

EPILOG = """
examples:
  # Basic usage
  hai find large files in home directory
  hai show disk usage sorted by size
  hai compress all pdfs in current folder

  # With shell integration: type a query (an @hai prefix is optional),
  # then press Ctrl+X Ctrl+H instead of Enter
  list running docker containers

  # Get help
  hai --help
  hai --version

configuration:
  Config file: ~/.hai/config.yaml
  Shell integration: ~/.hai/bash_integration.sh
                    ~/.hai/zsh_integration.sh

environment variables:
  NO_COLOR         Disable colored output
  FORCE_COLOR      Enable colors even in non-TTY
  HAI_CONFIG       Custom config file path

documentation:
  GitHub:  https://github.com/frankbria/hai-sh
  Issues:  https://github.com/frankbria/hai-sh/issues

For more information and detailed documentation, visit the GitHub repository.
"""


class HaiError(Exception):
    """Base exception for hai errors."""
    pass


class ConfigError(HaiError):
    """Configuration error."""
    pass


class ProviderError(HaiError):
    """LLM provider error."""
    pass


def format_error(error_type: str, message: str, suggestion: str = None) -> str:
    """
    Format error message with optional suggestion.

    Args:
        error_type: Type of error (e.g., "Config Error", "API Error")
        message: Error message
        suggestion: Optional suggestion for fixing

    Returns:
        str: Formatted error message
    """
    lines = [
        f"Error: {error_type}",
        f"  {message}"
    ]

    if suggestion:
        lines.extend([
            "",
            "Suggestion:",
            f"  {suggestion}"
        ])

    return "\n".join(lines)


def print_error(error_type: str, message: str, suggestion: str = None):
    """Print formatted error to stderr."""
    error_msg = format_error(error_type, message, suggestion)
    print(error_msg, file=sys.stderr)


def create_parser() -> argparse.ArgumentParser:
    """
    Create and configure argument parser.

    Returns:
        argparse.ArgumentParser: Configured parser
    """
    parser = argparse.ArgumentParser(
        prog="hai",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        add_help=True
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"hai version {__version__}"
    )

    parser.add_argument(
        "--config",
        metavar="FILE",
        help="path to config file (default: ~/.hai/config.yaml)"
    )

    parser.add_argument(
        "--no-color",
        action="store_true",
        help="disable colored output"
    )

    parser.add_argument(
        "--debug",
        action="store_true",
        help="enable debug output"
    )

    parser.add_argument(
        "--suggest-only",
        action="store_true",
        help="generate command suggestion without executing (returns JSON for shell integration)"
    )

    parser.add_argument(
        "-y", "--yes",
        action="store_true",
        help="auto-execute commands without confirmation (overrides config)"
    )

    parser.add_argument(
        "--confirm",
        action="store_true",
        help="always require confirmation before executing (overrides config)"
    )

    parser.add_argument(
        "--app-mode",
        action="store_true",
        help="launch interactive TUI mode"
    )

    parser.add_argument(
        "--setup",
        action="store_true",
        help="run interactive setup wizard to configure provider and API keys"
    )

    parser.add_argument(
        "--history",
        action="store_true",
        help="search and re-run commands from hai history"
    )

    parser.add_argument(
        "--provider",
        metavar="NAME",
        help="switch LLM provider for this invocation (openai, anthropic, ollama)"
    )

    parser.add_argument(
        "--model",
        metavar="NAME",
        help="use this model for this invocation only (see: hai-model list)"
    )

    parser.add_argument(
        "query",
        nargs="*",
        help="natural language command description"
    )

    return parser


def handle_init_error(error: str):
    """
    Handle initialization errors.

    Args:
        error: Error message from initialization
    """
    print_error(
        "Initialization Error",
        f"Failed to initialize hai directory: {error}",
        "Check that ~/.hai/ is accessible and you have write permissions."
    )


def handle_config_error(error: str):
    """
    Handle configuration errors.

    Args:
        error: Error message
    """
    print_error(
        "Configuration Error",
        error,
        "Run 'hai --help' for configuration information or check ~/.hai/config.yaml"
    )


def handle_provider_error(error: str, suggestion: Optional[str] = None):
    """
    Handle LLM provider errors.

    Args:
        error: Error message
        suggestion: What the user should do; defaults to checking the config
    """
    print_error(
        "Provider Error",
        error,
        suggestion
        or "Check your API keys and provider configuration in ~/.hai/config.yaml"
    )


def handle_execution_error(error: str):
    """
    Handle command execution errors.

    Args:
        error: Error message
    """
    print_error(
        "Execution Error",
        error,
        "Verify the command is valid and you have necessary permissions."
    )


def gather_context_parallel(user_query: str = "", config: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Gather context information in parallel for faster startup.

    Args:
        user_query: User query for file relevance filtering
        config: Configuration dictionary for context settings

    Returns:
        Dict[str, Any]: Context dictionary with cwd, git, env, and file information
    """
    context: Dict[str, Any] = {}
    config = config or {}

    # Determine number of workers based on what we're collecting
    include_files = config.get('context', {}).get('include_file_listing', True)
    max_workers = 4 if include_files else 3

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(get_cwd_context): 'cwd',
            executor.submit(get_git_context): 'git',
            executor.submit(get_env_context): 'env',
        }

        # Add file listing if enabled
        if include_files:
            file_listing_config = config.get('context', {})
            futures[executor.submit(
                get_file_listing_context,
                max_files=file_listing_config.get('file_listing_max_files', 20),
                max_depth=file_listing_config.get('file_listing_max_depth', 1),
                show_hidden=file_listing_config.get('file_listing_show_hidden', False),
                query=user_query
            )] = 'files'

        for future in as_completed(futures):
            key = futures[future]
            try:
                context[key] = future.result()
            except Exception as e:
                # Log failure at debug level, then gracefully degrade to empty context
                _logger.debug(
                    "Context gathering failed for '%s': %s",
                    key,
                    e,
                    exc_info=True
                )
                context[key] = {}

    return context


def format_collapsed_explanation(explanation: str, use_colors: bool = True) -> str:
    """
    Format explanation as a collapsible/collapsed section.

    Args:
        explanation: The explanation text
        use_colors: Whether to use ANSI colors

    Returns:
        str: Formatted collapsed explanation
    """
    if use_colors:
        DIM = "\033[2m"
        RESET = "\033[0m"
        CYAN = "\033[36m"
    else:
        DIM = RESET = CYAN = ""

    # Truncate long explanations for collapsed view
    short_explanation = explanation[:100] + "..." if len(explanation) > 100 else explanation
    # Remove newlines for compact display
    short_explanation = short_explanation.replace("\n", " ")

    return f"{DIM}{CYAN}[Explanation: {short_explanation}]{RESET}"


def should_auto_execute(confidence: int, config: Dict[str, Any]) -> bool:
    """
    Determine if a command should be auto-executed based on confidence and config.

    Args:
        confidence: Confidence score (0-100)
        config: Configuration dictionary

    Returns:
        bool: True if command should be auto-executed
    """
    # Get execution settings with defaults
    execution = config.get('execution', {})

    # If require_confirmation is True, never auto-execute
    if execution.get('require_confirmation', False):
        return False

    # If auto_execute is disabled, don't auto-execute
    if not execution.get('auto_execute', True):
        return False

    # Check confidence threshold
    threshold = execution.get('auto_execute_threshold', 85)
    return confidence >= threshold


def get_user_confirmation(command: str) -> tuple:
    """
    Ask user to confirm, edit, or cancel command execution.

    Uses gum choose for rich interactive selection when available,
    falls back to text input otherwise.

    Args:
        command: The command to execute

    Returns:
        tuple: (action, command) where action is 'execute', 'cancel', or 'execute'
               with potentially edited command
    """
    if gum.has_gum() and gum._is_interactive():
        choice = gum.choose(
            ["Execute", "Edit", "Cancel"],
            header=f"$ {command}",
        )
        if choice == "Execute":
            return ("execute", command)
        elif choice == "Edit":
            edited = gum.input_text(
                placeholder="Edit command...",
                value=command,
                prompt_str="$ ",
            )
            if edited and edited.strip():
                return ("execute", edited.strip())
            return ("cancel", command)
        else:
            return ("cancel", command)
    else:
        # Fallback to text input
        print(f"\n{command}")
        while True:
            try:
                response = input("\nExecute this command? [y/N/e(dit)]: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                return ("cancel", command)
            if response in ('y', 'yes'):
                return ("execute", command)
            elif response in ('n', 'no', ''):
                return ("cancel", command)
            elif response in ('e', 'edit'):
                edited = gum.input_text(
                    placeholder="Edit command...",
                    value=command,
                    prompt_str="$ ",
                )
                if edited and edited.strip():
                    return ("execute", edited.strip())
                return ("cancel", command)
            else:
                print("Please answer 'y', 'n', or 'e'")


def run_setup_wizard() -> int:
    """
    Run interactive setup wizard for first-time configuration.

    Uses gum for rich interactive prompts when available, falls back
    to basic input() otherwise.

    Returns:
        int: Exit code (0 for success)
    """
    print(gum.styled("hai-sh Setup", bold=True, foreground="39"))
    print()

    # Provider selection
    provider = gum.choose(
        ["Ollama (local)", "OpenAI", "Anthropic"],
        header="Choose your LLM provider:",
    )
    if not provider:
        print("Setup cancelled.")
        return 0

    # Build config based on selection
    config_updates = {}

    if provider == "OpenAI":
        config_updates["provider"] = "openai"
        api_key = gum.input_text(
            placeholder="sk-...",
            password=True,
            prompt_str="OpenAI API Key: ",
        )
        if api_key:
            config_updates["openai_api_key"] = api_key
        model = gum.input_text(
            placeholder="Model name",
            value="gpt-4o-mini",
            prompt_str="Model: ",
        )
        if model:
            config_updates["openai_model"] = model

    elif provider == "Anthropic":
        config_updates["provider"] = "anthropic"
        api_key = gum.input_text(
            placeholder="sk-ant-...",
            password=True,
            prompt_str="Anthropic API Key: ",
        )
        if api_key:
            config_updates["anthropic_api_key"] = api_key
        model = gum.input_text(
            placeholder="Model name",
            value="claude-sonnet-5-5",
            prompt_str="Model: ",
        )
        if model:
            config_updates["anthropic_model"] = model

    else:  # Ollama
        config_updates["provider"] = "ollama"
        base_url = gum.input_text(
            placeholder="Ollama URL",
            value="http://localhost:11434",
            prompt_str="URL: ",
        )
        if base_url and setup_url_is_empty(base_url):
            print(gum.error(
                f"{base_url} expands to nothing, so hai couldn't use it. Set the "
                "variable or type the URL, then run setup again. Nothing was saved."
            ))
            return 1
        if base_url:
            config_updates["ollama_base_url"] = base_url
        model = choose_setup_ollama_model(setup_probe_url(base_url))
        if model is None:
            print("Setup cancelled.")
            return 0
        config_updates["ollama_model"] = model

    # Write config
    try:
        _write_setup_config(config_updates)
    except OSError as e:
        print(gum.error(f"Config not saved: {e}"))
        return 1
    print()
    print(gum.success("Configuration saved to ~/.hai/config.yaml"))

    # Offer shell integration
    print()
    if gum.confirm("Install shell integration (Ctrl+X Ctrl+H)?"):
        from hai_sh.install_shell import install_shell_integration
        install_shell_integration()
    else:
        print("Skipped shell integration. Run 'hai-install-shell' later to install.")

    print()
    print(gum.success("Setup complete! Try: hai show disk usage"))
    return 0


def apply_cli_overrides(
    config: Dict[str, Any],
    provider: Optional[str],
    model: Optional[str],
    app_mode: bool = False,
) -> None:
    """
    Apply ``--provider`` and ``--model`` to ``config`` for this one run.

    ``provider_priority`` wins over ``provider``, so ``--provider`` also moves
    that provider to the front of the list (the rest stay as fallbacks).
    ``--model`` applies to whichever provider hai tries first: the head of
    ``provider_priority``, or in app mode (which ignores that list) ``provider``.
    """
    if provider:
        config['provider'] = provider
        priority = config.get('provider_priority')
        if priority:
            config['provider_priority'] = [provider] + [p for p in priority if p != provider]
    if model:
        if app_mode:
            first = config.get('provider') or 'ollama'
        else:
            first = (config.get('provider_priority') or [config.get('provider', 'ollama')])[0]
        providers_cfg = dict(config.get('providers') or {})
        providers_cfg[first] = dict(providers_cfg.get(first) or {})
        providers_cfg[first]['model'] = model
        config['providers'] = providers_cfg


def setup_probe_url(base_url: Optional[str]) -> str:
    """
    The Ollama URL the setup wizard should probe for ``base_url`` as typed:
    the same one hai will use, since loading the config expands ${VAR}.
    """
    from hai_sh.config import expand_env_vars

    return expand_env_vars(base_url or "").strip() or "http://localhost:11434"


def setup_url_is_empty(base_url: str) -> bool:
    """True when ``base_url`` as typed expands to nothing (an unset ${VAR})."""
    from hai_sh.config import expand_env_vars

    return not expand_env_vars(base_url).strip()


def choose_setup_ollama_model(base_url: str) -> Optional[str]:
    """
    Pick the Ollama model in the setup wizard: catalog models, installed ones
    first, then the consented download. Returns None if the user cancels.
    """
    from hai_sh import models as m
    from hai_sh.model_cli import consented_pull

    env = m.detect_environment(base_url, DEFAULT_OLLAMA_MODEL)
    try:
        catalog = m.load_catalog()
    except m.CatalogError:
        catalog = None

    if not env.running:
        # Still let them choose: only the download waits for Ollama.
        print()
        for line in model_flow.ollama_problem_lines(env):
            print(line)
        print("You can still choose the model now and download it once Ollama runs.")

    try:
        from hai_sh.config import load_config

        policy = m.effective_licence_policy(load_config(use_pydantic=False))
    except Exception:
        policy = m.effective_licence_policy(None)

    options = {}
    entries = catalog.recommended(policy) if catalog else []
    entries = sorted(entries, key=lambda e: m.find_installed(e.name, env.installed) is None)
    for e in entries:
        have = "installed" if m.find_installed(e.name, env.installed) else (
            f"{m.format_bytes(e.download_bytes)} download"
        )
        tag = "recommended" if e.role == "default" else e.role
        label = (
            f"{e.name} ({tag}): {m.percent(e.task_accuracy)} on hai's test, "
            f"{e.median_latency_s:g} s, {e.licence_name}, {have}"
        )
        options[label] = e.name
    other_installed = [
        x.name for x in (env.installed or []) if not (catalog and catalog.get(x.name))
    ]
    for name in other_installed:
        options[f"{name} (installed, untested with hai)"] = name
    other = "Another model (type its name)"
    choice = gum.choose(list(options) + [other], header="Choose the local model:")
    if not choice:
        return None
    if choice == other:
        typed = gum.input_text(placeholder="Model name", prompt_str="Model: ")
        if not typed:
            return None
        model = typed.strip()
    else:
        model = options[choice]

    if not env.running:
        print(f"hai will use {model}. Once Ollama runs, install it with: hai-model pull {shlex.quote(model)}")
        return model

    model_env = m.detect_environment(base_url, model)
    if not model_env.model_installed:
        print()
        consented_pull(model_env, model)
    return model


def _yaml_str(value: Any) -> str:
    """A YAML double-quoted scalar for ``value`` (a JSON string is one), so a
    quote or newline in an API key or a server-supplied model name can't break
    or add to the config."""
    import json

    return json.dumps(str(value), ensure_ascii=False)


def _write_setup_config(updates: dict) -> None:
    """Write setup wizard selections to config.yaml."""
    from hai_sh.init import get_config_path, init_hai_directory

    # Ensure directory exists
    init_hai_directory()

    config_path = get_config_path()

    provider = updates.get("provider", "ollama")

    # Keep the licence policy from an existing config; the wizard doesn't ask.
    policy = updates.get("licence_policy")
    if policy is None:
        from hai_sh import models as m

        try:
            from hai_sh.config import load_config

            policy = m.effective_licence_policy(
                load_config(config_path=config_path, use_pydantic=False)
            )
        except Exception:
            policy = m.DEFAULT_LICENCE_POLICY

    lines = [
        "# hai-sh configuration file",
        "# Generated by hai --setup",
        "",
        f'provider: {_yaml_str(provider)}',
        "",
        "providers:",
        "  openai:",
    ]

    if updates.get("openai_api_key"):
        lines.append(f'    api_key: {_yaml_str(updates["openai_api_key"])}')
    else:
        lines.append('    # api_key: "sk-..."')
    lines.append(f'    model: {_yaml_str(updates.get("openai_model", "gpt-4o-mini"))}')

    lines.extend([
        "",
        "  anthropic:",
    ])
    if updates.get("anthropic_api_key"):
        lines.append(f'    api_key: {_yaml_str(updates["anthropic_api_key"])}')
    else:
        lines.append('    # api_key: "sk-ant-..."')
    lines.append(f'    model: {_yaml_str(updates.get("anthropic_model", "claude-sonnet-5-5"))}')

    lines.extend([
        "",
        "  ollama:",
        f'    base_url: {_yaml_str(updates.get("ollama_base_url", "http://localhost:11434"))}',
        f'    model: {_yaml_str(updates.get("ollama_model", DEFAULT_OLLAMA_MODEL))}',
        '    format: "schema"',
        "    temperature: 0",
        "    think: false",
        "    options:",
        "      num_predict: 1024",
        "",
        "# Which local models hai recommends: \"any\", or \"commercial\" for",
        "# only models whose licence allows commercial use.",
        "models:",
        f'  licence_policy: {_yaml_str(policy)}',
        "",
        "context:",
        "  include_history: true",
        "  history_length: 10",
        "  include_env_vars: true",
        "  include_git_state: true",
        "",
        "output:",
        "  show_conversation: true",
        "  show_reasoning: true",
        "  use_colors: true",
    ])

    from hai_sh import models as m

    # Mode 600 from the start (it may hold API keys), replaced atomically,
    # and not while hai-model is changing the same file
    with m.config_lock(config_path):
        m.replace_private(config_path, "\n".join(lines) + "\n")


def run_history_search() -> int:
    """
    Search and display commands from hai history.

    Uses gum filter for fuzzy search when available.

    Returns:
        int: Exit code
    """
    from hai_sh.init import get_hai_dir
    import json

    history_dir = get_hai_dir() / "logs"
    if not history_dir.exists():
        print("No history found. Run some hai commands first!")
        return 0

    # Collect history entries from memory files
    commands = []
    memory_file = get_hai_dir() / "memory.json"
    if memory_file.exists():
        try:
            data = json.loads(memory_file.read_text())
            for entry in data.get("interactions", []):
                cmd = entry.get("command", "")
                if cmd:
                    commands.append(cmd)
        except (json.JSONDecodeError, KeyError):
            pass

    if not commands:
        print("No command history found yet.")
        return 0

    # Deduplicate while preserving order (most recent first)
    seen = set()
    unique_commands = []
    for cmd in reversed(commands):
        if cmd not in seen:
            seen.add(cmd)
            unique_commands.append(cmd)

    selected = gum.filter_list(unique_commands, placeholder="Search history...")
    if selected:
        print(f"\nSelected: {selected}")
        if gum.confirm("Execute this command?"):
            result = execute_command(selected)
            if result.success and result.stdout:
                print(result.stdout)
            elif not result.success:
                print(f"Command failed with exit code {result.exit_code}", file=sys.stderr)
                if result.stderr:
                    print(result.stderr, file=sys.stderr)
            return 0 if result.success else result.exit_code
    return 0


# Patterns that indicate a command could be destructive
DANGEROUS_COMMAND_PATTERNS = [
    "rm ",
    "rm -",
    "rmdir ",
    "mkfs",
    "dd if=",
    "chmod 777",
    "chmod -r",
    "chown -r",
    "> /dev/",
    "kill -9",
    "pkill",
    "reboot",
    "shutdown",
    "halt",
    "poweroff",
    "drop table",
    "drop database",
    "truncate ",
    "format ",
]


def _context_for_provider(context: dict, config: dict, provider_name: str) -> tuple:
    """
    The context and system prompt to send to ``provider_name``: without shell
    history if that provider may not get it (see prompt.history_allowed_for).
    For a provider chosen after the context was collected.
    """
    from hai_sh.prompt import history_allowed_for

    if "shell_history" in context and not history_allowed_for({**config, "provider": provider_name}):
        context = {k: v for k, v in context.items() if k != "shell_history"}
    return context, build_system_prompt(context)


def is_dangerous_command(command: str) -> bool:
    """Check if a command matches known dangerous patterns."""
    cmd_lower = command.lower()
    return any(pattern in cmd_lower for pattern in DANGEROUS_COMMAND_PATTERNS)


def print_output(text: str) -> None:
    """
    Print command output, using gum pager for long content.

    Uses pager when output exceeds terminal height and gum is available.
    Always prints directly when output is short or gum is unavailable.
    """
    if not text:
        return

    line_count = text.count("\n") + 1
    try:
        terminal_height = os.get_terminal_size().lines
    except (OSError, ValueError):
        terminal_height = 40  # Reasonable default

    if line_count > terminal_height and gum.has_gum() and gum._is_interactive():
        gum.page(text)
    else:
        print(text)


def _remember_in_session(memory_manager, query: str, command: str) -> None:
    """Record a request that wasn't run in session memory; never fails hai."""
    try:
        memory_manager.record_session_only(query, command)
        # Only the session changed; saving the other tiers would write back
        # what they held when this run started, over newer saves.
        if memory_manager.enabled and memory_manager.session_enabled:
            memory_manager.session.save()
            # The shell binding saves only here, so the size check runs here too
            if memory_manager._cleanup_due():
                memory_manager.cleanup_old_memory()
    except Exception as e:  # memory is a convenience; the answer was given
        _logger.debug("Could not save session memory: %s", e)


def main():
    """Main entry point for the hai CLI."""
    debug_mode = "--debug" in sys.argv

    try:
        # Initialize ~/.hai/ directory structure on first run
        success, error = init_hai_directory()
        if not success and error:
            # Only show warning, don't fail - might already exist
            if debug_mode:
                handle_init_error(error)

        # Parse arguments
        parser = create_parser()
        args = parser.parse_args()

        if args.suggest_only:
            # The shell binding without gum reads stderr with the JSON, so a
            # Python warning printed now would break the reply.
            import warnings

            warnings.simplefilter("ignore")

        # Handle --setup wizard
        if args.setup:
            return run_setup_wizard()

        # Handle --history search
        if args.history:
            return run_history_search()

        # If no query provided, show help
        if not args.query:
            parser.print_help()
            return 0

        # Join query into single string
        user_query = ' '.join(args.query)

        # Set NO_COLOR environment variable if --no-color flag is set
        if args.no_color:
            os.environ['NO_COLOR'] = '1'

        # Check if app mode should be used (--app-mode flag or HAI_APP_MODE env var)
        if is_app_mode(args.app_mode):
            # Load and validate config for app mode
            config_path = Path(args.config) if args.config else None
            try:
                config_dict = load_config(config_path=config_path, use_pydantic=False)
                # load_config keeps its warnings in the dict; the schema forbids
                # extra keys, so take them out and show them (#92)
                for warning in config_dict.pop("_warnings", []):
                    print(f"Config warning: {warning}", file=sys.stderr)
                apply_cli_overrides(config_dict, args.provider, args.model, app_mode=True)
                # After the overrides, so --model/--provider can clear it
                retired = retired_model_notice(config_dict, app_mode=True, config_path=config_path)
                if retired:
                    print(f"Config warning: {retired}", file=sys.stderr)
                # Repair bad context/memory values as the standard CLI does
                for warning in check_context_and_memory(config_dict):
                    print(warning, file=sys.stderr)
                validated_config, _warnings = validate_config_dict(config_dict)
                return run_app_mode(validated_config, user_query)
            except ConfigLoadError as e:
                handle_config_error(str(e))
                return 1
            except Exception as e:
                handle_config_error(str(e))
                return 1

        # Load configuration for standard mode
        config_path = Path(args.config) if args.config else None
        try:
            config = load_config(config_path=config_path, use_pydantic=False)
        except ConfigLoadError as e:
            handle_config_error(str(e))
            return 1

        apply_cli_overrides(config, args.provider, args.model)

        # Bad context/memory values fall back to their defaults; say so
        # (not with --suggest-only: the shell binding reads stderr too)
        for warning in check_context_and_memory(config):
            if not args.suggest_only:
                print(warning, file=sys.stderr)

        # A retired Anthropic model fails every request; say so up front when
        # Anthropic may be used this run (after the overrides, as app mode does)
        retired = retired_model_notice(config, config_path=config_path)
        if retired and not args.suggest_only:
            print(f"Config warning: {retired}", file=sys.stderr)

        # Once: tell v0.1.4 users who still run llama3.2 that the default moved
        model_flow.maybe_show_old_default_notice(config, args.suggest_only, config_path)

        # Initialize memory manager
        memory_manager = MemoryManager(config)
        memory_manager.load_all()
        if debug_mode:
            stats = memory_manager.get_memory_stats()
            disk = stats["disk_bytes"]
            print(
                f"Debug: memory: {stats['session_count']} session interactions,"
                f" {stats['session_files']} session files, {stats['preference_patterns']}"
                f" preferences; ~/.hai uses {disk['total'] // 1024} KB of"
                f" {stats['limit_bytes'] // (1024 * 1024)} MB",
                file=sys.stderr,
            )

        # Determine color settings for status messages
        use_colors = should_use_color() and not args.no_color
        if use_colors:
            WARN = "\033[93m"  # Yellow
            SUCCESS = "\033[92m"  # Green
            RESET = "\033[0m"
        else:
            WARN = SUCCESS = RESET = ""

        # Define fallback callback for user feedback
        def handle_fallback(failed_provider: str, error: str, next_provider: str):
            """Print fallback message when switching providers."""
            if args.suggest_only:
                return  # the shell binding reads stdout and stderr as one stream
            # Truncate error message if too long
            short_error = error[:50] + "..." if len(error) > 50 else error
            print(
                f"{WARN}Provider '{failed_provider}' unavailable ({short_error}), "
                f"trying '{next_provider}'...{RESET}",
                file=sys.stderr
            )

        # Get LLM provider using fallback chain
        try:
            result = get_available_provider(
                config,
                debug_mode=debug_mode,
                on_fallback=handle_fallback
            )
            provider = result.provider
            provider_name = result.provider_name

            # Report successful provider selection if fallback occurred
            if result.had_fallback and not args.suggest_only:
                print(
                    f"{SUCCESS}Using provider '{provider_name}'{RESET}",
                    file=sys.stderr
                )

        except ConfigLoadError as e:
            chain = config.get('provider_priority') or [config.get('provider', 'ollama')]
            lines = model_flow.ollama_unavailable_lines(config) if 'ollama' in chain else None
            if lines is None:
                if args.suggest_only and retired:
                    # The bindings may drop stderr; the JSON is all they show.
                    print(model_flow.suggest_only_json(f"{retired} {e}", config_path))
                    return model_flow.SUGGEST_ONLY_NO_ANSWER
                handle_provider_error(str(e))
                return 1
            if args.suggest_only:
                # The shell integration shows only this JSON, so a retired
                # Anthropic model the fallback skipped must be named here too.
                shown = ([retired] if retired else []) + lines
                print(model_flow.suggest_only_json(
                    model_flow.ollama_unavailable_message(shown), config_path
                ))
                return model_flow.SUGGEST_ONLY_NO_ANSWER
            if len(chain) > 1:
                handle_provider_error(str(e))
            if not model_flow.is_interactive():
                for line in lines:
                    print(line, file=sys.stderr)
                return 1
            choice = model_flow.ollama_unavailable_flow(config, lines, config_path)
            if choice is None:
                return 1
            provider, provider_name = choice

        # Collect context using smart context injection (memory, shell
        # history, enhanced git, relevance filtering), sized for the provider
        # that will answer
        budget_report: dict = {}
        context = collect_context(
            config={**config, "provider": provider_name, "provider_priority": [provider_name]},
            query=user_query,
            memory_manager=memory_manager,
            report=budget_report,
        )
        if not args.suggest_only:  # the shell binding reads stderr with stdout
            for line in budget_warnings(budget_report, debug=debug_mode):
                print(line, file=sys.stderr)

        # Build system prompt with context
        system_prompt = build_system_prompt(context)

        # Generate command using LLM
        if debug_mode:
            print(f"Debug: Using {provider_name} provider", file=sys.stderr)
            print(f"Debug: Query: {user_query}", file=sys.stderr)
            print(f"Debug: System prompt: {system_prompt[:100]}...", file=sys.stderr)

        def generate(llm_provider):
            kwargs = dict(
                provider=llm_provider,
                prompt=user_query,
                context=context,
                max_retries=3,
                system_prompt=system_prompt,
            )
            if args.suggest_only:
                # No spinner: without gum, the shell binding captures stderr
                # together with stdout and must get nothing but the JSON.
                return generate_with_retry(**kwargs)
            return gum.spin("hai is thinking...", generate_with_retry, **kwargs)

        try:
            try:
                response = generate(provider)
            except OllamaModelNotFoundError as e:
                if args.suggest_only:
                    print(model_flow.suggest_only_json(
                        model_flow.missing_model_message(e.model, config_path),
                        config_path,
                        model=e.model,
                    ))
                    return model_flow.SUGGEST_ONLY_NO_ANSWER
                if not model_flow.is_interactive():
                    handle_provider_error(
                        f"Model '{e.model}' isn't installed in Ollama.",
                        model_flow.missing_model_hint(e.model, config_path),
                    )
                    return 1
                choice = model_flow.missing_model_flow(config, e.model, config_path)
                if choice is None:
                    return 1
                provider, provider_name = choice
                # The flow can switch to a cloud provider; the context was
                # collected for Ollama (#107).
                context, system_prompt = _context_for_provider(context, config, provider_name)
                response = generate(provider)
        except OllamaModelNotFoundError as e:
            handle_provider_error(
                f"Model '{e.model}' isn't installed in Ollama.",
                f"Run: {model_flow.hai_model_command('pull ' + shlex.quote(e.model), config_path)}",
            )
            return 1
        except Exception as e:
            handle_provider_error(f"Failed to generate command: {e}")
            return 1

        # Extract fields from response
        explanation = response.get('explanation', 'No explanation provided')
        command = response.get('command', '')  # May be empty for question mode
        confidence = response.get('confidence', 0)

        # Handle --suggest-only mode (for shell integration)
        if args.suggest_only:
            import json
            output = {
                "conversation": explanation,
                "command": command,
                "confidence": confidence
            }
            print(json.dumps(output))
            # The shell binding puts the command on the line for the user to
            # run; the session remembers what was asked and suggested.
            _remember_in_session(memory_manager, user_query, command)
            return 0

        # Determine color settings
        use_colors = should_use_color()
        if use_colors:
            GREEN = "\033[92m"
            YELLOW = "\033[93m"
            RED = "\033[91m"
            RESET = "\033[0m"
            BOLD = "\033[1m"
        else:
            GREEN = YELLOW = RED = RESET = BOLD = ""

        # Color code confidence
        if confidence >= 80:
            conf_color = GREEN
        elif confidence >= 60:
            conf_color = YELLOW
        else:
            conf_color = RED

        # Check if this is question mode (no command) or command mode
        if not command:
            # Question Mode: Display explanation without command execution
            print(f"\n{explanation}")
            print(f"\n{BOLD}Confidence:{RESET} {conf_color}{confidence}%{RESET}")
            _remember_in_session(memory_manager, user_query, "")
            return 0

        # Command Mode: Execute-first display with optional auto-execute
        # Get execution settings
        show_explanation_mode = config.get('execution', {}).get('show_explanation', 'collapsed')

        # A command that fails the allow-list is still offered, but hai shows
        # why and always asks first, even with --yes (#134).
        allowed, not_allowed_why = validate_command(command)

        # Determine if we should auto-execute
        # CLI flags override config: --yes forces auto-execute, --confirm forces confirmation
        if not allowed:
            auto_exec = False
        elif args.yes:
            auto_exec = True
        elif args.confirm:
            auto_exec = False
        else:
            auto_exec = should_auto_execute(confidence, config)
            if auto_exec:
                # Confidence alone isn't enough (#126): only pure readers
                # whose files exist run without asking.
                from hai_sh.autorun import auto_run_check

                runnable, why = auto_run_check(command)
                if not runnable:
                    print(f"\n{gum.warn('Asking first: ' + why)}")
                    auto_exec = False

        # Check for dangerous commands — override auto-execute to require confirmation
        if auto_exec and is_dangerous_command(command):
            print(f"\n{gum.warn('This command may modify or delete data')}")
            auto_exec = False  # Force confirmation for dangerous commands

        if auto_exec:
            # Auto-execute: Show command, execute immediately, then show collapsed explanation
            print(f"\n{BOLD}${RESET} {GREEN}{command}{RESET}")
            result = execute_command(command)

            # Display result (use pager for long output)
            if result.success:
                if result.stdout:
                    print_output(result.stdout)
            else:
                print(f"{RED}Command failed with exit code {result.exit_code}{RESET}")
                if result.stderr:
                    print(f"{RED}Error: {result.stderr}{RESET}")

            # Update memory with interaction
            memory_manager.update_memory(
                query=user_query,
                command=command,
                result=result.stdout if result.success else result.stderr,
                success=result.success
            )
            memory_manager.save_all()

            # Show explanation based on config
            if show_explanation_mode == 'expanded':
                print(f"\n{BOLD}Explanation:{RESET} {explanation}")
                print(f"{BOLD}Confidence:{RESET} {conf_color}{confidence}%{RESET}")
            elif show_explanation_mode == 'collapsed':
                collapsed = format_collapsed_explanation(explanation, use_colors)
                print(f"\n{collapsed} {conf_color}({confidence}%){RESET}")
            # 'hidden' mode: don't show explanation at all

            return 0 if result.success else result.exit_code

        else:
            # Manual confirmation required: Show explanation first, then ask
            # Use gum styled output for explanation when available
            styled_explanation = gum.styled(
                explanation,
                border="rounded",
                border_foreground="39",
                padding="0 1",
            )
            print(f"\n{styled_explanation}")
            if not allowed:
                print(f"\n{gum.warn('Asking first, this command is outside the allow-list: ' + not_allowed_why)}")
            print(f"\n{BOLD}Command:{RESET} {GREEN}{command}{RESET}")
            print(f"{BOLD}Confidence:{RESET} {conf_color}{confidence}%{RESET}")

            action, final_command = get_user_confirmation(command)
            if action == "cancel":
                print("\nCommand execution cancelled")
                return 0

            # Execute command (may have been edited)
            print("\nExecuting...\n")
            result = execute_command(final_command)

            # Display result (use pager for long output)
            if result.success:
                if result.stdout:
                    print_output(result.stdout)
            else:
                print(f"{RED}Command failed with exit code {result.exit_code}{RESET}")
                if result.stderr:
                    print(f"{RED}Error: {result.stderr}{RESET}")

            # Update memory with interaction
            memory_manager.update_memory(
                query=user_query,
                command=final_command,
                result=result.stdout if result.success else result.stderr,
                success=result.success
            )
            memory_manager.save_all()

            return 0 if result.success else result.exit_code

    except KeyboardInterrupt:
        print("\n\nInterrupted by user", file=sys.stderr)
        return 130  # Standard exit code for Ctrl+C

    except ConfigError as e:
        handle_config_error(str(e))
        return 1

    except ProviderError as e:
        handle_provider_error(str(e))
        return 1

    except Exception as e:
        if debug_mode:
            # Show full traceback in debug mode
            import traceback
            traceback.print_exc()
        else:
            print_error(
                "Unexpected Error",
                str(e),
                "Run with --debug for more information."
            )
        return 1


if __name__ == "__main__":
    sys.exit(main())
