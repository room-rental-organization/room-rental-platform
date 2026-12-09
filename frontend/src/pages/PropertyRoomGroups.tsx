import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { ApiError, getAmenities, type InventoryProperty, type InventoryRoomRead } from "../api";
import AppLink from "../components/AppLink";
import type { Area } from "../types/listing";
import { AdvertisementDefaultsEditor } from "./BulkAdvertisementControls";
import { isSupportedAdvertisementAmenity } from "./advertisementDuplication";
import { emptyAdvertisementDefaults, MAX_BULK_ADVERTISEMENTS } from "./bulkAdvertisementFields";
import { MAX_BULK_ROOMS } from "./inventoryBulkRegistrationFields";
import { propertyPath } from "./inventoryRoutes";
import {
  buildGroupPlan, formatGroupMoney, groupEditorFields, saveGroupPlan, type GroupOperation, type GroupPlan,
} from "./propertyGroupPlan";
import { findPropertyLocality } from "./propertyLocality";
import {
  groupRoomCounts, groupRooms, MAX_GROUP_EDIT_ROOMS, readPropertyGroupRooms, type RoomGroup,
} from "./propertyGroupFacts";
import { useInventoryQuery } from "./useInventoryQuery";
import "./PropertyRoomGroups.css";

const emptyInputs = { quantity: "", rent: "", date: "" };
const actionLabels: Record<GroupOperation, string> = {
  add: "Add rooms", edit: "Edit group", advertise: "Prepare advertisements", availability: "Update availability",
};

function Counts({ rooms, portfolio = false }: { rooms: InventoryRoomRead[]; portfolio?: boolean }) {
  const counts = groupRoomCounts(rooms);
  const shared = [["Confirmed occupied", counts.occupied], ["Confirmed vacant", counts.vacant], ["Advertised", counts.advertised]] as const;
  const labels = portfolio
    ? [["Registered rooms", counts.total], ...shared, ["Upcoming vacancies", counts.upcoming],
      ["Current rental status unconfirmed", counts.unconfirmed]] as const
    : [["Total rooms", counts.total], ...shared] as const;
  return (
    <dl className={portfolio ? "inventory-metrics group-property-counts" : "group-room-counts"}>
      {labels.map(([label, count]) => (
        <div key={label} className={portfolio ? "inventory-metric" : undefined}>
          <dt>{label}</dt><dd>{count ?? "Unavailable"}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function PropertyRoomGroups({
  property, areas, accessToken, addRequest, refreshVersion, onNavigate, onSignOut, onChanged, onAdvanced,
}: {
  property: InventoryProperty;
  areas: Area[];
  accessToken: string;
  addRequest: number;
  refreshVersion: number;
  onNavigate: (path: string) => void;
  onSignOut: () => void;
  onChanged: (kind: GroupOperation) => void;
  onAdvanced: () => void;
}) {
  const id = property.property_id;
  const read = useCallback(
    (signal: AbortSignal) => readPropertyGroupRooms(accessToken, id, signal),
    [accessToken, id, refreshVersion],
  );
  const inventory = useInventoryQuery(read);
  const catalogue = useInventoryQuery(getAmenities);
  const loaded = inventory.result.status === "success" ? inventory.result.data : null;
  const { rooms, groups, ungrouped } = useMemo(() => {
    const rooms = loaded?.rooms ?? [];
    return { rooms, ...groupRooms(rooms) };
  }, [loaded]);
  const complete = loaded?.complete === true;
  const amenities = catalogue.result.status === "success" ? catalogue.result.data.filter(({ name }) => isSupportedAdvertisementAmenity(name)) : [];
  const area = findPropertyLocality(areas, property);

  const [operation, setOperation] = useState<{ kind: GroupOperation; group?: RoomGroup } | null>(null);
  const [inputs, setInputs] = useState(emptyInputs);
  const [fields, setFields] = useState(emptyAdvertisementDefaults);
  const [plan, setPlan] = useState<GroupPlan | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [feedback, setFeedback] = useState<{ text: string; error?: boolean; signIn?: boolean; followUp?: GroupOperation } | null>(null);
  const inFlight = useRef(false);
  const lifetime = useRef<AbortController | null>(null);
  const lastAddRequest = useRef(0);
  const formHeading = useRef<HTMLHeadingElement>(null);
  const confirmationHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => controller.abort();
  }, [accessToken, id]);

  useEffect(() => {
    if (addRequest === lastAddRequest.current) return;
    lastAddRequest.current = addRequest;
    if (plan || inFlight.current) return;
    setOperation({ kind: "add" });
    setFields(emptyAdvertisementDefaults);
    setInputs(emptyInputs);
    setFeedback(null);
  }, [addRequest, plan]);

  useEffect(() => {
    if (plan) confirmationHeading.current?.focus();
    else if (operation) formHeading.current?.focus();
  }, [operation, plan, complete]);

  useEffect(() => {
    if (!uncertain && !busy) return;
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, [uncertain, busy]);

  function begin(kind: GroupOperation, group: RoomGroup) {
    if (plan || inFlight.current) return;
    setFeedback(null);
    setInputs({ ...emptyInputs, rent: group.terms.monthly_rent });
    setFields(groupEditorFields(group, amenities));
    setOperation({ kind, group });
  }

  function report(error: unknown) {
    setFeedback({
      text: error instanceof Error ? error.message : "The request could not be completed.",
      error: true, signIn: error instanceof ApiError && error.statusCode === 401,
    });
  }

  async function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const signal = lifetime.current?.signal;
    if (!signal || !operation || plan || inFlight.current || !complete) return;
    if (operation.kind !== "availability" && !(operation.kind === "add" && operation.group) && catalogue.result.status !== "success") {
      report(new Error("Load the amenities before reviewing this change."));
      return;
    }
    setFeedback(null);
    inFlight.current = true;
    setBusy(true);
    try {
      const next = await buildGroupPlan({ ...operation, inputs, fields, property, area, rooms, catalogue: amenities, accessToken, signal });
      if (!signal.aborted) {
        setPlan(next);
        setConfirmed(false);
      }
    } catch (error) {
      if (!signal.aborted) report(error);
    } finally {
      inFlight.current = false;
      if (!signal.aborted) setBusy(false);
    }
  }

  async function save() {
    const signal = lifetime.current?.signal;
    if (!signal || !plan || !confirmed || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setFeedback(null);
    try {
      const message = await saveGroupPlan(plan, accessToken, id, AbortSignal.any([signal, AbortSignal.timeout(30_000)]));
      if (signal.aborted) return;
      setPlan(null);
      setOperation(null);
      setUncertain(false);
      setFeedback({ text: message, followUp: plan.kind });
      onChanged(plan.kind);
    } catch (error) {
      if (signal.aborted) return;
      const unknownOutcome = !(error instanceof ApiError) || error.statusCode >= 500 || error.statusCode === 408 || uncertain;
      if (unknownOutcome && plan.kind !== "edit") {
        setUncertain(true);
        setFeedback({ text: "The outcome could not be confirmed. Retry this same request to check whether it was saved.",
          error: true, signIn: error instanceof ApiError && error.statusCode === 401 });
      } else {
        setPlan(null);
        setOperation(null);
        setUncertain(false);
        setConfirmed(false);
        inventory.retry();
        report(error instanceof ApiError && error.statusCode === 401 ? error : new Error(
          unknownOutcome ? "The group edit could not be confirmed. Check the refreshed group before editing again."
            : "The request was rejected. Check the refreshed property and review eligibility before trying again.",
        ));
      }
    } finally {
      inFlight.current = false;
      if (!signal.aborted) setBusy(false);
    }
  }

  return (
    <section className="property-room-groups" aria-labelledby="accommodation-groups-heading">
      {complete && <Counts rooms={rooms} portfolio />}
      <h2 id="accommodation-groups-heading" className="inventory-section-title">Accommodation groups</h2>
      {inventory.result.status === "loading" && <p role="status">Loading accommodation groups…</p>}
      {inventory.result.status === "error" && <p role="alert">Groups could not be loaded. <button className="secondary-button" onClick={inventory.retry}>Try again</button></p>}
      {catalogue.result.status === "error" && <p role="alert">Amenities could not be loaded. <button className="secondary-button" type="button" onClick={catalogue.retry}>Retry amenities</button></p>}
      {inventory.result.status === "success" && !complete && <p role="status">This property exceeds the group workspace’s 1,000-room limit. Use Advanced management.</p>}
      {feedback && <div className="inventory-feedback" role={feedback.error ? "alert" : "status"}>
        <p>{feedback.text}</p>
        {feedback.followUp === "advertise" && <AppLink className="inventory-link" href="/landlord/rooms?status=draft" onNavigate={onNavigate}>Review advertisement drafts</AppLink>}
        {feedback.followUp === "availability" && <AppLink className="inventory-link" href="/landlord/vacancies" onNavigate={onNavigate}>Manage vacancies</AppLink>}
        {feedback.signIn && <button className="secondary-button" type="button" onClick={onSignOut}>Sign in again</button>}
      </div>}
      {operation && complete && (
        <form className="inventory-panel group-operation landlord-form" onSubmit={review} noValidate>
          <h3 ref={formHeading} tabIndex={-1}>{actionLabels[operation.kind]}{operation.group ? " · " + operation.group.name : ""}</h3>
          {plan ? (
            <>
              <h4 ref={confirmationHeading} tabIndex={-1}>{plan.summary}</h4>
              <ul>{plan.terms.map((term) => <li key={term}>{term}</li>)}</ul>
              {plan.rooms && <details><summary>Review the {plan.rooms.length} selected rooms</summary>
                <ul>{plan.rooms.map((room) => <li key={room.rentable_space_id}>{room.name}
                  {plan.kind === "availability" && room.vacancy_preparation?.current_occupancy === true
                    ? " — recorded move-out permits this opening" : ""}</li>)}</ul>
              </details>}
              <label className="draft-checkbox"><input type="checkbox" checked={confirmed} disabled={uncertain || busy}
                onChange={(event) => setConfirmed(event.target.checked)} />{plan.confirmation}</label>
              <div className="inventory-actions">
                <button className="primary-button" type="button" disabled={!confirmed || busy} onClick={() => void save()}>
                  {busy ? "Saving…" : uncertain ? "Retry same request" : "Confirm changes"}
                </button>
                {!uncertain && <button className="secondary-button" type="button" disabled={busy}
                  onClick={() => { setPlan(null); setConfirmed(false); }}>Back</button>}
              </div>
            </>
          ) : (
            <fieldset disabled={busy}>
              {operation.kind === "add" && <label>Accommodation group
                <select value={operation.group?.key ?? ""} onChange={(event) => {
                  const group = groups.find(({ key }) => key === event.target.value);
                  setOperation({ kind: "add", group });
                  setFields(group ? groupEditorFields(group, amenities) : emptyAdvertisementDefaults);
                }}>
                  <option value="">Create a new group</option>
                  {groups.map((group) => <option key={group.key} value={group.key}>{group.name} · {formatGroupMoney(group.terms.monthly_rent)}</option>)}
                </select>
              </label>}
              {operation.kind !== "edit" && <label>{operation.kind === "availability" ? "Upcoming openings to prepare" : "Number of rooms"}
                <input type="number" min="1" max={operation.kind === "add" ? MAX_BULK_ROOMS : MAX_BULK_ADVERTISEMENTS}
                  value={inputs.quantity} onChange={(event) => setInputs({ ...inputs, quantity: event.target.value })} />
              </label>}
              {(operation.kind === "edit" || (operation.kind === "add" && !operation.group)) && (
                <>
                  <AdvertisementDefaultsEditor fields={fields} amenities={amenities} issues={[]} idPrefix="property-group-"
                    hideRoomType={operation.kind === "edit"} onChange={(changes) => setFields({ ...fields, ...changes })} />
                </>
              )}
              {(operation.kind === "advertise" || operation.kind === "availability") && (
                <label>{operation.kind === "advertise" ? "Advertised date" : "Expected opening date"}
                  <input type="date" value={inputs.date} onChange={(event) => setInputs({ ...inputs, date: event.target.value })} />
                </label>
              )}
              {operation.kind === "advertise" && <>
                <label>Advertised monthly rent (R)
                  <input inputMode="decimal" value={inputs.rent} onChange={(event) => setInputs({ ...inputs, rent: event.target.value })} />
                </label>
                {area ? <p>Public locality: {area.name}</p> : <AppLink className="inventory-link"
                  href={propertyPath(id) + "/edit"} onNavigate={onNavigate}>Set the property’s public locality</AppLink>}
              </>}
              {operation.kind === "availability" && <p>Confirmed vacant now: {operation.group ? groupRoomCounts(operation.group.rooms).vacant ?? "Unavailable" : "Unavailable"}.
                The upcoming batch keeps current tenancies and open vacancies as recorded.</p>}
              <div className="inventory-actions">
                <button className="primary-button" type="submit">Review changes</button>
                <button className="secondary-button" type="button" onClick={() => setOperation(null)}>Cancel</button>
              </div>
            </fieldset>
          )}
        </form>
      )}
      {complete && (groups.length || ungrouped.length ? (
        <ul className="accommodation-group-list">
          {groups.map((group) => {
            const ids = new Set([...group.terms.amenity_ids, ...(property.facility_ids ?? [])]);
            const labels = amenities.filter(({ amenity_id }) => ids.has(amenity_id)).map(({ name }) => name);
            return <li className="inventory-panel accommodation-group" key={group.key}>
              <h3>{group.name}</h3>
              <p>{formatGroupMoney(group.terms.monthly_rent)} per month · {formatGroupMoney(group.terms.deposit_amount)} deposit</p>
              <p>{group.terms.description}</p>
              {labels.length > 0 && <p>{labels.join(", ")}</p>}
              <Counts rooms={group.rooms} />
              <div className="inventory-actions">
                <button type="button" className="secondary-button" disabled={!!plan || busy || catalogue.result.status !== "success"
                  || group.rooms.length > MAX_GROUP_EDIT_ROOMS} onClick={() => begin("edit", group)}>Edit group</button>
                <button type="button" className="secondary-button" disabled={!!plan || busy} onClick={() => begin("availability", group)}>Update availability</button>
                <button type="button" className="secondary-button" disabled={!!plan || busy} onClick={() => begin("advertise", group)}>Prepare advertisements</button>
              </div>
              {group.rooms.length > MAX_GROUP_EDIT_ROOMS && <p>Whole-group edits support up to 100 rooms.</p>}
            </li>;
          })}
          {ungrouped.length > 0 && <li className="inventory-panel accommodation-group">
            <h3>Rooms without complete defaults</h3>
            <p>Save room type, rent, deposit and description to include these rooms in accommodation groups.</p>
            <Counts rooms={ungrouped} />
            <button className="secondary-button" type="button" onClick={onAdvanced}>Open Advanced management</button>
          </li>}
        </ul>
      ) : <p>No rooms registered. Use Add rooms to create the first accommodation group.</p>)}
    </section>
  );
}
