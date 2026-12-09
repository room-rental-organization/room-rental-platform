import {
  ApiError, type BulkAdvertisementDefaults, type BulkAdvertisementDetails, type BulkAdvertisementError,
  type BulkAdvertisementRequest, type BulkAdvertisementResponse, type InventoryRoom, type RoomAdvertisementDefaults,
} from "../api";
import { isEligibleAdvertisementRoom, isRoomType } from "./advertisementDuplication";

export const MAX_BULK_ADVERTISEMENTS = 10;
export const BULK_ADVERTISEMENT_ROOM_PAGE_SIZE = 8;

export type SharedAdvertisementFields = {
  description: string;
  room_type: NonNullable<BulkAdvertisementDefaults["room_type"]> | "";
  monthly_rent: string;
  deposit_amount: string;
  amenities: string[];
};

export const emptyAdvertisementDefaults: SharedAdvertisementFields = {
  description: "", room_type: "", monthly_rent: "", deposit_amount: "", amenities: [],
};

export function savedAdvertisementTerms(
  room: InventoryRoom, facilityIds: number[] | null | undefined, catalogue: { amenity_id: number; name: string }[],
): Partial<SharedAdvertisementFields> {
  const saved = room.advertisement_defaults;
  const ids = new Set([...(facilityIds ?? []), ...(saved?.amenity_ids ?? [])]);
  const amenities = catalogue.filter(({ amenity_id }) => ids.has(amenity_id)).map(({ name }) => name);
  return {
    ...(saved?.description && { description: saved.description }),
    ...(saved?.room_type && { room_type: saved.room_type }),
    ...(saved?.monthly_rent && { monthly_rent: saved.monthly_rent }),
    ...(saved?.deposit_amount != null && { deposit_amount: saved.deposit_amount }),
    ...(amenities.length && { amenities }),
  };
}

export function roomDefaultsPayload(
  fields: SharedAdvertisementFields, options: { amenity_id: number; name: string }[], additionalAmenities: string[] = [],
): RoomAdvertisementDefaults {
  const amenities = new Set([...additionalAmenities, ...fields.amenities]);
  const ids = options.filter(({ name }) => amenities.has(name)).map(({ amenity_id }) => amenity_id).sort((a, b) => a - b);
  return {
    ...(fields.room_type && { room_type: fields.room_type }),
    ...(fields.monthly_rent.trim() && { monthly_rent: fields.monthly_rent.trim() }),
    ...(fields.deposit_amount.trim() && { deposit_amount: fields.deposit_amount.trim() }),
    ...(fields.description.trim() && { description: fields.description.trim() }),
    ...(ids.length && { amenity_ids: ids }),
  };
}

export const sharedAdvertisementFields = {
  description: "Description", room_type: "Room type", monthly_rent: "Monthly rent",
  deposit_amount: "Deposit", amenities: "Amenities",
} satisfies Record<keyof SharedAdvertisementFields, string>;

export type AdvertisementMap = { placeId: string } | { latitude: number; longitude: number };
type IndependentFields = { title: string; area_id: number | null; address: string; date_available: string };
export type AdvertisementTarget = {
  room: Pick<InventoryRoom, "rentable_space_id" | "name" | "row_version">;
  details: IndependentFields;
  map: AdvertisementMap | null;
  overrides: Partial<SharedAdvertisementFields>;
};

export type PreparationIssue = { field?: string; message: string; roomId?: number; refresh?: boolean };

function isPositiveId(id: unknown): id is number {
  return typeof id === "number" && Number.isSafeInteger(id) && id > 0;
}

export function canSelectAdvertisementRoom(room: InventoryRoom, propertyId: number) {
  return room.property_id === propertyId && isEligibleAdvertisementRoom(room)
    && isPositiveId(room.rentable_space_id) && isPositiveId(room.row_version);
}

export function addAdvertisementTarget(
  targets: AdvertisementTarget[], room: InventoryRoom, propertyId: number,
): AdvertisementTarget[] {
  if (targets.length >= MAX_BULK_ADVERTISEMENTS || !canSelectAdvertisementRoom(room, propertyId)
    || targets.some((target) => target.room.rentable_space_id === room.rentable_space_id)) return targets;
  const { rentable_space_id, name, row_version } = room;
  return [...targets, {
    room: { rentable_space_id, name, row_version },
    details: { title: "", area_id: null, address: "", date_available: "" },
    map: null,
    overrides: {},
  }];
}

export function resetAdvertisementOverride(target: AdvertisementTarget, field?: keyof SharedAdvertisementFields) {
  if (!field) return { ...target, overrides: {} };
  const overrides = { ...target.overrides };
  delete overrides[field];
  return { ...target, overrides };
}

export function applyCommonRoomDetails(target: AdvertisementTarget, details: Partial<IndependentFields>) {
  return {
    ...target,
    details: { ...target.details, ...details },
    map: details.address !== undefined && details.address !== target.details.address ? null : target.map,
  };
}

function validText(value: string, max = Infinity): boolean {
  const text = value.trim();
  return Boolean(text) && [...text].length <= max && !/[\x00\uD800-\uDFFF]/u.test(text);
}

function validMoney(value: string, allowZero: boolean): boolean {
  const match = /^[+]?(\d*)(?:\.(\d*))?$/.exec(value.trim());
  if (!match || (!match[1] && !match[2])) return false;
  const whole = match[1].replace(/^0+/, "");
  const decimals = (match[2] ?? "").replace(/0+$/, "");
  return whole.length <= 8 && decimals.length <= 2 && (allowZero || Boolean(whole || decimals));
}

function validDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000")) return false;
  const date = new Date(value + "T00:00:00Z");
  return !Number.isNaN(date.valueOf()) && date.toISOString().startsWith(value + "T");
}

export function validateAdvertisementFields(fields: SharedAdvertisementFields): PreparationIssue[] {
  const issues: PreparationIssue[] = [];
  if (!validText(fields.description)) issues.push({ field: "description", message: "Enter a description." });
  if (!isRoomType(fields.room_type)) issues.push({ field: "room_type", message: "Choose a room type." });
  if (!validMoney(fields.monthly_rent, false)) {
    issues.push({ field: "monthly_rent", message: "Enter a positive rent with up to eight whole digits and two decimal places." });
  }
  if (!validMoney(fields.deposit_amount, true)) {
    issues.push({ field: "deposit_amount", message: "Enter zero or a positive deposit with up to eight whole digits and two decimal places." });
  }
  return issues;
}

export function validateAdvertisementTarget(
  target: AdvertisementTarget, defaults: SharedAdvertisementFields, areaIds: ReadonlySet<number>,
): PreparationIssue[] {
  const fields = target.details;
  const issues = validateAdvertisementFields({ ...defaults, ...target.overrides });
  if (!validText(fields.title, 150)) issues.push({ field: "title", message: "Enter a title of 1 to 150 characters." });
  if (fields.area_id === null || !areaIds.has(fields.area_id)) {
    issues.push({ field: "area_id", message: "Choose an existing area." });
  }
  if (!validText(fields.address, 255)) issues.push({ field: "address", message: "Enter an advertised address of 1 to 255 characters." });
  if (!validDate(fields.date_available)) issues.push({ field: "date_available", message: "Enter a valid advertised availability date." });
  return issues.map((issue) => ({ ...issue, roomId: target.room.rentable_space_id }));
}

function wireShared(fields: Partial<SharedAdvertisementFields>): BulkAdvertisementDefaults {
  const result: BulkAdvertisementDefaults = {};
  if (fields.description?.trim()) result.description = fields.description.trim();
  if (fields.room_type !== undefined && isRoomType(fields.room_type)) result.room_type = fields.room_type;
  if (fields.monthly_rent?.trim()) result.monthly_rent = fields.monthly_rent.trim();
  if (fields.deposit_amount?.trim()) result.deposit_amount = fields.deposit_amount.trim();
  if (fields.amenities !== undefined) result.amenities = [...fields.amenities];
  return result;
}

export function prepareAdvertisementRequest(
  defaults: SharedAdvertisementFields, targets: AdvertisementTarget[], requestId: string,
): BulkAdvertisementRequest {
  return {
    client_request_id: requestId,
    confirmed: true,
    defaults: wireShared(defaults),
    targets: targets.map(({ room, details, overrides, map }) => {
      if (details.area_id === null) throw new Error("Choose a target area before submitting.");
      const declaration: BulkAdvertisementDetails = {
        title: details.title.trim(), area_id: details.area_id, address: details.address.trim(),
        date_available: details.date_available,
        ...wireShared(overrides),
        ...(map && ("placeId" in map ? { google_place_id: map.placeId } : map)),
      };
      return { rentable_space_id: room.rentable_space_id, expected_room_version: room.row_version, details: declaration };
    }),
  };
}

export function isConfirmedAdvertisementResponse(
  status: number, result: BulkAdvertisementResponse, propertyId: number, payload: BulkAdvertisementRequest,
): boolean {
  const expected = new Set(payload.targets.map((target) => target.rentable_space_id));
  const count = expected.size;
  if (!result || result.property_id !== propertyId || result.client_request_id !== payload.client_request_id
    || result.requested_count !== count || !Array.isArray(result.drafts) || result.drafts.length !== count) return false;
  const validCounts = status === 201 && result.outcome === "created" && result.created_count === count && result.replayed_count === 0
    || status === 200 && result.outcome === "replayed" && result.created_count === 0 && result.replayed_count === count;
  if (!validCounts) return false;
  const listings = new Set<number>();
  for (const draft of result.drafts) {
    if (!draft || !expected.delete(draft.rentable_space_id) || draft.initial_status !== "draft"
      || !isPositiveId(draft.listing_id) || listings.has(draft.listing_id)) return false;
    listings.add(draft.listing_id);
  }
  return expected.size === 0;
}

const conflictMessages: Record<string, string> = {
  canonical_listing_exists: "This room already has an advertisement. Check its details before changing the selection.",
  stale_room_version: "This room changed since it was selected. Reload and review its current details.",
  archived_room: "This room has been archived. Remove it if you want to prepare a new batch.",
  archived_property: "This property has been archived. Return to the property to check its status.",
  provisional_room: "This room still needs its property confirmed.",
  wrong_property: "This room is no longer part of the selected property.",
  room_membership_changed: "The selected inventory changed. Reload the room details before continuing.",
  registration_conflict: "Inventory changed while the drafts were being saved. Check the affected rooms.",
  duplicate_target: "Select each room only once.",
  invalid_area_id: "Choose an existing area for this advertisement.",
  invalid_amenities: "Review the amenities against the current choices.",
};

const needsRefresh = new Set([
  "canonical_listing_exists", "stale_room_version", "archived_room", "provisional_room",
  "wrong_property", "room_membership_changed", "registration_conflict",
]);

export function describeAdvertisementFailure(error: unknown, payload: BulkAdvertisementRequest, wasUncertain: boolean) {
  const status = error instanceof ApiError ? error.statusCode : null;
  const detail = error instanceof ApiError && error.detail && typeof error.detail === "object"
    ? error.detail as Partial<BulkAdvertisementError> : null;
  const issues: PreparationIssue[] = [];
  if (Array.isArray(detail?.issues)) {
    for (const item of detail.issues) {
      if (!item || !Array.isArray(item.item_indices) || typeof item.code !== "string") continue;
      const refresh = needsRefresh.has(item.code);
      const message = Object.hasOwn(conflictMessages, item.code) ? conflictMessages[item.code] : "Check the value for this advertisement.";
      const ids = item.item_indices.flatMap((index) => {
        const target = Number.isInteger(index) && payload.targets[index];
        return target ? [target.rentable_space_id] : [];
      });
      if (ids.length === 0 && refresh) ids.push(...payload.targets.map((target) => target.rentable_space_id));
      if (ids.length === 0) issues.push({ field: item.field, message });
      else for (const id of new Set(ids)) issues.push({ roomId: id, field: item.field, message, refresh });
    }
  }
  const canRetry = status === null || ![401, 403, 404, 409, 422].includes(status);
  const identityConflict = status === 409 && detail?.code === "request_identity_conflict";
  const propertyArchived = Array.isArray(detail?.issues) && detail.issues.some((item) => item?.code === "archived_property");
  const unresolved = canRetry || wasUncertain || identityConflict;
  const message = canRetry
    ? (status === 503 ? "Inventory is temporarily unavailable. " : "") + "We couldn't confirm the batch. Retry the exact request."
    : status === 401 ? "Your session has expired. Sign in again and check the property inventory."
    : status === 403 ? "Your account cannot prepare these advertisements."
    : status === 404 ? "This property or one of the rooms is unavailable."
    : identityConflict ? "This request ID is already associated with different details. Check the property before starting another batch."
    : wasUncertain && (status === 409 || status === 422)
      ? "The latest retry was rejected. Check the highlighted details and verify the original batch in the property inventory."
    : status === 409 ? "Inventory changed. This request created no drafts. Review the affected rooms."
    : status === 422 ? "Check the highlighted details. This request created no drafts."
    : "We couldn't confirm the batch. Check the property before starting again.";
  return { message, issues, unresolved, canRetry, signIn: status === 401, propertyArchived };
}

