import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  ApiError,
  changeMyPropertyLifecycle,
  changeMyRoomLifecycle,
  getAreas,
  getMyInventoryRoom,
  getMyInventoryRooms,
  getMyInventorySummary,
  getMyProperties,
  getMyProperty,
  type InventoryProperty,
  type InventoryRoomRead,
  type InventorySummary,
} from "../api";
import AppLink from "../components/AppLink";
import type { Area } from "../types/listing";
import { roomTypeLabel } from "../components/accommodationPresentation";
import { useInventoryQuery, type InventoryResult } from "./useInventoryQuery";
import { roomVacancyAction } from "./inventoryVacancyActions";
import { Pagination, usePageCursor } from "./InventoryPagination";
import LandlordInventoryRegistration from "./LandlordInventoryRegistration";
import InventoryBulkRegistration from "./InventoryBulkRegistration";
import InventoryBulkAdvertisements from "./InventoryBulkAdvertisements";
import InventoryBulkVacancies from "./InventoryBulkVacancies";
import AdvertisementTargetPicker, { ChooseAdvertisementRoom } from "./AdvertisementTargetPicker";
import PropertyCoverPhoto from "./PropertyCoverPhoto";
import PropertyRoomDefaults from "./PropertyRoomDefaults";
import PropertyRoomGroups from "./PropertyRoomGroups";
import InventoryLifecycleAction from "./InventoryLifecycleAction";
import { isEligibleAdvertisementRoom } from "./advertisementDuplication";
import {
  PROPERTIES_PATH, bulkAdvertisementsPath, bulkRoomRegistrationPath, bulkVacanciesPath, inventoryRoomPath, isRegistrationView, listingManagementPath,
  draftListingPath, duplicateAdvertisementPath, propertyPath, registerSimilarRoomPath, registrationHeading, type InventoryView,
} from "./inventoryRoutes";
export { matchInventoryPath, PROPERTIES_PATH, type InventoryView } from "./inventoryRoutes";
import "./LandlordInventoryPage.css";

type WorkspaceProps = {
  accessToken: string;
  onNavigate: (path: string) => void;
  onSignOut: () => void;
  onCreateVacancy?: (room: InventoryRoomRead) => void;
  vacancyLoadingId?: number | null;
  rentalRefresh?: number;
  onBulkVacanciesSaved?: () => void;
  onInventoryChanged?: () => void;
  vacancyFeedback?: { message: string; error?: boolean; signIn?: boolean } | null;
};

type AreaNames = ReadonlyMap<number, string>;
type Metric = { label: string; value: number; emphasis?: "review" };

const PROPERTY_PAGE_SIZE = 6;
const ROOM_PAGE_SIZE = 12;
const numberFormat = new Intl.NumberFormat("en-ZA");
const roomRentFormat = new Intl.NumberFormat("en-ZA", { style: "currency", currency: "ZAR" });

function RequestFeedback({
  result,
  label,
  retry,
  onSignOut,
}: {
  result: InventoryResult<unknown>;
  label: string;
  retry: () => void;
  onSignOut: () => void;
}) {
  if (result.status === "loading") {
    return <p className="inventory-feedback" role="status">Loading {label}…</p>;
  }
  if (result.status === "success") return null;

  const status = result.error instanceof ApiError ? result.error.statusCode : null;
  const message = status === 401 ? "Your session has expired. Sign in again to continue."
    : status === 403 ? "You don't have access to this landlord inventory."
    : status === 404 ? "This inventory could not be found or is unavailable to your account."
    : status === 409 || status === 412 ? "This inventory changed. Refresh to see the latest information."
    : status === 503 ? "Inventory is temporarily unavailable. Please try again."
    : "We couldn't load " + label + ". Check your connection and try again.";
  return (
    <div className="inventory-feedback inventory-feedback-error">
      <p role="alert">{message}</p>
      {status === 401 ? (
        <button className="secondary-button" type="button" onClick={onSignOut}>Sign in again</button>
      ) : status !== 403 && status !== 404 && (
        <button className="secondary-button" type="button" onClick={retry}>Try again</button>
      )}
    </div>
  );
}

function Metrics({ values, layout }: { values: Metric[]; layout?: "portfolio" | "property" }) {
  return (
    <dl className="inventory-metrics" data-layout={layout ?? (values.length > 6 ? "property" : "portfolio")}>
      {values.map(({ label, value, emphasis }) => (
        <div className="inventory-metric" data-emphasis={value > 0 ? emphasis : undefined} key={label}>
          <dt>{label}</dt>
          <dd>{numberFormat.format(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ManagedSpaceUsage({
  accessToken, onNavigate, onSignOut, refreshVersion, compact = false,
}: Pick<WorkspaceProps, "accessToken" | "onNavigate" | "onSignOut"> & { refreshVersion: number; compact?: boolean }) {
  const readSummary = useCallback(
    (signal: AbortSignal) => getMyInventorySummary(accessToken, undefined, signal),
    [accessToken, refreshVersion],
  );
  const summary = useInventoryQuery(readSummary);
  const data = summary.result.status === "success" ? summary.result.data : null;
  const reconciliationAvailable = data !== null
    && typeof data.unmapped_legacy_listings === "number"
    && typeof data.invalid_listing_links === "number"
    && typeof data.reconciliation_incomplete === "boolean";

  return (
    <section aria-labelledby="managed-space-usage-heading" className="landlord-inventory inventory-panel managed-space-usage">
      <div className="inventory-section-heading">
        <div>
          <h2 className="inventory-section-title" id="managed-space-usage-heading">Managed space usage</h2>
          {!compact && <p>Each non-archived room counts once, including occupied, vacant, upcoming, unadvertised and provisional rooms.</p>}
        </div>
        {!compact && <AppLink className="inventory-link" href={PROPERTIES_PATH} onNavigate={onNavigate}>Manage properties</AppLink>}
      </div>
      {data === null ? <RequestFeedback {...summary} label="managed space usage" onSignOut={onSignOut} /> : (
        <>
          {compact && <p className="workspace-metric" aria-label={numberFormat.format(data.active_managed_spaces) + " total managed spaces"}>{numberFormat.format(data.active_managed_spaces)}</p>}
          <details className="workspace-disclosure" open={compact ? undefined : true}>
            <summary>Usage details{data.reconciliation_incomplete ? " · Needs review" : ""}</summary>
            {compact && <p>Includes occupied, vacant, upcoming, unadvertised and provisional rooms. Archived rooms are separate.</p>}
          <Metrics values={[
            { label: "Total managed spaces", value: data.active_managed_spaces },
            { label: "Archived spaces", value: data.archived_spaces },
            { label: "Rooms needing review", value: data.spaces_requiring_reconciliation, emphasis: "review" },
            ...(reconciliationAvailable ? [
              { label: "Unmapped legacy listings", value: data.unmapped_legacy_listings, emphasis: "review" as const },
            ] : []),
          ]} />
          {!reconciliationAvailable && <p role="status">Legacy reconciliation details are unavailable.</p>}
          {reconciliationAvailable && data.reconciliation_incomplete && (
            <aside className="inventory-review" aria-label="Inventory reconciliation">
              <div>
                <strong>Reconciliation incomplete</strong>
                <p>Unmapped listings are excluded from usage until they are linked to a space.</p>
                {data.invalid_listing_links > 0 && (
                  <p>{numberFormat.format(data.invalid_listing_links)} {data.invalid_listing_links === 1
                    ? "listing has an invalid or duplicate space link."
                    : "listings have invalid or duplicate space links."}</p>
                )}
              </div>
            </aside>
          )}
          </details>
        </>
      )}
    </section>
  );
}

function rentalMetrics(summary: NonNullable<InventoryProperty["space_counts"]>): Metric[] {
  const unrecorded = summary.spaces_without_recorded_rental_status;
  return [
    { label: "Registered rooms", value: summary.active_managed_spaces },
    { label: "Confirmed occupied", value: summary.spaces_with_current_occupancies },
    { label: "Open vacancies", value: summary.spaces_with_open_vacancies },
    ...(unrecorded === undefined ? [] : [{ label: "Status not recorded", value: unrecorded }]),
  ];
}

function OtherInventoryCounts({ summary }: { summary: InventorySummary }) {
  const relevant = [
    { label: "Upcoming vacancies", value: summary.spaces_with_upcoming_vacancies },
    { label: "Paused vacancies", value: summary.spaces_with_paused_vacancies },
    { label: "Needs review", value: summary.spaces_requiring_reconciliation },
  ].filter(({ value }) => value > 0);
  if (!relevant.length) return null;
  return (
    <dl className="inventory-secondary-counts">
      {relevant.map(({ label, value }) => <div key={label}><dt>{label}</dt><dd>{numberFormat.format(value)}</dd></div>)}
    </dl>
  );
}

function PropertyLocation({ property, areas }: { property: InventoryProperty; areas: AreaNames }) {
  const address = property.private_address?.trim();
  const area = property.area_id === null ? undefined : areas.get(property.area_id)?.trim();
  const includesArea = area && address?.split(",").some((part) =>
    part.trim().toLocaleLowerCase("en-ZA") === area.toLocaleLowerCase("en-ZA"));
  const parts = [address, includesArea ? undefined : area].filter(Boolean);
  return <p className="inventory-location">{parts.length > 0 ? parts.join(" · ") : "Location unavailable"}</p>;
}

function PropertyCard({
  property, areas, onNavigate, onSignOut, onLifecycleChange,
}: Pick<WorkspaceProps, "onNavigate" | "onSignOut"> & {
  property: InventoryProperty;
  areas: AreaNames;
  onLifecycleChange: (action: "archive" | "restore") => Promise<void>;
}) {
  const counts = property.space_counts;
  const href = PROPERTIES_PATH + "/" + property.property_id;

  return (
    <li className="inventory-panel inventory-property-card">
      <div className="inventory-card-heading">
        <div>
          <h3>{property.name}</h3>
          <PropertyLocation property={property} areas={areas} />
        </div>
      </div>
      {property.archived_at === null && (counts ? (
        <dl className="inventory-card-counts">
          {rentalMetrics(counts).map(({ label, value }) => (
            <div key={label}><dt>{label}</dt><dd>{numberFormat.format(value)}</dd></div>
          ))}
        </dl>
      ) : <p className="inventory-location">Room counts are unavailable.</p>)}
      <div className="inventory-actions inventory-property-actions">
        <AppLink
          aria-label={"Manage property: " + property.name}
          className="inventory-link"
          href={href}
          onNavigate={onNavigate}
        >
          Manage property <span aria-hidden="true">→</span>
        </AppLink>
        <InventoryLifecycleAction kind="property" archived={property.archived_at !== null}
          name={property.name} change={onLifecycleChange} onSignOut={onSignOut} />
      </div>
    </li>
  );
}

function Portfolio({
  archived, onSelectArchiveFilter, pager, ...props
}: WorkspaceProps & {
  areas: AreaNames;
  archived: boolean;
  onSelectArchiveFilter: (archived: boolean) => void;
  pager: ReturnType<typeof usePageCursor>;
}) {
  const { accessToken, onNavigate, onSignOut } = props;
  const [notice, setNotice] = useState<{ message: string } | null>(null);
  const noticeRef = useRef<HTMLParagraphElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const [searchText, setSearchText] = useState("");
  const [search, setSearch] = useState("");
  const cursor = pager.cursor;
  const fetchSummary = useCallback(
    (signal: AbortSignal) => getMyInventorySummary(accessToken, undefined, signal),
    [accessToken],
  );
  const fetchProperties = useCallback(
    (signal: AbortSignal) => getMyProperties(accessToken, {
      archived, cursor, limit: PROPERTY_PAGE_SIZE, spaceCounts: true, search,
    }, signal),
    [accessToken, archived, cursor, search],
  );
  const summary = useInventoryQuery(fetchSummary);
  const properties = useInventoryQuery(fetchProperties);

  useEffect(() => {
    if (notice) noticeRef.current?.focus({ preventScroll: true });
  }, [notice]);

  async function changeProperty(property: InventoryProperty, action: "archive" | "restore") {
    const latest = await getMyProperty(accessToken, property.property_id);
    if (latest.data.row_version !== property.row_version || (latest.data.archived_at !== null) !== (action === "restore")) {
      throw new ApiError("Property changed.", 412);
    }
    await changeMyPropertyLifecycle(accessToken, latest, action);
    pager.reset();
    properties.retry();
    summary.retry();
    props.onInventoryChanged?.();
    setNotice({ message: property.name + (action === "archive" ? " was archived." : " was restored.") });
  }

  function applySearch(value: string) {
    const next = value.trim();
    setSearchText(next);
    if (next === search) return;
    pager.reset();
    setSearch(next);
    setNotice(null);
  }

  return (
    <>
      <section aria-labelledby="inventory-summary-heading">
        <h2 className="inventory-section-title" id="inventory-summary-heading">Portfolio overview</h2>
        {summary.result.status === "success" ? (
          <>
            <Metrics layout="portfolio" values={[
              { label: "Active properties", value: summary.result.data.active_properties },
              ...rentalMetrics(summary.result.data),
            ]} />
            <OtherInventoryCounts summary={summary.result.data} />
            {summary.result.data.provisional_spaces > 0 && (
              <aside className="inventory-review">
                <div>
                  <strong>Rooms without a property</strong>
                  <p>{numberFormat.format(summary.result.data.provisional_spaces)} {summary.result.data.provisional_spaces === 1 ? "room is" : "rooms are"} awaiting property confirmation.</p>
                </div>
                <AppLink className="inventory-link" href={PROPERTIES_PATH + "/review"} onNavigate={onNavigate}>
                  View rooms needing review <span aria-hidden="true">→</span>
                </AppLink>
              </aside>
            )}
          </>
        ) : <RequestFeedback {...summary} label="your portfolio overview" onSignOut={onSignOut} />}
      </section>

      <section aria-labelledby="inventory-properties-heading">
        <h2 className="inventory-section-title" id="inventory-properties-heading">Your properties</h2>
        <div className="inventory-portfolio-toolbar">
          <form role="search" aria-label="Search properties" className="inventory-property-search" onSubmit={(event) => {
            event.preventDefault();
            applySearch(searchText);
          }}>
            <input ref={searchInput} type="search" aria-label="Property name or suburb" placeholder="Property name or suburb"
              maxLength={150} value={searchText} onChange={(event) => setSearchText(event.target.value)} />
            <button className="secondary-button" type="submit">Search</button>
            {search && <button className="text-button" type="button" onClick={() => {
              applySearch("");
              searchInput.current?.focus();
            }}>Clear search</button>}
          </form>
          <div aria-label="Property archive filter" role="group" className="inventory-filters">
            <button type="button" aria-pressed={!archived} onClick={() => onSelectArchiveFilter(false)}>Active</button>
            <button type="button" aria-pressed={archived} onClick={() => onSelectArchiveFilter(true)}>Archived</button>
          </div>
        </div>
        {notice && <p ref={noticeRef} tabIndex={-1} className="inventory-feedback" role="status">{notice.message}</p>}
        {properties.result.status !== "success" ? (
          <RequestFeedback {...properties} label="your properties" onSignOut={onSignOut} />
        ) : (
          <>
            {properties.result.data.items.length === 0 ? (
              <div className="inventory-panel inventory-empty">
                <h3>{search ? "No properties match your search" : archived ? "No archived properties" : "No active properties yet"}</h3>
                <p>{search ? "Try a different name or suburb, or switch between Active and Archived."
                  : archived ? "Archived properties will appear here."
                    : "Add a property or review rooms awaiting property confirmation."}</p>
                {!search && !archived && (
                  <AppLink className="inventory-link" href={PROPERTIES_PATH + "/review"} onNavigate={onNavigate}>
                    Review rooms <span aria-hidden="true">→</span>
                  </AppLink>
                )}
              </div>
            ) : (
              <ul className="inventory-property-list" aria-label={archived ? "Archived properties" : "Active properties"}>
                {properties.result.data.items.map((property) => (
                  <PropertyCard key={property.property_id} areas={props.areas} onNavigate={onNavigate}
                    property={property} onSignOut={onSignOut} onLifecycleChange={(action) => changeProperty(property, action)} />
                ))}
              </ul>
            )}
          </>
        )}
        <Pagination
          page={pager.page}
          hasPaged={pager.hasPaged}
          nextCursor={properties.result.status === "success" ? properties.result.data.next_cursor : null}
          onPrevious={pager.previous}
          onNext={pager.next}
          label="Property pages"
        />
      </section>
    </>
  );
}

const vacancyLabels = {
  open: "Open vacancy",
  upcoming: "Upcoming vacancy",
  paused: "Paused vacancy",
} as const;

const publicationLabels = {
  pending: "Awaiting review",
  active: "Active listing",
  taken: "Taken",
  expired: "Expired",
  removed: "Removed",
  draft: "Draft",
  closed: "Closed",
} as const;

const rentalDate = new Intl.DateTimeFormat("en-ZA", { dateStyle: "medium", timeZone: "UTC" });

function RoomCard({
  room,
  actionsAllowed,
  onNavigate,
  onCreateVacancy,
  vacancyLoadingId,
  selection,
  lifecycle,
}: Pick<WorkspaceProps, "onNavigate" | "onCreateVacancy" | "vacancyLoadingId"> & {
  room: InventoryRoomRead;
  actionsAllowed: boolean;
  lifecycle?: { change: (action: "archive" | "restore") => Promise<void>; onSignOut: () => void };
  selection?: { checked: boolean; disabled: boolean; change: (checked: boolean) => void };
}) {
  const state = room.rental_state;
  const action = roomVacancyAction(room, actionsAllowed);
  const vacancy = state?.active_vacancy;
  const advertisedRent = state?.listing_monthly_rent;
  const listingUnavailable = state?.reconciliation_reasons.some(
    (reason) => reason === "listing_ownership_mismatch" || reason === "legacy_listing_missing",
  );
  const publication = state?.listing_status
    ? publicationLabels[state.listing_status]
    : room.listing_id === null && !listingUnavailable ? "Not advertised" : "Listing status unavailable";
  const vacancyLabel = vacancy
    ? vacancyLabels[vacancy.status]
    : state && (state.listing_status || (room.listing_id === null && !state.reconciliation_required))
      ? "No active vacancy" : "Vacancy status unavailable";
  const occupancyLabel = state?.current_occupancy === true ? "Confirmed occupied"
    : state?.current_occupancy === false ? "Not recorded" : "Occupancy unknown";
  return (
    <li className="inventory-panel inventory-room-card">
      <div className="inventory-card-heading">
        <div className="inventory-room-heading">
          {selection && <label className="property-room-select">
            <input type="checkbox" checked={selection.checked} disabled={selection.disabled}
              onChange={(event) => selection.change(event.target.checked)} />
            <span className="bulk-sr-only">Select {room.name}</span>
          </label>}
          <div>
            <h3>{room.name}</h3>
            {room.space_key && <p className="inventory-location">Reference {room.space_key}</p>}
            {room.advertisement_defaults?.monthly_rent && <p className="inventory-location">
              Default rent {roomRentFormat.format(Number(room.advertisement_defaults.monthly_rent))} / month
            </p>}
            {state?.listing_room_type && <p className="inventory-location">
              {roomTypeLabel(state.listing_room_type)}{advertisedRent != null && Number.isFinite(Number(advertisedRent))
                ? ` · ${roomRentFormat.format(Number(advertisedRent))} per room / month` : ""}
            </p>}
          </div>
        </div>
        {(room.archived_at !== null || room.membership_state === "provisional" || state?.reconciliation_required) && (
          <div className="inventory-badges">
            {room.archived_at !== null && <span className="inventory-badge" data-tone="neutral">Archived room</span>}
            {room.membership_state === "provisional"
              ? <span className="inventory-badge" data-tone="amber">Awaiting property confirmation</span>
              : state?.reconciliation_required && <span className="inventory-badge" data-tone="amber">Needs review</span>}
          </div>
        )}
      </div>
      <dl className="inventory-room-facts">
        <div><dt>Advertisement</dt><dd>{publication}</dd></div>
        <div>
          <dt>Vacancy</dt><dd>{vacancyLabel}</dd>
          {vacancy && (
            <dd className="inventory-room-date">
              Available from <time dateTime={vacancy.availability_date}>
                {rentalDate.format(new Date(vacancy.availability_date + "T00:00:00Z"))}
              </time>
            </dd>
          )}
        </div>
        <div>
          <dt>Occupancy</dt><dd>{occupancyLabel}</dd>
          {state?.future_occupancy && <dd>Future occupancy recorded</dd>}
        </div>
      </dl>
      <div className="inventory-actions inventory-room-actions">
        {action.kind === "link" ? (
          <AppLink className="primary-button" href={action.href} onNavigate={onNavigate}>{action.label === "Create advertisement" ? "Prepare advertisement" : action.label}</AppLink>
        ) : onCreateVacancy !== undefined && (
          <button className="primary-button" type="button" disabled={vacancyLoadingId != null}
            onClick={() => onCreateVacancy(room)}>
            {vacancyLoadingId === room.rentable_space_id ? "Checking room..." : action.label}
          </button>
        )}
        {room.listing_id !== null && !listingUnavailable
          && (action.kind !== "link" || ![listingManagementPath(room.listing_id), draftListingPath(room.listing_id)].includes(action.href)) && (
            <AppLink className="inventory-link" href={listingManagementPath(room.listing_id)} onNavigate={onNavigate}
              aria-label={"Manage advertisement for " + room.name}>Manage advertisement</AppLink>
        )}
        {actionsAllowed && (room.archived_at === null || lifecycle) && (
          <details className="workspace-disclosure">
            <summary>More room actions</summary>
            <div className="inventory-actions">
              {room.archived_at === null && <AppLink className="inventory-link" href={inventoryRoomPath(room.rentable_space_id) + "/edit"} onNavigate={onNavigate}>
                Edit room name
              </AppLink>}
              {isEligibleAdvertisementRoom(room) && (
                <AppLink className="inventory-link" href={duplicateAdvertisementPath(room.rentable_space_id)} onNavigate={onNavigate}>
                  Duplicate Advertisement Details
                </AppLink>
              )}
              {lifecycle && <InventoryLifecycleAction
                {...lifecycle} kind="room" archived={room.archived_at !== null} name={room.name} />}
            </div>
          </details>
        )}
      </div>
    </li>
  );
}

function RoomList({
  accessToken, onNavigate, onSignOut, propertyId, actionsAllowed = true,
  onCreateVacancy, vacancyLoadingId, rentalRefresh, onInventoryChanged,
}: WorkspaceProps & { propertyId?: number; actionsAllowed?: boolean }) {
  const pager = usePageCursor();
  const cursor = pager.cursor;
  const [roomFilter, setRoomFilter] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const archived = propertyId === undefined ? undefined : !actionsAllowed || showArchived;
  const [selectedRoomIds, setSelectedRoomIds] = useState<number[]>([]);
  const [editingDefaults, setEditingDefaults] = useState(false);
  const [detailsNotice, setDetailsNotice] = useState("");
  const fetchRooms = useCallback(
    (signal: AbortSignal) => getMyInventoryRooms(
      accessToken,
      { propertyId, archived, provisional: propertyId === undefined ? true : undefined, cursor, limit: ROOM_PAGE_SIZE },
      signal,
    ),
    [accessToken, propertyId, archived, cursor, rentalRefresh],
  );
  const rooms = useInventoryQuery(fetchRooms);
  const roomItems = rooms.result.status === "success" ? rooms.result.data.items : [];
  const selectedRooms = roomItems.filter((room) => selectedRoomIds.includes(room.rentable_space_id));
  const canEditDefaults = propertyId !== undefined && actionsAllowed;
  function clearSelection() { setSelectedRoomIds([]); setEditingDefaults(false); }

  async function changeRoom(room: InventoryRoomRead, action: "archive" | "restore") {
    const latest = await getMyInventoryRoom(accessToken, room.rentable_space_id);
    if (latest.data.row_version !== room.row_version || latest.data.property_id !== propertyId
        || (latest.data.archived_at !== null) !== (action === "restore")) {
      throw new ApiError("Room changed.", 412);
    }
    await changeMyRoomLifecycle(accessToken, latest, action);
    clearSelection();
    pager.reset();
    setDetailsNotice(action === "archive" ? room.name + " was archived." : room.name + " was restored.");
    rooms.retry();
    onInventoryChanged?.();
  }
  const visibleRooms = roomItems.filter((room) => [room.name, room.space_key ?? ""].some((text) =>
    text.toLocaleLowerCase().includes(roomFilter.trim().toLocaleLowerCase())));

  return (
    <section className="inventory-rooms" aria-labelledby="inventory-rooms-heading">
      <div className="inventory-section-heading">
        <div>
          <h2 className="inventory-section-title" id="inventory-rooms-heading">Rooms</h2>
          {propertyId !== undefined && actionsAllowed && <p>Occupancy comes from recorded move-ins. A room with no record may still be occupied.</p>}
        </div>
        {propertyId !== undefined && actionsAllowed && (
          <div className="inventory-filters" role="group" aria-label="Room archive filter">
            {[false, true].map((value) => (
              <button key={String(value)} type="button" aria-pressed={showArchived === value}
                onClick={() => {
                  if (showArchived === value) return;
                  clearSelection();
                  pager.reset();
                  setRoomFilter("");
                  setShowArchived(value);
                }}>
                {value ? "Archived rooms" : "Active rooms"}
              </button>
            ))}
          </div>
        )}
      </div>
      {(roomItems.length > 1 || roomFilter) && <label className="workspace-filter inventory-room-search">Find a room on this page
        <input type="search" value={roomFilter} onChange={(event) => setRoomFilter(event.target.value)} />
      </label>}
      {detailsNotice && <p className="inventory-feedback" role="status">{detailsNotice}</p>}
      {canEditDefaults && selectedRooms.length > 0 && !editingDefaults && (
        <button className="secondary-button" type="button" onClick={() => setEditingDefaults(true)}>Edit details for {selectedRooms.length} selected {selectedRooms.length === 1 ? "room" : "rooms"}</button>
      )}
      {propertyId !== undefined && editingDefaults && selectedRooms.length > 0 && (
        <PropertyRoomDefaults accessToken={accessToken} propertyId={propertyId} rooms={selectedRooms}
          onClose={() => setEditingDefaults(false)} onReload={() => { clearSelection(); rooms.retry(); }} onSaved={() => {
            clearSelection(); setDetailsNotice("Room details saved."); rooms.retry();
          }} />
      )}
      {rooms.result.status !== "success" ? (
        <RequestFeedback {...rooms} label="rooms" onSignOut={onSignOut} />
      ) : (
        <>
          {rooms.result.data.items.length === 0 ? (
            <div className="inventory-panel inventory-empty">
              <h3>{propertyId === undefined ? "No rooms awaiting property confirmation"
                : archived ? "No archived rooms" : "No active rooms at this property"}</h3>
            </div>
          ) : visibleRooms.length === 0 ? (
            <p role="status">No rooms on this page match your search.</p>
          ) : (
            <ul className="inventory-room-list" aria-label="Rooms">
              {visibleRooms.map((room) => (
                <RoomCard key={room.rentable_space_id} room={room} actionsAllowed={actionsAllowed}
                  onNavigate={onNavigate} onCreateVacancy={onCreateVacancy} vacancyLoadingId={vacancyLoadingId}
                  lifecycle={actionsAllowed && propertyId !== undefined && room.membership_state === "confirmed"
                    ? { change: (action) => changeRoom(room, action), onSignOut } : undefined}
                  selection={canEditDefaults && room.archived_at === null && room.membership_state === "confirmed" ? {
                    checked: selectedRoomIds.includes(room.rentable_space_id), disabled: editingDefaults,
                    change: (checked) => setSelectedRoomIds((current) => checked
                      ? [...current, room.rentable_space_id] : current.filter((id) => id !== room.rentable_space_id)),
                  } : undefined} />
              ))}
            </ul>
          )}
        </>
      )}
      <Pagination
        page={pager.page}
        hasPaged={pager.hasPaged}
        nextCursor={rooms.result.status === "success" ? rooms.result.data.next_cursor : null}
        onPrevious={() => { clearSelection(); pager.previous(); }}
        onNext={(next) => { clearSelection(); pager.next(next); }}
        label="Room pages"
        disabled={editingDefaults}
      />
    </section>
  );
}

function PropertyOverview({
  accessToken, onSignOut, propertyId, rentalRefresh, archived,
}: WorkspaceProps & { propertyId: number; archived: boolean }) {
  const fetchSummary = useCallback(
    (signal: AbortSignal) => getMyInventorySummary(accessToken, propertyId, signal),
    [accessToken, propertyId, rentalRefresh],
  );
  const summary = useInventoryQuery(fetchSummary);
  return (
    <section aria-label="Property overview">
      {summary.result.status === "success" ? (
        <>
          <Metrics layout="property" values={archived
            ? [{ label: "Archived rooms", value: summary.result.data.archived_spaces }]
            : rentalMetrics(summary.result.data)} />
          <OtherInventoryCounts summary={summary.result.data} />
        </>
      ) : <RequestFeedback {...summary} label="property overview" onSignOut={onSignOut} />}
    </section>
  );
}

function PropertyDetails(props: WorkspaceProps & { propertyId: number; areas: AreaNames; advancedRooms: boolean }) {
  const { accessToken, onNavigate, onSignOut, propertyId, areas } = props;
  const fetchProperty = useCallback(
    (signal: AbortSignal) => getMyProperty(accessToken, propertyId, signal),
    [accessToken, propertyId],
  );
  const property = useInventoryQuery(fetchProperty);
  const [notice, setNotice] = useState("");
  const [roomChanges, setRoomChanges] = useState(0);
  const [addRequest, setAddRequest] = useState(0);
  const [advanced, setAdvanced] = useState(props.advancedRooms);
  const advancedDetails = useRef<HTMLDetailsElement>(null);
  const propertyHeading = useRef<HTMLHeadingElement>(null);
  const headingFocused = useRef(false);
  const propertyLoaded = property.result.status === "success";
  useEffect(() => {
    if (propertyLoaded && !headingFocused.current) {
      propertyHeading.current?.focus({ preventScroll: true });
      headingFocused.current = true;
    }
  }, [propertyLoaded]);

  if (property.result.status !== "success") {
    return (
      <>
        <header className="inventory-heading"><h1>Property details</h1></header>
        <RequestFeedback {...property} label="this property" onSignOut={onSignOut} />
      </>
    );
  }

  const snapshot = property.result.data;
  const details = snapshot.data;
  const archived = details.archived_at !== null;

  async function changeProperty(action: "archive" | "restore") {
    await changeMyPropertyLifecycle(accessToken, snapshot, action);
    setNotice(action === "archive" ? details.name + " was archived." : details.name + " was restored.");
    property.retry();
    props.onInventoryChanged?.();
  }

  return (
    <>
      {notice && <p className="inventory-feedback" role="status">{notice}</p>}
      <section className="inventory-panel inventory-detail property-hero" aria-labelledby="inventory-property-name">
        <header className="inventory-heading inventory-card-heading">
          <div>
            <h1 id="inventory-property-name" ref={propertyHeading} tabIndex={-1}>{details.name}</h1>
            <PropertyLocation property={details} areas={areas} />
          </div>
          {archived && <span className="inventory-badge" data-tone="neutral">Archived property</span>}
        </header>
        <div className="inventory-management property-toolbar">
          {!archived && (
            <>
              <button className="primary-button" type="button" onClick={() => setAddRequest((value) => value + 1)}>Add rooms</button>
              <details className="workspace-disclosure" name="property-actions">
                <summary>Property settings</summary>
                <div className="inventory-actions">
                  <AppLink className="inventory-link" href={propertyPath(propertyId) + "/edit"} onNavigate={onNavigate}>Edit property</AppLink>
                  <InventoryLifecycleAction kind="property" archived={false} name={details.name}
                    change={changeProperty} onSignOut={onSignOut} />
                </div>
              </details>
            </>
          )}
          {archived && <InventoryLifecycleAction kind="property" archived name={details.name}
            change={changeProperty} onSignOut={onSignOut} />}
        </div>
        <PropertyCoverPhoto key={accessToken + ":" + propertyId} accessToken={accessToken} property={details} />
      </section>
      {archived ? <PropertyOverview {...props} archived rentalRefresh={(props.rentalRefresh ?? 0) + roomChanges} />
        : <PropertyRoomGroups property={details} areas={Array.from(areas, ([area_id, name]) => ({ area_id, name }))}
            accessToken={accessToken} addRequest={addRequest} refreshVersion={(props.rentalRefresh ?? 0) + roomChanges}
            onNavigate={onNavigate} onSignOut={onSignOut}
            onChanged={(kind) => {
              setRoomChanges((version) => version + 1);
              if (kind === "availability") props.onBulkVacanciesSaved?.();
              else props.onInventoryChanged?.();
            }}
            onAdvanced={() => {
              setAdvanced(true);
              advancedDetails.current?.querySelector("summary")?.focus();
            }} />}
      <details className="inventory-advanced-rooms" ref={advancedDetails} open={advanced}
        onToggle={(event) => setAdvanced(event.currentTarget.open)}>
        <summary>Advanced management</summary>
        {advanced && <>
          {!archived && <div className="inventory-management property-toolbar">
              <details className="workspace-disclosure property-add-rooms" name="advanced-property-actions">
                <summary>Manual room registration</summary>
                <div className="inventory-actions">
                  <AppLink className="inventory-link" href={propertyPath(propertyId) + "/rooms/new"} onNavigate={onNavigate}>One room</AppLink>
                  <AppLink className="inventory-link" href={bulkRoomRegistrationPath(propertyId)} onNavigate={onNavigate}>Several similar rooms</AppLink>
                  <AppLink className="inventory-link" href={propertyPath(propertyId) + "/rooms/copy"} onNavigate={onNavigate}>Copy details from an existing room</AppLink>
                  <AppLink className="inventory-link" href={registerSimilarRoomPath(propertyId)} onNavigate={onNavigate}>Register a similar room</AppLink>
                </div>
              </details>
              <details className="workspace-disclosure" name="advanced-property-actions">
                <summary>Advertisements</summary>
                <div className="inventory-actions">
                  <AppLink className="inventory-link" href={bulkAdvertisementsPath(propertyId)} onNavigate={onNavigate}>Prepare multiple advertisements</AppLink>
                  <AppLink className="inventory-link" href="/landlord/rooms" onNavigate={onNavigate}>View all advertisements</AppLink>
                </div>
              </details>
              <details className="workspace-disclosure" name="advanced-property-actions">
                <summary>Vacancies</summary>
                <div className="inventory-actions">
                  <AppLink className="inventory-link" href={bulkVacanciesPath(propertyId)} onNavigate={onNavigate}>Prepare upcoming vacancies</AppLink>
                  <AppLink className="inventory-link" href="/landlord/vacancies" onNavigate={onNavigate}>View all vacancies</AppLink>
                </div>
              </details>
          </div>}
          {archived && <div className="inventory-actions">
            <AppLink className="inventory-link" href="/landlord/rooms" onNavigate={onNavigate}>View all advertisements</AppLink>
            <AppLink className="inventory-link" href="/landlord/vacancies" onNavigate={onNavigate}>View all vacancies</AppLink>
          </div>}
          <RoomList {...props} actionsAllowed={!archived} rentalRefresh={(props.rentalRefresh ?? 0) + roomChanges}
            onInventoryChanged={() => {
              setRoomChanges((version) => version + 1);
              props.onInventoryChanged?.();
            }} />
        </>}
      </details>
    </>
  );
}

function BulkPropertyView({ accessToken, propertyId, onNavigate, onSignOut, onBulkVacanciesSaved, kind, knownAreas, reuseDetails }: WorkspaceProps & {
  propertyId: number;
  kind: "bulk-rooms" | "bulk-advertisements" | "bulk-vacancies";
  knownAreas?: Area[];
  reuseDetails?: boolean;
}) {
  const fetchProperty = useCallback(
    (signal: AbortSignal) => getMyProperty(accessToken, propertyId, signal),
    [accessToken, propertyId],
  );
  const property = useInventoryQuery(fetchProperty);
  const registrationHeading = kind === "bulk-rooms" && (
    <header className="inventory-heading"><h1>Add Multiple Rooms</h1></header>
  );
  if (property.result.status !== "success") {
    return (
      <>
        {registrationHeading}
        <AppLink className="inventory-link" href={propertyPath(propertyId)} onNavigate={onNavigate}>Back to property</AppLink>
        <RequestFeedback {...property} label="this property" onSignOut={onSignOut} />
      </>
    );
  }
  const details = property.result.data.data;
  if (details.archived_at !== null) {
    return (
      <>
        {registrationHeading}
        <AppLink className="inventory-link" href={propertyPath(propertyId)} onNavigate={onNavigate}>Back to property</AppLink>
        <p className="inventory-feedback" role="status">{kind === "bulk-advertisements"
          ? "This property is archived. Advertisements can only be prepared for an active property."
          : kind === "bulk-vacancies" ? "Upcoming vacancies can only be prepared for an active property."
          : "This property is archived. Rooms can only be added to an active property."}</p>
      </>
    );
  }
  if (kind === "bulk-vacancies") return <InventoryBulkVacancies accessToken={accessToken} property={details}
    areas={knownAreas} onNavigate={onNavigate} onSignOut={onSignOut} onSaved={onBulkVacanciesSaved} />;
  return kind === "bulk-advertisements"
    ? <InventoryBulkAdvertisements accessToken={accessToken} property={details}
        onNavigate={onNavigate} onSignOut={onSignOut} />
    : <InventoryBulkRegistration {...{ accessToken, property: details, onNavigate, onSignOut, knownAreas, reuseDetails }} />;
}

export default function LandlordInventoryPage({
  view, advancedRooms = false, ...props
}: WorkspaceProps & { view: InventoryView; advancedRooms?: boolean }) {
  const heading = useRef<HTMLHeadingElement>(null);
  const feedback = useRef<HTMLDivElement>(null);
  const [showArchived, setShowArchived] = useState(false);
  const propertyPager = usePageCursor();
  const viewKey = JSON.stringify(view);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [viewKey]);
  useEffect(() => {
    if (props.vacancyFeedback) feedback.current?.focus({ preventScroll: true });
  }, [props.vacancyFeedback]);

  const showLocations = view.kind === "portfolio" || view.kind === "property" || view.kind === "bulk-rooms" || view.kind === "bulk-vacancies";
  const fetchAreas = useCallback(
    (signal: AbortSignal) => showLocations ? getAreas(undefined, signal) : Promise.resolve([]),
    [showLocations],
  );
  const areasQuery = useInventoryQuery(fetchAreas);
  const areaData = areasQuery.result.status === "success" ? areasQuery.result.data : null;
  const areaNames = useMemo(() => new Map(areaData?.map((area) => [area.area_id, area.name])), [areaData]);

  return (
    <div className="landlord-inventory" data-workspace={view.kind === "portfolio" || view.kind === "property" ? view.kind : undefined}>
      {view.kind !== "portfolio" && view.kind !== "bulk-rooms" && view.kind !== "bulk-advertisements" && view.kind !== "bulk-vacancies" && (
        <AppLink className="inventory-link inventory-back" href={PROPERTIES_PATH} onNavigate={props.onNavigate}>
          <span aria-hidden="true">←</span> My Properties
        </AppLink>
      )}
      {view.kind !== "bulk-rooms" && view.kind !== "property" && (
        <header className={view.kind === "portfolio" ? "inventory-heading inventory-portfolio-heading" : "inventory-heading"}>
        <h1 ref={heading} tabIndex={-1}>
          {isRegistrationView(view) ? registrationHeading(view)
            : view.kind === "bulk-advertisements" ? "Prepare Multiple Advertisements"
            : view.kind === "bulk-vacancies" ? "Prepare Upcoming Vacancies"
            : view.kind === "duplicate-target" ? "Duplicate Advertisement Details"
            : view.kind === "advertisement-target" ? "Choose a room to advertise"
            : view.kind === "portfolio" ? "My Properties" : view.kind === "review" ? "Rooms needing review" : "Property unavailable"}
        </h1>
        {view.kind === "portfolio" && <AppLink className="primary-button inventory-heading-action"
          href={PROPERTIES_PATH + "/new"} onNavigate={props.onNavigate}>Add Property</AppLink>}
        {view.kind === "review" && <p>These rooms are awaiting property confirmation.</p>}
        </header>
      )}
      {view.kind === "property" && props.vacancyFeedback && (
        <div ref={feedback} tabIndex={-1}
          className={props.vacancyFeedback.error ? "inventory-feedback inventory-feedback-error" : "inventory-feedback"}>
          <p role={props.vacancyFeedback.error ? "alert" : "status"}>{props.vacancyFeedback.message}</p>
          {props.vacancyFeedback.signIn && (
            <button className="secondary-button" type="button" onClick={props.onSignOut}>Sign in again</button>
          )}
        </div>
      )}
      {view.kind === "portfolio" && (
        <Portfolio
          {...props}
          areas={areaNames}
          archived={showArchived}
          pager={propertyPager}
          onSelectArchiveFilter={(archived) => {
            if (archived !== showArchived) {
              setShowArchived(archived);
              propertyPager.reset();
            }
          }}
        />
      )}
      {isRegistrationView(view) && (
        <LandlordInventoryRegistration key={viewKey} {...props} view={view} onPropertyCreated={() => {
          setShowArchived(false);
          propertyPager.reset();
        }} />
      )}
      {(view.kind === "bulk-rooms" || view.kind === "bulk-advertisements" || view.kind === "bulk-vacancies") && (
        <BulkPropertyView key={props.accessToken + ":" + viewKey} {...props}
          propertyId={view.propertyId} kind={view.kind} knownAreas={areaData ?? undefined} reuseDetails={view.reuseDetails} />
      )}
      {view.kind === "property" && <PropertyDetails key={view.propertyId} {...props} propertyId={view.propertyId} areas={areaNames} advancedRooms={advancedRooms} />}
      {view.kind === "advertisement-target" && <ChooseAdvertisementRoom {...props} />}
      {view.kind === "duplicate-target" && (
        <AdvertisementTargetPicker key={viewKey} {...props} sourceId={view.sourceId} />
      )}
      {view.kind === "review" && <RoomList {...props} />}
      {view.kind === "missing" && <p className="inventory-feedback" role="alert">This property could not be found.</p>}
    </div>
  );
}

