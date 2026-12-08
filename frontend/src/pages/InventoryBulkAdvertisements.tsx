import { useCallback, useEffect, useRef, useState } from "react";

import { getAmenities, getAreas, getMyInventoryRoom, getMyInventoryRooms, getMyProperty, type InventoryRoom } from "../api";
import AppLink from "../components/AppLink";
import type { Amenity, Area } from "../types/listing";
import { AdvertisementReadFeedback } from "./AdvertisementTargetPicker";
import { AdvertisementAreaSelect, AdvertisementDefaultsEditor, advertisementValue, RoomAdvertisementEditor } from "./BulkAdvertisementControls";
import { Pagination, usePageCursor } from "./InventoryPagination";
import { isSupportedAdvertisementAmenity, readAdvertisementSources } from "./advertisementDuplication";
import {
  addAdvertisementTarget, applyCommonRoomDetails, BULK_ADVERTISEMENT_ROOM_PAGE_SIZE, canSelectAdvertisementRoom,
  emptyAdvertisementDefaults, MAX_BULK_ADVERTISEMENTS, prepareAdvertisementRequest, sharedAdvertisementFields,
  validateAdvertisementFields, validateAdvertisementTarget,
  type AdvertisementTarget, type PreparationIssue, type SharedAdvertisementFields,
} from "./bulkAdvertisementFields";
import { draftListingPath, listingManagementPath, propertyPath } from "./inventoryRoutes";
import { registrationError } from "./inventoryRegistrationFields";
import { useBulkAdvertisementSave } from "./useBulkAdvertisementSave";
import { useInventoryQuery } from "./useInventoryQuery";
import "./InventoryBulkAdvertisements.css";

type Props = {
  accessToken: string;
  propertyId: number;
  propertyName: string;
  propertyAreaId?: number | null;
  preparedRooms?: { room: InventoryRoom; terms: SharedAdvertisementFields }[];
  knownAmenities?: Amenity[];
  knownAreas?: Area[];
  onNavigate: (path: string) => void;
  onSignOut: () => void;
};

type RoomCheck =
  | { status: "review" | "loading" }
  | { status: "ready" | "ineligible"; room: InventoryRoom }
  | { status: "error"; error: unknown };

const steps = ["Select rooms", "Shared details", "Customise rooms", "Review and confirm"] as const;
const sharedKeys = Object.keys(sharedAdvertisementFields) as (keyof typeof sharedAdvertisementFields)[];

export default function InventoryBulkAdvertisements({ accessToken, propertyId, propertyName, propertyAreaId, preparedRooms, knownAmenities, knownAreas, onNavigate, onSignOut }: Props) {
  const [step, setStep] = useState(0);
  const [targets, setTargets] = useState<AdvertisementTarget[]>([]);
  const [defaults, setDefaults] = useState(emptyAdvertisementDefaults);
  const [sourceEnabled, setSourceEnabled] = useState(false);
  const [sourceId, setSourceId] = useState<number | null>(null);
  const [appliedSource, setAppliedSource] = useState<string | null>(null);
  const [openRoom, setOpenRoom] = useState<number | null>(null);
  const [localIssues, setLocalIssues] = useState<PreparationIssue[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const [checks, setChecks] = useState<Record<number, RoomCheck>>({});
  const [checkPropertyArchived, setCheckPropertyArchived] = useState(false);
  const [common, setCommon] = useState({ area_id: null as number | null, address: "", date_available: "" });
  const [commonApplied, setCommonApplied] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const failurePanel = useRef<HTMLDivElement>(null);
  const checksLifetime = useRef<AbortController | null>(null);
  const pendingChecks = useRef(new Set<number>());
  const pager = usePageCursor();
  const save = useBulkAdvertisementSave(accessToken, propertyId, (failure) => {
    setConfirmed(false);
    if (failure.propertyArchived) setCheckPropertyArchived(true);
    setChecks((previous) => {
      const next = { ...previous };
      for (const issue of failure.issues) {
        if (issue.refresh && issue.roomId !== undefined) next[issue.roomId] = { status: "review" };
      }
      return next;
    });
  });

  const readRooms = useCallback((signal: AbortSignal) => preparedRooms ? Promise.resolve(null) : getMyInventoryRooms(accessToken, {
    propertyId, cursor: pager.cursor, limit: BULK_ADVERTISEMENT_ROOM_PAGE_SIZE, archived: false, provisional: false,
  }, signal), [accessToken, propertyId, pager.cursor, preparedRooms]);
  const rooms = useInventoryQuery(readRooms);
  const roomPage = rooms.result.status === "success" ? rooms.result.data : null;
  const eligible = (preparedRooms?.map(({ room }) => room) ?? roomPage?.items ?? [])
    .filter((room) => canSelectAdvertisementRoom(room, propertyId));
  const readChoices = useCallback((signal: AbortSignal) => Promise.all([
    knownAreas ?? getAreas(undefined, signal), knownAmenities ?? getAmenities(signal),
  ]), [knownAmenities, knownAreas]);
  const choices = useInventoryQuery(readChoices);
  const readSources = useCallback((signal: AbortSignal) => sourceEnabled
    ? readAdvertisementSources(accessToken, signal) : Promise.resolve([]), [accessToken, sourceEnabled]);
  const sources = useInventoryQuery(readSources);
  const sourceOptions = sources.result.status === "success" ? sources.result.data : [];
  const selectedSource = sourceOptions.find((source) => source.id === sourceId);
  const [areas, catalogue] = choices.result.status === "success" ? choices.result.data : [[], []];
  const amenities = catalogue.filter((amenity) => isSupportedAdvertisementAmenity(amenity.name));
  const areaIds = new Set(areas.map((area) => area.area_id));
  const locality = areas.find((area) => area.area_id === propertyAreaId);
  const issues = [...localIssues, ...(save.failure?.issues ?? [])];
  const hasRoomChecks = targets.some(({ room }) => checks[room.rentable_space_id]);
  const firstIssueRoom = targets.find(({ room }) => issues.some((issue) => issue.roomId === room.rentable_space_id));
  const backPath = propertyPath(propertyId);

  useEffect(() => {
    const controller = new AbortController();
    checksLifetime.current = controller;
    return () => controller.abort();
  }, [accessToken, propertyId]);

  useEffect(() => { heading.current?.focus(); }, [step, save.saved]);
  useEffect(() => { if (save.failure) failurePanel.current?.focus(); }, [save.failure]);
  useEffect(() => {
    if (localIssues.length) {
      heading.current?.closest(".bulk-advertisements")?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
    }
  }, [localIssues]);

  function changed() {
    setConfirmed(false);
    setLocalIssues([]);
    save.clearResolvedFailure();
  }

  function removeTarget(roomId: number) {
    if (save.locked) return;
    setTargets((previous) => previous.filter(({ room }) => room.rentable_space_id !== roomId));
    setChecks((previous) => {
      const next = { ...previous };
      delete next[roomId];
      return next;
    });
    if (openRoom === roomId) setOpenRoom(null);
    changed();
  }

  function selectRoom(room: InventoryRoom) {
    setTargets((current) => {
      const added = addAdvertisementTarget(current, room, propertyId);
      if (added === current) return current;
      const terms = preparedRooms?.find((entry) => entry.room.rentable_space_id === room.rentable_space_id)?.terms;
      const target = added[added.length - 1];
      return [...current, { ...target, details: { ...target.details, title: room.name }, overrides: terms ?? {} }];
    });
    changed();
  }

  function reviewSelection() {
    if (locality) {
      setTargets((current) => current.map((target) => target.details.area_id === null && !target.details.address
        ? applyCommonRoomDetails(target, { area_id: locality.area_id, address: locality.name }) : target));
    }
    if (preparedRooms && targets.length === 1) setOpenRoom(targets[0].room.rentable_space_id);
    openStep(preparedRooms ? 2 : 1);
  }

  function updateTarget(next: AdvertisementTarget) {
    if (save.locked) return;
    setTargets((previous) => previous.map((target) => target.room.rentable_space_id === next.room.rentable_space_id ? next : target));
    changed();
  }

  async function reloadRoom(roomId: number) {
    const active = checksLifetime.current?.signal;
    if (save.locked || !active || pendingChecks.current.has(roomId)) return;
    pendingChecks.current.add(roomId);
    setChecks((previous) => ({ ...previous, [roomId]: { status: "loading" } }));
    try {
      const signal = AbortSignal.any([active, AbortSignal.timeout(20_000)]);
      const { data: room } = await getMyInventoryRoom(accessToken, roomId, signal);
      const eligible = canSelectAdvertisementRoom(room, propertyId);
      const parent = eligible ? (await getMyProperty(accessToken, propertyId, signal)).data : null;
      if (active.aborted) return;
      if (parent && parent.archived_at !== null) setCheckPropertyArchived(true);
      setChecks((previous) => previous[roomId]
        ? { ...previous, [roomId]: { status: eligible && parent?.archived_at === null ? "ready" : "ineligible", room } }
        : previous);
    } catch (error) {
      if (!active.aborted) setChecks((previous) => previous[roomId]
        ? { ...previous, [roomId]: { status: "error", error } } : previous);
    } finally {
      pendingChecks.current.delete(roomId);
    }
  }

  function acceptRoom(target: AdvertisementTarget, room: InventoryRoom) {
    if (save.locked || !canSelectAdvertisementRoom(room, propertyId)) return;
    updateTarget({ ...target, room: { rentable_space_id: room.rentable_space_id, name: room.name, row_version: room.row_version } });
    setChecks((previous) => {
      const next = { ...previous };
      delete next[room.rentable_space_id];
      return next;
    });
  }

  function openStep(next: number) {
    if (save.locked) return;
    setConfirmed(false);
    setLocalIssues([]);
    setStep(next);
  }

  function continueTo(next: number) {
    if (save.locked) return;
    const invalid = next === 2 ? validateAdvertisementFields(defaults)
      : next === 3 ? targets.flatMap((target) => validateAdvertisementTarget(target, defaults, areaIds)) : [];
    if (invalid.length) {
      setLocalIssues(invalid);
      setOpenRoom(invalid[0].roomId ?? null);
      return;
    }
    openStep(next);
  }

  function submit() {
    if (!confirmed || save.locked || hasRoomChecks || checkPropertyArchived || targets.length === 0) return;
    const invalid = targets.flatMap((target) => validateAdvertisementTarget(target, defaults, areaIds));
    if (invalid.length) {
      setLocalIssues(invalid);
      setOpenRoom(invalid[0].roomId ?? null);
      setConfirmed(false);
      setStep(2);
      return;
    }
    save.submit((uuid) => prepareAdvertisementRequest(defaults, targets, uuid));
  }

  function roomFeedback(target: AdvertisementTarget) {
    const id = target.room.rentable_space_id;
    const check = checks[id];
    const messages = [...new Set(issues.filter((issue) => issue.roomId === id).map((issue) => issue.message))];
    return (
      <>
        {messages.length > 0 && <p className="draft-field-error">{messages.join(" ")}</p>}
        {check && !save.locked && (
          <div className="draft-room-check">
            {check.status === "loading" && <p role="status">Checking room details…</p>}
            {check.status === "error" && <p role="alert">{registrationError(check.error, false)}</p>}
            {(check.status === "review" || check.status === "error") && (
              <button type="button" className="secondary-button" onClick={() => void reloadRoom(id)}>Reload room details</button>
            )}
            {check.status === "ready" && (
              <>
                <p>Current room name <strong>{check.room.name}</strong>. This room is still available for a draft.</p>
                <button type="button" className="secondary-button" onClick={() => acceptRoom(target, check.room)}>Use updated room</button>
              </>
            )}
            {check.status === "ineligible" && (check.room.listing_id !== null ? (
              <AppLink className="inventory-link" href={listingManagementPath(check.room.listing_id)} onNavigate={onNavigate}>Open existing advertisement</AppLink>
            ) : <p>This room can no longer be included in this batch.</p>)}
            {check.status === "ineligible" && (
              <button type="button" className="secondary-button" onClick={() => removeTarget(id)}>Remove this room</button>
            )}
          </div>
        )}
      </>
    );
  }

  if (save.saved) {
    const result = save.saved;
    return (
      <section className="inventory-panel bulk-advertisements" aria-labelledby="bulk-draft-heading">
        <h2 id="bulk-draft-heading" tabIndex={-1} ref={heading}>Advertisements prepared</h2>
        <dl className="draft-batch-counts">
          <div><dt>Requested</dt><dd>{result.requested_count}</dd></div>
          <div><dt>New drafts</dt><dd>{result.created_count}</dd></div>
          {result.replayed_count > 0 && <div><dt>Previously created</dt><dd>{result.replayed_count}</dd></div>}
        </dl>
        {result.outcome === "replayed" && (
          <p role="status">This is the original saved batch. Each advertisement started as a draft. Open it to check its current status.</p>
        )}
        <ul className="draft-room-list" aria-label="Prepared advertisements">
          {result.drafts.map((draft) => {
            const name = targets.find(({ room }) => room.rentable_space_id === draft.rentable_space_id)?.room.name;
            return (
              <li key={draft.rentable_space_id}>
                <strong>{name}</strong>
                <AppLink className="inventory-link" aria-label={"Open advertisement for " + name}
                  href={draftListingPath(draft.listing_id)} onNavigate={onNavigate}>Open advertisement</AppLink>
              </li>
            );
          })}
        </ul>
        <AppLink className="inventory-link" href={backPath} onNavigate={onNavigate}>Back to property</AppLink>
      </section>
    );
  }
  return (
    <section className="inventory-panel bulk-advertisements" aria-labelledby="bulk-draft-heading">
      {!save.busy && <AppLink className="inventory-link" href={backPath} onNavigate={onNavigate}>
        {save.locked ? "Check property inventory" : "Back to property"}
      </AppLink>}
      <header className="draft-step-heading">
        <p>{propertyName} · Step {preparedRooms && step > 1 ? step : step + 1} of {preparedRooms ? 3 : steps.length}</p>
        {preparedRooms && <p>Room registration is complete. Only selected rooms can receive drafts here.</p>}
        <h2 ref={heading} id="bulk-draft-heading" tabIndex={-1}>{steps[step]}</h2>
      </header>
      {save.busy && <p className="inventory-feedback" role="status">Creating the advertisement drafts together…</p>}
      {save.failure && (
        <div className="inventory-feedback inventory-feedback-error draft-save-feedback" ref={failurePanel} tabIndex={-1}>
          <p role="alert">{save.failure.message}</p>
          {save.failure.unresolved && (
            <p>The original batch is still unresolved. If you leave or reload, check the property inventory before attempting another batch. Room links alone do not confirm which batch created them.</p>
          )}
          {issues.filter(({ roomId }) => roomId === undefined).map((issue, index) => (
            <p key={index}>{issue.field ? (sharedAdvertisementFields[issue.field as keyof typeof sharedAdvertisementFields] ?? "Field to review") + ". " : ""}{issue.message}</p>
          ))}
          <div className="inventory-form-actions">
            {save.failure.canRetry && <button type="button" className="primary-button" onClick={save.retry}>Retry exact batch</button>}
            {save.failure.signIn && <button type="button" className="secondary-button" onClick={onSignOut}>Sign in again</button>}
            {step === 3 && firstIssueRoom && <button type="button" className="secondary-button" onClick={() => {
              document.getElementById("draft-review-" + firstIssueRoom.room.rentable_space_id)?.focus();
            }}>Review {firstIssueRoom.room.name}</button>}
          </div>
        </div>
      )}
      {checkPropertyArchived && <p className="draft-field-error" role="alert">This property is archived. Return to the property to review its inventory.</p>}

      {step === 0 && (
        <>
          <p>Choose up to {MAX_BULK_ADVERTISEMENTS} rooms without an advertisement.</p>
          <p role="status">{targets.length} of {MAX_BULK_ADVERTISEMENTS} rooms selected</p>
          {targets.length === MAX_BULK_ADVERTISEMENTS && <p>Remove a selected room before choosing another.</p>}
          <AdvertisementReadFeedback {...rooms} label="eligible rooms" onSignOut={onSignOut} />
          {rooms.result.status === "success" && (
              <>
                {eligible.length > 0 ? (
                  <ul className="draft-room-list" aria-label="Eligible rooms on this page">
                    {eligible.map((room) => {
                      const id = room.rentable_space_id;
                      const selected = targets.some((item) => item.room.rentable_space_id === id);
                      return (
                        <li key={id}>
                          <label className="draft-checkbox">
                            <input type="checkbox" checked={selected}
                              disabled={!selected && targets.length >= MAX_BULK_ADVERTISEMENTS}
                              onChange={(event) => {
                                if (!event.target.checked) removeTarget(id);
                                else selectRoom(room);
                              }} />
                            {room.name}
                          </label>
                        </li>
                      );
                    })}
                  </ul>
                ) : <p>No eligible rooms on this page.</p>}
                <Pagination page={pager.page} hasPaged={pager.hasPaged} nextCursor={roomPage?.next_cursor ?? null}
                  onPrevious={pager.previous} onNext={pager.next} label="Eligible room pages" />
              </>
          )}
          <div className="inventory-form-actions">
            <AdvertisementReadFeedback {...choices} label="advertisement options" onSignOut={onSignOut} />
            <button type="button" className="primary-button" disabled={!targets.length || choices.result.status !== "success"} onClick={reviewSelection}>
              {preparedRooms ? "Review selected rooms" : "Continue to shared details"}
            </button>
          </div>
          {targets.length > 0 && (
            <section className="draft-selected" aria-labelledby="selected-advertisement-rooms">
              <h3 id="selected-advertisement-rooms">Selected rooms across all pages</h3>
              <ul className="draft-room-list">
                {targets.map((target) => (
                  <li key={target.room.rentable_space_id}>
                    <span>{target.room.name}</span>
                    <button type="button" className="secondary-button"
                      aria-label={"Remove " + target.room.name} onClick={() => removeTarget(target.room.rentable_space_id)}>Remove</button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}

      {step === 1 && (
        <>
          <p>Enter the values these rooms share. You can override them for individual rooms in the next step.</p>
          <div className="draft-import landlord-form">
            <button className="secondary-button" type="button" aria-expanded={sourceEnabled} onClick={() => setSourceEnabled((enabled) => !enabled)}>
              {sourceEnabled ? "Hide source options" : "Use an owned advertisement"}
            </button>
            {sourceEnabled && (
              <>
                <AdvertisementReadFeedback {...sources} label="your advertisements" onSignOut={onSignOut} />
                {sources.result.status === "success" && (sourceOptions.length === 0 ? <p>No draft or active advertisements are available as sources.</p> : (
                  <>
                    <label>Source advertisement
                      <select value={sourceId ?? ""} onChange={(event) => setSourceId(Number(event.target.value) || null)}>
                        <option value="">Choose an advertisement</option>
                        {sourceOptions.map((source) => (
                          <option key={source.id} value={source.id}>{source.label} ({source.status === "draft" ? "Draft" : "Active"})</option>
                        ))}
                      </select>
                    </label>
                    <button type="button" className="secondary-button" disabled={!selectedSource} onClick={() => {
                      if (!selectedSource) return;
                      const values = selectedSource.suggestions;
                      setDefaults({ description: values.description, room_type: values.roomType, monthly_rent: values.monthlyRent,
                        deposit_amount: values.depositAmount, amenities: values.amenities });
                      setAppliedSource(selectedSource.label);
                      changed();
                    }}>Apply shared suggestions</button>
                  </>
                ))}
              </>
            )}
            {appliedSource && (
              <p role="status">Suggestions from <strong>{appliedSource}</strong> are editable. Review the description for claims specific to the source room, personal details and verification claims.</p>
            )}
          </div>
          <AdvertisementReadFeedback {...choices} label="listing choices" onSignOut={onSignOut} />
          {choices.result.status === "success" && (
            <div className="landlord-form">
              <AdvertisementDefaultsEditor fields={defaults} amenities={amenities} issues={issues} onChange={(patch) => {
                setDefaults((previous) => ({ ...previous, ...patch }));
                changed();
              }} />
            </div>
          )}
          {localIssues.length > 0 && <p className="draft-field-error" role="alert">Check the highlighted shared details.</p>}
          <div className="inventory-form-actions">
            <button type="button" className="secondary-button" onClick={() => openStep(0)}>Back to room selection</button>
            <button type="button" className="primary-button" disabled={choices.result.status !== "success"}
              onClick={() => continueTo(2)}>Continue to customise rooms</button>
          </div>
        </>
      )}

      {step === 2 && (
        <>
          <p>Confirm the title, rent, deposit and advertised date for each room. {locality ? `The suggested public location is ${locality.name}. ` : ""}The advertised date does not open a vacancy.</p>
          <details className="draft-common">
            <summary>Apply area, address or date to selected rooms</summary>
            <div className="landlord-form">
              <p>Enter only the values you want to replace across all {targets.length} selected rooms. Each room stays editable.</p>
              <AdvertisementAreaSelect areas={areas} id="draft-common-area" value={common.area_id} onChange={(area_id) => {
                setCommon({ ...common, area_id });
                setCommonApplied(false);
              }} />
              <label>Shared public-facing address
                <input value={common.address} maxLength={255} onChange={(event) => {
                  setCommon({ ...common, address: event.target.value });
                  setCommonApplied(false);
                }} />
              </label>
              <label>Shared advertised date
                <input type="date" value={common.date_available} onChange={(event) => {
                  setCommon({ ...common, date_available: event.target.value });
                  setCommonApplied(false);
                }} />
              </label>
              <button type="button" className="secondary-button"
                disabled={!common.area_id && !common.address.trim() && !common.date_available} onClick={() => {
                  const fields = {
                    ...(common.area_id !== null && { area_id: common.area_id }),
                    ...(common.address.trim() && { address: common.address.trim() }),
                    ...(common.date_available && { date_available: common.date_available }),
                  };
                  setTargets((previous) => previous.map((target) => applyCommonRoomDetails(target, fields)));
                  setCommonApplied(true);
                  changed();
                }}>Apply to {targets.length} selected rooms</button>
              {commonApplied && <p role="status">Shared entries applied. Review them in each room.</p>}
            </div>
          </details>
          {localIssues.length > 0 && <p className="draft-field-error" role="alert">Check the rooms with highlighted details.</p>}
          {targets.map((target) => {
            const id = target.room.rentable_space_id;
            const opened = id === openRoom;
            const incomplete = validateAdvertisementTarget(target, defaults, areaIds).length > 0;
            return (
              <section key={id} className="draft-target-card" aria-labelledby={"draft-room-heading-" + id}>
                <div className="draft-room-heading">
                  <h3 id={"draft-room-heading-" + id}>{target.room.name}</h3>
                  <button type="button" className="secondary-button" aria-expanded={opened} aria-controls={"draft-editor-" + id}
                    aria-label={(opened ? "Collapse details for " : "Edit details for ") + target.room.name}
                    onClick={() => setOpenRoom(opened ? null : id)}>{opened ? "Collapse" : "Edit details"}</button>
                </div>
                <p className="draft-context">{incomplete ? "Details required" : "Details entered"}</p>
                {roomFeedback(target)}
                <div id={"draft-editor-" + id} hidden={!opened}>
                  {opened && <RoomAdvertisementEditor target={target} defaults={defaults} areas={areas} amenities={amenities}
                    issues={issues.filter((issue) => issue.roomId === id)} onChange={updateTarget} />}
                </div>
              </section>
            );
          })}
          <div className="inventory-form-actions">
            <button type="button" className="secondary-button" onClick={() => openStep(preparedRooms ? 0 : 1)}>{preparedRooms ? "Back to room selection" : "Back to shared details"}</button>
            <button type="button" className="primary-button" disabled={!targets.length} onClick={() => continueTo(3)}>Review advertisement drafts</button>
          </div>
        </>
      )}

      {step === 3 && (
        <>
          <p><strong>{targets.length} {targets.length === 1 ? "advertisement" : "advertisements"}</strong> in this batch.</p>
          <p>Each room gets its own advertisement. All drafts are created together or none are created. Add photographs in Rooms after saving. Creating drafts does not publish them or open vacancies.</p>
          <div className="draft-review-list">
            {targets.map((target) => {
              const { details, room, map } = target;
              const effective = { ...defaults, ...target.overrides };
              return (
                <section className="draft-target-card draft-review" key={room.rentable_space_id}
                  id={"draft-review-" + room.rentable_space_id} tabIndex={-1} aria-label={"Review " + room.name}>
                  <div className="draft-room-heading">
                    <h3>{room.name}</h3>
                    {!save.locked && (
                      <button type="button" className="secondary-button" aria-label={"Edit " + room.name} onClick={() => {
                        openStep(2);
                        setOpenRoom(room.rentable_space_id);
                      }}>Edit details</button>
                    )}
                  </div>
                  {roomFeedback(target)}
                  <dl className="draft-review-values">
                    <div><dt>Advertisement title</dt><dd>{details.title}</dd></div>
                    <div><dt>Area or suburb</dt><dd>{areas.find((area) => area.area_id === details.area_id)?.name}</dd></div>
                    <div><dt>Public-facing advertised address</dt><dd>{details.address}</dd></div>
                    <div><dt>Advertised availability date</dt><dd>{details.date_available}</dd></div>
                    {sharedKeys.map((key) => (
                      <div key={key} className={key === "description" ? "draft-wide" : undefined}>
                        <dt>{sharedAdvertisementFields[key]} <span>{target.overrides[key] === undefined ? "(Shared)" : "(Room override)"}</span></dt>
                        <dd className="draft-multiline">{advertisementValue(effective, key)}</dd>
                      </div>
                    ))}
                    <div><dt>Map location</dt><dd>{map === null ? "None" : "placeId" in map
                      ? "Google Maps place selected" : map.latitude + ", " + map.longitude}</dd></div>
                  </dl>
                </section>
              );
            })}
          </div>
          {!save.locked && (
            <>
              <label className="draft-checkbox draft-confirmation">
                <input type="checkbox" checked={confirmed} disabled={hasRoomChecks || checkPropertyArchived || !targets.length}
                  onChange={(event) => setConfirmed(event.target.checked)} />
                I reviewed every advertisement for its room, including the description, shared claims and public address.
              </label>
              <div className="inventory-form-actions">
                <button type="button" className="secondary-button" onClick={() => openStep(2)}>Back to customise rooms</button>
                <button type="button" className="primary-button" disabled={!confirmed || hasRoomChecks || checkPropertyArchived || !targets.length}
                  onClick={submit}>Create {targets.length} {targets.length === 1 ? "draft" : "drafts"}</button>
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}

