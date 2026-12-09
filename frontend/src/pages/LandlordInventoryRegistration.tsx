import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import {
  ApiError, confirmMyInventoryRoom, createMyInventoryRoom, createMyProperty, getAmenities, getAreas, getMyInventoryRoom,
  getMyProperties, getMyProperty, resolveArea, updateMyInventoryRoom, updateMyProperty,
  type InventoryProperty, type InventoryRoom, type InventorySnapshot, type PropertyFields,
} from "../api";
import AppLink from "../components/AppLink";
import GoogleAddressSearch, { type GoogleAddressSelection } from "../components/GoogleAddressSearch";
import RoomMap from "../components/RoomMap";
import PropertyCoverPhoto from "./PropertyCoverPhoto";
import { Pagination, usePageCursor } from "./InventoryPagination";
import {
  changedPropertyFields, creationRequestIds, errorStatus, registrationError, suggestRoomReference, validRoomReference,
} from "./inventoryRegistrationFields";
import {
  PROPERTIES_PATH, bulkRoomRegistrationPath, createAdvertPath, duplicateAdvertisementPath, listingManagementPath, propertyPath, type RegistrationView,
} from "./inventoryRoutes";
import { useInventoryQuery } from "./useInventoryQuery";

type Props = {
  view: RegistrationView;
  accessToken: string;
  onNavigate: (path: string) => void;
  onSignOut: () => void;
  onPropertyCreated: () => void;
};

type Context =
  | { kind: "property-new" }
  | { kind: "property-edit"; property: InventorySnapshot<InventoryProperty> }
  | { kind: "room-new"; property: InventorySnapshot<InventoryProperty> }
  | { kind: "room-edit"; room: InventorySnapshot<InventoryRoom> }
  | { kind: "room-assign"; room: InventorySnapshot<InventoryRoom> };

type Draft = {
  name: string; area: string; address: string; reference: string;
  location?: PropertyFields["location"];
  facilityIds?: PropertyFields["facility_ids"];
};

async function readContext(view: RegistrationView, accessToken: string, signal?: AbortSignal): Promise<Context> {
  switch (view.kind) {
    case "property-new": return { kind: view.kind };
    case "property-edit": return { kind: view.kind, property: await getMyProperty(accessToken, view.propertyId, signal) };
    case "room-new": return { kind: view.kind, property: await getMyProperty(accessToken, view.propertyId, signal) };
    case "room-edit": return { kind: view.kind, room: await getMyInventoryRoom(accessToken, view.roomId, signal) };
    case "room-assign": return { kind: view.kind, room: await getMyInventoryRoom(accessToken, view.roomId, signal) };
  }
}

function draftFrom(context: Context): Draft {
  const property = context.kind === "property-edit" ? context.property.data : null;
  const room = "room" in context ? context.room.data : null;
  return {
    name: property?.name ?? room?.name ?? "",
    area: property?.area_id == null ? "" : String(property.area_id),
    address: property?.private_address ?? "",
    location: property?.location,
    facilityIds: property?.facility_ids,
    reference: room === null ? "" : suggestRoomReference(room.name),
  };
}

function propertyFields(draft: Draft): PropertyFields {
  return {
    name: draft.name.trim(),
    area_id: draft.area === "" ? null : Number(draft.area),
    private_address: draft.address.trim() || null,
    ...(draft.location === undefined ? {} : { location: draft.location }),
    ...(draft.facilityIds === undefined ? {} : { facility_ids: draft.facilityIds }),
  };
}

function destination(context: Context): string {
  if ("property" in context) return propertyPath(context.property.data.property_id);
  if ("room" in context) {
    const propertyId = context.room.data.property_id;
    return propertyId === null ? PROPERTIES_PATH + "/review" : propertyPath(propertyId);
  }
  return PROPERTIES_PATH;
}

function blocked(context: Context): string | null {
  if (("property" in context && context.property.data.archived_at !== null)
    || ("room" in context && context.room.data.archived_at !== null)) {
    return "Choose active inventory to make changes.";
  }
  if (context.kind === "room-assign" && context.room.data.membership_state !== "provisional") {
    return "This room already belongs to a property.";
  }
  return null;
}

function PropertyPicker({
  accessToken, selected, onSelect, onSignOut,
}: Pick<Props, "accessToken" | "onSignOut"> & {
  selected: InventoryProperty | null;
  onSelect: (value: InventoryProperty | null) => void;
}) {
  const pager = usePageCursor();
  const cursor = pager.cursor;
  const request = useCallback(
    (signal: AbortSignal) => getMyProperties(accessToken, { archived: false, limit: 12, cursor }, signal),
    [accessToken, cursor],
  );
  const { result, retry } = useInventoryQuery(request);
  const page = result.status === "success" ? result.data.items : [];
  const choices = page.filter((item) => item.archived_at === null && item.property_id !== selected?.property_id);
  if (selected !== null) choices.unshift(selected);
  return (
    <div className="inventory-picker">
      <label>
        Property
        <select
          value={selected?.property_id ?? ""}
          onChange={(event) => onSelect(choices.find((item) => String(item.property_id) === event.target.value) ?? null)}
          required
        >
          <option value="">Select an active property</option>
          {choices.map((item) => (
            <option key={item.property_id} value={item.property_id}>
              {item.name}{item.private_address ? " · " + item.private_address : ""}
            </option>
          ))}
        </select>
      </label>
      {result.status === "loading" && <p role="status">Loading properties…</p>}
      {result.status === "success" && page.length === 0 && <p>No active properties on this page.</p>}
      {result.status === "error" && (
        <div className="inventory-feedback inventory-feedback-error">
          <p role="alert">{registrationError(result.error, false)}</p>
          {errorStatus(result.error) === 401 ? (
            <button type="button" className="secondary-button" onClick={onSignOut}>Sign in again</button>
          ) : (
            <button type="button" className="secondary-button" onClick={retry}>Reload properties</button>
          )}
        </div>
      )}
      <Pagination page={pager.page} hasPaged={pager.hasPaged}
        nextCursor={result.status === "success" ? result.data.next_cursor : null}
        onPrevious={pager.previous} onNext={pager.next} label="Active property pages" />
    </div>
  );
}

function RegistrationForm({
  initial, view, accessToken, onNavigate, onSignOut, onPropertyCreated,
}: Props & { initial: Context }) {
  const [context, setContext] = useState(initial);
  const [draft, setDraft] = useState(() => draftFrom(initial));
  const [referenceEdited, setReferenceEdited] = useState(false);
  const [target, setTarget] = useState<InventoryProperty | null>(null);
  const [step, setStep] = useState<"details" | "review">("details");
  const [confirmed, setConfirmed] = useState(false);
  const [saved, setSaved] = useState<InventoryProperty | InventoryRoom | null>(null);
  const [pending, setPending] = useState(false);
  const [needsLatest, setNeedsLatest] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [failure, setFailure] = useState<{ text: string; status: number | null; canSaveBasic?: boolean } | null>(null);
  const working = useRef(false);
  const [requestIds] = useState(creationRequestIds);
  const stepHeading = useRef<HTMLHeadingElement>(null);
  const similar = view.kind === "room-new" && view.similar;
  const propertyForm = context.kind === "property-new" || context.kind === "property-edit";
  const usesReference = context.kind === "room-new" || context.kind === "room-assign";
  const versioned = context.kind === "property-edit" || "room" in context;
  const [areaSearch, setAreaSearch] = useState("");
  const [typedLocality, setTypedLocality] = useState(false);
  const [areaQuery, setAreaQuery] = useState("");
  const [areaLabel, setAreaLabel] = useState("");
  const [manualAddress, setManualAddress] = useState(false);
  const [addressSearch, setAddressSearch] = useState("");
  const [googleLocation, setGoogleLocation] = useState<GoogleAddressSelection | null>(null);
  const [confirmedStreetAddress, setConfirmedStreetAddress] = useState(false);
  const addressToSave = googleLocation && confirmedStreetAddress ? googleLocation.address : draft.address;
  const reviewedDraft: Draft = {
    ...draft, address: addressToSave,
    location: googleLocation && confirmedStreetAddress
      ? { source: "google_street_selection", google_place_id: googleLocation.placeId }
      : draft.location,
  };
  const [editFacilities, setEditFacilities] = useState(false);
  const readFacilities = useCallback((signal: AbortSignal) =>
    editFacilities ? getAmenities(signal) : Promise.resolve([]), [editFacilities]);
  const facilityCatalogue = useInventoryQuery(readFacilities);
  const propertyAttempt = useRef<(PropertyFields & { client_request_id: string }) | null>(null);
  const [propertyUncertain, setPropertyUncertain] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setAreaQuery(areaSearch.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [areaSearch]);
  const isLoadingAreas = useCallback(
    (signal: AbortSignal) => propertyForm && areaQuery.length >= 2 ? getAreas(areaQuery, signal) : Promise.resolve([]),
    [propertyForm, areaQuery],
  );
  const areas = useInventoryQuery(isLoadingAreas);
  const areaItems = areas.result.status === "success" ? areas.result.data : [];
  const suggestedLocality = googleLocation?.suburb || googleLocation?.city;
  const awaitingLocality = !!suggestedLocality && areaSearch === suggestedLocality
    && (areaQuery !== suggestedLocality || areas.result.status === "loading");
  useEffect(() => {
    if (!suggestedLocality || suggestedLocality !== areaQuery || suggestedLocality !== areaSearch
      || areas.result.status !== "success") return;
    const matches = areas.result.data.filter(({ name }) => name.toLocaleLowerCase("en-ZA") === suggestedLocality.toLocaleLowerCase("en-ZA"));
    if (matches.length === 1) {
      const area = matches[0];
      setDraft((current) => ({ ...current, area: String(area.area_id) }));
      setAreaLabel(area.name);
    }
  }, [areaQuery, areaSearch, areas.result, suggestedLocality]);

  useEffect(() => {
    stepHeading.current?.focus();
  }, [step, saved]);

  useEffect(() => {
    if (!propertyUncertain && !(pending && context.kind === "property-new")) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [context.kind, pending, propertyUncertain]);

  function reportError(error: unknown) {
    const status = errorStatus(error);
    setFailure({ text: registrationError(error, usesReference), status });
    if (status === 412 || status === 428) {
      setNeedsLatest(true);
      setConfirmed(false);
    }
  }

  async function chooseTypedLocality() {
    const name = areaSearch.trim();
    if (!typedLocality || name.length < 2 || working.current) return;
    working.current = true;
    setPending(true);
    setFailure(null);
    try {
      const area = await resolveArea(accessToken, name);
      setDraft((current) => ({ ...current, area: String(area.area_id) }));
      setAreaLabel(area.name);
      setAreaSearch("");
      setTypedLocality(false);
    } catch (error) {
      reportError(error);
    } finally {
      working.current = false;
      setPending(false);
    }
  }

  function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (googleLocation && !confirmedStreetAddress) return;
    const name = draft.name.trim();
    const reference = draft.reference.trim().toLowerCase();
    if (context.kind !== "room-assign" && (!name || /[\x00]/.test(name + addressToSave))) {
      setFailure({ text: "Enter a valid name and remove unsupported characters.", status: null });
      return;
    }
    if (usesReference && !validRoomReference(reference)) {
      setFailure({ text: "Use letters a–z, numbers and single hyphens for the room reference.", status: null });
      return;
    }
    if (context.kind === "room-assign" && target === null) {
      setFailure({ text: "Select the property this room belongs to.", status: null });
      return;
    }
    if ((context.kind === "property-edit" && Object.keys(changedPropertyFields(context.property.data, propertyFields(reviewedDraft))).length === 0)
      || (context.kind === "room-edit" && name === context.room.data.name)) {
      setFailure({ text: "Change at least one detail before reviewing.", status: null });
      return;
    }
    if (context.kind === "property-new") {
      if (!awaitingLocality) void save(event);
      return;
    }
    setDraft({ ...reviewedDraft, name, reference });
    setFailure(null);
    setConfirmed(false);
    setStep("review");
  }

  async function save(event?: FormEvent<HTMLFormElement>, basicOnly = false) {
    event?.preventDefault();
    if (working.current || needsLatest || (usesReference && !confirmed)) return;
    working.current = true;
    setPending(true);
    setFailure(null);
    const key = { space_key: draft.reference, confirmed: true as const };
    try {
      switch (context.kind) {
        case "property-new": {
          const reviewed = propertyFields(reviewedDraft);
          if (basicOnly && (!reviewed.name || (googleLocation && !confirmedStreetAddress))) {
            setFailure({ text: "Review the property name and confirm the street address before saving.", status: null });
            return;
          }
          const fields = basicOnly
            ? { name: reviewed.name, area_id: reviewed.area_id, private_address: reviewed.private_address }
            : reviewed;
          const payload = propertyAttempt.current ?? { ...fields, client_request_id: requestIds.forPayload(fields) };
          propertyAttempt.current = payload;
          const response = await createMyProperty(accessToken, payload);
          if (!Number.isSafeInteger(response?.data?.property_id) || response.data.property_id < 1) throw new Error("Unexpected property response");
          propertyAttempt.current = null;
          setPropertyUncertain(false);
          onPropertyCreated();
          setSaved(response.data);
          break;
        }
        case "property-edit": {
          const fields = changedPropertyFields(context.property.data, propertyFields(draft));
          setSaved((await updateMyProperty(accessToken, context.property, fields)).data);
          break;
        }
        case "room-new": {
          const fields = { name: draft.name, ...key };
          const response = await createMyInventoryRoom(accessToken, context.property.data.property_id, {
            ...fields, client_request_id: requestIds.forPayload(fields),
          });
          setSaved(response.data);
          break;
        }
        case "room-edit":
          setSaved((await updateMyInventoryRoom(accessToken, context.room, { name: draft.name })).data);
          break;
        case "room-assign":
          if (target !== null) {
            setSaved((await confirmMyInventoryRoom(accessToken, context.room, { property_id: target.property_id, ...key })).data);
          }
          break;
      }
    } catch (error: unknown) {
      if (context.kind === "property-new" && propertyAttempt.current !== null) {
        const status = errorStatus(error);
        if (error instanceof ApiError && error.code === "property_registration_schema_outdated") {
          propertyAttempt.current = null;
          setPropertyUncertain(false);
          setFailure({
            text: "The property was not saved. This database cannot save the selected map details or facilities yet. You can save the name, private street address and locality now.",
            status, canSaveBasic: true,
          });
          return;
        }
        if (propertyUncertain || status === null || status >= 500 || status === 408) {
          setPropertyUncertain(true);
          setFailure({ text: "We could not confirm whether the property was saved. Retry the same request or check My Properties before registering it again.", status });
          return;
        }
        propertyAttempt.current = null;
      }
      reportError(error);
    } finally {
      working.current = false;
      setPending(false);
    }
  }

  async function loadLatest() {
    if (working.current) return;
    working.current = true;
    setPending(true);
    setFailure(null);
    try {
      const latest = await readContext(view, accessToken);
      const reason = blocked(latest);
      setContext(latest);
      if (reason !== null) {
        setFailure({ text: reason, status: 409 });
        setNeedsLatest(true);
        return;
      }
      if (context.kind === "property-edit" && latest.kind === "property-edit") {
        setGoogleLocation(null);
        setConfirmedStreetAddress(false);
        setAddressSearch("");
        setAreaSearch("");
        setAreaLabel("");
        const changes = changedPropertyFields(context.property.data, propertyFields(draft));
        const nextDraft = draftFrom(latest);
        setDraft({
          ...nextDraft,
          name: changes.name ?? nextDraft.name,
          area: changes.area_id === undefined ? nextDraft.area : changes.area_id === null ? "" : String(changes.area_id),
          address: changes.private_address === undefined ? nextDraft.address : changes.private_address ?? "",
          location: changes.location === undefined ? nextDraft.location : changes.location,
          facilityIds: changes.facility_ids === undefined ? nextDraft.facilityIds : changes.facility_ids,
        });
      }
      setNeedsLatest(false);
      setConfirmed(false);
      setMessage("Latest version loaded. Review your entries again before saving.");
      setStep("details");
    } catch (error: unknown) {
      reportError(error);
    } finally {
      working.current = false;
      setPending(false);
    }
  }

  const exit = destination(context);
  if (saved !== null) {
    const room = "rentable_space_id" in saved ? saved : null;
    const propertyId = saved.property_id;
    return (
      <section className="inventory-panel inventory-registration">
        <h2 ref={stepHeading} tabIndex={-1}>
          {context.kind === "property-new" ? "Property registered" : context.kind === "room-new" ? "Room registered"
            : context.kind === "room-assign" ? "Property confirmed" : "Changes saved"}
        </h2>
        <p role="status">{saved.name} was saved.</p>
        {context.kind === "property-new" && !("rentable_space_id" in saved) && (
          <PropertyCoverPhoto key={accessToken + ":" + saved.property_id} accessToken={accessToken} property={saved} />
        )}
        {context.kind === "room-new" && <p>You can create an advertisement now or keep this room in your inventory.</p>}
        <div className="inventory-form-actions">
          {context.kind === "property-new" && propertyId !== null && (
            <AppLink className="primary-button" href={bulkRoomRegistrationPath(propertyId)} onNavigate={onNavigate}>
              Add rooms
            </AppLink>
          )}
          {context.kind === "room-new" && room !== null && (
            <>
              <AppLink className="primary-button" onNavigate={onNavigate}
                href={room.listing_id === null ? createAdvertPath(room.rentable_space_id) : listingManagementPath(room.listing_id)}>
                {room.listing_id === null ? "Create advertisement" : "Open linked listing"}
              </AppLink>
              {similar && room.listing_id === null && (
                <AppLink className="inventory-link" href={duplicateAdvertisementPath(room.rentable_space_id)} onNavigate={onNavigate}>
                  Duplicate Advertisement Details
                </AppLink>
              )}
              <button type="button" className="secondary-button" onClick={() => {
                requestIds.clear();
                setDraft(draftFrom(initial));
                setReferenceEdited(false);
                setConfirmed(false);
                setMessage(null);
                setStep("details");
                setSaved(null);
              }}>Add another room</button>
            </>
          )}
          <AppLink className="inventory-link" href={context.kind === "property-new" ? PROPERTIES_PATH
            : propertyId === null ? exit : propertyPath(propertyId)} onNavigate={onNavigate}>
            {context.kind === "property-new" ? "Back to My Properties" : propertyId === null ? "Back to rooms needing review" : "Back to property"}
          </AppLink>
        </div>
      </section>
    );
  }

  const place = context.kind === "room-assign" ? target?.name : "property" in context ? context.property.data.name : undefined;
  const saveLabel = context.kind === "property-new" ? "Save property" : context.kind === "room-new" ? "Save room"
    : context.kind === "room-assign" ? "Confirm property" : "Save changes";
  return (
    <section className="inventory-panel inventory-registration">
      <h2 ref={stepHeading} tabIndex={-1}>{step === "details" ? "Enter details" : "Review details"}</h2>
      {context.kind === "room-new" && <p>Register one independent room at <strong>{place}</strong>.
        {context.property.data.private_address && <> The room uses the property’s private address, <strong>{context.property.data.private_address}</strong>.</>}
      </p>}
      {similar && <p>Enter a new physical room name and reference. You can prepare its advertisement after registration.</p>}
      {context.kind === "room-assign" && <p>Choose where <strong>{draft.name}</strong> belongs. Its existing listing and history stay linked.</p>}
      {message !== null && <p className="inventory-feedback" role="status">{message}</p>}
      {failure !== null && (
        <div className="inventory-feedback inventory-feedback-error">
          <p role="alert">{failure.text}</p>
          {failure.canSaveBasic && <button className="secondary-button" type="button" disabled={pending} onClick={() => void save(undefined, true)}>Save basic property</button>}
          {failure.status === 401 && <button type="button" className="secondary-button" onClick={onSignOut}>Sign in again</button>}
          {propertyUncertain && failure.status !== 401 && <button className="primary-button" type="button" disabled={pending} onClick={() => void save()}>Retry same property</button>}
          {versioned && (needsLatest || failure.status === 409) && (
            <button type="button" className="secondary-button" onClick={() => void loadLatest()} disabled={pending}>
              Load latest saved version
            </button>
          )}
        </div>
      )}
      <form className="landlord-form inventory-registration-form" onSubmit={step === "details" ? review : save}>
        <fieldset disabled={pending || propertyUncertain}>
          {step === "details" ? (
            <>
              {context.kind !== "room-assign" && (
                <label>
                  {propertyForm ? "Property name" : context.kind === "room-edit" ? "Room name" : "Room name or number"}
                  <input required maxLength={150} value={draft.name} onChange={(event) => {
                    const name = event.target.value;
                    setDraft((current) => ({ ...current, name, reference: usesReference && !referenceEdited ? suggestRoomReference(name) : current.reference }));
                  }} />
                </label>
              )}
              {propertyForm && (
                <>
                  <section className="property-address" aria-label="Property location">
                    {!manualAddress && (
                      <>
                        <GoogleAddressSearch value={addressSearch} includeAddressComponents onChange={setAddressSearch} onResultSelected={(result) => {
                          setGoogleLocation(result);
                          setConfirmedStreetAddress(false);
                          setAreaLabel("");
                          setDraft((current) => ({ ...current, area: "" }));
                          setTypedLocality(false);
                          setAreaSearch(result.suburb || result.city || "");
                        }} />
                        {googleLocation ? (
                          <>
                            <p><strong>{googleLocation.address}</strong></p>
                            <p>{[googleLocation.suburb, googleLocation.city, googleLocation.postalCode].filter(Boolean).join(" · ")}</p>
                            <RoomMap point={googleLocation} label="Private property location preview" />
                            <label className="inventory-confirmation">
                              <input type="checkbox" required checked={confirmedStreetAddress} onChange={(event) => setConfirmedStreetAddress(event.target.checked)} />
                              I confirm this is the property’s exact street address and I could provide it without Maps.
                            </label>
                          </>
                        ) : draft.address && <p>Saved private address: <strong>{draft.address}</strong></p>}
                        <button className="secondary-button" type="button" onClick={() => {
                          if (googleLocation && confirmedStreetAddress) setDraft((current) => ({ ...current, address: googleLocation.address }));
                          setGoogleLocation(null);
                          setConfirmedStreetAddress(false);
                          setAreaSearch("");
                          setManualAddress(true);
                        }}>Enter address manually</button>
                      </>
                    )}
                    {manualAddress && (
                      <>
                        <label>Private property address (optional)
                          <input autoComplete="street-address" maxLength={255} value={draft.address} onChange={(event) => {
                            setDraft((current) => ({ ...current, address: event.target.value, location: { source: "manual" } }));
                          }} />
                        </label>
                        <button className="secondary-button" type="button" onClick={() => setManualAddress(false)}>Use map search</button>
                      </>
                    )}
                    <details onToggle={(event) => { if (event.currentTarget.open) setEditFacilities(true); }}>
                      <summary>Property facilities (optional)</summary>
                      {facilityCatalogue.result.status === "loading" && <p role="status">Loading facilities…</p>}
                      {facilityCatalogue.result.status === "error" && <button type="button" onClick={facilityCatalogue.retry}>Retry loading facilities</button>}
                      {facilityCatalogue.result.status === "success" && facilityCatalogue.result.data.map((facility) => (
                        <label className="inventory-confirmation" key={facility.amenity_id}>
                          <input type="checkbox" checked={draft.facilityIds?.includes(facility.amenity_id) ?? false}
                            onChange={(event) => {
                              const checked = event.target.checked;
                              setDraft((current) => {
                                const ids = new Set(current.facilityIds ?? []);
                                if (checked) ids.add(facility.amenity_id);
                                else ids.delete(facility.amenity_id);
                                return { ...current, facilityIds: [...ids].sort((a, b) => a - b) };
                              });
                            }} />
                          {facility.name}
                        </label>
                      ))}
                    </details>
                    <p className="landlord-form-hint">Your street address stays private. Ads can reuse the registered locality. The map pin and Google address components are only used for this preview.</p>
                    <div>
                        <label htmlFor="property-area-search">Locality (optional)</label>
                        <input id="property-area-search" type="search" maxLength={150} value={areaSearch}
                          onChange={(event) => {
                            setTypedLocality(true);
                            setAreaSearch(event.target.value);
                          }} aria-describedby="property-area-selection" placeholder="Search by suburb or city" />
                        {areaSearch.trim().length >= 2 && areaSearch.trim() === areaQuery && (
                          <>
                            {areas.result.status === "loading" && <p role="status">Looking up locality…</p>}
                            {areas.result.status === "error" && (
                              <p role="status">Localities are unavailable. <button type="button" onClick={areas.retry}>Try again</button></p>
                            )}
                            {areas.result.status === "success" && areaItems.length === 0 &&
                              <p>No matching locality. Enter the suburb or city you want renters to see.</p>}
                            <div className="workspace-area-options" aria-label="Matching areas">
                              {areaItems.map((area) => (
                                <button key={area.area_id} className="secondary-button" type="button" onClick={() => {
                                  setDraft((current) => ({ ...current, area: String(area.area_id) }));
                                  setAreaLabel(area.name);
                                  setAreaSearch("");
                                  setTypedLocality(false);
                                  document.getElementById("property-area-search")?.focus();
                                }}>{area.name}</button>
                              ))}
                            </div>
                            {typedLocality && areas.result.status === "success"
                              && !areaItems.some(({ name }) => name.toLocaleLowerCase("en-ZA") === areaQuery.toLocaleLowerCase("en-ZA")) && (
                                <button className="secondary-button" type="button" onClick={() => void chooseTypedLocality()}>
                                  Use {areaQuery} as public locality
                                </button>
                            )}
                          </>
                        )}
                    </div>
                    <p id="property-area-selection" role="status">
                      {draft.area ? "Public locality: " + (areaLabel || "Previously selected area") : "No public locality selected"}
                    </p>
                    {draft.area && <button type="button" className="secondary-button" onClick={() => {
                      setDraft((current) => ({ ...current, area: "" }));
                      setAreaLabel("");
                    }}>Clear locality</button>}
                  </section>
                </>
              )}
              {context.kind === "room-assign" && (
                <PropertyPicker accessToken={accessToken} onSignOut={onSignOut} selected={target} onSelect={setTarget} />
              )}
              {usesReference && (
                <label>Room reference
                  <input required maxLength={64} autoCapitalize="none" autoCorrect="off" spellCheck={false} value={draft.reference}
                    onChange={(event) => { setReferenceEdited(true); setDraft({ ...draft, reference: event.target.value }); }} />
                  <small>Use a unique label for the physical room, such as garden-room or room-2. You can change the suggestion before saving.</small>
                </label>
              )}
            </>
          ) : (
            <>
              <dl className="inventory-form-review">
                <div><dt>{propertyForm ? "Property name" : "Room name"}</dt><dd>{draft.name}</dd></div>
                {propertyForm && <>
                  <div><dt>Area</dt><dd>{areaLabel || (draft.area ? "Previously selected area" : "None")}</dd></div>
                  <div><dt>Private address</dt><dd>{draft.address.trim() || "None"}</dd></div>
                </>}
                {usesReference && <>
                  <div><dt>Property</dt><dd>{place}</dd></div>
                  <div><dt>Room reference</dt><dd>{draft.reference}</dd></div>
                </>}
              </dl>
              {usesReference && (
                <label className="inventory-confirmation">
                  <input type="checkbox" checked={confirmed} required onChange={(event) => setConfirmed(event.target.checked)} />
                  I confirm this reference identifies this physical room at the selected property.
                </label>
              )}
            </>
          )}
          <div className="inventory-form-actions">
            <button className="primary-button" type="submit" disabled={needsLatest || awaitingLocality || (step === "details" && googleLocation !== null && !confirmedStreetAddress)
                || (step === "review" && usesReference && !confirmed)}>
              {pending ? "Please wait…" : step === "details" && context.kind !== "property-new" ? "Review details" : saveLabel}
            </button>
            {step === "review" && (
              <button type="button" className="secondary-button" onClick={() => setStep("details")}>Change details</button>
            )}
            {!pending && <AppLink className="inventory-link" href={exit} onNavigate={onNavigate}>Cancel</AppLink>}
          </div>
        </fieldset>
      </form>
    </section>
  );
}

export default function LandlordInventoryRegistration(props: Props) {
  const [view] = useState(props.view);
  const request = useCallback((signal: AbortSignal) => readContext(view, props.accessToken, signal), [props.accessToken, view]);
  const { result, retry } = useInventoryQuery(request);
  if (result.status === "loading") return <p className="inventory-feedback" role="status">Loading registration details…</p>;
  if (result.status === "error") {
    const status = errorStatus(result.error);
    return (
      <div className="inventory-feedback inventory-feedback-error">
        <p role="alert">{registrationError(result.error, false)}</p>
        {status === 401 ? <button type="button" className="secondary-button" onClick={props.onSignOut}>Sign in again</button>
          : status !== 403 && status !== 404 && <button type="button" className="secondary-button" onClick={retry}>Try again</button>}
      </div>
    );
  }
  const reason = blocked(result.data);
  if (reason !== null) {
    return (
      <div className="inventory-feedback inventory-feedback-error">
        <p role="alert">{reason}</p>
        <AppLink className="inventory-link" href={destination(result.data)} onNavigate={props.onNavigate}>Back to inventory</AppLink>
      </div>
    );
  }
  return <RegistrationForm {...props} initial={result.data} />;
}

