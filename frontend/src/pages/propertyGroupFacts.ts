import {
  getMyInventoryRooms, type InventoryRoomRead, type RoomAdvertisementDefaults,
} from "../api";
import { advertisementRoomTypes } from "./advertisementDuplication";

export const MAX_GROUP_EDIT_ROOMS = 100;
const ROOM_PAGE_SIZE = 100;
const MAX_ROOM_PAGES = 10;

type GroupTerms = {
  room_type: NonNullable<RoomAdvertisementDefaults["room_type"]>;
  monthly_rent: string;
  deposit_amount: string;
  description: string;
  amenity_ids: number[];
};

export type RoomGroup = {
  key: string;
  name: string;
  terms: GroupTerms;
  rooms: InventoryRoomRead[];
};

function normalizedTerms(room: InventoryRoomRead): GroupTerms | null {
  const defaults = room.advertisement_defaults;
  const description = defaults?.description?.trim();
  if (!defaults?.room_type || !defaults.monthly_rent || defaults.deposit_amount == null || !description) return null;
  const monthlyRent = Number(defaults.monthly_rent);
  const deposit = Number(defaults.deposit_amount);
  if (!Number.isFinite(monthlyRent) || monthlyRent <= 0 || !Number.isFinite(deposit) || deposit < 0) return null;
  return {
    room_type: defaults.room_type,
    monthly_rent: monthlyRent.toFixed(2),
    deposit_amount: deposit.toFixed(2),
    description,
    amenity_ids: [...new Set(defaults.amenity_ids ?? [])].sort((first, second) => first - second),
  };
}

export function roomGroupKey(room: InventoryRoomRead): string | null {
  const terms = normalizedTerms(room);
  return terms ? JSON.stringify(terms) : null;
}

export function roomTypeName(type: GroupTerms["room_type"]): string {
  return advertisementRoomTypes.find(({ value }) => value === type)?.label ?? "Room";
}

export function groupRooms(rooms: InventoryRoomRead[]) {
  const groups = new Map<string, RoomGroup>();
  const sequence = new Map<string, number>();
  const ungrouped: InventoryRoomRead[] = [];
  for (const room of rooms) {
    const terms = normalizedTerms(room);
    if (!terms || room.membership_state !== "confirmed") {
      ungrouped.push(room);
      continue;
    }
    const key = JSON.stringify(terms);
    const existing = groups.get(key);
    if (existing) {
      existing.rooms.push(room);
      continue;
    }
    const ordinal = (sequence.get(terms.room_type) ?? 0) + 1;
    sequence.set(terms.room_type, ordinal);
    groups.set(key, { key, name: roomTypeName(terms.room_type) + " group " + ordinal, terms, rooms: [room] });
  }
  return { groups: [...groups.values()], ungrouped };
}

export function groupRoomCounts(rooms: InventoryRoomRead[]) {
  let occupied = 0;
  let vacant = 0;
  let advertised = 0;
  let upcoming = 0;
  let unconfirmed = 0;
  let hasManagementStatus = true;

  for (const { rental_state: state } of rooms) {
    const isOccupied = state?.current_occupancy === true;
    const isVacant = state?.confirmed_vacant === true;
    const isUpcoming = state?.active_vacancy?.status === "upcoming";
    if (typeof state?.confirmed_vacant !== "boolean" || typeof state.publicly_advertised !== "boolean") {
      hasManagementStatus = false;
    }
    if (isOccupied) occupied++;
    if (isVacant) vacant++;
    if (state?.publicly_advertised === true) advertised++;
    if (isUpcoming) upcoming++;
    if (!isOccupied && !isVacant) unconfirmed++;
  }

  return {
    total: rooms.length, occupied, upcoming,
    vacant: hasManagementStatus ? vacant : null,
    advertised: hasManagementStatus ? advertised : null,
    unconfirmed: hasManagementStatus ? unconfirmed : null,
  };
}

export async function readPropertyGroupRooms(
  accessToken: string, propertyId: number, signal: AbortSignal, vacancyPreparation = false,
): Promise<{ rooms: InventoryRoomRead[]; complete: boolean }> {
  const rooms: InventoryRoomRead[] = [];
  let cursor: number | null = null;
  for (let page = 0; page < MAX_ROOM_PAGES; page++) {
    const result = await getMyInventoryRooms(accessToken, {
      propertyId, archived: false, cursor, limit: ROOM_PAGE_SIZE, vacancyPreparation,
      managementStatus: !vacancyPreparation,
    }, signal);
    rooms.push(...result.items);
    if (result.next_cursor === null) return { rooms, complete: true };
    if (result.next_cursor <= (cursor ?? 0)) throw new Error("The room inventory could not be fully read.");
    cursor = result.next_cursor;
  }
  return { rooms, complete: false };
}

export function upcomingCandidates(rooms: InventoryRoomRead[], group: RoomGroup, date: string) {
  const memberIds = new Set(group.rooms.map((room) => room.rentable_space_id));
  return rooms.filter((room) => {
    const proof = room.vacancy_preparation;
    return memberIds.has(room.rentable_space_id) && roomGroupKey(room) === group.key
      && room.membership_state === "confirmed" && room.archived_at === null
      && proof?.eligible === true && proof.rentable_space_id === room.rentable_space_id
      && proof.listing_id !== null && proof.listing_id === room.listing_id && proof.room_version === room.row_version
      && !!proof.reviewed_rental_state && typeof proof.current_occupancy === "boolean" && proof.future_occupancy === false
      && proof.earliest_availability_date !== null && date >= proof.earliest_availability_date
      && date >= proof.as_of_date;
  });
}
