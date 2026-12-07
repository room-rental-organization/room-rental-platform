# Phase C1.6c.0 — Advertisement Duplication Architecture and Audit

## 1. Executive summary

The current application can create a new draft for a specific registered room, with ownership and canonical listing checks. Reuse that path for the first increment. An owned advertisement can supply editable suggestions for another room. The landlord must still select that room, review each suggestion and enter its own title, availability date and advertised address. Shared defaults are inputs for preparing independent drafts. They have no ongoing relationship to the resulting listings.

**Recommended sequence.** C1.6c.1 should deliver single-room duplication and a shortcut from confirmed room registration into the same draft editor. Both can use existing APIs and need no migration. For multiple rooms, prefer one bounded, property-scoped atomic draft request with a persistent owner-scoped receipt. Approve that contract and schema separately before enabling multi-room writes.

**Phase evidence.** Static inspection was performed on branch **feature/listing-api** at **3b0fb14**. The supplied baseline is 961 backend tests and 19 subtests, 99 focused inventory tests, 146 frontend tests and 18 inventory endpoints. Those results come from the prior phase reports. This audit did not rerun test suites. File hashes confirmed that all 94 pre-existing modified and untracked files were preserved. The migration baseline remains **20261207_01**, whose parent is **20261203_04**. The lifecycle flag defaults to disabled, and PostgreSQL rehearsal remains a deployment gate. [C1.6a backend report](phase-c1-6a-bulk-room-registration-report.md) · [C1.6b frontend report](phase-c1-6b-bulk-registration-interface-report.md) · [Inventory migration](backend/migrations/versions/20261207_01_inventory_foundation.py#L13) · [Lifecycle configuration](backend/app/core/config.py#L13) · [PostgreSQL validation report](phase-c1-3a-postgresql-validation-report.md)

## 2. Existing listing architecture assessment

| Area | Confirmed repository behavior and reuse |
| --- | --- |
| Inventory and canonical advertisement | **Listing.rentable_space_id** is nullable for legacy listings. A unique constraint covers every listing status. The composite FK to the rentable space enforces same-owner association. The rentable space has a composite owner/property FK and paired fields for confirmed membership. Private address and identity belong to inventory. [Listing model](backend/app/models/listing.py#L32) · [Inventory models](backend/app/models/inventory.py#L105) |
| Manual creation | Owner **POST /api/v1/listings** accepts an optional **rentable_space_id** on **LandlordListingCreateRequest**, then validates the remaining fields as **ListingCreateRequest**. The service checks the area and amenities, inserts a draft, sets **availability_status** to **available**, links an eligible selected space, advances its version and writes audit events. Omitting the space retains the legacy unlinked path. The response has no inventory IDs. [Endpoint](backend/app/api/v1/endpoints/landlord_listings.py#L186) · [Request schemas](backend/app/schemas/landlord_listing.py#L46) · [Creation service](backend/app/services/landlord_listing_service.py#L83) |
| Selected-room editor | The protected **/landlord/rooms/new/{roomId}** route reads the owner's room and active property, guards the save synchronously and submits the existing listing payload with that room ID. It can open an already linked listing and refreshes selection after a 409. For duplication, distinguish a stale selection from a successful save before offering a link. The existing draft editor, address search, typed numbers, date and amenities controls can be reused. The manual editor's **resolveArea** call can resolve an entered area before the listing POST. For future batch creation, accept already validated area IDs so an unrelated area write cannot precede the transaction. [Selected-room guard](frontend/src/pages/LandlordDashboardPage.tsx#L224) · [Form submission](frontend/src/pages/LandlordDashboardPage.tsx#L749) · [Existing routes](frontend/src/pages/inventoryRoutes.ts) |
| Manual and AI transaction ownership | The default listing service commits itself. **create_listing(commit=False)** still validates, inserts, flushes and writes the audits while giving commit ownership to the caller. The assistant locks its owned conversation, filters extracted inputs to the base create schema, creates an unlinked draft and writes **created_listing_id** and a message into the same transaction. A repeated confirmation is rejected if that conversation already has a listing. This conversation marker is not a generic listing replay facility. [Creation service](backend/app/services/landlord_listing_service.py#L83) · [Assistant confirmation](backend/app/services/assistant_service.py#L151) |
| Reusable owner reads | **GET /api/v1/users/me/listings** returns the authenticated landlord's full listing list, including owner-visible map and photo fields. The current owner list is unpaginated. Use a minimal client-side projection for V1 and consider a dedicated paginated, allowlisted projection only if volume or server-side caching control warrants it. Do not use public listing search or a public details endpoint as the duplication source. [Owner endpoint](backend/app/api/v1/endpoints/landlord_listings.py#L168) · [List and owner predicates](backend/app/repositories/listing_repository.py#L15) |
| Amenities and rental requirements | Amenities come from catalogue rows joined through **listing_amenities** with a composite PK. The existing request accepts up to 10 names drawn from the current schema's **Wi-Fi**, **Parking**, **Furnished**, and **Laundry**, and the service checks that the names exist. There is no structured rental-requirements or house-rules field in the listing model or create/update schemas. Existing requirements can appear only as ordinary description text in this workflow. [Amenity model](backend/app/models/amenity.py) · [Amenity schema](backend/app/schemas/amenity.py) · [Catalogue validation](backend/app/services/landlord_listing_service.py#L274) |
| Address and maps | **Listing.address** is required and present in the current public response and public room UI. **Property.private_address** is an owner-only inventory field. The public map uses approximate coordinates. Exact stored pins and Google Place IDs belong to the existing restricted owner path. Coordinates must be supplied together and cannot coexist with a Place ID. Approving a source or matching its address does not establish target membership. [Public and owner schemas](backend/app/schemas/listing.py) · [Public location and projection](backend/app/services/listing_service.py#L128) · [Public address display](frontend/src/pages/ListingDetailsPage.tsx#L769) · [Inventory owner schema](backend/app/schemas/inventory.py#L143) |
| Moderation and publication | Draft creation does not submit a listing. Owner submission changes a draft to pending only after the trust gate. Admin approval checks trust again, records a new moderation decision, changes state to active and can trigger assistant and saved-search notices. Public visibility requires the listing to be active and available with an eligible moderation decision. Existing listings with vacancy history also need an open vacancy. The legacy visibility path can show an approved active listing without vacancy records. This design leaves that rule intact. [Submission](backend/app/services/landlord_listing_service.py#L177) · [Approval](backend/app/services/listing_moderation_service.py#L78) · [Decisions and notices](backend/app/services/listing_moderation_service.py#L224) · [Public visibility](backend/app/services/listing_service.py#L109) |
| Trust and rental history | The trust gate checks the landlord's phone and identity, then checks **property_authorization** for the exact listing ID. Ownership of an inventory property and an authorization issued for the source listing are independent facts. Vacancies and occupancy keep listing IDs and their own prices and dates. Vacancy creation, opening and completion are explicit service actions. Completion can write occupancy, update enquiry and lead state and queue notices. None of these services belongs in a draft save. [Trust submission](backend/app/services/trust_verification_service.py#L125) · [Trust gate](backend/app/services/trust_verification_service.py#L1042) · [Vacancy and occupancy models](backend/app/models/vacancy.py) · [Vacancy service](backend/app/services/vacancy_service.py) |
| Locking and audit | Selected-room create and explicit link share the property-first guard, with a fresh canonical query after the room lock. Existing linked publication and rental writes use the property → space → listing guard before workflow locks where applicable. **listing.created** and **inventory.listing_linked** are written in the same database transaction. The first event runs the existing abuse evaluator, which can record a listing-activity indicator. [Inventory eligibility and link](backend/app/services/inventory_service.py#L489) · [Workflow guard](backend/app/services/inventory_workflow_guard.py#L19) · [Audit helper](backend/app/services/security_audit_service.py#L33) · [Abuse evaluator](backend/app/services/abuse_monitoring_service.py#L84) |

## 3. Proposed landlord workflows

### A. Duplicate advertisement details

Start from an eligible room or an owned advertisement and select the other record explicitly. The source list initially offers owned drafts and active advertisements. An owned legacy advertisement without an inventory link can be a source. Archived rooms, provisional rooms, and rooms with a canonical listing remain ineligible. Removed advertisements are outside that status filter. The owner response does not include moderation history, so a draft that was previously rejected may still appear. If approval requires hiding prior rejections, use an authorized server-side source projection or narrow the first release's eligible statuses.

Show the source's permitted values as editable suggestions. Enter a new title, date and advertised address for the target. Keep photo and map fields empty by default. Explain whether text, prices, type or amenities were suggested from the source so the landlord can confirm that they apply to this room. Saving creates a new draft with its own listing ID. The source is never changed or attached to the target.

### B. Prepare multiple advertisements

Choose a single active property and explicitly select each eligible room. Enter shared values or optionally seed the permitted subset from an owned advertisement, including an owned source at another property. Review all shared values and then review required fields and overrides for each room. No location transfers with a cross-property source. For rooms at the same property, the landlord can enter a public-facing address or select an existing area once and explicitly confirm its use on the selected rows. Keep exact map fields per room.

Display the complete effective values before one confirmation. A successful submission creates each draft and its room link together. Any invalid or conflicting target aborts the batch and preserves the editable preparation. All prepared drafts can then open the existing listing editor separately. Bound the initial batch to a proposed **10 rooms** for rehearsal, with a measured limit approved before release. This is a workload bound, independent of any subscription capacity or the registration batch size.

### C. Register a similar room

Offer the shortcut from the property or after a room registration. Use the existing room create workflow and its request UUID. Require a fresh, explicitly confirmed physical name and reference. A shared address, source advertisement or source room must never determine the identity or assume which property owns it. Once registration is confirmed, offer optional advertisement preparation for the returned room ID using workflow A. If the landlord cancels preparation or it fails, the registered room remains. Show registration and draft creation as separate outcomes.

## 4. Field duplication matrix

The matrix covers every persisted **Listing** column, its ORM relationships and the relevant API projections and related records. The classifications describe the proposed duplicate-preparation policy. [Listing model](backend/app/models/listing.py#L32) · [Owner create and update inputs](backend/app/schemas/landlord_listing.py) · [Listing response fields](backend/app/schemas/listing.py)

| Actual field or relation | Classification | Proposed policy |
| --- | --- | --- |
| **title** | Room-specific override | Enter a target title, trimmed, 1–150 characters. The source title may identify the source in the picker. Leave the target title blank and do not equate it with the room's physical name. |
| **description** | Shared default requiring explicit review | Reuse editable text only after review. Remove room-specific claims, private location, tenant details and trust or approval claims. Required and nonblank. No bulk text transformation or AI inference. |
| **room_type** | Shared default requiring explicit review | Select or confirm **single_room**, **shared_room**, **bachelor_flat** or **self_contained** per applicable room. Listing category is independent of inventory's current physical **kind**. |
| **monthly_rent** | Shared default requiring explicit review | Positive decimal with database precision 10,2. Allow overrides and show each effective amount. This is advertised base rent. |
| **deposit_amount** | Shared default requiring explicit review | Non-negative decimal with precision 10,2. Zero is a valid explicit override. |
| **amenities**, **listing_amenities** | Shared default requiring explicit review | Start with an empty array as a safe shared default. When a landlord selects amenities or reviews copied suggestions, validate against the existing catalogue and create a fresh join for each listing. A blank override array clears the defaults for that room. |
| **area_id** and **area** relationship | Shared default requiring explicit review | Require an existing area for the target. The landlord may confirm an area shared by rooms on the same target property. In V1 choose it manually in the listing editor. A target property's area can be offered later as an owner-facing area suggestion. The source area does not flow automatically. |
| **area_name** and **amenity_names** projections | Server-generated field | Derive area name from the target's area and amenity names from its own joins. Exclude all projection fields from create input. |
| **address** | Shared default requiring explicit review | Enter a required public-facing target address, up to 255 characters. Only use explicitly entered or selected target advertisement text for a shared address. V1 starts blank. Never auto-populate from the source or **Property.private_address**. |
| **latitude**, **longitude** | Room-specific override | Default both to null. Optional user-selected target pin with paired and bounded coordinates. Do not copy the source pin. |
| **google_place_id** | Room-specific override | Default to null. Only accept a Place ID from an explicit target location selection. Existing input permits up to 512 characters and disallows a simultaneous exact pin. Do not copy a source Place ID. |
| **has_map_location**, **approximate_latitude**, **approximate_longitude** | Server-generated field | Use the existing public map projection after normal publication. No writable projection or private coordinates in the new response. |
| **date_available** | Room-specific override | Enter and review each target's required advertised date. Do not inherit it from the source. A listing date creates no vacancy or occupancy. Preserve existing listing date validation. |
| **availability_status** | Server-generated field | Existing draft service starts at **available**. This internal default never copies source **reserved** or **occupied** and conveys no vacancy or publication. |
| **status** | Server-generated field | Always **draft** on creation. Source publication, closure, expiry, rejection and moderation outcomes never carry over. |
| **listing_id** | Server-generated field | New ID per target. Source ID may select defaults in an owner-only read. It is never assigned to a target or accepted as its ID. |
| **landlord_id** | Server-generated field | Derive from authenticated landlord. Reject a body-supplied owner. Independently check source and target ownership. |
| **rentable_space_id**, **rentable_space** relationship | Room-specific override | Use the explicitly selected target ID only. The original source association, **space_key**, physical name, confirmation metadata and **property_id** are prohibited as duplication inputs. A property ID in a scoped route identifies the target parent and must be verified. |
| **created_at**, **updated_at** | Server-generated field | Apply existing database and service timestamp behavior on new rows. Do not mirror timestamps. |
| **photos** and **ListingPhoto** fields **photo_id**, **listing_id**, **url**, **uploaded_at**, **listing** | Prohibited duplication | Start empty. Upload independently after draft creation through the existing route. The new upload owns its row and uses its own server-generated metadata. |
| **vacancies** relationship and related vacancy, occupancy and event IDs, dates, rent and status | Prohibited duplication | No source history, current rental state or related rows are copied. |
| Listing moderation records including **moderation_id**, **listing_id**, **admin_id**, **decision**, **reason**, **decided_at** | Prohibited duplication | A new listing starts without a moderation record. Submit and review separately. |
| Listing-scoped verification, evidence, review history and trust projections | Prohibited duplication | Do not fetch or copy source **property_authorization** status, request ID, evidence rows or blobs, review metadata or badges. User-level phone and identity are checked as existing account facts during publication. |
| Enquiries, leads, disputes, billing flags, matching exposures, saved listings, alerts and tenant interest | Prohibited duplication | Keep relations and identifiers on the original listing. A draft save writes none of these records. |
| Rental requirements or house rules | Prohibited duplication | No structured field exists in this schema. Any applicable sentence in **description** is subject to the description review above. |

## 5. Photograph and media policy

**Confirmed.** The existing upload endpoint requires an owned listing and checks JPEG, PNG or WebP type, signatures and the 10 MB limit. The service uploads to Cloudinary, stores the secure URL against the listing and reverts a pending or active listing to draft if its photos were changed. The provider public ID is returned to the service but stored only in the upload result used for compensating deletion if the database write fails. The photo table stores a listing FK with database cascade, its own ID, URL and upload timestamp. A database cascade removes rows, with no provider cleanup implied. The inspected landlord routes expose upload and no normal listing-photo deletion API. The URL model supplies no shared-asset ownership, reference counting or authorization scheme. [Upload endpoint](backend/app/api/v1/endpoints/landlord_listings.py#L360) · [Upload transaction](backend/app/services/landlord_listing_service.py#L236) · [Cloudinary storage](backend/app/services/photo_storage.py) · [Photo model](backend/app/models/listing.py#L172)

**Recommended.** Create text-only drafts and require separate uploads for photos that accurately describe each room. Do not clone URLs, IDs, Cloudinary objects or source bytes, offer automatic imports, or let a request pass a photo URL. This avoids a draft copy referencing an asset that is later deleted, confusing room appearance, or copying a resource with the wrong access scope. Upload and its compensating provider deletion stay outside the draft transaction.

A future shared-facility feature needs explicit owner selection, verified property association, an asset record with provider object ID and visibility, distinct listing attachment records with usage labels, deduplication policy and safe reference-aware deletion. Review private evidence segregation, unlawful or misleading attachments, lifecycle cleanup and delivery access before supporting it. Reusing the same URL in multiple **listing_photos** rows cannot supply those guarantees.

## 6. Canonical listing protections

- Derive the landlord from authentication and apply ownership filters to every lookup. A source is only text provenance. Its user, property, trust and status never authorize a target. A missing or foreign source or target returns the same generic owner-safe 404. A batch containing any such target fails as a whole and reveals no failing foreign identity or other owners' counts.
- A target must be an explicitly selected, owned **RentableSpace** with confirmed membership under the route's active owned property, active itself and empty of any canonical listing. Confirm current membership and state again under lock. Compare the submitted room version for the future batch. Re-resolve any stale selection in the UI before the next attempt. Existing selected-room POST revalidates state and ownership, but takes no **If-Match** or room version.
- Reject duplicate target IDs even if values differ. A linked draft, active, taken, removed, closed or other historical listing claims the space. Offer a separately verified owner link to the existing listing. No replacement, detachment, reassignment or duplicate inventory is part of this workflow. Never infer targets by address, place, AI or label.
- Continue to validate target content through the existing create schema, area lookup and amenity lookup. Validation errors identify the affected row and field without echoing raw private values. The unique **listings_rentable_space_key** and same-owner FK remain the final database protections. [Canonical constraints](backend/app/models/listing.py#L57) · [Eligibility and lock](backend/app/services/inventory_service.py#L489)

## 7. Transaction and locking design

### What the existing primitive supports

Calling **create_listing(commit=False)** repeatedly with the same session can write multiple drafts before one commit. It retains validation, **ListingRepository.add** flush, listing audit and abuse evaluation, version advance and inventory link audit. It also takes the single-room lock itself and calls **Session.rollback()** on selected inventory, integrity and SQLAlchemy exceptions, even with **commit=False**. Area and amenity checks run before its internal try block. Therefore the current primitive is suitable for an all-or-nothing outer transaction with an outer exception boundary. It does not provide savepoint isolation or a safe continue-after-error loop. Existing AI depends on caller-owned commit and draft validation. Its behavior must be preserved. [Listing service](backend/app/services/landlord_listing_service.py#L83) · [Listing repository](backend/app/repositories/listing_repository.py#L34) · [Assistant transaction](backend/app/services/assistant_service.py#L187)

### Recommended transaction for a future batch

1. Parse and validate a bounded request, deduplicate target IDs, resolve effective fields and validate the static schema before locks. Check the owner's source at preparation time. The final request sends reviewed values and does not read the source or the photo provider during the transaction.
2. Open one owner-scoped transaction. First acquire the target property row lock, using an explicit **FOR UPDATE OF Property**. Preserve database ownership and property membership predicates. Check for a durable request receipt before declaring the request new. For a fresh request, verify the property is active and claim the owner-scoped request UUID in the same transaction. A different property with the same UUID cannot enter a second write on that identity.
3. Under the parent lock, lock every selected room in ascending **rentable_space_id** order with explicit **FOR UPDATE OF RentableSpace**, regardless of UI order. Check same property, owner, confirmed membership, current room version and archive state. Then query canonical listing IDs in a fresh statement under the intended PostgreSQL **READ COMMITTED** isolation level. This sees a link committed by a transaction that won while the current one waited. Keep the database unique constraint as the last line of protection.
4. Start listing writes only after every target passes. Reuse **LandlordListingService** validation, draft construction, canonical link, version advancement and events. The first implementation can call **create_listing(commit=False)** in ascending lock order after preflight if rehearsal confirms redundant per-item reads and locks are affordable. If needed, extract a narrow internal no-commit primitive for an already locked space. Its proof of eligibility must originate in the same transaction. Preserve manual and AI wrappers and rollback behavior. Do not use reflection to clone ORM objects or invoke the public endpoint in a loop.
5. Write the request receipt's result and persist the existing **listing.created** and **inventory.listing_linked** events with the drafts. Built-in abuse indicators are part of the same transaction. If operational traceability requires a batch-level event, record only approved safe IDs and counts. Do not place descriptions, request bodies, addresses or verification information in audit fields. Assemble and validate a minimal response before commit. A failure at any stage rolls back all drafts, links, room versions, new joins, audits, abuse indicators and receipt. Known uniqueness failures are classified after rollback using fresh owner-scoped reads. Other database failures remain retryable or unavailable with the same UUID. Never add new writes during conflict diagnosis.
6. Commit once and map results back to reviewed input order using explicit room IDs. Keep response assembly free from after-commit lazy loading so a post-commit read failure can be handled by replay. No provider, search, notifications, vacancy, occupancy or publication calls run in this transaction.

**Concurrency implications.** Existing selected-room create and explicit link already serialize on property and room. Archive and linked workflow paths use the same parent-first direction, with their existing listing and workflow locks later. Requests for the same property serialize even if their target sets are disjoint. A one-property batch avoids cross-property lock-order expansion and makes the wait bound measurable. Separate PostgreSQL sessions must prove compatibility with lifecycle mutations in disposable fixtures despite the lifecycle flag remaining disabled for rollout. Shared abuse-indicator writes across batches for one owner are an additional contention path to measure. [Inventory guard](backend/app/services/inventory_service.py#L489) · [Existing workflow lock ordering](backend/app/services/inventory_workflow_guard.py#L19) · [Abuse evaluation](backend/app/services/abuse_monitoring_service.py#L84)

| Approach | Benefit | Trade-off and recommendation |
| --- | --- | --- |
| One selected room via existing POST | Existing transaction, validation and canonical uniqueness. No schema change. | An ambiguous response needs a room read and owner verification. Use for C1.6c.1. |
| One atomic request for multiple rooms | All targets change together and can replay as one reviewed operation. | Holds locks longer and one stale target blocks the batch. Requires bounded validation, durable request identity and rehearsal. Adopt for the batch increment once approved. |
| Independently committed drafts | Each transaction is short and another target can succeed after a conflict. | Partial success is expected and each row needs durable recovery and explicit final state. A client loop over the existing POST cannot provide a reliable batch result. Omit this mode initially. |

## 8. Idempotency and recovery design

**What canonical uniqueness guarantees.** It prevents a second listing for the same room. It does not identify which request created the observed listing, distinguish identical input from a second tab's different input, prove a single operation created every listing in an observed set, or establish a replay response. The room registration UUID and digest belong to **RentableSpace** creation. Reusing them for listing creation would couple distinct operations. The assistant's per-conversation marker also has a narrower scope. [Inventory request metadata](backend/app/models/inventory.py#L209) · [Assistant replay guard](backend/app/services/assistant_service.py#L167) · [Listing schema](backend/app/schemas/landlord_listing.py#L87)

| Situation | C1.6c.1 with existing selected-room API | Future atomic batch with a receipt |
| --- | --- | --- |
| Draft saved but response lost | Freeze changes while resolving. Read the same owned room and show any observed canonical listing as an existing link that needs verification. The link alone cannot prove which attempt created it. If the room still appears unlinked, the landlord may retry the same values after review. A late winner still claims only one listing. | Retry the same UUID and exact reviewed request. If the first transaction committed, return the immutable mapping. If it rolled back, a retry may create the batch after fresh eligibility checks. |
| Target linked by another session | Refresh the room after 409 and offer the existing link. Never overwrite or attribute it to the current attempt. | Roll back the new batch with a row-specific canonical conflict. Show current states only after authorized reads. |
| Duplicate activation | Synchronous in-flight guard plus disabled controls and canonical uniqueness. | Same guard plus a unique owner-scoped receipt. Concurrent identical attempts converge on one write and one replay. |
| Late failure | One selected-room transaction rolls back the listing, link and events. An unreadable outcome follows the same owner verification path. | A failure before commit leaves no committed receipt or rows. A failure after commit is resolved by replay. Do not fill individual gaps or retry a subset automatically. |
| Inventory or source changes while preparing | Refresh the selection and do not repopulate from a changed account or source automatically. Suggested text is a snapshot. | Validate target versions and live eligibility at commit. Preserve the reviewed effective values instead of rereading source defaults. Source updates are independent of target state. |
| Leave, reload or sign in again after uncertainty | Route back to the owned room and inspect its canonical listing. Do not claim that in-memory inputs or evidence of the attempt persist. | Within the agreed recovery window, retry the same request if retained in session. Optionally approve an owner-only lookup by request UUID for reload recovery. Retain only safe metadata such as the property and request UUID if the product approves durable client storage. Without a receipt identifier, verify the room links manually. |

For the proposed batch, calculate a versioned digest over the target property and the ordered, normalized set of reviewed targets, room versions and effective writable fields. Use validated decimal, date, amenity and location representations. Preserve row order as part of the reviewed request. Use the same UUID and identical payload for a retry. A reused key with changed input yields **409 request_identity_conflict** without old inputs or foreign identifiers. A replay is **200** with the original creation mapping and no new audits or state changes. Treat the mapping as historical. A separately fetched listing may now be edited, pending, active or closed. Allow a replay for the still-authorized owner even if a property or room was archived after the original save. It performs no mutation. Fresh requests are subject to active-state checks.

## 9. Proposed API contracts

All examples use synthetic IDs and details. The existing base prefix is **/api/v1**. New endpoints, if approved, must use the authenticated landlord dependency and **Cache-Control: private, no-store** on successes and error responses. For the existing owner listing GET, verify effective cache policy in the runtime implementation and keep the projected defaults out of shared caches, logs and browser persistence.

### Preparing defaults from an owned advertisement

Use existing **GET /api/v1/users/me/listings** in C1.6c.1. Resolve the selected **listing_id** from that authenticated response and build this local projection. There is no server-side write or saved template.


```json
{
  "source_listing_id": 410,
  "suggested_defaults": {
    "description": "Furnished room with shared kitchen access.",
    "room_type": "single_room",
    "monthly_rent": "3200.00",
    "deposit_amount": "1600.00",
    "amenities": ["Furnished", "Wi-Fi"]
  }
}
```


If the full owner list proves too heavy, separately consider a narrow **GET /api/v1/users/me/listings/{listing_id}/draft-defaults** with the same projection. Use an owner predicate even for active public advertisements. An owned source in an unsupported status could return 409. A missing or foreign source returns the same 404. There is no need to add this route for the first increment. A source ID is not required in the creation payload when it only supplied editable values.

### Creating one draft with existing APIs

After confirming the selected target and reviewing the values, post to existing **POST /api/v1/listings**. Submit the regular fields and the target **rentable_space_id**. A successful response is **201** with the normal **LandlordListingResponse**, including a new listing ID, status **draft** and an empty photo array. Take the exact room-to-listing association from the selected target and confirmed response or owner room read. Proposed row-level error codes below belong to the future batch contract. [Existing POST](backend/app/api/v1/endpoints/landlord_listings.py#L186)


```json
{
  "rentable_space_id": 72,
  "area_id": 4,
  "title": "Upstairs room 02",
  "description": "Furnished room with shared kitchen access.",
  "room_type": "single_room",
  "monthly_rent": "3200.00",
  "deposit_amount": "1600.00",
  "address": "12 Example Lane",
  "date_available": "2027-01-10",
  "amenities": ["Furnished", "Wi-Fi"]
}
```


### Creating multiple drafts after approval

Proposed **POST /api/v1/users/me/properties/{property_id}/listing-drafts/bulk**. Use one body UUID, literal **confirmed: true**, a strict **defaults** allowlist and a bounded array of target rows. Each supplies the required room-specific fields and version. If the UI offers common target area or advertised address, expand the explicitly confirmed values into the corresponding rows before submission. Existing listing schemas validate each merged draft. Omitted override fields inherit the reviewed defaults. Explicit zero deposits and empty amenity arrays replace defaults. Null is only valid for optional location inputs under the existing schema. Unknown fields, duplicate targets and prohibited fields fail validation. The location input is evaluated as a whole per row.


```json
{
  "client_request_id": "cbecfd23-5edc-4358-8c73-36356c0b096e",
  "confirmed": true,
  "defaults": {
    "description": "Furnished room with shared kitchen access.",
    "room_type": "single_room",
    "monthly_rent": "3200.00",
    "deposit_amount": "1600.00",
    "amenities": ["Furnished", "Wi-Fi"]
  },
  "targets": [
    {
      "rentable_space_id": 72,
      "expected_room_version": 3,
      "details": {
        "area_id": 4,
        "title": "Upstairs room 02",
        "address": "12 Example Lane",
        "date_available": "2027-01-10"
      }
    },
    {
      "rentable_space_id": 79,
      "expected_room_version": 2,
      "details": {
        "area_id": 4,
        "title": "Upstairs room 03",
        "address": "12 Example Lane",
        "date_available": "2027-01-15",
        "monthly_rent": "3000.00",
        "deposit_amount": "0.00",
        "amenities": []
      }
    }
  ]
}
```


Example **201** response. An exact retry returns **200** with the same historical listing and room IDs, **created_count: 0**, **replayed_count: 2** and **outcome: "replayed"**. The **initial_status** records creation state and makes no claim about current publication.


```json
{
  "property_id": 11,
  "client_request_id": "cbecfd23-5edc-4358-8c73-36356c0b096e",
  "outcome": "created",
  "requested_count": 2,
  "created_count": 2,
  "replayed_count": 0,
  "drafts": [
    {"rentable_space_id": 72, "listing_id": 518, "initial_status": "draft"},
    {"rentable_space_id": 79, "listing_id": 519, "initial_status": "draft"}
  ]
}
```


Example **409** for stale or claimed rooms. Indices are zero-based in submitted order. The landlord must refetch owner-authorized records before changing the selection. A request identity conflict has no row indices.


```json
{
  "detail": {
    "code": "draft_batch_conflict",
    "issues": [
      {"code": "canonical_listing_exists", "item_indices": [0]},
      {"code": "stale_room_version", "item_indices": [1]}
    ]
  }
}
```


Example **422** for invalid effective values after merge. Label paths target the submitted row or defaults field without returning raw values.


```json
{
  "detail": {
    "code": "invalid_draft_batch",
    "issues": [
      {"code": "invalid_monthly_rent", "item_indices": [1], "field": "monthly_rent"}
    ]
  }
}
```


Use **401** for expired or absent credentials, **403** for missing landlord role and generic **404** for an unknown or foreign property or target. Use **409** for an owned but ineligible archive or provisional state, target under another owned property, outdated room version, canonical collision or changed request identity. Use **422** for invalid schema, duplicate target, invalid area or amenity, missing explicit confirmation or batch bounds. Use **503** for temporary database failures and treat timeouts or response loss as uncertain. Resolve ambiguity under the original identity. An owner-only receipt lookup can follow if reload recovery requires it. No new public endpoint, response field or publication route is needed.

## 10. Frontend workflow

1. Begin at the existing property room list or from the existing landlord **Rooms** area. Show only owner-confirmed eligible targets in the picker. Start with the owner-scoped paginated inventory list and retain explicit selections across pages.
2. Enter common values or select an owned source. Clearly mark suggested values, and use the current listing field labels, price controls, amenity controls and date and location conventions.
3. Review shared defaults. Show a separate public-address confirmation before saving. Require a dedicated title and advertised date per room. Explicitly label location choices, and keep existing exact-map privacy behavior.
4. Use a mobile-first accordion or sequential room editor with an error count and next incomplete target affordance. Maintain keyboard focus through added fields and validation. Show per-room values and override indicators in the final review. Avoid a horizontal spreadsheet.
5. At final confirmation, show the exact room and draft count, explain the all-or-nothing contract for a future batch, and use stable row links for errors. Guard against rapid duplicate activation and keep an unresolved attempt locked pending a retry or inventory verification.
6. Use the existing form and draft route for follow-up edits and new photo uploads. Continue through existing trust, submission and moderation workflows. On return, refresh the room and listing views using the owner APIs. Count and display draft creation separately from publishing and from room registration. Clear or re-scope prepared state when changing account or property.

Reuse the existing workspace, protected selection routes and listing editor. C1.6c.1 offers only working single-room controls. Multi-select and batch confirmation appear only when the corresponding API and recovery contract are delivered. [Existing selected-room route and draft editor](frontend/src/pages/inventoryRoutes.ts) · [Listing editor implementation](frontend/src/pages/LandlordDashboardPage.tsx#L2306)

## 11. Security and privacy assessment

| Risk | Proposed control |
| --- | --- |
| Guessing a source or target ID | Require landlord role and authenticate the owner match even if the source is publicly readable. Use generic 404 for unknown and foreign resources. Do not expose other owners' records, existence or positions in a batch. |
| Copying a private address or location | Keep **Property.private_address**, exact coordinates and Place IDs out of the source projection, new public responses and audit logs. Require explicit advertised address entry. Clearly tell landlords that the advertised address is visible to renters. A reviewed same-property address shared across targets comes from the landlord's explicit target entry. Test public output after normal approval as well as draft invisibility. |
| Sensitive details in free text | Restrict the suggestion to the approved fields, require explicit text review and keep existing moderation. Descriptions can contain personal or room-specific information. Do not promise automated detection or log the raw description. |
| Source status, trust or evidence leaking across rooms | Preserve normal ownership checks, avoid evidence fetches and permit no verification IDs, badges or approval fields in the request or response. Keep moderation and property authorization keyed to the new listing. |
| Media misuse or broken ownership | Start with an empty photo list, reject media fields and send uploads through the existing owner route only after draft creation. |
| Stale account or submission | Key local state by account and property, cancel stale reads and clear selection after account change. Use owner checks on receipt replay and every revalidation. Never expose private field values in validation details. Respect the existing request correlation and sanitized audit practices. |

## 12. Commercial compatibility

- Managed-space subscription capacity should count the proposed eligible **RentableSpace** population through the future entitlement service. Duplicating an advertisement changes no physical inventory or capacity. Workflow C can create one space only when the landlord explicitly registers it and would use any future capacity check for that operation.
- Bulk preparation could later be a premium automation entitlement. Put any future check on the server operation through the future entitlement resolver. A commercial rule is independent of the approved row-count and request-size bounds.
- The proposed preparation uses typed landlord inputs and a deterministic projection. It creates no AI requests, metered tokens or WhatsApp messages. A future AI suggestion would require explicit invocation, separate usage metering and a landlord review before the same strict API validation.
- A promotion is a separate product attached to explicitly eligible, published listings or a separately approved property placement model. Copying a text suggestion never copies price entitlements, paid placement, campaign state, impression counters or promotion history. This phase introduces no pricing, entitlement, billing or payment behavior. [Commercial audit](commercial-architecture-audit.md) · [Inventory capacity concept](phase-c1-1-inventory-architecture.md)

## 13. Testing strategy

These are proposed implementation tests. This phase ran static inspection only.

| Area | Test and expected outcome |
| --- | --- |
| Defaults and required room values | Table-test every allowlisted field, source projection, length limits and trimming, money precision, zero deposit, empty amenities override, coordinate pairing and exclusivity, required independent title and date, and explicit address. Verify unreviewed text and unsupported JSON keys cannot be submitted through the new flow. |
| Room identity and stale selection | Create drafts for two spaces under one owned property. Assert distinct listing IDs, preserved room IDs and keys, preserved source row and timestamp, and one version advance per successful link. Test already linked rooms in draft, active and historical states, duplicate target IDs, stale versions, provisional rooms, archived rooms and property, and wrong owned parent. |
| Authorization and privacy | Test anonymous, non-landlord, cross-owner source, cross-owner target, missing source and target, second-account state and receipt access. Compare missing and foreign error shapes. Assert no private address, exact pin, Place ID, evidence, source fields or public inventory IDs leak into public responses. Keep the existing public advertised address behavior. Verify field problem responses omit raw inputs. |
| Draft-only and data preservation | Assert all new listings start as drafts with the existing initial availability and no photos, vacancy, occupancy, enquiries, leads, disputes, exposures, alerts, notifications or inherited trust or moderation rows. After normal submission and approval, confirm independent authorization and moderation. Verify the source's rental and trust history by IDs and relevant hashes or counts. |
| Media | Verify no upload, reference copy or provider delete runs while creating drafts. Confirm that later uploads attach only to the intended owned listing. Simulate an upload database failure and confirm cleanup applies only to the newly uploaded provider object. |
| Transactions and audits | Inject failures during validation, a later draft insert, version or audit write, abuse evaluation, receipt write and commit. Confirm no partial results, orphan listing links, changed room versions or orphaned audits. Test a foreign target among otherwise valid rows with no writes or leaked indices. |
| Idempotency | Verify duplicate clicks, request digest normalization, same UUID and same payload replay, changed payload conflict, receipt scope, reply loss after commit and after rollback, a late winner with different draft details and recovery after reload. Ensure audit and notifications do not duplicate. |
| Frontend usability and legacy behavior | Exercise source and target selection, editable suggestions, incomplete fields, accessible row errors, two account sessions, owner verification of an ambiguous outcome, truthful registration-first status and continuation to the current draft editor. Regress manual unlinked creation, selected-room creation, existing explicit listing link, the AI conversation lock and single-listing marker, and existing room registration and vacancy flows. |

Reuse [listing endpoint and service tests](backend/tests/test_landlord_listing_endpoints.py), [inventory listing integration tests](backend/tests/test_inventory_listing_integration.py), [trust tests](backend/tests/test_trust_verification_service.py), [moderation tests](backend/tests/test_listing_moderation_service.py), [photo storage tests](backend/tests/test_photo_storage.py), and [landlord workspace tests](frontend/src/pages/LandlordDashboardPage.test.tsx) for implementation regressions. Use isolated SQLite for behavioral coverage and synthetic browser fixtures for the UI.

**Deferred PostgreSQL rehearsal.** Verify the existing inventory upgrade and predecessor on the approved disposable target. If a receipt migration is separately approved, rehearse both upgrade and rollback. Use separate sessions at the intended isolation and production-like pool configuration. Test overlapping batches in reversed input order, disjoint properties, same UUID on the same and different properties, exact replay while the receipt owner commits or rolls back, two independent UUIDs for one target, batch versus selected-room POST or explicit link, metadata edit, archive or membership races, and unrelated listing edits that contend on same-owner abuse indicators. Capture row-level and FK lock scopes, canonical queries after waits, database constraint names and SQLSTATE classification, deadlock or timeout recovery and a connection loss before and after commit. Check query plans for canonical existence, property and room scope and receipt lookup. Measure statement count, round trips, transaction and lock times, pool usage, request bytes and abuse-model contention for one-room and proposed maximum-size batches. Do not treat SQLite's lock behavior as evidence for those PostgreSQL properties. [C1.3a rehearsal gate](phase-c1-3a-postgresql-validation-report.md) · [C1.6a PostgreSQL matrix](phase-c1-6a-bulk-room-registration-report.md)

## 14. Required schema changes, if any

**C1.6c.1.** No schema change. Reuse the canonical listing foreign key, existing identifiers, room registration idempotency and owner APIs. The first release provides inventory verification after a lost response instead of an exact-replay promise for listing creation.

**Future atomic batch.** Recommend an additive, narrow batch receipt. A first design could use one new PostgreSQL table with **landlord_id** (existing user FK), **client_request_id** (UUID), **property_id** (same-owner composite FK), **request_digest** (32-byte digest with a format or algorithm version), **created_at** (server UTC timestamp) and immutable bounded **result** (JSONB with only ordered room/listing ID pairs and count). Use a composite unique or primary key on **(landlord_id, client_request_id)** dedicated to this operation. Validate result length, keep the receipt and its completeness in the same commit as the new links, and verify the read stays owner-scoped. A normalized child table can enforce per-item referential consistency if future reconciliation requires indexed item reads. The existing listing columns and all historical rows need no rewrite. Prefer additive indexes only where rehearsal or support needs prove necessary.

Approve retention and retry window before implementing a receipt. If full result storage is ever expired, retain a request tombstone or specify an expiry contract that cannot silently turn a known request into a new write. Store no raw draft text, private addresses, precise map data or authorization evidence. Make any new versioning, receipt or lookup contract an explicit architectural approval. The source defaults themselves do not need a persisted template table.

## 15. Risks and unresolved architectural decisions

| Topic | Decision or release condition |
| --- | --- |
| Exact retry for a single draft | The current API cannot attribute a room's canonical listing to a request. Approve owner verification for C1.6c.1 or approve a separate persistent single-create identity design if the product requires exact replay there. |
| Eligibility of source advertisements | Confirm whether the picker starts with draft and active only, whether to include pending, closed and expired content later, and whether recent moderation rejection needs an owner-safe policy beyond the existing status projection. Do not imply that approved status makes the source content appropriate for another room. |
| Address and map defaults | Approve V1's blank target advertised address and map inputs. For multi-room preparation, require a deliberate shared advertised address entry and determine whether each review needs a privacy acknowledgement. Free-text descriptions can still reveal details. |
| Batch cap and workload | The proposed 10-room starting point requires timing, request-size and abuse-indicator measurements. One property's serialization may be visible during concurrent edits. Preserve abuse monitoring and review expected bulk-event thresholds before rollout. |
| Receipt lifecycle | Approve schema, digest contract, retention, replay after archival and optional lookup for reload. The design assumes one-property batches and immutable room-to-listing mappings. |
| Similar room registration | If registration succeeds and advertisement preparation fails, the room remains. Keep separate confirmation, follow-up and retry states. Physical duplicates caused by distinct confirmed keys remain an owner review problem. |
| Integration and release | Existing backend workflows, legacy unlinked listings and data remain in scope for regression. PostgreSQL validation and architectural approval are required before deploying the new inventory-dependent flow. A shared-media architecture, multi-property batch and commercial enforcement require separate design. |

## 16. Recommended C1.6c.1 implementation scope

1. Add the owner-only, single-room **Duplicate advertisement details** entry to the existing property and listing workspaces. Use authenticated owner listing reads, an explicit eligible target and the restricted client projection of description, room type, rent, deposit and amenities.
2. Seed the existing selected-room draft editor with the reviewed suggestions. Require the target's title, advertised address and date, keep photos and map fields empty until the landlord enters them, and use the existing selected-room POST. Handle ambiguous outcomes through an owner room read and explicit verification.
3. Add **Register a similar room** only as a shortcut to the existing room form with an explicit new name and reference. Offer optional advertisement preparation after the room registration is confirmed. Keep independent records and workflows.
4. Run the focused and full regressions, plus synthetic browser checks for account isolation, linked-room races, privacy and mobile review. Leave lifecycle mutations disabled. Bring the multi-room atomic contract, receipt migration and PostgreSQL evidence back for separate architectural approval before building the batch writer.

C1.6c.0 ends with this design report. Application runtime, migrations, tests and existing business rules were left unchanged. No application database, external service or backfill was run.

