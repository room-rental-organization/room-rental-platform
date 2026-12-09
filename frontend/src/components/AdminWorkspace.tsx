import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";

import { ApiError, getMyAdminPermissions, type UserProfile } from "../api";
import { adminDestinations, adminSections } from "../pages/adminRoutes";
import { useInventoryQuery } from "../pages/useInventoryQuery";
import { AdminWorkspaceContext } from "./AdminWorkspaceContext";
import AppLink from "./AppLink";
import "./LandlordWorkspace.css";
import "./AdminWorkspace.css";

const Overview = lazy(() => import("../pages/AdminOperationsDashboardPage"));
const Users = lazy(() => import("../pages/AdminUsersPage"));
const Listings = lazy(() => import("../pages/AdminModerationDashboardPage"));
const Verification = lazy(() => import("../pages/AdminTrustDashboardPage"));
const Reports = lazy(() => import("../pages/AdminReportsPage"));
const Disputes = lazy(() => import("../pages/AdminLeadDisputesPage"));
const Support = lazy(() => import("../pages/AdminSupportCasesPage"));
const Abuse = lazy(() => import("../pages/AdminAbuseIndicatorsPage"));
const Vacancies = lazy(() => import("../pages/AdminVacanciesPage"));
const Notifications = lazy(() => import("./AdminNotificationOperationsPanel"));
const Analytics = lazy(() => import("../pages/AdminMarketplaceAnalyticsPage"));
const Audit = lazy(() => import("../pages/AdminAuditEventsPage"));

type Props = {
  pathname: string;
  accessToken: string;
  profile: UserProfile;
  onNavigate: (path: string) => void;
  onSignOut: () => void;
  onReauthenticate: () => void;
};

export default function AdminWorkspace({ pathname, accessToken, profile, onNavigate, onSignOut, onReauthenticate }: Props) {
  const readPermissions = useCallback((signal: AbortSignal) => getMyAdminPermissions(accessToken, signal), [accessToken]);
  const permissionQuery = useInventoryQuery(readPermissions);
  const permissions = permissionQuery.result.status === "success" ? permissionQuery.result.data : [];
  const destinations = adminDestinations.filter((item) => permissions.includes(item.permission));
  const selected = adminDestinations.find((item) => item.path === pathname);
  const section = selected?.section ?? "overview";

  const [collapsed, setCollapsed] = useState(false);
  const [confirmation, setConfirmation] = useState<string | null>(null);
  const content = useRef<HTMLDivElement>(null);
  const account = useRef<HTMLDetailsElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const confirmationRequest = useRef<{ resolve: (answer: boolean) => void; trigger: HTMLElement | null } | null>(null);

  const finishConfirmation = useCallback((answer: boolean) => {
    const request = confirmationRequest.current;
    if (!request) return;
    confirmationRequest.current = null;
    dialog.current?.close();
    setConfirmation(null);
    request.trigger?.focus();
    request.resolve(answer);
  }, []);

  const confirmAction = useCallback((message: string) => new Promise<boolean>((resolve) => {
    if (confirmationRequest.current) {
      resolve(false);
      return;
    }
    const trigger = document.activeElement;
    confirmationRequest.current = { resolve, trigger: trigger instanceof HTMLElement ? trigger : null };
    setConfirmation(message);
  }), []);

  useEffect(() => {
    finishConfirmation(false);
    if (account.current) account.current.open = false;
    content.current?.focus({ preventScroll: true });
  }, [pathname, finishConfirmation]);
  useEffect(() => () => confirmationRequest.current?.resolve(false), []);
  useEffect(() => {
    if (confirmation && !dialog.current?.open) {
      dialog.current?.showModal();
      cancelButton.current?.focus();
    }
  }, [confirmation]);

  const home = () => onNavigate("/admin");
  const common = { accessToken, profile, onSignOut, onBackToDashboard: home };
  function renderPage() {
    if (pathname !== "/admin" && !selected) {
      return <main className="admin-workspace-state"><h1>Admin page not found</h1><AppLink href="/admin" onNavigate={onNavigate}>Go to overview</AppLink></main>;
    }
    if (permissionQuery.result.status === "loading") {
      return <main className="admin-workspace-state"><h1>Administration</h1><p role="status">Checking module permissions…</p></main>;
    }
    if (permissionQuery.result.status === "error") {
      const expired = permissionQuery.result.error instanceof ApiError && permissionQuery.result.error.statusCode === 401;
      return <main className="admin-workspace-state"><h1>Administration</h1>
        <p role="alert">{expired ? "Your session expired." : "Module permissions could not be loaded."}</p>
        <button className="secondary-button" type="button" onClick={expired ? onReauthenticate : permissionQuery.retry}>
          {expired ? "Sign in again" : "Retry permissions"}
        </button>
      </main>;
    }
    if (selected && !permissions.includes(selected.permission)) {
      return <main className="admin-workspace-state"><h1>Access restricted</h1>
        <p>Your account does not have permission to open this module.</p>
        <AppLink href="/admin" onNavigate={onNavigate}>Go to overview</AppLink>
      </main>;
    }
    switch (pathname) {
      case "/admin": return <Overview accessToken={accessToken} onNavigate={onNavigate} />;
      case "/admin/users": return <Users {...common} />;
      case "/admin/listings": return <Listings accessToken={accessToken} onNavigate={onNavigate} />;
      case "/admin/trust": return <Verification accessToken={accessToken} />;
      case "/admin/reports": return <Reports {...common} onOpenLeadDisputes={() => onNavigate("/admin/leads")} />;
      case "/admin/leads": return <Disputes {...common} />;
      case "/admin/support": return <Support accessToken={accessToken} profile={profile} onBack={home} />;
      case "/admin/abuse": return <Abuse accessToken={accessToken} profile={profile} onBack={home} />;
      case "/admin/vacancies": return <Vacancies {...common} />;
      case "/admin/analytics": return <Analytics {...common} />;
      case "/admin/audit": return <Audit {...common} />;
      case "/admin/notifications": return <main className="page-shell">
        <section className="admin-accounts-page"><header className="admin-accounts-header"><h1>Notification operations</h1></header>
          <Notifications accessToken={accessToken} />
        </section>
      </main>;
    }
  }

  return (
    <AdminWorkspaceContext.Provider value={{ permissions, confirmAction }}>
      <div className="landlord-workspace admin-workspace" data-collapsed={collapsed || undefined}>
        <a className="workspace-skip" href="#workspace-content" onClick={(event) => {
          event.preventDefault();
          content.current?.focus();
        }}>Skip to content</a>
        <aside className="workspace-rail">
          <AppLink className="workspace-brand" href="/admin" onNavigate={onNavigate} aria-label="Room Rentals admin overview">
            <span aria-hidden="true">R</span><strong>Room Rentals</strong>
          </AppLink>
          <button className="workspace-collapse" type="button" aria-controls="admin-primary-navigation" aria-expanded={!collapsed}
            aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} onClick={() => setCollapsed(!collapsed)}>
            {collapsed ? "»" : "«"}
          </button>
          <nav id="admin-primary-navigation" aria-label="Administration">
            {adminSections.map((item) => {
              const target = item.id === "overview" ? "/admin" : destinations.find((entry) => entry.section === item.id)?.path;
              if (!target) return null;
              return <AppLink key={item.id} href={item.id === section ? selected?.path ?? target : target} onNavigate={onNavigate}
                aria-label={item.label} aria-current={item.id === section ? "page" : undefined}>
                <span className="workspace-nav-icon" aria-hidden="true">{item.icon}</span>
                <span className="workspace-nav-label">{item.label}</span>
              </AppLink>;
            })}
          </nav>
        </aside>
        <div className="workspace-stage">
          <header className="workspace-topbar">
            <strong className="workspace-current">Administration</strong>
            <details className="workspace-account" ref={account}>
              <summary>Account</summary>
              <div>
                <span className="admin-account-name">{profile.full_name}</span>
                <AppLink href="/" onNavigate={onNavigate}>Browse marketplace</AppLink>
                <button type="button" onClick={onSignOut}>Sign out</button>
              </div>
            </details>
          </header>
          {section !== "overview" && destinations.some((item) => item.section === section) &&
            <nav className="workspace-secondary" aria-label="Current admin section">
              {destinations.filter((item) => item.section === section).map((item) =>
                <AppLink key={item.path} href={item.path} onNavigate={onNavigate} aria-current={pathname === item.path ? "page" : undefined}>{item.label}</AppLink>)}
            </nav>}
          <div id="workspace-content" tabIndex={-1} ref={content}>
            <Suspense key={pathname} fallback={<p className="admin-workspace-state" role="status">Loading this workspace page…</p>}>
              {renderPage()}
            </Suspense>
          </div>
        </div>
        <dialog ref={dialog} className="admin-action-dialog" aria-labelledby="admin-action-title" aria-describedby="admin-action-description"
          onCancel={(event) => { event.preventDefault(); finishConfirmation(false); }}>
          <h2 id="admin-action-title">Confirm decision</h2>
          <p id="admin-action-description">{confirmation}</p>
          <div className="admin-dialog-actions">
            <button ref={cancelButton} className="secondary-button" type="button" onClick={() => finishConfirmation(false)}>Cancel</button>
            <button className="primary-button" type="button" onClick={() => finishConfirmation(true)}>Confirm decision</button>
          </div>
        </dialog>
      </div>
    </AdminWorkspaceContext.Provider>
  );
}
