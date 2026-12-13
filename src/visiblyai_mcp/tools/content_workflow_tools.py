"""Complete Visibly content lifecycle tools for Claude/MCP."""
from __future__ import annotations

import json
import uuid
from typing import Annotated, Any, Literal

from pydantic import Field

from ..api_client import APIError, VisiblyAIClient
from ..config import SIGNUP_URL, get_api_key
from .content_write_tools import seo_hints, seo_required_error, surface_warnings
from .paid_tools import _format_result, _handle_error


def _call(tool: str, payload: dict[str, Any], hints: dict[int, str] | None = None) -> str:
    """Call an allowlisted workflow endpoint and format the result, converting any error to JSON.

    ``hints`` maps an HTTP status to a plain-language explanation added as ``hint``
    (pattern of ``project_tools._PAGE_FACTS_HINTS``); a backend field ``hint`` is never overwritten.
    """
    api_key = get_api_key()
    if not api_key:
        return _handle_error(APIError(
            f"API key required. Set VISIBLYAI_API_KEY env var. Sign up at {SIGNUP_URL}", status_code=401,
        ))
    try:
        return _format_result(VisiblyAIClient(api_key).content_workflow(tool, payload))
    except Exception as exc:  # noqa: BLE001 - MCP returns structured errors to Claude
        out = _handle_error(exc)
        if hints and isinstance(exc, APIError) and exc.status_code in hints:
            out = _add_field(out, "hint", hints[exc.status_code])
        return out


def _add_field(out: str, key: str, value: Any) -> str:
    """Add ``key`` to a JSON tool output unless the output or the backend (detail, data.result) already has it."""
    try:
        data = json.loads(out)
    except ValueError:
        return out
    if not isinstance(data, dict):
        return out
    nested = [data.get("detail"), data.get("data")]
    if isinstance(data.get("data"), dict):
        nested.append(data["data"].get("result"))
    if key in data or any(isinstance(item, dict) and key in item for item in nested):
        return out
    data[key] = value
    return json.dumps(data, indent=2, ensure_ascii=False, default=str)


def _duplicate_keyword(out: str) -> dict | None:
    """The detail of a 409 duplicate_keyword with query_id, otherwise None."""
    try:
        data = json.loads(out)
    except ValueError:
        return None
    detail = data.get("detail") if isinstance(data, dict) else None
    if (data.get("status_code") == 409 and isinstance(detail, dict)
            and detail.get("error") == "duplicate_keyword" and detail.get("query_id") is not None):
        return detail
    return None


def list_articles(project_id: int, status: str = "all", limit: int = 25, offset: int = 0) -> str:
    """List project articles and metadata; no text is returned unless get_article is used."""
    return _call("list_articles", {"project_id": project_id, "status": status, "limit": limit, "offset": offset})


def get_content_query(query_id: int, project_id: int | None = None, include_draft: bool = False,
                      draft_offset: int = 0, draft_limit: int = 12000) -> str:
    """Read query context and optionally a bounded, paginated saved draft.

    excluded_terms lists the terms excluded for this query only, sorted in comparison form
    (casefold), [] when nothing is excluded; change it with update_content_query_terms.
    It is not briefing.excluded_topics.
    """
    return _call("get_content_query", {"query_id": query_id, "project_id": project_id,
                                        "include_draft": include_draft, "draft_offset": draft_offset,
                                        "draft_limit": draft_limit})


TargetUrl = Annotated[str | None, Field(
    max_length=1000,
    description="Existing page on the project host this query (or draft) is for, from list_pages. "
                "Checked by the server; another host gives 400 invalid_target_url.",
)]


def create_content_query(project_id: int, keyword: str, country: str = "de", language: str = "de",
                         persona_id: int | None = None, source_query_id: int | None = None,
                         target_url: TargetUrl = None) -> str:
    """Run paid SERP/content analysis and create a query. Requires content:write and spending:execute.

    Check list_content_queries and list_pages first; the analysis cost is unchanged.
    Language version: pass source_query_id (an existing query in the same project) to link the new
    query as its language version. language must differ from the source; translate the keyword
    yourself first, then score the translated draft against this new query.
    target_url binds the query to an existing page on the project host. The response carries page
    and page_match (url, keyword, ambiguous with candidates, none, not_in_inventory); a URL outside
    the project host gives 400 invalid_target_url. A known keyword (same language and country) gives
    409 duplicate_keyword with query_id: continue with that query, never create a second one.
    """
    payload: dict[str, Any] = {"project_id": project_id, "keyword": keyword, "country": country,
                               "language": language, "persona_id": persona_id}
    if source_query_id is not None:
        payload["source_query_id"] = source_query_id
    if target_url is not None:
        payload["target_url"] = target_url  # byte-identical; host and scheme are checked by the backend only
    out = _call("create_content_query", payload)
    detail = _duplicate_keyword(out)
    if detail is not None:
        query_id = detail["query_id"]
        out = _add_field(out, "action_required", "\n".join((
            f"1. Read the existing query with get_content_query (query_id {query_id}); nothing was created.",
            "2. Ask the user whether to continue with this query.",
            f"3. Continue with query_id {query_id} (for example submit_article_draft with query_id); "
            "never create a second query for this keyword.",
        )))
    return out


def save_content_query_draft(query_id: int, expected_revision: int, content: str, title: str,
                             meta_description: str, format: Literal["html", "markdown"] = "html",
                             project_id: int | None = None) -> str:
    """Save an editor draft with revision CAS. The content is sanitized and nothing is published.

    title (SEO title, up to 60 characters, focus keyword first) and meta_description (140 to 160
    characters, with a benefit and a call to action) are REQUIRED, in the language of the article.
    """
    problem = seo_required_error(title, meta_description)
    if problem:
        return json.dumps({"error": problem})
    out = _call("save_content_query_draft", {"query_id": query_id, "project_id": project_id,
                                             "expected_revision": expected_revision, "title": title,
                                             "meta_description": meta_description.strip(),
                                             "content": content, "format": format})
    out = surface_warnings(out, "save_content_query_draft (same expected_revision rules, with meta_description)")
    hints = seo_hints(title, meta_description)
    if hints:
        data = json.loads(out)
        if isinstance(data, dict) and "error" not in data:
            data["seo_hints"] = hints
            out = json.dumps(data, ensure_ascii=False)
    return out


def generate_article_from_query(query_id: int, project_id: int | None = None, improve: bool = False) -> str:
    """Queue AI article generation from a ready query; requires spending:execute."""
    return _call("generate_article_from_query", {"query_id": query_id, "project_id": project_id, "improve": improve})


def optimize_content_draft(query_id: int, kind: Literal["terms", "header_terms", "entities", "fanout", "structure",
                           "readability", "style"], draft_content: str, project_id: int | None = None) -> str:
    """Return a measured, paid optimization proposal. Does not save; requires spending:execute."""
    return _call("optimize_content_draft", {"query_id": query_id, "project_id": project_id,
                                             "kind": kind, "draft_content": draft_content})


# Same limits as the app ToolSpec (visibly-app #1505, package mcp 0.7.2): up to 50 terms per list,
# 1 to 100 characters each. The server trims; this package sends the terms unchanged.
QueryTerms = Annotated[
    list[Annotated[str, Field(min_length=1, max_length=100)]],
    Field(max_length=50, description="Terms, case-insensitive; up to 50 per call, 1 to 100 characters each."),
]

_NO_TERMS = ("No terms given. Pass at least one term in add or remove; "
             "get_content_query shows the current excluded_terms.")
_TERMS_ROUTE_MISSING = "Term exclusion per query is not available on the server yet."


def update_content_query_terms(query_id: Annotated[int, Field(ge=1)], project_id: Annotated[int, Field(ge=1)],
                               add: QueryTerms | None = None, remove: QueryTerms | None = None) -> str:
    """Exclude terms for this query only (add) or include them again (remove). Requires content:write, 0 credits.

    add and remove act on the stored list (never a full replacement); at most 200 excluded terms per
    query (more is 422 excluded_terms_limit). The server will trim each term and collapse whitespace;
    after that a term must have 1 to 100 characters, an empty term is 422.
    The project-wide brand rule excluded_term stays untouched.
    The response holds query_id, excluded_terms and rescored. excluded_terms is the full stored list
    in comparison form (casefold, e.g. "Straße" becomes "strasse"), sorted.
    Rescoring the saved draft is best effort: rescored false means the exclusion is saved but the
    stored score is still the old one; then call score_text with query_id and the saved draft
    (get_content_query with include_draft) again before you tell the user any score.
    A query of another owner or of another project than project_id is 404 not_found.
    403 key_scope_required means the API key needs the scope content:write.
    403 stage_disabled means the write tools are switched off on the server; do not retry the call.
    503 excluded_terms_unavailable means the storage is not ready yet.
    """
    if not add and not remove:
        return json.dumps({"error": "no_terms_given", "message": _NO_TERMS})
    out = _call("update_content_query_terms", {"query_id": query_id, "project_id": project_id,
                                                "add": list(add or []), "remove": list(remove or [])})
    data = json.loads(out)
    detail = data.get("detail") if isinstance(data, dict) else None
    if data.get("status_code") == 404 and not (isinstance(detail, dict) and detail.get("error")):
        # A 404 without error code is the FastAPI route-missing body: the server predates visibly-app #1505.
        return json.dumps({"error": "feature_unavailable", "message": _TERMS_ROUTE_MISSING, "status_code": 404,
                           "detail": {"error": "feature_unavailable", "message": _TERMS_ROUTE_MISSING}}, indent=2)
    return out


def change_article_status(article_id: int, new_status: Literal["approved", "rejected", "archived", "queued"],
                          project_id: int | None = None) -> str:
    """Review an article. Approval requires content:approve and triggers the normal CMS webhook.

    Queueing additionally requires spending:execute, content plan access, member budget and owner credits.
    Approval needs title and meta_description: a missing meta_description is generated from the first
    paragraph (response field seo_generated); if that is impossible, the call fails with 422 seo_fields_missing.
    """
    return _call("change_article_status", {"article_id": article_id, "project_id": project_id,
                                            "new_status": new_status})


def edit_content_article(article_id: int, expected_revision: int, title: str | None = None,
                         content: str | None = None, format: Literal["html", "markdown"] | None = None,
                         meta_description: str | None = None, keywords: list[str] | None = None,
                         search_intent: str | None = None, recommended_page_type: str | None = None,
                         project_id: int | None = None, idempotency_key: str | None = None) -> str:
    """Full editor update for editable statuses. Creates a backup and checks the revision.

    Partial edits may omit title and meta_description. If the article has no meta_description,
    the response carries action_required: send meta_description (140 to 160 characters) then.
    """
    payload: dict[str, Any] = {"article_id": article_id, "expected_revision": expected_revision,
                               "idempotency_key": idempotency_key or uuid.uuid4().hex}
    for key, value in (("title", title), ("content", content), ("format", format),
                       ("meta_description", meta_description), ("keywords", keywords),
                       ("search_intent", search_intent), ("recommended_page_type", recommended_page_type),
                       ("project_id", project_id)):
        if value is not None:
            payload[key] = value
    return surface_warnings(_call("edit_content_article", payload))


def regenerate_content_article(article_id: int, project_id: int | None = None) -> str:
    """Queue paid regeneration for an eligible article; requires spending:execute."""
    return _call("regenerate_content_article", {"article_id": article_id, "project_id": project_id})


def list_cms_connections(project_id: int) -> str:
    """List project CMS connections without returning credentials or webhook secrets; requires cms:manage."""
    return _call("list_cms_connections", {"project_id": project_id})


def create_cms_connection(project_id: int, cms_type: Literal["webhook", "wordpress", "shopify", "flask_blog"],
                           label: str = "", config: dict[str, str] | None = None,
                           webhook_url: str | None = None,
                           webhook_events: list[Literal["article.approved", "article.updated", "article.published"]] | None = None) -> str:
    """Create a CMS connection (cms:manage). A generated webhook secret is returned once and must be placed in the host secret store."""
    payload: dict[str, Any] = {"project_id": project_id, "cms_type": cms_type, "label": label,
                               "config": config or {}, "webhook_events": webhook_events or ["article.approved", "article.updated"]}
    if webhook_url:
        payload["webhook_url"] = webhook_url
    return _call("create_cms_connection", payload)


def test_cms_connection(project_id: int, connection_id: int) -> str:
    """Test CMS credentials and signed webhook delivery. Requires cms:manage."""
    return _call("test_cms_connection", {"project_id": project_id, "connection_id": connection_id})


def delete_cms_connection(project_id: int, connection_id: int) -> str:
    """Delete a CMS connection. Requires cms:manage."""
    return _call("delete_cms_connection", {"project_id": project_id, "connection_id": connection_id})


def create_contentpilot_key(project_id: int) -> str:
    """Create/rotate a project-scoped Pull API key. Plaintext is returned once; requires cms:manage."""
    return _call("create_contentpilot_key", {"project_id": project_id})


def get_contentpilot_key_status(project_id: int) -> str:
    """Read masked project Pull API key status. Requires cms:manage."""
    return _call("get_contentpilot_key_status", {"project_id": project_id})


def revoke_contentpilot_key(project_id: int) -> str:
    """Revoke the project's Pull API key. Requires cms:manage."""
    return _call("revoke_contentpilot_key", {"project_id": project_id})


def publish_article(article_id: int, project_id: int, connection_id: int,
                    publish_status: Literal["draft", "publish"] = "draft") -> str:
    """Publish an approved article to a push CMS. Requires content:publish; webhook pull CMS runs on approval instead.

    The backend fills in a missing meta_description from the first paragraph and refuses (422
    seo_fields_missing) only if nothing can be derived; add title and meta_description first.
    """
    return _call("publish_article", {"article_id": article_id, "project_id": project_id,
                                     "connection_id": connection_id, "publish_status": publish_status})


def update_cms_article(article_id: int, project_id: int, connection_id: int) -> str:
    """Update the website from the saved Visibly article. Requires content:publish.

    Check get_article_workflow first: another published article may own this URL.
    A webhook receipt is not completion. Verify delivery and live content with get_article_workflow.
    """
    return _call("update_cms_article", {"article_id": article_id, "project_id": project_id,
                                        "connection_id": connection_id})


def get_article_workflow(article_id: int, project_id: int, compare_live: bool = False) -> str:
    """Read editor links, published article conflicts and the last CMS transfer status (0 credits).

    With compare_live, compare the saved revision's text, links, images, structure and metadata
    against the website. Missing metadata is unknown. Writes nothing; accepted is not completed.
    """
    return _call("get_article_workflow", {"article_id": article_id, "project_id": project_id,
                                          "compare_live": compare_live})


def pull_live_article(article_id: int, project_id: int) -> str:
    """Read website content and its comparison with Visibly as a proposal; nothing is saved or published."""
    return _call("pull_live_article", {"article_id": article_id, "project_id": project_id})


_LIVE_CHECK_RATE_LIMITED = (
    "The URL is saved. The immediate live check was skipped because of the hourly limit; do not repeat "
    "this call. The next sync checks the page; read the state with content_sync_status."
)


def set_article_live_url(article_id: int, project_id: int, published_url: str | None) -> str:
    """Connect or disconnect the public page URL of an article and check it once right away.

    Used for editor pull, CMS writeback and the live sync; every plan, 0 credits. Only a URL on the
    project host is checked; never guess the URL, use the real address of the published page.
    The response carries page, page_match, live_state (live, revision, not_live, unknown, dismissed
    = no longer checked automatically after a revert, null = not checked yet), status and live_check
    (done, rate_limited, skipped). At most 60 immediate checks per project and hour. A draft or
    approved article can become published without a webhook when the page is live. Follow-up tool:
    content_sync_status.
    """
    out = _call("set_article_live_url", {"article_id": article_id, "project_id": project_id,
                                         "published_url": published_url})
    try:
        result = (json.loads(out).get("data") or {}).get("result") or {}
    except (ValueError, AttributeError):
        return out
    if isinstance(result, dict) and result.get("live_check") == "rate_limited":
        out = _add_field(out, "hint", _LIVE_CHECK_RATE_LIMITED)
    return out


def list_article_backups(article_id: int, project_id: int) -> str:
    """List saved editor and CMS versions without their content."""
    return _call("list_article_backups", {"article_id": article_id, "project_id": project_id})


def get_article_backup(backup_id: int, project_id: int, content_offset: int = 0,
                       content_limit: int = 12000) -> str:
    """Read one saved version in bounded content chunks."""
    return _call("get_article_backup", {"backup_id": backup_id, "project_id": project_id,
                                         "content_offset": content_offset, "content_limit": content_limit})


def restore_article_backup(backup_id: int, project_id: int, expected_revision: int) -> str:
    """Restore a saved version only if the current article revision still matches."""
    return _call("restore_article_backup", {"backup_id": backup_id, "project_id": project_id,
                                             "expected_revision": expected_revision})


def get_optimizer_settings(project_id: int) -> str:
    """Read optimizer/autolink settings, limits, and latest run."""
    return _call("get_optimizer_settings", {"project_id": project_id})


def update_optimizer_settings(project_id: int, enabled: bool | None = None, autolink_enabled: bool | None = None,
                              autolink_max_per_article: int | None = None) -> str:
    """Change scheduled optimizer or approval-time autolink settings. Requires content:write."""
    payload: dict[str, Any] = {"project_id": project_id}
    for key, value in (("enabled", enabled), ("autolink_enabled", autolink_enabled),
                       ("autolink_max_per_article", autolink_max_per_article)):
        if value is not None:
            payload[key] = value
    return _call("update_optimizer_settings", payload)


def run_content_optimizer(project_id: int) -> str:
    """Start a paid content optimizer run. Requires content:write and spending:execute."""
    return _call("run_content_optimizer", {"project_id": project_id})


def list_optimizer_suggestions(project_id: int, status: Literal["open", "done"] = "open",
                               kind: Literal["snippet", "link", "topic"] | None = None,
                               limit: int = 50, offset: int = 0) -> str:
    """List optimizer suggestions for review."""
    return _call("list_optimizer_suggestions", {"project_id": project_id, "status": status, "kind": kind,
                                                 "limit": limit, "offset": offset})


def approve_optimizer_suggestion(suggestion_id: int) -> str:
    """Apply an optimizer suggestion; requires content:approve.

    Snippet and link changes additionally require content:publish for automatic CMS writeback.
    Topic suggestions only create a query and do not require publishing rights.
    """
    return _call("approve_optimizer_suggestion", {"suggestion_id": suggestion_id})


def reject_optimizer_suggestion(suggestion_id: int) -> str:
    """Reject an optimizer suggestion; requires content:write."""
    return _call("reject_optimizer_suggestion", {"suggestion_id": suggestion_id})


def undo_optimizer_suggestion(suggestion_id: int) -> str:
    """Undo a snippet/link suggestion including CMS writeback; requires content:approve and content:publish."""
    return _call("undo_optimizer_suggestion", {"suggestion_id": suggestion_id})


ProjectId = Annotated[int, Field(ge=1, description="Project ID from list_projects.")]

_SYNC_HINTS = {
    403: "This API key or your project role has no access to the content sync. Ask the user for a key "
         "with the right content:write and a role with content access.",
    404: "Project not found for this API key. Check project_id with list_projects; do not probe other IDs.",
}
_SYNC_RUN_HINTS = {
    **_SYNC_HINTS,
    429: "Hourly limit for content sync runs reached. Start the next run at the earliest after retry_after "
         "seconds, never in a loop; read the current state with content_sync_status.",
}


def content_sync_status(project_id: ProjectId) -> str:
    """Read the content sync state of a project: live, revision, duplicate and inventory counts.

    Read-only, 0 credits, fetches nothing from the website. Fields: live, revision, not_live, unknown,
    unchecked, ambiguous, auto_published, duplicate_queries, duplicate_articles, last_checked_at,
    inventory_state, inventory_error. auto_published counts articles the sync set to published
    automatically that are not confirmed yet; they can be reverted in Visibly. unchecked counts
    articles with a check URL that were never checked. duplicate_articles lists groups of duplicate
    articles: only report them, merging happens in the web interface. inventory_error gives the
    reason the page inventory could not be loaded, otherwise null.
    """
    return _call("content_sync_status", {"project_id": project_id}, hints=_SYNC_HINTS)


def content_sync_run(project_id: ProjectId) -> str:
    """Read the project website and set articles detected as live to published without a webhook; only on explicit user request.

    Needs an API key with content:write; every plan, 0 credits. At most 3 runs per project and hour,
    shared with the web interface; 429 content_sync_rate_limited carries retry_after. Status changes
    can be reverted in Visibly. The run starts in the background; on a timeout do not start it again,
    read the state with content_sync_status. Response fields: linked, ambiguous, unmatched,
    duplicate_queries, duplicate_articles, checks_queued, inventory_state, inventory_error.
    """
    return _call("content_sync_run", {"project_id": project_id}, hints=_SYNC_RUN_HINTS)


TOOLS = (
    get_content_query, create_content_query, save_content_query_draft,
    generate_article_from_query, optimize_content_draft, update_content_query_terms, change_article_status,
    edit_content_article, regenerate_content_article,
    list_cms_connections, create_cms_connection, test_cms_connection, delete_cms_connection,
    create_contentpilot_key, get_contentpilot_key_status, revoke_contentpilot_key,
    publish_article, update_cms_article, get_article_workflow, pull_live_article, set_article_live_url,
    list_article_backups, get_article_backup, restore_article_backup,
    get_optimizer_settings, update_optimizer_settings,
    run_content_optimizer, list_optimizer_suggestions, approve_optimizer_suggestion,
    reject_optimizer_suggestion, undo_optimizer_suggestion,
    content_sync_status, content_sync_run,
)


def tool_definitions() -> list[dict[str, Any]]:
    """Share the stdio tools' schemas, titles, annotations and permission guidance with the HTTP transport.

    title and annotations come from ``annotations.TOOL_ANNOTATIONS``, the same table the
    stdio registration uses; annotations is a plain dict with the read-only, destructive and open-world hints.
    """
    from mcp.server.fastmcp.tools import Tool

    from .annotations import tool_options

    definitions = []
    for function in TOOLS:
        tool = Tool.from_function(function, **tool_options(function.__name__))
        definitions.append({
            "name": tool.name,
            "title": tool.title,
            "description": tool.description,
            "inputSchema": tool.parameters,
            "annotations": tool.annotations.model_dump(exclude_none=True),
        })
    return definitions
