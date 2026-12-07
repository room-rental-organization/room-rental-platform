import { describe, expect, it } from "vitest";

import { ApiError } from "../api";
import {
  buildBulkRequest, describeBulkFailure, generatedRooms, normalizedRoom, validateRooms,
} from "./inventoryBulkRegistrationFields";
import { creationRequestIds } from "./inventoryRegistrationFields";

describe("bulk room declarations", () => {
  it("generates zero-padded names and references beginning at a configured number", () => {
    expect(generatedRooms(" Room ", "3", "8")).toEqual([
      { name: "Room 08", space_key: "room-08" },
      { name: "Room 09", space_key: "room-09" },
      { name: "Room 10", space_key: "room-10" },
    ]);
    expect(generatedRooms("Café Room", "1", "0")?.[0]).toEqual({ name: "Café Room 00", space_key: "cafe-room-00" });
    expect(generatedRooms("Room", "30", "1")).toHaveLength(30);
  });

  it.each([["", "1", "1"], ["Room", "0", "1"], ["Room", "31", "1"], ["Room", "1.5", "1"], ["Room", "1", "-1"],
    ["Room", "2", "9007199254740991"]])("rejects an invalid generator input (%s, %s, %s)", (prefix, quantity, start) => {
    expect(generatedRooms(prefix, quantity, start)).toBeNull();
  });

  it("validates manual rows by normalized physical reference without changing the declarations", () => {
    const rows = [
      { name: "Garden Room", space_key: " Garden-Room " },
      { name: "Other name", space_key: "garden-room" },
      { name: "", space_key: "garden--room" },
      { name: "Nul\x00", space_key: "Key" },
    ];
    expect(normalizedRoom(rows[0]).space_key).toBe("garden-room");
    expect(rows[0].space_key).toBe(" Garden-Room ");
    expect(validateRooms(rows).map(({ indices, field }) => [indices, field])).toEqual([
      [[2], "name"], [[2], "space_key"], [[3], "name"], [[3], "space_key"], [[0, 1], "space_key"],
    ]);
  });

  it("enforces server lengths using Unicode code points for the room name", () => {
    expect(validateRooms([{ name: "𐐀".repeat(150), space_key: "a".repeat(64) }])).toEqual([]);
    expect(validateRooms([{ name: "𐐀".repeat(151), space_key: "a".repeat(65) }])).toHaveLength(2);
  });

  it("preserves IDs for unchanged normalized declarations and allocates a new ID for a corrected row", () => {
    let next = 0;
    const allocator = () => creationRequestIds(() => "request-" + ++next).forPayload;
    const first = { name: "Garden Room", space_key: "garden-room", requestId: allocator() };
    const second = { name: "Room 02", space_key: "room-02", requestId: allocator() };
    const original = buildBulkRequest([first, second]);
    expect(original.confirmed).toBe(true);
    expect(buildBulkRequest([{ ...first, space_key: " GARDEN-ROOM " }, second])).toEqual(original);
    expect(buildBulkRequest([second, { ...first, name: "North Room" }]).rooms.map((room) => room.client_request_id))
      .toEqual([original.rooms[1].client_request_id, "request-3"]);
  });
});

describe("bulk registration recovery", () => {
  it("maps physical conflicts and FastAPI errors to the submitted row and field", () => {
    const conflict = new ApiError("conflict", 409, null, {
      code: "bulk_registration_conflict",
      issues: [
        { code: "space_key_conflict", item_indices: [1, 3], message: "fixture" },
        { code: "client_request_id_conflict", item_indices: [4], message: "fixture" },
      ],
    });
    expect(describeBulkFailure(conflict, false)).toMatchObject({
      uncertain: false,
      issues: [{ indices: [1, 3], field: "space_key" }, { indices: [4] }],
    });
    const validation = new ApiError("invalid", 422, null, [
      { loc: ["body", "rooms", 2, "name"], msg: "Fixture field error", type: "value_error" },
      { loc: ["body", "rooms"], msg: "Fixture batch error", type: "value_error" },
    ]);
    expect(describeBulkFailure(validation, false).issues).toEqual([
      { indices: [2], field: "name", message: "Fixture field error" },
      { indices: [], field: undefined, message: "Fixture batch error" },
    ]);
  });

  it("requires inventory verification for mixed replay, with the affected rows identified", () => {
    const mixed = new ApiError("mixed", 409, null, {
      code: "bulk_registration_conflict",
      issues: [{ code: "mixed_replay", item_indices: [0], message: "fixture" }],
    });
    expect(describeBulkFailure(mixed, false)).toMatchObject({
      uncertain: true, verify: true, issues: [{ indices: [0] }],
    });
  });

  it.each([new TypeError("offline"), new ApiError("unavailable", 503)])("allows only exact retry on transient failure", (error) => {
    expect(describeBulkFailure(error, false)).toMatchObject({ uncertain: true, verify: false, signIn: false });
  });

  it.each([401, 403, 404, 409, 422])("keeps %s from unlocking a previously uncertain request", (status) => {
    expect(describeBulkFailure(new ApiError("rejected", status), true)).toMatchObject({ uncertain: true, verify: true });
    expect(describeBulkFailure(new ApiError("rejected", status), false)).toMatchObject({ uncertain: false, signIn: status === 401 });
  });
});

