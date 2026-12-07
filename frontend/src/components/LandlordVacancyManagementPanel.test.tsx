import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type {
  Vacancy,
  VacancyLifecycleEvent,
  VacancyMatchPage,
} from "../api";
import type { Listing } from "../types/listing";
import LandlordVacancyManagementPanel, {
  getEligibleVacancyListings,
  VacancyCard,
  VacancyLifecycleHistory,
  VacancyMatchResults,
} from "./LandlordVacancyManagementPanel";

const listing: Listing = {
  listing_id: 12,
  area_id: 3,
  area_name: "Central",
  title: "Garden room",
  description: "A private room",
  room_type: "single_room",
  monthly_rent: 4200,
  deposit_amount: 4200,
  address: "10 Main Road",
  date_available: "2026-12-01",
  status: "active",
  availability_status: "available",
  created_at: "2026-10-01T08:00:00",
  photos: [],
  amenities: [],
};

function vacancy(status: Vacancy["status"]): Vacancy {
  return {
    vacancy_id: 21,
    listing_id: 12,
    availability_date: "2026-12-15",
    monthly_rent: "4500.00",
    status,
    expires_at: status === "expired" ? "2026-12-20T08:00:00" : null,
    completed_at:
      status === "filled" || status === "cancelled" || status === "expired"
        ? "2026-12-20T08:00:00"
        : null,
    created_at: "2026-12-01T08:00:00",
    updated_at: "2026-12-20T08:00:00",
  };
}

const openedEvent: VacancyLifecycleEvent = {
  event_id: 91,
  vacancy_id: 21,
  event_type: "opened",
  previous_status: "upcoming",
  new_status: "open",
  actor_type: "user",
  actor_user_id: 8,
  actor_name: "Landlord User",
  occurred_at: "2026-12-01T08:00:00",
  event_metadata: null,
};

const vacancyMatches: VacancyMatchPage = {
  items: [
    {
      compatibility_score: "100.00",
      profile: {
        preferred_locations: ["Central"],
        minimum_budget: "4000.00",
        maximum_budget: "5000.00",
        preferred_room_type: "single_room",
        expected_move_in_date: "2026-12-15",
        expected_duration_months: 12,
        required_amenities: ["Parking"],
      },
      tenant_trust: {
        phone_status: "verified",
        phone_confirmed_at: "2026-11-30T08:00:00Z",
        identity_status: "expired",
        identity_confirmed_at: "2025-01-01T08:00:00Z",
        verification_disclaimer:
          "Checks do not guarantee that a person is risk-free.",
      },
      eligibility_explanations: [
        "All required amenities are available.",
        "Tenant has current Ready-to-Move consent and participation.",
      ],
      criteria: [
        {
          criterion: "location",
          points_awarded: "35.00",
          maximum_points: 35,
          explanation: "Location matches one of the tenant's preferred areas.",
        },
        {
          criterion: "budget",
          points_awarded: "30.00",
          maximum_points: 30,
          explanation: "Monthly rent is within the tenant's budget.",
        },
        {
          criterion: "accommodation_type",
          points_awarded: "20.00",
          maximum_points: 20,
          explanation: "Accommodation type matches.",
        },
        {
          criterion: "move_in_date",
          points_awarded: "15.00",
          maximum_points: 15,
          explanation: "Available date matches the expected move-in date.",
        },
      ],
    },
  ],
  total: 1,
  limit: 20,
  offset: 0,
  has_more: false,
};

describe("Landlord vacancy management components", () => {
  it("only offers active rooms without an upcoming, open, or paused vacancy", () => {
    const activeStatuses = [
      "upcoming",
      "open",
      "paused",
      "filled",
      "cancelled",
      "expired",
    ] as const;
    const listings = [
      listing,
      { ...listing, listing_id: 13, status: "draft" as const },
      ...activeStatuses.map((_, index) => ({
        ...listing,
        listing_id: 14 + index,
      })),
    ];
    const vacancies = activeStatuses.map((status, index) => ({
      ...vacancy(status),
      listing_id: 14 + index,
    }));

    expect(
      getEligibleVacancyListings(listings, vacancies, true).map(
        (eligibleListing) => eligibleListing.listing_id,
      ),
    ).toEqual([12, 17, 18, 19]);
    expect(getEligibleVacancyListings(listings, vacancies, false)).toEqual([]);
  });

  it("shows room details, status, rent, date, and vacancy actions", () => {
    const markup = renderToStaticMarkup(
      <VacancyCard
        accessToken="token"
        enquiryCount={3}
        focusMatches={false}
        isUpdating={false}
        listing={listing}
        onCancel={vi.fn()}
        onEdit={vi.fn()}
        onFill={vi.fn()}
        onOpen={vi.fn()}
        onPause={vi.fn()}
        onResume={vi.fn()}
        vacancy={vacancy("open")}
      />,
    );

    expect(markup).toContain("Garden room");
    expect(markup).toContain("Central · 10 Main Road");
    expect(markup).toMatch(/R\s*4\s*500,00/);
    expect(markup).toContain("Open");
    expect(markup).toContain("3");
    expect(markup).toContain("Mark as filled");
    expect(markup).toContain("Edit vacancy");
    expect(markup).toContain("Pause");
    expect(markup).toContain("Cancel vacancy");
    expect(markup).toContain("Ready-to-Move tenant matches");
    expect(markup).toContain("not enquiries, accepted tenants");
  });

  it("preserves filled record details without offering active actions", () => {
    const markup = renderToStaticMarkup(
      <VacancyCard
        accessToken="token"
        enquiryCount={2}
        focusMatches={false}
        isUpdating={false}
        listing={listing}
        onCancel={vi.fn()}
        onEdit={vi.fn()}
        onFill={vi.fn()}
        onOpen={vi.fn()}
        onPause={vi.fn()}
        onResume={vi.fn()}
        vacancy={vacancy("filled")}
      />,
    );

    expect(markup).toContain("Filled");
    expect(markup).toContain("Lifecycle history");
    expect(markup).not.toContain("Edit vacancy");
    expect(markup).not.toContain("Cancel vacancy");
    expect(markup).not.toContain("Mark as filled");
  });

  it.each([
    ["upcoming", "Open vacancy", "Pause"],
    ["paused", "Resume", "Pause"],
    ["cancelled", null, "Cancel vacancy"],
    ["expired", null, "Cancel vacancy"],
  ] as const)(
    "shows status-appropriate actions for %s vacancies",
    (status, expectedAction, actionNotShown) => {
      const markup = renderToStaticMarkup(
        <VacancyCard
          accessToken="token"
          enquiryCount={0}
          focusMatches={false}
          isUpdating={false}
          listing={listing}
          onCancel={vi.fn()}
          onEdit={vi.fn()}
          onFill={vi.fn()}
          onOpen={vi.fn()}
          onPause={vi.fn()}
          onResume={vi.fn()}
          vacancy={vacancy(status)}
        />,
      );

      if (expectedAction === null) {
        expect(markup).not.toContain("Cancel vacancy");
        expect(markup).not.toContain("Open vacancy");
      } else {
        expect(markup).toContain(expectedAction);
      }
      expect(markup).not.toContain(`>${actionNotShown}</button>`);
    },
  );

  it("renders a loading state while the landlord's vacancy data is fetched", () => {
    const markup = renderToStaticMarkup(
      <LandlordVacancyManagementPanel
        accessToken="token"
        contactRequests={[]}
        contactRequestError={null}
        isLoadingContactRequests
        isLoadingListings={false}
        listings={[listing]}
        onMarkVacant={vi.fn()}
        onEditVacancy={vi.fn()}
        onVacancyChanged={vi.fn(async () => undefined)}
        refreshVersion={0}
      />,
    );

    expect(markup).toContain("Vacancy records");
    expect(markup).toContain("Loading your vacancy records");
  });

  it("shows loading, unavailable-history, error, and recorded event states", () => {
    const loadingMarkup = renderToStaticMarkup(
      <VacancyLifecycleHistory
        error={null}
        events={null}
        isLoading
      />,
    );
    const emptyMarkup = renderToStaticMarkup(
      <VacancyLifecycleHistory
        error={null}
        events={[]}
        isLoading={false}
      />,
    );
    const errorMarkup = renderToStaticMarkup(
      <VacancyLifecycleHistory
        error="Request failed"
        events={null}
        isLoading={false}
      />,
    );
    const eventsMarkup = renderToStaticMarkup(
      <VacancyLifecycleHistory
        error={null}
        events={[openedEvent]}
        isLoading={false}
      />,
    );

    expect(loadingMarkup).toContain("Loading lifecycle history");
    expect(emptyMarkup).toContain("before event tracking began");
    expect(errorMarkup).toContain("Request failed");
    expect(eventsMarkup).toContain("Vacancy opened");
    expect(eventsMarkup).toContain("Previous: Upcoming; New: Open");
    expect(eventsMarkup).toContain("Landlord User");
  });

  it("renders score breakdowns and match loading, empty, and error states", () => {
    const loadingMarkup = renderToStaticMarkup(
      <VacancyMatchResults
        error={null}
        isLoading
        isLoadingMore={false}
        matches={null}
        onLoadMore={vi.fn()}
        onRefresh={vi.fn()}
      />,
    );
    const emptyMarkup = renderToStaticMarkup(
      <VacancyMatchResults
        error={null}
        isLoading={false}
        isLoadingMore={false}
        matches={{ ...vacancyMatches, items: [], total: 0 }}
        onLoadMore={vi.fn()}
        onRefresh={vi.fn()}
      />,
    );
    const errorMarkup = renderToStaticMarkup(
      <VacancyMatchResults
        error="Request failed"
        isLoading={false}
        isLoadingMore={false}
        matches={null}
        onLoadMore={vi.fn()}
        onRefresh={vi.fn()}
      />,
    );
    const resultMarkup = renderToStaticMarkup(
      <VacancyMatchResults
        error={null}
        isLoading={false}
        isLoadingMore={false}
        matches={vacancyMatches}
        onLoadMore={vi.fn()}
        onRefresh={vi.fn()}
      />,
    );

    expect(loadingMarkup).toContain("Finding eligible Ready-to-Move tenants");
    expect(emptyMarkup).toContain("No eligible Ready-to-Move profiles");
    expect(errorMarkup).toContain("Request failed");
    expect(errorMarkup).toContain("Try again");
    expect(resultMarkup).toContain("Preference match");
    expect(resultMarkup).toContain(
      "View rental preferences and match reasons",
    );
    expect(resultMarkup).toContain("Refresh matches");
    expect(resultMarkup).toContain("Location matches one of the tenant");
    expect(resultMarkup).toContain("Central");
    expect(resultMarkup).toContain("Tenant phone");
    expect(resultMarkup).toContain("Tenant identity");
    expect(resultMarkup).toContain("Expired");
    expect(resultMarkup).toContain("Checks do not guarantee");

    const paginatedMarkup = renderToStaticMarkup(
      <VacancyMatchResults
        error={null}
        isLoading={false}
        isLoadingMore={false}
        matches={{ ...vacancyMatches, has_more: true, total: 21 }}
        onLoadMore={vi.fn()}
        onRefresh={vi.fn()}
      />,
    );
    expect(paginatedMarkup).toContain("Load more matches");
  });
});
