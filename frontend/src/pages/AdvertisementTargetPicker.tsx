import { useCallback, useEffect, useRef, useState } from "react";

import { getMyInventoryRooms, getMyProperties, getMyProperty } from "../api";
import AppLink from "../components/AppLink";
import { Pagination, usePageCursor } from "./InventoryPagination";
import { isEligibleAdvertisementRoom, readAdvertisementSources } from "./advertisementDuplication";
import { errorStatus, registrationError } from "./inventoryRegistrationFields";
import { createAdvertPath, duplicateAdvertisementPath, listingManagementPath, PROPERTIES_PATH } from "./inventoryRoutes";
import { type InventoryResult, useInventoryQuery } from "./useInventoryQuery";

type Props = {
  accessToken: string;
  sourceId?: number;
  onNavigate: (path: string) => void;
  onSignOut: () => void;
};

export function AdvertisementReadFeedback({ result, retry, onSignOut, label }: {
  result: InventoryResult<unknown>;
  retry: () => void;
  onSignOut: () => void;
  label: string;
}) {
  if (result.status === "success") return null;
  if (result.status === "loading") return <p role="status">Loading {label}…</p>;
  const status = errorStatus(result.error);
  return (
    <div className="inventory-feedback inventory-feedback-error">
      <p role="alert">{registrationError(result.error, false)}</p>
      {status === 401 ? <button className="secondary-button" type="button" onClick={onSignOut}>Sign in again</button>
        : status !== 403 && status !== 404 && <button className="secondary-button" type="button" onClick={retry}>Try again</button>}
    </div>
  );
}

function TargetRooms({ accessToken, sourceId, onNavigate, onSignOut, propertyId }: Props & { propertyId: number }) {
  const pager = usePageCursor();
  const heading = useRef<HTMLHeadingElement>(null);
  const read = useCallback(async (signal: AbortSignal) => {
    const { data: property } = await getMyProperty(accessToken, propertyId, signal);
    if (property.archived_at !== null) return { property, rooms: null };
    const rooms = await getMyInventoryRooms(accessToken, {
      propertyId, archived: false, limit: 12, cursor: pager.cursor,
    }, signal);
    return { property, rooms };
  }, [accessToken, propertyId, pager.cursor]);
  const query = useInventoryQuery(read);
  const ready = query.result.status === "success";
  useEffect(() => {
    if (ready) heading.current?.focus();
  }, [ready]);

  if (query.result.status !== "success") {
    return <AdvertisementReadFeedback {...query} onSignOut={onSignOut} label="rooms" />;
  }
  const { property, rooms } = query.result.data;
  const eligible = rooms?.items.filter((room) => room.property_id === propertyId && isEligibleAdvertisementRoom(room)) ?? [];
  return (
    <section className="advertisement-target-rooms" aria-labelledby="advertisement-target-heading">
      <h3 id="advertisement-target-heading" tabIndex={-1} ref={heading}>Select a room at {property.name}</h3>
      {rooms === null ? <p role="alert">This property is archived.</p> : (
        <>
          {eligible.length === 0 ? <p>No rooms without an advertisement on this page.</p> : (
            <ul className="advertisement-target-list">
              {eligible.map((room) => (
                <li key={room.rentable_space_id}>
                  <AppLink className="inventory-link" href={sourceId === undefined ? createAdvertPath(room.rentable_space_id) : duplicateAdvertisementPath(room.rentable_space_id, sourceId)} onNavigate={onNavigate}>
                    {room.name}
                  </AppLink>
                </li>
              ))}
            </ul>
          )}
          <Pagination page={pager.page} hasPaged={pager.hasPaged} nextCursor={rooms.next_cursor}
            onPrevious={pager.previous} onNext={pager.next} label="Target room pages" />
        </>
      )}
    </section>
  );
}

function TargetProperties(props: Props) {
  const [propertyId, setPropertyId] = useState<number | null>(null);
  const pager = usePageCursor();
  const read = useCallback((signal: AbortSignal) => getMyProperties(
    props.accessToken, { archived: false, limit: 12, cursor: pager.cursor }, signal,
  ), [props.accessToken, pager.cursor]);
  const query = useInventoryQuery(read);
  return (
    <>
      <AdvertisementReadFeedback {...query} onSignOut={props.onSignOut} label="active properties" />
      {query.result.status === "success" && (
        <>
          <label className="advertisement-source-label">Target property
            <select value={propertyId ?? ""} onChange={(event) => setPropertyId(Number(event.target.value) || null)}>
              <option value="">Choose a property</option>
              {query.result.data.items.filter((item) => item.archived_at === null).map((item) => (
                <option key={item.property_id} value={item.property_id}>{item.name}</option>
              ))}
            </select>
          </label>
          {query.result.data.items.length === 0 && <p>No active properties on this page. <AppLink href={PROPERTIES_PATH} onNavigate={props.onNavigate}>Go to My Properties</AppLink></p>}
          <Pagination page={pager.page} hasPaged={pager.hasPaged} nextCursor={query.result.data.next_cursor}
            onPrevious={() => { setPropertyId(null); pager.previous(); }}
            onNext={(cursor) => { setPropertyId(null); pager.next(cursor); }} label="Target property pages" />
        </>
      )}
      {propertyId !== null && <TargetRooms key={propertyId} {...props} propertyId={propertyId} />}
    </>
  );
}

export function ChooseAdvertisementRoom(props: Omit<Props, "sourceId">) {
  return (
    <section className="inventory-panel inventory-registration landlord-form" aria-label="Choose a room to advertise">
      <p>Choose a registered room to prepare a draft using its saved details.</p>
      <TargetProperties {...props} />
    </section>
  );
}

export default function AdvertisementTargetPicker(props: Props & { sourceId: number }) {
  const read = useCallback((signal: AbortSignal) => readAdvertisementSources(props.accessToken, signal), [props.accessToken]);
  const query = useInventoryQuery(read);
  const source = query.result.status === "success" ? query.result.data.find((item) => item.id === props.sourceId) : undefined;
  return (
    <section className="inventory-panel inventory-registration landlord-form" aria-labelledby="advertisement-source-heading">
      <AppLink className="inventory-link" href={source ? listingManagementPath(source.id) : "/landlord/rooms"} onNavigate={props.onNavigate}>Back to advertisements</AppLink>
      <h2 id="advertisement-source-heading">Choose a target room</h2>
      <AdvertisementReadFeedback {...query} onSignOut={props.onSignOut} label="your advertisement" />
      {query.result.status === "success" && (source ? (
        <>
          <p>Source advertisement <strong>{source.label}</strong></p>
          <TargetProperties {...props} />
        </>
      ) : <p role="alert">This advertisement is unavailable as a source.</p>)}
    </section>
  );
}

