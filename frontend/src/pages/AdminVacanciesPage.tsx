import { useEffect, useState } from "react";

import {
  getAdminVacancies,
  getAdminVacancyEvents,
  type AdminVacancyRecord,
  type VacancyLifecycleEvent,
  type VacancyStatus,
  type UserProfile,
} from "../api";
import "./AdminVacanciesPage.css";

type AdminVacanciesPageProps = {
  accessToken: string;
  profile: UserProfile;
  onBackToDashboard: () => void;
  onSignOut: () => void;
};

const statuses: Array<{ value: VacancyStatus | "all"; label: string }> = [
  { value: "all", label: "All vacancies" },
  { value: "upcoming", label: "Upcoming" },
  { value: "open", label: "Open" },
  { value: "paused", label: "Paused" },
  { value: "filled", label: "Filled" },
  { value: "cancelled", label: "Cancelled" },
  { value: "expired", label: "Expired" },
];

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Vacancy oversight is temporarily unavailable.";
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

export default function AdminVacanciesPage({
  accessToken,
  profile,
  onBackToDashboard,
  onSignOut,
}: AdminVacanciesPageProps) {
  const [vacancies, setVacancies] = useState<AdminVacancyRecord[]>([]);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<VacancyStatus | "all">(
    "open",
  );
  const [appliedFilters, setAppliedFilters] = useState({
    query: "",
    status: "open" as VacancyStatus | "all",
  });
  const [events, setEvents] = useState<
    Record<number, VacancyLifecycleEvent[]>
  >({});
  const [expandedVacancies, setExpandedVacancies] = useState<number[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setErrorMessage(null);
    void getAdminVacancies(accessToken, {
      query: appliedFilters.query || undefined,
      status:
        appliedFilters.status === "all" ? undefined : appliedFilters.status,
      limit: 100,
    })
      .then((data) => {
        if (active) setVacancies(data);
      })
      .catch((error: unknown) => {
        if (active) setErrorMessage(getErrorMessage(error));
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [accessToken, appliedFilters]);

  async function toggleEvents(vacancyId: number): Promise<void> {
    if (expandedVacancies.includes(vacancyId)) {
      setExpandedVacancies((current) =>
        current.filter((id) => id !== vacancyId),
      );
      return;
    }
    setExpandedVacancies((current) => [...current, vacancyId]);
    if (events[vacancyId] !== undefined) return;
    setErrorMessage(null);
    try {
      const history = await getAdminVacancyEvents(accessToken, vacancyId);
      setEvents((current) => ({ ...current, [vacancyId]: history }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
      setExpandedVacancies((current) =>
        current.filter((id) => id !== vacancyId),
      );
    }
  }

  return (
    <main className="page-shell">
      <section className="admin-vacancies-page" aria-labelledby="admin-vacancies-heading">
        <header className="admin-vacancies-header">
          <div>
            <p className="eyebrow">ADMIN WORKSPACE · PROPERTY OPERATIONS</p>
            <h1 id="admin-vacancies-heading">Vacancy oversight</h1>
            <p>
              Read-only platform view · Welcome, {profile.full_name}. Vacancy
              history is recorded from the lifecycle event log.
            </p>
          </div>
          <div>
            <button className="secondary-button" onClick={onBackToDashboard} type="button">
              Operations home
            </button>
            <button className="secondary-button" onClick={onSignOut} type="button">
              Sign out
            </button>
          </div>
        </header>

        <form
          className="admin-vacancy-filters"
          onSubmit={(event) => {
            event.preventDefault();
            setAppliedFilters({ query: query.trim(), status: statusFilter });
          }}
        >
          <label>
            Search vacancy, listing, address or landlord
            <input
              maxLength={100}
              onChange={(event) => setQuery(event.currentTarget.value)}
              type="search"
              value={query}
            />
          </label>
          <label>
            Vacancy status
            <select
              onChange={(event) =>
                setStatusFilter(event.currentTarget.value as VacancyStatus | "all")
              }
              value={statusFilter}
            >
              {statuses.map((status) => (
                <option key={status.value} value={status.value}>
                  {status.label}
                </option>
              ))}
            </select>
          </label>
          <button className="primary-button" type="submit">
            Apply filters
          </button>
        </form>

        {errorMessage !== null && (
          <p className="message message-error" role="alert">
            {errorMessage}
          </p>
        )}
        {isLoading && <p role="status">Loading vacancies...</p>}
        {!isLoading && vacancies.length === 0 && (
          <p>No vacancies match these filters.</p>
        )}
        <ol className="admin-vacancy-list">
          {vacancies.map((vacancy) => (
            <li className="admin-vacancy-card" key={vacancy.vacancy_id}>
              <header>
                <div>
                  <h2>{vacancy.listing_title}</h2>
                  <p>{vacancy.listing_address}</p>
                </div>
                <span className={`vacancy-state vacancy-${vacancy.status}`}>
                  {vacancy.status}
                </span>
              </header>
              <dl className="admin-vacancy-details">
                <div>
                  <dt>Vacancy</dt>
                  <dd>#{vacancy.vacancy_id}</dd>
                </div>
                <div>
                  <dt>Listing</dt>
                  <dd>#{vacancy.listing_id}</dd>
                </div>
                <div>
                  <dt>Landlord</dt>
                  <dd>
                    {vacancy.landlord_name} · account #{vacancy.landlord_user_id}
                  </dd>
                </div>
                <div>
                  <dt>Availability</dt>
                  <dd>{vacancy.availability_date}</dd>
                </div>
                <div>
                  <dt>Monthly rent</dt>
                  <dd>R {Number(vacancy.monthly_rent).toLocaleString("en-ZA")}</dd>
                </div>
                <div>
                  <dt>Updated</dt>
                  <dd>{formatDate(vacancy.updated_at)}</dd>
                </div>
              </dl>
              <button
                className="secondary-button"
                onClick={() => void toggleEvents(vacancy.vacancy_id)}
                type="button"
              >
                {expandedVacancies.includes(vacancy.vacancy_id)
                  ? "Hide lifecycle history"
                  : "View lifecycle history"}
              </button>
              {expandedVacancies.includes(vacancy.vacancy_id) && (
                <ol className="admin-vacancy-events">
                  {(events[vacancy.vacancy_id] ?? []).length === 0 ? (
                    <li>No lifecycle events recorded.</li>
                  ) : (
                    (events[vacancy.vacancy_id] ?? []).map((event) => (
                      <li key={event.event_id}>
                        {event.event_type.replaceAll("_", " ")} ·{" "}
                        {event.previous_status ?? "created"} → {event.new_status} ·{" "}
                        {event.actor_type === "system"
                          ? "System"
                          : event.actor_name ?? `User #${event.actor_user_id}`}{" "}
                        · {formatDate(event.occurred_at)}
                      </li>
                    ))
                  )}
                </ol>
              )}
            </li>
          ))}
        </ol>
      </section>
    </main>
  );
}
