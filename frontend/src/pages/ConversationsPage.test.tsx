import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import ConversationsPage from "./ConversationsPage";

describe("messages page", () => {
  it("distinguishes conversations from WhatsApp relay settings", () => {
    const render = (locationSearch: string) => renderToStaticMarkup(
      <ConversationsPage
        locationSearch={locationSearch}
        accessToken="landlord-token"
        onNavigate={vi.fn()}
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

    const markup = render("");
    expect(markup).toContain("<h1>Messages</h1>");
    expect(markup).toContain(
      "Manage conversations with tenants about their room enquiries.",
    );
    expect(markup).not.toContain("WhatsApp relay settings");
    expect(markup).toContain('href="/conversations?view=settings"');
    const settings = render("?view=settings");
    expect(settings).toContain("WhatsApp relay settings");
    expect(settings).toContain("These settings are separate from notification preferences.");
    expect(settings).not.toContain("<h2 id=\"conversation-list-heading\">Inbox</h2>");
    expect(markup).toContain('href="/landlord"');
  });
});
