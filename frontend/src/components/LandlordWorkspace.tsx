import { useEffect, useRef, useState, type ReactNode } from "react";

import AppLink from "./AppLink";
import "./LandlordWorkspace.css";

type Navigate = (path: string) => void;
type Destination = { label: string; href: string };
type Section = "overview" | "properties" | "tenants" | "messages" | "more";

const properties: Destination[] = [
  { label: "Portfolio", href: "/landlord/properties" },
  { label: "Advertisements", href: "/landlord/rooms" },
  { label: "Vacancies", href: "/landlord/vacancies" },
];
const tenants: Destination[] = [
  { label: "Enquiries", href: "/landlord#enquiries" },
  { label: "Leads", href: "/landlord#leads" },
  { label: "Matches", href: "/landlord#matches" },
  { label: "Future interest", href: "/landlord#future" },
];
const more: Destination[] = [
  { label: "More home", href: "/landlord#more" },
  { label: "Analytics", href: "/landlord#performance" },
  { label: "Account settings", href: "/landlord#account" },
  { label: "Communication", href: "/conversations?view=settings" },
  { label: "Verification", href: "/landlord/trust" },
  { label: "Marketplace", href: "/" },
  { label: "Support", href: "/support" },
];
const sections: { id: Section; label: string; icon: string; href: string }[] = [
  { id: "overview", label: "Overview", icon: "▦", href: "/landlord" },
  { id: "properties", label: "Properties", icon: "⌂", href: properties[0].href },
  { id: "tenants", label: "Tenants", icon: "◎", href: tenants[0].href },
  { id: "messages", label: "Messages", icon: "✉", href: "/conversations" },
  { id: "more", label: "More", icon: "···", href: more[0].href },
];

export function workspaceSection(path: string, search: string, hash: string): Section {
  if (path === "/conversations") return new URLSearchParams(search).get("view") === "settings" ? "more" : "messages";
  if (path.startsWith("/landlord/properties") || path.startsWith("/landlord/rooms") || path.startsWith("/landlord/vacancies")) return "properties";
  if (tenants.some((item) => item.href === path + hash)) return "tenants";
  if (path === "/landlord/trust" || path === "/support" || /^\/(?:tenant\/)?reports(?:\/|$)/.test(path)
    || more.some((item) => item.href === path + hash)) return "more";
  return "overview";
}

export function WorkspaceHeader({ title, description, action }: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <header className="workspace-heading">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {action}
    </header>
  );
}

export function MoreDestinations({ onNavigate }: { onNavigate: Navigate }) {
  return (
    <ul className="workspace-destination-list">
      {more.slice(1).map(({ label, href }) => (
        <li key={href}>
          <AppLink href={href} onNavigate={onNavigate}>{label} <span aria-hidden="true">→</span></AppLink>
        </li>
      ))}
    </ul>
  );
}

export default function LandlordWorkspace({ pathname, search, hash, name, onNavigate, onSignOut, assistant, children }: {
  pathname: string;
  search: string;
  hash: string;
  name: string;
  onNavigate: Navigate;
  onSignOut: () => void;
  assistant?: ReactNode;
  children: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const started = useRef(false);
  const content = useRef<HTMLDivElement>(null);
  const account = useRef<HTMLDetailsElement>(null);
  const section = workspaceSection(pathname, search, hash);
  const links = section === "properties" ? properties : section === "tenants" ? tenants : section === "more" ? more : [];
  const activeSubPath = section === "properties"
    ? pathname.startsWith("/landlord/rooms") ? "/landlord/rooms"
      : pathname.startsWith("/landlord/vacancies") ? "/landlord/vacancies" : "/landlord/properties"
    : section === "tenants" ? pathname + hash
      : pathname === "/conversations" && section === "more" ? "/conversations?view=settings" : pathname + hash;

  useEffect(() => {
    if (started.current && !content.current?.contains(document.activeElement)) {
      content.current?.focus({ preventScroll: true });
    }
    started.current = true;
    if (account.current) account.current.open = false;
  }, [pathname, search, hash]);

  return (
    <div className="landlord-workspace" data-collapsed={collapsed || undefined}>
      <a className="workspace-skip" href="#workspace-content" onClick={(event) => {
        event.preventDefault();
        content.current?.focus();
      }}>Skip to content</a>
      <aside className="workspace-rail">
        <AppLink className="workspace-brand" href="/landlord" onNavigate={onNavigate} aria-label="Room Rentals overview">
          <span aria-hidden="true">R</span><strong>Room Rentals</strong>
        </AppLink>
        <button type="button" className="workspace-collapse" aria-controls="landlord-primary-navigation" aria-expanded={!collapsed}
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} onClick={() => setCollapsed((current) => !current)}>
          <span aria-hidden="true">{collapsed ? "»" : "«"}</span>
        </button>
        <nav aria-label="Landlord workspace" id="landlord-primary-navigation">
          {sections.map(({ id, label, icon, href }) => (
            <AppLink key={id} href={href} onNavigate={onNavigate} aria-current={section === id ? "page" : undefined}
              aria-label={label} title={label}>
              <span className="workspace-nav-icon" aria-hidden="true">{icon}</span><span className="workspace-nav-label">{label}</span>
            </AppLink>
          ))}
        </nav>
      </aside>
      <div className="workspace-stage">
        <header className="workspace-topbar">
          <span className="workspace-current">{sections.find((item) => item.id === section)?.label}</span>
          <div className="workspace-tools">
            {assistant}
            <details className="workspace-account" ref={account}>
              <summary>{name}</summary>
              <div>
                <AppLink href="/landlord#account" onNavigate={onNavigate}>Account settings</AppLink>
                <AppLink href="/support" onNavigate={onNavigate}>Support</AppLink>
                <button type="button" onClick={onSignOut}>Sign out</button>
              </div>
            </details>
          </div>
        </header>
        {links.length > 0 && (
          <nav className="workspace-secondary" aria-label={sections.find((item) => item.id === section)?.label + " sections"}>
            {links.map(({ label, href }) => (
              <AppLink key={href} href={href} onNavigate={onNavigate} aria-current={href === activeSubPath ? "page" : undefined}>{label}</AppLink>
            ))}
          </nav>
        )}
        <div id="workspace-content" tabIndex={-1} ref={content}>{children}</div>
      </div>
    </div>
  );
}
