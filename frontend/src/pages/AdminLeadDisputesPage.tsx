import { useEffect, useState } from "react";

import { useAdminWorkspace } from "../components/AdminWorkspaceContext";

import {
  dismissAdminLeadDispute,
  getAdminLeadDisputes,
  resolveAdminLeadDispute,
  type AdminLeadDispute,
  type LeadHistoryStage,
  type LeadResolutionStage,
  type LeadStage,
  type UserProfile,
} from "../api";

type AdminLeadDisputesPageProps = {
  accessToken: string;
  profile: UserProfile;
  onBackToDashboard: () => void;
  onSignOut: () => void;
};

const stages: Array<{ value: LeadResolutionStage; label: string }> = [
  { value: "NEW", label: "New" },
  { value: "CONTACTED", label: "Contacted" },
  { value: "VIEWING_SCHEDULED", label: "Viewing scheduled" },
  { value: "VIEWING_COMPLETED", label: "Viewing completed" },
  { value: "INTERESTED", label: "Interested" },
  { value: "RENTED", label: "Rented" },
  { value: "UNSUCCESSFUL", label: "Unsuccessful" },
];

const stageLabels: Record<LeadHistoryStage, string> = {
  NEW: "New",
  CONTACTED: "Contacted",
  VIEWING_SCHEDULED: "Viewing scheduled",
  VIEWING_COMPLETED: "Viewing completed",
  INTERESTED: "Interested",
  RENTED: "Rented",
  UNSUCCESSFUL: "Unsuccessful",
  DISPUTED: "Disputed (legacy history)",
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

export default function AdminLeadDisputesPage({
  accessToken,
  profile,
  onBackToDashboard,
  onSignOut,
}: AdminLeadDisputesPageProps) {
  const { permissions, confirmAction } = useAdminWorkspace();
  const canResolve = permissions.includes("disputes.resolve");
  const [query, setQuery] = useState("");
  const [disputes, setDisputes] = useState<AdminLeadDispute[]>([]);
  const [selectedStages, setSelectedStages] = useState<
    Record<number, LeadStage>
  >({});
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [busyLeadId, setBusyLeadId] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadDisputes(): Promise<void> {
      try {
        const currentDisputes = await getAdminLeadDisputes(accessToken);
        if (active) {
          setDisputes(currentDisputes);
          setErrorMessage(null);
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

    void loadDisputes();
    return () => {
      active = false;
    };
  }, [accessToken]);

  async function refreshDisputes(): Promise<void> {
    setIsLoading(true);
    setErrorMessage(null);
    try {
      setDisputes(await getAdminLeadDisputes(accessToken));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsLoading(false);
    }
  }

  async function finishDispute(
    dispute: AdminLeadDispute,
    disposition: "resolve" | "dismiss",
  ): Promise<void> {
    if (!canResolve || busyLeadId !== null) return;
    const reason = reasons[dispute.lead_id]?.trim() ?? "";
    if (reason.length === 0) {
      setErrorMessage("Enter a reason for this dispute decision.");
      return;
    }
    const confirmation =
      disposition === "resolve"
        ? `Resolve the dispute for lead #${dispute.lead_id} as ${selectedStages[dispute.lead_id] ?? dispute.stage}?`
        : `Dismiss the dispute for lead #${dispute.lead_id} without changing its stage?`;
    if (!await confirmAction(confirmation)) {
      return;
    }

    setBusyLeadId(dispute.lead_id);
    setErrorMessage(null);
    setNotice(null);
    try {
      if (disposition === "resolve") {
        await resolveAdminLeadDispute(
          accessToken,
          dispute.lead_id,
          selectedStages[dispute.lead_id] ?? dispute.stage,
          reason,
        );
        setNotice(`Dispute for lead #${dispute.lead_id} was resolved.`);
      } else {
        await dismissAdminLeadDispute(
          accessToken,
          dispute.lead_id,
          reason,
        );
        setNotice(`Dispute for lead #${dispute.lead_id} was dismissed.`);
      }
      setDisputes((current) =>
        current.filter((item) => item.lead_id !== dispute.lead_id),
      );
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setBusyLeadId(null);
    }
  }

  return (
    <main className="page-shell">
      <section
        aria-labelledby="admin-lead-disputes-heading"
        style={{
          background: "#f7f8fa",
          border: "1px solid #e3e7ed",
          borderRadius: 14,
          margin: "0 auto",
          maxWidth: 1050,
          padding: 28,
          width: "100%",
        }}
      >
        <div
          style={{
            alignItems: "center",
            display: "flex",
            flexWrap: "wrap",
            gap: 12,
            justifyContent: "space-between",
          }}
        >
          <div>
            <p className="eyebrow">ADMIN WORKSPACE · LEAD MANAGEMENT</p>
            <h1 id="admin-lead-disputes-heading">Rental disputes</h1>
            <p className="intro">
              Review tenant reports, lead-stage history, and make an audited
              decision. Welcome, {profile.full_name}.
            </p>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button
              className="secondary-button"
              onClick={onBackToDashboard}
              type="button"
            >
              Back to admin dashboard
            </button>
            <button
              className="secondary-button"
              onClick={onSignOut}
              type="button"
            >
              Sign out
            </button>
          </div>
        </div>

        <div style={{ marginTop: 18 }}>
          <button
            className="secondary-button"
            disabled={isLoading}
            onClick={() => void refreshDisputes()}
            type="button"
          >
            Refresh queue
          </button>
        </div>

        {errorMessage !== null && (
          <p className="message message-error" role="alert">
            {errorMessage}
          </p>
        )}
        {notice !== null && (
          <p className="message message-success" role="status">
            {notice}
          </p>
        )}
        {isLoading && <p role="status">Loading lead disputes...</p>}
        {!isLoading && errorMessage === null && disputes.length === 0 && (
          <p>No open lead disputes need review.</p>
        )}

        <label className="workspace-filter">Search open disputes
          <input type="search" value={query} placeholder="Listing or lead ID" onChange={(event) => setQuery(event.target.value)} />
        </label>
        <ol
          aria-label="Open lead disputes"
          style={{
            display: "grid",
            gap: 16,
            listStyle: "none",
            margin: "18px 0 0",
            padding: 0,
          }}
        >
          {disputes.filter(({ listing_title, lead_id }) => `${listing_title} ${lead_id}`.toLowerCase().includes(query.trim().toLowerCase())).map((dispute) => {
            const reason = reasons[dispute.lead_id] ?? "";
            const isBusy = busyLeadId === dispute.lead_id;
            return (
              <li
                key={dispute.lead_id}
                style={{
                  background: "#fff",
                  border: "1px solid #e3e7ed",
                  borderRadius: 12,
                  display: "grid",
                  gap: 14,
                  padding: 18,
                }}
              >
                <header
                  style={{
                    alignItems: "center",
                    display: "flex",
                    flexWrap: "wrap",
                    gap: 8,
                    justifyContent: "space-between",
                  }}
                >
                  <h2 style={{ color: "#203247", fontSize: 18, margin: 0 }}>
                    Lead #{dispute.lead_id} · {stageLabels[dispute.stage]}
                  </h2>
                  <span className="role-chip">
                    Report {dispute.report_status.replaceAll("_", " ")}
                  </span>
                </header>

                <details className="admin-context"><summary>Review dispute</summary><div className="admin-context-inner">
                <dl
                  style={{
                    display: "grid",
                    gap: "10px 20px",
                    gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))",
                    margin: 0,
                  }}
                >
                  <div>
                    <dt>Tenant</dt>
                    <dd>{dispute.tenant_name}</dd>
                  </div>
                  <div>
                    <dt>Landlord</dt>
                    <dd>{dispute.landlord_name}</dd>
                  </div>
                  <div>
                    <dt>Listing</dt>
                    <dd>
                      {dispute.listing_title} · {dispute.listing_address}
                    </dd>
                  </div>
                  <div>
                    <dt>Report</dt>
                    <dd>
                      #{dispute.report_id} ·{" "}
                      {dispute.report_reason.replaceAll("_", " ")} ·{" "}
                      {formatDate(dispute.report_created_at)}
                    </dd>
                  </div>
                </dl>

                <section aria-label={`Report details for lead ${dispute.lead_id}`}>
                  <h3 style={{ fontSize: 14, margin: "0 0 6px" }}>
                    Tenant report details
                  </h3>
                  <p style={{ lineHeight: 1.55, margin: 0 }}>
                    {dispute.report_details ?? "No additional details provided."}
                  </p>
                </section>

                <section aria-label={`Lead history for lead ${dispute.lead_id}`}>
                  <h3 style={{ fontSize: 14, margin: "0 0 6px" }}>
                    Lead stage history
                  </h3>
                  {dispute.history.length === 0 ? (
                    <p>No stage changes have been recorded.</p>
                  ) : (
                    <ol style={{ display: "grid", gap: 7, margin: 0, paddingLeft: 22 }}>
                      {dispute.history.map((item) => (
                        <li key={item.history_id}>
                          {item.from_stage === null
                            ? "Enquiry received"
                            : stageLabels[item.from_stage] ?? item.from_stage}
                          {" → "}
                          {stageLabels[item.to_stage] ?? item.to_stage}
                          {" · "}
                          {formatDate(item.changed_at)}
                          {" · Admin/actor #"}
                          {item.actor_user_id}
                          {item.note !== null && <p>{item.note}</p>}
                        </li>
                      ))}
                    </ol>
                  )}
                </section>

                <section
                  aria-label={`Report investigation history for lead ${dispute.lead_id}`}
                >
                  <h3 style={{ fontSize: 14, margin: "0 0 6px" }}>
                    Report investigation history
                  </h3>
                  <ol style={{ display: "grid", gap: 7, margin: 0, paddingLeft: 22 }}>
                    {dispute.report_history.map((item) => (
                      <li key={item.history_id}>
                        {item.action.replaceAll("_", " ")}
                        {" · "}
                        {formatDate(item.created_at)}
                        {" · User #"}
                        {item.actor_user_id}
                        {item.note !== null && <p>{item.note}</p>}
                      </li>
                    ))}
                  </ol>
                </section>

                <section
                  aria-label={`Lead dispute decisions for lead ${dispute.lead_id}`}
                >
                  <h3 style={{ fontSize: 14, margin: "0 0 6px" }}>
                    Lead dispute decisions
                  </h3>
                  {dispute.dispute_history.length === 0 ? (
                    <p>No lead dispute decisions have been recorded.</p>
                  ) : (
                    <ol style={{ display: "grid", gap: 7, margin: 0, paddingLeft: 22 }}>
                      {dispute.dispute_history.map((item) => (
                        <li key={item.history_id}>
                          {item.action.replaceAll("_", " ")}
                          {" · "}
                          {formatDate(item.created_at)}
                          {" · User #"}
                          {item.actor_user_id}
                          {item.reason !== null && <p>{item.reason}</p>}
                        </li>
                      ))}
                    </ol>
                  )}
                </section>

                {canResolve && <>
                <label style={{ display: "grid", gap: 6 }}>
                  Resolution reason (required)
                  <textarea
                    maxLength={2000}
                    onChange={(event) =>
                      setReasons((current) => ({
                        ...current,
                        [dispute.lead_id]: event.target.value,
                      }))
                    }
                    required
                    rows={3}
                    value={reason}
                  />
                </label>

                <label style={{ display: "grid", gap: 6 }}>
                  Correct conversion stage
                  <select
                    onChange={(event) => {
                      const stage = stages.find(
                        (candidate) =>
                          candidate.value === event.currentTarget.value,
                      );
                      if (stage !== undefined) {
                        setSelectedStages((current) => ({
                          ...current,
                          [dispute.lead_id]: stage.value,
                        }));
                      }
                    }}
                    value={selectedStages[dispute.lead_id] ?? dispute.stage}
                  >
                    {stages
                      .filter(
                        (stage) =>
                          stage.value !== "RENTED" ||
                          dispute.stage === "RENTED",
                      )
                      .map((stage) => (
                      <option key={stage.value} value={stage.value}>
                        {stage.label}
                      </option>
                      ))}
                  </select>
                </label>

                <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                  <button
                    className="primary-button"
                    disabled={isBusy || reason.trim().length === 0}
                    onClick={() => void finishDispute(dispute, "resolve")}
                    type="button"
                  >
                    {isBusy ? "Saving..." : "Resolve dispute"}
                  </button>
                  <button
                    className="secondary-button"
                    disabled={isBusy || reason.trim().length === 0}
                    onClick={() => void finishDispute(dispute, "dismiss")}
                    type="button"
                  >
                    Dismiss dispute
                  </button>
                </div>
                </>}
                <p style={{ color: "#53665e", fontSize: 12, margin: 0 }}>
                  Dismissing preserves the lead’s current conversion stage.
                  Resolving records your selected stage. This is a separate
                  decision from report closure; closed reports remain available
                  in this queue until the lead dispute is decided. Rental
                  completion must use the vacancy workflow.
                </p>
                </div></details>
              </li>
            );
          })}
        </ol>
      </section>
    </main>
  );
}
