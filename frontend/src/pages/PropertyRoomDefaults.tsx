import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, getAmenities, getMyInventoryRooms, updateMyPropertyRoomDefaults, type InventoryRoom } from "../api";
import { AdvertisementDefaultsEditor } from "./BulkAdvertisementControls";
import { emptyAdvertisementDefaults, roomDefaultsPayload, type SharedAdvertisementFields } from "./bulkAdvertisementFields";
import { Pagination, usePageCursor } from "./InventoryPagination";
import { useInventoryQuery } from "./useInventoryQuery";

export function CopyRoomDefaults({
  accessToken, propertyId, onSelect,
}: { accessToken: string; propertyId: number; onSelect: (room: InventoryRoom) => void }) {
  const pager = usePageCursor();
  const [sourceId, setSourceId] = useState<number | null>(null);
  const read = useCallback((signal: AbortSignal) => getMyInventoryRooms(accessToken, {
    propertyId, archived: false, limit: 12, cursor: pager.cursor,
  }, signal), [accessToken, propertyId, pager.cursor]);
  const query = useInventoryQuery(read);
  const page = query.result.status === "success" ? query.result.data : null;
  const rooms = page?.items.filter((room) => room.membership_state === "confirmed" && room.advertisement_defaults) ?? [];
  const selected = rooms.find((room) => room.rentable_space_id === sourceId);
  return (
    <div className="property-defaults-source">
      {query.result.status === "loading" && <p role="status">Loading rooms…</p>}
      {query.result.status === "error" && <p role="alert">Rooms could not be loaded. <button type="button" onClick={query.retry}>Try again</button></p>}
      {page && <>
        {rooms.length ? <label>Copy details from
          <select value={sourceId ?? ""} onChange={(event) => setSourceId(Number(event.target.value) || null)}>
            <option value="">Choose a room</option>
            {rooms.map((room) => <option key={room.rentable_space_id} value={room.rentable_space_id}>{room.name}</option>)}
          </select>
        </label> : <p>No rooms with saved details on this page. You can enter shared details below.</p>}
        <button type="button" className="secondary-button" disabled={!selected} onClick={() => { if (selected) onSelect(selected); }}>
          Use saved details
        </button>
        <Pagination label="Room source pages" page={pager.page} hasPaged={pager.hasPaged} nextCursor={page.next_cursor}
          onPrevious={() => { setSourceId(null); pager.previous(); }}
          onNext={(cursor) => { setSourceId(null); pager.next(cursor); }} />
      </>}
    </div>
  );
}

export default function PropertyRoomDefaults({
  accessToken, propertyId, rooms, onSaved, onClose, onReload,
}: { accessToken: string; propertyId: number; rooms: InventoryRoom[]; onSaved: () => void; onClose: () => void; onReload: () => void }) {
  const catalogue = useInventoryQuery(getAmenities);
  const [fields, setFields] = useState<SharedAdvertisementFields>(emptyAdvertisementDefaults);
  const [replaceAmenities, setReplaceAmenities] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  const [stale, setStale] = useState(false);
  const mutation = useRef<AbortController | null>(null);
  useEffect(() => () => mutation.current?.abort(), []);
  const amenities = catalogue.result.status === "success" ? catalogue.result.data : [];
  const patch = roomDefaultsPayload(fields, amenities);
  if (replaceAmenities && catalogue.result.status === "success") patch.amenity_ids ??= [];

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mutation.current || !confirmed || rooms.length === 0 || Object.keys(patch).length === 0) return;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    setFailure("");
    try {
      await updateMyPropertyRoomDefaults(accessToken, propertyId, rooms.map(({ rentable_space_id, row_version }) => ({
        rentable_space_id, row_version,
      })), patch, controller.signal);
      if (!controller.signal.aborted) onSaved();
    } catch (error) {
      if (controller.signal.aborted) return;
      const needsReload = error instanceof ApiError && error.statusCode === 412;
      setStale(needsReload);
      setFailure(needsReload
        ? "A selected room changed. Reload the rooms and review your selection before trying again."
        : error instanceof Error ? error.message : "Room details could not be saved.");
    } finally {
      if (mutation.current === controller) {
        mutation.current = null;
        if (!controller.signal.aborted) setBusy(false);
      }
    }
  }

  return (
    <form className="landlord-form inventory-panel property-room-defaults" noValidate onSubmit={save}>
      <h3>Apply details to selected rooms</h3>
      <p>{rooms.map((room) => room.name).join(", ")}</p>
      <p>Fill in the details to replace. Blank fields keep their saved values. Changes apply to room defaults for future drafts.</p>
      <fieldset disabled={busy}>
        <label className="draft-checkbox">
          <input type="checkbox" checked={replaceAmenities} disabled={catalogue.result.status !== "success"}
            onChange={(event) => {
              setReplaceAmenities(event.target.checked);
              setFields((current) => ({ ...current, amenities: [] }));
              setConfirmed(false);
            }} />
          Replace room-specific amenities
        </label>
        {catalogue.result.status === "error" && <p role="status">Amenities unavailable. <button type="button" onClick={catalogue.retry}>Retry amenities</button></p>}
        <AdvertisementDefaultsEditor fields={fields} amenities={replaceAmenities ? amenities : []} issues={[]}
          optional hideAmenities={!replaceAmenities} idPrefix="selected-room-" onChange={(delta) => {
            setFields((current) => ({ ...current, ...delta }));
            setConfirmed(false);
          }} />
        <label className="draft-checkbox">
          <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
          Apply these changes to {rooms.length} selected {rooms.length === 1 ? "room" : "rooms"}
        </label>
        {failure && <p role="alert">{failure}</p>}
        <div className="inventory-actions">
          <button className="primary-button" type="submit" disabled={stale || !confirmed || !Object.keys(patch).length || !rooms.length}>Save room details</button>
          {stale && <button className="secondary-button" type="button" onClick={onReload}>Reload rooms</button>}
          <button className="secondary-button" type="button" onClick={onClose}>Cancel</button>
        </div>
      </fieldset>
      {busy && <p role="status">Saving room details…</p>}
    </form>
  );
}
