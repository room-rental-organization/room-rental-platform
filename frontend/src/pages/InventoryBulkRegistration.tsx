import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import {
  getAmenities, registerMyInventoryRooms, type InventoryBulkRegistrationRequest, type InventoryBulkRegistrationResponse,
  type InventoryProperty,
} from "../api";
import AppLink from "../components/AppLink";
import type { Area } from "../types/listing";
import { isSupportedAdvertisementAmenity } from "./advertisementDuplication";
import { AdvertisementDefaultsEditor } from "./BulkAdvertisementControls";
import { canSelectAdvertisementRoom, emptyAdvertisementDefaults, roomDefaultsPayload, type SharedAdvertisementFields } from "./bulkAdvertisementFields";
import { CopyRoomDefaults } from "./PropertyRoomDefaults";
import InventoryBulkAdvertisements from "./InventoryBulkAdvertisements";
import { useInventoryQuery } from "./useInventoryQuery";
import "./InventoryBulkAdvertisements.css";
import {
  buildBulkRequest, describeBulkFailure, generatedRooms, MAX_BULK_ROOMS, validRoomRegistration, validateRooms,
  type AttemptFailure, type RoomField, type RoomFields,
} from "./inventoryBulkRegistrationFields";
import { creationRequestIds, suggestRoomReference } from "./inventoryRegistrationFields";
import { inventoryRoomPath, propertyPath } from "./inventoryRoutes";

type DraftRoom = RoomFields & {
  rowId: number;
  terms: SharedAdvertisementFields;
  referenceEdited: boolean;
  requestId: (fields: RoomFields) => string;
};

type Props = {
  accessToken: string;
  property: InventoryProperty;
  knownAreas?: Area[];
  reuseDetails?: boolean;
  onNavigate: (path: string) => void;
  onSignOut: () => void;
};

export default function InventoryBulkRegistration({ accessToken, property, knownAreas, reuseDetails = false, onNavigate, onSignOut }: Props) {
  const [rows, setRows] = useState<DraftRoom[]>([]);
  const [prefix, setPrefix] = useState("Room");
  const [quantity, setQuantity] = useState(reuseDetails ? "1" : "5");
  const [start, setStart] = useState("1");
  const [referencePrefix, setReferencePrefix] = useState("");
  const [appendGroup, setAppendGroup] = useState(false);
  const [terms, setTerms] = useState<SharedAdvertisementFields>(emptyAdvertisementDefaults);
  const [facilities, setFacilities] = useState<string[]>([]);
  const [showSource, setShowSource] = useState(reuseDetails);
  const [sourceName, setSourceName] = useState("");
  const [preparingAds, setPreparingAds] = useState(false);
  const catalogue = useInventoryQuery(getAmenities);
  const knownAmenities = catalogue.result.status === "success" ? catalogue.result.data ?? undefined : undefined;
  const amenities = knownAmenities?.filter(({ name }) => isSupportedAdvertisementAmenity(name)) ?? [];
  const [manualEdits, setManualEdits] = useState(false);
  const [generateError, setGenerateError] = useState("");
  const [replacement, setReplacement] = useState<RoomFields[] | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [showValidation, setShowValidation] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<AttemptFailure | null>(null);
  const [result, setResult] = useState<InventoryBulkRegistrationResponse | null>(null);
  const [focusTarget, setFocusTarget] = useState<string | null>(null);
  const nextRow = useRef(0);
  const inFlight = useRef(false);
  const attempt = useRef<InventoryBulkRegistrationRequest | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const feedback = useRef<HTMLDivElement>(null);
  const registrationHeading = useRef<HTMLHeadingElement>(null);
  const success = useRef<HTMLHeadingElement>(null);

  const locked = failure?.uncertain === true;
  const ownedProperty = propertyPath(property.property_id);
  const locality = knownAreas?.find(({ area_id }) => area_id === property.area_id);
  const canEdit = !busy && !locked && replacement === null;
  const completedRooms = useMemo(() => result?.rooms.map((room) => {
    const row = rows.find((item) => item.space_key.trim().toLowerCase() === room.space_key);
    const roomTerms = row?.terms ?? emptyAdvertisementDefaults;
    return { room, terms: { ...roomTerms, amenities: [...new Set([...facilities, ...roomTerms.amenities])] } };
  }), [result, rows, facilities]);

  useEffect(() => {
    if (!focusTarget) return;
    form.current?.querySelector<HTMLElement>("#" + focusTarget)?.focus();
    setFocusTarget(null);
  }, [focusTarget]);

  useEffect(() => {
    if (failure) feedback.current?.focus();
  }, [failure]);

  useEffect(() => {
    registrationHeading.current?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    if (result) success.current?.focus();
  }, [result]);

  useEffect(() => {
    if (!busy && !locked) return;
    const warnBeforeLeaving = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warnBeforeLeaving);
    return () => window.removeEventListener("beforeunload", warnBeforeLeaving);
  }, [busy, locked]);

  function newRow(fields: RoomFields, roomTerms = emptyAdvertisementDefaults, explicitReference = false): DraftRoom {
    const ids = creationRequestIds();
    return { ...fields, terms: roomTerms, rowId: ++nextRow.current, referenceEdited: explicitReference, requestId: ids.forPayload };
  }

  function declarationChanged() {
    setConfirmed(false);
    setFailure(null);
  }

  function replaceRows(fields: RoomFields[]) {
    const next = fields.map((fields) => newRow(fields, terms, !!referencePrefix.trim()));
    setRows(next);
    setReplacement(null);
    setManualEdits(false);
    setShowValidation(false);
    declarationChanged();
    setFocusTarget("bulk-review-heading");
  }

  function generate() {
    if (!canEdit) return;
    const fields = generatedRooms(prefix, quantity, start, referencePrefix);
    if (!fields) {
      setGenerateError("Enter a prefix, a quantity from 1 to 30 and a valid starting number of zero or more.");
      return;
    }
    setGenerateError("");
    if (appendGroup) {
      if (rows.length + fields.length > MAX_BULK_ROOMS) {
        setGenerateError("This group would exceed the 30-room total. Reduce its quantity or remove room declarations.");
        return;
      }
      setRows((current) => [...current, ...fields.map((field) => newRow(field, terms, !!referencePrefix.trim()))]);
      setManualEdits(true);
      setAppendGroup(false);
      declarationChanged();
      setFocusTarget("bulk-review-heading");
    } else if (manualEdits && rows.length > 0) {
      setReplacement(fields);
      setFocusTarget("bulk-keep-rows");
    } else {
      replaceRows(fields);
    }
  }

  function addRow() {
    if (!canEdit || rows.length >= MAX_BULK_ROOMS) return;
    const row = newRow({ name: "", space_key: "" });
    setRows([...rows, row]);
    setManualEdits(true);
    declarationChanged();
    setFocusTarget("bulk-name-" + row.rowId);
  }

  function editRow(rowId: number, field: RoomField, value: string) {
    if (!canEdit) return;
    setRows(rows.map((row) => {
      if (row.rowId !== rowId) return row;
      if (field === "space_key") return { ...row, space_key: value, referenceEdited: true };
      return { ...row, name: value, space_key: row.referenceEdited ? row.space_key : suggestRoomReference(value) };
    }));
    setManualEdits(true);
    declarationChanged();
  }

  function removeRow(index: number) {
    if (!canEdit) return;
    const next = rows.filter((_, position) => position !== index);
    setRows(next);
    setManualEdits(true);
    declarationChanged();
    const neighbour = next[index] ?? next[index - 1];
    setFocusTarget(neighbour ? "bulk-name-" + neighbour.rowId : "bulk-add-row");
  }

  async function submit(payload: InventoryBulkRegistrationRequest, wasUncertain: boolean) {
    if (inFlight.current) return;
    inFlight.current = true;
    attempt.current = payload;
    setBusy(true);
    setFailure(null);
    try {
      const saved = await registerMyInventoryRooms(accessToken, property.property_id, payload);
      if (!validRoomRegistration(saved, payload, property.property_id)) {
        throw new Error("Unexpected bulk registration response");
      }
      attempt.current = null;
      setResult(saved);
    } catch (error) {
      const rejected = describeBulkFailure(error, wasUncertain);
      if (!rejected.uncertain) {
        attempt.current = null;
        setConfirmed(false);
      }
      setFailure(rejected);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  function reviewAndSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canEdit || appendGroup || !confirmed || rows.length === 0 || inFlight.current || attempt.current) return;
    const invalid = validateRooms(rows);
    setShowValidation(true);
    if (invalid.length) {
      const first = invalid[0];
      const row = rows[first.indices[0]];
      setFocusTarget("bulk-" + (first.field === "space_key" ? "reference-" : "name-") + row.rowId);
      return;
    }
    const registration = rows.map((row) => {
      const profile = roomDefaultsPayload(row.terms, amenities, facilities);
      return { ...row, ...(Object.keys(profile).length > 0 && { advertisement_defaults: profile }) };
    });
    void submit(buildBulkRequest(registration), false);
  }

  function nextBatch() {
    setResult(null);
    setFacilities([]);
    setTerms(emptyAdvertisementDefaults);
    setAppendGroup(false);
    setPrefix("Room");
    setQuantity("5");
    setStart("1");
    setReferencePrefix("");
    replaceRows([]);
    setFocusTarget("bulk-prefix");
  }

  const propertyLink = (text: string) => (
    <AppLink className="inventory-link" href={ownedProperty} onNavigate={onNavigate}>{text}</AppLink>
  );

  if (preparingAds && completedRooms) {
    return (
      <>
        <header className="inventory-heading"><h1>Prepare advertisements</h1></header>
        <InventoryBulkAdvertisements {...{ accessToken, onNavigate, onSignOut, knownAmenities, knownAreas }}
          property={property} preparedRooms={completedRooms} />
      </>
    );
  }

  if (result) {
    const { created_count: added, replayed_count: existing, rooms } = result;
    const roomCount = `${rooms.length} ${rooms.length === 1 ? "room" : "rooms"}`;
    const canPrepareAds = rooms.some((room) => canSelectAdvertisementRoom(room, property.property_id));
    return (
      <section className="inventory-panel inventory-bulk bulk-receipt" aria-labelledby="bulk-saved">
        <header className="inventory-heading">
          <h1 id="bulk-saved" tabIndex={-1} ref={success} aria-describedby="bulk-saved-description">
            {added > 0
              ? `${added} ${added === 1 ? "room" : "rooms"} added to ${property.name}`
              : `${roomCount} already saved at ${property.name}`}
          </h1>
          <p id="bulk-saved-description">
            {existing > 0
              ? added > 0
                ? `${existing} ${existing === 1 ? "room was" : "rooms were"} already saved. No duplicates were added.`
                : "Your earlier registration was confirmed. No duplicates were added."
              : `Your ${added === 1 ? "room is" : "rooms are"} saved privately. This batch did not create advertisements or vacancies.`}
          </p>
        </header>
        <div className="inventory-form-actions bulk-receipt-actions">
          <AppLink className="primary-button" href={ownedProperty} onNavigate={onNavigate}>View property rooms</AppLink>
          {canPrepareAds && (
            <button type="button" className="secondary-button" onClick={() => setPreparingAds(true)}>Choose rooms to advertise</button>
          )}
          <button type="button" className="text-button" onClick={nextBatch}>Add more rooms</button>
        </div>
        {canPrepareAds && <p className="bulk-receipt-note">You can review the advertisement drafts before saving them.</p>}
        <details className="workspace-disclosure bulk-receipt-rooms">
          <summary>View {roomCount} in this batch</summary>
          <ul className="bulk-registered-rooms" aria-label="Registered rooms">
            {rooms.map((room) => (
              <li key={room.rentable_space_id}>
                <AppLink className="inventory-link" href={inventoryRoomPath(room.rentable_space_id) + "/edit"} onNavigate={onNavigate}>
                  {room.name}
                </AppLink>
              </li>
            ))}
          </ul>
        </details>
      </section>
    );
  }

  const localIssues = validateRooms(rows).filter((issue) => showValidation || issue.indices.length > 1);
  const issues = [...localIssues, ...(failure?.issues ?? [])];
  const firstServerIssue = failure?.issues.find((issue) => issue.indices.some((index) => rows[index]));
  const firstServerIndex = firstServerIssue?.indices.find((index) => rows[index]);
  const registrationForm = (
    <section className="inventory-panel inventory-bulk" aria-labelledby="bulk-property-heading">
      {!busy && !locked && propertyLink("Back to property")}
      <div className="bulk-intro">
        <h2 id="bulk-property-heading">{property.name}</h2>
        {locality && <p className="inventory-location">Public locality: {locality.name}</p>}
        {property.private_address && <p className="inventory-location">Private address shared by these rooms: {property.private_address}</p>}
        <p>Register up to 30 physical rooms together. Sharing rooms in this form are rented as whole rooms, with rent charged per room.</p>
      </div>
      {failure && (
        <div ref={feedback} tabIndex={-1} className="inventory-feedback inventory-feedback-error">
          <p role="alert">{failure.message}</p>
          {issues.filter((issue) => !issue.indices.some((index) => rows[index])).map((issue, index) => (
            <p key={index}>{issue.message}</p>
          ))}
          {locked && (
            <p>The submitted rows are locked. If you leave or reload, check the property rooms before submitting again. This page cannot recover the request after you leave.</p>
          )}
          <div className="inventory-form-actions">
            {locked && !failure.verify && !failure.signIn && (
              <button className="primary-button" type="button" onClick={() => {
                if (attempt.current) void submit(attempt.current, true);
              }}>Retry same batch</button>
            )}
            {!locked && firstServerIndex !== undefined && (
              <button className="secondary-button" type="button" onClick={() => {
                const field = firstServerIssue?.field === "space_key" ? "reference" : "name";
                setFocusTarget("bulk-" + field + "-" + rows[firstServerIndex].rowId);
              }}>Review declaration {firstServerIndex + 1}</button>
            )}
            {failure.signIn && <button className="secondary-button" type="button" onClick={onSignOut}>Sign in again</button>}
            {propertyLink("Check property rooms")}
          </div>
        </div>
      )}
      <form className="inventory-registration-form landlord-form" ref={form} noValidate onSubmit={reviewAndSubmit}>
        <fieldset disabled={busy || locked || replacement !== null} className="bulk-generator">
          <legend>{appendGroup ? "New room group" : "Generate numbered rooms"}</legend>
          <details className="workspace-disclosure">
            <summary>Additional amenities for these rooms (optional)</summary>
            <p>These amenities apply to every room in this batch. Manage shared property facilities in Edit property.</p>
            {catalogue.result.status === "loading" && <p role="status">Loading facilities…</p>}
            {catalogue.result.status === "error" && <p role="status">Facilities unavailable. <button type="button" onClick={catalogue.retry}>Retry facilities</button></p>}
            <div className="draft-amenities">{amenities.map(({ amenity_id, name }) => (
              <label key={amenity_id} className="draft-checkbox"><input type="checkbox" checked={facilities.includes(name)} onChange={(event) => {
                setFacilities((current) => event.target.checked ? [...current, name] : current.filter((value) => value !== name));
              }} />{name}</label>
            ))}</div>
          </details>
          <div className="bulk-generator-fields">
            <label>Room name prefix
              <input id="bulk-prefix" value={prefix} maxLength={130} onChange={(event) => setPrefix(event.target.value)} />
            </label>
            <label>Quantity
              <input type="number" min="1" max={MAX_BULK_ROOMS} inputMode="numeric" value={quantity} onChange={(event) => setQuantity(event.target.value)} />
            </label>
            <label>Starting number
              <input type="number" min="0" inputMode="numeric" value={start} onChange={(event) => setStart(event.target.value)} />
            </label>
            <label>Reference prefix (optional)
              <input value={referencePrefix} maxLength={46} onChange={(event) => setReferencePrefix(event.target.value)} />
            </label>
          </div>
          <fieldset className="bulk-shared-details">
            <legend>Shared room details (optional)</legend>
            <p>Enter these once for this group. They’re saved on each room for future drafts. You can change individual rooms before saving.</p>
            <button type="button" className="secondary-button" aria-expanded={showSource}
              onClick={() => setShowSource((open) => !open)}>Copy details from an existing room</button>
            {showSource && !knownAmenities && <p role="status">{catalogue.result.status === "error" ? "Amenities could not be loaded." : "Loading amenities…"} {catalogue.result.status === "error" && <button type="button" onClick={catalogue.retry}>Retry amenities</button>}</p>}
            {showSource && knownAmenities && <CopyRoomDefaults accessToken={accessToken} propertyId={property.property_id} onSelect={(room) => {
              const saved = room.advertisement_defaults;
              if (!saved) return;
              setTerms({
                room_type: saved.room_type ?? "", monthly_rent: saved.monthly_rent ?? "",
                deposit_amount: saved.deposit_amount ?? "", description: saved.description ?? "",
                amenities: amenities.filter(({ amenity_id }) => saved.amenity_ids?.includes(amenity_id)).map(({ name }) => name),
              });
              setSourceName(room.name);
              declarationChanged();
            }} />}
            {sourceName && <p role="status">Copied saved details from {sourceName}. Review them before generating rooms.</p>}
            <AdvertisementDefaultsEditor fields={terms} amenities={amenities.filter(({ name }) => !facilities.includes(name))} issues={[]} optional
              idPrefix="bulk-group-" onChange={(patch) => setTerms((current) => ({ ...current, ...patch }))} />
          </fieldset>
          <div className="inventory-form-actions">
            <button type="button" className="secondary-button" id="bulk-generate" onClick={generate}>{appendGroup ? "Add group rooms to review" : "Generate rooms"}</button>
            {appendGroup ? <button type="button" className="secondary-button" onClick={() => {
              setAppendGroup(false);
              setGenerateError("");
              setFocusTarget("bulk-review-heading");
            }}>Cancel group</button> : rows.length > 0 && <button type="button" className="secondary-button" disabled={rows.length >= MAX_BULK_ROOMS} onClick={() => {
              setAppendGroup(true);
              setPrefix("");
              setQuantity("1");
              setStart("1");
              setReferencePrefix("");
              setTerms(emptyAdvertisementDefaults);
              setSourceName("");
              setGenerateError("");
              declarationChanged();
              setFocusTarget("bulk-prefix");
            }}>Add Another Room Group</button>}
          </div>
          {generateError && <p className="bulk-field-error" role="alert">{generateError}</p>}
        </fieldset>
        {replacement && (
          <div className="inventory-feedback">
            <p role="status">Generating a new list will replace the room declarations you edited.</p>
            <div className="inventory-form-actions">
              <button type="button" className="secondary-button" id="bulk-keep-rows" onClick={() => {
                setReplacement(null);
                setFocusTarget("bulk-generate");
              }}>Keep current rooms</button>
              <button type="button" className="primary-button" onClick={() => replaceRows(replacement)}>Replace room list</button>
            </div>
          </div>
        )}
        <fieldset disabled={busy || locked || replacement !== null} className="bulk-review" aria-labelledby="bulk-review-heading">
          <div className="bulk-review-heading">
            <h3 id="bulk-review-heading" tabIndex={-1}>Review room declarations</h3>
            <span role="status">{rows.length} of {MAX_BULK_ROOMS} rooms</span>
          </div>
          <p id="bulk-reference-help">Use a unique physical reference for each room, such as <strong>garden-room</strong>. Check that each reference matches the room you intend to register.</p>
          {rows.length > 0 && (
            <ol className="bulk-room-rows" aria-labelledby="bulk-review-heading">
              {rows.map((row, index) => {
                const rowIssues = issues.filter((issue) => issue.indices.includes(index));
                const errorId = "bulk-errors-" + row.rowId;
                const number = index + 1;
                return (
                  <li key={row.rowId} className="bulk-room-row">
                    <h4>Declaration {number}</h4>
                    <label htmlFor={"bulk-name-" + row.rowId}>Room name <span className="bulk-sr-only">for declaration {number}</span>
                      <input id={"bulk-name-" + row.rowId} value={row.name} maxLength={300}
                        aria-invalid={rowIssues.some((issue) => issue.field === "name") || undefined}
                        aria-describedby={rowIssues.length ? errorId : undefined}
                        onChange={(event) => editRow(row.rowId, "name", event.target.value)} />
                    </label>
                    <label htmlFor={"bulk-reference-" + row.rowId}>Physical reference <span className="bulk-sr-only">for declaration {number}</span>
                      <input id={"bulk-reference-" + row.rowId} value={row.space_key} autoCapitalize="none" spellCheck={false} maxLength={128}
                        aria-invalid={rowIssues.some((issue) => issue.field === "space_key") || undefined}
                        aria-describedby={rowIssues.length ? errorId : "bulk-reference-help"}
                        onChange={(event) => editRow(row.rowId, "space_key", event.target.value)} />
                    </label>
                    {rowIssues.length > 0 && <ul className="bulk-field-error" id={errorId}>
                      {[...new Set(rowIssues.map((issue) => issue.message))].map((message) => <li key={message}>{message}</li>)}
                    </ul>}
                    <details className="workspace-disclosure">
                      <summary>Advertisement defaults for {row.name || `room ${number}`}</summary>
                      <AdvertisementDefaultsEditor fields={row.terms} amenities={amenities.filter(({ name }) => !facilities.includes(name))} issues={[]}
                        idPrefix={`bulk-terms-${row.rowId}-`} onChange={(patch) => {
                          setRows((current) => current.map((item) => item.rowId === row.rowId ? { ...item, terms: { ...item.terms, ...patch } } : item));
                          setManualEdits(true);
                        }} />
                    </details>
                    <button className="secondary-button bulk-remove-row" type="button" aria-label={"Remove declaration " + number} onClick={() => removeRow(index)}>Remove</button>
                  </li>
                );
              })}
            </ol>
          )}
          <button className="secondary-button bulk-add-row" type="button" id="bulk-add-row" disabled={rows.length >= MAX_BULK_ROOMS} onClick={addRow}>Add a room manually</button>
          <label className="bulk-confirmation">
            <input type="checkbox" checked={confirmed} disabled={rows.length === 0} onChange={(event) => setConfirmed(event.target.checked)} />
            <span>I confirm that each declaration represents a separate physical room.</span>
          </label>
          <div className="inventory-form-actions">
            <button className="primary-button" type="submit" disabled={!confirmed || appendGroup || rows.length === 0}>
              Register {rows.length || ""} {rows.length === 1 ? "room" : "rooms"}
            </button>
          </div>
        </fieldset>
        {busy && <p className="inventory-feedback" role="status">Registering rooms together…</p>}
      </form>
    </section>
  );

  return (
    <>
      <header className="inventory-heading">
        <h1 ref={registrationHeading} tabIndex={-1}>Add Multiple Rooms</h1>
      </header>
      {registrationForm}
    </>
  );
}

