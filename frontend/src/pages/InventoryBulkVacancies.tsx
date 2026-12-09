import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError, createMyUpcomingVacancies, getMyInventoryRooms,
  type InventoryProperty, type InventoryRoomRead, type UpcomingVacancyBatch, type UpcomingVacancyResult,
  type VacancyPreparation,
} from "../api";
import AppLink from "../components/AppLink";
import { Pagination, usePageCursor } from "./InventoryPagination";
import { focusedVacancyPath, propertyPath } from "./inventoryRoutes";
import { useInventoryQuery } from "./useInventoryQuery";
import type { Area } from "../types/listing";
import PropertyAdvertisementLocation from "./PropertyAdvertisementLocation";
import { findPropertyLocality } from "./propertyLocality";
import "./InventoryBulkAdvertisements.css";

type Props = {
  accessToken: string;
  property: InventoryProperty;
  areas?: Area[];
  onNavigate: (path: string) => void;
  onSignOut: () => void;
  onSaved?: () => void;
};

type Terms = UpcomingVacancyBatch["defaults"];
type Target = { room: InventoryRoomRead; overrides: Partial<Terms> };
const emptyTerms = { availability_date: "", monthly_rent: "" };
const fields = ["availability_date", "monthly_rent"] as const;
const limit = 10;
const labels: Record<string, string> = {
  archived_property: "The property is archived.",
  archived_room: "The room is archived.",
  provisional_room: "Confirm the room's property first.",
  incorrect_canonical_association: "Link the room to its correct advertisement first.",
  moderation_restriction: "The advertisement needs active status and approved moderation.",
  legacy_visibility_impact: "A first upcoming vacancy would hide this public advertisement.",
  active_vacancy_exists: "This room already has an active vacancy.",
  unresolved_rental_workflow: "Review the room's outstanding rental activity.",
  contradictory_rental_state: "The advertised status and recorded rental state need review.",
  reconciliation_required: "Review the room's inventory and rental records.",
  unknown_occupancy: "The occupancy records do not establish a suitable date.",
  occupancy_overlap: "The proposed date or occupancy records overlap a rental.",
  future_occupancy: "The room has a future occupancy.",
  expired_preview: "The room review has expired.",
  stale_room_version: "The room changed since review.",
  stale_rental_state: "The rental state changed since review.",
  invalid_availability_date: "Provide a valid availability date that is today or later.",
  invalid_monthly_rent: "Provide a positive monthly rent with up to two decimals.",
};

function selectable(room: InventoryRoomRead, propertyId: number) {
  const preview = room.vacancy_preparation;
  return room.property_id === propertyId && preview?.eligible === true
    && preview.listing_id !== null && preview.reviewed_rental_state !== null;
}

function describe(preview?: VacancyPreparation) {
  if (!preview) return "Room preparation details are unavailable.";
  return [
    ...preview.reasons.map((reason) => labels[reason] ?? "The room needs review."),
    preview.active_vacancy && ("Existing " + preview.active_vacancy.status
      + " vacancy from " + preview.active_vacancy.availability_date + "."),
    preview.current_occupancy === true ? "Currently occupied according to rental records."
      : preview.current_occupancy === false ? "No current occupancy in the recorded intervals."
      : "Current occupancy is unconfirmed.",
    preview.earliest_availability_date && ("Earliest supported date: " + preview.earliest_availability_date + "."),
  ].filter(Boolean).join(" ");
}

function issueMessages(error: ApiError, targets: Target[]) {
  const detail = error.detail as { issues?: { code?: string; item_indices?: number[] }[] } | null;
  if (!Array.isArray(detail?.issues)) return [];
  return detail.issues.map(({ code, item_indices }) => {
    const names = item_indices?.map((index) => targets[index]?.room.name).filter(Boolean).join(", ");
    return (names ? names + ". " : "") + (labels[code ?? ""] ?? "Review the submitted room details.");
  });
}

function validRent(value: string) {
  return /^\d{1,8}(\.\d{1,2})?$/.test(value) && Number(value) > 0;
}

function effective(target: Target, defaults: Terms): Terms {
  return {
    availability_date: target.overrides.availability_date ?? defaults.availability_date,
    monthly_rent: target.overrides.monthly_rent ?? (defaults.monthly_rent
      || target.room.advertisement_defaults?.monthly_rent || target.room.rental_state?.listing_monthly_rent || ""),
  };
}

export function validVacancyBatchResult(result: UpcomingVacancyResult, request: UpcomingVacancyBatch, propertyId: number) {
  const count = request.targets.length;
  if (!result || result.property_id !== propertyId || result.client_request_id !== request.client_request_id
    || result.requested_count !== count || !Array.isArray(result.vacancies) || result.vacancies.length !== count
    || new Set(result.vacancies.map((entry) => entry?.vacancy_id)).size !== count) return false;
  const countsMatch = result.outcome === "created" && result.created_count === count && result.replayed_count === 0
    || result.outcome === "replayed" && result.created_count === 0 && result.replayed_count === count;
  return countsMatch && result.vacancies.every((entry, index) => entry?.initial_status === "upcoming"
    && Number.isSafeInteger(entry.vacancy_id) && entry.vacancy_id > 0
    && entry.rentable_space_id === request.targets[index].rentable_space_id
    && entry.listing_id === request.targets[index].listing_id);
}

export default function InventoryBulkVacancies({ accessToken, property, areas, onNavigate, onSignOut, onSaved }: Props) {
  const { property_id: propertyId } = property;
  const [step, setStep] = useState<"select" | "terms" | "review">("select");
  const [targets, setTargets] = useState<Target[]>([]);
  const [defaults, setDefaults] = useState<Terms>(emptyTerms);
  const [confirmed, setConfirmed] = useState(false);
  const [saved, setSaved] = useState<UpcomingVacancyResult | null>(null);
  const [pending, setPending] = useState<UpcomingVacancyBatch | null>(null);
  const [busy, setBusy] = useState(false);
  const [stale, setStale] = useState(false);
  const [signedOut, setSignedOut] = useState(false);
  const [messages, setMessages] = useState<string[]>([]);
  const inFlight = useRef(false);
  const lifetime = useRef<AbortController | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const pager = usePageCursor();
  const readRooms = useCallback((signal: AbortSignal) => getMyInventoryRooms(accessToken, {
    propertyId, cursor: pager.cursor, limit, vacancyPreparation: true,
  }, signal), [accessToken, pager.cursor, propertyId]);
  const rooms = useInventoryQuery(readRooms);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => controller.abort();
  }, [accessToken, propertyId]);
  useEffect(() => { heading.current?.focus(); }, [step, saved]);

  function toggle(room: InventoryRoomRead) {
    setConfirmed(false);
    setTargets((previous) => {
      if (previous.some((value) => value.room.rentable_space_id === room.rentable_space_id)) {
        return previous.filter((value) => value.room.rentable_space_id !== room.rentable_space_id);
      }
      return previous.length < limit && selectable(room, propertyId)
        ? [...previous, { room, overrides: {} }] : previous;
    });
  }

  function openStep(next: typeof step) {
    setConfirmed(false);
    setMessages([]);
    setStep(next);
  }

  function validateTerms() {
    const problems = [];
    if (!defaults.availability_date) problems.push("Choose a shared availability date.");
    if (defaults.monthly_rent && !validRent(defaults.monthly_rent)) problems.push(labels.invalid_monthly_rent);
    for (const target of targets) {
      const preview = target.room.vacancy_preparation;
      const terms = effective(target, defaults);
      if (!selectable(target.room, propertyId)) problems.push(target.room.name + " is unavailable for preparation.");
      if (!validRent(terms.monthly_rent)) problems.push(target.room.name + ". " + labels.invalid_monthly_rent);
      if (!terms.availability_date || (preview?.earliest_availability_date && terms.availability_date < preview.earliest_availability_date)) {
        problems.push(target.room.name + " needs a date on or after " + (preview?.earliest_availability_date ?? "today") + ".");
      }
    }
    setMessages(problems);
    return problems.length === 0;
  }

  async function refreshReview() {
    const active = lifetime.current?.signal;
    if (!active || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setConfirmed(false);
    setMessages([]);
    try {
      const signal = AbortSignal.any([active, AbortSignal.timeout(20_000)]);
      const updated = await Promise.all(targets.map(async (target) => {
        const id = target.room.rentable_space_id;
        const page = await getMyInventoryRooms(accessToken, {
          propertyId, cursor: id > 1 ? id - 1 : null, limit: 1, vacancyPreparation: true,
        }, signal);
        const room = page.items.find((item) => item.rentable_space_id === id);
        return { ...target, room: room ?? { ...target.room, vacancy_preparation: undefined } };
      }));
      if (active.aborted) return;
      setTargets(updated);
      setStale(false);
      setStep("terms");
      setMessages(["Room details refreshed. Review them and confirm your choices again."]);
      rooms.retry();
    } catch (error) {
      if (active.aborted) return;
      setSignedOut(error instanceof ApiError && error.statusCode === 401);
      setMessages(["Could not refresh the selected rooms. Try again or return to the property."]);
    } finally {
      inFlight.current = false;
      if (!active.aborted) setBusy(false);
    }
  }

  async function submit(retry?: UpcomingVacancyBatch) {
    const active = lifetime.current?.signal;
    if (!active || inFlight.current) return;
    if (!retry && (!confirmed || stale || !targets.length || !validateTerms())) return;
    const requestDefaults = retry?.defaults ?? { ...defaults, monthly_rent: defaults.monthly_rent || effective(targets[0], defaults).monthly_rent };
    const payload: UpcomingVacancyBatch = retry ?? {
      client_request_id: crypto.randomUUID(), confirmed: true, defaults: requestDefaults,
      targets: targets.map((target) => {
        const { room } = target;
        const preview = room.vacancy_preparation!;
        const rent = effective(target, defaults).monthly_rent;
        const overrides = { ...target.overrides, ...(rent !== requestDefaults.monthly_rent && { monthly_rent: rent }) };
        return {
          rentable_space_id: room.rentable_space_id, listing_id: preview.listing_id!,
          expected_room_version: preview.room_version, expected_rental_state: preview.reviewed_rental_state!,
          ...(Object.keys(overrides).length ? { overrides } : {}),
        };
      }),
    };
    inFlight.current = true;
    setBusy(true);
    setPending(payload);
    setMessages([]);
    try {
      const result = await createMyUpcomingVacancies(accessToken, propertyId, payload, active);
      if (active.aborted) return;
      if (!validVacancyBatchResult(result, payload, propertyId)) throw new Error("Unrecognized vacancy creation result");
      setSaved(result);
      setPending(null);
      onSaved?.();
    } catch (error) {
      if (active.aborted) return;
      const apiError = error instanceof ApiError ? error : null;
      const needsReview = apiError?.statusCode === 409 && apiError.code === "vacancy_batch_conflict";
      const identityConflict = apiError?.statusCode === 409 && apiError.code === "request_identity_conflict";
      setSignedOut(apiError?.statusCode === 401);
      if (needsReview || identityConflict || (!retry && apiError && [401, 403, 404, 409, 422].includes(apiError.statusCode))) {
        setPending(null);
        setConfirmed(false);
        setStale(needsReview);
        const issues = issueMessages(apiError, targets);
        setMessages(identityConflict ? ["This request ID already belongs to another batch. Review and confirm to start a new request."]
          : issues.length ? issues : ["Could not prepare these vacancies. Review the property and room details."]);
      } else {
        setMessages(["The outcome is uncertain. Keep this page open and retry the same request."]);
      }
    } finally {
      inFlight.current = false;
      if (!active.aborted) setBusy(false);
    }
  }

  return (
    <div className="bulk-advertisements">
      <AppLink className="inventory-link" href={propertyPath(propertyId)} onNavigate={onNavigate}>Back to property</AppLink>
      <section className="inventory-panel draft-editor" aria-labelledby="vacancy-step-heading">
        <h2 id="vacancy-step-heading" ref={heading} tabIndex={-1}>
          {saved ? "Upcoming vacancy results" : step === "select" ? "Select rooms" : step === "terms" ? "Set availability and rent" : "Review and confirm"}
        </h2>
        <PropertyAdvertisementLocation property={property} area={findPropertyLocality(areas ?? [], property)} onNavigate={onNavigate} />
        {messages.length > 0 && <ul role="alert" className="inventory-feedback">{messages.map((message, index) => <li key={index}>{message}</li>)}</ul>}
        {signedOut && <button type="button" className="secondary-button" onClick={onSignOut}>Sign in again</button>}
        {saved ? (
          <>
            <p role="status">{saved.outcome === "replayed" ? "Recovered original results for " : "Prepared "}{saved.requested_count} {saved.requested_count === 1 ? "room" : "rooms"}.</p>
            <p>These vacancies were created as upcoming. Open each vacancy to see its current status.</p>
            <ul className="draft-room-list">
              {saved.vacancies.map((mapping) => (
                <li key={mapping.vacancy_id}>
                  <span>{targets.find(({ room }) => room.rentable_space_id === mapping.rentable_space_id)?.room.name ?? "Room " + mapping.rentable_space_id}</span>
                  <AppLink className="inventory-link" href={focusedVacancyPath(mapping.vacancy_id, propertyId)} onNavigate={onNavigate}>Manage vacancy {mapping.vacancy_id}</AppLink>
                </li>
              ))}
            </ul>
          </>
        ) : pending ? (
          busy ? <p role="status">Preparing upcoming vacancies…</p>
            : <button type="button" className="primary-button" onClick={() => void submit(pending)}>Retry same request</button>
        ) : step === "select" ? (
          <>
            <p role="status">{targets.length} of {limit} rooms selected</p>
            {rooms.result.status === "loading" && <p role="status">Loading rooms…</p>}
            {rooms.result.status === "error" && <>
              <p role="alert">Could not load room preparation details.</p>
              <button type="button" className="secondary-button" onClick={rooms.retry}>Retry rooms</button>
              {rooms.result.error instanceof ApiError && rooms.result.error.statusCode === 401 &&
                <button type="button" className="secondary-button" onClick={onSignOut}>Sign in again</button>}
            </>}
            {rooms.result.status === "success" && <>
              {rooms.result.data.items.length === 0 && <p>No rooms were found.</p>}
              <ul className="draft-room-list">
                {rooms.result.data.items.map((room) => {
                  const id = room.rentable_space_id;
                  const selected = targets.some((target) => target.room.rentable_space_id === id);
                  const usable = selectable(room, propertyId);
                  return <li key={id}>
                    <label className="draft-checkbox">
                      <input type="checkbox" checked={selected} onChange={() => toggle(room)}
                        disabled={!selected && (!usable || targets.length >= limit)}
                        aria-describedby={"vacancy-reason-" + id} />
                      {room.name}
                    </label>
                    <p id={"vacancy-reason-" + id} className="draft-context">{describe(room.vacancy_preparation)}</p>
                    {room.vacancy_preparation?.active_vacancy && (
                      <AppLink className="inventory-link" onNavigate={onNavigate}
                        href={focusedVacancyPath(room.vacancy_preparation.active_vacancy.vacancy_id, propertyId)}>
                        Manage existing vacancy for {room.name}
                      </AppLink>
                    )}
                  </li>;
                })}
              </ul>
              <Pagination label="Rooms for vacancy preparation" {...pager} nextCursor={rooms.result.data.next_cursor}
                onPrevious={pager.previous} onNext={pager.next} />
            </>}
            <button type="button" className="primary-button" disabled={!targets.length || stale} onClick={() => openStep("terms")}>Set terms</button>
          </>
        ) : step === "terms" ? (
          <>
            <div className="landlord-form draft-field-grid">
              <label>Shared availability date<input type="date" value={defaults.availability_date}
                onChange={(event) => setDefaults({ ...defaults, availability_date: event.target.value })} /></label>
              <label>Shared monthly rent (R), optional<input inputMode="decimal" value={defaults.monthly_rent}
                onChange={(event) => setDefaults({ ...defaults, monthly_rent: event.target.value })} /></label>
            </div>
            <p>Leave the shared rent blank to use each room’s saved rent, or its existing advertisement rent if no default was saved.</p>
            {targets.map((target) => {
              const { room, overrides } = target;
              const rent = effective(target, defaults).monthly_rent;
              return (
              <details key={room.rentable_space_id} className="draft-common">
                <summary>{room.name} · Room terms</summary>
                <p className="draft-context">{describe(room.vacancy_preparation)}</p>
                <div className="landlord-form draft-field-grid">
                  {fields.map((field) => (
                    <label key={field}>{field === "availability_date" ? "Availability date override" : "Monthly rent override (R)"}
                      <input type={field === "availability_date" ? "date" : "text"} inputMode={field === "monthly_rent" ? "decimal" : undefined}
                        placeholder={field === "monthly_rent" ? rent : undefined}
                        value={overrides[field] ?? ""} onChange={(event) => {
                          const value = event.target.value;
                          setTargets((current) => current.map((target) => {
                            if (target.room.rentable_space_id !== room.rentable_space_id) return target;
                            const next = { ...target.overrides };
                            if (value) next[field] = value;
                            else delete next[field];
                            return { ...target, overrides: next };
                          }));
                        }} />
                    </label>
                  ))}
                </div>
                <button type="button" className="secondary-button" onClick={() => toggle(room)}>Remove {room.name}</button>
              </details>
              );
            })}
            <div className="inventory-management">
              <button type="button" className="secondary-button" onClick={() => openStep("select")}>Back to rooms</button>
              <button type="button" className="primary-button" disabled={!targets.length}
                onClick={() => { if (validateTerms()) openStep("review"); }}>Review vacancies</button>
            </div>
          </>
        ) : (
          <>
            <ul className="draft-room-list">
              {targets.map((target) => {
                const terms = effective(target, defaults);
                return <li key={target.room.rentable_space_id}>
                  <strong>{target.room.name}</strong>
                  <span>{terms.availability_date} · R {Number(terms.monthly_rent).toFixed(2)} per month</span>
                  <p className="draft-context">{describe(target.room.vacancy_preparation)}</p>
                </li>;
              })}
            </ul>
            <p>Each vacancy will be saved as upcoming. Open it separately when it is ready to advertise.</p>
            {stale ? <button type="button" className="secondary-button" disabled={busy}
              onClick={() => void refreshReview()}>{busy ? "Refreshing rooms…" : "Refresh selected rooms"}</button> : <>
              <label className="draft-checkbox draft-confirmation">
                <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
                I confirm the proposed availability and rent for every selected room.
              </label>
              <div className="inventory-management">
                <button type="button" className="secondary-button" onClick={() => openStep("terms")}>Edit terms</button>
                <button type="button" className="primary-button" disabled={!confirmed} onClick={() => void submit()}>Prepare vacancies</button>
              </div>
            </>}
          </>
        )}
      </section>
    </div>
  );
}
