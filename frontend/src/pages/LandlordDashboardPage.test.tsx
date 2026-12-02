import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import LandlordDashboardPage from "./LandlordDashboardPage";

describe("landlord dashboard overview", () => {
  it("prioritizes vacancy workflows and uses existing account and lead actions", () => {
    const markup = renderToStaticMarkup(
      <LandlordDashboardPage
        accessToken="landlord-token"
        onNavigate={vi.fn()}
        onProfileUpdated={vi.fn()}
        onSignOut={vi.fn()}
        profile={{
          user_id: 8,
          full_name: "Alex Landlord",
          email: "alex@example.com",
          business_name: null,
          created_at: "2026-10-01T08:00:00",
          roles: ["landlord"],
        }}
      />,
    );

    expect(markup).toContain("Vacancy overview");
    expect(markup).toContain("Open vacancies");
    expect(markup).toContain("Upcoming availability");
    expect(markup).toContain("Create a vacancy for an existing room");
    expect(markup).toContain("Potential tenants");
    expect(markup).toContain("Enquiry pipeline");
    expect(markup).toContain("Verification status");
    expect(markup).toContain("Subscription, payment, and renewal records");
    expect(markup).toContain("ROOMS &amp; AVAILABILITY");
    expect(markup).toContain('aria-label="Vacancies"');
    expect(markup).toContain('aria-label="Inquiries"');
    expect(markup).not.toContain(
      'id="landlord-performance-analytics-heading"',
    );
    expect(markup).not.toContain("Total listings");
  });
});
