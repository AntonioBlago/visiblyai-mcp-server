"""Karte 1623 M3: Skill, CHANGELOG, Übergabe und Feldnamen (Folge visibly-app content_sync v001 K4.2)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills/content-nss-optimize/SKILL.md"
PLUGIN_SKILLS = [ROOT / f"plugins/visibly-{c}/skills/content-nss-optimize/SKILL.md"
                 for c in ("claude", "codex", "copilot")]
SECTION = "## Existing pages, duplicates and live sync"
DASHES = ("–", "—")
MAX_SKILL = 14_000
TOUCHED = ("create_content_query", "submit_article_draft", "set_article_live_url", "list_pages",
           "content_sync_status", "content_sync_run")

# Feldnamen wie im Backend visibly-app 802321cad (backend/app/routers/mcp, content_sync M1 bis M5).
# Feste Liste, weil CI kein zweites Repo hat (Vertrag karte-1623 E13).
BACKEND_COMMIT = "802321cad"
BACKEND_FIELDS = ("target_url", "page_match", "live_state", "live_check", "without_query", "query_id",
                  "draft_revision", "article_revision")
WRONG_SPELLINGS = ("targetUrl", "live_status", "liveState", "pageMatch", "draftRevision", "liveCheck",
                   "withoutQuery", "queryId", "articleRevision", "target-url")
# Wo die Feldnamen auftauchen müssen (Werkzeug -> Felder).
FIELDS_PER_TOOL = {
    "create_content_query": ("target_url", "page_match", "query_id"),
    "submit_article_draft": ("target_url", "page_match", "live_state", "live_check", "query_id",
                             "draft_revision", "article_revision"),
    "set_article_live_url": ("page_match", "live_state", "live_check"),
    "list_pages": ("without_query", "live_state"),
}


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    following = text.find("\n## ", start + len(heading))
    return text[start:following if following != -1 else len(text)]


def _flat(text: str) -> str:
    return " ".join(text.split())


def _registered():
    from visiblyai_mcp.server import mcp
    return {tool.name: tool for tool in mcp._tool_manager.list_tools()}


# ---------------------------------------------------------------------------
# Prüffunktionen (auf dem echten Text grün, auf eingespeisten Fehlern rot)
# ---------------------------------------------------------------------------

TOOL_TOKEN = re.compile(r"`((?:get|list|create|submit|set|update|content_sync|run|score|edit|publish|pull)"
                        r"_[a-z_]+)`")


def _unknown_tools(section: str, registered: set[str]) -> list[str]:
    return sorted({name for name in TOOL_TOKEN.findall(section) if name not in registered})


def _order_problems(section: str) -> list[str]:
    create = section.find("`create_content_query`")
    problems = []
    for before in ("`list_content_queries`", "`list_pages`"):
        pos = section.find(before)
        if pos == -1 or (create != -1 and pos > create):
            problems.append(f"{before} not before create_content_query")
    return problems


def _skill_text_problems(text: str) -> list[str]:
    problems = []
    if len(text) > MAX_SKILL:
        problems.append(f"{len(text)} characters")
    for dash in DASHES:
        if dash in text:
            problems.append(f"dash {dash!r}")
    if "get_content_queries" in text:
        problems.append("get_content_queries")
    return problems


def _field_problems(text: str) -> list[str]:
    return [w for w in WRONG_SPELLINGS if re.search(rf"\b{re.escape(w)}\b", text)]


def _first_sentence(description: str) -> str:
    flat = _flat(description)
    match = re.match(r"(.+?[.!?])(\s|$)", flat)
    return match.group(1) if match else flat


def _length_problems(name: str, description: str) -> list[str]:
    problems = []
    if len(description) > 1200:
        problems.append(f"{name}: description {len(description)} > 1200")
    first = _first_sentence(description)
    if len(first) > 160:
        problems.append(f"{name}: first sentence {len(first)} > 160")
    return problems


# ---------------------------------------------------------------------------
# K3.1 Skill
# ---------------------------------------------------------------------------

def test_k3_1_fuenf_punkte_und_kostenzeile():
    """K3.1: Abschnitt mit fünf Punkten und geänderte Kostenzeile; bestehende Inhalte bleiben."""
    text = SKILL.read_text(encoding="utf-8")
    section = _flat(_section(text, SECTION))
    points = re.findall(r"(?:^|\s)([1-5])\. \*\*", section)
    assert points == ["1", "2", "3", "4", "5"], points
    for needle in ("Check before you create", "`target_url`", "409 `duplicate_keyword`",
                   "resending replaces the text of this draft, the old version stays in the version history",
                   "`query_id`", "`draft_revision`", "`article_revision`", "`set_article_live_url`",
                   "`live_state`", "`status`", "`live_check`", "`content_sync_run`", "only on request, ask first",
                   "`content_sync_status`", "No bulk queries", "`duplicate_articles`",
                   "Never work around the 409 with a second query"):
        assert needle in section, needle
    costs = _flat(_section(text, "## Target and costs"))
    assert "Check first with `list_content_queries` and `list_pages`" in costs
    assert "Announce the cost to the user before every call" in costs
    # Bestehende Inhalte dieses Repos bleiben.
    for kept in ("nss-score", "Neuro-SEO-System®", "term_score"):
        assert kept in text, kept
    for dropped in ("## Related skills", "lang: en"):
        assert dropped not in text, dropped


def test_k3_1_werkzeugnamen_im_register():
    """K3.1: Jeder Werkzeugname in Backticks im neuen Abschnitt steht im Register."""
    registered = set(_registered())
    section = _section(SKILL.read_text(encoding="utf-8"), SECTION)
    assert _unknown_tools(section, registered) == []
    assert _unknown_tools(section + " Call `get_content_queries`.", registered) == ["get_content_queries"]


def test_k3_1_pruefen_vor_anlegen():
    """K3.1: list_content_queries und list_pages stehen vor der ersten Nennung von create_content_query."""
    section = _section(SKILL.read_text(encoding="utf-8"), SECTION)
    assert _order_problems(section) == []
    bad = "1. Call `create_content_query`, then `list_content_queries` and `list_pages`."
    assert len(_order_problems(bad)) == 2


def test_k3_1_fehlende_werkzeuge_und_429():
    """K3.1: Sätze zu Kosten, 429, Zeitüberschreitung, fehlenden Parametern/Werkzeugen und Sprache."""
    flat = _flat(SKILL.read_text(encoding="utf-8"))
    for needle in ("`list_pages`, `list_content_queries`, `content_sync_status`, `content_sync_run`, "
                   "`set_article_live_url` and `submit_article_draft` cost 0 credits",
                   "`create_content_query` costs the analysis",
                   "On 429 wait `retry_after` seconds and never repeat in a loop",
                   "If `content_sync_run` times out, do not start it again; read `content_sync_status`",
                   "Use `target_url` and `without_query` only if the tool schema lists them",
                   "this server does not offer them, never guess",
                   "If `content_sync_status` is missing from the tool list",
                   "skip the step",
                   "Explain codes, `hint` and `action_required` to the user in their language",
                   "German with umlauts"):
        assert needle in flat, needle


def test_k3_1_laenge_und_zeichen():
    """K3.1: Höchstens 14 000 Zeichen, kein Gedankenstrich, kein get_content_queries; Negativfälle rot."""
    text = SKILL.read_text(encoding="utf-8")
    assert _skill_text_problems(text) == []
    assert _skill_text_problems(text + "x" * (MAX_SKILL - len(text) + 1))
    assert _skill_text_problems(text + " — ")
    assert _skill_text_problems(text + " `get_content_queries`")


# ---------------------------------------------------------------------------
# K3.2 Plugin-Kopien
# ---------------------------------------------------------------------------

def test_k3_2_copilot_kopie_mitgezogen(tmp_path):
    """K3.2: Alle drei Kopien (auch Copilot) byte-gleich; eine abweichende Kopie lässt build() scheitern."""
    canonical = SKILL.read_bytes()
    for copy in PLUGIN_SKILLS:
        assert copy.read_bytes() == canonical, copy
    import importlib.util
    import shutil
    spec = importlib.util.spec_from_file_location("build_plugins_1623", ROOT / "scripts/build_plugins.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    # Negativfall in einer Kopie des Repos, damit die echte Copilot-Kopie unberührt bleibt.
    fake_root = tmp_path / "repo"
    for part in ("skills", "plugins"):
        shutil.copytree(ROOT / part, fake_root / part)
    stale = fake_root / "plugins/visibly-copilot/skills/content-nss-optimize/SKILL.md"
    stale.write_bytes(canonical + b"\nstale\n")
    module.ROOT = fake_root
    with pytest.raises(ValueError, match="Stale skill in visibly-copilot"):
        module.build(tmp_path / "out")


# ---------------------------------------------------------------------------
# K3.3 CHANGELOG
# ---------------------------------------------------------------------------

def test_k3_3_changelog_unreleased():
    """K3.3: [Unreleased] nennt Voraussetzung, Vertrag, alle Neuerungen und die unberührten Repos."""
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    section = _section(changelog, "## [Unreleased]")
    assert "Requires visibly-app content_sync to be live. Contract karte-1623 v001." in section
    for needle in ("`content_sync_status", "`content_sync_run", "`target_url`", "`live_check`",
                   "without_query=true", "`duplicate_keyword`", "`action_required`", "`retry_with`", "429",
                   "403", "404", "content-nss-optimize", "Pull API, webhook and SDK are unchanged",
                   "`visibly-ai-cms-connector`", "`visiblyai`", "`anycms`"):
        assert needle in section, needle
    for dash in DASHES:
        assert dash not in section
    assert "content_sync" not in _section(changelog, "## [0.19.0]")
    first_version = re.search(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.M)
    assert first_version and first_version.group(1) == "0.19.0"
    from visiblyai_mcp import __version__
    assert __version__ == "0.19.0"


# ---------------------------------------------------------------------------
# K3.4 Übergabe
# ---------------------------------------------------------------------------

def _handoff_problems(handoff: str) -> list[str]:
    headings = re.findall(r"^## .+$", handoff, re.M)
    if "## Karte #1623 (2026-12-13)" not in headings:
        return ["section missing"]
    problems = []
    if headings.index("## Karte #1623 (2026-12-13)") != headings.index("## Karte #896 (2026-11-27)") + 1:
        problems.append("not directly after #896")
    section = _flat(_section(handoff, "## Karte #1623 (2026-12-13)"))
    for needle in ("Offen: erst nach Livegang von visibly-app content_sync", "Plugin-ZIPs erst nach dem Release",
                   "Nicht veröffentlicht", "94 Werkzeuge im Register", "33 in `tool_definitions()`",
                   "`list_pages`", "`submit_article_draft`", "Paperclip-Konnektor nicht betroffen",
                   "`content_sync_status`", "`content_sync_run`", "`target_url`", "`without_query`"):
        if needle not in section:
            problems.append(f"missing {needle}")
    if re.search(r"\blc_[A-Za-z0-9]", section):
        problems.append("lc_ key")
    return problems


def test_k3_4_handoff_abschnitt():
    """K3.4: Abschnitt direkt nach #896 mit Ausrollsperre, ohne Schlüssel; Negativfälle rot."""
    handoff = (ROOT / "docs/PLUGIN_MCP_HANDOFF.md").read_text(encoding="utf-8")
    assert _handoff_problems(handoff) == []
    assert "missing Plugin-ZIPs erst nach dem Release" in _handoff_problems(
        handoff.replace("Plugin-ZIPs erst nach dem Release", "Plugins später"))
    assert "lc_ key" in _handoff_problems(
        handoff.replace("- Paperclip-Konnektor nicht betroffen", "- Schlüssel lc_abc123. Paperclip-Konnektor nicht betroffen"))


# ---------------------------------------------------------------------------
# K3.5 Feldnamen und Beschreibungslängen
# ---------------------------------------------------------------------------

def test_k3_5_feldnamen_wie_backend():
    """K3.5: Die sechs Beschreibungen und der Skill schreiben die Feldnamen wie das Backend 802321cad."""
    assert BACKEND_COMMIT == "802321cad"
    registered = _registered()
    for name in TOUCHED:
        assert _field_problems(registered[name].description) == [], name
    for name, fields in FIELDS_PER_TOOL.items():
        for field in fields:
            assert field in registered[name].description, (name, field)
    skill = SKILL.read_text(encoding="utf-8")
    assert _field_problems(skill) == []
    for field in BACKEND_FIELDS:
        assert field in skill, field
    for wrong in ("targetUrl", "live_status", "liveState", "pageMatch", "draftRevision"):
        assert _field_problems(f"The response has {wrong}.") == [wrong]


def test_k3_5_beschreibungslaengen():
    """K3.5: Erster Satz höchstens 160, Beschreibung höchstens 1200 Zeichen; Negativfälle rot."""
    registered = _registered()
    for name in TOUCHED:
        assert _length_problems(name, registered[name].description) == [], name
    assert _length_problems("x", "Short first sentence. " + "y" * 1179)  # 1201 Zeichen
    assert len("Short first sentence. " + "y" * 1179) == 1201
    assert _length_problems("x", "A" * 159 + ". Rest.") == []  # erster Satz 160 Zeichen
    assert _length_problems("x", "A" * 160 + "B. Rest.")  # erster Satz 162 Zeichen


def test_k3_5_parameterbeschreibungen():
    """K3.5: target_url, without_query und project_id der Sync-Werkzeuge tragen eine description."""
    registered = _registered()

    def missing(tool_parameters: dict, field: str) -> bool:
        return not tool_parameters["properties"].get(field, {}).get("description")

    checks = [("create_content_query", "target_url"), ("submit_article_draft", "target_url"),
              ("list_pages", "without_query"), ("content_sync_status", "project_id"),
              ("content_sync_run", "project_id")]
    for name, field in checks:
        assert not missing(registered[name].parameters, field), (name, field)
    assert missing({"properties": {"target_url": {"type": "string"}}}, "target_url")
