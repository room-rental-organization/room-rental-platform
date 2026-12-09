import { ApiError, type InventoryBulkIssueCode, type InventoryBulkRegistrationError, type InventoryBulkRegistrationRequest, type InventoryBulkRegistrationResponse } from "../api";
import { suggestRoomReference, validRoomReference } from "./inventoryRegistrationFields";

export const MAX_BULK_ROOMS = 30;
export type RoomFields = { name: string; space_key: string };
export type RoomField = keyof RoomFields;
export type RowIssue = { indices: number[]; field?: RoomField; message: string };

export function normalizedRoom(room: RoomFields): RoomFields {
  const reference = room.space_key.trim();
  return {
    name: room.name.trim(),
    space_key: /^[\x00-\x7f]*$/.test(reference) ? reference.toLowerCase() : reference,
  };
}

export function generatedRooms(prefix: string, quantity: string, start: string, referencePrefix = prefix): RoomFields[] | null {
  const count = Number(quantity);
  const first = Number(start);
  if (!prefix.trim() || !/^\d+$/.test(quantity) || count < 1 || count > MAX_BULK_ROOMS
    || !/^\d+$/.test(start) || !Number.isSafeInteger(first + (count - 1))) return null;
  return Array.from({ length: count }, (_, index) => {
    const suffix = String(first + index).padStart(2, "0");
    return { name: prefix.trim() + " " + suffix, space_key: suggestRoomReference((referencePrefix.trim() || prefix.trim()) + " " + suffix) };
  });
}

export function validateRooms(rooms: RoomFields[]): RowIssue[] {
  const issues: RowIssue[] = [];
  const indicesByReference = new Map<string, number[]>();
  rooms.map(normalizedRoom).forEach(({ name, space_key }, index) => {
    if (!name || [...name].length > 150 || name.includes("\x00")) {
      issues.push({ indices: [index], field: "name", message: "Enter a room name of 1 to 150 characters." });
    }
    if (!validRoomReference(space_key)) {
      issues.push({
        indices: [index], field: "space_key",
        message: "Use 1 to 64 letters or numbers, with single hyphens between groups.",
      });
      return;
    }
    const indices = indicesByReference.get(space_key) ?? [];
    indices.push(index);
    indicesByReference.set(space_key, indices);
  });
  for (const indices of indicesByReference.values()) {
    if (indices.length > 1) issues.push({ indices, field: "space_key", message: "Use a different physical reference for each room." });
  }
  return issues;
}

export type AttemptFailure = {
  message: string;
  issues: RowIssue[];
  uncertain: boolean;
  verify: boolean;
  signIn: boolean;
};

const issueMessages: Record<InventoryBulkIssueCode, string> = {
  duplicate_space_key: "Use a different physical reference for each room.",
  duplicate_client_request_id: "These rows share a request ID. Review the room declarations and prepare a fresh request.",
  space_key_conflict: "This physical reference is already registered. Check the existing room before changing the reference.",
  client_request_id_conflict: "This request ID has already been used for a different declaration. Review the affected room.",
  mixed_replay: "This request contains rooms that were already registered and rooms that are new.",
  registration_conflict: "Inventory changed while this request was being processed. Check the property rooms before retrying.",
};

export function describeBulkFailure(error: unknown, wasUncertain: boolean): AttemptFailure {
  const status = error instanceof ApiError ? error.statusCode : null;
  const detail = (error instanceof ApiError ? error.detail : null) as InventoryBulkRegistrationError | null;
  const issues: RowIssue[] = [];
  let mixed = false;
  if (Array.isArray(detail) && status === 422) {
    for (const item of detail) {
      if (!Array.isArray(item?.loc) || typeof item.msg !== "string") continue;
      const [, collection, index, field] = item.loc;
      issues.push({
        indices: collection === "rooms" && typeof index === "number" ? [index] : [],
        field: field === "name" || field === "space_key" ? field : undefined,
        message: item.msg,
      });
    }
  } else if (detail && typeof detail === "object" && !Array.isArray(detail)
    && (status === 409 || status === 422) && Array.isArray(detail.issues)) {
    for (const issue of detail.issues) {
      if (!issue || !Object.hasOwn(issueMessages, issue.code) || !Array.isArray(issue.item_indices)) continue;
      mixed ||= issue.code === "mixed_replay";
      issues.push({
        indices: issue.item_indices.filter((index) => Number.isInteger(index)),
        field: issue.code === "space_key_conflict" || issue.code === "duplicate_space_key" ? "space_key" : undefined,
        message: issueMessages[issue.code],
      });
    }
  }
  const canRetryExact = status === null || status === 503 || status >= 500;
  const uncertain = canRetryExact || wasUncertain;
  const message = canRetryExact
    ? (status === 503 ? "Inventory is temporarily unavailable. " : "") +
      "We couldn't confirm the batch. Retry the same request to check whether it was saved."
    : status === 401 ? "Your session has expired. Sign in again, then check the property rooms."
    : status === 403 ? "You don't have permission to register rooms for this property."
    : status === 404 ? "This property is unavailable to your account."
    : mixed ? "Some of these rooms were already registered. This request created no additional rooms. Check the property before starting another batch."
    : status === 409 ? "The property or one of the declarations conflicts with existing inventory. This request created no rooms."
    : status === 422 ? "Check the highlighted declarations. This request created no rooms."
    : "We couldn't confirm the batch. Check the property rooms before starting another batch.";
  const verify = mixed || wasUncertain && !canRetryExact || (!canRetryExact && ![401, 403, 404, 409, 422].includes(status ?? 0));
  return { message, issues, uncertain: uncertain || verify, verify, signIn: status === 401 };
}

type RoomProfileFields = RoomFields & Pick<InventoryBulkRegistrationRequest["rooms"][number], "advertisement_defaults">;

export function validRoomRegistration(
  result: InventoryBulkRegistrationResponse, request: InventoryBulkRegistrationRequest, propertyId: number,
): boolean {
  return result?.property_id === propertyId && result.requested_count === request.rooms.length
    && result.created_count + result.replayed_count === result.requested_count
    && Array.isArray(result.rooms) && result.rooms.length === result.requested_count
    && result.rooms.every((room) => room.property_id === propertyId
      && room.membership_state === "confirmed" && Number.isSafeInteger(room.rentable_space_id))
    && new Set(result.rooms.map((room) => room.rentable_space_id)).size === result.requested_count;
}

export function buildBulkRequest(rooms: (RoomProfileFields & { requestId: (fields: RoomProfileFields) => string })[]): InventoryBulkRegistrationRequest {
  return {
    confirmed: true,
    rooms: rooms.map((room) => {
      const fields = { ...normalizedRoom(room), ...(room.advertisement_defaults && { advertisement_defaults: room.advertisement_defaults }) };
      return { ...fields, client_request_id: room.requestId(fields) };
    }),
  };
}

