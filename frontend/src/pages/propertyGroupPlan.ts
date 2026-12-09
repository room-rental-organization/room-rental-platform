import {
  createMyBulkAdvertisementDrafts, createMyUpcomingVacancies, registerMyInventoryRooms, updateMyPropertyRoomDefaults,
  type BulkAdvertisementRequest, type InventoryBulkRegistrationRequest, type InventoryProperty,
  type InventoryRoomRead, type RoomAdvertisementDefaults, type UpcomingVacancyBatch,
} from "../api";
import type { Amenity, Area } from "../types/listing";
import {
  canSelectAdvertisementRoom, isConfirmedAdvertisementResponse, MAX_BULK_ADVERTISEMENTS, prepareAdvertisementRequest,
  roomDefaultsPayload, validateAdvertisementFields, type SharedAdvertisementFields,
} from "./bulkAdvertisementFields";
import { generatedRooms, MAX_BULK_ROOMS, validRoomRegistration } from "./inventoryBulkRegistrationFields";
import { validVacancyBatchResult } from "./InventoryBulkVacancies";
import { propertyAdvertisementLocation } from "./propertyLocality";
import { MAX_GROUP_EDIT_ROOMS, readPropertyGroupRooms, roomTypeName, upcomingCandidates, type RoomGroup } from "./propertyGroupFacts";

export type GroupOperation = "add" | "edit" | "advertise" | "availability";
export type GroupInputs = { quantity: string; date: string; rent: string };
type Review = { summary: string; confirmation: string; terms: string[]; rooms?: InventoryRoomRead[] };
export type GroupPlan = Review & (
  | { kind: "add"; payload: InventoryBulkRegistrationRequest }
  | { kind: "edit"; targets: Pick<InventoryRoomRead, "rentable_space_id" | "row_version">[]; patch: RoomAdvertisementDefaults }
  | { kind: "advertise"; payload: BulkAdvertisementRequest }
  | { kind: "availability"; payload: UpcomingVacancyBatch }
);

const currency = new Intl.NumberFormat("en-ZA", { style: "currency", currency: "ZAR" });
export const formatGroupMoney = (value: string) => currency.format(Number(value));

export function groupEditorFields(group: RoomGroup, catalogue: Amenity[]): SharedAdvertisementFields {
  const { room_type, monthly_rent, deposit_amount, description, amenity_ids } = group.terms;
  return {
    room_type, monthly_rent, deposit_amount, description,
    amenities: catalogue.filter(({ amenity_id }) => amenity_ids.includes(amenity_id)).map(({ name }) => name),
  };
}

function requireQuantity(value: string, max: number) {
  const quantity = Number(value);
  if (!Number.isInteger(quantity) || quantity < 1 || quantity > max) throw new Error("Enter a quantity from 1 to " + max + ".");
  return quantity;
}

function requireTerms(fields: SharedAdvertisementFields) {
  const [problem] = validateAdvertisementFields(fields);
  if (problem) throw new Error(problem.message);
}

function requireAmenities(ids: number[], catalogue: Amenity[]) {
  if (ids.some((id) => !catalogue.some(({ amenity_id }) => amenity_id === id))) {
    throw new Error("Review the saved amenities before proceeding.");
  }
}

type PlanInput = {
  kind: GroupOperation; group?: RoomGroup; inputs: GroupInputs; fields: SharedAdvertisementFields;
  property: InventoryProperty; area?: Area; rooms: InventoryRoomRead[]; catalogue: Amenity[];
  accessToken: string; signal: AbortSignal;
};

export async function buildGroupPlan({
  kind, group, inputs, fields, property, area, rooms, catalogue, accessToken, signal,
}: PlanInput): Promise<GroupPlan> {
  const id = property.property_id;
  if (kind === "add") {
    const quantity = requireQuantity(inputs.quantity, MAX_BULK_ROOMS);
    if (!group) requireTerms(fields);
    const profile = group?.terms ?? roomDefaultsPayload(fields, catalogue);
    if (!profile.room_type) throw new Error("Choose a room type.");
    const prefix = roomTypeName(profile.room_type);
    const nonce = crypto.randomUUID().slice(0, 12);
    const start = Math.max(rooms.length + 1, ...rooms.map(({ rentable_space_id }) => rentable_space_id + 1));
    const declarations = generatedRooms(prefix, String(quantity), String(start), prefix + " " + nonce);
    if (!declarations) throw new Error("Room references could not be generated.");
    return {
      kind,
      summary: "Register " + quantity + (quantity === 1 ? " room" : " rooms") + (group ? " in " + group.name : " in a new " + prefix.toLowerCase() + " group") + ".",
      confirmation: "These are additional physical rooms at this property.",
      terms: ["Default rent: " + formatGroupMoney(profile.monthly_rent!), "Deposit: " + formatGroupMoney(profile.deposit_amount!)],
      payload: { confirmed: true, rooms: declarations.map((room) => ({
        ...room, client_request_id: crypto.randomUUID(), advertisement_defaults: profile,
      })) },
    };
  }
  if (!group) throw new Error("Select an accommodation group.");

  if (kind === "edit") {
    if (group.rooms.length > MAX_GROUP_EDIT_ROOMS) throw new Error("A single group edit supports up to 100 rooms.");
    requireAmenities(group.terms.amenity_ids, catalogue);
    requireTerms(fields);
    const updated = roomDefaultsPayload(fields, catalogue);
    const patch: RoomAdvertisementDefaults = {};
    const terms: string[] = [];
    if (Number(updated.monthly_rent) !== Number(group.terms.monthly_rent)) {
      patch.monthly_rent = updated.monthly_rent;
      terms.push("Default rent: " + formatGroupMoney(fields.monthly_rent));
    }
    if (Number(updated.deposit_amount) !== Number(group.terms.deposit_amount)) {
      patch.deposit_amount = updated.deposit_amount;
      terms.push("Deposit: " + formatGroupMoney(fields.deposit_amount));
    }
    if (updated.description !== group.terms.description) {
      patch.description = updated.description;
      terms.push("Description: " + updated.description);
    }
    if (JSON.stringify(updated.amenity_ids ?? []) !== JSON.stringify(group.terms.amenity_ids)) {
      patch.amenity_ids = updated.amenity_ids ?? [];
      terms.push("Room amenities: " + (fields.amenities.join(", ") || "None"));
    }
    if (!terms.length) throw new Error("Change at least one group default before reviewing.");
    return {
      kind, patch, terms, summary: "Update defaults for " + group.rooms.length + " rooms in " + group.name + ".",
      targets: group.rooms.map(({ rentable_space_id, row_version }) => ({ rentable_space_id, row_version })),
      confirmation: "Apply these defaults to future drafts. Existing advertisements and tenancies keep their saved terms.",
    };
  }

  const quantity = requireQuantity(inputs.quantity, MAX_BULK_ADVERTISEMENTS);
  if (!inputs.date) throw new Error("Choose a date before reviewing.");

  if (kind === "advertise") {
    const location = propertyAdvertisementLocation(property, area);
    if (!location) throw new Error("Set the property’s approved public locality before preparing advertisements.");
    const amenityIds = [...new Set([...group.terms.amenity_ids, ...(property.facility_ids ?? [])])];
    requireAmenities(amenityIds, catalogue);
    const candidates = group.rooms.filter((room) => canSelectAdvertisementRoom(room, id) && !room.rental_state?.reconciliation_required);
    if (candidates.length < quantity) {
      throw new Error("Only " + candidates.length + " eligible rooms are without an advertisement. Use Update availability for rooms with an existing advertisement.");
    }
    const selection = candidates.slice(0, quantity);
    const terms: SharedAdvertisementFields = {
      ...groupEditorFields(group, catalogue), monthly_rent: inputs.rent,
      amenities: catalogue.filter(({ amenity_id }) => amenityIds.includes(amenity_id)).map(({ name }) => name),
    };
    requireTerms(terms);
    const title = Array.from(roomTypeName(group.terms.room_type) + " in " + location.address).slice(0, 150).join("");
    const targets = selection.map((room) => ({
      room, details: { title, area_id: location.area_id, address: location.address, date_available: inputs.date },
      map: location.map, overrides: {},
    }));
    return {
      kind, summary: "Prepare " + quantity + (quantity === 1 ? " private advertisement draft." : " private advertisement drafts."),
      confirmation: "I reviewed the selected rooms, advertised date and terms. These drafts still require publication and vacancy review.",
      terms: ["Public locality: " + location.address, "Rent: " + formatGroupMoney(inputs.rent), "Advertised date: " + inputs.date],
      rooms: selection, payload: prepareAdvertisementRequest(terms, targets, crypto.randomUUID()),
    };
  }

  const preview = await readPropertyGroupRooms(accessToken, id, signal, true);
  const candidates = upcomingCandidates(preview.rooms, group, inputs.date);
  if (!preview.complete || candidates.length < quantity) {
    const label = candidates.length === 1 ? " room meets" : " rooms meet";
    throw new Error("Only " + candidates.length + label + " the recorded tenancy and vacancy checks for this date. Review exceptions in Advanced management.");
  }
  const selection = candidates.slice(0, quantity);
  return {
    kind, summary: "Prepare " + quantity + (quantity === 1 ? " upcoming vacancy." : " upcoming vacancies."),
    confirmation: "I confirm the selected rooms can be offered from this date. Any current tenancy remains in place.",
    terms: ["Available from: " + inputs.date, "Rent: " + formatGroupMoney(group.terms.monthly_rent), "Open vacancies stay as recorded."],
    rooms: selection,
    payload: {
      client_request_id: crypto.randomUUID(), confirmed: true,
      defaults: { availability_date: inputs.date, monthly_rent: group.terms.monthly_rent },
      targets: selection.map((room) => ({
        rentable_space_id: room.rentable_space_id, listing_id: room.vacancy_preparation!.listing_id!,
        expected_room_version: room.vacancy_preparation!.room_version,
        expected_rental_state: room.vacancy_preparation!.reviewed_rental_state!,
      })),
    },
  };
}

export async function saveGroupPlan(plan: GroupPlan, accessToken: string, id: number, signal: AbortSignal): Promise<string> {
  switch (plan.kind) {
    case "add": {
      const result = await registerMyInventoryRooms(accessToken, id, plan.payload);
      if (validRoomRegistration(result, plan.payload, id)) return "Rooms registered.";
      break;
    }
    case "edit": {
      const result = await updateMyPropertyRoomDefaults(accessToken, id, plan.targets, plan.patch, signal);
      if (Array.isArray(result) && result.length === plan.targets.length
        && plan.targets.every((target) => result.some((room) => room.rentable_space_id === target.rentable_space_id))) return "Group defaults saved.";
      break;
    }
    case "advertise": {
      const { status, result } = await createMyBulkAdvertisementDrafts(accessToken, id, plan.payload, signal);
      if (isConfirmedAdvertisementResponse(status, result, id, plan.payload)) return "Advertisement drafts prepared.";
      break;
    }
    case "availability": {
      const result = await createMyUpcomingVacancies(accessToken, id, plan.payload, signal);
      if (validVacancyBatchResult(result, plan.payload, id)) return "Upcoming vacancies prepared.";
      break;
    }
  }
  throw new Error("The server returned an unexpected response.");
}
