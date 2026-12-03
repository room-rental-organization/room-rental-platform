import { setQuerySession } from "./queryClient";
import { afterEach, describe, expect, it, vi } from "vitest";

import { getAdminReports } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("admin report queue API", () => {
  it("encodes status, category, priority, and search filters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      getAdminReports((setQuerySession("token"), "token"), "under_review", {
        reason: "suspicious_payment_request",
        priority: "urgent",
        query: "payment request",
      }),
    ).resolves.toEqual([]);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/admin/reports?status=under_review&reason=suspicious_payment_request&priority=urgent&query=payment+request",
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
  });
});
