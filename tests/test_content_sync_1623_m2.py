"""Karte 1623 M2: Entwurf-Übergabe und Seitenbestand (Folge visibly-app content_sync v001).

HTTP-Tests mit der ``httpx.MockTransport``-Attrappe aus ``test_query_terms_896``;
``list_pages`` zusätzlich mit einer Client-Attrappe (``pages(..., without_query=...)``).
"""
from __future__ import annotations

import asyncio
import inspect
import json
from unittest.mock import MagicMock, patch

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from test_query_terms_896 import KEY, _ok, fake_app  # noqa: F401 - fake_app ist eine Fixture
from visiblyai_mcp.tools import content_write_tools, project_tools

META = "M" * 150
BASE = {"project_id": 7, "title": "Beispieltitel", "content": "Text", "keyword": "beispiel",
        "meta_description": META}
DUPLICATE = {"error": "duplicate_keyword", "message": "A query for this keyword exists; the existing draft is kept.",
             "query_id": 21, "draft_revision": 4, "article_id": 55, "article_revision": 9}


def _submit(**kwargs) -> dict:
    args = BASE | kwargs
    return json.loads(content_write_tools.submit_article_draft(**args))


def _registered():
    from visiblyai_mcp.server import mcp
    return {tool.name: tool for tool in mcp._tool_manager.list_tools()}


def _call_tool(name: str, arguments: dict):
    from visiblyai_mcp.server import mcp
    return asyncio.run(mcp.call_tool(name, arguments))


# ---------------------------------------------------------------------------
# K2.1 submit_article_draft mit target_url
# ---------------------------------------------------------------------------

def test_k2_1_target_url_nur_wenn_gesetzt(fake_app):
    """K2.1: target_url ist letzter Parameter, im Payload nur wenn gesetzt und dann byte-gleich."""
    for function in (content_write_tools.submit_article_draft, _registered()["submit_article_draft"].fn):
        assert list(inspect.signature(function).parameters)[-1] == "target_url"
    app = fake_app(body=_ok({"article_id": 55}))
    _submit(idempotency_key="k1")
    _submit(idempotency_key="k2", target_url=" https://example.com/a ")
    without, with_url = app.payloads()
    assert without == {"project_id": 7, "title": "Beispieltitel", "content": "Text", "keyword": "beispiel",
                       "format": "markdown", "meta_description": META, "language": "de", "country": "de",
                       "idempotency_key": "k1"}
    assert with_url["target_url"] == " https://example.com/a "

    # Über den Server: der Parameter wird durchgereicht.
    _call_tool("submit_article_draft", BASE | {"target_url": "https://example.com/b", "idempotency_key": "k3"})
    assert app.payloads()[2]["target_url"] == "https://example.com/b"


def test_k2_1_maxlength_ohne_request(fake_app):
    """K2.1: 1001 Zeichen scheitern an der Schemaprüfung mit 0 Requests; die Beschreibung ist gesetzt."""
    app = fake_app(body=_ok({}))
    url = "https://example.com/" + "a" * 981
    assert len(url) == 1001
    with pytest.raises(ToolError):
        _call_tool("submit_article_draft", BASE | {"target_url": url})
    assert app.requests == []
    prop = _registered()["submit_article_draft"].parameters["properties"]["target_url"]
    assert prop["description"]


def test_k2_1_felder_unveraendert(fake_app):
    """K2.1: page, page_match, live_state null und live_check pending kommen unverändert an; 400 ohne URL."""
    result = {"article_id": 55, "page": {"url": "https://example.com/a", "id": 3}, "page_match": "url",
              "live_state": None, "live_check": "pending", "x_future": 1}
    fake_app(body={"success": True, "credits_used": 0, "data": result})
    out = _submit(target_url="https://example.com/a")
    assert out["data"] == result and out["data"]["live_state"] is None

    detail = {"error": "invalid_target_url", "message": "target_url must be on the project host"}
    fake_app(status=400, body={"detail": detail})
    text = content_write_tools.submit_article_draft(**(BASE | {"target_url": "javascript:alert(1)"}))
    out = json.loads(text)
    assert out["status_code"] == 400 and out["detail"] == detail
    assert "hint" not in out and "action_required" not in out and "retry_with" not in out
    assert "javascript" not in text and KEY not in text

    description = _registered()["submit_article_draft"].description
    for needle in ("target_url", "400 invalid_target_url", "page_match", "live_state null", "not checked yet",
                   "live_check pending", "set_article_live_url"):
        assert needle in description, needle


# ---------------------------------------------------------------------------
# K2.2 409 duplicate_keyword verständlich
# ---------------------------------------------------------------------------

def test_k2_2_duplicate_keyword_mit_handgriff(fake_app):
    """K2.2: status_code und detail bleiben, action_required 1./2./3. mit version history, retry_with."""
    app = fake_app(status=409, body={"detail": DUPLICATE})
    out = _submit(idempotency_key="alter-schluessel")
    assert len(app.requests) == 1
    assert out["status_code"] == 409 and out["detail"] == DUPLICATE
    steps = out["action_required"]
    one, two, three = steps.index("1."), steps.index("2."), steps.index("3.")
    assert one < two < three
    assert "get_content_query" in steps[one:two] and "get_article" in steps[one:two]
    assert "nothing was changed" in steps[one:two]
    assert "Ask the user" in steps[two:three] and "replaces the text" in steps[two:three]
    assert "version history" in steps[two:three]
    assert "consent" in steps[three:] and "new idempotency_key" in steps[three:]
    assert "never create a second query" in steps[three:]
    assert out["retry_with"] == {"query_id": 21, "expected_query_revision": 4, "expected_article_revision": 9}
    assert "alter-schluessel" not in json.dumps(out["retry_with"])


def test_k2_2_ohne_article_revision(fake_app):
    """K2.2: article_revision null ergibt retry_with ohne expected_article_revision und ohne get_article."""
    fake_app(status=409, body={"detail": DUPLICATE | {"article_id": None, "article_revision": None}})
    out = _submit()
    assert out["retry_with"] == {"query_id": 21, "expected_query_revision": 4}
    assert "get_article " not in out["action_required"]


@pytest.mark.parametrize("detail", [
    {"error": "idempotency_conflict", "message": "x"},
    {"error": "revision_conflict", "message": "x", "current_revision": 5},
    {"error": "query_context_mismatch", "message": "x"},
    {"error": "duplicate_keyword", "message": "ohne query_id"},
    "duplicate_keyword",
], ids=["idempotency", "revision", "context", "ohne_query_id", "string_detail"])
def test_k2_2_andere_409_unveraendert(fake_app, detail):
    """K2.2: Andere 409 und String-detail bekommen weder action_required noch retry_with und werfen nicht."""
    app = fake_app(status=409, body={"detail": detail})
    out = _submit()
    assert len(app.requests) == 1 and out["status_code"] == 409
    assert "action_required" not in out and "retry_with" not in out
    if isinstance(detail, dict):
        assert out["detail"] == detail


def test_k2_2_kein_automatischer_neuversand(fake_app):
    """K2.2: Genau 1 Client-Aufruf je Werkzeugaufruf; Backend-Felder gleichen Namens bleiben."""
    client = MagicMock()
    from visiblyai_mcp.api_client import APIError
    client.submit_article_draft.side_effect = APIError("duplicate_keyword: x", status_code=409, detail=DUPLICATE)
    with patch.object(content_write_tools, "_require_key", return_value=client):
        out = _submit()
    assert client.submit_article_draft.call_count == 1
    assert "retry_with" in out

    backend = DUPLICATE | {"action_required": "Backend-Handgriff", "retry_with": {"query_id": 21}}
    fake_app(status=409, body={"detail": backend})
    out = _submit()
    assert out["detail"]["action_required"] == "Backend-Handgriff"
    assert "action_required" not in out and "retry_with" not in out


# ---------------------------------------------------------------------------
# K2.3 Docstrings mit Dublettenregel
# ---------------------------------------------------------------------------

def _flat(text: str) -> str:
    return " ".join(text.split())


def _dubletten_problems(description: str) -> list[str]:
    flat = _flat(description)
    problems = []
    if "Without query_id a new content query is created;" in flat or flat.endswith(
            "Without query_id a new content query is created."):
        problems.append("old unconditional sentence")
    for needle in ("duplicate_keyword", "query_id", "same keyword, language and country"):
        if needle not in flat:
            problems.append(f"missing {needle}")
    return problems


def test_k2_3_docstring_dublettenregel():
    """K2.3: Beide Beschreibungen nennen die Dublettenregel statt des alten Satzes; SEO-Sätze bleiben."""
    for text in (_registered()["submit_article_draft"].description, content_write_tools.submit_article_draft.__doc__):
        assert _dubletten_problems(text) == []
        assert "60 characters" in text and "140 to 160" in text and "language" in text
    old = ("Without query_id a new content query is created; with query_id keyword/country/language/persona "
           "and expected_query_revision must match.")
    assert _dubletten_problems(old)
    assert "missing duplicate_keyword" in _dubletten_problems("Without query_id a new query is created.")


# ---------------------------------------------------------------------------
# K2.4 list_pages
# ---------------------------------------------------------------------------

def _with_client(result=None, error=None):
    client = MagicMock()
    if error is not None:
        client.pages.side_effect = error
    else:
        client.pages.return_value = result or {"success": True, "data": {"items": []}}
    return client


def test_k2_4_without_query_weitergereicht():
    """K2.4: without_query geht an client.pages, Standard False; ohne project_id 0 Client-Aufrufe."""
    client = _with_client()
    with patch.object(project_tools, "_require_key", return_value=client):
        project_tools.list_pages(7)
        project_tools.list_pages(7, without_query=True)
        _call_tool("list_pages", {"project_id": 7, "without_query": True, "limit": 5})
    calls = client.pages.call_args_list
    assert calls[0].kwargs["without_query"] is False
    assert calls[1].kwargs["without_query"] is True
    assert calls[2].kwargs["without_query"] is True and calls[2].kwargs["limit"] == 5

    client = _with_client()
    with patch.object(project_tools, "_require_key", return_value=client):
        out = json.loads(project_tools.list_pages(0))
    assert out == {"error": "project_id is required"} and client.pages.call_count == 0
    assert list(inspect.signature(project_tools.list_pages).parameters)[-1] == "without_query"


def test_k2_4_beschreibung_nennt_felder():
    """K2.4: Beschreibung nennt without_query, die neuen Felder, leere items und bleibt read-only."""
    tool = _registered()["list_pages"]
    description = tool.description
    for needle in ("without_query", "target_keyword", "queries", "query_count", "articles", "live_state",
                   "article_count", "has_query", "duplicate_queries", "duplicate_articles", "Empty items",
                   "inventory_state", "content_sync_status", "Credits: 0, read-only"):
        assert needle in description, needle
    prop = tool.parameters["properties"]["without_query"]
    assert prop["type"] == "boolean" and prop["default"] is False and prop["description"]
    assert "without_query" not in tool.parameters.get("required", [])


@pytest.mark.parametrize("status,has_hint", [(403, True), (404, False), (400, False), (500, False)])
def test_k2_4_403_hinweis_nur_bei_403(status, has_hint):
    """K2.4: Nur 403 bekommt den Hinweis auf list_content_queries, ohne Wiederholungsrat."""
    from visiblyai_mcp.api_client import APIError
    detail = {"error": "forbidden" if status == 403 else "x", "message": "m"}
    client = _with_client(error=APIError("x", status_code=status, detail=detail))
    with patch.object(project_tools, "_require_key", return_value=client):
        out = json.loads(project_tools.list_pages(7))
    assert out["status_code"] == status and out["detail"] == detail
    assert ("hint" in out) is has_hint
    if has_hint:
        assert "list_content_queries" in out["hint"]
        assert "retry" not in out["hint"].lower() and "try again" not in out["hint"].lower()


def test_k2_4_items_unveraendert_und_leer():
    """K2.4: Leere items ergeben gültiges JSON, ein Zusatzfeld x_future kommt unverändert durch."""
    client = _with_client({"success": True, "data": {"items": [], "total": 0}})
    with patch.object(project_tools, "_require_key", return_value=client):
        out = json.loads(project_tools.list_pages(7, without_query=True))
    assert out["data"]["items"] == []

    item = {"url": "https://example.com/a", "target_keyword": "beispiel", "queries": [{"query_id": 21}],
            "query_count": 1, "articles": [{"article_id": 55, "live_state": "live"}], "article_count": 1,
            "has_query": True, "x_future": {"neu": True}}
    client = _with_client({"success": True, "data": {"items": [item], "duplicate_queries": []}})
    with patch.object(project_tools, "_require_key", return_value=client):
        out = json.loads(project_tools.list_pages(7))
    assert out["data"]["items"] == [item]
