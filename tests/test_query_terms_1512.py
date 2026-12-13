"""Karte 1512 M1: Fehlercodes und Feldsemantik nach visibly-app #1505 (Neubau von #864, Paket mcp 0.7.2).

Die App wird per ``httpx.MockTransport`` nachgebildet; die Requests laufen durch den
echten ``VisiblyAIClient``. Die Fehlerbodies folgen ``backend/app/routers/mcp/access.py::err``
in visibly-app ``exec/develop``: ``{"detail": {"error": ..., "message": ..., **extra}}``.
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from visiblyai_mcp.tools import content_workflow_tools

ROOT = Path(__file__).resolve().parent.parent
TOOL = "update_content_query_terms"
KEY = "lc_test"
SCORER = "score_draft-nss-2026-12-09-v8"
REASONS = ("no_usable_pages", "too_few_usable_pages", "all_terms_excluded", "no_terms")


class FakeApp:
    def __init__(self, status: int = 200, body=None):
        self.status, self.body = status, body
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, json=self.body)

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


def _flat(text: str) -> str:
    return " ".join(text.split())


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _flat(text).replace("; ", ". ").split(". ") if s.strip()]


# ---------------------------------------------------------------------------
# K1.1 Echte Fehlercodes der App
# ---------------------------------------------------------------------------

APP_ERRORS = [
    (403, {"error": "key_scope_required", "message": "Key lacks scope", "scope": "content:write"}),
    (403, {"error": "stage_disabled", "message": "Write tools are off"}),
    (403, {"error": "role_read_only", "message": "Role cannot write", "area": "content"}),
    (404, {"error": "not_found", "message": "Not found"}),
    (422, {"error": "excluded_terms_limit", "message": "Too many terms", "limit": 200}),
    (503, {"error": "excluded_terms_unavailable", "message": "Storage not ready"}),
]


@pytest.mark.parametrize("status,detail", APP_ERRORS, ids=[d["error"] for _, d in APP_ERRORS])
def test_k1_1_fehlercodes_wie_app(fake_app, status, detail):
    fake_app(status=status, body={"detail": detail})
    text = content_workflow_tools.update_content_query_terms(21, 7, add=["beispielbegriff"])
    out = json.loads(text)
    assert out["status_code"] == status
    assert out["detail"] == detail
    assert "feature_unavailable" not in text
    assert KEY not in text


def test_k1_1_not_found_bleibt_not_found(fake_app):
    """Fremde Query oder Query aus anderem Projekt: 404 not_found, nicht feature_unavailable."""
    detail = {"error": "not_found", "message": "Not found"}
    app = fake_app(status=404, body={"detail": detail})
    text = content_workflow_tools.update_content_query_terms(21, 8, remove=["beispielbegriff"])
    out = json.loads(text)
    assert app.payloads()[0]["project_id"] == 8
    assert out["status_code"] == 404 and out["detail"] == detail
    assert out["error"] == "not_found: Not found"
    assert "feature_unavailable" not in text and KEY not in text


def test_k1_1_leerzeichen_begriff_422_vom_backend(fake_app):
    """Das Paket trimmt nicht: "   " geht an die App, die mit einer Pydantic-Liste 422 antwortet."""
    pydantic = [{"type": "value_error", "loc": ["body", "add", 0],
                 "msg": "Value error, term must have 1 to 100 characters", "input": "   "}]
    app = fake_app(status=422, body={"detail": pydantic})
    text = content_workflow_tools.update_content_query_terms(21, 7, add=["   "])
    out = json.loads(text)
    assert len(app.requests) == 1
    assert app.payloads()[0]["add"] == ["   "]
    assert out["status_code"] == 422
    assert "term must have 1 to 100 characters" in out["error"]
    assert "feature_unavailable" not in text and "no_terms_given" not in text
    assert KEY not in text


def test_k1_1_keine_erfundenen_codes():
    invented = ("missing" + "_scope", "query" + "_not_found")
    for name in ("test_query_terms_896.py", "test_query_terms_1512.py"):
        text = (ROOT / "tests" / name).read_text(encoding="utf-8")
        for code in invented:
            assert code not in text, f"{code} in {name}"


# ---------------------------------------------------------------------------
# K1.2 Docstring, Antwort, Quelle
# ---------------------------------------------------------------------------

def test_k1_2_docstring_rescored_und_casefold():
    doc = content_workflow_tools.update_content_query_terms.__doc__
    flat = _flat(doc)
    assert any("rescored" in s and "false" in s for s in _sentences(doc))
    assert "trim" in flat and "casefold" in flat
    assert "1 to 100 characters" in flat and "422" in flat
    assert '"Straße" becomes "strasse"' in flat
    assert "sorted" in flat and "full stored list" in flat
    assert "still the old one" in flat and "best effort" in flat
    assert "404" in flat and "another project than project_id" in flat
    assert "The saved draft is rescored." not in flat


def test_k1_2_antwort_rescored_false(fake_app):
    result = {"query_id": 21, "excluded_terms": ["alpha", "beispielbegriff"], "rescored": False}
    fake_app(body=_ok(result))
    text = content_workflow_tools.update_content_query_terms(21, 7, add=["Alpha"])
    out = json.loads(text)
    assert out["data"]["result"] == result
    assert out["data"]["result"]["rescored"] is False
    assert '"rescored": false' in text


def test_k1_2_quelle_1505_im_modul():
    source = (ROOT / "src/visiblyai_mcp/tools/content_workflow_tools.py").read_text(encoding="utf-8")
    assert "#1505" in source
    assert "#864" not in source


# ---------------------------------------------------------------------------
# K1.3 score_text
# ---------------------------------------------------------------------------

def _score_body(term_score, reason, excluded, *, with_nss: bool = True) -> dict:
    data: dict = {"scoring": {"excluded_terms": excluded, "scorer": SCORER}}
    if with_nss:
        data["nss"] = {"scores": {"nss": 61, "term_score": term_score}, "terms_unavailable_reason": reason}
    else:
        data["nss"] = None
    return {"success": True, "credits_used": 0, "credits_remaining": None, "data": data}


def _score_text() -> tuple[str, dict]:
    from visiblyai_mcp.server import score_text
    text = score_text(7, "<p>Text</p>", "html", 21)
    return text, json.loads(text)


def test_k1_3_score_text_docstring_vollstaendig():
    from visiblyai_mcp.server import mcp, score_text
    flat = _flat(score_text.__doc__)
    for reason in REASONS:
        assert reason in flat, reason
    assert "otherwise null" in flat
    assert "null when none apply" not in flat
    assert "scoring.scorer" in flat and SCORER in flat
    assert "brand rule excluded_term" in flat and "union" in flat
    assert "null only without NSS" in flat
    assert "not available, not 0" in flat
    registered = {t.name: t for t in mcp._tool_manager.list_tools()}
    assert SCORER in registered["score_text"].description


@pytest.mark.parametrize("reason", REASONS)
def test_k1_3_gruende_durchgereicht(fake_app, reason):
    fake_app(body=_score_body(None, reason, ["alpha"]))
    text, out = _score_text()
    assert out["data"]["nss"]["terms_unavailable_reason"] == reason
    assert out["data"]["nss"]["scores"]["term_score"] is None
    assert '"term_score": null' in text and '"term_score": 0' not in text


def test_k1_3_excluded_terms_leer_und_null(fake_app):
    fake_app(body=_score_body(57, None, []))
    text, out = _score_text()
    assert out["data"]["scoring"]["excluded_terms"] == []
    assert "terms_unavailable_reason" in out["data"]["nss"]
    assert out["data"]["nss"]["terms_unavailable_reason"] is None
    assert out["data"]["nss"]["scores"]["term_score"] == 57

    fake_app(body=_score_body(None, None, None, with_nss=False))
    _, out = _score_text()
    assert "excluded_terms" in out["data"]["scoring"]
    assert out["data"]["scoring"]["excluded_terms"] is None
    assert out["data"]["nss"] is None


def test_k1_3_scorer_durchgereicht(fake_app):
    fake_app(body=_score_body(57, None, ["alpha", "beispielbegriff"]))
    _, out = _score_text()
    assert out["data"]["scoring"]["scorer"] == SCORER
    assert out["data"]["scoring"]["excluded_terms"] == ["alpha", "beispielbegriff"]


# ---------------------------------------------------------------------------
# K1.4 Nächster Schritt für den Agenten
# ---------------------------------------------------------------------------

def test_k1_4_docstring_naechster_schritt():
    doc = content_workflow_tools.update_content_query_terms.__doc__
    sentences = _sentences(doc)
    flat = _flat(doc)
    assert any("rescored false" in s and "score_text" in s and "query_id" in s for s in _flat(doc).split(". "))
    assert "get_content_query with include_draft" in flat
    assert "exclusion is saved" in flat
    assert any("key_scope_required" in s and "content:write" in s for s in sentences)
    stage = [s for s in sentences if "stage_disabled" in s]
    assert stage, "kein Satz zu stage_disabled"
    assert any("do not retry" in s for s in _flat(doc).split(". ") if "stage_disabled" in s)
    assert not any("retry the call" in s and "do not" not in s for s in _flat(doc).split(". "))


def test_k1_4_description_in_tool_definitions():
    from mcp.server.fastmcp.tools import Tool

    definitions = {d["name"]: d for d in content_workflow_tools.tool_definitions()}
    description = definitions[TOOL]["description"]
    expected = Tool.from_function(content_workflow_tools.update_content_query_terms).description
    assert description == expected
    flat = _flat(description)
    for needle in ("rescored false", "score_text", "key_scope_required", "content:write",
                   "stage_disabled", "do not retry", "casefold", "trim"):
        assert needle in flat, needle


# ---------------------------------------------------------------------------
# K1.5 get_content_query
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("excluded", [["alpha", "beispielbegriff"], []], ids=["liste", "leer"])
def test_k1_5_get_content_query_excluded_terms(fake_app, excluded):
    body = {"success": True, "credits_used": 0,
            "data": {"result": {"query_id": 21, "keyword": "beispiel", "excluded_terms": list(excluded)}}}
    app = fake_app(body=body)
    text = content_workflow_tools.get_content_query(21, 7)
    out = json.loads(text)
    assert app.requests[0].url.path.endswith("/tools/content/query")
    assert "excluded_terms" in out["data"]["result"]
    assert out["data"]["result"]["excluded_terms"] == excluded
    if not excluded:
        assert '"excluded_terms": []' in text


def test_k1_5_docstring_get_content_query():
    flat = _flat(content_workflow_tools.get_content_query.__doc__)
    assert "excluded_terms" in flat and "this query only" in flat
    assert "sorted" in flat and "casefold" in flat and "[]" in flat
    assert "update_content_query_terms" in flat
    assert "It is not briefing.excluded_topics" in flat
