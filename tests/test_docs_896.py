"""Karte 896 M2: CHANGELOG, Skill und Ausrollsperre (Folge visibly-app #864 K6.6)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DASHES = ("–", "—")
ALLOWED_HOSTS = {"visibly-ai.com", "github.com"}
SKILL = ROOT / "skills/content-nss-optimize/SKILL.md"
PLUGIN_SKILLS = [ROOT / f"plugins/visibly-{c}/skills/content-nss-optimize/SKILL.md"
                 for c in ("claude", "codex", "copilot")]


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    following = text.find("\n## ", start + len(heading))
    return text[start:following if following != -1 else len(text)]


def _unreleased() -> str:
    return _section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), "## [Unreleased]")


def _hosts(text: str) -> set[str]:
    found = set(re.findall(r"https?://([^/\s)\]>`]+)", text))
    found |= set(re.findall(r"\b((?:[a-z0-9-]+\.)+(?:com|de|net|org|io|ai|app|dev|eu|ch|at))\b", text.lower()))
    return {h.lower().removeprefix("www.") for h in found}


def test_k2_1_changelog_unreleased_ohne_gedankenstriche():
    section = _unreleased()
    assert "update_content_query_terms" in section and "### Added" in section
    assert "score_text" in section and "term_score" in section
    assert "terms_unavailable_reason" in section and "scoring.excluded_terms" in section
    assert "#864" in section and "not published to PyPI" in section
    for dash in DASHES:
        assert dash not in section, f"Gedankenstrich {dash!r} im Abschnitt [Unreleased]"
    # Nicht unter einer Version eingetragen und kein neuer Versionsabschnitt oben.
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "update_content_query_terms" not in _section(changelog, "## [0.19.0]")
    first_version = re.search(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.M)
    assert first_version and first_version.group(1) == "0.19.0"


def test_k2_1_keine_fremden_hosts():
    section = _unreleased()
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", section), "E-Mail-Adresse im Abschnitt"
    foreign = {h for h in _hosts(section) if not any(h == a or h.endswith("." + a) for a in ALLOWED_HOSTS)}
    assert not foreign, foreign


def test_k2_1_version_unveraendert():
    from visiblyai_mcp import __version__
    assert __version__ == "0.19.0"


def test_k2_2_skill_term_score_null_und_ausschluss():
    text = SKILL.read_text(encoding="utf-8")
    flat = " ".join(text.split())
    assert "`scores.term_score` null means term coverage cannot be measured, not 0" in flat
    assert "terms_unavailable_reason" in flat
    assert "there is no revision round for terms" in flat
    assert "only on explicit user request, never to raise the NSS" in flat
    assert "After an exclusion, re-measure the baseline" in flat
    assert "they are not `briefing.excluded_topics`" in flat
    assert not re.search(r"term_score`? (of )?0\b", flat), "Skill nennt term_score 0"


def test_k2_2_skill_kopien_identisch(tmp_path):
    canonical = SKILL.read_bytes()
    for copy in PLUGIN_SKILLS:
        assert copy.read_bytes() == canonical, f"Stale skill: {copy}"
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_plugins_896", ROOT / "scripts/build_plugins.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.build(tmp_path)  # ohne Sync-Modus; wirft ValueError bei abweichender Kopie
    assert sorted(p.name for p in tmp_path.glob("*.zip"))


def test_k2_3_handoff_ausrollsperre():
    handoff = (ROOT / "docs/PLUGIN_MCP_HANDOFF.md").read_text(encoding="utf-8")
    heading = "## Karte #896 (2026-11-27)"
    assert re.search(r"^" + re.escape(heading) + r"$", handoff, re.M)
    section = " ".join(_section(handoff, heading).split())
    assert "Offen: erst nach Livegang von visibly-app #864" in section
    assert "92 Werkzeuge im Register" in section
    for match in re.finditer(r"veröffentlicht", section, re.I):
        before = section[max(0, match.start() - 6):match.start()].lower()
        assert "nicht" in before, section[max(0, match.start() - 30):match.end()]
    assert "Livegang-Probe" in section
    assert "`get_content_query` das Feld `excluded_terms`" in section
    assert "kein `feature_unavailable`" in section
    assert "Release-Karte" in section


def _base_ref() -> str | None:
    for ref in ("origin/develop", "exec/develop", "develop"):
        probe = subprocess.run(["git", "rev-parse", "--verify", "-q", ref], cwd=ROOT,
                               capture_output=True, text=True, check=False)
        if probe.returncode == 0:
            return ref
    return None


def _tool_numbers(text: str) -> list[str]:
    return re.findall(r"\b\d+\s+(?:tools|Tools|Werkzeuge)\b|\(\d+ tools", text)


@pytest.mark.parametrize("name", ["README.md", "PLUGINS.md", "CLAUDE.md"])
def test_k2_3_oeffentliche_zahlen_unveraendert(name):
    ref = _base_ref()
    if ref is None:
        pytest.skip("keine develop-Referenz im Klon")
    base = subprocess.run(["git", "show", f"{ref}:{name}"], cwd=ROOT, capture_output=True,
                          text=True, check=True).stdout
    current = (ROOT / name).read_text(encoding="utf-8")
    assert _tool_numbers(current) == _tool_numbers(base)
