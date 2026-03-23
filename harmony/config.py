"""Config: preferred LLM backend, auto-resolve rules, file type overrides."""

import json
import os
from typing import Optional


DEFAULT_CONFIG = {
    "ai_backend": "openai",
    "openai_model": "gpt-4o-mini",
    "anthropic_model": "claude-sonnet-4-5-20250514",
    "ollama_model": "llama3",
    "ollama_url": "http://localhost:11434",
    "auto_resolve": {
        "whitespace": True,
        "formatting": True,
        "comments": True,
        "imports": True,
        "package_deps": True,
        "config_keys": True,
    },
    "file_overrides": {
        "*.lock": {"strategy": "theirs", "reason": "Lock files should come from the latest version"},
        "*.min.js": {"strategy": "theirs", "reason": "Minified files should be regenerated"},
        "*.min.css": {"strategy": "theirs", "reason": "Minified files should be regenerated"},
    },
}

CONFIG_FILENAME = ".harmony.json"


def find_config_path(start_dir: Optional[str] = None) -> Optional[str]:
    """Find .harmony.json by walking up from start_dir."""
    current = start_dir or os.getcwd()

    while True:
        config_path = os.path.join(current, CONFIG_FILENAME)
        if os.path.exists(config_path):
            return config_path

        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent

    # Also check home directory
    home_config = os.path.join(os.path.expanduser("~"), CONFIG_FILENAME)
    if os.path.exists(home_config):
        return home_config

    return None


def load_config(start_dir: Optional[str] = None) -> dict:
    """Load configuration, merging defaults with user config.

    Config is loaded from:
    1. Default values
    2. .harmony.json in project or home directory
    3. Environment variables (HARMONY_AI_BACKEND, etc.)
    """
    config = dict(DEFAULT_CONFIG)

    # Load from file
    config_path = find_config_path(start_dir)
    if config_path:
        try:
            with open(config_path) as f:
                user_config = json.load(f)
            _deep_merge(config, user_config)
        except (json.JSONDecodeError, IOError):
            pass

    # Environment variable overrides
    env_mappings = {
        "HARMONY_AI_BACKEND": "ai_backend",
        "HARMONY_OPENAI_MODEL": "openai_model",
        "HARMONY_ANTHROPIC_MODEL": "anthropic_model",
        "HARMONY_OLLAMA_MODEL": "ollama_model",
        "HARMONY_OLLAMA_URL": "ollama_url",
    }

    for env_key, config_key in env_mappings.items():
        value = os.environ.get(env_key)
        if value:
            config[config_key] = value

    return config


def save_config(config: dict, path: Optional[str] = None) -> str:
    """Save configuration to file.

    Returns path where config was saved.
    """
    if not path:
        path = os.path.join(os.getcwd(), CONFIG_FILENAME)

    with open(path, "w") as f:
        json.dump(config, f, indent=2)

    return path


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep merge override into base (modifies base in place)."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def get_file_override(file_path: str, config: Optional[dict] = None) -> Optional[dict]:
    """Check if a file has a configured override strategy.

    Returns override dict with 'strategy' and 'reason', or None.
    """
    if not config:
        config = load_config()

    overrides = config.get("file_overrides", {})
    filename = os.path.basename(file_path)

    for pattern, override in overrides.items():
        # Simple glob matching
        if pattern.startswith("*."):
            ext = pattern[1:]
            if filename.endswith(ext):
                return override
        elif pattern == filename:
            return override

    return None
