import { setQuerySession } from "./queryClient";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  getMyNotificationPreferences,
  getMyNotificationHistory,
  getMyUnreadNotificationCount,
  markAllNotificationsRead,
  updateMyNotificationPreference,
  updateMyNotificationSchedule,
} from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("notification channel API", () => {
  it("requests paginated notification history for the current user", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [],
          total: 0,
          limit: 10,
          offset: 20,
          has_more: false,
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      getMyNotificationHistory((setQuerySession("token"), "token"), 10, 20),
    ).resolves.toMatchObject({ total: 0, offset: 20, has_more: false });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/users/me/notifications/history?limit=10&offset=20",
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
  });

  it("retrieves the unread count and marks all notifications read", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ unread_count: 3 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            updated_count: 3,
            read_at: "2026-12-01T10:00:00",
          }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getMyUnreadNotificationCount((setQuerySession("token"), "token"))).resolves.toEqual({
      unread_count: 3,
    });
    await expect(markAllNotificationsRead((setQuerySession("token"), "token"))).resolves.toMatchObject({
      updated_count: 3,
    });
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/v1/users/me/notifications/read-all",
    );
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: "PATCH" });
  });

  it("loads account preferences and records explicit consent on enable", async () => {
    const preferenceResponse = {
      settings: [],
      email_supported: false,
      frequency_supported: true,
      frequency: "immediate",
      delivery_schedule: {
        timezone: "UTC",
        saved_search_frequency: "immediate",
        quiet_hours_enabled: false,
        quiet_hours_start: null,
        quiet_hours_end: null,
      },
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify(preferenceResponse), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(preferenceResponse), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getMyNotificationPreferences((setQuerySession("token"), "token"))).resolves.toEqual(
      preferenceResponse,
    );
    await expect(
      updateMyNotificationPreference(
        "token",
        "vacancy_match",
        "whatsapp",
        true,
      ),
    ).resolves.toEqual(preferenceResponse);

    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/v1/users/me/notification-preferences",
    );
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/v1/users/me/notification-preferences/vacancy_match/whatsapp",
    );
    expect(fetchMock.mock.calls[1][1]).toMatchObject({
      method: "PUT",
      body: JSON.stringify({ enabled: true, consent_accepted: true }),
    });
  });

  it("saves timezone, digest frequency, and quiet-hours preferences", async () => {
    const schedule = {
      timezone: "Africa/Johannesburg",
      saved_search_frequency: "daily" as const,
      quiet_hours_enabled: true,
      quiet_hours_start: "22:00",
      quiet_hours_end: "07:00",
    };
    const response = {
      settings: [],
      email_supported: false,
      frequency_supported: true,
      frequency: "daily",
      delivery_schedule: schedule,
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(response), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      updateMyNotificationSchedule((setQuerySession("token"), "token"), schedule),
    ).resolves.toEqual(response);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/users/me/notification-schedule",
      expect.objectContaining({
        method: "PUT",
        body: JSON.stringify(schedule),
      }),
    );
  });
});
