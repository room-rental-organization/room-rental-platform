import { setQuerySession } from "./queryClient";
import { afterEach, describe, expect, it, vi } from "vitest";

import { getAdminAuditEvents } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("administrator audit API", () => {
  it("requests filtered events with the administrator access token", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      getAdminAuditEvents((setQuerySession("admin-token"), "admin-token"), {
        actor_user_id: 7,
        resource_type: "verification",
        limit: 25,
      }),
    ).resolves.toEqual([]);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/admin/audit-events?actor_user_id=7&resource_type=verification&limit=25",
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
    const requestHeaders = new Headers(fetchMock.mock.calls[0]?.[1]?.headers);
    expect(requestHeaders.get("Authorization")).toBe("Bearer admin-token");
  });
});
