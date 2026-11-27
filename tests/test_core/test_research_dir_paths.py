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
