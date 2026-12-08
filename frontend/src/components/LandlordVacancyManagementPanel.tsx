import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  cancelVacancy,
  fillMyVacancy,
  getMyLeads,
  getMyVacancyMatches,
  getMyVacancyEvents,
  getMyVacancies,
  getMyVacancySummary,
  openVacancy,
  pauseVacancy,
  resumeVacancy,
  type ContactRequest,
  type Lead,
  type Vacancy,
  type VacancyCompletion,
  type VacancyLifecycleEvent,
  type VacancyMatchPage,
  type VacancySummary,
} from "../api";
import type { Listing } from "../types/listing";
import TrustStatusLabel from "./TrustStatusLabel";
import { vacancyError } from "../pages/inventoryVacancyActions";

type LandlordVacancyManagementPanelProps = {
  accessToken: string;
  contactRequests: ContactRequest[];
  contactRequestError: string | null;
  isLoadingContactRequests: boolean;
  isLoadingListings: boolean;
  listings: Listing[];
  onMarkVacant: (listing: Listing) => void;
  onEditVacancy: (vacancy: Vacancy) => void;
  focusVacancyId?: number | null;
  focusedOnly?: boolean;
  openFocusedMatches?: boolean;
  onViewRegisteredInterest?: () => void;
  onVacancyChanged: () => Promise<void>;
  refreshVersion: number;
};

type VacancyCardProps = {
  accessToken: string;
  vacancy: Vacancy;
  listing: Listing | undefined;
  enquiryCount: number | null;
  isUpdating: boolean;
  onOpen: () => void;
  onPause: () => void;
  onResume: () => void;
  onCancel: () => void;
  onFill: () => void;
  onEdit: () => void;
  focusMatches: boolean;
  onViewRegisteredInterest?: () => void;
};

const emptySummary: VacancySummary = {
  total_vacancies: 0,
  upcoming: 0,
  open: 0,
  paused: 0,
  filled: 0,
  cancelled: 0,
  expired: 0,
};

const activeStatuses = new Set(["upcoming", "open", "paused"]);

export function getEligibleVacancyListings(
  listings: Listing[],
  vacancies: Vacancy[],
  isVacancyDataAvailable: boolean,
): Listing[] {
  if (!isVacancyDataAvailable) {
    return [];
  }

  const activeListingIds = new Set(
    vacancies
      .filter((vacancy) => activeStatuses.has(vacancy.status))
      .map((vacancy) => vacancy.listing_id),
  );
  return listings.filter(
    (listing) =>
      listing.status === "active" &&
      !activeListingIds.has(listing.listing_id),
  );
}

function formatVacancyDate(value: string): string {
  const date = new Date(value.length === 10 ? `${value}T12:00:00` : value);
  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }
  return new Intl.DateTimeFormat("en-ZA", { dateStyle: "medium" }).format(date);
}

function formatEventDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }
  return new Intl.DateTimeFormat("en-ZA", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function formatRent(value: string | number): string {
  return `R ${Number(value).toLocaleString("en-ZA", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function statusLabel(status: Vacancy["status"]): string {
  return `${status.charAt(0).toUpperCase()}${status.slice(1)}`;
}

const eventLabels: Record<VacancyLifecycleEvent["event_type"], string> = {
  created: "Vacancy created",
  opened: "Vacancy opened",
  paused: "Vacancy paused",
  resumed: "Vacancy resumed",
  updated: "Vacancy details updated",
  filled: "Vacancy filled",
  cancelled: "Vacancy cancelled",
  expired: "Vacancy expired",
};

type VacancyLifecycleHistoryProps = {
  events: VacancyLifecycleEvent[] | null;
  isLoading: boolean;
  error: string | null;
};

export function VacancyLifecycleHistory({
  events,
  isLoading,
  error,
}: VacancyLifecycleHistoryProps) {
  if (isLoading) {
    return <p role="status">Loading lifecycle history...</p>;
  }
  if (error !== null) {
    return (
      <p className="message message-error" role="alert">
        Lifecycle history could not be loaded: {error}
      </p>
    );
  }
  if (events === null) {
    return null;
  }
  if (events.length === 0) {
    return (
      <p className="landlord-empty-state">
        Historical lifecycle event data is unavailable for vacancies created
        before event tracking began.
      </p>
    );
  }

  return (
    <ol className="landlord-vacancy-event-list">
      {events.map((event) => {
        const changedFields = event.event_metadata?.changed_fields;
        const fieldLabels = Array.isArray(changedFields)
          ? changedFields.filter(
              (field): field is string => typeof field === "string",
            )
          : [];
        return (
          <li key={event.event_id}>
            <div className="landlord-vacancy-event-heading">
              <strong>{eventLabels[event.event_type]}</strong>
              <time dateTime={event.occurred_at}>
                {formatEventDate(event.occurred_at)}
              </time>
            </div>
            {event.previous_status === null ? (
              <p>Status: {statusLabel(event.new_status)}</p>
            ) : event.previous_status !== event.new_status ? (
              <p>
                Previous: {statusLabel(event.previous_status)}; New:{" "}
                {statusLabel(event.new_status)}
              </p>
            ) : null}
            {fieldLabels.length > 0 && (
              <p>
                Changed:{" "}
                {fieldLabels.map((field) => field.replace(/_/g, " ")).join(", ")}
              </p>
            )}
            <p>
              Actor:{" "}
              {event.actor_type === "system"
                ? "System"
                : (event.actor_name ??
                  (event.actor_user_id === null
                    ? "User no longer available"
                    : `User #${event.actor_user_id}`))}
            </p>
          </li>
        );
      })}
    </ol>
  );
}

type VacancyMatchResultsProps = {
  matches: VacancyMatchPage | null;
  isLoading: boolean;
  isLoadingMore: boolean;
  error: string | null;
  onLoadMore: () => void;
  onRefresh: () => void;
};

export function VacancyMatchResults({
  matches,
  isLoading,
  isLoadingMore,
  error,
  onLoadMore,
  onRefresh,
}: VacancyMatchResultsProps) {
  if (isLoading && matches === null) {
    return <p role="status">Finding eligible Ready-to-Move tenants...</p>;
  }
  if (error !== null && matches === null) {
    return (
      <>
        <p className="message message-error" role="alert">
          Tenant matches could not be loaded: {error}
        </p>
        <button
          className="secondary-button"
          onClick={onRefresh}
          type="button"
        >
          Try again
        </button>
      </>
    );
  }
  if (matches === null) {
    return null;
  }
  if (matches.items.length === 0) {
    return (
      <>
        <p className="landlord-empty-state" role="status">
          No eligible Ready-to-Move profiles match this vacancy right now.
        </p>
        <button className="secondary-button" type="button" onClick={onRefresh}>Refresh matches</button>
      </>
    );
  }

  return (
    <>
      <div className="landlord-vacancy-match-toolbar">
        <p>
          Showing {matches.items.length} of {matches.total} eligible profiles.
        </p>
        <button
          className="secondary-button"
          disabled={isLoadingMore}
          onClick={onRefresh}
          type="button"
        >
          Refresh matches
        </button>
      </div>
      {error !== null && (
        <p className="message message-error" role="alert">
          More matches could not be loaded: {error}
        </p>
      )}
      <ol className="landlord-vacancy-match-list">
        {matches.items.map((match, index) => (
          <li key={`${match.compatibility_score}-${index}`}>
            <div className="landlord-vacancy-match-heading">
              <strong>Preference match</strong>
              <span>{Number(match.compatibility_score).toFixed(2)}/100</span>
            </div>
            {match.tenant_trust !== null && (
              <>
                <dl className="landlord-vacancy-match-profile">
                  <div>
                    <dt>Tenant phone</dt>
                    <dd>
                      <TrustStatusLabel
                        confirmedAt={match.tenant_trust.phone_confirmed_at}
                        status={match.tenant_trust.phone_status}
                      />
                    </dd>
                  </div>
                  <div>
                    <dt>Tenant identity</dt>
                    <dd>
                      <TrustStatusLabel
                        confirmedAt={
                          match.tenant_trust.identity_confirmed_at
                        }
                        status={match.tenant_trust.identity_status}
                      />
                    </dd>
                  </div>
                </dl>
                <p>{match.tenant_trust.verification_disclaimer}</p>
              </>
            )}
            {match.tenant_trust === null && (
              <p>Tenant trust information is unavailable.</p>
            )}
            <details className="landlord-vacancy-match-details">
              <summary>View rental preferences and match reasons</summary>
              <ul className="landlord-vacancy-match-eligibility">
                {match.eligibility_explanations.map((explanation) => (
                  <li key={explanation}>{explanation}</li>
                ))}
              </ul>
              <dl className="landlord-vacancy-match-profile">
                <div>
                  <dt>Preferred areas</dt>
                  <dd>{match.profile.preferred_locations.join(", ")}</dd>
                </div>
                <div>
                  <dt>Budget</dt>
                  <dd>
                    {match.profile.minimum_budget === null
                      ? "No minimum"
                      : formatRent(match.profile.minimum_budget)}{" "}
                    – {formatRent(match.profile.maximum_budget)}
                  </dd>
                </div>
                <div>
                  <dt>Accommodation</dt>
                  <dd>
                    {match.profile.preferred_room_type === null
                      ? "No preference"
                      : match.profile.preferred_room_type.replace(/_/g, " ")}
                  </dd>
                </div>
                <div>
                  <dt>Expected move-in</dt>
                  <dd>
                    {formatVacancyDate(match.profile.expected_move_in_date)}
                  </dd>
                </div>
                {match.profile.required_amenities.length > 0 && (
                  <div>
                    <dt>Required amenities</dt>
                    <dd>{match.profile.required_amenities.join(", ")}</dd>
                  </div>
                )}
              </dl>
              <ul className="landlord-vacancy-match-reasons">
                {match.criteria.map((criterion) => (
                  <li key={criterion.criterion}>
                    <span>{criterion.explanation}</span>
                    <strong>
                      {Number(criterion.points_awarded).toFixed(2)}/
                      {criterion.maximum_points}
                    </strong>
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ol>
      {matches.has_more && (
        <button
          className="secondary-button"
          disabled={isLoadingMore}
          onClick={onLoadMore}
          type="button"
        >
          {isLoadingMore ? "Loading more matches..." : "Load more matches"}
        </button>
      )}
    </>
  );
}

export function VacancyCard({
  accessToken,
  vacancy,
  listing,
  enquiryCount,
  isUpdating,
  onOpen,
  onPause,
  onResume,
  onCancel,
  onFill,
  onEdit,
  focusMatches,
  onViewRegisteredInterest,
}: VacancyCardProps) {
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const [areMatchesOpen, setAreMatchesOpen] = useState(false);
  const [historyEvents, setHistoryEvents] = useState<
    VacancyLifecycleEvent[] | null
  >(null);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [matches, setMatches] = useState<VacancyMatchPage | null>(null);
  const [isLoadingMatches, setIsLoadingMatches] = useState(false);
  const [isLoadingMoreMatches, setIsLoadingMoreMatches] = useState(false);
  const [matchesError, setMatchesError] = useState<string | null>(null);
  const location =
    listing === undefined
      ? "Room location unavailable"
      : `${listing.area_name ?? "Area unavailable"} · ${listing.address}`;

  useEffect(() => {
    if (focusMatches && vacancy.status === "open") {
      setAreMatchesOpen(true);
    }
  }, [focusMatches, vacancy.status]);

  useEffect(() => {
    if (!isHistoryOpen || historyEvents !== null) {
      return;
    }

    let active = true;
    setIsLoadingHistory(true);
    setHistoryError(null);
    void getMyVacancyEvents(accessToken, vacancy.vacancy_id)
      .then((events) => {
        if (active) {
          setHistoryEvents(events);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setHistoryError(
            error instanceof Error
              ? error.message
              : "Please try again.",
          );
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingHistory(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, historyEvents, isHistoryOpen, vacancy.vacancy_id]);

  useEffect(() => {
    if (!areMatchesOpen || matches !== null) {
      return;
    }

    let active = true;
    setIsLoadingMatches(true);
    setMatchesError(null);
    void getMyVacancyMatches(accessToken, vacancy.vacancy_id)
      .then((result) => {
        if (active) {
          setMatches(result);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setMatchesError(
            error instanceof Error ? error.message : "Please try again.",
          );
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingMatches(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, areMatchesOpen, matches, vacancy.vacancy_id]);

  function refreshMatches(): void {
    setMatchesError(null);
    setMatches(null);
  }

  async function loadMoreMatches(): Promise<void> {
    if (matches === null || isLoadingMoreMatches) {
      return;
    }

    setIsLoadingMoreMatches(true);
    setMatchesError(null);
    try {
      const nextPage = await getMyVacancyMatches(
        accessToken,
        vacancy.vacancy_id,
        matches.limit,
        matches.offset + matches.limit,
      );
      setMatches((current) =>
        current === null
          ? nextPage
          : {
              ...nextPage,
              items: [...current.items, ...nextPage.items],
            },
      );
    } catch (error: unknown) {
      setMatchesError(
        error instanceof Error ? error.message : "Please try again.",
      );
    } finally {
      setIsLoadingMoreMatches(false);
    }
  }

  return (
    <article className="landlord-vacancy-card">
      <header className="landlord-vacancy-card-heading">
        <div>
          <h4>{listing?.title ?? `Room #${vacancy.listing_id}`}</h4>
          <p>{location}</p>
        </div>
        <span
          className={`landlord-vacancy-status vacancy-status-${vacancy.status}`}
        >
          {statusLabel(vacancy.status)}
        </span>
      </header>

      <dl className="landlord-vacancy-details">
        <div>
          <dt>Monthly rent</dt>
          <dd>{formatRent(vacancy.monthly_rent)}</dd>
        </div>
        <div>
          <dt>Available from</dt>
          <dd>{formatVacancyDate(vacancy.availability_date)}</dd>
        </div>
        <div>
          <dt>Enquiries</dt>
          <dd>{enquiryCount ?? "—"}</dd>
        </div>
        <div>
          <dt>Created</dt>
          <dd>{formatVacancyDate(vacancy.created_at)}</dd>
        </div>
      </dl>

      <details
        className="landlord-vacancy-history"
        onToggle={(event) => setIsHistoryOpen(event.currentTarget.open)}
      >
        <summary>Lifecycle history</summary>
        <VacancyLifecycleHistory
          error={historyError}
          events={historyEvents}
          isLoading={isLoadingHistory}
        />
      </details>

      {vacancy.status === "open" && (
        <details
          className="landlord-vacancy-history"
          open={areMatchesOpen}
          onToggle={(event) => setAreMatchesOpen(event.currentTarget.open)}
        >
          <summary>Ready-to-Move tenant matches</summary>
          <p>
            These are preference matches, not enquiries, accepted tenants, or
            confirmed bookings. Private contact details are not shown, and
            viewing a match does not contact the tenant.
          </p>
          {onViewRegisteredInterest && (
            <button className="secondary-button" type="button" onClick={onViewRegisteredInterest}>
              Manage registered tenant interest
            </button>
          )}
          <VacancyMatchResults
            error={matchesError}
            isLoading={isLoadingMatches}
            isLoadingMore={isLoadingMoreMatches}
            matches={matches}
            onLoadMore={() => void loadMoreMatches()}
            onRefresh={refreshMatches}
          />
        </details>
      )}

      {vacancy.status !== "filled" &&
        vacancy.status !== "cancelled" &&
        vacancy.status !== "expired" && (
          <div className="landlord-vacancy-actions">
            {listing !== undefined && (
              <button
                className="secondary-button"
                disabled={isUpdating}
                onClick={onEdit}
                type="button"
              >
                Edit vacancy
              </button>
            )}
            {vacancy.status === "upcoming" && (
              <button
                className="secondary-button"
                disabled={isUpdating}
                onClick={onOpen}
                type="button"
              >
                Open vacancy
              </button>
            )}
            {vacancy.status === "open" && (
              <>
                <button
                  className="primary-button"
                  disabled={isUpdating}
                  onClick={onFill}
                  type="button"
                >
                  Mark as filled
                </button>
                <button
                  className="secondary-button"
                  disabled={isUpdating}
                  onClick={onPause}
                  type="button"
                >
                  Pause vacancy
                </button>
              </>
            )}
            {vacancy.status === "paused" && (
              <button
                className="secondary-button"
                disabled={isUpdating}
                onClick={onResume}
                type="button"
              >
                Resume vacancy
              </button>
            )}
            <button
              className="secondary-button danger-button"
              disabled={isUpdating}
              onClick={onCancel}
              type="button"
            >
              Cancel vacancy
            </button>
          </div>
        )}
    </article>
  );
}

export default function LandlordVacancyManagementPanel({
  accessToken,
  contactRequests,
  contactRequestError,
  isLoadingListings,
  listings,
  isLoadingContactRequests,
  onMarkVacant,
  onEditVacancy,
  focusVacancyId = null,
  focusedOnly = false,
  openFocusedMatches = true,
  onViewRegisteredInterest,
  onVacancyChanged,
  refreshVersion,
}: LandlordVacancyManagementPanelProps) {
  const [vacancies, setVacancies] = useState<Vacancy[]>([]);
  const [summary, setSummary] = useState<VacancySummary>(emptySummary);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isVacancyDataAvailable, setIsVacancyDataAvailable] = useState(false);
  const [reloadVersion, setReloadVersion] = useState(0);
  const [isLoadingLeads, setIsLoadingLeads] = useState(false);
  const [updatingVacancyId, setUpdatingVacancyId] = useState<number | null>(
    null,
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [fillVacancy, setFillVacancy] = useState<Vacancy | null>(null);
  const [selectedLeadId, setSelectedLeadId] = useState("");
  const [moveInDate, setMoveInDate] = useState("");
  const [isSubmittingFill, setIsSubmittingFill] = useState(false);
  const mutationInFlight = useRef(false);

  useEffect(() => {
    let active = true;

    async function loadVacancies(): Promise<void> {
      setIsLoading(true);
      setErrorMessage(null);
      try {
        const [loadedVacancies, loadedSummary] = await Promise.all([
          getMyVacancies(accessToken),
          getMyVacancySummary(accessToken),
        ]);
        if (active) {
          setVacancies(loadedVacancies);
          setSummary(loadedSummary);
          setIsVacancyDataAvailable(true);
        }
      } catch (error: unknown) {
        if (active) {
          setIsVacancyDataAvailable(false);
          setErrorMessage(
            error instanceof Error
              ? error.message
              : "Vacancies could not be loaded. Please try again.",
          );
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    }

    void loadVacancies();
    return () => {
      active = false;
    };
  }, [accessToken, refreshVersion, reloadVersion]);

  useEffect(() => {
    if (
      focusVacancyId === null ||
      isLoading ||
      !vacancies.some((vacancy) => vacancy.vacancy_id === focusVacancyId)
    ) {
      return;
    }
    const frame = window.requestAnimationFrame(() => {
      const target = document.getElementById(`landlord-vacancy-${focusVacancyId}`);
      if (focusedOnly) target?.focus({ preventScroll: true });
      target?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [focusVacancyId, focusedOnly, isLoading, vacancies]);

  const listingById = useMemo(
    () => new Map(listings.map((listing) => [listing.listing_id, listing])),
    [listings],
  );
  const eligibleListings = getEligibleVacancyListings(
    listings,
    vacancies,
    isVacancyDataAvailable,
  );
  const leadOptions =
    fillVacancy === null
      ? []
      : leads.filter((lead) => {
          const request = contactRequests.find(
            (item) => item.request_id === lead.contact_request_id,
          );
          return (
            lead.listing_id === fillVacancy.listing_id &&
            lead.stage === "INTERESTED" &&
            lead.dispute_status !== "open" &&
            request !== undefined &&
            (request.status === "pending" || request.status === "approved") &&
            (request.vacancy_id == null ||
              request.vacancy_id === fillVacancy.vacancy_id)
          );
        });

  async function refreshAfterAction(): Promise<void> {
    try {
      await onVacancyChanged();
    } catch (error: unknown) {
      setErrorMessage(
        error instanceof Error
          ? `Vacancy updated, but related dashboard data could not refresh: ${error.message}`
          : "Vacancy updated, but related dashboard data could not refresh.",
      );
    }
  }

  async function refreshVacancyRecords(): Promise<boolean> {
    setIsVacancyDataAvailable(false);
    try {
      const [loadedVacancies, loadedSummary] = await Promise.all([
        getMyVacancies(accessToken),
        getMyVacancySummary(accessToken),
      ]);
      setVacancies(loadedVacancies);
      setSummary(loadedSummary);
      setIsVacancyDataAvailable(true);
      await refreshAfterAction();
      return true;
    } catch {
      return false;
    }
  }

  async function runVacancyAction(
    vacancy: Vacancy,
    action: (token: string, vacancyId: number) => Promise<Vacancy>,
    successMessage: string,
  ): Promise<void> {
    if (mutationInFlight.current || isLoading || !isVacancyDataAvailable) return;
    mutationInFlight.current = true;
    setErrorMessage(null);
    setNotice(null);
    setUpdatingVacancyId(vacancy.vacancy_id);
    try {
      await action(accessToken, vacancy.vacancy_id);
      setNotice(successMessage);
      if (!(await refreshVacancyRecords())) {
        setErrorMessage("Vacancy updated. Refresh vacancies before taking another action.");
      }
    } catch (error: unknown) {
      const refreshed = await refreshVacancyRecords();
      setErrorMessage(vacancyError(error) + (refreshed
        ? " Latest vacancy records are shown below." : " Refresh vacancies before taking another action."));
    } finally {
      mutationInFlight.current = false;
      setUpdatingVacancyId(null);
    }
  }

  async function openFillDialog(vacancy: Vacancy): Promise<void> {
    if (mutationInFlight.current || isLoading || !isVacancyDataAvailable) return;
    setFillVacancy(vacancy);
    setSelectedLeadId("");
    setMoveInDate(vacancy.availability_date);
    setLeads([]);
    setIsLoadingLeads(true);
    setErrorMessage(null);
    try {
      setLeads(await getMyLeads(accessToken));
    } catch (error: unknown) {
      setErrorMessage(
        error instanceof Error
          ? error.message
          : "Eligible tenant leads could not be loaded.",
      );
    } finally {
      setIsLoadingLeads(false);
    }
  }

  async function handleFillSubmit(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault();
    if (mutationInFlight.current || isLoading || !isVacancyDataAvailable) return;
    if (fillVacancy === null || selectedLeadId === "") {
      setErrorMessage("Select the tenant lead for this vacancy.");
      return;
    }
    const selectedLead = leadOptions.find(
      (lead) => lead.lead_id === Number(selectedLeadId),
    );
    if (selectedLead === undefined) {
      setErrorMessage("Select a valid tenant lead.");
      return;
    }

    mutationInFlight.current = true;
    setIsSubmittingFill(true);
    setErrorMessage(null);
    setNotice(null);
    let completion: VacancyCompletion;
    try {
      completion = await fillMyVacancy(
        accessToken,
        fillVacancy.vacancy_id,
        {
          tenant_id: selectedLead.tenant_id,
          move_in_date: moveInDate,
          lead_id: selectedLead.lead_id,
        },
      );
    } catch (error: unknown) {
      setFillVacancy(null);
      const refreshed = await refreshVacancyRecords();
      setErrorMessage(vacancyError(error) + (refreshed
        ? " Review the latest vacancy and tenant records before retrying."
        : " Refresh vacancies before taking another action."));
      mutationInFlight.current = false;
      setIsSubmittingFill(false);
      return;
    }

    setFillVacancy(null);
    setNotice(
      completion.unlinked_enquiry_count > 0
        ? `Vacancy filled. ${completion.unlinked_enquiry_count} legacy enquiry/enquiries remain unlinked and were not changed; review them individually.`
        : "Vacancy filled and occupancy recorded.",
    );
    try {
      if (!(await refreshVacancyRecords())) {
        setErrorMessage("Occupancy was recorded. Refresh vacancies before taking another action.");
      }
    } finally {
      mutationInFlight.current = false;
      setIsSubmittingFill(false);
    }
  }

  const vacancySections: Array<{
    title: string;
    status: Vacancy["status"];
    emptyMessage: string;
  }> = [
    {
      title: "Upcoming vacancies",
      status: "upcoming",
      emptyMessage: "No upcoming vacancies.",
    },
    {
      title: "Open vacancies",
      status: "open",
      emptyMessage: "No open vacancies.",
    },
    {
      title: "Paused vacancies",
      status: "paused",
      emptyMessage: "No paused vacancies.",
    },
    {
      title: "Filled vacancy history",
      status: "filled",
      emptyMessage: "No filled vacancies yet.",
    },
    {
      title: "Cancelled vacancy history",
      status: "cancelled",
      emptyMessage: "No cancelled vacancies.",
    },
    {
      title: "Expired vacancy history",
      status: "expired",
      emptyMessage: "No expired vacancies.",
    },
  ];

  return (
    <>
      <section
        aria-labelledby="landlord-vacancy-heading"
        className="landlord-panel landlord-vacancy-management"
      >
        <div className="landlord-section-heading">
          <div>
            <p className="landlord-section-eyebrow">ROOM LIFECYCLE</p>
            <h2 id="landlord-vacancy-heading">{focusedOnly ? "Vacancy details" : "Vacancy records"}</h2>
          </div>
          <button
            className="secondary-button"
            disabled={isLoading || updatingVacancyId !== null || isSubmittingFill}
            onClick={() => setReloadVersion((version) => version + 1)}
            type="button"
          >
            Refresh vacancies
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
        {contactRequestError !== null && (
          <p className="message message-error" role="alert">
            Enquiry counts are unavailable: {contactRequestError}
          </p>
        )}

        <div aria-label="Vacancy summary" className="landlord-vacancy-summary">
          {(
            [
              ["total_vacancies", "Total"],
              ["upcoming", "Upcoming"],
              ["open", "Open"],
              ["paused", "Paused"],
              ["filled", "Filled"],
              ["cancelled", "Cancelled"],
              ["expired", "Expired"],
            ] as const
          ).map(([key, label]) => (
            <article key={key}>
              <span>{label}</span>
              <strong>
                {isLoading || !isVacancyDataAvailable ? "—" : summary[key]}
              </strong>
            </article>
          ))}
        </div>

        {!focusedOnly && <section
          aria-labelledby="eligible-rooms-heading"
          className="landlord-vacancy-eligible"
        >
          <div className="landlord-vacancy-section-heading">
            <div>
              <h3 id="eligible-rooms-heading">Eligible rooms</h3>
              <p className="landlord-panel-subtitle">
                Only active rooms without an upcoming, open or paused vacancy
                can be listed here.
              </p>
            </div>
          </div>
          {(isLoading || isLoadingListings) && (
            <p role="status">Loading eligible rooms...</p>
          )}
          {!isLoading && !isVacancyDataAvailable && (
            <p className="landlord-empty-state">
              Room eligibility is unavailable until vacancy records load.
              Refresh vacancies before creating another vacancy.
            </p>
          )}
          {!isLoading &&
            !isLoadingListings &&
            isVacancyDataAvailable &&
            eligibleListings.length === 0 && (
            <p className="landlord-empty-state">
              No eligible rooms. Active vacancies are not listed again here.
            </p>
          )}
          {!isLoading &&
            !isLoadingListings &&
            isVacancyDataAvailable &&
            eligibleListings.length > 0 && (
            <ul className="landlord-vacancy-room-list">
              {eligibleListings.map((listing) => (
                <li key={listing.listing_id}>
                  <div>
                    <strong>{listing.title}</strong>
                    <span>
                      {listing.area_name ?? "Area unavailable"} ·{" "}
                      {listing.address}
                    </span>
                    <small>
                      Room availability:{" "}
                      {listing.availability_status ?? "available"}
                    </small>
                  </div>
                  <button
                    className="secondary-button"
                    disabled={updatingVacancyId !== null || isSubmittingFill}
                    onClick={() => onMarkVacant(listing)}
                    type="button"
                  >
                    Mark vacant
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>}

        {focusedOnly && !isLoading && isVacancyDataAvailable && !vacancies.some((vacancy) => vacancy.vacancy_id === focusVacancyId) && (
          <p className="landlord-empty-state">This vacancy is unavailable to your account.</p>
        )}
        {isLoading && (
          <p role="status">Loading your vacancy records...</p>
        )}
        {!isLoading && !isVacancyDataAvailable && (updatingVacancyId !== null || isSubmittingFill) && (
          <p role="status">Checking the latest vacancy records...</p>
        )}
        {!isLoading &&
          isVacancyDataAvailable &&
          !focusedOnly && summary.total_vacancies === 0 && (
          <p className="landlord-empty-state">
            No vacancy records yet. Mark an eligible room vacant to begin its
            vacancy history.
          </p>
        )}
        <div className="landlord-vacancy-sections">
          {!isLoading &&
            isVacancyDataAvailable &&
            vacancySections.map((section) => {
              const rows = vacancies.filter(
                (vacancy) => vacancy.status === section.status && (!focusedOnly || vacancy.vacancy_id === focusVacancyId),
              );
              if (focusedOnly && rows.length === 0) return null;
              return (
                <section
                  aria-labelledby={`vacancy-${section.status}-heading`}
                  className="landlord-vacancy-group"
                  key={section.status}
                >
                  <div className="landlord-vacancy-section-heading">
                    <h3 id={`vacancy-${section.status}-heading`}>
                      {section.title}
                    </h3>
                    <span>{rows.length}</span>
                  </div>
                  {rows.length === 0 ? (
                    <p className="landlord-empty-state">
                      {section.emptyMessage}
                    </p>
                  ) : (
                    <ul className="landlord-vacancy-list">
                      {rows.map((vacancy) => {
                        const listing = listingById.get(vacancy.listing_id);
                        const enquiryCount =
                          isLoadingContactRequests ||
                          contactRequestError !== null
                            ? null
                            : contactRequests.filter(
                                (request) =>
                                  request.vacancy_id === vacancy.vacancy_id,
                              ).length;
                        const updating = updatingVacancyId !== null || isSubmittingFill;
                        return (
                          <li id={`landlord-vacancy-${vacancy.vacancy_id}`} key={vacancy.vacancy_id} tabIndex={-1}>
                            <VacancyCard
                              accessToken={accessToken}
                              enquiryCount={enquiryCount}
                              focusMatches={
                                openFocusedMatches && focusVacancyId === vacancy.vacancy_id
                              }
                              isUpdating={updating}
                              key={`${accessToken}-${vacancy.vacancy_id}-${vacancy.updated_at}-${listing?.updated_at ?? ""}`}
                              onViewRegisteredInterest={onViewRegisteredInterest}
                              listing={listing}
                              onCancel={() => {
                                if (
                                  window.confirm(
                                    "Cancel this vacancy? Its history will be preserved.",
                                  )
                                ) {
                                  void runVacancyAction(
                                    vacancy,
                                    cancelVacancy,
                                    "Vacancy cancelled.",
                                  );
                                }
                              }}
                              onEdit={() => onEditVacancy(vacancy)}
                              onFill={() => void openFillDialog(vacancy)}
                              onOpen={() =>
                                void runVacancyAction(
                                  vacancy,
                                  openVacancy,
                                  "Vacancy opened.",
                                )
                              }
                              onPause={() =>
                                void runVacancyAction(
                                  vacancy,
                                  pauseVacancy,
                                  "Vacancy paused.",
                                )
                              }
                              onResume={() =>
                                void runVacancyAction(
                                  vacancy,
                                  resumeVacancy,
                                  "Vacancy resumed.",
                                )
                              }
                              vacancy={vacancy}
                            />
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </section>
              );
            })}
        </div>
      </section>

      {fillVacancy !== null && (
        <div className="vacancy-modal-backdrop">
          <section
            aria-labelledby="vacancy-fill-heading"
            aria-modal="true"
            className="vacancy-modal"
            role="dialog"
            onKeyDown={(event) => {
              if (event.key === "Escape" && !mutationInFlight.current) setFillVacancy(null);
            }}
          >
            <div className="vacancy-modal-heading">
              <div>
                <p className="landlord-section-eyebrow">COMPLETE VACANCY</p>
                <h2 id="vacancy-fill-heading">Record occupancy</h2>
              </div>
              <button
                aria-label="Close occupancy form"
                className="vacancy-modal-close"
                disabled={isSubmittingFill}
                onClick={() => setFillVacancy(null)}
                type="button"
              >
                ×
              </button>
            </div>
            <p className="landlord-panel-subtitle">
              Select the tenant lead and confirm the move-in date. This action
              will close enquiries linked to this vacancy.
            </p>
            {errorMessage !== null && (
              <p className="message message-error" role="alert">
                {errorMessage}
              </p>
            )}
            <form
              className="vacancy-form"
              onSubmit={(event) => void handleFillSubmit(event)}
            >
              <div className="vacancy-room-review">
                <div>
                  <dt>Room</dt>
                  <dd>
                    {listingById.get(fillVacancy.listing_id)?.title ??
                      `Room #${fillVacancy.listing_id}`}
                  </dd>
                </div>
                <div>
                  <dt>Monthly rent</dt>
                  <dd>{formatRent(fillVacancy.monthly_rent)}</dd>
                </div>
              </div>
              {isLoadingLeads ? (
                <p role="status">Loading eligible tenant leads...</p>
              ) : isLoadingContactRequests ? (
                <p role="status">Loading related enquiries...</p>
              ) : leadOptions.length === 0 ? (
                <p className="landlord-empty-state">
                  No active interested tenant leads are available for this
                  vacancy. Review the room’s enquiries and lead associations
                  before completing it.
                </p>
              ) : (
                <label>
                  Tenant
                  <select
                    autoFocus
                    onChange={(event) =>
                      setSelectedLeadId(event.currentTarget.value)
                    }
                    required
                    value={selectedLeadId}
                  >
                    <option value="">Choose the tenant</option>
                    {leadOptions.map((lead) => {
                      const request = contactRequests.find(
                        (item) =>
                          item.request_id === lead.contact_request_id,
                      );
                      return (
                        <option key={lead.lead_id} value={lead.lead_id}>
                          {request?.tenant_name ??
                            `Tenant account ${lead.tenant_id}`}
                        </option>
                      );
                    })}
                  </select>
                </label>
              )}
              <label>
                Move-in date
                <input
                  min={fillVacancy.availability_date}
                  onChange={(event) => setMoveInDate(event.currentTarget.value)}
                  required
                  type="date"
                  value={moveInDate}
                />
              </label>
              <div className="vacancy-modal-actions">
                <button
                  className="secondary-button"
                  disabled={isSubmittingFill}
                  onClick={() => setFillVacancy(null)}
                  type="button"
                >
                  Back
                </button>
                <button
                  className="primary-button"
                  disabled={
                    isSubmittingFill ||
                    isLoadingLeads ||
                    leadOptions.length === 0 ||
                    selectedLeadId === ""
                  }
                  type="submit"
                >
                  {isSubmittingFill ? "Saving occupancy..." : "Confirm as filled"}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
    </>
  );
}
