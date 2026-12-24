# Annotated product and design references

**Reviewed:** 11 December 2026 (UTC). These are ten selected prominent brands, not a market-share ranking or a claim that each is the best. Product pages are vendor-authored and may change. An observation from a marketing page is not a verification of the live application. Proposed adaptations below are original ideas, not instructions to copy designs.

## Product references: ten selected brands

### 1. Salesforce — CRM information architecture and layout

- **Public source:** [Lightning Design System 2: Layout](https://lightningdesignsystem.com/guidelines/layout) (official design-system documentation; retrieved). Salesforce describes record, table, board and master-detail layouts for different tasks and viewports.
- **Project evidence:** The CRM already has `web/js/views-ops.js` contact list, detail drawer and deal board.
- **Recommendation:** Select table for comparing contacts, board for deal stages and a detail drawer for focused work. On narrow screens expose the same tasks sequentially rather than forcing a dense multi-pane layout. Do not assume a vendor's preferred breakpoint suits this project.
- **Validation:** Search, selected record, keyboard alternatives, focus restoration and content at 320–400% zoom. Review before adopting any library or code.

### 2. HubSpot — unified record and governance context

- **Public source:** [Smart CRM demo overview](https://www.hubspot.com/products/crm/demo) (official product page; retrieved). It describes unified customer context, team governance and integration views; these are vendor claims, not a trial of the product.
- **Project evidence:** Contact drawer and Messages expose related activity in `web/js/views-ops.js`.
- **Recommendation:** Lead with the current enquiry, owner and next action; place history and permissions in consistent, clearly labeled sections. AI-generated summaries must identify their source and remain drafts when appropriate.
- **Validation:** Repeated enquiries remain distinguishable; unauthorized users cannot access hidden details; screen-reader reading order follows the visual hierarchy.

### 3. Zoho CRM — real-estate lead assignment and follow-up

- **Public source:** [Zoho CRM for real estate](https://www.zoho.com/crm/verticals/real-estate/) (official industry page; retrieved). Zoho describes lead histories, assignment rules and reminders.
- **Project evidence:** The prior pilot inventory identified different public-funnel and ingestion assignment paths in `app/api.py`.
- **Recommendation:** Always show a responsible person or a named unassigned queue, assignment reason where useful, and a visible next follow-up. Do not imply a lead was assigned until persisted and verified.
- **Validation:** No eligible agents, reassignment, tenant isolation and concurrent updates; benchmark rules are not the project's rules.

### 4. Follow Up Boss — team inbox and actionable ownership

- **Public source:** [Inbox overview](https://help.followupboss.com/hc/en-us/articles/4402128321943-Inbox-Overview) (official help center; retrieved). The article describes personal/team inboxes, folders, contact context and conversation assignment.
- **Project evidence:** Realtor Estates has Messages and an inbox API, but the prior review identified misleading simulated-send feedback.
- **Recommendation:** Show conversation owner, buyer context and next action; give explicit draft, not-sent, provider-accepted, failed and delivered-when-verified states. Avoid copying a vendor's folder list without user testing.
- **Validation:** A simulated send never claims delivery or stops a real-response clock; consent/quiet hours and role rules apply server-side.

### 5. Zillow — buyer search and progressive filters

- **Public source:** [Zillow search guide](https://www.zillow.com/learn/zillow-advanced-search/) (official learning center; retrieved). It describes filters, maps, saved searches and alerts.
- **Project evidence:** Public property and enquiry flows reside in `marketing-site/` and `web/website/`; deployment and behavior require verification.
- **Recommendation:** Show location, property type and budget first, with less-used filters revealed deliberately. Offer a usable list without requiring maps, and label estimates and source freshness.
- **Validation:** Clear filters, no results, screen-reader-friendly search, slow network and data freshness. Do not introduce saved alerts without consent and reliable delivery.

### 6. Redfin — location search and map/list relationship

- **Public source:** [Searching for homes](https://support.redfin.com/hc/en-us/articles/360001432632-Searching-for-Homes) (official help center; retrieved). It describes location search, maps, filtering and saved searches.
- **Recommendation:** Let a buyer refine location without losing the result context; use an accessible list as a peer to a map. An optional map must not be the only way to discover a property.
- **Validation:** Same filter state and results in list and map; no-results recovery; keyboard navigation and no location access without permission.

### 7. Rightmove — clear search refinement and recovery

- **Public source:** [Property search help](https://faq.rightmove.co.uk/support/solutions/articles/7000048777-how-to-start-your-search-on-rightmove) (official help center; retrieved). It describes location, price/type filters, map view, clearing filters and no-results guidance.
- **Recommendation:** In Realtor Estates, make active filters visible and provide “Clear filters” and a recovery step when nothing matches. Search totals must represent the actual authorized result set.
- **Validation:** Direct entry, reset, narrow result sets, server pagination and screen-reader announcements. Respect publisher terms; no automated scraping.

### 8. Compass — client-facing journey visibility

- **Public source:** [Compass One announcement](https://www.compass.com/newsroom/press-releases/6rnUy5QFL9thn6uW7bQSiG/) (official 2025 press release; retrieved). The vendor describes a client dashboard with upcoming steps, dates, tasks and documents.
- **Recommendation:** For a future authorized buyer view, use a concise timeline with a named owner, next step and verified status. “Visit requested” is not “confirmed”; distinguish internal scheduling from buyer notification.
- **Validation:** Invitation access, expiry/revocation, privacy, accurate state changes, alternative support and actual user research. Vendor promotional claims are not independent proof.

### 9. Magicbricks — India-oriented property search language

- **Public source:** [Magicbricks home](https://www.magicbricks.com/) (official property portal; retrieved). Public content includes location, property category, units and budget selection.
- **Recommendation:** Support familiar Indian labels and currency/area units when appropriate, with clear definitions such as carpet versus plot area. Prioritize the user's most-used choices rather than reproducing a dense marketplace page.
- **Validation:** INR formatting, units, translated labels, ambiguous location and clear provenance of listing status. Do not copy listing data or photos.

### 10. 99acres — India property facets and safety context

- **Public source:** [99acres rental listings](https://www.99acres.com/independent-house-for-rent-in-india-ffid) (official portal; **search-result excerpt only**). Direct page retrieval returned a CAPTCHA; no bypass attempted. The excerpt mentions property facets and a buyer-safety notice.
- **Recommendation:** Give buyers clear property type, area basis, price and status; keep relevant safety or verification caveats visible without implying legal clearance.
- **Validation:** Manually inspect with permission and no access-control bypass; confirm actual interface before making visual claims. Do not reuse listings, text or imagery.

## Design systems and practical guidance

| Source | Public evidence | Project application and caution |
|---|---|---|
| [Salesforce Lightning layouts](https://lightningdesignsystem.com/guidelines/layout) | Official guidance distinguishes record, table, board and master-detail patterns. | Pick layout by task and available space; do not force multi-pane desktop UI onto mobile. |
| [IBM Carbon empty states](https://www.carbondesignsystem.com/building-blocks/core/patterns/empty-states) | Official guidance distinguishes no data, no results and errors. | Explain cause and next action instead of using the same “nothing here” message everywhere. |
| [GOV.UK error summary](https://design-system.service.gov.uk/components/error-summary/) | Official guidance associates summary with field errors and focus. | Preserve input and help users find errors; test the implementation in this app. |
| [GOV.UK date pattern](https://design-system.service.gov.uk/patterns/dates/) | Official date guidance discusses suitable controls and alternatives. | Visits need readable date/time and named time zone; do not rely solely on a calendar gesture. |
| [W3C modal dialog pattern](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) | Official pattern covers focus, keyboard operation and modal behavior. | Test open/close, focus management and accessible names in contact/visit dialogs. |
| [WCAG 2.2](https://www.w3.org/TR/WCAG22/) | W3C accessibility standard. | Target AA; require manual and automated checks, not a claim of certification. |
| [NN/g progressive disclosure](https://www.nngroup.com/articles/progressive-disclosure/) | Research guidance recommends showing frequently needed choices first. | Hide rarely used configuration, never consent, warnings, current status or critical actions. |
| [web.dev PWA service workers](https://web.dev/learn/pwa/service-workers) | Explains service-worker lifecycle and request handling. | Clearly specify offline availability and test upgrade/rollback; do not cache tenant data indiscriminately. |

## Inspiration indexes and portfolios — illustrative, not evidence of product performance

- [Mobbin real-estate web UI index](https://mobbin.com/explore/web/app-categories/real-estate) — useful for comparing flows and components; access restrictions may apply. Indexed screens do not prove usability or accessibility.
- [Dribbble: Real Estate CRM Dashboard by Azmir Sheikh](https://dribbble.com/shots/25866537-Real-Estate-CRM-Dashboard) — visual concept for discussing density and grouping; portfolio claims are not independently verified. Do not copy assets or composition.
- [NN/g forms and cognitive load](https://www.nngroup.com/articles/4-principles-reduce-cognitive-load/) — use as a hypothesis for form order, clear labels and validation, then test with actual users.

No third-party screenshots, logos, brand styles, design assets or implementation code have been copied into this library. Links do not grant reuse rights.
