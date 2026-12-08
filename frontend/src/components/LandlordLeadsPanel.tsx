import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  getMyLead,
  getMyLeadSummary,
  getMyLeads,
  getMyVacancies,
  fillMyVacancy,
  recordMyLeadRental,
  recordMyLeadUnsuccessful,
  updateMyLeadStage,
  type ContactRequest,
  type Lead,
  type LeadConversionSummary,
  type LeadDetail,
  type LeadHistoryStage,
  type LeadStage,
  type Vacancy,
} from "../api";
import AppLink from "./AppLink";
import type { Listing } from "../types/listing";

type LandlordLeadsPanelProps = {
  accessToken: string;
  contactRequests: ContactRequest[];
  focusLeadId?: number | null;
  listings: Listing[];
  onNavigate: (path: string) => void;
};

const nextStages: Record<LeadStage, LeadStage[]> = {
  NEW: ["CONTACTED", "UNSUCCESSFUL"],
  CONTACTED: ["VIEWING_SCHEDULED", "INTERESTED", "UNSUCCESSFUL"],
  VIEWING_SCHEDULED: ["VIEWING_COMPLETED", "UNSUCCESSFUL"],
  VIEWING_COMPLETED: ["INTERESTED", "UNSUCCESSFUL"],
  INTERESTED: ["RENTED", "UNSUCCESSFUL"],
  RENTED: [],
  UNSUCCESSFUL: [],
};

const stageLabels: Record<LeadStage, string> = {
  NEW: "New",
  CONTACTED: "Contacted",
  VIEWING_SCHEDULED: "Viewing scheduled",
  VIEWING_COMPLETED: "Viewing completed",
  INTERESTED: "Interested",
  RENTED: "Rented",
  UNSUCCESSFUL: "Unsuccessful",
};

const historyStageLabels: Record<LeadHistoryStage, string> = {
  ...stageLabels,
  DISPUTED: "Disputed (legacy history)",
};

const summaryStages: Array<{
  key: keyof LeadConversionSummary["stages"];
  label: string;
}> = [
  { key: "new", label: "New" },
  { key: "contacted", label: "Contacted" },
  { key: "viewing_scheduled", label: "Viewing scheduled" },
  { key: "viewing_completed", label: "Viewing completed" },
  { key: "interested", label: "Interested" },
  { key: "rented", label: "Rented" },
  { key: "unsuccessful", label: "Unsuccessful" },
  { key: "disputed", label: "Open disputes" },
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

function replaceLead(leads: Lead[], updatedLead: Lead): Lead[] {
  return leads.map((lead) =>
    lead.lead_id === updatedLead.lead_id ? updatedLead : lead,
  );
}

export default function LandlordLeadsPanel({
  accessToken,
  contactRequests,
  focusLeadId = null,
  listings,
  onNavigate,
}: LandlordLeadsPanelProps) {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [summary, setSummary] = useState<LeadConversionSummary | null>(null);
  const [leadDetails, setLeadDetails] = useState<Record<number, LeadDetail>>(
    {},
  );
  const [openActionId, setOpenActionId] = useState<number | null>(null);
  const [selectedStages, setSelectedStages] = useState<
    Record<number, LeadStage | "">
  >({});
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [vacancies, setVacancies] = useState<Vacancy[]>([]);
  const [selectedVacancies, setSelectedVacancies] = useState<
    Record<number, number | "">
  >({});
  const [moveInDates, setMoveInDates] = useState<Record<number, string>>({});
  const [expandedLeadId, setExpandedLeadId] = useState<number | null>(null);
  const [loadingDetailId, setLoadingDetailId] = useState<number | null>(null);
  const [updatingLeadId, setUpdatingLeadId] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadLeads(): Promise<void> {
      try {
        const [loadedLeads, loadedSummary, loadedVacancies] = await Promise.all([
          getMyLeads(accessToken),
          getMyLeadSummary(accessToken),
          getMyVacancies(accessToken),
        ]);
        if (active) {
          setLeads(loadedLeads);
          setSummary(loadedSummary);
          setVacancies(loadedVacancies);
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
        .getElementById(`landlord-lead-${focusLeadId}`)
        ?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [focusLeadId, isLoading, leads]);

  async function refreshLeads(): Promise<void> {
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const [loadedLeads, loadedSummary, loadedVacancies] = await Promise.all([
        getMyLeads(accessToken),
        getMyLeadSummary(accessToken),
        getMyVacancies(accessToken),
      ]);
      setLeads(loadedLeads);
      setSummary(loadedSummary);
      setVacancies(loadedVacancies);
      setLeadDetails({});
      setExpandedLeadId(null);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsLoading(false);
    }
  }

  async function toggleHistory(leadId: number): Promise<void> {
    setErrorMessage(null);
    if (expandedLeadId === leadId) {
      setExpandedLeadId(null);
      return;
    }

    setExpandedLeadId(leadId);
    if (leadDetails[leadId] !== undefined) {
      return;
    }

    setLoadingDetailId(leadId);
    try {
      const detail = await getMyLead(accessToken, leadId);
      setLeadDetails((current) => ({ ...current, [leadId]: detail }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setLoadingDetailId(null);
    }
  }

  async function handleStageUpdate(
    event: FormEvent<HTMLFormElement>,
    lead: Lead,
  ): Promise<void> {
    event.preventDefault();
    const stage = selectedStages[lead.lead_id];
    if (stage === undefined || stage === "") {
      setErrorMessage("Choose a valid next stage.");
      return;
    }

    const note = notes[lead.lead_id]?.trim() ?? "";
    if (stage === "UNSUCCESSFUL" && note.length === 0) {
      setErrorMessage("Add a reason before marking this lead unsuccessful.");
      return;
    }

    setErrorMessage(null);
    setNotice(null);
    setUpdatingLeadId(lead.lead_id);
    try {
      if (stage === "RENTED") {
        const request = contactRequests.find(
          (item) => item.request_id === lead.contact_request_id,
        );
        const roomVacancies = vacancies.filter(
          (vacancy) => vacancy.listing_id === lead.listing_id,
        );
        const activeVacancies = roomVacancies.filter((vacancy) =>
          ["upcoming", "open", "paused"].includes(vacancy.status),
        );
        const vacancyWorkflowRequired =
          request?.vacancy_id != null || activeVacancies.length > 0;

        if (vacancyWorkflowRequired) {
          const vacancyId =
            selectedVacancies[lead.lead_id] ??
            (request?.vacancy_id ?? "");
          const vacancy = roomVacancies.find(
            (item) => item.vacancy_id === vacancyId,
          );
          if (vacancy === undefined || vacancy.status !== "open") {
            throw new Error(
              "Select the correct open vacancy before recording occupancy.",
            );
          }
          const moveInDate =
            moveInDates[lead.lead_id] ?? vacancy.availability_date;
          if (moveInDate.length === 0) {
            throw new Error("Enter the tenant's move-in date.");
          }

          const completion = await fillMyVacancy(
            accessToken,
            vacancy.vacancy_id,
            {
              tenant_id: lead.tenant_id,
              move_in_date: moveInDate,
              lead_id: lead.lead_id,
            },
          );
          setNotice(
            completion.unlinked_enquiry_count > 0
              ? `Vacancy filled. ${completion.unlinked_enquiry_count} legacy enquiry/enquiries remain unlinked and were not changed; review them individually.`
              : "Vacancy filled and occupancy recorded.",
          );
          setSelectedStages((current) => ({ ...current, [lead.lead_id]: "" }));
          setNotes((current) => ({ ...current, [lead.lead_id]: "" }));
          await refreshLeads();
          return;
        }
      }

      const updatedLead =
        stage === "RENTED"
          ? await recordMyLeadRental(accessToken, lead.lead_id, note || undefined)
          : stage === "UNSUCCESSFUL"
            ? await recordMyLeadUnsuccessful(
                accessToken,
                lead.lead_id,
                note,
              )
            : await updateMyLeadStage(
                accessToken,
                lead.lead_id,
                stage,
                note || undefined,
              );
      setLeads((current) => replaceLead(current, updatedLead));
      setLeadDetails((current) => ({
        ...current,
        [lead.lead_id]: updatedLead,
      }));
      setSelectedStages((current) => ({ ...current, [lead.lead_id]: "" }));
      setNotes((current) => ({ ...current, [lead.lead_id]: "" }));
      setNotice(`Lead updated to ${stageLabels[updatedLead.stage]}.`);
      try {
        setSummary(await getMyLeadSummary(accessToken));
      } catch (error: unknown) {
        setErrorMessage(
          `Lead updated, but the conversion summary could not be refreshed: ${getErrorMessage(error)}`,
        );
      }
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setUpdatingLeadId(null);
    }
  }

  return (
    <section
      aria-labelledby="landlord-leads-heading"
      className="landlord-panel landlord-leads-panel"
    >
      <div className="landlord-section-heading">
        <div>
          <p className="landlord-section-eyebrow">LEAD CONVERSION</p>
          <h2 id="landlord-leads-heading">Lead pipeline</h2>
        </div>
        <button
          className="secondary-button"
          disabled={isLoading}
          onClick={() => void refreshLeads()}
          type="button"
        >
          Refresh leads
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

      {summary !== null && (
        <details className="workspace-disclosure">
          <summary>Lead totals and conversion</summary>
          <div className="landlord-lead-summary">
            <article>
              <span>Total leads</span>
              <strong>{summary.total_leads}</strong>
            </article>
            <article>
              <span>Closed leads</span>
              <strong>{summary.closed_leads}</strong>
            </article>
            <article>
              <span>Conversion rate</span>
              <strong>{summary.conversion_rate.toFixed(1)}%</strong>
            </article>
          </div>
          <div aria-label="Leads by stage" className="landlord-lead-stage-counts">
            {summaryStages.map(({ key, label }) => (
              <span key={key}>
                {label} <strong>{summary.stages[key]}</strong>
              </span>
            ))}
          </div>
        </details>
      )}

      {isLoading && <p role="status">Loading leads...</p>}
      {!isLoading && errorMessage === null && leads.length === 0 && (
        <p className="landlord-empty-state">
          No leads yet. Leads are created automatically when tenants send
          contact requests for your rooms.
        </p>
      )}

      {!isLoading && leads.length > 0 && (
        <ul className="landlord-list landlord-lead-list">
          {leads.map((lead) => {
            const request = contactRequests.find(
              (item) => item.request_id === lead.contact_request_id,
            );
            const roomVacancies = vacancies.filter(
              (vacancy) => vacancy.listing_id === lead.listing_id,
            );
            const activeVacancies = roomVacancies.filter((vacancy) =>
              ["upcoming", "open", "paused"].includes(vacancy.status),
            );
            const vacancyWorkflowRequired =
              request?.vacancy_id != null || activeVacancies.length > 0;
            const openVacancies = roomVacancies.filter(
              (vacancy) => vacancy.status === "open",
            );
            const selectedVacancyId =
              selectedVacancies[lead.lead_id] ??
              (request?.vacancy_id != null ? request.vacancy_id : "");
            const selectedVacancy = roomVacancies.find(
              (vacancy) => vacancy.vacancy_id === selectedVacancyId,
            );
            const listing = listings.find(
              (item) => item.listing_id === lead.listing_id,
            );
            const actions =
              lead.dispute_status === "open" ? [] : nextStages[lead.stage];
            const selectedStage = selectedStages[lead.lead_id] ?? "";
            const detail = leadDetails[lead.lead_id];

            return (
              <li
                className="landlord-lead-card"
                id={`landlord-lead-${lead.lead_id}`}
                key={lead.lead_id}
              >
                <div className="landlord-lead-card-heading">
                  <div>
                    <h3>{request?.tenant_name ?? "Tenant enquiry"}</h3>
                    <p>
                      {request?.listing_title ??
                        listing?.title ??
                        "Room"}
                    </p>
                    <p>Enquiry received {formatDate(lead.created_at)}</p>
                  </div>
                  <span
                    className={`landlord-lead-stage stage-${lead.stage.toLowerCase()}`}
                  >
                    {stageLabels[lead.stage]}
                  </span>
                </div>

                {lead.rented_at !== null && (
                  <p className="landlord-lead-outcome">
                    Recorded rented {formatDate(lead.rented_at)}
                  </p>
                )}
                {lead.unsuccessful_reason !== null && (
                  <p className="landlord-lead-outcome">
                    Outcome reason: {lead.unsuccessful_reason}
                  </p>
                )}

                <div className="workspace-lead-card-actions">
                {request?.conversation_id != null && (
                  <AppLink
                    className="landlord-request-conversation-link"
                    href={`/conversations?conversation_id=${request.conversation_id}`}
                    onNavigate={onNavigate}
                  >
                    Continue in platform messages
                  </AppLink>
                )}

                {actions.length > 0 && (
                  <button type="button" className="secondary-button"
                    aria-expanded={openActionId === lead.lead_id}
                    onClick={() => setOpenActionId((current) => current === lead.lead_id ? null : lead.lead_id)}>
                    {openActionId === lead.lead_id ? "Close stage update" : "Update stage"}
                  </button>
                )}
                </div>
                {actions.length > 0 && openActionId === lead.lead_id && (
                  <form
                    className="landlord-lead-update"
                    onSubmit={(event) => void handleStageUpdate(event, lead)}
                  >
                    <label>
                      Update stage
                      <select
                        onChange={(event) => {
                          const value = event.currentTarget.value;
                          const stage = actions.find(
                            (candidate) => candidate === value,
                          );
                          setSelectedStages((current) => ({
                            ...current,
                            [lead.lead_id]: stage ?? "",
                          }));
                        }}
                        value={selectedStage}
                      >
                        <option value="">Choose an update</option>
                        {actions.map((stage) => (
                          <option key={stage} value={stage}>
                            {stageLabels[stage]}
                          </option>
                        ))}
                      </select>
                    </label>
                    {selectedStage === "RENTED" &&
                    vacancyWorkflowRequired ? (
                      <>
                        <p className="landlord-lead-private-note">
                          Tenant to record:{" "}
                          {request?.tenant_name ??
                            `Tenant account ${lead.tenant_id}`}
                        </p>
                        {openVacancies.length > 0 ? (
                          <>
                            <label>
                              Open vacancy
                              <select
                                onChange={(event) =>
                                  setSelectedVacancies((current) => ({
                                    ...current,
                                    [lead.lead_id]:
                                      event.currentTarget.value === ""
                                        ? ""
                                        : Number(event.currentTarget.value),
                                  }))
                                }
                                required
                                value={selectedVacancyId}
                              >
                                <option value="">Choose the vacancy</option>
                                {openVacancies.map((vacancy) => (
                                  <option
                                    key={vacancy.vacancy_id}
                                    value={vacancy.vacancy_id}
                                  >
                                    Available {vacancy.availability_date} ·{" "}
                                    {vacancy.status}
                                  </option>
                                ))}
                              </select>
                            </label>
                            {request?.vacancy_id == null && (
                              <p className="landlord-lead-private-note">
                                This enquiry is not linked to a vacancy. Your
                                selection will explicitly associate this lead
                                and enquiry during completion.
                              </p>
                            )}
                            <label>
                              Tenant move-in date
                              <input
                                min={selectedVacancy?.availability_date}
                                onChange={(event) =>
                                  setMoveInDates((current) => ({
                                    ...current,
                                    [lead.lead_id]: event.currentTarget.value,
                                  }))
                                }
                                required
                                type="date"
                                value={
                                  moveInDates[lead.lead_id] ??
                                  selectedVacancy?.availability_date ??
                                  ""
                                }
                              />
                            </label>
                          </>
                        ) : (
                          <p className="message message-error" role="alert">
                            No open vacancy is available for this room. Only
                            an open vacancy can be marked as filled.
                          </p>
                        )}
                      </>
                    ) : (
                      <label>
                        {selectedStage === "UNSUCCESSFUL"
                          ? "Reason (required)"
                          : "Private note (optional)"}
                        <textarea
                          maxLength={2000}
                          onChange={(event) =>
                            setNotes((current) => ({
                              ...current,
                              [lead.lead_id]: event.currentTarget.value,
                            }))
                          }
                          required={selectedStage === "UNSUCCESSFUL"}
                          rows={2}
                          value={notes[lead.lead_id] ?? ""}
                        />
                        <span className="landlord-lead-private-note">
                          Internal notes are not shown to tenants.
                        </span>
                      </label>
                    )}
                    <button
                      className="primary-button"
                      disabled={
                        updatingLeadId !== null ||
                        selectedStage === "" ||
                        (selectedStage === "RENTED" &&
                          vacancyWorkflowRequired &&
                          (selectedVacancy === undefined ||
                            selectedVacancy.status !== "open")) ||
                        (selectedStage === "UNSUCCESSFUL" &&
                          (notes[lead.lead_id]?.trim().length ?? 0) === 0)
                      }
                      type="submit"
                    >
                      {updatingLeadId === lead.lead_id
                        ? "Saving..."
                        : "Save update"}
                    </button>
                  </form>
                )}

                {lead.dispute_status === "open" && (
                  <p className="landlord-lead-dispute">
                    This lead is under admin review. Stage updates are paused.
                  </p>
                )}

                <button
                  aria-expanded={expandedLeadId === lead.lead_id}
                  className="landlord-lead-history-toggle"
                  onClick={() => void toggleHistory(lead.lead_id)}
                  type="button"
                >
                  {expandedLeadId === lead.lead_id
                    ? "Hide stage history"
                    : "View stage history"}
                </button>
                {expandedLeadId === lead.lead_id && (
                  <div className="landlord-lead-history">
                    {loadingDetailId === lead.lead_id && (
                      <p role="status">Loading stage history...</p>
                    )}
                    {detail !== undefined && detail.history.length === 0 && (
                      <p>No stage changes have been recorded.</p>
                    )}
                    {detail !== undefined && detail.history.length > 0 && (
                      <ol>
                        {detail.history.map((item) => (
                          <li key={item.history_id}>
                            <strong>
                              {item.from_stage === null
                                ? "Created"
                                : historyStageLabels[item.from_stage]}
                              {" → "}
                              {historyStageLabels[item.to_stage]}
                            </strong>
                            <time dateTime={item.changed_at}>
                              {formatDate(item.changed_at)}
                            </time>
                            {item.note !== null && <p>{item.note}</p>}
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
