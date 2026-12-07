import type { ReactNode } from "react";
import type { UserProfile } from "../api";
import AppLink from "./AppLink";
import "./WorkspaceChrome.css";

export type WorkspaceRole = "landlord" | "tenant" | "admin";
type NavigationProps = {
  profile: UserProfile;
  onNavigate: (path: string) => void;
  onSignOut: () => void;
};
type WorkspaceLink = { path: string; label: string; view?: string };
export const workspaceLinks: Record<WorkspaceRole, WorkspaceLink[]> = {
  landlord: [
    { path: "/landlord", label: "Dashboard", view: "overview" },
    { path: "/landlord?view=listings", label: "Listings", view: "listings" },
    { path: "/landlord?view=vacancies", label: "Vacancies", view: "vacancies" },
    { path: "/landlord?view=performance", label: "Performance", view: "performance" },
    { path: "/landlord?view=account", label: "Account", view: "account" },
    { path: "/landlord?view=enquiries", label: "Enquiries", view: "enquiries" },
    { path: "/landlord/leads", label: "Lead management" },
    { path: "/conversations", label: "Messages" },
    {
      path: "/landlord?view=future",
      label: "Future interests",
      view: "future",
    },
    { path: "/landlord/trust", label: "Trust & verification" },
    { path: "/landlord/reports", label: "Reports" },
  ],
  tenant: [
    { path: "/tenant", label: "Dashboard", view: "overview" },
    {
      path: "/tenant?view=activity",
      label: "My rental activity",
      view: "activity",
    },
    {
      path: "/tenant?view=saved",
      label: "Saved accommodation",
      view: "saved",
    },
    {
      path: "/tenant?view=notifications",
      label: "Notifications",
      view: "notifications",
    },
    {
      path: "/tenant?view=profile",
      label: "Rental profile",
      view: "profile",
    },
    {
      path: "/tenant?view=future",
      label: "Future interests",
      view: "future",
    },
    { path: "/tenant/leads", label: "Enquiry progress" },
    { path: "/conversations", label: "Messages" },
    { path: "/tenant/reports", label: "Reports" },
    { path: "/tenant/trust", label: "Verification" },
    { path: "/support", label: "Support" },
  ],
  admin: [
    { path: "/admin", label: "Operations home" },
    { path: "/admin/listings", label: "Listings" },
    { path: "/admin/users", label: "Users and accounts" },
    { path: "/admin/vacancies", label: "Vacancies" },
    { path: "/admin/notifications", label: "Notifications" },
    { path: "/admin/audit", label: "Audit events" },
    { path: "/admin/abuse", label: "Abuse indicators" },
    { path: "/admin/support", label: "Support cases" },
    { path: "/admin/trust", label: "Verification review" },
    { path: "/admin/leads", label: "Lead management" },
    { path: "/admin/disputes", label: "Lead disputes" },
    { path: "/admin/reports", label: "Reports" },
  ],
};

export function WorkspaceSidebar({
  role,
  currentPath,
  activeView,
  onDashboardView,
  profile,
  onNavigate,
  onSignOut,
}: NavigationProps & {
  role: WorkspaceRole;
  currentPath: string;
  activeView?: string;
  onDashboardView?: (view: string) => void;
}) {
  const admin = role === "admin";
  return (
    <aside
      className={`${admin ? "admin-sidebar" : "landlord-sidebar"} workspace-sidepanel`}
      aria-label={`${role} workspace navigation`}
    >
      <AppLink
        className="workspace-brand"
        href={`/${role}`}
        onNavigate={onNavigate}
      >
        <span aria-hidden="true">R</span>
        <span>
          <strong>Room Rentals</strong>
          <small>{role} workspace</small>
        </span>
      </AppLink>
      <p className="workspace-nav-caption">Workspace</p>
      <nav
        className={admin ? "admin-sidebar-nav" : "landlord-sidebar-nav"}
        aria-label={`${role} navigation`}
      >
        {workspaceLinks[role].map((link) => {
          const active =
            onDashboardView && link.view
              ? activeView === link.view
              : currentPath === link.path;
          const props = {
            className: `workspace-nav-item${active ? " active" : ""}`,
            "aria-current": active ? ("page" as const) : undefined,
          };
          return onDashboardView && link.view ? (
            <button
              {...props}
              key={link.path}
              type="button"
              onClick={() => onDashboardView(link.view!)}
            >
              {link.label}
            </button>
          ) : (
            <AppLink
              {...props}
              key={link.path}
              href={link.path}
              onNavigate={onNavigate}
            >
              {link.label}
            </AppLink>
          );
        })}
        <AppLink
          className="workspace-nav-item"
          href="/"
          onNavigate={onNavigate}
        >
          Browse rooms
        </AppLink>
      </nav>
      <div className="workspace-account">
        <strong>{profile.full_name}</strong>
        <span>{profile.email}</span>
        <span className="rental-status">{role}</span>
        <button className="secondary-button" type="button" onClick={onSignOut}>
          Sign out
        </button>
      </div>
    </aside>
  );
}

export function WorkspaceShell({
  role,
  currentPath,
  title,
  showHeader = true,
  children,
  ...navigation
}: NavigationProps & {
  role: WorkspaceRole;
  currentPath: string;
  title: string;
  showHeader?: boolean;
  children: ReactNode;
}) {
  const content = (
    <>
      {showHeader && (
        <header className="role-workspace-header">
          <p className="eyebrow">{role} workspace</p>
          <h1>{title}</h1>
          <p>{navigation.profile.full_name}</p>
        </header>
      )}
      {children}
    </>
  );
  const tenant = role === "tenant";
  const pageClass =
    role === "admin"
      ? "admin-dashboard"
      : tenant
        ? "page-shell tenant-page tenant-workspace-page"
        : "page-shell landlord-page";
  const contentClass =
    role === "admin"
      ? "admin-dashboard-main"
      : tenant
        ? "tenant-workspace-content"
        : "landlord-dashboard";

  return (
    <main className={`${pageClass} role-workspace-page`}>
      <WorkspaceSidebar {...navigation} role={role} currentPath={currentPath} />
      <div className={`${contentClass} role-workspace-content`}>{content}</div>
    </main>
  );
}
