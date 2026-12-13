"""Karte 1623 M1: Client und Workflow-Werkzeuge für content_sync (Folge visibly-app content_sync v001).

Die App wird per ``httpx.MockTransport`` nachgebildet (Attrappe aus ``test_query_terms_896``);
die Requests laufen durch den echten ``VisiblyAIClient`` (Allowlist, ``_handle_response``,
``_format_result``). Backend-Stand: visibly-app 802321cad.
"""
from __future__ import annotations

import asyncio
import json
import re

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from test_query_terms_896 import KEY, _ok, fake_app  # noqa: F401 - fake_app ist eine Fixture
from test_tool_annotations import _readonly_write_route_problems, _sending_problems
from visiblyai_mcp.api_client import CONTENT_WORKFLOW_PATHS, APIError, VisiblyAIClient
from visiblyai_mcp.tools import content_workflow_tools as tools
from visiblyai_mcp.tools.annotations import TOOL_ANNOTATIONS, tool_options

SYNC_TOOLS = ("content_sync_status", "content_sync_run")
STATUS_FIELDS = ("live", "revision", "not_live", "unknown", "unchecked", "ambiguous", "auto_published",
                 "duplicate_queries", "duplicate_articles", "last_checked_at", "inventory_state",
                 "inventory_error")
RUN_FIELDS = ("linked", "ambiguous", "unmatched", "duplicate_queries", "duplicate_articles", "checks_queued",
              "inventory_state", "inventory_error")
TARIFF_WORDS = re.compile(r"Autopilot|\btier\b|Pro plan|upgrade", re.I)


def _registered():
    from visiblyai_mcp.server import mcp
    return {tool.name: tool for tool in mcp._tool_manager.list_tools()}


def _call_tool(name: str, arguments: dict):
    from visiblyai_mcp.server import mcp
    return asyncio.run(mcp.call_tool(name, arguments))


def _tariff_problems(description: str) -> list[str]:
    return TARIFF_WORDS.findall(description)


# ---------------------------------------------------------------------------
# K1.1 Endpunkte
# ---------------------------------------------------------------------------

def test_k1_1_sync_endpunkte_nur_post(fake_app):
    """K1.1: Beide Sync-Werkzeuge gehen per POST mit genau {"project_id": <int>} an ihre Route."""
    assert CONTENT_WORKFLOW_PATHS["content_sync_status"] == "/tools/content/sync-status"
    assert CONTENT_WORKFLOW_PATHS["content_sync_run"] == "/tools/content/sync-run"
    app = fake_app(body=_ok({}))
    tools.content_sync_status(7)
    tools.content_sync_run(7)
    assert [r.method for r in app.requests] == ["POST", "POST"]
    assert app.requests[0].url.path.endswith("/tools/content/sync-status")
    assert app.requests[1].url.path.endswith("/tools/content/sync-run")
    assert app.payloads() == [{"project_id": 7}, {"project_id": 7}]


def test_k1_1_allowlist_ohne_freie_pfade(fake_app):
    """K1.1: Ein zusammengesetzter Werkzeugname wird nie zum Pfad, 0 Requests."""
    app = fake_app(body=_ok({}))
    for name in ("content_sync_status/../x", "content_sync_run?x=1", "/tools/content/sync-run"):
        with pytest.raises(APIError) as exc:
            VisiblyAIClient(KEY).content_workflow(name, {"project_id": 7})
        assert exc.value.status_code == 400
    assert app.requests == []


def test_k1_1_pages_without_query_nur_wenn_true(fake_app):
    """K1.1: pages(7) sendet keinen Schlüssel without_query, pages(7, without_query=True) sendet True."""
    app = fake_app(body=_ok({}))
    client = VisiblyAIClient(KEY)
    client.pages(7)
    client.pages(7, without_query=False)
    client.pages(7, without_query=True)
    first, second, third = app.payloads()
    assert "without_query" not in first and "without_query" not in second
    assert first == {"project_id": 7, "search": "", "limit": 50, "offset": 0}
    assert third["without_query"] is True
    assert all(r.url.path.endswith("/tools/pages") for r in app.requests)


# ---------------------------------------------------------------------------
# K1.2 Neue Werkzeuge
# ---------------------------------------------------------------------------

def test_k1_2_schema_und_docstrings(fake_app):
    """K1.2: project_id Pflicht mit ge=1 und Beschreibung; Docstrings nennen Wirkung, Felder und Grenzen."""
    registered = _registered()
    for name in SYNC_TOOLS:
        schema = registered[name].parameters
        assert schema["required"] == ["project_id"]
        assert set(schema["properties"]) == {"project_id"}
        prop = schema["properties"]["project_id"]
        assert prop["type"] == "integer" and prop["minimum"] == 1 and prop["description"]

    status = tools.content_sync_status.__doc__
    for needle in (*STATUS_FIELDS, "0 credits", "fetches nothing", "Read-only", "reverted in Visibly",
                   "never checked", "web interface", "otherwise null"):
        assert needle in status, needle

    run = tools.content_sync_run.__doc__
    first = run.split("\n")[0]
    assert "website" in first and "published" in first and "explicit user request" in first
    for needle in (*RUN_FIELDS, "content:write", "every plan", "0 credits", "3 runs per project and hour",
                   "web interface", "reverted in Visibly", "timeout", "content_sync_status", "retry_after"):
        assert needle in run, needle
    assert "read-only" not in run.lower()

    # Schemaprüfung vor dem Request: project_id 0 und fehlend.
    app = fake_app(body=_ok({}))
    for name in SYNC_TOOLS:
        for arguments in ({"project_id": 0}, {}):
            with pytest.raises(ToolError):
                _call_tool(name, arguments)
    assert app.requests == []


def test_k1_2_ohne_schluessel_401(monkeypatch, fake_app):
    """K1.2: Ohne API-Schlüssel JSON mit status_code 401 und 0 Requests."""
    app = fake_app(body=_ok({}))
    monkeypatch.delenv("VISIBLYAI_API_KEY", raising=False)
    monkeypatch.setattr("visiblyai_mcp.tools.content_workflow_tools.get_api_key", lambda: None)
    for function in (tools.content_sync_status, tools.content_sync_run):
        out = json.loads(function(7))
        assert out["status_code"] == 401
    assert app.requests == []


def test_k1_2_ergebnis_unveraendert(fake_app):
    """K1.2: Das Ergebnis kommt unverändert in data.result an, auch ein unbekanntes Zusatzfeld."""
    status = {field: 0 for field in STATUS_FIELDS} | {"live": 4, "last_checked_at": "2026-12-12T10:00:00Z",
                                                      "inventory_state": "ready", "inventory_error": None,
                                                      "duplicate_articles": [[11, 12]], "x_future": {"a": 1}}
    fake_app(body=_ok(status))
    assert json.loads(tools.content_sync_status(7))["data"]["result"] == status

    run = {field: 0 for field in RUN_FIELDS} | {"linked": 2, "inventory_state": "ready", "inventory_error": None,
                                                "x_future": "neu"}
    fake_app(status=202, body=_ok(run))
    out = json.loads(tools.content_sync_run(7))
    assert out["data"]["result"] == run
    assert "hint" not in out and "error" not in out


def test_k1_2_leere_antwort_gueltiges_json(fake_app):
    """K1.2: Alle Zähler 0 und inventory_error gesetzt ergibt gültiges JSON mit unverändertem inventory_error."""
    empty = {field: 0 for field in STATUS_FIELDS} | {"last_checked_at": None, "inventory_state": "failed",
                                                     "inventory_error": "sitemap_unreachable",
                                                     "duplicate_queries": [], "duplicate_articles": []}
    fake_app(body=_ok(empty))
    out = json.loads(tools.content_sync_status(7))
    assert out["data"]["result"] == empty
    assert out["data"]["result"]["inventory_error"] == "sitemap_unreachable"


@pytest.mark.parametrize("name", SYNC_TOOLS)
@pytest.mark.parametrize("status,detail,has_hint", [
    (403, {"error": "missing_scope", "message": "content:write required"}, True),
    (404, {"error": "project_not_found", "message": "Project not found"}, True),
    (400, {"error": "bad_request", "message": "Invalid"}, False),
    (500, {"error": "internal", "message": "boom"}, False),
])
def test_k1_2_hint_nur_bei_403_404(fake_app, name, status, detail, has_hint):
    """K1.2: 403 und 404 bekommen einen hint ohne Wiederholungsrat, 400 und 500 keinen; genau 1 Request."""
    app = fake_app(status=status, body={"detail": detail})
    text = getattr(tools, name)(7)
    out = json.loads(text)
    assert len(app.requests) == 1
    assert out["status_code"] == status
    assert out["detail"] == detail
    assert ("hint" in out) is has_hint
    if has_hint:
        assert "retry" not in out["hint"].lower() and "try again" not in out["hint"].lower()
        assert "list_projects" in out["hint"] if status == 404 else "content:write" in out["hint"]
    assert KEY not in text


# ---------------------------------------------------------------------------
# K1.3 429 mit Code und Wartehinweis
# ---------------------------------------------------------------------------

RATE_LIMITED = {"error": "content_sync_rate_limited", "message": "Too many sync runs", "retry_after": 1200}


def test_k1_3_429_behaelt_code_und_retry_after(fake_app):
    """K1.3: 429 behält das dict-detail, die Meldung bleibt, content_sync_run ergänzt einen hint."""
    app = fake_app(status=429, body={"detail": RATE_LIMITED}, headers={"Retry-After": "1200"})
    text = tools.content_sync_run(7)
    out = json.loads(text)
    assert len(app.requests) == 1
    assert out["status_code"] == 429
    assert out["error"].startswith("Rate limit exceeded") and "Retry after 1200s" in out["error"]
    assert out["detail"]["error"] == "content_sync_rate_limited" and out["detail"]["retry_after"] == 1200
    assert "retry_after" in out["hint"] and "loop" in out["hint"] and "content_sync_status" in out["hint"]
    assert KEY not in text

    # String-detail bleibt beim bisherigen Weg: Meldung ohne detail.
    fake_app(status=429, body={"detail": "slow down"}, headers={"Retry-After": "30"})
    out = json.loads(tools.update_content_query_terms(21, 7, add=["beispielbegriff"]))
    assert out["status_code"] == 429 and "Retry after 30s" in out["error"] and "detail" not in out


def test_k1_3_hint_nur_bei_sync_run(fake_app):
    """K1.3: update_content_query_terms und content_sync_status bekommen bei 429 keinen Sync-hint."""
    fake_app(status=429, body={"detail": RATE_LIMITED}, headers={"Retry-After": "60"})
    terms = json.loads(tools.update_content_query_terms(21, 7, add=["beispielbegriff"]))
    assert terms["status_code"] == 429 and terms["detail"] == RATE_LIMITED
    assert "hint" not in terms
    status = json.loads(tools.content_sync_status(7))
    assert status["status_code"] == 429 and "hint" not in status


def test_k1_3_backend_feld_nicht_ueberschrieben(fake_app):
    """K1.3: Ein Backend-Feld hint (oder action_required) bleibt, das Paket ergänzt nichts."""
    detail = RATE_LIMITED | {"hint": "Backend-Text zum Warten"}
    fake_app(status=429, body={"detail": detail})
    out = json.loads(tools.content_sync_run(7))
    assert out["detail"]["hint"] == "Backend-Text zum Warten"
    assert "hint" not in out

    detail = {"error": "missing_scope", "message": "x", "hint": "Backend 403"}
    fake_app(status=403, body={"detail": detail})
    out = json.loads(tools.content_sync_status(7))
    assert out["detail"]["hint"] == "Backend 403" and "hint" not in out

    detail = {"error": "duplicate_keyword", "message": "known", "query_id": 21, "status": "ready",
              "action_required": "Backend-Handgriff"}
    fake_app(status=409, body={"detail": detail})
    out = json.loads(tools.create_content_query(7, "beispiel"))
    assert out["detail"]["action_required"] == "Backend-Handgriff" and "action_required" not in out

    fake_app(body=_ok({"live_check": "rate_limited", "hint": "Backend-Live-Hinweis"}))
    out = json.loads(tools.set_article_live_url(5, 7, "https://example.com/a"))
    assert out["data"]["result"]["hint"] == "Backend-Live-Hinweis" and "hint" not in out


# ---------------------------------------------------------------------------
# K1.4 create_content_query mit target_url
# ---------------------------------------------------------------------------

def test_k1_4_target_url_nur_wenn_gesetzt(fake_app):
    """K1.4: target_url ist letzter Parameter, im Payload nur wenn gesetzt und dann byte-gleich."""
    import inspect
    params = list(inspect.signature(tools.create_content_query).parameters)
    assert params == ["project_id", "keyword", "country", "language", "persona_id", "source_query_id",
                      "target_url"]
    app = fake_app(body=_ok({"query_id": 21}))
    tools.create_content_query(7, "beispiel")
    tools.create_content_query(7, "beispiel", "de", "de", None, None, " https://example.com/a ")
    without, with_url = app.payloads()
    assert without == {"project_id": 7, "keyword": "beispiel", "country": "de", "language": "de",
                       "persona_id": None}
    assert with_url["target_url"] == " https://example.com/a "
    assert b'" https://example.com/a "' in app.requests[1].content

    doc = tools.create_content_query.__doc__
    for needle in ("target_url", "page_match", "ambiguous", "candidates", "none", "not_in_inventory",
                   "400 invalid_target_url", "list_content_queries", "list_pages", "cost is unchanged",
                   "409 duplicate_keyword", "query_id"):
        assert needle in doc, needle
    prop = _registered()["create_content_query"].parameters["properties"]["target_url"]
    assert prop["description"]


def test_k1_4_maxlength_ohne_request(fake_app):
    """K1.4: 1001 Zeichen scheitern an der Schemaprüfung (0 Requests), 1000 gehen durch."""
    app = fake_app(body=_ok({"query_id": 21}))
    url = "https://example.com/" + "a" * 981
    assert len(url) == 1001
    with pytest.raises(ToolError):
        _call_tool("create_content_query", {"project_id": 7, "keyword": "beispiel", "target_url": url})
    assert app.requests == []
    _call_tool("create_content_query", {"project_id": 7, "keyword": "beispiel", "target_url": url[:1000]})
    assert len(app.requests) == 1 and app.payloads()[0]["target_url"] == url[:1000]


def test_k1_4_invalid_target_url_ohne_echo(fake_app):
    """K1.4: javascript:-URL geht genau einmal ans Backend; 400 kommt mit Code, ohne hint und ohne URL."""
    detail = {"error": "invalid_target_url", "message": "target_url must be on the project host"}
    app = fake_app(status=400, body={"detail": detail})
    text = tools.create_content_query(7, "beispiel", target_url="javascript:alert(1)")
    out = json.loads(text)
    assert len(app.requests) == 1 and app.payloads()[0]["target_url"] == "javascript:alert(1)"
    assert out["status_code"] == 400 and out["detail"] == detail
    assert "hint" not in out and "action_required" not in out
    assert "javascript" not in text


def test_k1_4_duplicate_keyword_nummeriert(fake_app):
    """K1.4: 409 duplicate_keyword mit query_id ergänzt action_required 1./2./3.; String-detail nicht."""
    detail = {"error": "duplicate_keyword", "message": "Query exists", "query_id": 21, "status": "ready"}
    app = fake_app(status=409, body={"detail": detail})
    out = json.loads(tools.create_content_query(7, "beispiel"))
    assert len(app.requests) == 1
    assert out["status_code"] == 409 and out["detail"] == detail
    steps = out["action_required"]
    one, two, three = steps.index("1."), steps.index("2."), steps.index("3.")
    assert one < two < three
    assert "get_content_query" in steps[one:two] and "21" in steps[one:two]
    assert "Ask the user" in steps[two:three]
    assert "query_id 21" in steps[three:] and "never create a second query" in steps[three:]

    app = fake_app(status=409, body={"detail": "duplicate_keyword"})
    out = json.loads(tools.create_content_query(7, "beispiel"))
    assert len(app.requests) == 1 and out["status_code"] == 409 and "action_required" not in out

    # Ohne query_id kein Handgriff.
    fake_app(status=409, body={"detail": {"error": "duplicate_keyword", "message": "x"}})
    assert "action_required" not in json.loads(tools.create_content_query(7, "beispiel"))


# ---------------------------------------------------------------------------
# K1.5 set_article_live_url
# ---------------------------------------------------------------------------

def test_k1_5_docstring_ohne_tarifvorbehalt():
    """K1.5: Beschreibung nennt Felder und Grenzen, keinen Tarifvorbehalt; die Prüffunktion fängt ihn."""
    import inspect
    assert list(inspect.signature(tools.set_article_live_url).parameters) == [
        "article_id", "project_id", "published_url"]
    description = _registered()["set_article_live_url"].description
    for needle in ("page", "page_match", "live_state", "live", "revision", "not_live", "unknown", "dismissed",
                   "null", "status", "live_check", "done", "rate_limited", "skipped", "every plan",
                   "0 credits", "project host", "60 immediate checks per project and hour", "never guess",
                   "published without a webhook", "content_sync_status"):
        assert needle in description, needle
    assert _tariff_problems(description) == []
    for bad in ("Requires Autopilot.", "Only on the Pro plan.", "Higher tier only.", "Please upgrade."):
        assert _tariff_problems(description + " " + bad), bad


def test_k1_5_loesen_und_rate_limited_durchgereicht(fake_app):
    """K1.5: published_url None sendet null; skipped ohne hint; rate_limited (HTTP 200) mit hint, kein Fehler."""
    skipped = {"page": None, "page_match": "none", "live_state": None, "status": "draft", "live_check": "skipped"}
    app = fake_app(body=_ok(skipped))
    out = json.loads(tools.set_article_live_url(5, 7, None))
    assert app.payloads() == [{"article_id": 5, "project_id": 7, "published_url": None}]
    assert b'"published_url":null' in app.requests[0].content.replace(b" ", b"")
    assert out["data"]["result"] == skipped and "hint" not in out

    limited = {"page": {"url": "https://example.com/a"}, "page_match": "url", "live_state": None,
               "status": "approved", "live_check": "rate_limited"}
    fake_app(body=_ok(limited))
    out = json.loads(tools.set_article_live_url(5, 7, "https://example.com/a"))
    assert out["data"]["result"] == limited
    assert "error" not in out and "status_code" not in out
    assert "saved" in out["hint"] and "do not repeat" in out["hint"] and "content_sync_status" in out["hint"]

    done = {"page": None, "page_match": "url", "live_state": "live", "status": "published", "live_check": "done"}
    fake_app(body=_ok(done))
    out = json.loads(tools.set_article_live_url(5, 7, "https://example.com/a"))
    assert out["data"]["result"] == done and "hint" not in out


# ---------------------------------------------------------------------------
# K1.6 Annotationen
# ---------------------------------------------------------------------------

def test_k1_6_annotationen_sync_werkzeuge():
    """K1.6: status liest geschlossen, run ist destruktiv und geschlossen; Negativfälle der Prüffunktionen."""
    status, run, live = (TOOL_ANNOTATIONS[n] for n in ("content_sync_status", "content_sync_run",
                                                       "set_article_live_url"))
    assert status["title"] == "Get Content Sync Status"
    assert (status["readOnlyHint"], status["destructiveHint"], status["openWorldHint"]) == (True, False, False)
    assert run["title"] == "Run Content Sync"
    assert (run["readOnlyHint"], run["destructiveHint"], run["openWorldHint"]) == (False, True, False)
    assert (live["readOnlyHint"], live["destructiveHint"], live["openWorldHint"]) == (False, True, False)
    assert "fetches that one project page once" in live["justification"]
    assert "published" in live["justification"]
    sending = re.compile(r"\b(sends|CMS|Buffer|webhook|publishes)\b")
    for entry in (status, run):
        assert not sending.search(entry["justification"]), entry["justification"]

    table = {name: dict(entry) for name, entry in TOOL_ANNOTATIONS.items()}
    table["content_sync_run"]["readOnlyHint"] = True
    assert _readonly_write_route_problems(table, CONTENT_WORKFLOW_PATHS) == [
        "content_sync_run: readOnlyHint=True but /tools/content/sync-run is a write route"]

    table = {name: dict(entry) for name, entry in TOOL_ANNOTATIONS.items()}
    table["content_sync_run"]["justification"] += " It never calls a webhook."
    assert _sending_problems(table) == [
        "content_sync_run: justification mentions 'webhook' but openWorldHint=False"]

    with pytest.raises(KeyError):
        tool_options("content_sync_unbekannt")


# ---------------------------------------------------------------------------
# K1.7 Zähler und Remote-Transport
# ---------------------------------------------------------------------------

def test_k1_7_remote_definitionen_gleich_register():
    """K1.7: 94 im Register, 33 in tool_definitions() mit gleichem Schema und gleicher Beschreibung."""
    registered = _registered()
    assert len(registered) == 94
    assert len(tools.TOOLS) == 33
    definitions = {d["name"]: d for d in tools.tool_definitions()}
    assert len(definitions) == 33
    for name in (*SYNC_TOOLS, "create_content_query", "set_article_live_url"):
        assert definitions[name]["inputSchema"] == registered[name].parameters, name
        assert definitions[name]["description"] == registered[name].description, name
    assert "target_url" in definitions["create_content_query"]["inputSchema"]["properties"]
    assert "live_check" in definitions["set_article_live_url"]["description"]
