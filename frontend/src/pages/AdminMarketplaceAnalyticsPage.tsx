import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  getAdminOperationsOverview,
  getAdminMarketplaceAnalytics,
  getAdminMatchingNotificationAnalytics,
  getAdminTenantJourneyAnalytics,
  type AdminOperationsOverview,
  type AnalyticsGrain,
  type MatchingNotificationAnalytics,
  type MarketplaceAnalytics,
  type TenantJourneyAnalytics,
  type TenantJourneyConversion,
} from "../api";
import {
  buildAdminAnalyticsCsv,
  type AdminAnalyticsCsvRow,
} from "../adminMarketplaceAnalyticsExport";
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

function formatRateWithCount(
  value: number | null,
  numerator: number,
  denominator: number,
): string {
  return value === null
    ? "Not enough data"
    : `${(value * 100).toFixed(1)}% (${numerator}/${denominator})`;
}

function formatAverage(value: number | null, unit: string): string {
  return value === null ? "Not enough data" : `${value.toFixed(1)} ${unit}`;
}

function formatBackendTimestamp(value: string): string {
  const timestamp = /(?:Z|[+-]\d{2}:\d{2})$/.test(value)
    ? value
    : `${value}Z`;
  const parsed = new Date(timestamp);
  return Number.isNaN(parsed.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat("en-ZA", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "Africa/Johannesburg",
      }).format(parsed);
}

function formatJourneyConversion(value: TenantJourneyConversion): string {
  if (!value.available) return "Not recorded";
  if (value.rate === null) return "No eligible records";
  if (value.numerator === null || value.denominator === null) {
    return "Not recorded";
  }
  return `${(value.rate * 100).toFixed(1)}% (${value.numerator}/${value.denominator})`;
}

function formatAnalyticsConversion(
  value: MatchingNotificationAnalytics["matching"]["match_to_enquiry"],
): string {
  if (!value.available) return "Not recorded";
  if (value.rate === null) return "No eligible records";
  if (value.numerator === null || value.denominator === null) {
    return formatRate(value.rate);
  }
  return `${formatRate(value.rate)} (${value.numerator}/${value.denominator})`;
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

function buildAnalyticsExportRows(
  report: MarketplaceAnalytics,
  journey: TenantJourneyAnalytics,
  matching: MatchingNotificationAnalytics,
  operations: AdminOperationsOverview,
): AdminAnalyticsCsvRow[] {
  const rows: AdminAnalyticsCsvRow[] = [];
  const add = (
    section: string,
    metric: string,
    value: string | number | boolean | null,
    definition: string,
  ) => rows.push({ section, metric, value, definition });

  add(
    "Reporting period",
    "start_date",
    report.reporting_period.start_date,
    "Inclusive calendar date.",
  );
  add(
    "Reporting period",
    "end_date",
    report.reporting_period.end_date,
    "Inclusive calendar date.",
  );
  add(
    "Reporting period",
    "grain",
    report.reporting_period.grain,
    "Trend bucket interval.",
  );
  for (const [metric, value] of Object.entries(report.inventory)) {
    add(
      "Current inventory",
      metric,
      value,
      report.metric_definitions[metric] ?? "Current snapshot.",
    );
  }
  for (const [metric, value] of Object.entries(report.metrics)) {
    add(
      "Selected-period marketplace KPI",
      metric,
      metric === "vacancy_fill_rate"
        ? formatRateWithCount(
            value,
            report.metrics.vacancy_fill_rate_numerator,
            report.metrics.vacancy_fill_rate_denominator,
          )
        : value,
      report.metric_definitions[metric] ?? "Selected-period aggregate.",
    );
  }
  for (const [metric, value] of Object.entries(report.data_quality)) {
    add(
      "Historical coverage",
      metric,
      value,
      "Count of records affected by incomplete historical evidence.",
    );
  }
  for (const bucket of report.buckets) {
    for (const [metric, value] of Object.entries(bucket)) {
      if (metric !== "bucket_start") {
        add(
          `Trend ${bucket.bucket_start}`,
          metric,
          value,
          "Aggregate count for this reporting bucket.",
        );
      }
    }
  }
  for (const [metric, value] of Object.entries(journey.counts)) {
    add("Tenant journey", metric, value, "Aggregated journey records.");
  }
  for (const [metric, value] of Object.entries(journey.metrics)) {
    const formattedValue =
      typeof value === "object" && value !== null && "available" in value
        ? formatJourneyConversion(value)
        : value === null
          ? "Not measurable"
          : typeof value === "boolean"
            ? String(value)
            : value;
    add(
      "Tenant journey KPI",
      metric,
      formattedValue,
      typeof value === "object" && value !== null && "definition" in value
        ? value.definition
        : journey.metrics.tenant_time_to_find_limitation,
    );
  }
  for (const coverage of journey.event_coverage) {
    add(
      "Tenant journey event coverage",
      coverage.event,
      coverage.available ? "Recorded" : "Not recorded",
      `${coverage.source} ${coverage.limitation}`,
    );
  }

  for (const [metric, value] of Object.entries(matching.matching)) {
    if (metric === "matches_by_score_range") {
      for (const range of matching.matching.matches_by_score_range) {
        add(
          "Matching score range",
          range.label,
          range.matches,
          `Compatibility score from ${range.minimum_inclusive} inclusive to ${
            range.maximum_exclusive ?? "unbounded"
          } exclusive.`,
        );
      }
    } else if (typeof value !== "object" || value === null) {
      add("Matching", metric, value, "Aggregate matching metric.");
    } else if ("available" in value) {
      add(
        "Matching conversion",
        metric,
        formatAnalyticsConversion(value),
        value.definition,
      );
    }
  }
  for (const [metric, value] of Object.entries(matching.notifications)) {
    if (metric === "channels") {
      for (const channel of matching.notifications.channels) {
        for (const [channelMetric, channelValue] of Object.entries(channel)) {
          add(
            `Notification channel: ${channel.channel}`,
            channelMetric,
            channelValue,
            "Aggregated processing and provider outcome.",
          );
        }
      }
    } else if (typeof value !== "object" || value === null) {
      add("Notifications", metric, value, "Aggregate notification metric.");
    } else if ("available" in value) {
      add(
        "Notification conversion",
        metric,
        formatAnalyticsConversion(value),
        value.definition,
      );
    }
  }
  for (const coverage of matching.event_coverage) {
    add(
      "Matching and notification event coverage",
      coverage.event,
      coverage.available ? "Recorded" : "Not recorded",
      `${coverage.source} ${coverage.limitation}`,
    );
  }

  add("Current operational queues", "as_of", operations.as_of, "Snapshot timestamp.");
  for (const metric of [
    "pending_verifications",
    "outstanding_reports",
    "open_disputes",
    "open_support_cases",
    "open_abuse_indicators",
  ] as const) {
    add(
      "Current operational queues",
      metric,
      operations[metric],
      "Current count; not filtered by the selected reporting period.",
    );
  }
  add(
    "Operational coverage",
    "failed_background_jobs",
    "Not centrally recorded",
    "Job failures are structured logs; no aggregate job-history endpoint exists.",
  );
  add(
    "Operational coverage",
    "system_error_rate",
    "Not available in aggregate reporting",
    "Request errors are logged, but not retained as queryable aggregate history.",
  );
  add(
    "Operational coverage",
    "payment_exceptions",
    operations.payments.available ? "Not available" : "Unavailable",
    operations.payments.message ?? "No payment-exception aggregate is available.",
  );
  return rows;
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
  const [matchingNotificationReport, setMatchingNotificationReport] =
    useState<MatchingNotificationAnalytics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [journeyError, setJourneyError] = useState<string | null>(null);
  const [matchingNotificationError, setMatchingNotificationError] =
    useState<string | null>(null);
  const [operationsReport, setOperationsReport] =
    useState<AdminOperationsOverview | null>(null);
  const [operationsError, setOperationsError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isJourneyLoading, setIsJourneyLoading] = useState(true);
  const [isMatchingNotificationLoading, setIsMatchingNotificationLoading] =
    useState(true);
  const [isOperationsLoading, setIsOperationsLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setIsOperationsLoading(true);
    setOperationsError(null);
    getAdminOperationsOverview(accessToken)
      .then((result) => {
        if (active) {
          setOperationsReport(result);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setOperationsError(
            requestError instanceof Error
              ? requestError.message
              : "Current operational queues are temporarily unavailable.",
          );
          setOperationsReport(null);
        }
      })
      .finally(() => {
        if (active) {
          setIsOperationsLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken]);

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
    setIsMatchingNotificationLoading(true);
    setMatchingNotificationError(null);
    getAdminMatchingNotificationAnalytics(
      accessToken,
      appliedRange.start,
      appliedRange.end,
      appliedRange.grain,
    )
      .then((result) => {
        if (active) {
          setMatchingNotificationReport(result);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setMatchingNotificationError(
            requestError instanceof Error
              ? requestError.message
              : "Matching and notification analytics are temporarily unavailable.",
          );
          setMatchingNotificationReport(null);
        }
      })
      .finally(() => {
        if (active) {
          setIsMatchingNotificationLoading(false);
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

  const canExport =
    report !== null &&
    journeyReport !== null &&
    matchingNotificationReport !== null &&
    operationsReport !== null &&
    !isLoading &&
    !isJourneyLoading &&
    !isMatchingNotificationLoading &&
    !isOperationsLoading &&
    error === null &&
    journeyError === null &&
    matchingNotificationError === null &&
    operationsError === null;

  function exportAnalytics(): void {
    if (
      report === null ||
      journeyReport === null ||
      matchingNotificationReport === null ||
      operationsReport === null
    ) {
      return;
    }
    const content = buildAdminAnalyticsCsv(
      buildAnalyticsExportRows(
        report,
        journeyReport,
        matchingNotificationReport,
        operationsReport,
      ),
    );
    const url = URL.createObjectURL(
      new Blob([content], { type: "text/csv;charset=utf-8" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = `marketplace-analytics-${appliedRange.start}-${appliedRange.end}.csv`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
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
          <button
            disabled={!canExport}
            onClick={exportAnalytics}
            type="button"
          >
            Export aggregate CSV
          </button>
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
            <MetricCard
              label="Physical properties"
              value={
                report.inventory.property_count_available
                  ? report.inventory.total_properties ?? "Unavailable"
                  : "Unavailable"
              }
            />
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
            {formatBackendTimestamp(report.inventory.as_of)}.
          </p>

          <section aria-label="Reporting period metrics" className="admin-marketplace-grid">
            <MetricCard label="Vacancies opened" value={report.metrics.vacancies_opened} />
            <MetricCard label="Vacancies filled" value={report.metrics.vacancies_filled} />
            <MetricCard label="Enquiries" value={report.metrics.enquiries} />
            <MetricCard label="Completed viewings" value={report.metrics.completed_viewings} />
            <MetricCard
              label="Vacancy fill rate"
              value={formatRateWithCount(
                report.metrics.vacancy_fill_rate,
                report.metrics.vacancy_fill_rate_numerator,
                report.metrics.vacancy_fill_rate_denominator,
              )}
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
              label="Match exposure to enquiry conversion"
              value={formatRate(report.metrics.tenant_to_vacancy_match_conversion_rate)}
            />
          </section>

          <section
            aria-labelledby="operational-analytics-heading"
            className="admin-marketplace-data-quality"
          >
            <h2 id="operational-analytics-heading">
              Operational performance
            </h2>
            <p>
              Current queues are a snapshot, separate from the selected
              reporting period. Notification delivery is shown in the
              period-filtered section below.
              {operationsReport !== null &&
                ` Snapshot as of ${formatBackendTimestamp(operationsReport.as_of)}.`}
            </p>
            {isOperationsLoading && (
              <p role="status">Loading operational queues...</p>
            )}
            {operationsError !== null && (
              <p className="message message-error" role="alert">
                {operationsError}
              </p>
            )}
            {operationsReport !== null && (
              <>
                <div className="admin-marketplace-grid">
                  <MetricCard
                    label="Pending verification requests"
                    value={operationsReport.pending_verifications}
                  />
                  <MetricCard
                    label="Unresolved reports"
                    value={operationsReport.outstanding_reports}
                  />
                  <MetricCard
                    label="Open disputes"
                    value={operationsReport.open_disputes}
                  />
                  <MetricCard
                    label="Failed background jobs"
                    value="Not centrally recorded"
                  />
                  <MetricCard
                    label="System error rate"
                    value="Not available"
                  />
                  <MetricCard
                    label="Payment exceptions"
                    value={
                      operationsReport.payments.available
                        ? "Not available"
                        : "Unavailable"
                    }
                  />
                </div>
                <p className="admin-marketplace-note">
                  Failed job and system error aggregates are not retained by
                  the backend; request and job failures are available only in
                  structured logs. Unresolved reports include open and
                  under-review reports; open disputes and pending verifications
                  are current status counts.{" "}
                  {operationsReport.payments.message ??
                    "Payment exception records are not available."}
                </p>
              </>
            )}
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

          <section
            aria-labelledby="matching-notifications-heading"
            className="admin-marketplace-data-quality"
          >
            <h2 id="matching-notifications-heading">
              Matching and notification performance
            </h2>
            <p>
              Aggregate records
              {matchingNotificationReport !== null &&
                ` for ${matchingNotificationReport.reporting_period.start_date} to ${matchingNotificationReport.reporting_period.end_date}`}
              . Recipient identifiers and notification content are excluded.
            </p>
            {isMatchingNotificationLoading && (
              <p role="status">
                Loading matching and notification analytics...
              </p>
            )}
            {matchingNotificationError !== null && (
              <p className="message message-error" role="alert">
                {matchingNotificationError}
              </p>
            )}
            {matchingNotificationReport !== null && (
              <>
                <h3>Matching</h3>
                <div className="admin-marketplace-grid">
                  <MetricCard
                    label="Matches returned"
                    value={matchingNotificationReport.matching.total_matches_generated}
                  />
                  <MetricCard
                    label="Matching executions"
                    value={matchingNotificationReport.matching.matching_executions}
                  />
                  <MetricCard
                    label="Eligible tenant candidates (per run)"
                    value={matchingNotificationReport.matching.eligible_tenant_candidates}
                  />
                  <MetricCard
                    label="Eligible vacancy candidates (per run)"
                    value={matchingNotificationReport.matching.eligible_vacancy_candidates}
                  />
                  <MetricCard
                    label="Average compatibility score"
                    value={formatAverage(
                      matchingNotificationReport.matching.average_compatibility_score,
                      "points",
                    )}
                  />
                  <MetricCard
                    label="Average execution time"
                    value={formatAverage(
                      matchingNotificationReport.matching.average_execution_time_ms,
                      "ms",
                    )}
                  />
                  <MetricCard
                    label="Currently stale match exposures"
                    value={matchingNotificationReport.matching.currently_stale_matches}
                  />
                  <MetricCard
                    label="Match to enquiry"
                    value={formatAnalyticsConversion(
                      matchingNotificationReport.matching.match_to_enquiry,
                    )}
                  />
                  <MetricCard
                    label="Match to viewing"
                    value={formatAnalyticsConversion(
                      matchingNotificationReport.matching.match_to_viewing,
                    )}
                  />
                  <MetricCard
                    label="Match to recorded successful rental"
                    value={formatAnalyticsConversion(
                      matchingNotificationReport.matching.match_to_successful_rental,
                    )}
                  />
                </div>
                <h4>Returned matches by compatibility score</h4>
                <div className="admin-marketplace-grid">
                  {matchingNotificationReport.matching.matches_by_score_range.map(
                    (range) => (
                      <MetricCard
                        key={range.label}
                        label={range.label}
                        value={range.matches}
                      />
                    ),
                  )}
                </div>
                <p className="admin-marketplace-note">
                  {matchingNotificationReport.matching.historical_run_metrics_limitation}
                </p>

                <h3>Notifications</h3>
                <div className="admin-marketplace-grid">
                  <MetricCard
                    label="Generated notifications"
                    value={matchingNotificationReport.notifications.notifications_generated}
                  />
                  <MetricCard
                    label="Notifications processed (with an attempt)"
                    value={matchingNotificationReport.notifications.notifications_processed}
                  />
                  <MetricCard
                    label="Retry rate"
                    value={formatRate(matchingNotificationReport.notifications.retry_rate)}
                  />
                  <MetricCard
                    label="Provider-confirmed WhatsApp deliveries"
                    value={matchingNotificationReport.notifications.provider_confirmed_whatsapp_deliveries}
                  />
                  <MetricCard
                    label="WhatsApp provider delivery rate"
                    value={formatRate(
                      matchingNotificationReport.notifications
                        .provider_confirmed_whatsapp_delivery_rate,
                    )}
                  />
                  <MetricCard
                    label="Notification to vacancy view"
                    value={formatAnalyticsConversion(
                      matchingNotificationReport.notifications
                        .notification_to_vacancy_view,
                    )}
                  />
                  <MetricCard
                    label="Notification to enquiry"
                    value={formatAnalyticsConversion(
                      matchingNotificationReport.notifications
                        .notification_to_enquiry,
                    )}
                  />
                </div>
                <div className="admin-marketplace-table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">Channel</th>
                        <th scope="col">Attempts</th>
                        <th scope="col">Succeeded</th>
                        <th scope="col">Processing success rate</th>
                        <th scope="col">Failed</th>
                        <th scope="col">Failed rate</th>
                        <th scope="col">Retry rate</th>
                        <th scope="col">Provider-confirmed deliveries</th>
                        <th scope="col">Provider delivery rate</th>
                        <th scope="col">Processing latency (seconds)</th>
                        <th scope="col">Provider latency (seconds)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {matchingNotificationReport.notifications.channels.map(
                        (channel) => (
                          <tr key={channel.channel}>
                            <th scope="row">{channel.channel}</th>
                            <td>{channel.attempts}</td>
                            <td>{channel.succeeded}</td>
                            <td>{formatRate(channel.accepted_rate)}</td>
                            <td>{channel.failed}</td>
                            <td>{formatRate(channel.failed_rate)}</td>
                            <td>{formatRate(channel.retry_rate)}</td>
                            <td>
                              {channel.provider_confirmed_deliveries ?? "Not tracked"}
                            </td>
                            <td>
                              {channel.provider_confirmed_delivery_rate === null
                                ? "Not tracked"
                                : formatRate(
                                    channel.provider_confirmed_delivery_rate,
                                  )}
                            </td>
                            <td>
                              {channel.average_processing_latency_seconds?.toFixed(
                                1,
                              ) ?? "Not enough data"}
                            </td>
                            <td>
                              {channel.average_provider_delivery_latency_seconds?.toFixed(
                                1,
                              ) ?? "Not tracked"}
                            </td>
                          </tr>
                        ),
                      )}
                    </tbody>
                  </table>
                </div>
                <p className="admin-marketplace-note">
                  Attempt success measures processing/acceptance, not necessarily
                  provider delivery. Provider delivery is reported only when a
                  WhatsApp status confirms it; a read receipt is not a vacancy
                  view. Duplicate prevention is enforced:{" "}
                  {matchingNotificationReport.notifications.duplicate_prevention_mechanism}
                  {" "}Suppression counts are not recorded.
                </p>
                <details className="admin-marketplace-definitions">
                  <summary>Event coverage and limitations</summary>
                  <dl>
                    {matchingNotificationReport.event_coverage.map((item) => (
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
