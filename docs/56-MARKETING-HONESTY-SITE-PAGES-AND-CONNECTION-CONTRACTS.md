# 56 · Marketing honesty, site pages and connection contracts (2026-12-14)

Contract first, as `AGENTS.md` §3 requires. This document fixes the data model, API, public route and UI behaviour for this slice. Code that does not match it is a bug.

Context: `PLANS.md` workstream W10 (Growth). Plan of record: `MARKETING-CONNECTIONS-PLAN.md` (in the parent workspace). Research and platform requirements are in that plan.

## 1. Scope of this slice

| In scope | Out of scope (later slices) |
|---|---|
| Honesty fixes: nothing is shown as sent, published, connected or spent unless the server has provider evidence | Google Ads and Meta Ads OAuth, sync and spend reads (needs owner developer accounts and review) |
| Site pages: create, edit, publish, delete, per workspace, public URL | Custom domains, page builder blocks beyond text, themes |
| Gated social publishing from the UI | Social channel connections (Instagram, Facebook, WhatsApp channel, YouTube, LinkedIn) |
| Plain-language notices on Ads, Social and Connections | External site snippet and GA4 ID setting (next slice) |

## 2. Honesty contract (server and UI)

H1. `POST /api/v1/integrations/{slug}/connect` must not set a connected state. It returns `409 NOT_CONFIGURED` with the message "This connection is not set up with the provider yet. Connect it from Connections." Disconnect is unchanged.

H2. Campaigns carry `platform_sync` on every response that returns a campaign (`GET /api/v1/campaigns`, `POST`, `PATCH`).
- `platform_sync = "not_connected"` when no enabled connector exists for the campaign's platform. Every platform is `not_connected` in this slice (no ads connector exists yet).
- Pause and Activate in the UI are labelled "Pause (CRM only)" and "Activate (CRM only)". The Ads screen shows the notice in section 5.

H3. `PATCH /api/v1/social/{sid}` with `status: "published"` returns `422 USE_PUBLISH_ROUTE`. Publishing goes only through `POST /api/v1/social/{sid}/publish`, which applies the RERA and guardrail gate (`aigov.validate_social_publish`).
- The UI calls the publish route. The toast uses the server's `delivery_mode`:
  - `local_twin` → "Recorded in the CRM. Nothing was posted to {channel}: no channel is connected."
  - `custom_connector` → "Posted through your connected channel."
- Server errors (`RERA_PUBLISH_BLOCKED`, `GUARDRAIL_BLOCKED`, `RERA_PROHIBITED_CLAIM`) are shown as the error text.

H4. Notices (plain text, not dismissible, shown on the screen itself):
- Ads: "Campaigns and their numbers are stored in your CRM. No ad account is connected, so pausing or activating here does not change the campaign on Google or Meta, and figures are not live platform data."
- Social: "Posts are recorded in your CRM. Nothing is sent to a channel until a channel is connected."
- Connections (integration rows): "Status shown is the CRM record. Provider status is not verified here."

## 3. Site pages contract

### 3.1 Data model (collection `pages`, already exists)

| Field | Type | Rule |
|---|---|---|
| `id` | string | `pag_…`, created by `store.insert` |
| `tenant_id` | string | set by the store |
| `title` | string | 3–120 characters, trimmed |
| `slug` | string | `^[a-z0-9]+(?:-[a-z0-9]+)*$`, 2–60 characters, unique within the workspace |
| `body` | string | plain text, up to 20,000 characters. No HTML is stored or rendered. Blank lines separate paragraphs |
| `seo_title` | string | optional, up to 70 characters. Defaults to `title` when empty |
| `seo_description` | string | optional, up to 160 characters |
| `published` | bool | default `false` on create |
| `created_at`, `updated_at` | number | Unix seconds |

Seeded pages (`home`, `projects`, `about`) are valid under this rule and keep their slugs.

### 3.2 API

All routes require `write` (same as the existing page patch). A viewer gets `403 FORBIDDEN_SCOPE`.

| Method | Path | Behaviour |
|---|---|---|
| `GET` | `/api/v1/pages` | Unchanged: list of this workspace's pages |
| `POST` | `/api/v1/pages` | Create. Body: `title`, `slug`, `body`, `seo_title`, `seo_description`, `published`. Returns `201`-equivalent `200` with `{"page": …}`. Errors: `422 VALIDATION_FAILED` (field name in message), `409 SLUG_TAKEN`, `422 PAGE_LIMIT` when the workspace has 60 pages |
| `PATCH` | `/api/v1/pages/{pgid}` | Partial update of the fields above. A slug change is checked for uniqueness (`409 SLUG_TAKEN`). Unknown id → `404 NOT_FOUND` (also for another workspace's id) |
| `DELETE` | `/api/v1/pages/{pgid}` | Removes the page. Returns `{"deleted": true}`. Unknown id → `404` |

Each change writes an audit event: `page.created`, `page.updated`, `page.deleted`, with the slug only (no body text).

### 3.3 Public route

`GET /site/{workspace id}/{slug}`
- Published page of that workspace → `200` HTML, escaped, with `<title>` from `seo_title`, meta description, and a link back to `/site/{workspace id}`.
- Unpublished, unknown slug, or another workspace's slug → the same `404` page as an unknown site. The response must not reveal whether the slug exists in another workspace.
- `/site/{workspace id}` (no slug) is unchanged.
- The public page is server-rendered and does not load external assets.

### 3.4 UI

On **Marketing → Funnels & website**, a "Site pages" card lists this workspace's pages with the title, slug, status (`published` / `draft`) and a link to the public URL when published. Actions:
- "New page" opens a form dialog: title, slug (auto-suggested from the title but editable), body, SEO title, SEO description, published checkbox.
- "Edit" opens the same form pre-filled.
- "Delete" asks for confirmation in the dialog before calling the API.

Accessibility: native buttons and labelled inputs; errors are shown under the field they concern and in a summary at the top of the dialog; the dialog is operable by keyboard (Tab, Enter, Escape). Validation runs on submit, not while typing (GOV.UK pattern).

## 4. Connection contract (deferred)

Ads and social connections will be built on the existing connector fabric (`docs/39`): profiles stored per workspace in `settings.connector_profiles`, secrets sealed with `sec.seal(..., aad=f"{tid}:conn:{id}")`, never returned by the API. New categories (`ads`, `social`) are added only when the owner's developer accounts exist. Until then `platform_sync` stays `not_connected` (H2).

## 5. Tests for this slice

- `tests/test_marketing_honesty.py`: H1 (409 on connect, disconnect unchanged), H2 (`platform_sync` on list, create and patch), H3 (PATCH published → 422; publish route returns `delivery_mode`), H4 (notice text present in the UI module).
- `tests/test_site_pages.py`: create, validation (each field), slug uniqueness per workspace (same slug allowed in two workspaces), PATCH slug conflict, delete, `404` for another workspace's id, viewer `403`, public route (published 200, draft 404, other workspace 404, HTML escaping of `<script>` in body and title), page limit.
- Existing suites must stay green: funnels, public site isolation, tenant separation, AI governance and observability (social publish paths).

## 6. Limitations (stated, not hidden)

- Page body is plain text paragraphs. No block editor, images or HTML in this slice.
- No custom domain. The public URL is under the platform host.
- Campaign and integration numbers and states in the demo workspace are sample data stored in the CRM, and the UI says so (H4).
- Passing these tests is not a live platform test. Live ads and social require provider accounts and review (`MARKETING-CONNECTIONS-PLAN.md`, §3).
