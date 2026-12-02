from __future__ import annotations

from pathlib import Path

from workana_monitor.cli import build_parser
from workana_monitor.config import load_config


def test_default_project_config_yaml_is_valid() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    cfg = load_config(repo_root / "config.yaml")

    assert len(cfg.searches) == 2
    assert cfg.filters.max_bids == 10
    assert "c#" in cfg.filters.include_keywords
    assert ".net" in cfg.filters.include_keywords
    assert "wordpress" in cfg.filters.exclude_keywords
    assert "1xbet" in cfg.filters.exclude_keywords
    assert cfg.seed_on_first_run is True
    assert cfg.poll_interval_seconds == 300
    assert cfg.poll_jitter_seconds == 30


def test_cli_flags_parse() -> None:
    parser = build_parser()
    args = parser.parse_args(["--config", "custom.yaml", "--once", "--dry-run"])
    assert args.config == "custom.yaml"
    assert args.once is True
    assert args.dry_run is True
    assert args.test_telegram is False

    tg_args = parser.parse_args(["--test-telegram"])
    assert tg_args.test_telegram is True
