import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  ApiError,
  getAreas,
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
import AdvertisementTargetPicker from "./AdvertisementTargetPicker";
import { isEligibleAdvertisementRoom } from "./advertisementDuplication";
import {
  PROPERTIES_PATH, bulkAdvertisementsPath, bulkRoomRegistrationPath, bulkVacanciesPath, inventoryRoomPath, isRegistrationView, listingManagementPath,
  duplicateAdvertisementPath, propertyPath, registerSimilarRoomPath, registrationHeading, type InventoryView,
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

function Metrics({ values }: { values: Metric[] }) {
  return (
    <dl className="inventory-metrics" data-layout={values.length > 6 ? "property" : "portfolio"}>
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

function rentalMetrics(summary: InventorySummary): Metric[] {
  return [
    { label: "Open vacancies", value: summary.spaces_with_open_vacancies },
    { label: "Upcoming vacancies", value: summary.spaces_with_upcoming_vacancies },
    { label: "Occupied rooms", value: summary.spaces_with_current_occupancies },
    { label: "Needs review", value: summary.spaces_requiring_reconciliation, emphasis: "review" },
  ];
}

function PropertyLocation({ property, areas }: { property: InventoryProperty; areas: AreaNames }) {
  const area = property.area_id === null ? undefined : areas.get(property.area_id);
  const parts = [property.private_address, area].filter((part) => part?.trim());
  return <p className="inventory-location">{parts.length > 0 ? parts.join(" · ") : "Location unavailable"}</p>;
}

function PropertyCard({
  property, areas, onNavigate,
}: Pick<WorkspaceProps, "onNavigate"> & { property: InventoryProperty; areas: AreaNames }) {
  const counts = property.space_counts;
  const href = PROPERTIES_PATH + "/" + property.property_id;

  return (
    <li className="inventory-panel inventory-property-card">
      <div className="inventory-card-heading">
        <div>
          <h3>{property.name}</h3>
          <PropertyLocation property={property} areas={areas} />
        </div>
        <span className="inventory-badge" data-tone={property.archived_at === null ? "green" : "neutral"}>
          {property.archived_at === null ? "Active property" : "Archived property"}
        </span>
      </div>
      {counts ? (
        <dl className="inventory-card-counts">
          <div><dt>Active rooms</dt><dd>{numberFormat.format(counts.active_managed_spaces)}</dd></div>
          <div><dt>Available</dt><dd>{numberFormat.format(counts.spaces_with_open_vacancies)}</dd></div>
          <div><dt>Occupied</dt><dd>{numberFormat.format(counts.spaces_with_current_occupancies)}</dd></div>
        </dl>
      ) : <p>Room counts are unavailable.</p>}
      <AppLink
        aria-label={"Manage property: " + property.name}
        className="inventory-link"
        href={href}
        onNavigate={onNavigate}
      >
        Manage property <span aria-hidden="true">→</span>
      </AppLink>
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
  const cursor = pager.cursor;
  const fetchSummary = useCallback(
    (signal: AbortSignal) => getMyInventorySummary(accessToken, undefined, signal),
    [accessToken],
  );
  const fetchProperties = useCallback(
    (signal: AbortSignal) => getMyProperties(accessToken, { archived, cursor, limit: PROPERTY_PAGE_SIZE, spaceCounts: true }, signal),
    [accessToken, archived, cursor],
  );
  const summary = useInventoryQuery(fetchSummary);
  const properties = useInventoryQuery(fetchProperties);

  return (
    <>
      <section aria-labelledby="inventory-summary-heading">
        <h2 className="inventory-section-title" id="inventory-summary-heading">Portfolio overview</h2>
        {summary.result.status === "success" ? (
          <>
            <Metrics values={[
              { label: "Active properties", value: summary.result.data.active_properties },
              { label: "Active managed rooms", value: summary.result.data.active_managed_spaces },
              ...rentalMetrics(summary.result.data),
            ]} />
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
        <div className="inventory-section-heading">
          <div>
            <h2 className="inventory-section-title" id="inventory-properties-heading">Your properties</h2>
            <p>Available shows rooms with an open vacancy. Occupied uses current occupancy records.</p>
          </div>
          <div className="inventory-actions">
            <div aria-label="Property archive filter" role="group" className="inventory-filters">
              <button type="button" aria-pressed={!archived} onClick={() => onSelectArchiveFilter(false)}>Active</button>
              <button type="button" aria-pressed={archived} onClick={() => onSelectArchiveFilter(true)}>Archived</button>
            </div>
            <AppLink className="primary-button" href={PROPERTIES_PATH + "/new"} onNavigate={onNavigate}>Add Property</AppLink>
          </div>
        </div>
        {properties.result.status !== "success" ? (
          <RequestFeedback {...properties} label="your properties" onSignOut={onSignOut} />
        ) : (
          <>
            {properties.result.data.items.length === 0 ? (
              <div className="inventory-panel inventory-empty">
                <h3>{archived ? "No archived properties" : "No active properties yet"}</h3>
                <p>{archived
                  ? "Archived properties will appear here."
                  : "Check Archived for past properties, or review rooms that are awaiting property confirmation."}</p>
                {!archived && (
                  <AppLink className="inventory-link" href={PROPERTIES_PATH + "/review"} onNavigate={onNavigate}>
                    Review rooms <span aria-hidden="true">→</span>
                  </AppLink>
                )}
              </div>
            ) : (
              <ul className="inventory-property-list" aria-label={archived ? "Archived properties" : "Active properties"}>
                {properties.result.data.items.map((property) => (
                  <PropertyCard key={property.property_id} areas={props.areas} onNavigate={onNavigate} property={property} />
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
}: Pick<WorkspaceProps, "onNavigate" | "onCreateVacancy" | "vacancyLoadingId"> & {
  room: InventoryRoomRead;
  actionsAllowed: boolean;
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
    : state?.listing_status ? "No active vacancy" : "Vacancy status unavailable";
  const occupancyLabel = state?.current_occupancy === true ? "Occupied"
    : state?.current_occupancy === false ? "No current occupancy recorded" : "Occupancy unknown";
  return (
    <li className="inventory-panel inventory-room-card">
      <div className="inventory-card-heading">
        <div>
          <h3>{room.name}</h3>
          {room.space_key && <p className="inventory-location">Reference {room.space_key}</p>}
          {state?.listing_room_type && <p className="inventory-location">{roomTypeLabel(state.listing_room_type)}{advertisedRent != null && Number.isFinite(Number(advertisedRent))
            ? ` · ${roomRentFormat.format(Number(advertisedRent))} per room / month` : ""}</p>}
          {room.listing_id !== null && (action.kind !== "link" || action.href !== listingManagementPath(room.listing_id)) && (
            <AppLink
              aria-label={"Open linked listing for " + room.name}
              className="inventory-link"
              href={listingManagementPath(room.listing_id)}
              onNavigate={onNavigate}
            >
              Listing linked <span aria-hidden="true">&#8594;</span>
            </AppLink>
          )}
        </div>
        <div className="inventory-badges">
          <span className="inventory-badge" data-tone={room.archived_at === null ? "green" : "neutral"}>
            {room.archived_at === null ? "Active room" : "Archived room"}
          </span>
          <span className="inventory-badge" data-tone={room.membership_state === "provisional" ? "amber" : "neutral"}>
            {room.membership_state === "provisional" ? "Awaiting property confirmation" : "Confirmed property"}
          </span>
          {state?.reconciliation_required && <span className="inventory-badge" data-tone="amber">Needs review</span>}
        </div>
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
      <div className="inventory-actions">
        {action.kind === "link" ? (
          <AppLink className="primary-button" href={action.href} onNavigate={onNavigate}>{action.label === "Create advertisement" ? "Advertise room" : action.label}</AppLink>
        ) : onCreateVacancy !== undefined && (
          <button className="primary-button" type="button" disabled={vacancyLoadingId != null}
            onClick={() => onCreateVacancy(room)}>
            {vacancyLoadingId === room.rentable_space_id ? "Checking room..." : action.label}
          </button>
        )}
        {actionsAllowed && room.archived_at === null && (
          <details className="workspace-disclosure">
            <summary>More room actions</summary>
            <div className="inventory-actions">
              <AppLink className="inventory-link" href={inventoryRoomPath(room.rentable_space_id) + "/edit"} onNavigate={onNavigate}>
                Edit room name
              </AppLink>
              {isEligibleAdvertisementRoom(room) && (
                <AppLink className="inventory-link" href={duplicateAdvertisementPath(room.rentable_space_id)} onNavigate={onNavigate}>
                  Duplicate Advertisement Details
                </AppLink>
              )}
            </div>
          </details>
        )}
      </div>
    </li>
  );
}

function RoomList({
  accessToken, onNavigate, onSignOut, propertyId, actionsAllowed = true,
  onCreateVacancy, vacancyLoadingId, rentalRefresh,
}: WorkspaceProps & { propertyId?: number; actionsAllowed?: boolean }) {
  const pager = usePageCursor();
  const cursor = pager.cursor;
  const [roomFilter, setRoomFilter] = useState("");
  const fetchRooms = useCallback(
    (signal: AbortSignal) => getMyInventoryRooms(
      accessToken,
      { propertyId, provisional: propertyId === undefined ? true : undefined, cursor, limit: ROOM_PAGE_SIZE },
      signal,
    ),
    [accessToken, propertyId, cursor, rentalRefresh],
  );
  const rooms = useInventoryQuery(fetchRooms);
  const roomItems = rooms.result.status === "success" ? rooms.result.data.items : [];
  const visibleRooms = roomItems.filter((room) => [room.name, room.space_key ?? ""].some((text) =>
    text.toLocaleLowerCase().includes(roomFilter.trim().toLocaleLowerCase())));

  return (
    <section aria-labelledby="inventory-rooms-heading">
      <div className="inventory-section-heading">
        <div>
          <h2 className="inventory-section-title" id="inventory-rooms-heading">Rooms</h2>
          {roomItems.length > 0 && <label className="workspace-filter">Find a room on this page
            <input type="search" value={roomFilter} onChange={(event) => setRoomFilter(event.target.value)} />
          </label>}
        </div>
      </div>
      {rooms.result.status !== "success" ? (
        <RequestFeedback {...rooms} label="rooms" onSignOut={onSignOut} />
      ) : (
        <>
          {rooms.result.data.items.length === 0 ? (
            <div className="inventory-panel inventory-empty">
              <h3>{propertyId === undefined ? "No rooms awaiting property confirmation" : "No rooms linked to this property"}</h3>
            </div>
          ) : visibleRooms.length === 0 ? (
            <p role="status">No rooms on this page match your search.</p>
          ) : (
            <ul className="inventory-room-list" aria-label="Rooms">
              {visibleRooms.map((room) => (
                <RoomCard key={room.rentable_space_id} room={room} actionsAllowed={actionsAllowed}
                  onNavigate={onNavigate} onCreateVacancy={onCreateVacancy} vacancyLoadingId={vacancyLoadingId} />
              ))}
            </ul>
          )}
        </>
      )}
      <Pagination
        page={pager.page}
        hasPaged={pager.hasPaged}
        nextCursor={rooms.result.status === "success" ? rooms.result.data.next_cursor : null}
        onPrevious={pager.previous}
        onNext={pager.next}
        label="Room pages"
      />
    </section>
  );
}

function PropertyOverview({
  accessToken, onSignOut, propertyId, rentalRefresh,
}: WorkspaceProps & { propertyId: number }) {
  const fetchSummary = useCallback(
    (signal: AbortSignal) => getMyInventorySummary(accessToken, propertyId, signal),
    [accessToken, propertyId, rentalRefresh],
  );
  const summary = useInventoryQuery(fetchSummary);
  return (
    <section aria-labelledby="inventory-property-summary">
      <h2 className="inventory-section-title" id="inventory-property-summary">Property overview</h2>
      {summary.result.status === "success" ? (
        <Metrics values={[
          { label: "Active rooms", value: summary.result.data.active_managed_spaces },
          ...rentalMetrics(summary.result.data),
        ]} />
      ) : <RequestFeedback {...summary} label="property overview" onSignOut={onSignOut} />}
    </section>
  );
}

function PropertyDetails(props: WorkspaceProps & { propertyId: number; areas: AreaNames }) {
  const { accessToken, onNavigate, onSignOut, propertyId, areas } = props;
  const fetchProperty = useCallback(
    (signal: AbortSignal) => getMyProperty(accessToken, propertyId, signal),
    [accessToken, propertyId],
  );
  const property = useInventoryQuery(fetchProperty);
  if (property.result.status !== "success") {
    return <RequestFeedback {...property} label="this property" onSignOut={onSignOut} />;
  }

  const details = property.result.data.data;
  return (
    <>
      <section className="inventory-panel inventory-detail" aria-labelledby="inventory-property-name">
        <div className="inventory-card-heading">
          <div>
            <h2 id="inventory-property-name">{details.name}</h2>
            <PropertyLocation property={details} areas={areas} />
          </div>
          <span className="inventory-badge" data-tone={details.archived_at === null ? "green" : "neutral"}>
            {details.archived_at === null ? "Active property" : "Archived property"}
          </span>
        </div>
        <div className="inventory-management">
          {details.archived_at === null && (
            <>
              <AppLink className="primary-button" href={bulkRoomRegistrationPath(propertyId)} onNavigate={onNavigate}>Add Multiple Rooms</AppLink>
              <AppLink className="inventory-link" href={bulkAdvertisementsPath(propertyId)} onNavigate={onNavigate}>Prepare Multiple Advertisements</AppLink>
              <details className="workspace-disclosure"><summary>More property actions</summary>
                <div className="inventory-actions">
                  <AppLink className="inventory-link" href={propertyPath(propertyId) + "/rooms/new"} onNavigate={onNavigate}>Add Room</AppLink>
                  <AppLink className="inventory-link" href={registerSimilarRoomPath(propertyId)} onNavigate={onNavigate}>Register Similar Room</AppLink>
                  <AppLink className="inventory-link" href={bulkVacanciesPath(propertyId)} onNavigate={onNavigate}>Prepare Upcoming Vacancies</AppLink>
                  <AppLink className="inventory-link" href={propertyPath(propertyId) + "/edit"} onNavigate={onNavigate}>Edit property</AppLink>
                </div>
              </details>
            </>
          )}
          <AppLink className="inventory-link" href="/landlord/rooms" onNavigate={onNavigate}>Manage listings <span aria-hidden="true">→</span></AppLink>
          <AppLink className="inventory-link" href="/landlord/vacancies" onNavigate={onNavigate}>Manage vacancies <span aria-hidden="true">→</span></AppLink>
        </div>
      </section>
      <PropertyOverview {...props} />
      <RoomList {...props} actionsAllowed={details.archived_at === null} />
    </>
  );
}

function BulkPropertyView({ accessToken, propertyId, onNavigate, onSignOut, onBulkVacanciesSaved, kind, knownAreas }: WorkspaceProps & {
  propertyId: number;
  kind: "bulk-rooms" | "bulk-advertisements" | "bulk-vacancies";
  knownAreas?: Area[];
}) {
  const fetchProperty = useCallback(
    (signal: AbortSignal) => getMyProperty(accessToken, propertyId, signal),
    [accessToken, propertyId],
  );
  const property = useInventoryQuery(fetchProperty);
  if (property.result.status !== "success") {
    return (
      <>
        <AppLink className="inventory-link" href={propertyPath(propertyId)} onNavigate={onNavigate}>Back to property</AppLink>
        <RequestFeedback {...property} label="this property" onSignOut={onSignOut} />
      </>
    );
  }
  const details = property.result.data.data;
  if (details.archived_at !== null) {
    return (
      <>
        <AppLink className="inventory-link" href={propertyPath(propertyId)} onNavigate={onNavigate}>Back to property</AppLink>
        <p className="inventory-feedback" role="status">{kind === "bulk-advertisements"
          ? "This property is archived. Advertisements can only be prepared for an active property."
          : kind === "bulk-vacancies" ? "Upcoming vacancies can only be prepared for an active property."
          : "This property is archived. Rooms can only be added to an active property."}</p>
      </>
    );
  }
  if (kind === "bulk-vacancies") return <InventoryBulkVacancies accessToken={accessToken} propertyId={propertyId}
    propertyName={details.name} onNavigate={onNavigate} onSignOut={onSignOut} onSaved={onBulkVacanciesSaved} />;
  return kind === "bulk-advertisements"
    ? <InventoryBulkAdvertisements accessToken={accessToken} propertyId={details.property_id} propertyName={details.name} propertyAreaId={details.area_id}
        onNavigate={onNavigate} onSignOut={onSignOut} />
    : <InventoryBulkRegistration {...{ accessToken, property: details, onNavigate, onSignOut, knownAreas }} />;
}

export default function LandlordInventoryPage({
  view, ...props
}: WorkspaceProps & { view: InventoryView }) {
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

  const showLocations = view.kind === "portfolio" || view.kind === "property" || view.kind === "bulk-rooms";
  const fetchAreas = useCallback(
    (signal: AbortSignal) => showLocations ? getAreas(undefined, signal) : Promise.resolve([]),
    [showLocations],
  );
  const areasQuery = useInventoryQuery(fetchAreas);
  const areaData = areasQuery.result.status === "success" ? areasQuery.result.data : null;
  const areaNames = useMemo(() => new Map(areaData?.map((area) => [area.area_id, area.name])), [areaData]);

  return (
    <div className="landlord-inventory">
      {view.kind !== "portfolio" && view.kind !== "bulk-rooms" && view.kind !== "bulk-advertisements" && view.kind !== "bulk-vacancies" && (
        <AppLink className="inventory-link inventory-back" href={PROPERTIES_PATH} onNavigate={props.onNavigate}>
          <span aria-hidden="true">←</span> My Properties
        </AppLink>
      )}
      <header className="inventory-heading">
        <h1 ref={heading} tabIndex={-1}>
          {isRegistrationView(view) ? registrationHeading(view)
            : view.kind === "bulk-rooms" ? "Add Multiple Rooms"
            : view.kind === "bulk-advertisements" ? "Prepare Multiple Advertisements"
            : view.kind === "bulk-vacancies" ? "Prepare Upcoming Vacancies"
            : view.kind === "duplicate-target" ? "Duplicate Advertisement Details"
            : view.kind === "portfolio" ? "My Properties" : view.kind === "review" ? "Rooms needing review" : "Property details"}
        </h1>
        {view.kind === "portfolio" && <p>See your properties, open vacancies and current occupancies in one place.</p>}
        {view.kind === "review" && <p>These rooms are awaiting property confirmation.</p>}
      </header>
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
          propertyId={view.propertyId} kind={view.kind} knownAreas={areaData ?? undefined} />
      )}
      {view.kind === "property" && <PropertyDetails key={view.propertyId} {...props} propertyId={view.propertyId} areas={areaNames} />}
      {view.kind === "duplicate-target" && (
        <AdvertisementTargetPicker key={viewKey} {...props} sourceId={view.sourceId} />
      )}
      {view.kind === "review" && <RoomList {...props} />}
      {view.kind === "missing" && <p className="inventory-feedback" role="alert">This property could not be found.</p>}
    </div>
  );
}

