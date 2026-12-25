from __future__ import annotations

from pathlib import Path

from workana_monitor.cli import build_parser
from workana_monitor.config import load_config


def test_default_project_config_yaml_is_valid() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    cfg = load_config(repo_root / "config.yaml")

    sources = {s.source for s in cfg.searches}
    assert sources == {"workana", "himalayas", "remoteok", "weworkremotely", "getonboard", "linkedin"}
    assert len(cfg.searches) == 12
    assert cfg.filters.max_bids == 10
    assert "c#" in cfg.filters.include_keywords
    assert ".net" in cfg.filters.include_keywords
    assert "wordpress" in cfg.filters.exclude_keywords
    assert "1xbet" in cfg.filters.exclude_keywords
    assert cfg.seed_on_first_run is True
    assert cfg.poll_interval_seconds == 300
    assert cfg.poll_jitter_seconds == 30

    himalayas_search = next(s for s in cfg.searches if s.source == "himalayas")
    himalayas_filters = cfg.effective_filters(himalayas_search)
    assert himalayas_filters.require_include_match is True
    assert himalayas_filters.require_remote is True
    assert himalayas_filters.check_remote_limits is True
    assert himalayas_filters.exclude_on_call is True
    assert ".net" in himalayas_filters.core_keywords
    assert "kafka" in himalayas_filters.include_keywords
    assert "dba" in himalayas_filters.exclude_title_keywords
    assert "latam" in himalayas_filters.allowed_locations
    assert "argentina" in himalayas_filters.allowed_locations
    assert "remote" not in himalayas_filters.allowed_locations

    workana_searches = [s for s in cfg.searches if s.source == "workana"]
    assert len(workana_searches) == 2
    for ws in workana_searches:
        wf = cfg.effective_filters(ws)
        assert wf.require_verified_payment is True
        assert wf.require_include_match is True
        assert wf.min_budget_usd == 1000
        assert wf.min_client_rating == 4.0
        assert "next.js" in wf.exclude_keywords
        assert "nextjs" in wf.exclude_keywords


def test_linkedin_cordoba_and_hybrid_config_yaml() -> None:
    from workana_monitor.config import apply_web_config, export_web_config

    repo_root = Path(__file__).resolve().parents[1]
    cfg = load_config(repo_root / "config.yaml")

    li_ar = next(s for s in cfg.searches if "Remoto / Híbrido (Argentina)" in s.name)
    li_cba = next(s for s in cfg.searches if "Presencial (Córdoba)" in s.name)
    li_latam = next(s for s in cfg.searches if "LATAM" in s.name)

    for s in (li_ar, li_cba):
        fc = cfg.effective_filters(s)
        assert fc.require_remote is True
        assert fc.allow_hybrid is True
        assert fc.onsite_allowed_locations == ("cordoba",)

    latam_fc = cfg.effective_filters(li_latam)
    assert latam_fc.require_remote is True
    assert latam_fc.allow_hybrid is False
    assert latam_fc.onsite_allowed_locations == ()

    exported = export_web_config(cfg)
    reloaded = apply_web_config(cfg, exported)
    assert reloaded.source_filters["linkedin"].allow_hybrid is True
    assert reloaded.source_filters["linkedin"].onsite_allowed_locations == ("cordoba",)


def test_cli_flags_parse() -> None:
    parser = build_parser()
    args = parser.parse_args(["--config", "custom.yaml", "--once", "--dry-run"])
    assert args.config == "custom.yaml"
    assert args.once is True
    assert args.dry_run is True
    assert args.test_telegram is False

    tg_args = parser.parse_args(["--test-telegram"])
    assert tg_args.test_telegram is True
