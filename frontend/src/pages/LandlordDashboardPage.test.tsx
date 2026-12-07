import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import RentalInterestNotificationsPanel from "../components/RentalInterestNotificationsPanel";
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
    expect(markup).toContain("Create and manage vacancies");
    expect(markup).toContain("Go to vacancies");
    expect(markup).not.toContain("Choose an active room without an upcoming");
    expect(markup).toContain("Potential tenants");
    expect(markup).toContain("Enquiry pipeline");
    expect(markup).toContain("Verification status");
    expect(markup).toContain("Subscription, payment, and renewal records");
    expect(markup).toContain("WORKSPACE");
    expect(markup).toContain("TENANT PIPELINE");
    expect(markup).toContain("BUSINESS");
    expect(markup).toContain('aria-label="My Properties"');
    expect(markup).toContain('href="/landlord/properties"');
    expect(markup).toContain('aria-label="Rooms"');
    expect(markup).toContain('aria-label="Vacancies"');
    expect(markup).toContain('aria-label="Enquiries"');
    expect(markup).toContain('aria-label="Leads &amp; Rentals"');
    expect(markup).toContain('aria-label="Messages"');
    expect(markup).toContain('aria-label="Future Tenant Interest"');
    expect(markup).toContain('aria-label="Performance"');
    expect(markup).toContain('aria-label="Trust &amp; Verification"');
    expect(markup).toContain('aria-label="Account &amp; Settings"');
    expect(markup).not.toContain("Inquiries");
    const navigation =
      markup.match(
        /<nav aria-label="Dashboard sections"[\s\S]*?<\/nav>/,
      )?.[0] ?? "";
    const navigationIcons = Array.from(
      navigation.matchAll(/<span aria-hidden="true">([^<]+)<\/span>/g),
      (match) => match[1],
    );
    expect(navigationIcons).toHaveLength(11);
    expect(new Set(navigationIcons).size).toBe(navigationIcons.length);
    expect(markup).not.toContain(
      'id="landlord-performance-analytics-heading"',
    );
    expect(markup).not.toContain("Total listings");
  });

  it("labels the dashboard notification feed accurately", () => {
    const markup = renderToStaticMarkup(
      <RentalInterestNotificationsPanel
        accessToken="landlord-token"
        audience="landlord"
        onNavigate={vi.fn()}
      />,
    );

    expect(markup).toContain(
      '<h2 id="notifications-heading">Notifications</h2>',
    );
    expect(markup).toContain(
      "Future Tenant Interest registrations are managed separately.",
    );
  });
});
