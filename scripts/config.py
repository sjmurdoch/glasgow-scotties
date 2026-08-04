"""Configuration loading shared by the pipeline scripts.

Settings come from three places, each overriding the one before it:
TOML file, then environment variable, then command-line option. A setting
declared once here is automatically available in all three forms.
"""

from __future__ import annotations

import argparse
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ENV_PREFIX = "SCOTTIES"
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "config.toml"


@dataclass(frozen=True)
class Setting:
    """One configuration value, addressable as TOML, env var, or CLI flag."""

    section: str
    name: str
    parse: Callable[[str], Any]
    help: str

    @property
    def env_var(self) -> str:
        return f"{ENV_PREFIX}_{self.section}_{self.name}".upper()

    @property
    def cli_flag(self) -> str:
        return f"--{self.section}-{self.name}".replace("_", "-")

    @property
    def dest(self) -> str:
        return f"{self.section}_{self.name}"


SETTINGS = [
    Setting("source", "markers_url", str, "WP Go Maps REST endpoint for trail markers"),
    Setting("source", "trail_url", str, "Art trail listing page, used to cross-check coverage"),
    Setting("source", "timeout_seconds", float, "HTTP timeout for source requests"),
    Setting("osrm", "base_url", str, "Base URL of the OSRM routing server"),
    Setting("osrm", "profile", str, "OSRM routing profile (foot, bike, car)"),
    Setting("osrm", "max_table_size", int, "Maximum coordinates per OSRM table request"),
    Setting("osrm", "rate_limit_seconds", float, "Delay between OSRM requests"),
    Setting("output", "data_dir", str, "Directory to write generated JSON data into"),
]


class Config:
    """Resolved settings, reachable as ``config.osrm_profile`` and friends."""

    def __init__(self, values: dict[str, Any]) -> None:
        self._values = values

    def __getattr__(self, item: str) -> Any:
        try:
            return self._values[item]
        except KeyError:
            raise AttributeError(item) from None

    @property
    def data_dir(self) -> Path:
        path = Path(self.output_data_dir)
        return path if path.is_absolute() else REPO_ROOT / path

    def describe(self) -> str:
        return "\n".join(f"  {key} = {value!r}" for key, value in sorted(self._values.items()))


def build_parser(description: str) -> argparse.ArgumentParser:
    """An argument parser exposing every setting as an optional flag."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to the TOML config file (default: {DEFAULT_CONFIG_PATH.name})",
    )
    for setting in SETTINGS:
        parser.add_argument(
            setting.cli_flag,
            dest=setting.dest,
            default=None,
            help=f"{setting.help} [env: {setting.env_var}]",
        )
    return parser


def load(args: argparse.Namespace) -> Config:
    """Merge TOML, environment, and parsed CLI arguments into a Config."""
    toml_data: dict[str, Any] = {}
    if args.config and Path(args.config).exists():
        with open(args.config, "rb") as handle:
            toml_data = tomllib.load(handle)

    values: dict[str, Any] = {}
    for setting in SETTINGS:
        raw = toml_data.get(setting.section, {}).get(setting.name)
        env_value = os.environ.get(setting.env_var)
        if env_value is not None:
            raw = env_value
        cli_value = getattr(args, setting.dest, None)
        if cli_value is not None:
            raw = cli_value
        if raw is None:
            raise SystemExit(
                f"Missing setting {setting.section}.{setting.name}: set it in the config "
                f"file, {setting.env_var}, or {setting.cli_flag}"
            )
        values[setting.dest] = setting.parse(raw) if isinstance(raw, str) else raw

    return Config(values)
