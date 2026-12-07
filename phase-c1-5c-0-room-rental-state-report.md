# Phase C1.5c.0 — Bounded Room-Level Rental State API

## 1. Executive summary

The existing landlord room list and room detail now return a typed rental-state projection. The projection gives the inventory workspace an authoritative view of listing status, active vacancy, and recorded occupancy for each room. The room view uses its paginated response in place of the landlord-wide vacancy request. A room can show both **Occupied** and **Upcoming vacancy**. The API distinguishes an absent occupancy record from an unknown or inconsistent state.

The implementation uses the 17 existing inventory endpoints, rental tables and date rules. The migration head remains **20261207_01**, with parent **20261203_04** and 49 reachable revisions. Inventory lifecycle writes remain disabled.

## 2. Files created and modified

| File | Change |
| --- | --- |
| [Inventory state repository](backend/app/repositories/inventory_state.py) | Shares occupancy and reconciliation expressions with summaries and adds bounded active-vacancy projection |
| [Inventory service](backend/app/services/inventory_service.py) | Selects the visible room page, builds the typed rental-state response and retains existing write projections |
| [Inventory schemas](backend/app/schemas/inventory.py) and [endpoints](backend/app/api/v1/endpoints/inventory.py) | Add a read-only nested field to the existing collection and detail responses |
| [Room rental-state tests](backend/tests/test_room_rental_state.py) | Covers sibling states, date boundaries, reconciliation, ownership, response privacy, pagination and PostgreSQL SQL compilation |
| [Core API tests](backend/tests/test_core_inventory_api.py) and [listing integration tests](backend/tests/test_inventory_listing_integration.py) | Verify that pre-existing read fields still match write responses |
| [Frontend API types](frontend/src/api.ts), [inventory view](frontend/src/pages/LandlordInventoryPage.tsx), [styles](frontend/src/pages/LandlordInventoryPage.css) and [tests](frontend/src/pages/LandlordInventoryPage.test.tsx) | Render bounded room state and verify its request, error and state behavior |
| [C1.5c.0 report](phase-c1-5c-0-room-rental-state-report.md) | Contract, verification evidence and remaining deployment work |

The branch was **feature/listing-api** at **3b0fb14**. SHA-256 checks verified 64 unrelated pre-existing files.

## 3. Rental-state API contract and examples

- **GET /api/v1/users/me/rentable-spaces** retains the existing owner filters, cursor, default limit of 50 and maximum of 100. Every item includes the projection.
- **GET /api/v1/users/me/rentable-spaces/{id}** returns the same projection for one room with the existing strong row-version ETag.
- Existing top-level fields include **rentable_space_id**, **archived_at**, **membership_state** and **listing_id**. The new **rental_state** object adds **as_of_date**, **listing_status**, **active_vacancy**, **current_occupancy**, **future_occupancy**, **reconciliation_required** and **reconciliation_reasons**. Write responses retain their existing schema.

Example read fragment for an occupied room with an upcoming vacancy.

~~~json
{
  "rentable_space_id": 17,
  "archived_at": null,
  "membership_state": "confirmed",
  "listing_id": 45,
  "rental_state": {
    "as_of_date": "2026-12-07",
    "listing_status": "active",
    "active_vacancy": {
      "vacancy_id": 63,
      "status": "upcoming",
      "availability_date": "2026-12-20",
      "expires_at": null
    },
    "current_occupancy": true,
    "future_occupancy": false,
    "reconciliation_required": false,
    "reconciliation_reasons": []
  }
}
~~~

An unlinked manual room has a null listing ID, listing status, active vacancy and occupancy indicators. It can have **reconciliation_required** set to false. A provisional legacy room without its expected listing has the same unknown rental facts and carries the **provisional_membership** and **legacy_listing_missing** codes.

## 4. State definitions and reconciliation rules

| Fact | Interpretation |
| --- | --- |
| **as_of_date** | The backend service date used by the existing summaries, evaluated once per response |
| **listing_status** | The stored owner listing status, or null if there is no eligible owned link. Active listing state alone does not decide tenant search visibility. |
| **active_vacancy** | The existing upcoming, open or paused vacancy, with its availability date and optional expiry. Filled, cancelled and expired vacancies are historical. |
| **current_occupancy** | True when a dated record has started and has no move-out date or a move-out later than the service date. Move-in is inclusive and move-out is exclusive. |
| **future_occupancy** | True when a dated record starts after the service date and has no move-out date or a move-out later than the service date. |
| False occupancy indicator | No qualifying record for that interval was found for a linked listing with usable evidence. Physical vacancy requires separate evidence. |
| Null occupancy indicator | The room has no owned listing link, or outstanding legacy occupancy evidence makes a negative result uncertain. A positive dated record remains true. |

Inventory archive state, property membership, listing status, vacancy status and recorded occupancy remain independent. A filled vacancy without a qualifying occupancy does not imply present occupancy. Existing reconciliation conditions are exposed as stable reason codes.

| Code | Condition |
| --- | --- |
| **provisional_membership** | Property membership is unconfirmed. |
| **property_unavailable** | The stored parent cannot be resolved within the owner scope. |
| **active_room_under_archived_property** | A nonarchived room references an archived parent. |
| **legacy_listing_missing** | A legacy-origin room lacks its expected listing association. |
| **listing_ownership_mismatch** | An inconsistent stored association references a foreign-owned listing. The response exposes the reason and suppresses that listing and its rental facts. |
| **filled_vacancy_missing_occupancy** | A filled vacancy has no matching occupancy row. |
| **legacy_occupancy_unconfirmed** | A taken, reserved or occupied listing lacks current or future occupancy evidence. |
| **archived_room_with_activity** | An archived room still has a substantive workflow blocker under the existing archive rules. |

## 5. Query strategy and query-count evidence

The SQL first selects an ordered owner room-ID window with **LIMIT page size + 1**. The extra ID answers whether more rooms exist. The state query only selects the first **page size** IDs and joins each to its owned listing and active vacancy. The active-vacancy partial unique index limits that join to one row per listing. Correlated existence checks evaluate occupancy and integrity without loading rental histories or relationships into the application. Room metadata and rental facts come from one statement, so they share a statement snapshot. The existing property-ownership check remains separate.

| Service operation | Measured SQL statements on SQLite |
| --- | --- |
| Owner room list with a one-room page and a lookahead | 1 |
| Cursor read at the maximum allowed page size | 1 |
| Property-filtered room list | 2, including the separate ownership check |
| Single room detail | 1 |

Counts instrument actual SQL execution at the inventory service boundary, before HTTP authentication overhead. The test compiled the actual page statement using the PostgreSQL dialect and checked the bounded CTE, both limits, the owner predicate on the listing join, active-vacancy join, exclusive move-out predicate and absence of tenant and rent fields. Offline compilation establishes valid statement construction and leaves runtime plans and timings for rehearsal.

## 6. Ownership and privacy protections

Both endpoints use the existing landlord role dependency. The room-ID selection, detail lookup and listing join are owner scoped. Vacancy and occupancy checks follow only the owned listing. Unknown or foreign resources return the existing safe 404, and successful inventory reads remain **Cache-Control: private, no-store**. No tenant identities, contact details, occupancy IDs or dates, rent amounts or verification evidence are included. Public and tenant listing projections use their existing contracts.

The corruption test created a foreign-owned listing association in isolated SQLite to validate disclosure handling. The room and summary reported the integrity issue while excluding foreign listing IDs, vacancy and occupancy facts. This also removes the previous possibility of counting a foreign listing in a summary if ownership constraints were bypassed.

## 7. Frontend integration

Room cards read the nested projection from the bounded room response. They show a separate advertisement status, vacancy status and date, recorded occupancy, and **Needs review** where applicable. Unknown data is explicit, including when an older backend response lacks the projection. The existing links to the room's listing and the vacancy workspace continue to work. The room view preserves its loading, empty and retry states, account-keyed mounting, abortable reads and no-store requests.

The frontend test checks that the room view uses four hooks for areas, property, summary and the bounded room collection and that its room request is an authenticated, cancellable GET. Chromium confirmed zero landlord-wide vacancy requests in inventory views. The existing vacancy management page still uses its existing reads.

## 8. Summary consistency assessment

Property and portfolio totals remain independent aggregates over owned inventory. The regression compares the property summary with all fixture room states and verifies the portfolio aggregate separately. Upcoming, open and paused counts, current occupancy, missing active vacancy and reconciliation all agree with the corresponding room flags. Archived and unlinked rooms are still included where the existing summary definitions call for them. An unlinked room contributes to the no-active-vacancy category while its individual vacancy status remains unavailable.

Vacancy and occupancy categories can overlap and should be read independently. Summary occupancy counts only positive current records. Unknown room occupancy remains separate from that count. No separate correction to the normal summary rules was identified. The defensive foreign-listing correction in section 6 affects only invalid ownership associations.

## 9. Backend and frontend test results

| Suite | Result |
| --- | --- |
| Focused inventory and listing integration tests | **77 passed** in 15.12 seconds, exit 0 |
| Complete backend regression suite | **927 passed and 19 subtests passed** in 65.55 seconds, exit 0, with seven existing deprecation warnings. |
| Complete frontend regression suite | **105 passed across 21 test files**, Vitest v5.1.2, exit 0 |

Before each backend run, **PRAGMA database_list** verified the main target as in-memory SQLite with no host or file. Additional fixture databases were restricted to memory or the OS temporary directory. The runner bypassed dotenv configuration and blocked non-loopback connections. Repository verification included **git diff --check** and offline Alembic graph inspection.

## 10. Production build and browser verification

The TypeScript and Vite v8.3.5 production build passed. Vite reported a chunk-size advisory for the 669.07 kB minified application bundle (167.40 kB gzip).

Chromium at desktop and 390 CSS pixels tested loading, a synthetic 503 and retry, cursor navigation, all active vacancy statuses, upcoming vacancy alongside current occupancy, unknown and future occupancy, archived and provisional rooms, keyboard entry to property detail, and navigation to existing listing and vacancy screens. Checks also verified that a second account did not receive the previous owner's rooms and that foreign, tenant and guest access was blocked before room data loaded. Browser requests targeted a loopback fixture server.

## 11. Known limitations and outstanding PostgreSQL validation

- Runtime PostgreSQL plans, index choices and timings are unverified. The disposable rehearsal should verify native ownership and active-vacancy uniqueness constraints and representative **EXPLAIN (ANALYZE, BUFFERS)** results for detail, page-limit and summary queries.
- The projection reports stored rental records and the existing reconciliation conditions. Physical occupancy with missing records requires human review. The display makes that distinction explicit.
- Summary counts are separate requests from paginated rooms and can reflect a different committed state while activity changes. Quick actions should revalidate state through the existing workflow at the time of mutation.
- The frontend uses a conservative fallback with an older API. Deploy the room-state backend contract before relying on room indicators for any future action eligibility.

## 12. Recommended C1.5c quick-action scope

Use the room projection to offer contextual entry points into approved existing vacancy operations for confirmed active inventory. Revalidate ownership, listing and vacancy state at submission, show fresh state after conflicts, and refresh the affected room page and summary after a successful action. Keep nonactionable or inconsistent rooms linked to their existing management or review screens. Continue to gate lifecycle enablement on PostgreSQL rehearsal and architectural approval.

