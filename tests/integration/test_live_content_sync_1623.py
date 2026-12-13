"""K4.1 (Karte 1623): Livegang-Probe von content_sync auf Produktion, 0 Credits.

Run with:
    VISIBLYAI_API_KEY=lc_xxx VISIBLYAI_TEST_PROJECT_ID=123 \
        pytest tests/integration/test_live_content_sync_1623.py -rs

Ruft nur ``content_sync_status`` und ``list_pages`` (beide nur lesend). Ein Wächter auf
``VisiblyAIClient._post`` lässt nur diese beiden Routen zu, damit weder ``create_content_query``
(kostet) noch ``content_sync_run`` (Stundenlimit) noch ``set_article_live_url`` (schreibt)
je einen Request auslösen.
"""

import json
import os

import pytest

from visiblyai_mcp.api_client import VisiblyAIClient
from visiblyai_mcp.tools import project_tools
from visiblyai_mcp.tools.content_workflow_tools import content_sync_status

pytestmark = pytest.mark.skipif(
    not os.environ.get("VISIBLYAI_API_KEY"),
    reason="VISIBLYAI_API_KEY not set",
)

NOT_LIVE = "visibly-app content_sync nicht live"
ALLOWED_PATHS = {"/tools/content/sync-status", "/tools/pages"}
STATUS_KEYS = {"inventory_state", "live", "unchecked", "duplicate_queries"}


@pytest.fixture
def project_id():
    raw = os.environ.get("VISIBLYAI_TEST_PROJECT_ID", "").strip()
    if not raw.isdigit():
        pytest.skip("VISIBLYAI_TEST_PROJECT_ID not set (ID eines Testprojekts, Ganzzahl)")
    return int(raw)


@pytest.fixture
def nur_lesende_routen(monkeypatch):
    """Wächter: jeder andere POST als die zwei lesenden Routen bricht den Test ab, bevor er rausgeht."""
    original = VisiblyAIClient._post

    def guarded(self, path, json_body=None):
        if path not in ALLOWED_PATHS:
            pytest.fail(f"Probe darf {path} nicht aufrufen (nur {sorted(ALLOWED_PATHS)})")
        return original(self, path, json_body)

    monkeypatch.setattr(VisiblyAIClient, "_post", guarded)


def _ok(out: str, tool: str) -> dict:
    """Parse a tool output; 404 ohne Fehlercode oder 422 heißt: Route bzw. Parameter fehlt auf Produktion."""
    data = json.loads(out)
    status = data.get("status_code")
    if status == 404 and not (data.get("detail") or {}).get("error"):
        pytest.fail(f"{NOT_LIVE}: {tool} liefert 404 ohne Fehlercode ({data.get('error')})")
    if status == 422:
        pytest.fail(f"{NOT_LIVE}: {tool} lehnt den Aufruf mit 422 ab ({data.get('error')})")
    assert "error" not in data, f"{tool}: {data}"
    assert not data.get("credits_used"), f"{tool} hat Credits verbraucht: {data.get('credits_used')}"
    return data


def test_k4_1_sync_status_und_pages_live(project_id, nur_lesende_routen):
    status = _ok(content_sync_status(project_id), "content_sync_status")
    result = status["data"]["result"]
    assert STATUS_KEYS <= set(result), f"fehlende Schlüssel: {STATUS_KEYS - set(result)}"

    pages = _ok(project_tools.list_pages(project_id, without_query=True, limit=5), "list_pages(without_query)")
    items = pages["data"]["items"]
    assert isinstance(items, list)
    assert all(item.get("has_query") is False for item in items), items
