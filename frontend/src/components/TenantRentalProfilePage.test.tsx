import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type {
  ReadyToMoveStatus,
  TenantRentalProfile,
  TenantVacancyMatchPage,
} from "../api";
import TenantRentalProfilePage, {
  ProfileCompletenessIndicator,
  ReadyToMoveParticipationCard,
  TenantVacancyMatchesView,
} from "./TenantRentalProfilePage";

const profile: TenantRentalProfile = {
  profile_id: 14,
  minimum_budget: null,
  maximum_budget: null,
  preferred_room_type: null,
  expected_move_in_date: null,
  expected_duration_months: null,
  preferred_locations: [],
  required_amenities: [],
  participation_status: "inactive",
  consent_version: null,
  consented_at: null,
  completeness: {
    percentage: 0,
    is_complete: false,
    missing_fields: [
      "preferred_locations",
      "maximum_budget",
      "expected_move_in_date",
    ],
  },
  created_at: "2026-11-01T08:00:00",
  updated_at: "2026-11-01T08:00:00",
};

const inactiveStatus: ReadyToMoveStatus = {
  participation_status: "inactive",
  consent_version: null,
  consented_at: null,
  current_consent_version: "v1",
  consent_is_current: false,
};

const staleActiveStatus: ReadyToMoveStatus = {
  participation_status: "active",
  consent_version: "old-terms",
  consented_at: "2026-10-01T08:00:00",
  current_consent_version: "v2",
  consent_is_current: false,
};

const activeStatus: ReadyToMoveStatus = {
  participation_status: "active",
  consent_version: "v1",
  consented_at: "2026-11-01T08:00:00",
  current_consent_version: "v1",
  consent_is_current: true,
};

const completeProfile: TenantRentalProfile = {
  ...profile,
  maximum_budget: "5000.00",
  expected_move_in_date: "2026-12-15",
  preferred_locations: [{ area_id: 3, name: "Central" }],
  completeness: {
    percentage: 100,
    is_complete: true,
    missing_fields: [],
  },
};

const tenantMatches: TenantVacancyMatchPage = {
  items: [
    {
      match_exposure_id: 801,
      match_review: "opaque-review-fixture",
      vacancy_id: 21,
      listing_id: 12,
      room_title: "Garden room",
      area_name: "Central",
      monthly_rent: "4500.00",
      availability_date: "2026-12-15",
      room_type: "single_room",
      vacancy_status: "open",
      listing_updated_at: "2026-12-01T08:00:00Z",
      vacancy_updated_at: "2026-12-01T09:00:00Z",
      landlord_trust: {
        phone_verified: true,
        phone_status: "verified",
        phone_confirmed_at: "2026-11-01T08:00:00Z",
        identity_status: "expired",
        property_authorization_status: "under_review",
        identity_confirmed_at: "2025-01-01T08:00:00Z",
        property_authorization_confirmed_at: null,
        listing_moderation_status: "approved",
        listing_moderated_at: "2026-11-30T08:00:00Z",
        listing_updated_at: "2026-12-01T08:00:00Z",
        verification_disclaimer:
          "Checks do not guarantee that a person or property is risk-free.",
      },
      compatibility_score: "95.00",
      criteria: [
        {
          criterion: "budget",
          points_awarded: "30.00",
          maximum_points: 30,
          explanation: "Monthly rent is within your budget.",
        },
      ],
      eligibility_explanations: ["The vacancy is currently eligible."],
    },
  ],
  total: 21,
  limit: 20,
  offset: 0,
  has_more: true,
};

describe("tenant rental profile page", () => {
  it("shows loading feedback while profile data is fetched", () => {
    const markup = renderToStaticMarkup(
      <TenantRentalProfilePage
        accessToken="tenant-token"
        onNavigate={vi.fn()}
      />,
    );

    expect(markup).toContain("Loading your rental profile");
    expect(markup).toContain('role="status"');
  });

  it("explains completion requirements and keeps participation inactive until consent", () => {
    const completeness = renderToStaticMarkup(
      <ProfileCompletenessIndicator profile={profile} />,
    );
    const participation = renderToStaticMarkup(
      <ReadyToMoveParticipationCard
        consentConfirmed={false}
        isConfirmingWithdrawal={false}
        isUpdating={false}
        onAction={vi.fn()}
        onCancelWithdraw={vi.fn()}
        onConfirmWithdraw={vi.fn()}
        onConsentChange={vi.fn()}
        onRequestWithdraw={vi.fn()}
        status={inactiveStatus}
      />,
    );

    expect(completeness).toContain("0%");
    expect(completeness).toContain("Choose at least one preferred location");
    expect(participation).toContain(
      "Inactive: you are not participating in the Ready-to-Move pool.",
    );
    expect(participation).toContain("not shown in this profile");
    expect(participation).toContain(
      "does not guarantee accommodation or contact",
    );
    expect(participation).toContain("Confirm consent and activate");
    expect(participation).toContain("disabled=\"\"");
  });

  it("requires renewed consent when active participation has outdated terms", () => {
    const markup = renderToStaticMarkup(
      <ReadyToMoveParticipationCard
        consentConfirmed={false}
        isConfirmingWithdrawal={false}
        isUpdating={false}
        onAction={vi.fn()}
        onCancelWithdraw={vi.fn()}
        onConfirmWithdraw={vi.fn()}
        onConsentChange={vi.fn()}
        onRequestWithdraw={vi.fn()}
        status={staleActiveStatus}
      />,
    );

    expect(markup).toContain("consent update needed");
    expect(markup).toContain(
      "your profile is hidden from landlord discovery until you accept the current terms",
    );
    expect(markup).toContain("Accept updated consent to continue");
  });

  it("explains that matches require active consent and are not bookings", () => {
    const inactiveMarkup = renderToStaticMarkup(
      <TenantVacancyMatchesView
        error={null}
        isLoading={false}
        isLoadingMore={false}
        matches={tenantMatches}
        needsProfileUpdate={false}
        onLoadMore={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
        profile={completeProfile}
        status={inactiveStatus}
      />,
    );
    const pausedMarkup = renderToStaticMarkup(
      <TenantVacancyMatchesView
        error={null}
        isLoading={false}
        isLoadingMore={false}
        matches={tenantMatches}
        needsProfileUpdate={false}
        onLoadMore={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
        profile={completeProfile}
        status={{ ...activeStatus, participation_status: "paused" }}
      />,
    );

    expect(inactiveMarkup).toContain(
      "Activate Ready-to-Move participation with your consent",
    );
    expect(inactiveMarkup).toContain("not an enquiry");
    expect(pausedMarkup).toContain("participation is paused");
    expect(pausedMarkup).not.toContain("Garden room");
  });

  it("shows match loading, profile update, and empty states", () => {
    const loadingMarkup = renderToStaticMarkup(
      <TenantVacancyMatchesView
        error={null}
        isLoading
        isLoadingMore={false}
        matches={null}
        needsProfileUpdate={false}
        onLoadMore={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
        profile={completeProfile}
        status={activeStatus}
      />,
    );
    const profileUpdateMarkup = renderToStaticMarkup(
      <TenantVacancyMatchesView
        error={null}
        isLoading={false}
        isLoadingMore={false}
        matches={null}
        needsProfileUpdate={false}
        onLoadMore={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
        profile={profile}
        status={activeStatus}
      />,
    );
    const emptyMarkup = renderToStaticMarkup(
      <TenantVacancyMatchesView
        error={null}
        isLoading={false}
        isLoadingMore={false}
        matches={{ ...tenantMatches, items: [], total: 0, has_more: false }}
        needsProfileUpdate={false}
        onLoadMore={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
        profile={completeProfile}
        status={activeStatus}
      />,
    );
    const errorMarkup = renderToStaticMarkup(
      <TenantVacancyMatchesView
        error="Request failed"
        isLoading={false}
        isLoadingMore={false}
        matches={null}
        needsProfileUpdate={false}
        onLoadMore={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
        profile={completeProfile}
        status={activeStatus}
      />,
    );

    expect(loadingMarkup).toContain("Finding suitable open vacancies");
    expect(profileUpdateMarkup).toContain(
      "Update your rental profile to calculate matches",
    );
    expect(profileUpdateMarkup).toContain("Add a maximum monthly budget");
    expect(emptyMarkup).toContain("No suitable open vacancies are available");
    expect(errorMarkup).toContain("Suitable vacancies could not be loaded");
    expect(errorMarkup).toContain("Try again");
  });

  it("shows vacancy details, reasons, links, and pagination", () => {
    const markup = renderToStaticMarkup(
      <TenantVacancyMatchesView
        error={null}
        isLoading={false}
        isLoadingMore={false}
        matches={tenantMatches}
        needsProfileUpdate={false}
        onLoadMore={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
        profile={completeProfile}
        status={activeStatus}
      />,
    );

    expect(markup).toContain("Garden room");
    expect(markup).toContain("Central");
    expect(markup).toMatch(/R\s*4\s*500,00/);
    expect(markup).toContain("Available from");
    expect(markup).toContain("Landlord identity");
    expect(markup).toContain("Expired");
    expect(markup).toContain("Property authorization");
    expect(markup).toContain("Listing last updated");
    expect(markup).toContain("trust-status--expired");
    expect(markup).toContain("trust-status--under_review");
    expect(markup).toContain("Checks do not guarantee");
    expect(markup).toContain("95.00/100");
    expect(markup).toContain("Monthly rent is within your budget.");
    expect(markup).toContain(
      'href="/listings/12?match_exposure_id=801#match-review=opaque-review-fixture"',
    );
    expect(markup).toContain("Refresh suggestions");
    expect(markup).toContain("Load more vacancies");
  });

  it("shows approved landlord identity and property indicators separately", () => {
    const verifiedMatches: TenantVacancyMatchPage = {
      ...tenantMatches,
      items: tenantMatches.items.map((match) => ({
        ...match,
        landlord_trust: {
          ...match.landlord_trust,
          identity_status: "verified",
          identity_confirmed_at: "2026-11-30T08:00:00Z",
          property_authorization_status: "verified",
          property_authorization_confirmed_at: "2026-11-30T08:00:00Z",
        },
      })),
    };
    const markup = renderToStaticMarkup(
      <TenantVacancyMatchesView
        error={null}
        isLoading={false}
        isLoadingMore={false}
        matches={verifiedMatches}
        needsProfileUpdate={false}
        onLoadMore={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
        profile={completeProfile}
        status={activeStatus}
      />,
    );

    expect(markup).toContain("Landlord identity");
    expect(markup).toContain("Property authorization");
    expect(markup.match(/trust-status--verified/g)).toHaveLength(3);
    expect(markup).not.toContain("trust-status--under_review");
    expect(markup).not.toContain("trust-status--expired");
  });
});
