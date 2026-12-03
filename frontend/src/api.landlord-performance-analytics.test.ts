import { afterEach, describe, expect, it, vi } from "vitest";

import { getLandlordPerformanceAnalytics } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("landlord performance analytics API", () => {
  it("requests date-filtered landlord or listing metrics with authentication", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getLandlordPerformanceAnalytics("landlord-token", {
      start_date: "2026-03-01",
      end_date: "2026-03-31",
      grain: "monthly",
      listing_id: 12,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/users/me/performance-analytics?start_date=2026-03-01&end_date=2026-03-31&grain=monthly&listing_id=12",
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
    const options = fetchMock.mock.calls[0][1] as RequestInit;
    expect(new Headers(options.headers).get("Authorization")).toBe(
      "Bearer landlord-token",
    );
  });

  it("requests property scope through an owned room reference", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getLandlordPerformanceAnalytics("landlord-token", {
      start_date: "2026-03-01",
      end_date: "2026-03-31",
      grain: "monthly",
      property_listing_id: 12,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/users/me/performance-analytics?start_date=2026-03-01&end_date=2026-03-31&grain=monthly&property_listing_id=12",
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
  });
});
