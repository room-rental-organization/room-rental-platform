import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { UserProfile } from "../api";
import { WorkspaceShell } from "./WorkspaceChrome";

const profile: UserProfile = {
  user_id: 7,
  full_name: "Taylor Tenant",
  email: "taylor@example.com",
  business_name: null,
  created_at: "2026-11-01T08:00:00",
  roles: ["tenant"],
};

describe("tenant workspace shell", () => {
  it.each([
    ["/tenant/reports", "Reports"],
    ["/tenant/trust", "Verification"],
    ["/tenant/leads", "Enquiry progress"],
    ["/conversations", "Messages"],
    ["/support", "Support"],
  ])("uses the sidebar for %s", (currentPath, activeLabel) => {
    const markup = renderToStaticMarkup(
      <WorkspaceShell
        role="tenant"
        currentPath={currentPath}
        title={activeLabel}
        profile={profile}
        onNavigate={vi.fn()}
        onSignOut={vi.fn()}
      >
        <section>{activeLabel}</section>
      </WorkspaceShell>,
    );

    expect(markup).toContain('aria-label="tenant workspace navigation"');
    expect(markup).toContain(
      `aria-current="page" class="workspace-nav-item active" href="${currentPath}">${activeLabel}</a>`,
    );
    expect(markup).not.toContain('class="tenant-topbar');
    expect(markup).not.toContain('class="tenant-nav"');
  });
});
