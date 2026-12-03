import { setQuerySession } from "./queryClient";
import { afterEach, describe, expect, it, vi } from "vitest";

import { getAdminTenantJourneyAnalytics } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("tenant journey analytics API", () => {
  it("requests aggregate funnel data with filters and admin authentication", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    setQuerySession("admin-token");
    await getAdminTenantJourneyAnalytics(
      "admin-token",
      "2026-01-01",
      "2026-01-31",
      "monthly",
    );

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/admin/analytics/tenant-journey?start_date=2026-01-01&end_date=2026-01-31&grain=monthly",
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
    const options = fetchMock.mock.calls[0][1] as RequestInit;
    expect(new Headers(options.headers).get("Authorization")).toBe(
      "Bearer admin-token",
    );
  });
});
