import { useEffect, useState } from "react";

import { useAdminWorkspace } from "../components/AdminWorkspaceContext";

import {
  addReportNote,
  assignReportToSelf,
  dismissReport,
  escalateReport,
  getAdminReports,
  getReportHistory,
  resolveReport,
  setReportPriority,
  type ReportReason,
  type ReportHistoryRecord,
  type ReportPriority,
  type ReportResponse,
  type ReportStatus,
  type UserProfile,
} from "../api";

type AdminReportsPageProps = {
  accessToken: string;
  profile: UserProfile;
  onBackToDashboard: () => void;
  onOpenLeadDisputes: () => void;
  onSignOut: () => void;
};

const statusOptions: { value: ReportStatus | "all"; label: string }[] = [
  { value: "all", label: "All reports" },
  { value: "open", label: "Open" },
  { value: "under_review", label: "Under review" },
  { value: "resolved", label: "Resolved" },
  { value: "dismissed", label: "Dismissed" },
];
const reasonOptions: ReportReason[] = [
  "scam",
  "fake_listing",
  "inaccurate_info",
  "abusive",
  "misleading_price",
  "incorrect_availability",
  "unauthorized_property",
  "harassment",
  "fake_account",
  "suspicious_payment_request",
  "policy_violation",
  "other",
];

const noteStyle = {
  background: "#fff",
  border: "1px solid #dfe3e7",
  borderRadius: 8,
  color: "#182b36",
  font: "inherit",
  minHeight: 78,
  padding: "10px 12px",
  resize: "vertical" as const,
  width: "100%",
};

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "The request could not be completed. Please try again.";
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }
  return new Intl.DateTimeFormat("en-ZA", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function getTargetLabel(report: ReportResponse): string {
  if (report.lead_id !== null) {
    return `Lead #${report.lead_id}`;
  }
  if (report.target_user_id !== null) {
    const accountLabel = `Account #${report.target_user_id}`;
    return report.listing_id === null
      ? accountLabel
      : `${accountLabel} · Listing #${report.listing_id}`;
  }
  return report.listing_id === null
    ? "Target unavailable"
    : `Listing #${report.listing_id}`;
}

export default function AdminReportsPage({
  accessToken,
  profile,
  onBackToDashboard,
  onOpenLeadDisputes,
  onSignOut,
}: AdminReportsPageProps) {
  const { permissions, confirmAction } = useAdminWorkspace();
  const canManage = permissions.includes("reports.manage");
  const canResolve = permissions.includes("reports.resolve");
  const [reload, setReload] = useState(0);
  const [reports, setReports] = useState<ReportResponse[]>([]);
  const [statusFilter, setStatusFilter] = useState<ReportStatus | "all">(
    "open",
  );
  const [reasonFilter, setReasonFilter] = useState<ReportReason | "all">("all");
  const [priorityFilter, setPriorityFilter] = useState<
    ReportPriority | "all"
  >("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [targetFilter, setTargetFilter] = useState("all");
  const visibleReports = reports.filter((report) => targetFilter === "all"
    || (targetFilter === "listing" && report.listing_id !== null && report.lead_id === null)
    || (targetFilter === "lead" && report.lead_id !== null)
    || (targetFilter === "account" && report.target_user_id !== null));
  const [appliedSearch, setAppliedSearch] = useState("");
  const [historyByReport, setHistoryByReport] = useState<
    Record<number, ReportHistoryRecord[]>
  >({});
  const [expandedHistory, setExpandedHistory] = useState<number[]>([]);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [priorities, setPriorities] = useState<
    Record<number, ReportPriority>
  >({});
  const [busyReportId, setBusyReportId] = useState<number | null>(null);
  const [historyLoadingId, setHistoryLoadingId] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setErrorMessage(null);

    async function loadReports(): Promise<void> {
      try {
        const currentReports = await getAdminReports(
          accessToken,
          statusFilter === "all" ? undefined : statusFilter,
          {
            reason: reasonFilter === "all" ? undefined : reasonFilter,
            priority: priorityFilter === "all" ? undefined : priorityFilter,
            query: appliedSearch || undefined,
          },
        );
        if (active) {
          setReports(currentReports);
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

    void loadReports();
    return () => {
      active = false;
    };
  }, [accessToken, appliedSearch, priorityFilter, reasonFilter, statusFilter, reload]);

  async function runAction(
    reportId: number,
    action: () => Promise<ReportResponse>,
    successMessage: string,
  ): Promise<void> {
    setBusyReportId(reportId);
    setErrorMessage(null);
    setNotice(null);
    try {
      const updatedReport = await action();
      setReports((currentReports) => {
        const remainsInFilter =
          (statusFilter === "all" || updatedReport.status === statusFilter) &&
          (reasonFilter === "all" || updatedReport.reason === reasonFilter) &&
          (priorityFilter === "all" ||
            updatedReport.priority === priorityFilter);
        if (!remainsInFilter) {
          return currentReports.filter(
            (report) => report.report_id !== reportId,
          );
        }
        return currentReports.map((report) =>
          report.report_id === reportId ? updatedReport : report,
        );
      });
      setHistoryByReport((current) => {
        const next = { ...current };
        delete next[reportId];
        return next;
      });
      setNotice(successMessage);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setBusyReportId(null);
    }
  }

  async function toggleHistory(reportId: number): Promise<void> {
    setErrorMessage(null);
    if (expandedHistory.includes(reportId)) {
      setExpandedHistory((current) =>
        current.filter((id) => id !== reportId),
      );
      return;
    }

    setExpandedHistory((current) => [...current, reportId]);
    if (historyByReport[reportId] !== undefined) {
      return;
    }

    setHistoryLoadingId(reportId);
    try {
      const history = await getReportHistory(accessToken, reportId);
      setHistoryByReport((current) => ({ ...current, [reportId]: history }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
      setExpandedHistory((current) =>
        current.filter((id) => id !== reportId),
      );
    } finally {
      setHistoryLoadingId(null);
    }
  }

  function renderReport(report: ReportResponse) {
    const note = notes[report.report_id] ?? "";
    const historyIsExpanded = expandedHistory.includes(report.report_id);
    const history = historyByReport[report.report_id];
    const isBusy = busyReportId !== null;

    return (
      <li
        key={report.report_id}
        style={{
          background: "#fff",
          border: "1px solid #e3e7ed",
          borderRadius: 10,
          display: "grid",
          gap: 14,
          padding: 18,
        }}
      >
        <div
          style={{
            alignItems: "center",
            display: "flex",
            flexWrap: "wrap",
            gap: 10,
            justifyContent: "space-between",
          }}
        >
          <h3 style={{ color: "#182b36", margin: 0 }}>
            Report #{report.report_id}
          </h3>
          <span className="role-chip">
            {report.priority} priority · {report.status.replaceAll("_", " ")}
          </span>
        </div>

        <details className="admin-context"><summary>Review report</summary><div className="admin-context-inner">
        <dl
          style={{
            display: "grid",
            gap: "10px 20px",
            gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
            margin: 0,
          }}
        >
          <div>
            <dt style={{ color: "#77868d", fontSize: 13 }}>Target</dt>
            <dd style={{ margin: "4px 0 0" }}>{getTargetLabel(report)}</dd>
          </div>
          <div>
            <dt style={{ color: "#77868d", fontSize: 13 }}>Reason</dt>
            <dd style={{ margin: "4px 0 0" }}>
              {report.reason.replaceAll("_", " ")}
            </dd>
          </div>
          <div>
            <dt style={{ color: "#77868d", fontSize: 13 }}>Submitted by</dt>
            <dd style={{ margin: "4px 0 0" }}>Tenant #{report.tenant_id}</dd>
          </div>
          <div>
            <dt style={{ color: "#77868d", fontSize: 13 }}>Assigned admin</dt>
            <dd style={{ margin: "4px 0 0" }}>
              {report.admin_id === null
                ? "Not assigned"
                : `Admin #${report.admin_id}`}
            </dd>
          </div>
        </dl>

        <p style={{ lineHeight: 1.6, margin: 0 }}>
          {report.details ?? "No additional details provided."}
        </p>
        {report.lead_id !== null && permissions.includes("disputes.read") && (
          <button
            className="secondary-button"
            onClick={onOpenLeadDisputes}
            type="button"
          >
            Open lead dispute queue
          </button>
        )}
        <time
          dateTime={report.created_at}
          style={{ color: "#77868d", fontSize: 13 }}
        >
          Submitted {formatDate(report.created_at)}
        </time>
        {report.closed_at !== null && (
          <p style={{ color: "#566873", margin: 0 }}>
            Closed {formatDate(report.closed_at)} ·{" "}
            {report.closure_reason ?? "No closure reason recorded."}
          </p>
        )}

        {report.status === "under_review" && (canManage || canResolve) && (
          <label
            style={{
              color: "#344852",
              display: "grid",
              fontSize: 14,
              fontWeight: 650,
              gap: 7,
            }}
          >
            Investigation note or required closure reason
            <textarea
              maxLength={2000}
              onChange={(event) =>
                setNotes((current) => ({
                  ...current,
                  [report.report_id]: event.target.value,
                }))
              }
              rows={3}
              style={noteStyle}
              value={note}
            />
          </label>
        )}

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: 8,
          }}
        >
          {canManage && report.status === "open" && report.admin_id === null && (
            <button
              className="primary-button"
              disabled={isBusy}
              onClick={() =>
                void runAction(
                  report.report_id,
                  () => assignReportToSelf(accessToken, report.report_id),
                  `Report #${report.report_id} is now under review.`,
                )
              }
              style={{ margin: 0, width: "auto" }}
              type="button"
            >
              Assign to me
            </button>
          )}
          {report.status === "under_review" && (
            <>
              {canManage && <label className="admin-priority-control">
                Priority
                <select
                  onChange={(event) =>
                    setPriorities((current) => ({
                      ...current,
                      [report.report_id]: event.target.value as ReportPriority,
                    }))
                  }
                  value={priorities[report.report_id] ?? report.priority}
                >
                  {(["low", "normal", "high", "urgent"] as const).map(
                    (priority) => (
                      <option key={priority} value={priority}>
                        {priority}
                      </option>
                    ),
                  )}
                </select>
                <button
                  className="secondary-button"
                  disabled={isBusy || note.trim().length === 0}
                  onClick={() =>
                    void runAction(
                      report.report_id,
                      () =>
                        setReportPriority(
                          accessToken,
                          report.report_id,
                          priorities[report.report_id] ?? report.priority,
                          note.trim(),
                        ),
                      `Priority for report #${report.report_id} was updated.`,
                    )
                  }
                  type="button"
                >
                  Update priority
                </button>
              </label>}
              {canManage && <button
                className="secondary-button"
                disabled={isBusy || note.trim().length === 0}
                onClick={() =>
                  void runAction(
                    report.report_id,
                    () =>
                      addReportNote(
                        accessToken,
                        report.report_id,
                        note.trim(),
                      ),
                    `An internal note was added to report #${report.report_id}.`,
                  )
                }
                type="button"
              >
                Add internal note
              </button>}
              {canResolve && <button
                className="primary-button"
                disabled={isBusy || note.trim().length === 0}
                onClick={async () => {
                  if (
                    await confirmAction(
                      `Resolve report #${report.report_id}? This will not resolve an associated lead dispute.`,
                    )
                  ) {
                    void runAction(
                      report.report_id,
                      () =>
                        resolveReport(accessToken, report.report_id, {
                          note: note.trim(),
                        }),
                      report.lead_id === null
                        ? `Report #${report.report_id} was resolved.`
                        : `Report #${report.report_id} was resolved; its lead dispute remains a separate decision.`,
                    );
                  }
                }}
                style={{ margin: 0, width: "auto" }}
                type="button"
              >
                Resolve
              </button>}
              {canResolve && <button
                className="secondary-button"
                disabled={isBusy || !note.trim()}
                onClick={async () => {
                  if (
                    await confirmAction(
                      `Dismiss report #${report.report_id}? This will not resolve an associated lead dispute.`,
                    )
                  ) {
                    void runAction(
                      report.report_id,
                      () =>
                        dismissReport(accessToken, report.report_id, {
                          note: note.trim(),
                        }),
                      `Report #${report.report_id} was dismissed.`,
                    );
                  }
                }}
                type="button"
              >
                Dismiss
              </button>}
              {canManage && <button
                className="secondary-button"
                disabled={isBusy || note.trim().length === 0}
                onClick={async () => {
                  if (
                    await confirmAction(
                      `Escalate report #${report.report_id} as urgent?`,
                    )
                  ) {
                    void runAction(
                      report.report_id,
                      () =>
                        escalateReport(
                          accessToken,
                          report.report_id,
                          note.trim(),
                        ),
                      `Report #${report.report_id} was escalated.`,
                    );
                  }
                }}
                type="button"
              >
                Escalate
              </button>}
            </>
          )}
          <button
            className="secondary-button"
            disabled={historyLoadingId === report.report_id}
            onClick={() => void toggleHistory(report.report_id)}
            type="button"
          >
            {historyLoadingId === report.report_id
              ? "Loading history..."
              : historyIsExpanded
                ? "Hide history"
                : "View history"}
          </button>
        </div>

        {historyIsExpanded && (
          <section aria-label={`History for report ${report.report_id}`}>
            <h4 style={{ color: "#182b36", margin: "0 0 8px" }}>
              Report history
            </h4>
            {history?.length === 0 && <p>No history records yet.</p>}
            {history !== undefined && history.length > 0 && (
              <ol style={{ display: "grid", gap: 8, paddingLeft: 22 }}>
                {history.map((item) => (
                  <li key={item.history_id}>
                    <strong>{item.action.replaceAll("_", " ")}</strong>
                    {" · "}
                    {formatDate(item.created_at)}
                    {" · User #"}
                    {item.actor_user_id}
                    {item.note !== null && <p>{item.note}</p>}
                  </li>
                ))}
              </ol>
            )}
          </section>
        )}
        </div></details>
      </li>
    );
  }

  return (
    <main className="page-shell">
      <section
        aria-labelledby="admin-reports-heading"
        style={{
          background: "#f7f8fa",
          border: "1px solid #e3e7ed",
          borderRadius: 14,
          margin: "0 auto",
          maxWidth: 1000,
          padding: 28,
          width: "100%",
        }}
      >
        <header
          style={{
            alignItems: "center",
            display: "flex",
            flexWrap: "wrap",
            gap: 16,
            justifyContent: "space-between",
            marginBottom: 20,
          }}
        >
          <div>
            <p className="eyebrow">Room Rentals · Administration</p>
            <h1 id="admin-reports-heading">Report queue</h1>
            <p className="intro" style={{ marginBottom: 0 }}>
              Welcome, {profile.full_name}. Review, assign, prioritize, and close reports. Closing a report does not resolve an associated lead dispute.
            </p>
          </div>
          <button
            className="secondary-button"
            onClick={onSignOut}
            type="button"
          >
            Sign out
          </button>
        </header>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            setAppliedSearch(searchQuery.trim());
          }}
          style={{
            alignItems: "end",
            display: "flex",
            flexWrap: "wrap",
            gap: 12,
            marginBottom: 20,
          }}
        >
          <label
            style={{
              color: "#344852",
              display: "grid",
              fontSize: 14,
              fontWeight: 650,
              gap: 7,
              maxWidth: 280,
              width: "100%",
            }}
          >
            Filter reports
            <select
              onChange={(event) =>
                setStatusFilter(event.target.value as ReportStatus | "all")
              }
              style={noteStyle}
              value={statusFilter}
            >
              {statusOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label
            style={{
              color: "#344852",
              display: "grid",
              fontSize: 14,
              fontWeight: 650,
              gap: 7,
              maxWidth: 250,
              width: "100%",
            }}
          >
            Category
            <select
              onChange={(event) =>
                setReasonFilter(event.target.value as ReportReason | "all")
              }
              style={noteStyle}
              value={reasonFilter}
            >
              <option value="all">All categories</option>
              {reasonOptions.map((reason) => (
                <option key={reason} value={reason}>
                  {reason.replaceAll("_", " ")}
                </option>
              ))}
            </select>
          </label>
          <label
            style={{
              color: "#344852",
              display: "grid",
              fontSize: 14,
              fontWeight: 650,
              gap: 7,
              maxWidth: 200,
              width: "100%",
            }}
          >
            Priority
            <select
              onChange={(event) =>
                setPriorityFilter(
                  event.target.value as ReportPriority | "all",
                )
              }
              style={noteStyle}
              value={priorityFilter}
            >
              <option value="all">All priorities</option>
              {(["low", "normal", "high", "urgent"] as const).map(
                (priority) => (
                  <option key={priority} value={priority}>
                    {priority}
                  </option>
                ),
              )}
            </select>
          </label>
          <label
            style={{
              color: "#344852",
              display: "grid",
              flex: "1 1 220px",
              fontSize: 14,
              fontWeight: 650,
              gap: 7,
            }}
          >
            Search report details or record ID
            <input
              maxLength={100}
              onChange={(event) => setSearchQuery(event.target.value)}
              style={noteStyle}
              value={searchQuery}
            />
          </label>
          <button className="primary-button" style={{ margin: 0 }} type="submit">
            Search
          </button>
          <button
            className="secondary-button"
            onClick={onBackToDashboard}
            type="button"
          >
            Back to listing moderation
          </button>
        </form>

        {errorMessage !== null && (
          <div className="message message-error" role="alert"><p>{errorMessage}</p>
            <button className="secondary-button" type="button" onClick={() => setReload((count) => count + 1)}>Reload reports</button>
          </div>
        )}
        {notice !== null && (
          <p className="message message-success" role="status">
            {notice}
          </p>
        )}
        {isLoading && <p role="status">Loading report queue...</p>}
        {!isLoading && errorMessage === null && visibleReports.length === 0 && (
          <p>No reports match this filter.</p>
        )}
        <label className="workspace-filter">Target in loaded reports
          <select value={targetFilter} onChange={(event) => setTargetFilter(event.target.value)}>
            <option value="all">All targets</option><option value="listing">Listings</option>
            <option value="lead">Rental leads</option><option value="account">Accounts</option>
          </select>
        </label>
        <ol
          aria-label="Admin report queue"
          style={{ display: "grid", gap: 14, listStyle: "none", padding: 0 }}
        >
          {visibleReports.map(renderReport)}
        </ol>
      </section>
    </main>
  );
}
