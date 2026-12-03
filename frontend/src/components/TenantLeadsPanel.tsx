import { useEffect, useState } from "react";

import {
  getMyLeadEnquiries,
  getMyLeadEnquiry,
  type LeadHistoryStage,
  type TenantLead,
  type TenantLeadDetail,
} from "../api";

type TenantLeadsPanelProps = {
  accessToken: string;
  focusLeadId?: number | null;
  onNavigate: (path: string) => void;
};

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

const disputeLabels = {
  none: "No dispute",
  open: "Under review",
  resolved: "Dispute resolved",
  dismissed: "Dispute dismissed",
} as const;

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

export default function TenantLeadsPanel({
  accessToken,
  focusLeadId = null,
  onNavigate,
}: TenantLeadsPanelProps) {
  const [leads, setLeads] = useState<TenantLead[]>([]);
  const [details, setDetails] = useState<Record<number, TenantLeadDetail>>({});
  const [expandedLeadId, setExpandedLeadId] = useState<number | null>(null);
  const [loadingLeadId, setLoadingLeadId] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadLeads(): Promise<void> {
      try {
        const result = await getMyLeadEnquiries(accessToken);
        if (active) {
          setLeads(result);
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

    void loadLeads();
    return () => {
      active = false;
    };
  }, [accessToken]);

  useEffect(() => {
    if (
      focusLeadId === null ||
      isLoading ||
      !leads.some((lead) => lead.lead_id === focusLeadId)
    ) {
      return;
    }
    const frame = window.requestAnimationFrame(() => {
      document
        .getElementById(`tenant-lead-${focusLeadId}`)
        ?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [focusLeadId, isLoading, leads]);

  async function toggleHistory(leadId: number): Promise<void> {
    setErrorMessage(null);
    if (expandedLeadId === leadId) {
      setExpandedLeadId(null);
      return;
    }

    setExpandedLeadId(leadId);
    if (details[leadId] !== undefined) {
      return;
    }

    setLoadingLeadId(leadId);
    try {
      const detail = await getMyLeadEnquiry(accessToken, leadId);
      setDetails((current) => ({ ...current, [leadId]: detail }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setLoadingLeadId(null);
    }
  }

  return (
    <section aria-labelledby="tenant-leads-heading" className="tenant-panel">
      <div className="tenant-panel-heading">
        <div>
          <p className="tenant-eyebrow tenant-eyebrow-muted">YOUR ENQUIRIES</p>
          <h2 id="tenant-leads-heading">Lead tracking</h2>
        </div>
      </div>

      <p className="tenant-leads-intro">
        Follow the progress of contact requests you have sent to landlords.
      </p>
      {errorMessage !== null && (
        <p className="message message-error" role="alert">
          {errorMessage}
        </p>
      )}
      {isLoading && (
        <p className="tenant-inline-state" role="status">
          Loading your lead records...
        </p>
      )}
      {!isLoading && errorMessage === null && leads.length === 0 && (
        <div className="tenant-empty-state">
          <h3>No lead records yet</h3>
          <p>
            Leads appear here when you send contact requests about rooms.
          </p>
        </div>
      )}
      {!isLoading && leads.length > 0 && (
        <ul className="tenant-lead-list">
          {leads.map((lead) => {
            const detail = details[lead.lead_id];
            return (
              <li
                className="tenant-lead-card"
                id={`tenant-lead-${lead.lead_id}`}
                key={lead.lead_id}
              >
                <div className="tenant-lead-heading">
                  <div>
                    <h3>{lead.listing_title}</h3>
                    <p>{lead.listing_address}</p>
                    <time dateTime={lead.created_at}>
                      Enquiry sent {formatDate(lead.created_at)}
                    </time>
                  </div>
                  <span className="tenant-lead-stage">
                    {stageLabels[lead.stage]}
                  </span>
                </div>
                <p className="tenant-lead-dispute-status">
                  Dispute status: {disputeLabels[lead.dispute_status]}
                </p>
                <div className="tenant-lead-actions">
                  {lead.dispute_status === "open" ? (
                    <span className="tenant-inline-state">
                      This record is already under review.
                    </span>
                  ) : (
                    <button
                      className="secondary-button"
                      onClick={() =>
                        onNavigate(
                          `/tenant/reports?target=lead&lead_id=${lead.lead_id}`,
                        )
                      }
                      type="button"
                    >
                      Report incorrect record
                    </button>
                  )}
                  <button
                    aria-expanded={expandedLeadId === lead.lead_id}
                    className="tenant-history-button"
                    onClick={() => void toggleHistory(lead.lead_id)}
                    type="button"
                  >
                    {expandedLeadId === lead.lead_id
                      ? "Hide status history"
                      : "View status history"}
                  </button>
                </div>
                {expandedLeadId === lead.lead_id && (
                  <div className="tenant-lead-history">
                    {loadingLeadId === lead.lead_id && (
                      <p role="status">Loading status history...</p>
                    )}
                    {detail !== undefined && detail.history.length === 0 && (
                      <p>No status changes have been recorded.</p>
                    )}
                    {detail !== undefined && detail.history.length > 0 && (
                      <ol>
                        {detail.history.map((item) => (
                          <li key={item.history_id}>
                            <strong>
                              {item.from_stage === null
                                ? "Enquiry received"
                                : stageLabels[item.from_stage]}
                              {" → "}
                              {stageLabels[item.to_stage]}
                            </strong>
                            <time dateTime={item.changed_at}>
                              {formatDate(item.changed_at)}
                            </time>
                          </li>
                        ))}
                      </ol>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
