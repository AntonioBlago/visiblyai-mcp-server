"""Karte 1512 M2: CHANGELOG, Skill und Handoff nach visibly-app #1505."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills/content-nss-optimize/SKILL.md"
HANDOFF = ROOT / "docs/PLUGIN_MCP_HANDOFF.md"
HEADING_1512 = "## Karte #1512 (2026-12-10)"
HEADING_896 = "## Karte #896 (2026-11-27)"
REASONS = ("no_usable_pages", "too_few_usable_pages", "all_terms_excluded", "no_terms")
SCORER = "score_draft-nss-2026-12-09-v8"


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    following = text.find("\n## ", start + len(heading))
    return text[start:following if following != -1 else len(text)]


def _flat(text: str) -> str:
    return " ".join(text.split())


def _unreleased() -> str:
    return _flat(_section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), "## [Unreleased]"))


def _term_paragraph() -> str:
    text = SKILL.read_text(encoding="utf-8")
    start = text.index("`scores.term_score` null")
    return _flat(text[start:text.index("\n\n", start)])


# ---------------------------------------------------------------------------
# K2.1 CHANGELOG
# ---------------------------------------------------------------------------

def test_k2_1_changelog_quelle_1505():
    section = _unreleased()
    assert "Requires visibly-app #864 to be live" not in section
    assert "#1505" in section and "rebuild of #864" in section
    assert "karte-1512" in section and "not published to PyPI" in section
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [0.20.0]" not in changelog


def test_k2_1_changelog_kartenaussage():
    section = _unreleased()
    assert "New: `update_content_query_terms` (exclude terms for one query only, or include them again)" in section
    assert "`score_text` reports `scoring.excluded_terms` and `nss.terms_unavailable_reason`" in section
    assert "`term_score` is null without terms" in section
    for reason in REASONS:
        assert f"`{reason}`" in section, reason
    assert "brand rule `excluded_term`" in section and "union" in section
    assert "scoring.scorer" in section and SCORER in section
    for code in ("key_scope_required", "stage_disabled", "not_found", "excluded_terms_limit",
                 "excluded_terms_unavailable", "rescored: false"):
        assert code in section, code


# ---------------------------------------------------------------------------
# K2.2 und K2.4 Skill
# ---------------------------------------------------------------------------

def test_k2_2_skill_zwei_listen():
    para = _term_paragraph()
    assert "`excluded_terms` from `get_content_query` are terms of this query only" in para
    assert "can be changed with `update_content_query_terms`" in para
    assert "`scoring.excluded_terms` from `score_text` also contains the project-wide brand rule `excluded_term`" in para
    assert "`remove` does not include such a brand-rule term again" in para
    # scoring.excluded_terms nie als "this query only" beschreiben.
    scoring_sentence = para[para.index("`scoring.excluded_terms`"):]
    assert "this query only" not in scoring_sentence.split(".")[0]


def test_k2_2_skill_jeder_grund_keine_runde():
    para = _term_paragraph()
    for reason in REASONS:
        assert f"`{reason}`" in para, reason
    assert "Any non-null `terms_unavailable_reason` means: skip term work, there is no revision round for terms" in para


def test_k2_4_skill_null_nicht_messbar():
    para = _term_paragraph()
    assert '"not measurable"' in para
    assert 'never "0", "0 points" or a percentage for terms' in para
    assert "keep showing the other scores" in para
    assert not re.search(r'show[^.]*"0"', para.replace('never "0"', "")), "Skill rät zur Anzeige von 0"


def test_k2_4_skill_rescored_false_neu_scoren():
    para = _term_paragraph()
    assert "`rescored` false" in para
    sentence = para[para.index("`rescored` false"):].split(". ")[0]
    assert "exclusion is saved" in sentence and "still the old one" in sentence
    assert "call `score_text` again before any before/after comparison" in sentence


# ---------------------------------------------------------------------------
# K2.3 Handoff
# ---------------------------------------------------------------------------

def test_k2_3_handoff_abschnitt_1512():
    handoff = HANDOFF.read_text(encoding="utf-8")
    first = re.search(r"^## .+$", handoff, re.M).group(0)
    assert first == HEADING_1512
    section = _flat(_section(handoff, HEADING_1512))
    assert "visibly-app #1505" in section and "exec/develop" in section and "gemergt" in section
    assert "Neubau von #864" in section and "Sperre aus #896 gilt für #1505" in section
    assert "Offen: erst nach Livegang von visibly-app #1505" in section
    assert "pytest" in section and "passed" in section
    for match in re.finditer(r"veröffentlicht", section, re.I):
        before = section[max(0, match.start() - 6):match.start()].lower()
        assert "nicht" in before, section[max(0, match.start() - 30):match.end()]
    assert "Livegang-Probe" in section
    assert '`add=["probe-1512"]`' in section and "200" in section
    assert "`data.result.excluded_terms` enthält `probe-1512`" in section
    assert '`remove=["probe-1512"]`' in section and "Ausgangsstand" in section
    assert "`get_content_query`" in section and "`excluded_terms`" in section
    assert SCORER in section
    assert "mcp.visibly-ai.com" in section and "2026-12-10" in section
    assert "Bikefitting_Project" in section and "Release-Karte" in section


def _base_ref() -> str | None:
    for ref in ("exec/develop", "origin/develop", "develop"):
        probe = subprocess.run(["git", "rev-parse", "--verify", "-q", ref], cwd=ROOT,
                               capture_output=True, text=True, check=False)
        if probe.returncode == 0:
            return ref
    return None


def test_k2_3_abschnitt_896_unveraendert():
    ref = _base_ref()
    if ref is None:
        pytest.skip("keine develop-Referenz im Klon")
    base = subprocess.run(["git", "show", f"{ref}:docs/PLUGIN_MCP_HANDOFF.md"], cwd=ROOT,
                          capture_output=True, text=True, check=True).stdout
    current = HANDOFF.read_text(encoding="utf-8")
    assert _section(current, HEADING_896) == _section(base, HEADING_896)
