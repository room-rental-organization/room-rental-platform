import { ApiError, getMyListings, type InventoryRoom } from "../api";
import type { Listing, ListingCreateRequest } from "../types/listing";

export const advertisementRoomTypes = [
  { value: "single_room", label: "Single room" },
  { value: "shared_room", label: "Shared room" },
  { value: "bachelor_flat", label: "Bachelor flat" },
  { value: "self_contained", label: "Self-contained" },
] as const;

export function isRoomType(value: string): value is ListingCreateRequest["room_type"] {
  return advertisementRoomTypes.some((type) => type.value === value);
}

const supportedAmenities = new Set(["Wi-Fi", "Parking", "Furnished", "Laundry"]);

export function isSupportedAdvertisementAmenity(name: string) {
  return supportedAmenities.has(name);
}

export function isAdvertisementSource(listing: Pick<Listing, "status">) {
  return listing.status === "draft" || listing.status === "active";
}

export function projectAdvertisementSource(listing: Listing) {
  if (!isAdvertisementSource(listing)) return null;
  return {
    id: listing.listing_id,
    label: listing.title,
    status: listing.status,
    suggestions: {
      description: listing.description,
      roomType: isRoomType(listing.room_type) ? listing.room_type : "" as const,
      monthlyRent: String(listing.monthly_rent),
      depositAmount: String(listing.deposit_amount),
      amenities: [...new Set(listing.amenities.filter(isSupportedAdvertisementAmenity))],
    },
  };
}

export async function readAdvertisementSources(accessToken: string, signal: AbortSignal) {
  return (await getMyListings(accessToken, signal)).flatMap((listing) => {
    const source = projectAdvertisementSource(listing);
    return source === null ? [] : [source];
  });
}

export function isEligibleAdvertisementRoom(room: InventoryRoom) {
  return room.property_id !== null && room.membership_state === "confirmed"
    && room.archived_at === null && room.listing_id === null;
}

export function requiresAdvertisementVerification(error: unknown) {
  return !(error instanceof ApiError) || [408, 409].includes(error.statusCode) || error.statusCode >= 500;
}

