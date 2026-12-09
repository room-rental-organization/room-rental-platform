import { useCallback, useState } from "react";

import { buildApiUrl, getAdminOperationsOverview, type AdminOperationsOverview } from "../api";
import { useAdminWorkspace } from "../components/AdminWorkspaceContext";
import AppLink from "../components/AppLink";
import { adminDestinations } from "./adminRoutes";
import { useInventoryQuery } from "./useInventoryQuery";
import "./AdminOperationsDashboardPage.css";

const priorityQueues: { path: string; label: string; metric?: keyof AdminOperationsOverview }[] = [
  { path: "/admin/listings", label: "Listings awaiting moderation" },
  { path: "/admin/trust", label: "Verification requests", metric: "pending_verifications" },
  { path: "/admin/reports", label: "Outstanding reports", metric: "outstanding_reports" },
  { path: "/admin/leads", label: "Open rental disputes", metric: "open_disputes" },
  { path: "/admin/support", label: "Open support cases", metric: "open_support_cases" },
  { path: "/admin/abuse", label: "Open abuse indicators", metric: "open_abuse_indicators" },
];

const healthChecks = [
  { path: "/health", label: "Application", field: "status" },
  { path: "/health/database", label: "Database connectivity", field: "database" },
  { path: "/api/v1/health/worker", label: "Notification worker", field: "status" },
] as const;

async function checkHealth(path: string, field: string, signal: AbortSignal): Promise<string> {
  try {
    const response = await fetch(buildApiUrl(path), {
      cache: "no-store", credentials: "omit", redirect: "error",
      signal: AbortSignal.any([signal, AbortSignal.timeout(6000)]),
    });
    if (response.status === 503 && response.headers.get("content-type")?.includes("application/json")) {
      if (path === "/api/v1/health/worker") {
        const data = await response.json() as { detail?: { status?: string } } | null;
        if (data?.detail?.status === "stale") return "Heartbeat stale";
        return "Worker diagnostic unavailable";
      }
      return "Service reported unavailable";
    }
    if (!response.ok) return "Diagnostic unavailable";
    const data: unknown = await response.json();
    if (data && typeof data === "object" && field in data) {
      const status = (data as Record<string, unknown>)[field];
      if (path === "/api/v1/health/worker" && status === "healthy") return "Recent heartbeat";
      if (path !== "/api/v1/health/worker" && status === "ok") return "Verified";
    }
    return "Diagnostic unavailable";
  } catch {
    return "Diagnostic unavailable";
  }
}

function AdminDiagnostics({ onNavigate, notificationAccess }: {
  onNavigate: (path: string) => void;
  notificationAccess: boolean;
}) {
  const [requested, setRequested] = useState(false);
  const read = useCallback((signal: AbortSignal) => requested
    ? Promise.all(healthChecks.map(({ path, field }) => checkHealth(path, field, signal))) : Promise.resolve(null), [requested]);
  const diagnostics = useInventoryQuery(read);
  const results = diagnostics.result.status === "success" ? diagnostics.result.data : null;
  return (
    <section className="workspace-card admin-diagnostics" aria-labelledby="admin-diagnostics-heading">
      <div className="admin-overview-heading-row">
        <h2 id="admin-diagnostics-heading">Platform diagnostics</h2>
        <button className="secondary-button" type="button" disabled={requested && diagnostics.result.status === "loading"}
          onClick={() => requested ? diagnostics.retry() : setRequested(true)}>
          {requested ? "Check again" : "Run checks"}
        </button>
      </div>
      <dl className="admin-diagnostics-list" aria-live="polite">
        {healthChecks.map(({ label }, index) =>
          <div key={label}><dt>{label}</dt><dd>{results?.[index] ?? (requested ? "Checking…" : "Not checked")}</dd></div>)}
        <div><dt>Notification processing</dt><dd>{notificationAccess
          ? <AppLink href="/admin/notifications" onNavigate={onNavigate}>View delivery records</AppLink>
          : "Diagnostic access required"}</dd></div>
        {["AI services", "WhatsApp integration", "Media storage"].map((label) =>
          <div key={label}><dt>{label}</dt><dd>Unknown · no diagnostic</dd></div>)}
      </dl>
      <p>Database connectivity checks whether a query can run. Notification records show processing outcomes.</p>
    </section>
  );
}

const numbers = new Intl.NumberFormat("en-ZA");
const dateTime = new Intl.DateTimeFormat("en-ZA", { dateStyle: "medium", timeStyle: "short" });

export default function AdminOperationsDashboardPage({ accessToken, onNavigate }: {
  accessToken: string;
  onNavigate: (path: string) => void;
}) {
  const { permissions } = useAdminWorkspace();
  const canReadOverview = permissions.includes("operations.read");
  const readOverview = useCallback((signal: AbortSignal) => canReadOverview
    ? getAdminOperationsOverview(accessToken, signal) : Promise.resolve(null), [accessToken, canReadOverview]);
  const overview = useInventoryQuery(readOverview);
  const metrics = overview.result.status === "success" ? overview.result.data : null;
  const allowed = adminDestinations.filter(({ permission }) => permissions.includes(permission));
  const permittedQueues = priorityQueues.filter(({ path }) => allowed.some((item) => item.path === path));
  const activity = Array.isArray(metrics?.recent_activity) ? metrics.recent_activity : [];

  return (
    <main className="admin-operations-page">
      <header className="workspace-heading"><div><h1>Operations overview</h1><p>Find work that needs attention and check platform activity.</p></div></header>

      {canReadOverview && overview.result.status === "loading" && <p role="status">Loading operational counts…</p>}
      {canReadOverview && overview.result.status === "error" && <div className="message message-error" role="alert">
        <p>Operational counts are temporarily unavailable.</p>
        <button className="secondary-button" type="button" onClick={overview.retry}>Retry overview</button>
      </div>}

      <section aria-labelledby="admin-overview-queues">
        <h2 id="admin-overview-queues">Needs attention</h2>
        {permittedQueues.length === 0 && <p>No review queues are assigned to this account.</p>}
        <ul className="admin-overview-queues">
          {permittedQueues.map(({ path, label, metric }) => {
            const count = metric === undefined ? null : metrics?.[metric];
            return <li key={path}>
              <AppLink className="workspace-card admin-overview-queue" href={path} onNavigate={onNavigate}>
                <strong>{label}</strong>
                <span>{typeof count === "number" ? numbers.format(count) : "Open queue"} <span aria-hidden="true">→</span></span>
              </AppLink>
            </li>;
          })}
        </ul>
      </section>

      {metrics && <section aria-labelledby="admin-overview-stats">
        <h2 id="admin-overview-stats">Platform activity</h2>
        <dl className="admin-overview-metrics">
          {([
            ["Active accounts", metrics.active_accounts], ["Restricted accounts", metrics.restricted_accounts],
            ["Registered tenants", metrics.registered_tenants], ["Registered landlords", metrics.registered_landlords],
            ["Open vacancies", metrics.open_vacancies], ["Listings with moderation history", metrics.moderated_listings],
          ] as const).map(([label, value]) =>
            <div className="workspace-card" key={label}><dt>{label}</dt><dd>{typeof value === "number" ? numbers.format(value) : "Unavailable"}</dd></div>)}
        </dl>
      </section>}

      {allowed.length > 0 && <details className="workspace-disclosure workspace-card">
        <summary>All administration modules</summary>
        <ul className="admin-overview-destinations">
          {allowed.map(({ path, label }) => <li key={path}><AppLink href={path} onNavigate={onNavigate}>{label}</AppLink></li>)}
        </ul>
      </details>}

      {metrics && <section className="workspace-card" aria-labelledby="admin-recent-heading">
        <div className="admin-overview-heading-row">
          <h2 id="admin-recent-heading">Recent administrative activity</h2>
          {permissions.includes("audit.read") && <AppLink href="/admin/audit" onNavigate={onNavigate}>Open audit log</AppLink>}
        </div>
        {activity.length === 0 ? <p>No administrative activity recorded.</p> : <table className="admin-recent-activity" aria-label="Recent administrative activity">
          <thead><tr><th scope="col">Event</th><th scope="col">Action</th><th scope="col">Time</th></tr></thead>
          <tbody>
          {activity.map((item, index) => {
            const date = new Date(item.created_at);
            return <tr key={`${item.event_type}-${item.target_id}-${item.created_at}-${index}`}>
              <th scope="row">{item.event_type.replaceAll("_", " ")}</th>
              <td>{item.action.replaceAll("_", " ")} · Record #{item.target_id}</td>
              <td>{Number.isNaN(date.getTime()) ? "Date unavailable" : dateTime.format(date)}</td>
            </tr>;
          })}
          </tbody>
        </table>}
      </section>}

      {canReadOverview && <AdminDiagnostics onNavigate={onNavigate} notificationAccess={permissions.includes("notifications.read")} />}
    </main>
  );
}
