import { setQuerySession } from "./queryClient";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createVacancy,
  fillMyVacancy,
  getMyVacancies,
  getMyRentalProfileMatches,
  getMyVacancyMatches,
  getMyVacancyEvents,
  getMyVacancySummary,
  getListingVacancyHistory,
  cancelVacancy,
  openVacancy,
  pauseVacancy,
  resumeVacancy,
  updateMyVacancy,
} from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("vacancy API integration", () => {
  it("creates a vacancy for the existing listing", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          vacancy_id: 21,
          listing_id: 12,
          availability_date: "2026-12-15",
          monthly_rent: "4500.00",
          status: "upcoming",
          expires_at: null,
          completed_at: null,
          created_at: "2026-12-01T08:00:00",
          updated_at: "2026-12-01T08:00:00",
        }),
        {
          status: 201,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const vacancy = await createVacancy((setQuerySession("token"), "token"), 12, {
      availability_date: "2026-12-15",
      monthly_rent: 4500,
    });

    expect(vacancy.status).toBe("upcoming");
    expect(vacancy.listing_id).toBe(12);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/listings/12/vacancies",
      expect.objectContaining({
        method: "POST",
        headers: expect.any(Headers),
        body: JSON.stringify({
          availability_date: "2026-12-15",
          monthly_rent: 4500,
        }),
      }),
    );
  });

  it("opens a created vacancy explicitly", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          vacancy_id: 21,
          listing_id: 12,
          availability_date: "2026-12-15",
          monthly_rent: "4500.00",
          status: "open",
          expires_at: null,
          completed_at: null,
          created_at: "2026-12-01T08:00:00",
          updated_at: "2026-12-01T08:00:00",
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const vacancy = await openVacancy((setQuerySession("token"), "token"), 21);

    expect(vacancy.status).toBe("open");
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/v1/users/me/vacancies/21/open",
    );
  });

  it("updates an existing vacancy through the landlord endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          vacancy_id: 21,
          listing_id: 12,
          availability_date: "2026-12-20",
          monthly_rent: "4700.00",
          status: "open",
          expires_at: null,
          completed_at: null,
          created_at: "2026-12-01T08:00:00",
          updated_at: "2026-12-01T09:00:00",
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      updateMyVacancy((setQuerySession("token"), "token"), 21, {
        availability_date: "2026-12-20",
        monthly_rent: 4700,
      }),
    ).resolves.toMatchObject({
      vacancy_id: 21,
      availability_date: "2026-12-20",
      monthly_rent: "4700.00",
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/users/me/vacancies/21",
      expect.objectContaining({
        method: "PATCH",
        headers: expect.any(Headers),
        body: JSON.stringify({
          availability_date: "2026-12-20",
          monthly_rent: 4700,
        }),
      }),
    );
  });

  it("retrieves vacancy history for the existing room", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response("[]", {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    await expect(getListingVacancyHistory((setQuerySession("token"), "token"), 12)).resolves.toEqual([]);
  });

  it("retrieves event history using the authenticated landlord endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify([
          {
            event_id: 91,
            vacancy_id: 21,
            event_type: "opened",
            previous_status: "upcoming",
            new_status: "open",
            actor_type: "user",
            actor_user_id: 8,
            actor_name: "Landlord",
            occurred_at: "2026-12-01T08:00:00",
            event_metadata: null,
          },
        ]),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getMyVacancyEvents((setQuerySession("token"), "token"), 21)).resolves.toMatchObject([
      {
        event_type: "opened",
        previous_status: "upcoming",
        new_status: "open",
        actor_name: "Landlord",
      },
    ]);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/users/me/vacancies/21/events",
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
  });

  it("retrieves vacancy matches using bounded pagination", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [],
          total: 0,
          limit: 10,
          offset: 5,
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
      getMyVacancyMatches((setQuerySession("token"), "token"), 21, 10, 5),
    ).resolves.toMatchObject({
      items: [],
      total: 0,
      limit: 10,
      offset: 5,
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/users/me/vacancies/21/matches?limit=10&offset=5",
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
  });

  it("retrieves the authenticated tenant's suitable vacancies", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [
            {
              vacancy_id: 21,
              listing_id: 12,
              room_title: "Garden room",
              area_name: "Central",
              monthly_rent: "4500.00",
              availability_date: "2026-12-15",
              room_type: "single_room",
              compatibility_score: "95.00",
              criteria: [
                {
                  criterion: "budget",
                  points_awarded: "30.00",
                  maximum_points: 30,
                  explanation: "Rent is within budget.",
                },
              ],
              eligibility_explanations: ["The vacancy is eligible."],
            },
          ],
          total: 1,
          limit: 10,
          offset: 5,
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
      getMyRentalProfileMatches((setQuerySession("tenant-token"), "tenant-token"), 10, 5),
    ).resolves.toMatchObject({
      items: [
        {
          vacancy_id: 21,
          compatibility_score: "95.00",
          criteria: [{ criterion: "budget" }],
        },
      ],
      total: 1,
      limit: 10,
      offset: 5,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/users/me/rental-profile/matches?limit=10&offset=5",
      expect.objectContaining({
        headers: expect.any(Headers),
      }),
    );
  });

  it("retrieves landlord vacancies and records occupancy atomically", async () => {
    const completion = {
      vacancy: {
        vacancy_id: 21,
        listing_id: 12,
        availability_date: "2026-12-15",
        monthly_rent: "4500.00",
        status: "filled",
        expires_at: null,
        completed_at: "2026-12-15T08:00:00",
        created_at: "2026-12-01T08:00:00",
        updated_at: "2026-12-15T08:00:00",
      },
      occupancy: {
        occupancy_id: 31,
        vacancy_id: 21,
        listing_id: 12,
        tenant_id: 7,
        move_in_date: "2026-12-15",
        move_out_date: null,
        monthly_rent: "4500.00",
        created_at: "2026-12-15T08:00:00",
        updated_at: "2026-12-15T08:00:00",
      },
      closed_enquiry_count: 2,
      unsuccessful_lead_count: 1,
      unlinked_enquiry_count: 1,
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify([completion.vacancy]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(completion), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getMyVacancies((setQuerySession("token"), "token"))).resolves.toHaveLength(1);
    await expect(
      fillMyVacancy((setQuerySession("token"), "token"), 21, {
        tenant_id: 7,
        move_in_date: "2026-12-15",
        lead_id: 45,
      }),
    ).resolves.toMatchObject({
      vacancy: { status: "filled" },
      occupancy: { tenant_id: 7 },
      unlinked_enquiry_count: 1,
    });

    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/users/me/vacancies");
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/v1/users/me/vacancies/21/fill",
    );
    expect(fetchMock.mock.calls[1][1]).toMatchObject({
      method: "POST",
      body: JSON.stringify({
        tenant_id: 7,
        move_in_date: "2026-12-15",
        lead_id: 45,
      }),
    });
  });

  it("retrieves lifecycle counts and performs permitted status actions", async () => {
    const responseFor = (status: string) =>
      new Response(
        JSON.stringify({
          vacancy_id: 21,
          listing_id: 12,
          availability_date: "2026-12-15",
          monthly_rent: "4500.00",
          status,
          expires_at: null,
          completed_at: status === "cancelled" ? "2026-12-01T08:00:00" : null,
          created_at: "2026-12-01T08:00:00",
          updated_at: "2026-12-01T08:00:00",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (input.endsWith("/summary")) {
        return new Response(
          JSON.stringify({
            total_vacancies: 1,
            upcoming: 0,
            open: 1,
            paused: 0,
            filled: 0,
            cancelled: 0,
            expired: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (input.endsWith("/pause")) return responseFor("paused");
      if (input.endsWith("/resume")) return responseFor("open");
      return responseFor("cancelled");
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(getMyVacancySummary((setQuerySession("token"), "token"))).resolves.toMatchObject({
      open: 1,
      total_vacancies: 1,
    });
    await expect(pauseVacancy((setQuerySession("token"), "token"), 21)).resolves.toMatchObject({
      status: "paused",
    });
    await expect(resumeVacancy((setQuerySession("token"), "token"), 21)).resolves.toMatchObject({
      status: "open",
    });
    await expect(cancelVacancy((setQuerySession("token"), "token"), 21)).resolves.toMatchObject({
      status: "cancelled",
    });

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/v1/users/me/vacancies/summary",
      "/api/v1/users/me/vacancies/21/pause",
      "/api/v1/users/me/vacancies/21/resume",
      "/api/v1/users/me/vacancies/21/cancel",
    ]);
  });
});
