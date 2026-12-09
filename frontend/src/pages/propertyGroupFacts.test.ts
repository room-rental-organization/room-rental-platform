import { describe, expect, it } from "vitest";
import type { InventoryRoomRead } from "../api";
import { groupRoomCounts, groupRooms, upcomingCandidates } from "./propertyGroupFacts";

function room(id: number, patch: Partial<InventoryRoomRead> = {}): InventoryRoomRead {
  return {
    rentable_space_id: id, property_id: 1, name: "Room " + id, kind: "unit", space_key: "room-" + id,
    listing_id: null, archived_at: null, created_at: "", updated_at: "", row_version: 1, membership_state: "confirmed",
    advertisement_defaults: { room_type: "single_room", monthly_rent: "3000", deposit_amount: "0", description: "Room with shared kitchen", amenity_ids: [2, 1] },
    rental_state: {
      as_of_date: "2030-02-01", listing_status: null, active_vacancy: null, current_occupancy: null, future_occupancy: null,
      confirmed_vacant: false, publicly_advertised: false, reconciliation_required: false, reconciliation_reasons: [],
    },
    ...patch,
  };
}

describe("property accommodation groups", () => {
  it.each([5, 20, 50, 100])("keeps %s independent rooms together when their normalized defaults match", (size) => {
    const rooms = Array.from({ length: size }, (_, index) => {
      const item = room(index + 1);
      if (index % 2) item.advertisement_defaults = { ...item.advertisement_defaults, monthly_rent: "3000.00", amenity_ids: [1, 2] };
      return item;
    });
    const { groups, ungrouped } = groupRooms(rooms);
    expect(groups).toHaveLength(1);
    expect(groups[0].rooms.map(({ rentable_space_id }) => rentable_space_id)).toEqual(rooms.map(({ rentable_space_id }) => rentable_space_id));
    expect(ungrouped).toEqual([]);
    expect(groupRoomCounts(rooms)).toMatchObject({ total: size, vacant: 0, unconfirmed: size });
  });

  it("separates different descriptions, prices, deposits, room types and amenities and leaves incomplete rooms ungrouped", () => {
    const changed = [
      { description: "Different room" }, { monthly_rent: "3100" }, { deposit_amount: "1" },
      { room_type: "shared_room" as const }, { amenity_ids: [1] },
    ].map((patch, index) => room(index + 2, { advertisement_defaults: { ...room(1).advertisement_defaults, ...patch } }));
    const { groups, ungrouped } = groupRooms([room(1), ...changed, room(8, { advertisement_defaults: null })]);
    expect(groups).toHaveLength(6);
    expect(ungrouped.map(({ rentable_space_id }) => rentable_space_id)).toEqual([8]);
  });

  it("keeps current rental status unconfirmed when only an upcoming opening is recorded", () => {
    const fixture = room(1);
    fixture.rental_state = {
      ...fixture.rental_state!,
      active_vacancy: { vacancy_id: 1, status: "upcoming", availability_date: "2030-03-01", expires_at: null },
    };
    expect(groupRoomCounts([fixture])).toMatchObject({ vacant: 0, upcoming: 1, unconfirmed: 1 });
  });

  it("requires a fresh eligibility token and recorded tenancy evidence for automatic upcoming openings", () => {
    const [group] = groupRooms([room(1), room(2), room(3)]).groups;
    const preview = {
      rentable_space_id: 1, listing_id: 9, room_version: 1, as_of_date: "2030-02-01", eligible: true,
      reasons: [], publication_gate: true, active_vacancy: null, current_occupancy: true, future_occupancy: false,
      earliest_availability_date: "2030-02-03", legacy_visibility_impact: false, reviewed_rental_state: "fixture",
    };
    const reviewed = [
      room(1, { listing_id: 9, vacancy_preparation: preview }),
      room(2, { listing_id: 10, vacancy_preparation: { ...preview, rentable_space_id: 2, listing_id: 10, current_occupancy: null } }),
      room(3, { listing_id: 11, vacancy_preparation: { ...preview, rentable_space_id: 3, listing_id: 11, future_occupancy: true } }),
    ];
    expect(upcomingCandidates(reviewed, group, "2030-02-02")).toEqual([]);
    expect(upcomingCandidates(reviewed, group, "2030-02-03").map(({ rentable_space_id }) => rentable_space_id)).toEqual([1]);
  });
});
