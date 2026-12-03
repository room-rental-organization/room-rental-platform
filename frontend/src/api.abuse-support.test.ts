import { setQuerySession } from "./queryClient";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createSupportCase,
  getAdminAbuseIndicators,
  updateAdminAbuseIndicator,
} from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("abuse monitoring and support APIs", () => {
  it("submits a support request with its category and authenticated ownership", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ case_id: 14 }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      createSupportCase((setQuerySession("token"), "token"), {
        category: "verification_problem",
        subject: "Verification help",
        details: "I need help with account verification.",
      }),
    ).resolves.toMatchObject({ case_id: 14 });

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/support/cases",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          category: "verification_problem",
          subject: "Verification help",
          details: "I need help with account verification.",
        }),
        headers: expect.any(Headers),
      }),
    );
    const request = fetchMock.mock.calls[0][1] as RequestInit;
    expect(new Headers(request.headers).get("Authorization")).toBe("Bearer token");
  });

  it("fetches indicators using filters and records a reasoned outcome", async () => {
    const fetchMock = vi.fn().mockImplementation(
      () => Promise.resolve(new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getAdminAbuseIndicators((setQuerySession("token"), "token"), {
      status: "investigating",
      signal_type: "failed_authentication",
    });
    await updateAdminAbuseIndicator(
      "token",
      22,
      "false_positive",
      "Reviewed and expected.",
    );

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/v1/admin/abuse-indicators?status=investigating&signal_type=failed_authentication",
      expect.objectContaining({ headers: expect.any(Headers) }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/v1/admin/abuse-indicators/22/status",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({
          status: "false_positive",
          note: "Reviewed and expected.",
        }),
      }),
    );
  });
});
