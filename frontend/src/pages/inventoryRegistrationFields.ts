import { ApiError, type PropertyFields } from "../api";

export function suggestRoomReference(name: string): string {
  return name.normalize("NFKD").replace(/\p{M}+/gu, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64).replace(/-+$/g, "");
}

export function validRoomReference(value: string): boolean {
  return value.length <= 64 && /^[a-z0-9]+(-[a-z0-9]+)*$/.test(value);
}

export function changedPropertyFields(before: PropertyFields, after: PropertyFields): Partial<PropertyFields> {
  return {
    ...(before.name !== after.name ? { name: after.name } : {}),
    ...(before.area_id !== after.area_id ? { area_id: after.area_id } : {}),
    ...(before.private_address !== after.private_address ? { private_address: after.private_address } : {}),
    ...(after.location !== undefined && JSON.stringify(before.location) !== JSON.stringify(after.location)
      ? { location: after.location } : {}),
    ...(after.facility_ids !== undefined && JSON.stringify(before.facility_ids) !== JSON.stringify(after.facility_ids)
      ? { facility_ids: after.facility_ids } : {}),
  };
}

export function creationRequestIds(makeId: () => string = () => crypto.randomUUID()) {
  const attempts = new Map<string, string>();
  return {
    forPayload(payload: object) {
      const signature = JSON.stringify(payload);
      const known = attempts.get(signature);
      if (known !== undefined) return known;
      const id = makeId();
      attempts.set(signature, id);
      return id;
    },
    clear() { attempts.clear(); },
  };
}

export function errorStatus(error: unknown): number | null {
  return error instanceof ApiError ? error.statusCode : null;
}

export function registrationError(error: unknown, usesRoomReference: boolean): string {
  switch (errorStatus(error)) {
    case 401: return "Your session has expired. Sign in again to continue.";
    case 403: return "You don't have permission to change this inventory.";
    case 404: return "This inventory is unavailable to your account.";
    case 409: return usesRoomReference
      ? "This room reference may already be in use, or the inventory has changed. Check the details before retrying."
      : "The inventory has changed or this request conflicts with a previous save. Check the latest details.";
    case 412: return "Someone updated this record. Load the latest saved version before trying again.";
    case 422: return "Check the details and any selected area or property before trying again.";
    case 428: return "The saved version is missing. Load the latest saved version before trying again.";
    case 503: return "Inventory is temporarily unavailable. You can retry with the information you entered.";
    default: return "We couldn't confirm the save. Check your connection and try again.";
  }
}

