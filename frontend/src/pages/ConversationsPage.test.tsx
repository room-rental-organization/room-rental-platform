import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import ConversationsPage from "./ConversationsPage";

describe("messages page", () => {
  it("distinguishes conversations from WhatsApp relay settings", () => {
    const markup = renderToStaticMarkup(
      <ConversationsPage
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

    expect(markup).toContain("<h1>Messages</h1>");
    expect(markup).toContain(
      "Manage conversations with tenants about their room enquiries.",
    );
    expect(markup).toContain("WhatsApp relay settings");
    expect(markup).toContain(
      "These settings are separate from notification preferences.",
    );
    expect(markup).toContain('href="/landlord"');
  });
});
