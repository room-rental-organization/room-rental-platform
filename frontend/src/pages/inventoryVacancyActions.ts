import { ApiError, type InventoryRoomRead } from "../api";
import { createAdvertPath, draftListingPath, focusedVacancyPath, inventoryRoomPath, listingManagementPath } from "./inventoryRoutes";

export type RoomVacancyAction =
  | { kind: "link"; label: string; href: string }
  | { kind: "create"; label: string };

export function canCreateQuickVacancy(room: InventoryRoomRead, propertyActive: boolean): boolean {
  const state = room.rental_state;
  return propertyActive && room.archived_at === null && room.membership_state === "confirmed"
    && room.property_id !== null && room.listing_id !== null && state?.listing_status === "active"
    && !state.reconciliation_required && state.active_vacancy === null
    && typeof state.current_occupancy === "boolean" && typeof state.future_occupancy === "boolean";
}

export function roomVacancyAction(room: InventoryRoomRead, propertyActive: boolean): RoomVacancyAction {
  const state = room.rental_state;
  const listing = room.listing_id;
  const review = (label: string): RoomVacancyAction => ({
    kind: "link", label, href: listing === null ? "/landlord/rooms" : listingManagementPath(listing),
  });

  if (!propertyActive || room.archived_at !== null) return review(listing === null ? "View listings" : "View listing");
  if (room.membership_state === "provisional") {
    return { kind: "link", label: "Assign to property", href: inventoryRoomPath(room.rentable_space_id) + "/assign" };
  }
  if (state?.reconciliation_required) return review("Review rental records");
  if (listing === null) {
    return { kind: "link", label: "Create advertisement", href: createAdvertPath(room.rentable_space_id) };
  }
  if (state?.listing_status === "draft") {
    return { kind: "link", label: "Continue draft", href: draftListingPath(listing) };
  }
  if (state?.listing_status !== "active") return review("Review listing status");
  if (room.property_id !== null && state.active_vacancy !== null) {
    const vacancy = state.active_vacancy;
    return {
      kind: "link",
      label: vacancy.status === "paused" ? "Review paused vacancy" : "Manage " + vacancy.status + " vacancy",
      href: focusedVacancyPath(vacancy.vacancy_id, room.property_id),
    };
  }
  if (canCreateQuickVacancy(room, propertyActive)) return { kind: "create", label: "Create vacancy" };
  return review("Review rental records");
}

export function vacancyError(error: unknown): string {
  if (!(error instanceof ApiError)) return "We could not confirm the request. Check the latest vacancy state before retrying.";
  switch (error.statusCode) {
    case 401: return "Your session expired. Sign in again to continue.";
    case 403: return "You do not have permission to manage this vacancy.";
    case 404: return "This room or vacancy is no longer available to your account.";
    case 409: case 412: return error.message;
    case 422: return "Check the selected room, availability date and rental terms before trying again.";
    default: return "Vacancy service is temporarily unavailable. Check the latest state before retrying.";
  }
}

