import { useEffect, useState } from "react";

import {
  getAdminOperationsOverview,
  getMyAdminPermissions,
  type AdminOperationsOverview,
  type AdminPermission,
  type UserProfile,
} from "../api";
import "./AdminOperationsDashboardPage.css";

type AdminOperationsDashboardPageProps = {
  accessToken: string;
  profile: UserProfile;
  onNavigate: (path: string) => void;
  onSignOut: () => void;
};

const modules: Array<{
  permission: AdminPermission;
  label: string;
  description: string;
  path: string;
}> = [
  {
    permission: "operations.read",
    label: "Marketplace analytics",
    description: "Review authoritative marketplace KPIs with explicit date ranges and event-history limitations.",
    path: "/admin/analytics",
  },
  {
    permission: "accounts.read",
    label: "Users and accounts",
    description: "Search accounts, review account history, manage restrictions and admin permissions.",
    path: "/admin/users",
  },
  {
    permission: "listings.review",
    label: "Listing moderation",
    description: "Review pending listings, published rooms and removed listings.",
    path: "/admin/listings",
  },
  {
    permission: "vacancies.read",
    label: "Vacancy oversight",
    description: "Search vacancies and inspect their lifecycle history.",
    path: "/admin/vacancies",
  },
  {
    permission: "verification.review",
    label: "Trust and verification",
    description: "Review verification requests and their decision histories.",
    path: "/admin/trust",
  },
  {
    permission: "reports.read",
    label: "Reports and complaints",
    description: "Assign investigations, record notes, escalate and resolve reports.",
    path: "/admin/reports",
  },
  {
    permission: "disputes.read",
    label: "Lead disputes",
    description: "Review enquiry history and make separate dispute decisions.",
    path: "/admin/leads",
  },
  {
    permission: "notifications.read",
    label: "Notification operations",
    description: "Review delivery queues and failure metrics without message content.",
    path: "/admin/notifications",
  },
  {
    permission: "audit.read",
    label: "Security audit log",
    description: "Review append-only, correlated security and administrative events.",
    path: "/admin/audit",
  },
  {
    permission: "support.read",
    label: "Support cases",
    description: "Search and manage customer assistance requests and investigation history.",
    path: "/admin/support",
  },
  {
    permission: "abuse.read",
    label: "Abuse indicators",
    description: "Investigate threshold-based activity signals without automatic enforcement.",
    path: "/admin/abuse",
  },
];

const activityLabels: Record<string, string> = {
  account_moderation: "Account moderation",
  listing_moderation: "Listing moderation",
  report: "Report",
  lead_dispute: "Lead dispute",
  verification: "Verification",
  vacancy: "Vacancy",
  admin_permission: "Admin permission",
  role_assignment: "Role assignment",
  support_case: "Support case",
  abuse_indicator: "Abuse indicator",
};

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Administrator operations are temporarily unavailable.";
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat("en-ZA", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function SummaryCard({
  label,
  value,
  detail,
}: {
  label: string;
  value: number;
  detail?: string;
}) {
  return (
    <article className="admin-operations-stat">
      <p>{label}</p>
      <strong>{value.toLocaleString("en-ZA")}</strong>
      {detail !== undefined && <small>{detail}</small>}
    </article>
  );
}

function ModuleAvailability({
  name,
  module,
}: {
  name: string;
  module: AdminOperationsOverview["subscriptions"];
}) {
  return (
    <article className="admin-operations-unavailable">
      <strong>{name}</strong>
      <p>
        {module.available
          ? "Records are available."
          : module.message ?? "This module is unavailable."}
      </p>
    </article>
  );
}

export default function AdminOperationsDashboardPage({
  accessToken,
  profile,
  onNavigate,
  onSignOut,
}: AdminOperationsDashboardPageProps) {
  const [permissions, setPermissions] = useState<AdminPermission[]>([]);
  const [overview, setOverview] = useState<AdminOperationsOverview | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setErrorMessage(null);

    async function load(): Promise<void> {
      try {
        const nextPermissions = await getMyAdminPermissions(accessToken);
        const nextOverview = nextPermissions.includes("operations.read")
          ? await getAdminOperationsOverview(accessToken)
          : null;
        if (active) {
          setPermissions(nextPermissions);
          setOverview(nextOverview);
        }
      } catch (error: unknown) {
        if (active) {
          setErrorMessage(getErrorMessage(error));
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    }

    void load();
    return () => {
      active = false;
    };
  }, [accessToken]);

  const allowedModules = modules.filter((module) =>
    permissions.includes(module.permission),
  );

  return (
    <main className="admin-operations-page">
      <header className="admin-operations-header">
        <div>
          <p className="eyebrow">ROOM RENTALS · OPERATIONS</p>
          <h1>Platform operations</h1>
          <p>
            Welcome, {profile.full_name}. Trust and operational indicators are
            sourced from platform records.
          </p>
        </div>
        <div className="admin-operations-header-actions">
          <button
            className="secondary-button"
            onClick={() => onNavigate("/")}
            type="button"
          >
            View platform
          </button>
          <button
            className="secondary-button"
            onClick={onSignOut}
            type="button"
          >
            Sign out
          </button>
        </div>
      </header>

      {errorMessage !== null && (
        <p className="message message-error" role="alert">
          {errorMessage}
        </p>
      )}
      {isLoading && <p role="status">Loading operations overview...</p>}

      {overview !== null && (
        <>
          <section aria-label="Operational overview" className="admin-operations-stats">
            <SummaryCard
              label="Tenants"
              value={overview.registered_tenants}
            />
            <SummaryCard
              label="Landlords"
              value={overview.registered_landlords}
            />
            <SummaryCard
              label="Active accounts"
              value={overview.active_accounts}
            />
            <SummaryCard
              label="Restricted accounts"
              value={overview.restricted_accounts}
            />
            <SummaryCard
              label="Open vacancies"
              value={overview.open_vacancies}
            />
            <SummaryCard
              label="Open vacancies past expiry"
              value={overview.open_vacancies_past_expiration}
            />
            <SummaryCard
              label="Upcoming vacancies overdue"
              value={overview.upcoming_vacancies_past_availability_date}
            />
            <SummaryCard
              label="Listings with moderation history"
              value={overview.moderated_listings}
            />
            <SummaryCard
              label="Pending verification"
              value={overview.pending_verifications}
            />
            <SummaryCard
              label="Outstanding reports"
              value={overview.outstanding_reports}
            />
            <SummaryCard
              label="Open lead disputes"
              value={overview.open_disputes}
            />
            <SummaryCard
              label="Open support cases"
              value={overview.open_support_cases}
            />
            <SummaryCard
              label="Open abuse indicators"
              value={overview.open_abuse_indicators}
            />
          </section>

          <section
            aria-labelledby="admin-operations-integrations"
            className="admin-operations-integration-grid"
          >
            <h2 id="admin-operations-integrations">Untracked record systems</h2>
            <ModuleAvailability name="Subscriptions" module={overview.subscriptions} />
            <ModuleAvailability name="Payments" module={overview.payments} />
          </section>

          <section
            aria-labelledby="admin-operations-activity"
            className="admin-operations-activity"
          >
            <h2 id="admin-operations-activity">Recent administrative activity</h2>
            {overview.recent_activity.length === 0 ? (
              <p>No administrative activity has been recorded yet.</p>
            ) : (
              <ol>
                {overview.recent_activity.map((activity, index) => (
                  <li
                    key={`${activity.event_type}-${activity.target_id}-${activity.created_at}-${index}`}
                  >
                    <strong>
                      {activityLabels[activity.event_type] ??
                        activity.event_type.replaceAll("_", " ")}
                    </strong>
                    {" · "}
                    {activity.action.replaceAll("_", " ")}
                    {" · Record #"}
                    {activity.target_id}
                    {" · "}
                    {activity.actor_user_id === null
                      ? "System"
                      : `Admin #${activity.actor_user_id}`}
                    {" · "}
                    {formatDate(activity.created_at)}
                  </li>
                ))}
              </ol>
            )}
          </section>
        </>
      )}

      {permissions.length > 0 && (
        <section
          aria-labelledby="admin-operations-modules"
          className="admin-operations-modules"
        >
          <h2 id="admin-operations-modules">Administration modules</h2>
          <div className="admin-operations-module-grid">
            {allowedModules.map((module) => (
              <button
                className="admin-operations-module"
                key={module.path}
                onClick={() => onNavigate(module.path)}
                type="button"
              >
                <strong>{module.label}</strong>
                <span>{module.description}</span>
                <span aria-hidden="true">Open module →</span>
              </button>
            ))}
          </div>
        </section>
      )}
      {!isLoading && permissions.length === 0 && errorMessage === null && (
        <p>You do not currently have administrator module permissions.</p>
      )}
    </main>
  );
}
