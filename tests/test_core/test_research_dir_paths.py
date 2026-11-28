"""Regression tests: every CLI path must honor the configured ``research_dir``.

Before this fix several code paths hardcoded ``<vault>/research/`` — raw PDF and
asset writes, the default claims-ingest scan, lint, citecheck and the run
verify gate. A vault configured with ``research_dir = "research-v2"`` had raw
files land outside its research directory, ``claims ingest`` (no paths) find
nothing, and ``run verify`` look for the final report in a directory that does
not exist. These tests pin the configured directory as the single source of
truth and keep a decoy under the legacy hardcoded path to prove it is ignored.
"""

from __future__ import annotations

from pathlib import Path

from hyperresearch.core.claims import default_claims_dirs
from hyperresearch.core.runs import init_run, verify_run
from hyperresearch.core.vault import Vault

TAG = "topic-abc123"


def _use_custom_research_dir(vault: Vault, name: str = "research-v2") -> Path:
    vault.config.research_dir = name
    research_dir = vault.root / name
    (research_dir / "notes").mkdir(parents=True, exist_ok=True)
    return research_dir


def test_run_workspace_is_created_under_configured_research_dir(tmp_vault):
    # The fixture's Vault.init already scaffolded the default research/ tree;
    # what matters is where NEW run artifacts go once research_dir is changed.
    research_dir = _use_custom_research_dir(tmp_vault)

    init_run(tmp_vault, TAG, profile="light")

    assert (research_dir / "runs" / TAG / "run.json").is_file()
    assert not (tmp_vault.root / "research" / "runs" / TAG).exists()


def test_default_claims_scan_follows_configured_research_dir(tmp_vault):
    research_dir = _use_custom_research_dir(tmp_vault)
    init_run(tmp_vault, TAG, profile="light")
    run_temp = research_dir / "runs" / TAG / "temp"
    run_temp.mkdir(parents=True, exist_ok=True)

    # Decoy under the legacy hardcoded path: must not be scanned.
    legacy_temp = tmp_vault.root / "research" / "runs" / TAG / "temp"
    legacy_temp.mkdir(parents=True, exist_ok=True)
    (legacy_temp / "claims-decoy.json").write_text("[]", encoding="utf-8")

    assert default_claims_dirs(tmp_vault, TAG) == [run_temp]
    untagged = default_claims_dirs(tmp_vault)
    assert research_dir / "temp" in untagged
    assert legacy_temp not in untagged
    assert all(tmp_vault.root / "research" not in d.parents for d in untagged)


def test_run_verify_finds_report_under_configured_research_dir(tmp_vault):
    research_dir = _use_custom_research_dir(tmp_vault)
    init_run(tmp_vault, TAG, profile="light")

    # A report placed ONLY under the legacy hardcoded path is invisible.
    legacy_notes = tmp_vault.root / "research" / "notes"
    legacy_notes.mkdir(parents=True, exist_ok=True)
    (legacy_notes / f"final_report_{TAG}.md").write_text("# legacy\n", encoding="utf-8")
    report_exists = {c["name"]: c["ok"] for c in verify_run(tmp_vault, TAG)["checks"]}
    assert report_exists["report-exists"] is False

    # The same report under the configured directory satisfies the gate check.
    (research_dir / "notes" / f"final_report_{TAG}.md").write_text("# real\n", encoding="utf-8")
    report_exists = {c["name"]: c["ok"] for c in verify_run(tmp_vault, TAG)["checks"]}
    assert report_exists["report-exists"] is True


# --------------------------------------------------------------------------
# Prompt text, not just file I/O: installed skills and agent prompts spell
# vault-relative paths as `research/runs/...`. Those prompts are what the
# orchestrator and every subagent read, so if they keep saying `research/`
# a subagent writes its artifacts into a second, unwanted tree.
# --------------------------------------------------------------------------


def _write_config_research_dir(vault: Vault, name: str) -> Path:
    vault.config.research_dir = name
    vault.config.save(vault.hyperresearch_dir / "config.toml")
    research_dir = vault.root / name
    (research_dir / "notes").mkdir(parents=True, exist_ok=True)
    return research_dir


def test_apply_research_dir_is_noop_for_default_layout():
    from hyperresearch.core.render import apply_research_dir

    text = "write to research/runs/<vault_tag>/temp/claims-<note-id>.json"
    assert apply_research_dir(text, "research") == text
    assert apply_research_dir(text, "") == text


def test_apply_research_dir_rewrites_vault_paths_but_not_package_paths():
    from hyperresearch.core.render import apply_research_dir

    text = (
        "research/runs/<vault_tag>/query.md and research/notes/final_report_x.md; "
        "run /Users/me/.src-code/hyperresearch/.venv/bin/hyperresearch fetch; "
        "the hyperresearch/runs/ tree and .hyperresearch/config.toml stay put."
    )
    out = apply_research_dir(text, "research-v3")

    assert "research-v3/runs/<vault_tag>/query.md" in out
    assert "research-v3/notes/final_report_x.md" in out
    assert ".src-code/hyperresearch/.venv/bin/hyperresearch fetch" in out
    assert "the hyperresearch/runs/ tree" in out
    assert ".hyperresearch/config.toml stay put" in out
    # Only the package path keeps the substring; no bare vault path survives.
    assert out.count("research/runs/") == 1


def test_render_context_exposes_configured_research_dir(tmp_vault):
    from hyperresearch.core.render import build_render_context

    config_path = tmp_vault.hyperresearch_dir / "config.toml"
    assert build_render_context(config_path)["research_dir"] == "research"

    _write_config_research_dir(tmp_vault, "research-v3")
    assert build_render_context(config_path)["research_dir"] == "research-v3"
    # No config at all -> the default layout, never a crash.
    assert build_render_context(None)["research_dir"] == "research"


def test_installed_skill_prompts_point_at_the_configured_dir(tmp_vault):
    from hyperresearch.core.hooks import _render_installed, _set_render_state

    config_path = tmp_vault.hyperresearch_dir / "config.toml"
    _write_config_research_dir(tmp_vault, "research-v3")
    _set_render_state("full", config_path)
    try:
        rendered = _render_installed(
            "Write to research/runs/<vault_tag>/temp/claims-<note-id>.json "
            "and read research/notes/final_report_<vault_tag>.md."
        )
    finally:
        _set_render_state("full", None)

    assert "research-v3/runs/<vault_tag>/temp/claims-" in rendered
    assert "research-v3/notes/final_report_<vault_tag>.md" in rendered
    assert "research/runs/" not in rendered
    assert "research/notes/" not in rendered


def test_agent_docs_blurb_points_at_the_configured_dir(tmp_vault):
    from hyperresearch.core.agent_docs import inject_agent_docs

    _write_config_research_dir(tmp_vault, "research-v3")
    inject_agent_docs(tmp_vault.root, platform="claude")

    claude_md = (tmp_vault.root / "CLAUDE.md").read_text(encoding="utf-8")
    assert "research-v3/notes/final_report_" in claude_md
    assert "research-v3/" in claude_md
    assert "`research/`" not in claude_md
