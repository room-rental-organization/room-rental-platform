import { setQuerySession } from "./queryClient";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  activateMyReadyToMoveParticipation,
  createMyTenantRentalProfile,
  getMyReadyToMoveStatus,
  pauseMyReadyToMoveParticipation,
  reactivateMyReadyToMoveParticipation,
  updateMyTenantRentalProfile,
  withdrawMyReadyToMoveParticipation,
} from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

const profileResponse = {
  profile_id: 14,
  minimum_budget: "3500.00",
  maximum_budget: "6500.00",
  preferred_room_type: "single_room",
  expected_move_in_date: "2026-12-01",
  expected_duration_months: 12,
  preferred_locations: [{ area_id: 3, name: "Central" }],
  required_amenities: ["Wi-Fi"],
  participation_status: "inactive",
  consent_version: null,
  consented_at: null,
  completeness: {
    percentage: 100,
    is_complete: true,
    missing_fields: [],
  },
  created_at: "2026-11-01T08:00:00",
  updated_at: "2026-11-01T08:00:00",
};

const statusResponse = {
  participation_status: "active",
  consent_version: "v1",
  consented_at: "2026-11-01T08:00:00",
  current_consent_version: "v1",
  consent_is_current: true,
};

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("tenant rental profile API", () => {
  it("creates and updates the authenticated tenant's reusable profile", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(profileResponse))
      .mockResolvedValueOnce(jsonResponse(profileResponse));
    vi.stubGlobal("fetch", fetchMock);

    await expect(createMyTenantRentalProfile((setQuerySession("tenant-token"), "tenant-token"))).resolves.toMatchObject({
      profile_id: 14,
      participation_status: "inactive",
    });
    await updateMyTenantRentalProfile((setQuerySession("tenant-token"), "tenant-token"), {
      minimum_budget: 3500,
      maximum_budget: 6500,
      preferred_room_type: "single_room",
      expected_move_in_date: "2026-12-01",
      expected_duration_months: 12,
      preferred_area_ids: [3],
      required_amenities: ["Wi-Fi"],
    });

    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/v1/users/me/rental-profile",
    );
    expect(fetchMock.mock.calls[0][1]).toMatchObject({
      method: "POST",
      headers: expect.any(Headers),
    });
    expect(
      new Headers(fetchMock.mock.calls[0][1]?.headers).get("Authorization"),
    ).toBe("Bearer tenant-token");
    expect(fetchMock.mock.calls[1][1]).toMatchObject({
      method: "PATCH",
      body: JSON.stringify({
        minimum_budget: 3500,
        maximum_budget: 6500,
        preferred_room_type: "single_room",
        expected_move_in_date: "2026-12-01",
        expected_duration_months: 12,
        preferred_area_ids: [3],
        required_amenities: ["Wi-Fi"],
      }),
    });
  });

  it("uses explicit consent for activation and authenticated lifecycle actions", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(statusResponse))
      .mockResolvedValueOnce(jsonResponse(statusResponse))
      .mockResolvedValueOnce(jsonResponse(statusResponse))
      .mockResolvedValueOnce(jsonResponse(statusResponse))
      .mockResolvedValueOnce(jsonResponse(statusResponse));
    vi.stubGlobal("fetch", fetchMock);

    await getMyReadyToMoveStatus((setQuerySession("tenant-token"), "tenant-token"));
    await activateMyReadyToMoveParticipation((setQuerySession("tenant-token"), "tenant-token"), "v1");
    await pauseMyReadyToMoveParticipation((setQuerySession("tenant-token"), "tenant-token"));
    await reactivateMyReadyToMoveParticipation((setQuerySession("tenant-token"), "tenant-token"));
    await withdrawMyReadyToMoveParticipation((setQuerySession("tenant-token"), "tenant-token"));

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/v1/users/me/ready-to-move",
      "/api/v1/users/me/ready-to-move/activate",
      "/api/v1/users/me/ready-to-move/pause",
      "/api/v1/users/me/ready-to-move/reactivate",
      "/api/v1/users/me/ready-to-move/withdraw",
    ]);
    expect(fetchMock.mock.calls[1][1]).toMatchObject({
      method: "POST",
      body: JSON.stringify({
        consent_accepted: true,
        consent_version: "v1",
      }),
    });
    for (const [, request] of fetchMock.mock.calls) {
      expect(new Headers(request?.headers).get("Authorization")).toBe(
        "Bearer tenant-token",
      );
    }
  });
});
