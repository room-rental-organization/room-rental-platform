# Project cleanup completion report

9 December 2026 · `feature/listing-api`

## Issues found and corrected

- **Unused frontend code.** Removed six browser API wrappers that had no application or test callers and the DTOs used only by those wrappers. They covered the old landlord business dashboard, notification list and read calls, and vacancy match preference calls. The supported server endpoints remain available to existing clients. Removed 227 lines of obsolete enquiry, dashboard, navigation and marketplace CSS. Checked static selectors, dynamically constructed status classes and browser fixture selectors before removal.
- **Unused backend and test imports.** Removed 13 unused names across seven application modules and three test files. Imports that register SQLAlchemy models, populate test fixtures or load application modules for side effects were retained.
- **Documentation and configuration.** Removed the tracked `readME` command scratchpad and the empty `.github/copilot-instructions.md` placeholder. Replaced the empty `README.md` with local setup, test and release instructions. Added the two disabled release flags to the backend sample configuration and ignored generated pytest caches explicitly. Kept the original roadmap and ERD because historical database documentation references them.
- **Marketplace pagination.** Consolidated the result items, cursor, offset and completion state for each search. A delayed ordinary catalogue response no longer restarts a radius request or disturbs its cursor. Map markers read published coordinates from the listing and use the location endpoint only when the listing requires a lookup. The browser regression held the ordinary request open and confirmed one initial radius request followed by one cursor request.
- **Future-interest queries and privacy.** The public projection now batches active-registration totals in groups of up to 500 opportunities and shares the existing availability rule with the owner projection. It no longer fetches private waitlist counts to build public responses. Approval filtering, deduplication, ordering, public response fields, owner metrics and registration rules were preserved.

## Verification

| Check | Result |
| --- | --- |
| Backend | 1,108 passed and 24 subtests passed. Seven existing FastAPI and Alembic deprecation warnings. Tests used SQLite with external database connections blocked. |
| Frontend | 202 passed across 27 files. Production TypeScript and Vite build passed. |
| Chromium | All eight standard suites passed. The delayed-page radius regression and both property-first variants also passed with local API and Maps fixtures. |
| API and migration inventory | OpenAPI generated 191 paths and 214 operations with unique IDs. Alembic resolved 54 revisions and one head, `20261209_01`. No route contracts, migration files or database schemas were changed in this cleanup. |
| Dependencies and configuration | `pip check` passed. `npm ls --depth=0` reported the declared packages, and the npm advisory check reported zero known findings for the lockfile at the time checked. Python package advisories were outside that npm result. A pattern scan of tracked text found only placeholder matches for credentialed database URLs and no matching provider keys or private-key markers. This scan covered the current working tree. |
| Working tree | `git diff --check` passed. Pre-existing B1 and UX changes and their evidence were preserved. |

## Performance

The SQL benchmark compared the previous per-opportunity strategy with the new public response on identical synthetic SQLite data. It verified identical availability classifications. Times are medians of seven warmed service reads and exclude HTTP and authentication.

| Public opportunities | SQL statements before → after | Median before → after |
| ---: | ---: | ---: |
| 1 | 6 → 5 | 4.25 → 3.72 ms |
| 30 | 64 → 5 | 26.42 → 6.41 ms |
| 150 | 304 → 5 | 123.76 → 15.63 ms |

The production entry CSS fell from 27.62 to 22.81 kB, or 6.47 to 5.59 kB gzip. The marketplace route JavaScript fell from 25.89 to 24.84 kB, or 8.06 to 7.89 kB gzip. The comparison uses the last B1 production build and the final cleanup build.

## Remaining technical debt and approval boundaries

- The frontend API client and dashboard pages are still large. Broader splits should have a specific maintenance or performance target. Dynamic CSS and styles shared by feature-gated workflows were kept where static reference scans lacked sufficient evidence.
- Older public and notification endpoints still have compatibility consumers and tests. Retiring endpoint versions or imposing pagination on an existing response requires a client inventory, deprecation window and approval. The public future-interest list still returns the full projection under its existing contract.
- Python dependencies are unpinned. A reproducible production lock and a Python advisory check belong in the release process. Dependency upgrades and removals with worker, provider or migration implications require their own validation.
- PostgreSQL query plans, migration lineage, concurrency and backup/recovery remain release gates. Keep the publication and inventory lifecycle flags disabled for deployment until the approved rehearsal. Existing B1 product and data decisions remain open. [B1 pilot readiness](phase-b1-backend-architecture-completion-report.md) · [C1.9 release checklist](phase-c1-9-integration-optimisation-completion-report.md)
