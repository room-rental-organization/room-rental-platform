import { useEffect, useRef, type ReactNode } from "react";

import AppLink from "./AppLink";
import "./LandlordWorkspace.css";
import "./TenantWorkspace.css";

const primary = [
  { id: "overview", title: "Overview", icon: "▦", href: "/tenant" },
  { id: "find", title: "Find a room", icon: "⌂", href: "/" },
  { id: "activity", title: "My rental activity", icon: "◎", href: "/tenant?view=activity" },
  { id: "saved", title: "Saved", icon: "☆", href: "/tenant?view=saved" },
  { id: "messages", title: "Messages", icon: "✉", href: "/conversations" },
  { id: "settings", title: "Settings", icon: "···", href: "/tenant?view=profile" },
];

const secondary = {
  find: [
    { title: "Browse rooms", href: "/", view: "/" },
    { title: "Matches", href: "/tenant?view=matches", view: "matches" },
  ],
  activity: [
    { title: "Enquiries and leads", href: "/tenant?view=activity", view: "activity" },
    { title: "Future interest", href: "/tenant?view=future", view: "future" },
    { title: "My registrations", href: "/tenant?view=interests", view: "interests" },
  ],
  settings: [
    { title: "Rental profile", href: "/tenant?view=profile", view: "profile" },
    { title: "Notifications", href: "/tenant?view=notifications", view: "notifications" },
    { title: "Communication", href: "/conversations?view=settings", view: "communication" },
    { title: "Verification", href: "/tenant/trust", view: "verification" },
    { title: "Support", href: "/support", view: "support" },
    { title: "Reporting", href: "/tenant/reports", view: "reporting" },
  ],
};

export function tenantView(search: string) {
  const view = new URLSearchParams(search).get("view");
  if (view === "activity" || view === "saved" || view === "future" || view === "interests" || view === "matches" ||
    view === "profile" || view === "notifications") return view;
  return "overview";
}

function tenantDestination(path: string, search: string) {
  if (path === "/conversations") return new URLSearchParams(search).get("view") === "settings" ? "communication" : "messages";
  if (path === "/tenant/trust") return "verification";
  if (path === "/support") return "support";
  if (/^\/(?:tenant\/)?reports(?:\/|$)/.test(path)) return "reporting";
  if (path === "/" || path.startsWith("/listings/")) return "/";
  return tenantView(search);
}

export default function TenantWorkspace({ pathname, search, onNavigate, onSignOut, assistant, children }: {
  pathname: string;
  search: string;
  onNavigate: (path: string) => void;
  onSignOut: () => void;
  assistant: ReactNode;
  children: ReactNode;
}) {
  const current = tenantDestination(pathname, search);
  const section = current === "/" || current === "matches" ? "find"
    : current === "future" || current === "interests" ? "activity"
      : ["profile", "notifications", "communication", "verification", "support", "reporting"].includes(current) ? "settings" : current;
  const links = section === "find" || section === "activity" || section === "settings" ? secondary[section] : [];
  const content = useRef<HTMLDivElement>(null);
  const account = useRef<HTMLDetailsElement>(null);
  const rendered = useRef(false);

  useEffect(() => {
    if (rendered.current && !content.current?.contains(document.activeElement)) {
      content.current?.focus({ preventScroll: true });
    }
    rendered.current = true;
    if (account.current) account.current.open = false;
  }, [pathname, current]);

  return (
    <div className="landlord-workspace tenant-workspace">
      <a className="workspace-skip" href="#workspace-content" onClick={(event) => {
        event.preventDefault();
        content.current?.focus();
      }}>Skip to content</a>
      <aside className="workspace-rail">
        <AppLink className="workspace-brand" href="/tenant" onNavigate={onNavigate} aria-label="Room Rentals tenant overview">
          <span aria-hidden="true">R</span><strong>Room Rentals</strong>
        </AppLink>
        <nav aria-label="Tenant workspace" id="tenant-primary-navigation">
          {primary.map((item) => (
            <AppLink key={item.id} href={item.href} onNavigate={onNavigate} aria-current={section === item.id ? "page" : undefined}>
              <span className="workspace-nav-icon" aria-hidden="true">{item.icon}</span><span>{item.title}</span>
            </AppLink>
          ))}
        </nav>
      </aside>
      <div className="workspace-stage">
        <header className="workspace-topbar">
          <strong className="workspace-current">{primary.find((item) => item.id === section)?.title}</strong>
          <div className="workspace-tools">
            {assistant}
            <details className="workspace-account" ref={account}>
              <summary>Account</summary>
              <div>
                <AppLink href="/tenant?view=notifications" onNavigate={onNavigate}>Notifications</AppLink>
                <AppLink href="/tenant/trust" onNavigate={onNavigate}>Verification</AppLink>
                <AppLink href="/support" onNavigate={onNavigate}>Support</AppLink>
                <button type="button" onClick={onSignOut}>Sign out</button>
              </div>
            </details>
          </div>
        </header>
        {links.length > 0 && <nav className="workspace-secondary" aria-label="Current tenant section">
          {links.map((link) => (
            <AppLink key={link.href} href={link.href} onNavigate={onNavigate} aria-current={current === link.view ? "page" : undefined}>{link.title}</AppLink>
          ))}
        </nav>}
        <div id="workspace-content" ref={content} tabIndex={-1}>{children}</div>
      </div>
    </div>
  );
}
