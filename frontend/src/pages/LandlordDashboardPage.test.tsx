import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import LandlordDashboardPage, {
  LandlordConversationLink,
} from "./LandlordDashboardPage";

describe("landlord dashboard overview", () => {
  it("renders one conversation action for a landlord enquiry", () => {
    const onNavigate = vi.fn();
    const markup = renderToStaticMarkup(
      <LandlordConversationLink
        conversationId={8}
        onNavigate={onNavigate}
      />,
    );

    expect(markup).toContain("Open conversation");
    expect(markup).toContain("/conversations?conversation_id=8");
    expect(markup).not.toContain("/conversations?request=");
  });

  it("prioritizes vacancy workflows and uses existing account and lead actions", () => {
    const markup = renderToStaticMarkup(
      <QueryClientProvider client={new QueryClient()}>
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
      />
      </QueryClientProvider>,
    );

    expect(markup).toContain("Vacancy overview");
    expect(markup).toContain("Open vacancies");
    expect(markup).toContain("Upcoming availability");
    expect(markup).toContain("Create a vacancy for an existing room");
    expect(markup).toContain("Potential tenants");
    expect(markup).toContain("Enquiry pipeline");
    expect(markup).toContain("Verification status");
    expect(markup).toContain("Subscription, payment, and renewal records");
    expect(markup).toContain("landlord workspace navigation");
    expect(markup).toContain("Vacancies</button>");
    expect(markup).toContain("Enquiries</button>");
    expect(markup).not.toContain(
      'id="landlord-performance-analytics-heading"',
    );
    expect(markup).not.toContain("Total listings");
  });
});
