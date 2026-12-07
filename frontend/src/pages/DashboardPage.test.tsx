import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import DashboardPage from "./DashboardPage";

describe("tenant dashboard", () => {
  it("prioritizes rental status and discovery over enquiry statistics", () => {
    const markup = renderToStaticMarkup(
      <QueryClientProvider client={new QueryClient()}>
      <DashboardPage
        accessToken="tenant-token"
        onNavigate={vi.fn()}
        onOpenReports={vi.fn()}
        onOpenSupport={vi.fn()}
        onSignOut={vi.fn()}
        profile={{
          user_id: 7,
          full_name: "Taylor Tenant",
          email: "taylor@example.com",
          business_name: null,
          created_at: "2026-11-01T08:00:00",
          roles: ["tenant"],
        }}
        role="tenant"
      />
      </QueryClientProvider>,
    );

    expect(markup).toContain("Welcome back, Taylor.");
    expect(markup).toContain("Loading your rental profile status");
    expect(markup).toContain("My rental activity");
    expect(markup).toContain("Saved accommodation");
    expect(markup).toContain("Recent updates");
    expect(markup).toContain("View notification history");
    expect(markup).toContain('aria-label="tenant workspace navigation"');
    expect(markup).toContain("Rental profile</button>");
    expect(markup).toContain('href="/tenant/leads"');
    expect(markup).not.toContain('class="workspace-tabs"');
    expect(markup).not.toContain("Total enquiries");
    expect(markup).not.toContain("Awaiting reply");
  });
});
