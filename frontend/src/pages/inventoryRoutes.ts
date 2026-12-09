export const PROPERTIES_PATH = "/landlord/properties";

export type RegistrationView =
  | { kind: "property-new" }
  | { kind: "property-edit"; propertyId: number }
  | { kind: "room-new"; propertyId: number; similar?: true }
  | { kind: "room-edit" | "room-assign"; roomId: number };

export type InventoryView =
  | RegistrationView
  | { kind: "portfolio" | "review" | "missing" | "advertisement-target" }
  | { kind: "property" | "bulk-rooms" | "bulk-advertisements" | "bulk-vacancies"; propertyId: number; reuseDetails?: true }
  | { kind: "duplicate-target"; sourceId: number };

export function isRegistrationView(view: InventoryView): view is RegistrationView {
  return view.kind === "property-new" || view.kind === "property-edit" || view.kind === "room-new"
    || view.kind === "room-edit" || view.kind === "room-assign";
}

function positiveId(value: string): number | null {
  const parsed = Number(value);
  return /^[1-9]\d*$/.test(value) && Number.isSafeInteger(parsed) ? parsed : null;
}

export function matchInventoryPath(path: string): InventoryView | null {
  const normalized = path.replace(/\/$/, "");
  if (normalized === PROPERTIES_PATH) return { kind: "portfolio" };
  if (!normalized.startsWith(PROPERTIES_PATH + "/")) return null;
  const suffix = normalized.slice(PROPERTIES_PATH.length + 1);
  if (suffix === "advertisements/prepare") return { kind: "advertisement-target" };
  if (suffix === "review") return { kind: "review" };
  if (suffix === "new") return { kind: "property-new" };
  const [first, second, third, extra] = suffix.split("/");
  if (extra !== undefined) return { kind: "missing" };
  if (first === "advertisements" && second !== undefined && third === "duplicate") {
    const sourceId = positiveId(second);
    if (sourceId !== null) return { kind: "duplicate-target", sourceId };
  }
  const propertyId = positiveId(first);
  if (propertyId !== null) {
    if (second === undefined) return { kind: "property", propertyId };
    if (second === "edit" && third === undefined) return { kind: "property-edit", propertyId };
    if (second === "rooms" && third === "new") return { kind: "room-new", propertyId };
    if (second === "rooms" && third === "similar") return { kind: "room-new", propertyId, similar: true };
    if (second === "rooms" && third === "bulk") return { kind: "bulk-rooms", propertyId };
    if (second === "rooms" && third === "copy") return { kind: "bulk-rooms", propertyId, reuseDetails: true };
    if (second === "advertisements" && third === "prepare") return { kind: "bulk-advertisements", propertyId };
    if (second === "vacancies" && third === "prepare") return { kind: "bulk-vacancies", propertyId };
  }
  if (first === "rooms" && second !== undefined) {
    const roomId = positiveId(second);
    if (roomId !== null && third === "edit") return { kind: "room-edit", roomId };
    if (roomId !== null && third === "assign") return { kind: "room-assign", roomId };
  }
  return { kind: "missing" };
}

export function advertisedRoomId(path: string): number | null {
  const match = /^\/landlord\/rooms\/new\/(\d+)\/?$/.exec(path);
  return match === null ? null : positiveId(match[1]);
}

export function matchDuplicateAdvertisement(path: string): { roomId: number; sourceId?: number } | null {
  const match = /^\/landlord\/rooms\/new\/(\d+)\/duplicate(?:\/(\d+))?\/?$/.exec(path);
  if (match === null) return null;
  const roomId = positiveId(match[1]);
  const sourceId = match[2] === undefined ? undefined : positiveId(match[2]);
  return roomId === null || sourceId === null ? null : { roomId, sourceId };
}

export function duplicateAdvertisementPath(roomId: number, sourceId?: number) {
  return createAdvertPath(roomId) + "/duplicate" + (sourceId === undefined ? "" : "/" + sourceId);
}

export function duplicateTargetPath(sourceId: number) {
  return PROPERTIES_PATH + "/advertisements/" + sourceId + "/duplicate";
}

export function registerSimilarRoomPath(propertyId: number) {
  return propertyPath(propertyId) + "/rooms/similar";
}

export function propertyPath(propertyId: number) {
  return PROPERTIES_PATH + "/" + propertyId;
}

export function bulkRoomRegistrationPath(propertyId: number) {
  return propertyPath(propertyId) + "/rooms/bulk";
}

export function chooseAdvertisementRoomPath() {
  return PROPERTIES_PATH + "/advertisements/prepare";
}

export function bulkAdvertisementsPath(propertyId: number) {
  return propertyPath(propertyId) + "/advertisements/prepare";
}

export function bulkVacanciesPath(propertyId: number) {
  return propertyPath(propertyId) + "/vacancies/prepare";
}

export function inventoryRoomPath(roomId: number) {
  return PROPERTIES_PATH + "/rooms/" + roomId;
}

export function createAdvertPath(roomId: number) {
  return "/landlord/rooms/new/" + roomId;
}

export function listingManagementPath(listingId: number) {
  return "/landlord/rooms#landlord-listing-" + listingId;
}

export function registrationHeading(view: RegistrationView) {
  switch (view.kind) {
    case "property-new": return "Add Property";
    case "property-edit": return "Edit property";
    case "room-new": return view.similar ? "Register Similar Room" : "Add Room";
    case "room-edit": return "Edit room name";
    case "room-assign": return "Assign room to a property";
  }
}



export function draftListingPath(listingId: number) {
  return "/landlord/rooms/drafts/" + listingId;
}

export function draftListingId(path: string): number | null {
  const match = /^\/landlord\/rooms\/drafts\/(\d+)\/?$/.exec(path);
  return match === null ? null : positiveId(match[1]);
}

export function focusedVacancyPath(vacancyId: number, propertyId: number) {
  return "/landlord/vacancies/" + vacancyId + "/from-property/" + propertyId;
}

export function matchFocusedVacancyPath(path: string): { vacancyId: number; propertyId: number } | null {
  const match = /^\/landlord\/vacancies\/(\d+)\/from-property\/(\d+)\/?$/.exec(path);
  if (match === null) return null;
  const vacancyId = positiveId(match[1]);
  const propertyId = positiveId(match[2]);
  return vacancyId === null || propertyId === null ? null : { vacancyId, propertyId };
}
