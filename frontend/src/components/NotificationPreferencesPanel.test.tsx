import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import NotificationPreferencesPanel from "./NotificationPreferencesPanel";

describe("notification preferences panel", () => {
  it("keeps optional notifications separate from participation and unsupported channels", () => {
    const markup = renderToStaticMarkup(
      <NotificationPreferencesPanel
        accessToken="token"
        audience="tenant"
        onNavigate={vi.fn()}
      />,
    );

    expect(markup).toContain("Notification preferences");
    expect(markup).toContain("whether they arrive in-app or by WhatsApp");
    expect(markup).toContain("do not change Ready-to-Move participation");
    expect(markup).toContain("Manage WhatsApp relay settings");
    expect(markup).toContain("Loading notification settings");
  });
});
