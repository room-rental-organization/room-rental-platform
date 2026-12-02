import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  getAdminMarketplaceAnalytics,
  getAdminTenantJourneyAnalytics,
  type AnalyticsGrain,
  type MarketplaceAnalytics,
  type TenantJourneyAnalytics,
  type TenantJourneyConversion,
} from "../api";
import "./AdminMarketplaceAnalyticsPage.css";

type Props = {
  accessToken: string;
  onBackToDashboard: () => void;
  onSignOut: () => void;
};

function getDefaultDates(): { start: string; end: string } {
  const endDate = new Date();
  const startDate = new Date(endDate);
  startDate.setUTCDate(startDate.getUTCDate() - 29);
  return {
    start: startDate.toISOString().slice(0, 10),
    end: endDate.toISOString().slice(0, 10),
  };
}

function formatRate(value: number | null): string {
  return value === null
    ? "Not enough data"
    : `${(value * 100).toFixed(1)}%`;
}

function formatAverage(value: number | null, unit: string): string {
  return value === null ? "Not enough data" : `${value.toFixed(1)} ${unit}`;
}

function formatJourneyConversion(value: TenantJourneyConversion): string {
  if (!value.available) return "Not recorded";
  if (value.rate === null) return "No eligible records";
  if (value.numerator === null || value.denominator === null) {
    return "Not recorded";
  }
  return `${(value.rate * 100).toFixed(1)}% (${value.numerator}/${value.denominator})`;
}

function MetricCard({
  label,
  value,
}: {
  label: string;
  value: string | number;
}) {
  return (
    <article className="admin-marketplace-stat">
      <span>{label}</span>
      <strong>{typeof value === "number" ? value.toLocaleString("en-ZA") : value}</strong>
    </article>
  );
}

export default function AdminMarketplaceAnalyticsPage({
  accessToken,
  onBackToDashboard,
  onSignOut,
}: Props) {
  const defaults = getDefaultDates();
  const [startDate, setStartDate] = useState(defaults.start);
  const [endDate, setEndDate] = useState(defaults.end);
  const [grain, setGrain] = useState<AnalyticsGrain>("daily");
  const [appliedRange, setAppliedRange] = useState({
    start: defaults.start,
    end: defaults.end,
    grain: "daily" as AnalyticsGrain,
  });
  const [report, setReport] = useState<MarketplaceAnalytics | null>(null);
  const [journeyReport, setJourneyReport] =
    useState<TenantJourneyAnalytics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [journeyError, setJourneyError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isJourneyLoading, setIsJourneyLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError(null);
    getAdminMarketplaceAnalytics(
      accessToken,
      appliedRange.start,
      appliedRange.end,
      appliedRange.grain,
    )
      .then((result) => {
        if (active) {
          setReport(result);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : "Marketplace analytics are temporarily unavailable.",
          );
          setReport(null);
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, appliedRange]);

  useEffect(() => {
    let active = true;
    setIsJourneyLoading(true);
    setJourneyError(null);
    getAdminTenantJourneyAnalytics(
      accessToken,
      appliedRange.start,
      appliedRange.end,
      appliedRange.grain,
    )
      .then((result) => {
        if (active) {
          setJourneyReport(result);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setJourneyError(
            requestError instanceof Error
              ? requestError.message
              : "Tenant journey analytics are temporarily unavailable.",
          );
          setJourneyReport(null);
        }
      })
      .finally(() => {
        if (active) {
          setIsJourneyLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, appliedRange]);

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAppliedRange({ start: startDate, end: endDate, grain });
  }

  return (
    <main className="admin-marketplace-page">
      <header className="admin-marketplace-header">
        <div>
          <p className="eyebrow">ROOM RENTALS · ANALYTICS</p>
          <h1>Marketplace analytics</h1>
          <p>
            Current inventory is shown separately from events in the selected
            reporting period. Historical gaps are not backfilled.
          </p>
        </div>
        <div className="admin-marketplace-actions">
          <button onClick={onBackToDashboard} type="button">
            Back to operations
          </button>
          <button onClick={onSignOut} type="button">
            Sign out
          </button>
        </div>
      </header>

      <form className="admin-marketplace-filters" onSubmit={applyFilters}>
        <label>
          Start date
          <input
            required
            type="date"
            value={startDate}
            onChange={(event) => setStartDate(event.target.value)}
          />
        </label>
        <label>
          End date
          <input
            required
            type="date"
            value={endDate}
            onChange={(event) => setEndDate(event.target.value)}
          />
        </label>
        <label>
          Reporting grain
          <select
            value={grain}
            onChange={(event) => setGrain(event.target.value as AnalyticsGrain)}
          >
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
          </select>
        </label>
        <button type="submit">Apply filters</button>
      </form>

      {error !== null && (
        <p className="message message-error" role="alert">
          {error}
        </p>
      )}
      {isLoading && <p role="status">Loading marketplace analytics...</p>}
      {report !== null && (
        <>
          <p className="admin-marketplace-period">
            {report.reporting_period.start_date} to{" "}
            {report.reporting_period.end_date} ·{" "}
            {report.reporting_period.grain}
          </p>
          <section aria-label="Current marketplace inventory" className="admin-marketplace-grid">
            <MetricCard label="Registered tenants" value={report.inventory.registered_tenants} />
            <MetricCard label="Registered landlords" value={report.inventory.registered_landlords} />
            <MetricCard label="Rooms" value={report.inventory.total_rooms} />
            <MetricCard label="Physical properties" value="Unavailable" />
            <MetricCard label="Active vacancies" value={report.inventory.active_vacancies} />
            <MetricCard label="Upcoming vacancies" value={report.inventory.upcoming_vacancies} />
            <MetricCard label="Filled vacancies" value={report.inventory.filled_vacancies} />
            <MetricCard label="Cancelled vacancies" value={report.inventory.cancelled_vacancies} />
            <MetricCard label="Expired vacancies" value={report.inventory.expired_vacancies} />
            <MetricCard label="Total enquiries" value={report.inventory.total_enquiries} />
            <MetricCard label="Active enquiries" value={report.inventory.active_enquiries} />
          </section>
          <p className="admin-marketplace-note">
            {report.inventory.property_count_note} Inventory as of{" "}
            {new Date(report.inventory.as_of).toLocaleString("en-ZA")}.
          </p>

          <section aria-label="Reporting period metrics" className="admin-marketplace-grid">
            <MetricCard label="Vacancies opened" value={report.metrics.vacancies_opened} />
            <MetricCard label="Vacancies filled" value={report.metrics.vacancies_filled} />
            <MetricCard label="Enquiries" value={report.metrics.enquiries} />
            <MetricCard label="Completed viewings" value={report.metrics.completed_viewings} />
            <MetricCard
              label="Vacancy fill rate"
              value={formatRate(report.metrics.vacancy_fill_rate)}
            />
            <MetricCard
              label="Average time to fill"
              value={formatAverage(report.metrics.average_time_to_fill_days, "days")}
            />
            <MetricCard
              label="Average landlord response"
              value={formatAverage(report.metrics.average_landlord_response_hours, "hours")}
            />
            <MetricCard
              label="Vacancy enquiry conversion"
              value={formatRate(report.metrics.vacancy_enquiry_conversion_rate)}
            />
            <MetricCard
              label="Match-to-enquiry conversion"
              value={formatRate(report.metrics.tenant_to_vacancy_match_conversion_rate)}
            />
          </section>

          <section
            aria-labelledby="tenant-journey-heading"
            className="admin-marketplace-data-quality"
          >
            <h2 id="tenant-journey-heading">Tenant journey funnel</h2>
            <p>
              Aggregate records
              {journeyReport !== null &&
                ` for ${journeyReport.reporting_period.start_date} to ${journeyReport.reporting_period.end_date}`}
              . No tenant identifiers are included.
            </p>
            {isJourneyLoading && (
              <p role="status">Loading tenant journey analytics...</p>
            )}
            {journeyError !== null && (
              <p className="message message-error" role="alert">
                {journeyError}
              </p>
            )}
            {journeyReport !== null && (
              <>
                <div className="admin-marketplace-grid">
                  <MetricCard
                    label="Tenant registrations"
                    value={journeyReport.counts.tenant_registrations}
                  />
                  <MetricCard
                    label="Rental profiles created"
                    value={journeyReport.counts.rental_profiles_created}
                  />
                  <MetricCard
                    label="Currently complete profiles"
                    value={journeyReport.counts.currently_complete_profiles}
                  />
                  <MetricCard
                    label="Ready-to-Move activations"
                    value={journeyReport.counts.ready_to_move_activations}
                  />
                  <MetricCard
                    label="Discovered vacancies (match exposure)"
                    value={journeyReport.counts.discovered_vacancies}
                  />
                  <MetricCard
                    label="Vacancy detail views"
                    value={
                      journeyReport.counts.vacancy_detail_views ?? "Not recorded"
                    }
                  />
                  <MetricCard
                    label="Retained saved-listing records"
                    value={journeyReport.counts.saved_listing_records}
                  />
                  <MetricCard
                    label="Saved vacancy events"
                    value={
                      journeyReport.counts.saved_vacancy_events ?? "Not recorded"
                    }
                  />
                  <MetricCard
                    label="Enquiries"
                    value={journeyReport.counts.enquiries}
                  />
                  <MetricCard
                    label="Viewing arrangements"
                    value={journeyReport.counts.viewings_arranged}
                  />
                  <MetricCard
                    label="Recorded rental outcomes"
                    value={journeyReport.counts.successful_rental_outcomes}
                  />
                </div>
                <div className="admin-marketplace-grid">
                  <MetricCard
                    label="Profile completion (current snapshot)"
                    value={formatJourneyConversion(
                      journeyReport.metrics.profile_completion,
                    )}
                  />
                  <MetricCard
                    label="Ready-to-Move activation"
                    value={formatJourneyConversion(
                      journeyReport.metrics.ready_to_move_activation,
                    )}
                  />
                  <MetricCard
                    label="Detail view to enquiry"
                    value={formatJourneyConversion(
                      journeyReport.metrics.vacancy_detail_to_enquiry,
                    )}
                  />
                  <MetricCard
                    label="Saved vacancy to enquiry"
                    value={formatJourneyConversion(
                      journeyReport.metrics.saved_vacancy_to_enquiry,
                    )}
                  />
                  <MetricCard
                    label="Enquiry to viewing"
                    value={formatJourneyConversion(
                      journeyReport.metrics.enquiry_to_viewing,
                    )}
                  />
                  <MetricCard
                    label="Viewing to successful rental"
                    value={formatJourneyConversion(
                      journeyReport.metrics.viewing_to_successful_outcome,
                    )}
                  />
                  <MetricCard
                    label="Tenant time to find accommodation"
                    value={
                      journeyReport.metrics.tenant_time_to_find_available
                        ? formatAverage(
                            journeyReport.metrics
                              .tenant_time_to_find_accommodation_days,
                            "days",
                          )
                        : "Not measurable"
                    }
                  />
                </div>
                <p className="admin-marketplace-note">
                  {journeyReport.metrics.tenant_time_to_find_limitation}{" "}
                  {journeyReport.data_quality.enquiries_without_lead_stage_history}{" "}
                  enquiries lack lead-stage history;{" "}
                  {journeyReport.data_quality.viewing_events_without_vacancy_link}{" "}
                  viewing arrangements lack a vacancy link. Saved-listing
                  records are not a complete save history. Profile completion
                  is a current snapshot, and Ready-to-Move consent renewals
                  are not fully historized.
                </p>
                <details className="admin-marketplace-definitions">
                  <summary>Journey event coverage and metric definitions</summary>
                  <dl>
                    {Object.entries(journeyReport.metrics)
                      .filter(
                        (entry): entry is [string, TenantJourneyConversion] =>
                          typeof entry[1] === "object" &&
                          entry[1] !== null &&
                          "definition" in entry[1],
                      )
                      .map(([key, metric]) => (
                        <div key={key}>
                          <dt>{key.replaceAll("_", " ")}</dt>
                          <dd>{metric.definition}</dd>
                          {metric.limitation !== null && (
                            <dd>{metric.limitation}</dd>
                          )}
                        </div>
                      ))}
                    {journeyReport.event_coverage.map((item) => (
                      <div key={item.event}>
                        <dt>
                          {item.event.replaceAll("_", " ")} —{" "}
                          {item.available ? "recorded" : "not recorded"}
                        </dt>
                        <dd>{item.source}</dd>
                        <dd>{item.limitation}</dd>
                      </div>
                    ))}
                  </dl>
                </details>
              </>
            )}
          </section>

          <section className="admin-marketplace-table-section">
            <h2>Period buckets</h2>
            <div className="admin-marketplace-table-scroll">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Bucket</th>
                    <th scope="col">Tenant signups</th>
                    <th scope="col">Landlord signups</th>
                    <th scope="col">Vacancies opened</th>
                    <th scope="col">Vacancies filled</th>
                    <th scope="col">Enquiries</th>
                    <th scope="col">Completed viewings</th>
                    <th scope="col">Match exposures</th>
                    <th scope="col">Match conversions</th>
                  </tr>
                </thead>
                <tbody>
                  {report.buckets.map((bucket) => (
                    <tr key={bucket.bucket_start}>
                      <th scope="row">{bucket.bucket_start}</th>
                      <td>{bucket.tenant_registrations}</td>
                      <td>{bucket.landlord_registrations}</td>
                      <td>{bucket.vacancies_opened}</td>
                      <td>{bucket.vacancies_filled}</td>
                      <td>{bucket.enquiries}</td>
                      <td>{bucket.completed_viewings}</td>
                      <td>{bucket.match_exposures}</td>
                      <td>{bucket.match_conversions}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="admin-marketplace-data-quality">
            <h2>Historical coverage</h2>
            <p>
              {report.data_quality.fills_without_prior_open_event} fills lack
              a prior recorded opening event;{" "}
              {report.data_quality.filled_events_without_occupancy} filled
              events lack an occupancy record;{" "}
              {report.data_quality.enquiries_without_lead_history} enquiries
              lack lead-stage history;{" "}
              {report.data_quality.enquiries_without_landlord_response_record}{" "}
              enquiries have no recorded landlord response.
            </p>
          </section>

          <details className="admin-marketplace-definitions">
            <summary>KPI definitions and exclusions</summary>
            <dl>
              {Object.entries(report.metric_definitions).map(([key, text]) => (
                <div key={key}>
                  <dt>{key.replaceAll("_", " ")}</dt>
                  <dd>{text}</dd>
                </div>
              ))}
            </dl>
          </details>
        </>
      )}
    </main>
  );
}
