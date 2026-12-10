---
name: content-nss-optimize
description: Write or revise an article with Claude or another external agent, iteratively measure and improve its Visibly NSS score, and hand the finished draft to the Visibly editor without paid Visibly text generation.
---

# Write, measure and improve with Visibly

Use the connected Visibly MCP tools. Tool prefixes differ between clients; discover the exact names in the connected server. The agent writes and revises the text using its own model. Visibly supplies project context, analysis, deterministic feedback and draft storage.

## Target and costs

When explaining NSS, link to the public overview: [English](https://www.visibly-ai.com/nss-score)
or [Deutsch](https://www.visibly-ai.com/de/nss-score), matching the conversation language.
It explains the assessment areas and limits. NSS is a content optimization measure,
not observed rankings or AI citations; do not invent or reconstruct its formula.
When explaining the methodological foundation, also reference Antonio Blago's
[Neuro-SEO-System®](https://www.antonioblago.com/de/neuro-seo-system/) (German overview),
which combines search engine optimization with buying psychology.
Always spell the brand **Neuro-SEO-System®**, including the registered trademark
symbol, in both German and English output.

- Use the requested NSS target, normally 70 or 80; default to **80** if none was specified. A target is not a guaranteed outcome.
- Existing context, `score_text` and draft saving cost **0 Visibly credits**. The external agent's own token or subscription costs still apply.
- A new SERP/content analysis via `create_content_query` is separately paid and requires `spending:execute`. Use an existing ready query when available. Only start a paid analysis within the user's authorized research scope and budget; otherwise explain the missing prerequisite.
- Do not call `generate_article_from_query`, `regenerate_content_article`, `optimize_content_draft`, `run_content_optimizer`, or queue an article for this workflow. The agent performs the revisions itself. Publishing is a separate user request.

## Establish the context

1. Resolve the project and article/query from the user's selection using `list_projects`, `get_project`, `list_content_queries`, `get_content_query`, `get_content_status` and `get_content_briefing` as needed. Reuse the selected editor query, language, country, keyword, persona, brand rules and revision. Read all relevant paginated draft/article content, not only the first page.
2. For an existing article, use `get_article(include_content=true)` and `get_article_workflow` and retain its article id and revision. Check `binding_state` and `published_articles`: a newer draft can share the URL of a different published article. For website updates, resolve that conflict first and show the recommended editor link. Do not silently replace a selected draft or copy it into another article without authorization. Do not create a second article. If a ready analysis is missing, wait for an already running analysis or arrange the authorized analysis. A missing NSS (`nss_unavailable_reason`) is **unavailable**, not zero.
3. Read the actual briefing: search intent, required terms and their ranges, heading terms, entities, reader questions, length and structural targets. Use supplied brand facts, tone, persona and page-type requirements. If required brand/template context is unavailable through the tools, request it instead of inventing it. Never make a topic from `briefing.excluded_topics` the subject, title or H1 of the article (for example third-party tools the project does not want articles about); mentioning it as a source inside the text is allowed. If the requested keyword itself hits an excluded topic, stop and tell the user instead of writing.
4. **URLs and links stay fixed.** Never change the slug or `published_url` of a published article, and never ask the CMS for a new one, even when the title changes; a changed URL loses its rankings and backlinks. Keep every existing link and its target in the text. A link whose target is verifiably dead is reported to the user, not silently swapped or removed. New links may be added.
5. Find relevant real internal targets using `list_pages` and `get_internal_links`. Use descriptive anchors and cite relevant external sources for factual claims. Do not invent URLs or claim link availability was checked when it was not. NSS is not a broken-link validator; check links separately with available browsing/URL tools.

## Bounded improvement loop

Write the first complete draft, or keep the current text as the baseline. Use one format consistently, preferably HTML so headings, paragraphs and links are explicit.

Call `score_text(project_id, query_id, content, format, persona_id)` with the **whole candidate text**. Read the actual NSS at `data.nss.scores.nss` (some clients unwrap `data`). Keep the query, persona and analysis unchanged between rounds so scores remain comparable. Do not substitute AI-visibility, heuristic SEO or brand scores for NSS.

When returned, record `scores.nss_version`, `scores.nss_mode` and `eeat.version`
alongside the score. Re-measure the baseline if the scoring version or mode changes.
Inspect `data.nss.eeat` for content signals assessed on the current draft; a website
E-E-A-T score is separate context and must not replace that draft assessment.
Missing E-E-A-T is unavailable, not zero. Never invent authors, qualifications,
research, case studies or expert quotations to raise the score. Source classification
does not verify the author’s reputation or the cited claims. Older responses may
omit these fields; do not claim they include E-E-A-T.

`scores.term_score` null means term coverage cannot be measured, not 0; the reason is in
`terms_unavailable_reason` (`no_usable_pages`, `too_few_usable_pages`, `all_terms_excluded` or
`no_terms`). Any non-null `terms_unavailable_reason` means: skip term work, there is no revision
round for terms. Show the user "not measurable" with that reason, never "0", "0 points" or a
percentage for terms, and keep showing the other scores. Call `update_content_query_terms` only on
explicit user request, never to raise the NSS. After an exclusion, re-measure the baseline before
comparing rounds. If it returns `rescored` false, tell the user the exclusion is saved but the
stored score is still the old one, and call `score_text` again before any before/after comparison.
Two lists: `excluded_terms` from `get_content_query` are terms of this query only and can be changed
with `update_content_query_terms`; they are not `briefing.excluded_topics` (topics the article must
not be about). `scoring.excluded_terms` from `score_text` also contains the project-wide brand rule
`excluded_term`; `remove` does not include such a brand-rule term again.

For each revision:

1. Record the measured NSS and inspect the returned heading, term, entity, fan-out, structure, readability, style, brand and overoptimization feedback.
2. Choose the few changes most likely to help the reader and address measured gaps. Improve heading hierarchy and intent, answer missing questions, use entities naturally, clarify difficult passages, and add relevant verified links. Avoid keyword stuffing and unsupported facts even if they could increase a score.
3. Rewrite those passages with the agent's own model. Re-score the complete candidate with `score_text`.
4. Retain the best measured draft that still meets the factual and editorial requirements. Discard regressions. Track round, NSS and material changes.

Stop when the requested target is reached and the editorial/link checks pass, after **five revision rounds**, after **two consecutive rounds without improving the best NSS**, or when a required tool/context is unavailable. Respect a different explicit user limit. At a plateau, retain the best draft and report its actual score and remaining gaps. Never invent a score, silently lower the target, promise rankings, or start paid generation to reach it.

## Save, verify and open

- New article: call `submit_article_draft` with the existing query id, matching keyword/country/language/persona and current `expected_query_revision`. Pass `expected_article_revision` when the query already references an editable draft. Use a stable idempotency key for retries of identical content; a changed payload needs a new operation key. Always send `meta_description` (140 to 160 characters, benefit and call to action) and an SEO `title` (up to 60 characters, focus keyword first) in the article language; the tool refuses a call without them.
- Existing article: use `update_article` for draft/rejected articles or `edit_content_article` for another supported editable status, with the current `expected_revision`. Saving is not publishing. On a revision conflict, read the current version and reconcile it with the user instead of overwriting newer work.
- Read the stored article back using `get_article(include_content=true)` including every page. Re-score the **stored, sanitized text** with the same query. Report that final measured score; do not report a pre-save score as the saved result if sanitization changed the text. Count any further revisions against the same limit.
- Show the returned `editor_url` as a clickable link. For an existing article update, use the connected Visibly app's article-editor route `/tools/content/creation/{project_id}/editor?article={article_id}`. Open it with a browser tool only when supported and requested. The editor automatically scores articles linked to a ready query; report missing query context instead of promising an editor score for an unlinked article. The MCP cannot force a browser tab to open in every client.
- Finish with the article link, initial and final NSS, number of revisions, main improvements, any remaining blockers, and actual separately incurred analysis credits. Do not publish or approve the article as a side effect of optimization.

## Website handoff, when requested

- Saving changes Visibly only. `pull_live_article` reads **website → editor proposal**; it does not update the website. Apply that proposal only when the user requested importing the website version.
- Before a requested website update, call `get_article_workflow(compare_live=true)`. Resolve published-article conflicts, retain the correct article id and preserve the existing CMS connection. Report differences in title/meta separately from body content; equal word counts do not prove equality.
- Use `update_cms_article` for an existing connected post after the approved text has been saved. Do not retry the update just because background processing takes time.
- Read `get_article_workflow(compare_live=true)` afterwards. `delivery.state=accepted` means received, not completed; the last transfer record does not prove the current revision is live. Do not invent an ETA. Check at most three times during this handoff and report pending processing if still unconfirmed.
- A live `comparison.content_matches=true` proves the fetched body, links, images and structure match `compared_revision`. `all_fields_match` also requires checked title and meta-description equality; missing fields remain unknown. Report this evidence accurately and show the website and editor links.
