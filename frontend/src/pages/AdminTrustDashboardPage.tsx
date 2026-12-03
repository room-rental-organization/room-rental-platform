import { useEffect, useState } from "react";

import {
  downloadAdminTrustVerificationEvidence,
  decideTrustVerification,
  getAdminTrustVerificationEvidence,
  getAdminTrustVerifications,
  getTrustVerificationHistory,
  type AdminTrustVerificationRequest,
  type TrustVerificationEvidence,
  type TrustVerificationHistoryRecord,
  type TrustVerificationStatus,
  type UserProfile,
} from "../api";

type AdminTrustDashboardPageProps = {
  embedded?: boolean;
  accessToken: string;
  profile: UserProfile;
  onBackToDashboard: () => void;
};

const filters: Array<{ value: TrustVerificationStatus | "all"; label: string }> = [
  { value: "pending", label: "Pending" },
  { value: "needs_information", label: "Needs information" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "expired", label: "Expired" },
  { value: "all", label: "All requests" },
];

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

export default function AdminTrustDashboardPage({
  embedded = false,
  accessToken,
  profile,
  onBackToDashboard,
}: AdminTrustDashboardPageProps) {
  const [requests, setRequests] = useState<AdminTrustVerificationRequest[]>([]);
  const [statusFilter, setStatusFilter] =
    useState<TrustVerificationStatus | "all">("pending");
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [histories, setHistories] = useState<
    Record<number, TrustVerificationHistoryRecord[]>
  >({});
  const [expandedHistory, setExpandedHistory] = useState<number[]>([]);
  const [evidenceByRequest, setEvidenceByRequest] = useState<
    Record<number, TrustVerificationEvidence[]>
  >({});
  const [expandedEvidence, setExpandedEvidence] = useState<number[]>([]);
  const [downloadingEvidenceId, setDownloadingEvidenceId] = useState<
    number | null
  >(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function refresh(): Promise<void> {
    const data = await getAdminTrustVerifications(
      accessToken,
      statusFilter === "all" ? undefined : statusFilter,
    );
    setRequests(data);
  }

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setErrorMessage(null);
    async function load(): Promise<void> {
      try {
        const data = await getAdminTrustVerifications(
          accessToken,
          statusFilter === "all" ? undefined : statusFilter,
        );
        if (active) {
          setRequests(data);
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
  }, [accessToken, statusFilter]);

  async function decide(
    request: AdminTrustVerificationRequest,
    action: "approve" | "reject" | "request_information",
  ): Promise<void> {
    const reason = reasons[request.request_id]?.trim() ?? "";
    if (reason.length < 1) {
      setErrorMessage("Add a decision note before continuing.");
      return;
    }
    const decisionLabel =
      action === "request_information"
        ? "request more information for"
        : `${action}`;
    if (
      !window.confirm(
        `Confirm ${decisionLabel} verification request #${request.request_id}?`,
      )
    ) {
      return;
    }
    setBusyId(request.request_id);
    setErrorMessage(null);
    setNotice(null);
    try {
      await decideTrustVerification(
        accessToken,
        request.request_id,
        action,
        reason,
      );
      setNotice(`Verification request #${request.request_id} was updated.`);
      await refresh();
      setHistories((current) => {
        const next = { ...current };
        delete next[request.request_id];
        return next;
      });
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setBusyId(null);
    }
  }

  async function toggleHistory(requestId: number): Promise<void> {
    if (expandedHistory.includes(requestId)) {
      setExpandedHistory((current) => current.filter((id) => id !== requestId));
      return;
    }
    setExpandedHistory((current) => [...current, requestId]);
    if (histories[requestId] !== undefined) {
      return;
    }
    try {
      const history = await getTrustVerificationHistory(accessToken, requestId);
      setHistories((current) => ({ ...current, [requestId]: history }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
      setExpandedHistory((current) => current.filter((id) => id !== requestId));
    }
  }

  async function toggleEvidence(requestId: number): Promise<void> {
    if (expandedEvidence.includes(requestId)) {
      setExpandedEvidence((current) =>
        current.filter((id) => id !== requestId),
      );
      return;
    }
    setExpandedEvidence((current) => [...current, requestId]);
    if (evidenceByRequest[requestId] !== undefined) {
      return;
    }
    try {
      const evidence = await getAdminTrustVerificationEvidence(
        accessToken,
        requestId,
      );
      setEvidenceByRequest((current) => ({
        ...current,
        [requestId]: evidence,
      }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
      setExpandedEvidence((current) =>
        current.filter((id) => id !== requestId),
      );
    }
  }

  async function downloadEvidence(
    requestId: number,
    evidenceId: number,
  ): Promise<void> {
    setDownloadingEvidenceId(evidenceId);
    setErrorMessage(null);
    try {
      const document = await downloadAdminTrustVerificationEvidence(
        accessToken,
        requestId,
        evidenceId,
      );
      const url = URL.createObjectURL(document);
      const anchor = window.document.createElement("a");
      anchor.href = url;
      anchor.download = `verification-evidence-${evidenceId}.bin`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setDownloadingEvidenceId(null);
    }
  }

  const Root = embedded ? "div" : "main";
  return (
    <Root className="page-shell">
      <section
        aria-labelledby="admin-trust-heading"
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
        <header
          style={{
            alignItems: "center",
            display: "flex",
            flexWrap: "wrap",
            gap: 16,
            justifyContent: "space-between",
          }}
        >
          <div>
            <p className="eyebrow">Room Rentals · Administration</p>
            <h1 id="admin-trust-heading">Trust and verification queue</h1>
            <p className="intro">
              Welcome, {profile.full_name}. Review requests and retain an
              auditable decision history.
            </p>
          </div>
          <button
            className="secondary-button"
            onClick={onBackToDashboard}
            type="button"
          >
            Back to listing moderation
          </button>
        </header>

        <p>
          Verification is not a guarantee of safety. Evidence is encrypted,
          access is audited, and files are deleted after the configured
          retention period (30 days by default) following a decision, or after
          expiry if no decision is made. Do not copy identity numbers into
          decision notes.
        </p>
        <label style={{ display: "grid", gap: 6, maxWidth: 300 }}>
          Filter requests
          <select
            onChange={(event) =>
              setStatusFilter(
                event.target.value as TrustVerificationStatus | "all",
              )
            }
            value={statusFilter}
          >
            {filters.map((filter) => (
              <option key={filter.value} value={filter.value}>
                {filter.label}
              </option>
            ))}
          </select>
        </label>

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
        {isLoading && <p role="status">Loading verification requests...</p>}
        {!isLoading && requests.length === 0 && (
          <p>No verification requests match this filter.</p>
        )}
        <ol style={{ display: "grid", gap: 14, listStyle: "none", padding: 0 }}>
          {requests.map((request) => {
            const historyIsOpen = expandedHistory.includes(request.request_id);
            return (
              <li
                key={request.request_id}
                style={{
                  background: "#fff",
                  border: "1px solid #e3e7ed",
                  borderRadius: 10,
                  display: "grid",
                  gap: 12,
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
                  <h2 style={{ margin: 0 }}>
                    {request.verification_type === "tenant_identity"
                      ? "Tenant identity verification"
                      : request.verification_type === "landlord_identity"
                        ? "Landlord identity verification"
                        : `Property authorization · Listing #${request.listing_id}`}
                  </h2>
                  <span className="role-chip">
                    {request.status.replaceAll("_", " ")}
                  </span>
                </header>
                <p>
                  Request #{request.request_id} · Account #{request.user_id} ·
                  submitted {formatDate(request.submitted_at)}
                  {request.reviewed_at !== null &&
                    ` · reviewed ${formatDate(request.reviewed_at)}`}
                  {request.expires_at !== null &&
                    ` · expires ${formatDate(request.expires_at)}`}
                </p>
                <section aria-label="Private applicant statement">
                  <h3>Applicant statement</h3>
                  <p style={{ whiteSpace: "pre-wrap" }}>
                    {request.evidence_statement}
                  </p>
                </section>
                {request.decision_reason !== null && (
                  <p>Latest decision note: {request.decision_reason}</p>
                )}
                <button
                  className="secondary-button"
                  onClick={() => void toggleEvidence(request.request_id)}
                  type="button"
                >
                  {expandedEvidence.includes(request.request_id)
                    ? "Hide private evidence"
                    : "Review private evidence"}
                </button>
                {expandedEvidence.includes(request.request_id) && (
                  <section aria-label="Private verification evidence">
                    <h3>Private evidence (administrator-only; access is logged)</h3>
                    {(evidenceByRequest[request.request_id] ?? []).length ===
                    0 ? (
                      <p>No evidence documents are available.</p>
                    ) : (
                      <ul>
                        {(evidenceByRequest[request.request_id] ?? []).map(
                          (evidence) => (
                            <li key={evidence.evidence_id}>
                              {evidence.content_type} ·{" "}
                              {Math.ceil(evidence.file_size_bytes / 1024)} KB ·{" "}
                              {formatDate(evidence.uploaded_at)}{" "}
                              <button
                                className="secondary-button"
                                disabled={
                                  downloadingEvidenceId === evidence.evidence_id
                                }
                                onClick={() =>
                                  void downloadEvidence(
                                    request.request_id,
                                    evidence.evidence_id,
                                  )
                                }
                                type="button"
                              >
                                {downloadingEvidenceId === evidence.evidence_id
                                  ? "Downloading..."
                                  : "Download"}
                              </button>
                            </li>
                          ),
                        )}
                      </ul>
                    )}
                  </section>
                )}
                {request.status === "pending" && (
                  <>
                    <label style={{ display: "grid", gap: 6 }}>
                      Review note (required; do not enter sensitive identifiers)
                      <textarea
                        maxLength={1000}
                        onChange={(event) =>
                          setReasons((current) => ({
                            ...current,
                            [request.request_id]: event.target.value,
                          }))
                        }
                        rows={3}
                        value={reasons[request.request_id] ?? ""}
                      />
                    </label>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                      <button
                        className="primary-button"
                        disabled={busyId === request.request_id}
                        onClick={() => void decide(request, "approve")}
                        type="button"
                      >
                        Approve
                      </button>
                      <button
                        className="secondary-button"
                        disabled={busyId === request.request_id}
                        onClick={() => void decide(request, "request_information")}
                        type="button"
                      >
                        Request more information
                      </button>
                      <button
                        className="secondary-button"
                        disabled={busyId === request.request_id}
                        onClick={() => void decide(request, "reject")}
                        type="button"
                      >
                        Reject
                      </button>
                    </div>
                  </>
                )}
                <button
                  className="secondary-button"
                  onClick={() => void toggleHistory(request.request_id)}
                  type="button"
                >
                  {historyIsOpen ? "Hide audit history" : "View audit history"}
                </button>
                {historyIsOpen && (
                  <ol>
                    {(histories[request.request_id] ?? []).map((entry) => (
                      <li key={entry.history_id}>
                        {entry.action.replaceAll("_", " ")} ·{" "}
                        {formatDate(entry.created_at)} ·{" "}
                        {entry.actor_type === "system"
                          ? "System"
                          : `User #${entry.actor_user_id}`}
                        {entry.note !== null && <p>{entry.note}</p>}
                      </li>
                    ))}
                  </ol>
                )}
              </li>
            );
          })}
        </ol>
      </section>
    </Root>
  );
}
