# Changelog

All notable changes to `visiblyai-mcp-server` are documented in this file.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versioning follows [SemVer](https://semver.org/).

## [Unreleased]

Source: visibly-app #1505 (rebuild of #864, app package mcp 0.7.2), merged in the app develop branch; requires #1505 to be live in production; not published to PyPI (nicht auf PyPI veröffentlicht). Contracts karte-896 v001 and karte-1512 v001.

Requires visibly-app content_sync to be live. Contract karte-1623 v001. Pull API, webhook and SDK are unchanged (`visibly-ai-cms-connector`, `visiblyai` and `anycms` are not affected).

### Added
- New tools `content_sync_status(project_id)` (read-only, 0 credits: live, revision, unchecked, auto_published, duplicate and inventory counts) and `content_sync_run(project_id)` (`content:write`, 0 credits, at most 3 runs per project and hour; sets articles detected as live to published, reversible in Visibly). Both are offered to the remote server through `tool_definitions()`; the registry now holds 94 tools.
- `target_url` on `create_content_query` and `submit_article_draft`: binds query and draft to an existing page on the project host, passed through unchanged (400 `invalid_target_url` from the backend otherwise). Responses carry `page` and `page_match`; `submit_article_draft` also `live_state` and `live_check`.
- `list_pages(without_query=true)` lists only pages without a content query; the description names the new fields (`target_keyword`, `queries`, `articles` with `live_state`, `has_query`, `duplicate_queries`, `duplicate_articles`). The key is only sent when set.
- 409 `duplicate_keyword` with `query_id` now carries a numbered `action_required` (read, ask the user, then resend with `retry_with` and a new idempotency key; never a second query); `submit_article_draft` adds `retry_with` with `query_id` and the revisions. The package never resends by itself.
- `hint` on 403 and 404 of the sync tools, on 429 of `content_sync_run`, on 403 of `list_pages` and when `set_article_live_url` reports `live_check` `rate_limited`. A backend field with the same name is never overwritten.
- New: `update_content_query_terms` (exclude terms for one query only, or include them again). Signature `update_content_query_terms(query_id, project_id, add, remove)`, requires `content:write`, 0 credits. Both lists act on the stored list (never a full replacement), up to 50 terms per list, 1 to 100 characters each after the server trims and collapses whitespace (an empty term is 422), at most 200 per query (422 `excluded_terms_limit`). The response carries `query_id`, the full stored `excluded_terms` (casefold, sorted) and `rescored`; `rescored: false` means the exclusion is saved but the stored score is still the old one, so the agent calls `score_text` again. Errors pass through with code and detail: 403 `key_scope_required` (key without `content:write`), 403 `stage_disabled` (write tools off, do not retry), 403 `role_read_only`, 404 `not_found` (other owner or other project than `project_id`), 503 `excluded_terms_unavailable`. Calling it with both lists empty returns `no_terms_given` without a request; a server without the route returns `feature_unavailable`. Also offered to the remote server through `tool_definitions()`.
- `score_text` reports `scoring.excluded_terms` and `nss.terms_unavailable_reason`; `term_score` is null without terms ("not available, not 0"). The reasons are `no_usable_pages`, `too_few_usable_pages`, `all_terms_excluded` and `no_terms`, otherwise null. `scoring.excluded_terms` is the sorted union of this query's exclusions and the project's brand rule `excluded_term` ([] without exclusions, null only without NSS); `scoring.scorer` is `score_draft-nss-2026-12-09-v8`. The package passes these fields through unchanged. `get_content_query` documents `excluded_terms` (this query only, casefold, sorted, [] when empty).

### Changed
- `set_article_live_url` documents `page`, `page_match`, `live_state`, `status` and `live_check` (`done`, `rate_limited`, `skipped`); available in every plan, no plan restriction mentioned anymore.
- 429 errors keep a structured `detail` (for example `content_sync_rate_limited` with `retry_after`); the message is unchanged.
- Skill `content-nss-optimize`: new section "Existing pages, duplicates and live sync" (check before creating, `target_url`, 409 handling, live URL and sync only on request), synchronized into the three plugin copies.
- Server errors (5xx) keep a structured `detail` from the backend, so codes such as `excluded_terms_unavailable` (503) reach the agent. The message still starts with `Server error (`.
- Skill `content-nss-optimize`: a null `term_score` means no term round; term exclusion only on explicit user request. It now separates the query list (`get_content_query`, changeable with `update_content_query_terms`) from the scoring list (`score_text`, which also holds the brand rule `excluded_term`), shows a null `term_score` as "not measurable" and re-scores after `rescored: false`.

### Development
- New GitHub Actions workflow `tests.yml` runs `pytest -m "not integration"` on pull requests to develop, master and main (path filter, concurrency per branch, no secrets); the new optional extra `test` (pytest, pyyaml) installs the test tools, and `pyproject.toml` registers the markers `integration` (set automatically for `tests/integration/`) and `expensive` with `--strict-markers`. Contract karte-1323 v001, no version change.
- The `test` extra now requires `pytest>=8.2.1,<10`: pytest 8.0.0 to 8.2.0 abort collection with exit 4 (`PermissionError`) when an unreadable directory sits next to any parent directory of a test (pytest issue #12120, fixed in 8.2.1), which turned `test_k1_4_unregistered_marker_is_rejected` red. The test is hardened: it requires exit code 2 and the message `'netwrk' not found in markers configuration option`, reports return code, interpreter, pytest version and `PYTEST_*` variable names (no values) on failure, and has counterchecks (registered marker passes, config without `--strict-markers` is reported as not rejected). The old floor in the history document `docs/contracts/karte-1323_v001.md` stays unchanged on purpose. Contract karte-1624 v002, no version change.

## [0.19.0] - 2026-11-12

Not published to PyPI yet (nicht auf PyPI veröffentlicht). Contract chatgpt-plugin v001, milestone 12 (K12.1, K12.2).

### Added
- Third MCP annotation `openWorldHint` for every tool, always set as a boolean, from the same table `visiblyai_mcp/tools/annotations.py`. `true` for the 21 tools that query arbitrary public domains, URLs, live search results or public search market data, and for the 8 tools that send content to the user's configured CMS or social account (`publish_article`, `update_cms_article`, `change_article_status`, `test_cms_connection`, `approve_optimizer_suggestion`, `undo_optimizer_suggestion`, `create_social_post`, `approve_social_post`); `false` for tools limited to the connected account and its own projects, or to static content.
- Every table entry carries `justification`: one English sentence per hint (read-only, destructive, open-world) for the ChatGPT review portal. It stays in the table and is not sent to MCP clients.
- `list_tools()` and `tool_definitions()` now return `readOnlyHint`, `destructiveHint` and `openWorldHint` for every tool.

## [0.18.0] - 2026-11-12

Not published to PyPI (nicht auf PyPI veröffentlicht); publication waits for Antonio's go.

### Added
- Every tool carries a `title` and MCP annotations (`readOnlyHint`, `destructiveHint`, both always set) from one table, `visiblyai_mcp/tools/annotations.py`. A tool without table entry fails at import with `KeyError`.
- `tool_definitions()` also returns `title` and `annotations` for the remote server, with the same values as `list_tools()`.
- Classification: `readOnlyHint: true` only for reads without credits and without any write effect; credit-spending reads have `readOnlyHint: false`; tools that delete, overwrite (even with a backup), publish, send outward or revoke access have `destructiveHint: true`.

### Changed
- `mcp` lower bound raised to `>=1.10.0` (still `<2.0.0`): the first SDK release whose `FastMCP.tool` and `Tool.from_function` accept `title` (`annotations` came with 1.7.0). Checked in the 1.9.4 and 1.10.0 wheels; release: https://github.com/modelcontextprotocol/python-sdk/releases/tag/v1.10.0

## [0.17.0] - 2026-11-11

### Added
- `get_skill` takes an optional `lang` (`de` or `en`, default `en`) and passes it to the API only when set. `name='list'` honors it too.
- `create_content_query` accepts `source_query_id` to create a language version of an existing query (same project, different language). The key is only sent when set, so older Visibly backends keep working.

## [0.16.1] - 2026-11-03

### Fixed
- Articles from agents often had no meta description. `submit_article_draft` now takes `meta_description` and `save_content_query_draft` takes `title` and `meta_description`, all REQUIRED (title up to 60 characters with the focus keyword first, meta description 140 to 160 characters with benefit and call to action, same language as the article). Empty values are refused before any call; lengths outside the range produce `seo_hints`.
- `update_article` and `edit_content_article` stay optional for partial edits, but when the article has no meta description the answer now carries `action_required` asking for it. Needs the matching visibly-app release (it also fills a missing meta description on approval and publish, or answers 422 `seo_fields_missing`).

### Changed
- Breaking for callers that pass positional arguments: `submit_article_draft(project_id, title, content, keyword, meta_description, format, ...)` and `save_content_query_draft(query_id, expected_revision, content, title, meta_description, format, project_id)`.

## [0.16.0] - 2026-10-29

### Added
- `get_site_health`, `list_site_findings`, `get_page_facts`: read the stored site crawl of a project (site health score with history, issues with affected URLs, facts of a single page). 0 credits. Requires the matching visibly-app release.

### Changed
- `crawl_website`, `onpage_analysis`, `check_structured_data`: answer from the stored crawl when one exists (0 credits, `source`, `crawled_at`, `truncated`); `crawl_website` accepts `max_pages` 1 to 500 for stored crawls (live crawls stay at 10).

## [0.15.0] - 2026-10-28

### Added
- `create_social_post`: optional `video_url` (public https MP4, up to 100 MB, copied into visibly's media storage) and `video_thumb_ms` (cover frame in milliseconds, only with a video). One video per post, no mix with `image_urls` or `document_url`, not for `google_business`. Instagram posts as a Reel. Media of own posts are deleted about 48 hours after publishing. Requires the matching visibly-app release.

## [0.14.0] - 2026-10-21

### Added
- Social post tools: `create_social_post`, `list_social_queue`, `approve_social_post` and `delete_social_post` (88 tools). Available through both MCP transports.

## [0.13.1] - 2026-09-29

### Changed
- `import_meeting_preview` / `import_meeting_apply`: brand rule type `excluded_topic` is accepted (`MEETING_RULE_TYPES`, server validation and tool description), matching the Visibly app's excluded topics per project.
- Plugin bundles 1.0.2 for Claude, Codex and Copilot: `content-nss-optimize` keeps published URLs/slugs and existing links fixed (verifiably dead links are reported, not swapped) and never makes a topic from `briefing.excluded_topics` the subject, title or H1.
- Claude and Copilot marketplace catalogs now carry the plugin version 1.0.2 (they still said 1.0.0).

### Documentation
- Add a shared agent handoff for plugin releases, MCP transports, article/CMS status,
  95% text tolerance, marketing downloads and verification evidence (2026-09-27).
- Add an `AGENTS.md` entry point and correct stale tool-count/version-source
  guidance. These documentation changes do not create a new package or ZIP release.

## [0.13.0] - 2026-09-27

### Added
- `get_article_workflow`: free, read-only editor links, duplicate published-article detection, last CMS transfer status and optional live content comparison. Available through both MCP transports (84 tools).
- Plugin bundles 1.0.1 for Claude, Codex and Copilot: distinguish saving, importing the website version and publishing; resolve article identity before updating; verify live content after asynchronous receipt.

### Fixed
- Plugin archive names now use each manifest's release version.
- Restore collection of the revision-safe editor/version mapping test.

## [0.12.1] - 2026-09-27

### Fixed
- Document spending permission, plan access, member budget and owner credits when queueing articles.
- Document the additional `content:publish` permission for optimizer snippet/link approval and undo.
- Limit source distributions to package source, tests and release metadata; exclude local exports and old build artifacts.

### Added
- Portable `content-nss-optimize` skill: agent-written articles, bounded self-revision toward a measured NSS target, free scoring and draft handoff; included in the offline skill fallback.
- Direct article editor link after handing over Claude-written text, with guidance for free saving and deterministic scoring without Visibly generation.
- Shared content workflow endpoint mapping and tool definitions for the remote HTTP transport, keeping its 29 new tools aligned with the stdio package.

## [0.12.0] - 2026-09-26

### Added
- Complete content workflow tools: create/analyze content queries, read and revision-save query/article drafts, generate/regenerate articles, request measured quick optimizations, approve/reject/archive/queue articles, manage CMS connections and project Pull keys, publish/update push-CMS articles, sync live pages, and inspect/restore editor versions.
- CMS/publish/write tools document their separate API-key scopes and paid actions; generated webhook secrets and Pull keys are one-time values. Hosting environment variables remain managed by the selected provider.

## [0.11.0] - 2026-09-11

### Added
- `import_meeting_preview` (15 credits, key holder pays, nothing written): turns a meeting or call transcript into a proposal with brain facts (category plus typed entities), brand rules, personas and brand profile fields, so the user can review before anything lands.
- `import_meeting_apply` (0 credits, idempotent via `idempotency_key`): writes the reviewed selection. Facts go into the key holder's brain (`memory:write`), rules, personas and profile fields into the project (`content:write` plus a content write role).

## [0.10.0] - 2026-09-10

### Added
- `remember` (stage 2D of write-back, 0 credits, needs the key right `memory:write`): stores a fact in the key holder's own visibly brain, account-wide or for one project; `recall` and the SEO copilot chat read the same graph. Idempotent via `idempotency_key`, the server derives a stable memory id from the operation so retries never duplicate.

## [0.9.0] - 2026-09-08

### Added
- Three write tools (stage 2A of write-back, 0 credits, need the key right `content:write` granted in the visibly settings): `submit_article_draft` hands your own text over as an article draft (query, draft and article in one transaction, HTML sanitized), `update_article` edits a draft or rejected article guarded by `expected_revision`, `get_mcp_operation` reads the status of a write operation. Every call carries an `idempotency_key` (generated when omitted and echoed back) so retries replay instead of duplicating.

## [0.8.0] - 2026-09-08

### Added
- 15 read-only project-data and content tools (0 credits): Search Console clusters and keywords, GA4 insights, revenue, scorecard, EEAT, pages, internal links, `recall`, articles, content queries, briefing, status and `score_text`.

## [0.7.2] - 2026-09-06

### Fixed
- Register and credit-management links now point to the app (`https://app.visibly-ai.com/register`, `https://app.visibly-ai.com/settings`) instead of the marketing domain; the stale `antonioblago.com` support block in INSTALL.md is gone.
- Subscription tables in README and INSTALL show the current tiers (Standard €49 / 9,000 credits, Pro €149 / 30,000, Agency €499 / 90,000).

## [0.7.1] - 2026-08-01

### Fixed
- The default native API base URL now uses the production app host at `https://app.visibly-ai.com/api/v1/mcp`.

## [0.7.0] - 2026-08-01

### Changed
- All API-backed tools now use the native visibly-app FastAPI backend. The production host correction ships in 0.7.1.
- RAG search uses the shared `VisiblyAIClient` transport again; the temporary split `VISIBLYAI_RAG_URL` path is removed.
- Signup, credit-management, homepage, and documentation URLs now point to Visibly AI.
- The backend owner and release documentation now reflect the 33 registered tools.

### Added
- `VISIBLYAI_API_URL` can override the complete API base URL for local development or staging.

### Notes
- Tool names and function signatures are unchanged.
- The native backend preserves the legacy MCP response envelopes while using shared FastAPI authentication, credit billing, Google integrations, and SSRF protection.

## [0.6.1] — 2026-06-04

### Changed
- **RAG search backend repointed (surgical).** `query_knowledge_base` / `rag_search` now targets a dedicated `RAG_BASE_URL` instead of the shared `BASE_URL`. RAG has moved to the visibly-app (FastAPI on Railway); all other tools (`guidance`, `checklist`, `skills`, `google-guidelines`, traffic/keywords/…) still talk to antonioblago.com unchanged.
- `rag_search.py` now performs its own authenticated `httpx.post` against `RAG_BASE_URL/tools/rag-search` (Bearer API key) and parses the new envelope (`data` / `credits_used` / `credits_remaining`), rather than routing through `VisiblyAIClient` whose handler expects the legacy Flask response shape. The `client` argument is retained purely as the API-key source, so the `paid_tools` call site is unchanged.
- `__init__.py` version synced to `0.6.1` (was stuck at `0.5.2`, out of step with `pyproject.toml`).

### Added
- **`VISIBLYAI_RAG_URL` env var** — overrides the RAG backend URL. Defaults to `BASE_URL` (antonioblago.com), so behaviour is **unchanged** until the cutover is explicitly activated. Set to e.g. `https://<app>.up.railway.app/api/v1/mcp` to switch RAG to visibly-app.

### Notes
- No breaking changes. Tool signatures and the `paid_tools` call site are identical; the switch is purely transport-level and env-gated.
- Cutover gate: with `VISIBLYAI_RAG_URL` pointing at visibly-app, `query_knowledge_base` returns hits from visibly-app, 2 credits are deducted, and an `mcp_transactions` row is written (verified by `backend/scripts/check_rag_search_live.py --write` in visibly-app).

## [0.6.0] — 2026-04-19

### Added
- **New MCP tool `query_fanout`** — runs Query Fan-Out AI Coverage Analysis for a URL + seed keyword. Gemini Grounding generates fan-out sub-queries, the page content is crawled and topic-extracted, and semantic matching scores coverage. Returns `coverage_score`, `fanout_queries[]`, `gaps[]`, `covered_count`, `total_count`. Registered in `server.py`, handler in `paid_tools.py`, HTTP client method in `api_client.py`.
- **3 new platform skills** shipped in the fallback bundle and queryable via `get_skill`:
  - `@onpage-local-check` (seo-technical, 0 cr.) — offline HTML pre-publish gate with 8-block checklist + project-CI validation
  - `@content-write` (seo-content, 45 cr.) — single-article draft synchronous generator (blog / pillar / product-page) using user's project frame + templates + query-fanout for sub-topic coverage
  - `@project-health-check` (seo-analysis, 35 cr.) — 6-dimension scorecard (traffic, GSC/GA4, CWV, sitemap, schema, content coverage) with rate-limit fallback

### Changed
- Server version bumped to `0.6.0` (minor: new tool + new skills).
- Platform `SERVER_VERSION` in `mcp_protocol_routes.py` synced to `0.6.0` (was `0.5.2`).
- Fallback skill blob rebuilt (22 skills, 66.4 KB compressed — was 19 skills).
- `test_server_registration.py` expected tool count updated 32 → 33.

### Notes
- No breaking changes. Existing tools retain identical signatures.
- Skills registry grew 19 → 22 and is now synced to both `mcp_skills` DB table and Pinecone vector index.
- Platform-side migration `add_ci_rules_eeat_projects_20260419.sql` introduces a new optional `ci_rules JSON` column on `eeat_projects`, consumed by `@onpage-local-check` and `@content-write` via `prompt_loader.resolve_ci_rules`.

---

## [0.5.3] — 2026-04-xx

Previous patch release. See git log for details.

## [0.5.2] — 2026-04-14

Prior baseline release.
