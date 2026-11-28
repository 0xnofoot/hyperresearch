"""Prompt-template rendering — profile values into skill/agent prompts.

Skill files and agent prompt bodies are Jinja templates with NON-STANDARD
delimiters, because the prompts themselves legitimately contain `{{ ... }}`
(spawn-template placeholders like `{{paste research/query-<vault_tag>.md}}`)
and `{ ... }` (JSON examples):

    variables:  << p.source_min >>
    blocks:     <% if ... %> ... <% endif %>
    comments:   <# ... #>

Context exposed to templates:
    p          — the primary profile (default: full)
    <name>     — every available profile by name (e.g. `full`, `light`),
                 so tier tables can reference both tiers in one file.
    platform   — the agent runtime being installed for: "claude" (Claude
                 Code) or "codex" (OpenAI Codex CLI). See core/platforms.py.
    research_dir — the vault's configured `[vault] research_dir` (default
                 "research"). Prompt prose spells vault-relative paths as
                 `research/runs/...`, `research/notes/...`, etc.; installers
                 rewrite that prefix through `apply_research_dir()` so a vault
                 configured with `research_dir = "research-v3"` gets prompts
                 that match its actual layout instead of creating a second
                 `research/` tree beside it.

Filters:
    dash    — join a (low, high) range with an en dash (U+2013)
    hyphen  — join a (low, high) range with a hyphen: (1, 2) -> "1-2"

Rendering is STRICT: an unknown variable raises instead of silently emitting
an empty string — a typo in a template must fail the install/tests, not ship
a prompt with a hole in it.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, StrictUndefined

from hyperresearch.core.profiles import list_profiles, resolve_profile

EN_DASH = "–"

# Vault-relative `<research_dir>/…` prefixes in prompt prose. The lookbehind
# keeps `hyperresearch/…`, `myresearch/…` and `src/hyperresearch/…` untouched —
# only a directory named exactly `research` that starts a path is rewritten.
_RESEARCH_DIR_RE = re.compile(r"(?<![A-Za-z0-9_])research/")


def apply_research_dir(text: str, research_dir: str = "research") -> str:
    """Rewrite vault-relative `research/…` paths to the configured research dir.

    A no-op for the default layout (``research_dir == "research"``), so prompts
    rendered against a default vault are byte-identical to before.
    """
    if not research_dir or research_dir == "research":
        return text
    return _RESEARCH_DIR_RE.sub(f"{research_dir.rstrip('/')}/", text)


def _dash(value) -> str:
    low, high = value
    return f"{low}{EN_DASH}{high}"


def _hyphen(value) -> str:
    low, high = value
    return f"{low}-{high}"


def prompt_env() -> Environment:
    env = Environment(
        variable_start_string="<<",
        variable_end_string=">>",
        block_start_string="<%",
        block_end_string="%>",
        comment_start_string="<#",
        comment_end_string="#>",
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        autoescape=False,
    )
    env.filters["dash"] = _dash
    env.filters["hyphen"] = _hyphen
    return env


def build_render_context(
    config_path: Path | None = None,
    primary: str = "full",
    platform: str = "claude",
) -> dict[str, Any]:
    """Resolve every available profile; expose each by name plus `p` (primary).

    `platform` selects the agent runtime the prompts are rendered for.
    `research_dir` is the vault's configured `[vault] research_dir`, so prompt
    prose and file paths stay in sync with a vault that renamed its research
    directory.
    """
    from hyperresearch.core.config import VaultConfig
    from hyperresearch.core.platforms import check_platform

    profiles = {name: resolve_profile(name, config_path) for name in list_profiles(config_path)}
    if primary not in profiles:
        # resolve_profile raises a helpful error for unknown names
        profiles[primary] = resolve_profile(primary, config_path)
    research_dir = "research"
    if config_path is not None:
        research_dir = VaultConfig.load(config_path).research_dir or "research"
    return {
        "p": profiles[primary],
        **profiles,
        "platform": check_platform(platform),
        "research_dir": research_dir,
    }


def render_prompt(text: str, context: dict[str, Any]) -> str:
    """Render one prompt template with the given profile context."""
    return prompt_env().from_string(text).render(**context)


def render_header(profile_name: str, version: str) -> str:
    """Provenance comment for installed (rendered) prompt files.

    Inserted AFTER the YAML frontmatter block — a comment before the opening
    `---` would break frontmatter parsing.
    """
    return (
        f"<!-- rendered from profile \"{profile_name}\" (hyperresearch {version}) "
        "— edit the profile or the package template, not this file -->"
    )


def insert_after_frontmatter(content: str, line: str) -> str:
    """Insert `line` on its own line after the closing frontmatter delimiter.

    If the content has no leading frontmatter, prepend the line.
    """
    if content.startswith("---"):
        end = content.find("\n---", 3)
        if end != -1:
            insert_at = content.find("\n", end + 1)
            if insert_at != -1:
                return content[: insert_at + 1] + line + "\n" + content[insert_at + 1 :]
    return line + "\n" + content
