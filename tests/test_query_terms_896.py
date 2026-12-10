"""Karte 896: Begriffe je Content-Query ausschließen (Folge visibly-app #864 K6.6).

Die App wird per ``httpx.MockTransport`` nachgebildet; die Requests laufen durch den
echten ``VisiblyAIClient`` (Pfad-Allowlist, ``_handle_response``, ``_format_result``).
Testbegriffe sind neutral (``beispielbegriff``).
"""
from __future__ import annotations

import asyncio
import json
import typing

import httpx
import pytest

from visiblyai_mcp import api_client
from visiblyai_mcp.api_client import CONTENT_WORKFLOW_PATHS, APIError, VisiblyAIClient
from visiblyai_mcp.tools import content_workflow_tools
from visiblyai_mcp.tools.annotations import TOOL_ANNOTATIONS

TOOL = "update_content_query_terms"
KEY = "lc_test"

# Kopie aus visibly-app mcp/src/visiblyai_mcp/tools/seo_tools.py (Paket mcp 0.7.2, Karte #864):
# _QUERY_TERMS und das ToolSpec-Schema von update_content_query_terms.
APP_QUERY_TERMS = {
    "type": "array", "maxItems": 50,
    "items": {"type": "string", "minLength": 1, "maxLength": 100},
    "description": "Terms, case-insensitive; up to 50 per call, 1 to 100 characters each.",
}
APP_REQUIRED = ["query_id", "project_id"]


class FakeApp:
    """Antwortet mit festem Status und Body und merkt sich die Requests."""

    def __init__(self, status: int = 200, body=None, content: bytes | None = None, headers=None):
        self.status, self.body, self.content, self.headers = status, body, content, headers or {}
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.content is not None:
            return httpx.Response(self.status, content=self.content, headers=self.headers)
        return httpx.Response(self.status, json=self.body, headers=self.headers)

    def payloads(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests]


@pytest.fixture
def fake_app(monkeypatch):
    real_client = httpx.Client
    monkeypatch.setenv("VISIBLYAI_API_KEY", KEY)

    def install(**kwargs) -> FakeApp:
        app = FakeApp(**kwargs)

        def factory(*args, **kw):
            kw.pop("transport", None)
            return real_client(*args, transport=httpx.MockTransport(app.handler), **kw)

        monkeypatch.setattr("visiblyai_mcp.api_client.httpx.Client", factory)
        return app

    return install


def _ok(result: dict) -> dict:
    return {"success": True, "data": {"result": result}, "credits_used": 0, "credits_remaining": None}


def _registered():
    from visiblyai_mcp.server import mcp
    return {tool.name: tool for tool in mcp._tool_manager.list_tools()}


def _array_branch(prop: dict) -> dict:
    """add/remove sind optional (anyOf array|null); liefert den Array-Zweig."""
    if prop.get("type") == "array":
        return prop
    arrays = [b for b in prop.get("anyOf", []) if b.get("type") == "array"]
    assert len(arrays) == 1, prop
    return arrays[0]


def _call_tool(arguments: dict):
    from visiblyai_mcp.server import mcp
    return asyncio.run(mcp.call_tool(TOOL, arguments))


# ---------------------------------------------------------------------------
# K1.1 Schema, Register, Annotation
# ---------------------------------------------------------------------------

def test_k1_1_schema_wie_app_toolspec():
    schema = _registered()[TOOL].parameters
    assert sorted(schema["required"]) == sorted(APP_REQUIRED)
    for field in ("query_id", "project_id"):
        assert schema["properties"][field]["type"] == "integer"
        assert schema["properties"][field]["minimum"] == 1
    assert set(schema["properties"]) == {"query_id", "project_id", "add", "remove"}
    for field in ("add", "remove"):
        assert field not in schema["required"]
        assert _array_branch(schema["properties"][field]) == APP_QUERY_TERMS

    # Aus der Typannotation erzeugt, nicht von Hand: die Signatur trägt die Grenzen.
    hints = typing.get_type_hints(content_workflow_tools.update_content_query_terms, include_extras=True)
    for field in ("add", "remove"):
        assert "max_length=50" in repr(hints[field]) and "max_length=100" in repr(hints[field])

    doc = content_workflow_tools.update_content_query_terms.__doc__
    for needle in ("content:write", "0 credits", "stored list", "200", "excluded_term "):
        assert needle in doc, needle


def test_k1_1_registry_und_tool_definitions_gleich():
    registered = _registered()
    assert len(registered) == 92
    assert content_workflow_tools.update_content_query_terms in content_workflow_tools.TOOLS
    definitions = {d["name"]: d for d in content_workflow_tools.tool_definitions()}
    assert len(definitions) == 31
    assert definitions[TOOL]["inputSchema"] == registered[TOOL].parameters
    assert definitions[TOOL]["title"] == "Update Query Term Exclusions"


def test_k1_1_annotation_schreibend_destruktiv():
    entry = TOOL_ANNOTATIONS[TOOL]
    assert entry["title"] == "Update Query Term Exclusions"
    assert entry["readOnlyHint"] is False
    assert entry["destructiveHint"] is True
    assert entry["openWorldHint"] is False
    sentences = [s for s in entry["justification"].split(". ") if s]
    assert len(sentences) == 3, entry["justification"]
    titles = [e["title"] for e in TOOL_ANNOTATIONS.values()]
    assert titles.count("Update Query Term Exclusions") == 1
    annotations = _registered()[TOOL].annotations
    assert annotations.readOnlyHint is False and annotations.destructiveHint is True


# ---------------------------------------------------------------------------
# K1.2 Pfad, Payload, Antwort
# ---------------------------------------------------------------------------

def test_k1_2_payload_und_pfad(fake_app):
    assert CONTENT_WORKFLOW_PATHS[TOOL] == "/tools/content/query-excluded-terms"
    app = fake_app(body=_ok({"query_id": 21, "excluded_terms": ["beispielbegriff"], "rescored": True}))
    content_workflow_tools.update_content_query_terms(21, 7, add=[" Beispiel ", "BEISPIEL"])
    content_workflow_tools.update_content_query_terms(21, 7, remove=["beispielbegriff"])
    assert [r.method for r in app.requests] == ["POST", "POST"]
    assert all(r.url.path.endswith("/tools/content/query-excluded-terms") for r in app.requests)
    first, second = app.payloads()
    assert first == {"query_id": 21, "project_id": 7, "add": [" Beispiel ", "BEISPIEL"], "remove": []}
    assert second == {"query_id": 21, "project_id": 7, "add": [], "remove": ["beispielbegriff"]}
    assert "excluded_terms" not in first and "excluded_terms" not in second


def test_k1_2_antwort_unveraendert(fake_app):
    result = {"query_id": 21, "excluded_terms": ["alpha", "beispielbegriff"], "rescored": False}
    fake_app(body=_ok(result))
    out = json.loads(content_workflow_tools.update_content_query_terms(21, 7, add=["alpha"]))
    assert out["data"]["result"] == result
    assert out["credits_used"] == 0


def test_k1_2_unbekanntes_werkzeug_400(fake_app):
    app = fake_app(body=_ok({}))
    with pytest.raises(APIError) as exc:
        VisiblyAIClient(KEY).content_workflow("update_content_query_terms/../delete", {})
    assert exc.value.status_code == 400 and str(exc.value) == "Unknown content workflow tool"
    assert app.requests == []


# ---------------------------------------------------------------------------
# K1.3 Lokale Prüfungen
# ---------------------------------------------------------------------------

def test_k1_3_beide_leer_kein_aufruf(fake_app):
    app = fake_app(body=_ok({}))
    for add, remove in (([], None), (None, None), ([], [])):
        out = json.loads(content_workflow_tools.update_content_query_terms(21, 7, add=add, remove=remove))
        assert out == {"error": "no_terms_given", "message": (
            "No terms given. Pass at least one term in add or remove; "
            "get_content_query shows the current excluded_terms.")}
    assert app.requests == []


@pytest.mark.parametrize("terms", [[f"begriff{i}" for i in range(51)], [""], ["x" * 101]],
                         ids=["51_eintraege", "leerer_string", "101_zeichen"])
def test_k1_3_grenzen_vor_dem_aufruf(fake_app, terms):
    from mcp.server.fastmcp.exceptions import ToolError

    app = fake_app(body=_ok({}))
    for field in ("add", "remove"):
        with pytest.raises(ToolError):
            _call_tool({"query_id": 21, "project_id": 7, field: terms})
    with pytest.raises(ToolError):
        _call_tool({"query_id": 0, "project_id": 7, "add": ["beispielbegriff"]})
    assert app.requests == []


def test_k1_3_fuenfzig_eintraege_gehen_durch(fake_app):
    terms = [f"begriff{i}" for i in range(49)] + ["x" * 100]
    app = fake_app(body=_ok({"query_id": 21, "excluded_terms": sorted(terms), "rescored": True}))
    _call_tool({"query_id": 21, "project_id": 7, "add": terms, "remove": terms})
    assert len(app.requests) == 1
    assert app.payloads()[0]["add"] == terms and app.payloads()[0]["remove"] == terms


# ---------------------------------------------------------------------------
# K1.4 Backend-Fehler
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("status,detail", [
    (403, {"error": "key_scope_required", "message": "content:write required", "scope": "content:write"}),
    (404, {"error": "not_found", "message": "Not found"}),
    (422, {"error": "excluded_terms_limit", "message": "Too many terms", "limit": 200}),
])
def test_k1_4_fehlercodes_durchgereicht(fake_app, status, detail):
    fake_app(status=status, body={"detail": detail})
    text = content_workflow_tools.update_content_query_terms(21, 7, add=["beispielbegriff"])
    out = json.loads(text)
    assert out["status_code"] == status
    assert out["detail"] == detail
    assert "feature_unavailable" not in text
    assert KEY not in text


def test_k1_4_429_mit_wartehinweis(fake_app):
    fake_app(status=429, body={"detail": "slow down"}, headers={"Retry-After": "30"})
    text = content_workflow_tools.update_content_query_terms(21, 7, add=["beispielbegriff"])
    out = json.loads(text)
    assert out["status_code"] == 429 and "Retry after 30s" in out["error"]
    assert KEY not in text


def test_k1_4_503_behaelt_code(fake_app):
    detail = {"error": "excluded_terms_unavailable", "message": "Storage not ready"}
    fake_app(status=503, body={"detail": detail})
    text = content_workflow_tools.update_content_query_terms(21, 7, add=["beispielbegriff"])
    out = json.loads(text)
    assert out["status_code"] == 503
    assert out["error"].startswith("Server error (")
    assert out["detail"]["error"] == "excluded_terms_unavailable"
    assert KEY not in text


def test_k1_4_route_fehlt_feature_unavailable(fake_app):
    fake_app(status=404, body={"detail": "Not Found"})
    text = content_workflow_tools.update_content_query_terms(21, 7, add=["beispielbegriff"])
    out = json.loads(text)
    assert out["error"] == "feature_unavailable"
    assert out["message"] == "Term exclusion per query is not available on the server yet."
    assert out["status_code"] == 404 and out["detail"]["error"] == "feature_unavailable"
    assert "Not Found" not in text
    assert KEY not in text


def test_k1_4_500_ohne_body(fake_app):
    fake_app(status=500, content=b"Internal Server Error", headers={"content-type": "text/plain"})
    text = content_workflow_tools.update_content_query_terms(21, 7, add=["beispielbegriff"])
    out = json.loads(text)
    assert out["error"] == "Server error (500)" and out["status_code"] == 500
    assert "detail" not in out
    assert KEY not in text


# ---------------------------------------------------------------------------
# K1.5 term_score null, terms_unavailable_reason, excluded_terms
# ---------------------------------------------------------------------------

def _score(term_score, reason=None, excluded=None) -> dict:
    nss = {"scores": {"nss": 61, "term_score": term_score, "nss_version": "v3"}}
    if reason is not None:
        nss["terms_unavailable_reason"] = reason
    return {"success": True, "credits_used": 0, "credits_remaining": None,
            "data": {"nss": nss, "scoring": {"excluded_terms": excluded}}}


def _score_text() -> tuple[str, dict]:
    from visiblyai_mcp.server import score_text
    text = score_text(7, "<p>Text</p>", "html", 21)
    return text, json.loads(text)


def test_k1_5_term_score_null_bleibt_null(fake_app):
    app = fake_app(body=_score(None, "too_few_usable_pages", None))
    text, out = _score_text()
    assert app.requests[0].url.path.endswith("/tools/content/score-text")
    scores = out["data"]["nss"]["scores"]
    assert "term_score" in scores and scores["term_score"] is None
    assert '"term_score": null' in text
    assert '"None"' not in text
    assert out["data"]["nss"]["terms_unavailable_reason"] == "too_few_usable_pages"
    assert out["data"]["scoring"]["excluded_terms"] is None


def test_k1_5_term_score_wert_bleibt(fake_app):
    fake_app(body=_score(57, excluded=["alpha", "beispielbegriff"]))
    _, out = _score_text()
    assert out["data"]["nss"]["scores"]["term_score"] == 57
    assert isinstance(out["data"]["nss"]["scores"]["term_score"], int)
    assert out["data"]["scoring"]["excluded_terms"] == ["alpha", "beispielbegriff"]


@pytest.mark.parametrize("excluded", [[], ["alpha", "beispielbegriff"]])
def test_k1_5_query_detail_excluded_terms(fake_app, excluded):
    body = {"success": True, "credits_used": 0,
            "data": {"result": {"query_id": 21, "keyword": "beispiel", "excluded_terms": excluded}}}
    fake_app(body=body)
    out = json.loads(content_workflow_tools.get_content_query(21, 7))
    assert out["data"]["result"]["excluded_terms"] == excluded
    assert "excluded_terms" in content_workflow_tools.get_content_query.__doc__


def test_k1_5_score_text_docstring():
    from visiblyai_mcp.server import score_text
    doc = score_text.__doc__
    assert "term_score" in doc and "not 0" in doc and "not available" in doc
    assert "terms_unavailable_reason" in doc and "excluded_terms" in doc
    description = _registered()["score_text"].description
    assert "not 0" in description


def test_4xx_detail_weg_unveraendert():
    """Gegencheck: 4xx bleibt beim bisherigen Weg (Meldung aus detail)."""
    resp = httpx.Response(404, json={"detail": {"error": "not_found", "message": "gone"}})
    with pytest.raises(APIError) as exc:
        api_client.VisiblyAIClient(KEY)._handle_response(resp)
    assert str(exc.value) == "not_found: gone" and exc.value.detail["error"] == "not_found"
