import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import RentalInterestNotificationsPanel from "../components/RentalInterestNotificationsPanel";
import LandlordDashboardPage from "./LandlordDashboardPage";
import LandlordWorkspace, { workspaceSection } from "../components/LandlordWorkspace";

describe("landlord dashboard overview", () => {
  it("prioritizes work and displays independent loading states without fabricated totals", () => {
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

    expect(markup).toContain("Needs attention");
    expect(markup).toContain("Open vacancies");
    expect(markup).toContain("Loading enquiries");
    expect(markup).toContain("Loading managed space usage");
    expect(markup).toContain('href="/landlord/properties"');
    expect(markup).toContain('href="/landlord/properties/review"');
    expect(markup).not.toContain('id="notification-preferences-heading"');
    expect(markup).not.toContain('class="workspace-metric">0<');
  });

  it("keeps five primary destinations and resolves existing subroutes", () => {
    const markup = renderToStaticMarkup(
      <LandlordWorkspace pathname="/conversations" search="?view=settings" hash="" name="Fixture"
        onNavigate={vi.fn()} onSignOut={vi.fn()}><main>Communication settings</main></LandlordWorkspace>,
    );
    const primary = markup.match(/<nav aria-label="Landlord workspace"[\s\S]*?<\/nav>/)?.[0] ?? "";
    expect(Array.from(primary.matchAll(/aria-label="([^"]+)"/g), (match) => match[1])).toEqual([
      "Landlord workspace", "Overview", "Properties", "Tenants", "Messages", "More",
    ]);
    expect(workspaceSection("/landlord/rooms/drafts/24", "", "")).toBe("properties");
    expect(workspaceSection("/landlord", "", "#matches")).toBe("tenants");
    expect(workspaceSection("/conversations", "?conversation_id=12", "")).toBe("messages");
    expect(workspaceSection("/landlord/trust", "", "")).toBe("more");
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
