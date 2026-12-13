"""
Write tools (stage 2A): hand a draft over to visibly and edit drafts.
0 credits. Need an API key with the right `content:write` and a content write role.
"""

import json
import re
import uuid

from ..api_client import APIError, VisiblyAIClient
from ..config import SIGNUP_URL, get_api_key
from .paid_tools import _format_result, _handle_error

__all__ = ["submit_article_draft", "update_article", "get_mcp_operation", "remember",
           "import_meeting_preview", "import_meeting_apply", "create_social_post", "list_social_queue",
           "approve_social_post", "delete_social_post"]
FORMATS = ("html", "markdown")

SEO_FIELDS_GUIDE = (
    "title = SEO title: up to 60 characters, focus keyword first. "
    "meta_description: 140 to 160 characters, with a benefit and a call to action. "
    "Both in the same language as the article."
)
TITLE_MAX = 60
META_MIN, META_MAX = 140, 160


def seo_hints(title: str | None, meta_description: str | None) -> list[str]:
    """Soft quality hints; the save still goes through."""
    hints = []
    if title and len(title.strip()) > TITLE_MAX:
        hints.append(f"title has {len(title.strip())} characters; keep it at {TITLE_MAX} or less, focus keyword first")
    if meta_description:
        n = len(meta_description.strip())
        if not META_MIN - 20 <= n <= META_MAX + 5:
            hints.append(f"meta_description has {n} characters; aim for {META_MIN} to {META_MAX}")
    return hints


def seo_required_error(title: str | None, meta_description: str | None) -> str | None:
    """Title and meta description are mandatory when an article is created or replaced."""
    missing = [name for name, value in (("title", title), ("meta_description", meta_description))
               if not (value or "").strip()]
    if not missing:
        return None
    return (f"{' and '.join(missing)} required: every article needs an SEO title and a meta description "
            f"before it leaves the draft. {SEO_FIELDS_GUIDE}")


def surface_warnings(out: str, tools: str = "update_article or edit_content_article") -> str:
    """Make backend warnings (for example a missing meta description) an explicit next step."""
    try:
        data = json.loads(out)
    except ValueError:
        return out
    inner = (data.get("data") or {}) if isinstance(data, dict) else {}
    warnings = inner.get("warnings") or (inner.get("result") or {}).get("warnings")
    if warnings:
        data["action_required"] = (
            " ".join(str(w) for w in warnings)
            + f" Send meta_description now with {tools}. " + SEO_FIELDS_GUIDE)
        return json.dumps(data, ensure_ascii=False)
    return out



def _require_key() -> VisiblyAIClient:
    api_key = get_api_key()
    if not api_key:
        raise APIError(f"API key required. Set VISIBLYAI_API_KEY env var. Sign up at {SIGNUP_URL}", status_code=401)
    return VisiblyAIClient(api_key)


def _bad(message: str) -> str:
    return json.dumps({"error": message})


def _call(method: str, *args) -> str:
    try:
        return _format_result(getattr(_require_key(), method)(*args))
    except Exception as e:  # noqa: BLE001 - every failure becomes a JSON error for the LLM
        return _handle_error(e)


def _with_key(method: str, payload: dict) -> str:
    key = payload.get("idempotency_key") or uuid.uuid4().hex
    payload["idempotency_key"] = key
    out = _call(method, payload)
    try:
        data = json.loads(out)
    except ValueError:
        return out
    data["idempotency_key"] = key  # retry with the same key replays instead of duplicating
    return json.dumps(data, ensure_ascii=False)


def _add_hints(out: str, title: str | None, meta_description: str | None) -> str:
    hints = seo_hints(title, meta_description)
    if not hints:
        return out
    try:
        data = json.loads(out)
    except ValueError:
        return out
    if isinstance(data, dict) and "error" not in data:
        data["seo_hints"] = hints
        return json.dumps(data, ensure_ascii=False)
    return out


def _duplicate_keyword_steps(out: str) -> str:
    """Turn 409 duplicate_keyword (dict detail with query_id) into a numbered next step plus retry_with.

    The package never sends again by itself; a backend field action_required or retry_with stays as it is.
    """
    try:
        data = json.loads(out)
    except ValueError:
        return out
    detail = data.get("detail") if isinstance(data, dict) else None
    if not (data.get("status_code") == 409 and isinstance(detail, dict)
            and detail.get("error") == "duplicate_keyword" and detail.get("query_id") is not None):
        return out
    query_id, article_id = detail["query_id"], detail.get("article_id")
    read = f"get_content_query (query_id {query_id})"
    if article_id is not None:
        read += f" and get_article (article_id {article_id})"
    steps = "\n".join((
        f"1. Read the existing draft with {read}; nothing was changed.",
        "2. Ask the user whether to continue with this query and say that sending again replaces the text "
        "of this draft; the old version stays in the version history.",
        "3. Only with consent, call submit_article_draft again with the values from retry_with and a new "
        "idempotency_key (the payload changes); never create a second query.",
    ))
    retry_with: dict = {"query_id": query_id}
    if detail.get("draft_revision") is not None:
        retry_with["expected_query_revision"] = detail["draft_revision"]
    if detail.get("article_revision") is not None:
        retry_with["expected_article_revision"] = detail["article_revision"]
    for key, value in (("action_required", steps), ("retry_with", retry_with)):
        if key not in data and key not in detail:
            data[key] = value
    return json.dumps(data, ensure_ascii=False)


def submit_article_draft(project_id: int, title: str, content: str, keyword: str, meta_description: str,
                         format: str = "markdown",
                         idempotency_key: str | None = None, language: str = "de", country: str = "de",
                         persona_id: int | None = None, query_id: int | None = None,
                         expected_query_revision: int | None = None, expected_article_revision: int | None = None,
                         target_url: str | None = None) -> str:
    """Save text written by Claude as an article draft. No Visibly generation, 0 Visibly credits.

    title (SEO title, up to 60 characters, focus keyword first) and meta_description (140 to 160
    characters, with a benefit and a call to action) are REQUIRED, in the language of the article.
    An article without them cannot leave the draft.

    Returns editor_url: show this clickable link to the user after saving. The editor
    automatically scores against an analyzed query, also at 0 credits. Use an existing
    ready query_id and its expected_query_revision for full scoring; creating a new
    analysis with create_content_query is separately paid. Never call generation,
    regeneration or paid optimization merely to save or score Claude-written text.

    Without query_id a new content query is created, unless a query with the same keyword, language
    and country exists: then 409 duplicate_keyword with query_id, draft_revision and article_revision.
    target_url binds the draft to an existing page on the project host (otherwise 400 invalid_target_url).
    """
    if not project_id or not (title or "").strip() or not (content or "").strip() or not (keyword or "").strip():
        return _bad("project_id, title, content and keyword are required")
    problem = seo_required_error(title, meta_description)
    if problem:
        return _bad(problem)
    if format not in FORMATS:
        return _bad("format must be html or markdown")
    payload = {"project_id": project_id, "title": title, "content": content, "keyword": keyword, "format": format,
               "meta_description": meta_description.strip(), "language": language, "country": country, "idempotency_key": idempotency_key}
    for name, value in (("persona_id", persona_id), ("query_id", query_id),
                        ("expected_query_revision", expected_query_revision),
                        ("expected_article_revision", expected_article_revision)):
        if value is not None:
            payload[name] = value
    if target_url is not None:
        payload["target_url"] = target_url  # byte-identical; host and scheme are checked by the backend only
    out = _duplicate_keyword_steps(_with_key("submit_article_draft", payload))
    return _add_hints(surface_warnings(out), title, meta_description)


def update_article(article_id: int, expected_revision: int, idempotency_key: str | None = None,
                   title: str | None = None, content: str | None = None, format: str | None = None,
                   meta_description: str | None = None, keywords: list[str] | None = None,
                   project_id: int | None = None) -> str:
    """Edit a draft article; expected_revision must match the current revision (from get_article).

    Partial edits may omit title and meta_description. If the article has no meta_description,
    the response carries action_required: send meta_description (140 to 160 characters) then.
    """
    if not article_id or not expected_revision:
        return _bad("article_id and expected_revision are required")
    fields = {"title": title, "content": content, "meta_description": meta_description, "keywords": keywords}
    if all(v is None for v in fields.values()):
        return _bad("give at least one of title, content, meta_description, keywords")
    if content is not None and format not in FORMATS:
        return _bad("format (html|markdown) is required when content is given")
    payload = {"article_id": article_id, "expected_revision": expected_revision, "idempotency_key": idempotency_key}
    payload.update({k: v for k, v in fields.items() if v is not None})
    if format is not None:
        payload["format"] = format
    if project_id:
        payload["project_id"] = project_id
    return _add_hints(surface_warnings(_with_key("update_article", payload)), title, meta_description)


def get_mcp_operation(operation_id: int) -> str:
    """Status and result of one of your write operations (pending, succeeded, failed)."""
    if not operation_id:
        return _bad("operation_id is required")
    return _call("mcp_operation", operation_id)


def remember(content: str, scope: str = "project", project_id: int | None = None,
             idempotency_key: str | None = None) -> str:
    """Store a fact in your own visibly brain (account or project scope). Needs the key right memory:write."""
    if not (content or "").strip():
        return _bad("content is required")
    if scope not in ("project", "account"):
        return _bad("scope must be project or account")
    if scope == "project" and not project_id:
        return _bad("project_id is required for scope=project")
    payload = {"content": content, "scope": scope, "idempotency_key": idempotency_key}
    if project_id:
        payload["project_id"] = project_id
    return _with_key("remember", payload)

MEETING_RULE_TYPES = ("not_allowed", "preferred", "tone", "hard_rule", "excluded_topic")

def import_meeting_preview(project_id: int, text: str, source: str | None = None) -> str:
    """Turn a meeting transcript into a proposal: brain facts, brand rules, personas, profile fields. Costs credits."""
    if not project_id:
        return _bad("project_id is required")
    body = (text or "").strip()
    if len(body) < 200:
        return _bad("text must have at least 200 characters")
    if len(body) > 60_000:
        return _bad("text must have at most 60000 characters (split the transcript)")
    payload = {"project_id": project_id, "text": body}
    if source:
        payload["source"] = str(source)[:200]
    return _call("import_meeting_preview", payload)

def import_meeting_apply(project_id: int, source: str, facts: list[dict] | None = None,
                         rules: list[dict] | None = None, personas: list[dict] | None = None,
                         brand_profile: dict | None = None, idempotency_key: str | None = None) -> str:
    """Write the reviewed selection from import_meeting_preview (0 credits, idempotent)."""
    if not project_id:
        return _bad("project_id is required")
    if not (source or "").strip():
        return _bad("source is required (name of the transcript, as returned by the preview)")
    facts = facts or []
    rules = rules or []
    personas = personas or []
    brand_profile = brand_profile or {}
    if not (facts or rules or personas or brand_profile):
        return _bad("nothing selected: pass at least one of facts, rules, personas, brand_profile")
    for rule in rules:
        if not isinstance(rule, dict) or rule.get("rule_type") not in MEETING_RULE_TYPES:
            return _bad(f"each rule needs rule_type in {', '.join(MEETING_RULE_TYPES)}")
    for fact in facts:
        if not isinstance(fact, dict) or not str(fact.get("content") or "").strip():
            return _bad("each fact needs content")
    payload = {"project_id": project_id, "source": str(source)[:200], "facts": facts, "rules": rules,
               "personas": personas, "brand_profile": brand_profile, "idempotency_key": idempotency_key}
    return _with_key("import_meeting_apply", payload)


SOCIAL_STATUSES = ("all", "draft", "queued", "scheduled", "failed")
_GROUP_RE = re.compile(r"^[a-f0-9]{32}$")


def create_social_post(project_ids: list[int], texts: dict, image_urls: list[str] | None = None,
                       document_url: str | None = None, document_title: str | None = None,
                       due_at: str | None = None, approve: bool = False,
                       idempotency_key: str | None = None, video_url: str | None = None,
                       video_thumb_ms: int | None = None) -> str:
    """Create a finished social post (text per channel) in one or more projects. 0 credits."""
    if not project_ids or not texts:
        return _bad("project_ids and texts are required")
    if video_url and (image_urls or document_url):
        return _bad("video_url cannot be combined with image_urls or document_url")
    if video_url and len(video_url) > 1024:
        return _bad("video_url must be at most 1024 characters")
    if video_thumb_ms is not None:
        if isinstance(video_thumb_ms, bool) or not isinstance(video_thumb_ms, int):
            return _bad("video_thumb_ms must be an integer")
        if not video_url:
            return _bad("video_thumb_ms requires video_url")
        if not 0 <= video_thumb_ms <= 3600000:
            return _bad("video_thumb_ms must be between 0 and 3600000")
    payload: dict = {"project_ids": project_ids, "texts": texts, "image_urls": image_urls or [],
                     "approve": bool(approve), "idempotency_key": idempotency_key}
    for name, value in (("document_url", document_url), ("document_title", document_title), ("due_at", due_at)):
        if value:
            payload[name] = value
    if video_url:
        payload["video_url"] = video_url
    if video_thumb_ms is not None:
        payload["video_thumb_ms"] = video_thumb_ms
    return _with_key("create_social_post", payload)


def list_social_queue(project_id: int, status: str = "all") -> str:
    if not project_id or status not in SOCIAL_STATUSES:
        return _bad("project_id is required; status must be all|draft|queued|scheduled|failed")
    return _call("list_social_queue", {"project_id": project_id, "status": status})


def approve_social_post(project_id: int, group_id: str, idempotency_key: str | None = None) -> str:
    if not project_id or not _GROUP_RE.fullmatch(group_id or ""):
        return _bad("project_id and a 32-character group_id are required")
    return _with_key("approve_social_post", {"project_id": project_id, "group_id": group_id,
                                             "idempotency_key": idempotency_key})


def delete_social_post(project_id: int, group_id: str, idempotency_key: str | None = None) -> str:
    if not project_id or not _GROUP_RE.fullmatch(group_id or ""):
        return _bad("project_id and a 32-character group_id are required")
    return _with_key("delete_social_post", {"project_id": project_id, "group_id": group_id,
                                            "idempotency_key": idempotency_key})
