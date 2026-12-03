import { useEffect, useState, type FormEvent } from "react";

import {
  getLandlordPerformanceAnalytics,
  type LandlordPerformanceAnalytics,
  type LandlordPerformanceAnalyticsFilters,
} from "../api";
import type { Listing } from "../types/listing";
import "./LandlordPerformanceAnalyticsPanel.css";

type LandlordPerformanceAnalyticsPanelProps = {
  accessToken: string;
  listings: Listing[];
};

const insightLabels: Record<string, string> = {
  few_enquiries: "Few enquiries this period",
  high_interest_low_viewing_conversion:
    "Above-average interest, below-average viewing conversion",
  delayed_responses: "Response took 48+ hours or remained unanswered",
  longer_time_to_fill: "Took longer to fill than the period average",
};

function localDateValue(value: Date): string {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function initialFilters(): LandlordPerformanceAnalyticsFilters {
  const end = new Date();
  const start = new Date(end);
  start.setDate(start.getDate() - 29);
  return {
    start_date: localDateValue(start),
    end_date: localDateValue(end),
    grain: "weekly",
  };
}

function formatRate(value: number | null): string {
  return value === null ? "—" : `${(value * 100).toFixed(1)}%`;
}

function formatNumber(value: number | null, suffix = ""): string {
  return value === null ? "—" : `${value.toFixed(1)}${suffix}`;
}

export default function LandlordPerformanceAnalyticsPanel({
  accessToken,
  listings,
}: LandlordPerformanceAnalyticsPanelProps) {
  const [filters, setFilters] = useState(initialFilters);
  const [appliedFilters, setAppliedFilters] = useState(initialFilters);
  const [report, setReport] = useState<LandlordPerformanceAnalytics | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [refreshVersion, setRefreshVersion] = useState(0);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError(null);
    getLandlordPerformanceAnalytics(accessToken, appliedFilters)
      .then((result) => {
        if (active) {
          setReport(result);
        }
      })
      .catch((cause: unknown) => {
        if (active) {
          setError(
            cause instanceof Error
              ? cause.message
              : "Performance analytics could not be loaded.",
          );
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
  }, [accessToken, appliedFilters, refreshVersion]);

  function applyFilters(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    if (filters.start_date > filters.end_date) {
      setError("Start date must be on or before end date.");
      return;
    }
    setAppliedFilters({ ...filters });
  }

  const metrics = report?.metrics;
  const propertyListings = Array.from(
    new Map(
      listings.map((listing) => [
        listing.google_place_id != null
          ? `place:${listing.google_place_id}`
          : `address:${listing.address}`,
        listing,
      ]),
    ).values(),
  );

  return (
    <section
      aria-labelledby="landlord-performance-analytics-heading"
      className="landlord-panel landlord-analytics"
    >
      <div className="landlord-analytics-heading">
        <div>
          <p className="landlord-section-eyebrow">YOUR BUSINESS</p>
          <h2 id="landlord-performance-analytics-heading">
            Performance analytics
          </h2>
          <p>
            Actual vacancy, enquiry, viewing, and occupancy records. No tenant
            contact details or predictive estimates are included.
          </p>
        </div>
        <button
          className="secondary-button"
          disabled={isLoading}
          onClick={() => setRefreshVersion((value) => value + 1)}
          type="button"
        >
          Refresh
        </button>
      </div>

      <form className="landlord-analytics-filters" onSubmit={applyFilters}>
        <label>
          From
          <input
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                start_date: event.currentTarget.value,
              }))
            }
            required
            type="date"
            value={filters.start_date}
          />
        </label>
        <label>
          To
          <input
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                end_date: event.currentTarget.value,
              }))
            }
            required
            type="date"
            value={filters.end_date}
          />
        </label>
        <label>
          Detail level
          <select
            onChange={(event) => {
              const grain = event.currentTarget.value;
              if (
                grain === "daily" ||
                grain === "weekly" ||
                grain === "monthly"
              ) {
                setFilters((current) => ({ ...current, grain }));
              }
            }}
            value={filters.grain}
          >
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
          </select>
        </label>
        <label>
          Property
          <select
            onChange={(event) =>
              setFilters((current) => {
                const propertyListingId = event.currentTarget.value;
                return {
                  ...current,
                  listing_id: undefined,
                  property_listing_id:
                    propertyListingId === ""
                      ? undefined
                      : Number(propertyListingId),
                };
              })
            }
            value={filters.property_listing_id ?? ""}
          >
            <option value="">All my properties</option>
            {propertyListings.map((listing) => (
              <option key={listing.listing_id} value={listing.listing_id}>
                {listing.address}
              </option>
            ))}
          </select>
        </label>
        <label>
          Room listing
          <select
            onChange={(event) =>
              setFilters((current) => {
                const listingId = event.currentTarget.value;
                return {
                  ...current,
                  property_listing_id: undefined,
                  listing_id:
                    listingId === "" ? undefined : Number(listingId),
                };
              })
            }
            value={filters.listing_id ?? ""}
          >
            <option value="">All my listings</option>
            {listings.map((listing) => (
              <option key={listing.listing_id} value={listing.listing_id}>
                {listing.title} (#{listing.listing_id})
              </option>
            ))}
          </select>
        </label>
        <button className="primary-button" disabled={isLoading} type="submit">
          Apply filters
        </button>
      </form>

      {report !== null && (
        <p className="landlord-analytics-scope">
          {report.scope.scope === "listing"
            ? `Showing ${report.scope.listing_title ?? "selected listing"}`
            : report.scope.scope === "property"
              ? `Showing property at ${report.scope.property_address ?? "selected address"}`
              : "Showing all listings you own"}
          {" · "}
          {report.reporting_period.start_date} to {report.reporting_period.end_date}
          {" · "}
          Current counts as of{" "}
          {new Date(report.as_of).toLocaleDateString()}
        </p>
      )}
      {isLoading && <p role="status">Loading performance analytics...</p>}
      {error !== null && (
        <p className="message message-error" role="alert">
          {error}
        </p>
      )}

      {!isLoading && error === null && report !== null && (
        <>
          <div className="landlord-analytics-metrics">
            <Metric label="Open vacancies now" value={metrics?.current_open_vacancies} />
            <Metric label="Upcoming vacancies" value={metrics?.upcoming_vacancies} />
            <Metric label="Filled vacancies now" value={metrics?.filled_vacancies} />
            <Metric label="Enquiries in period" value={metrics?.enquiries} />
            <Metric
              label="Average enquiries per relevant vacancy"
              value={formatNumber(metrics?.average_enquiries_per_vacancy ?? null)}
            />
            <Metric
              label="Viewing conversion"
              value={formatRate(metrics?.viewing_conversion_rate ?? null)}
            />
            <Metric
              label="Average time to fill"
              value={formatNumber(metrics?.average_time_to_fill_days ?? null, " days")}
            />
            <Metric
              label="Average enquiry response"
              value={formatNumber(metrics?.average_enquiry_response_hours ?? null, " hours")}
            />
            <Metric
              label="Active interested tenants"
              value={metrics?.active_interested_tenants}
            />
            <Metric
              label="Unresolved enquiries"
              value={metrics?.unresolved_enquiries}
            />
            <Metric
              label="Delayed responses (48h+)"
              value={metrics?.delayed_enquiry_responses}
            />
          </div>

          <section aria-labelledby="landlord-vacancy-performance-heading">
            <h3 id="landlord-vacancy-performance-heading">
              Vacancy performance
            </h3>
            {report.vacancies.length === 0 ? (
              <p className="landlord-empty-state">
                No recorded open vacancy interval overlaps this reporting
                period.
              </p>
            ) : (
              <div className="landlord-analytics-table-wrap">
                <table className="landlord-analytics-table">
                  <thead>
                    <tr>
                      <th scope="col">Room listing</th>
                      <th scope="col">Vacancy</th>
                      <th scope="col">Status</th>
                      <th scope="col">Enquiries</th>
                      <th scope="col">Viewing conversion</th>
                      <th scope="col">Response time</th>
                      <th scope="col">Time to fill</th>
                      <th scope="col">Period insight</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.vacancies.map((vacancy) => (
                      <tr key={vacancy.vacancy_id}>
                        <th scope="row">
                          {vacancy.listing_title} (#{vacancy.listing_id})
                        </th>
                        <td>#{vacancy.vacancy_id}</td>
                        <td>{vacancy.current_status}</td>
                        <td>{vacancy.enquiries}</td>
                        <td>{formatRate(vacancy.viewing_conversion_rate)}</td>
                        <td>
                          {formatNumber(vacancy.average_response_hours, " h")}
                        </td>
                        <td>
                          {formatNumber(vacancy.time_to_fill_days, " days")}
                        </td>
                        <td>
                          {vacancy.insights.length === 0
                            ? "No flagged pattern"
                            : vacancy.insights
                                .map((insight) => insightLabels[insight] ?? insight)
                                .join("; ")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section aria-labelledby="landlord-performance-trend-heading">
            <h3 id="landlord-performance-trend-heading">
              Vacancy performance over time
            </h3>
            <div className="landlord-analytics-table-wrap">
              <table className="landlord-analytics-table">
                <thead>
                  <tr>
                    <th scope="col">Period starting</th>
                    <th scope="col">Opened</th>
                    <th scope="col">Filled</th>
                    <th scope="col">Enquiries</th>
                    <th scope="col">Completed viewings</th>
                  </tr>
                </thead>
                <tbody>
                  {report.buckets.map((bucket) => (
                    <tr key={bucket.bucket_start}>
                      <th scope="row">{bucket.bucket_start}</th>
                      <td>{bucket.vacancies_opened}</td>
                      <td>{bucket.vacancies_filled}</td>
                      <td>{bucket.enquiries}</td>
                      <td>{bucket.completed_viewings}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <p className="landlord-analytics-note">
            {report.scope.scope_note}{" "}
            {report.data_quality.preference_limitation_note}{" "}
            Metrics use recorded events only; missing enquiry or vacancy history
            is not estimated. {report.data_quality.enquiries_without_vacancy_link}{" "}
            period enquiries are not linked to a vacancy, and{" "}
            {report.data_quality.enquiries_without_response_history} have no
            landlord response by period end.{" "}
            {report.data_quality.fills_without_valid_open_history} filled
            events lack a valid opening event, and{" "}
            {report.data_quality.filled_vacancies_without_occupancy} filled
            events have no linked occupancy record.
          </p>
        </>
      )}
    </section>
  );
}

function Metric({
  label,
  value,
}: {
  label: string;
  value: number | string | undefined;
}) {
  return (
    <div className="landlord-analytics-metric">
      <span>{label}</span>
      <strong>{value ?? "—"}</strong>
    </div>
  );
}
