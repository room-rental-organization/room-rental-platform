import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  closeInterestOpportunity,
  getMyInterestOpportunities,
  getReceivedRentalInterests,
  saveInterestOpportunity,
  updateRentalInterestStatus,
  type InterestOpportunity,
  type InterestOpportunityRequest,
  type LandlordRentalInterest,
  type ReceivedRentalInterestFilters,
  type RentalInterestRoomType,
  type RentalInterestStatus,
} from "../api";
import type { Listing } from "../types/listing";
import AppLink from "./AppLink";
import "./RentalInterestPanels.css";

type LandlordRentalInterestsPanelProps = {
  accessToken: string;
  listings: Listing[];
  onNavigate: (path: string) => void;
};

type OpportunityFormState = {
  availableFrom: string;
  availableUntil: string;
  availableUnits: string;
  maxActiveRegistrations: string;
  waitlistEnabled: boolean;
  expectedRentalDurationMonths: string;
};

type FilterFormState = {
  opportunityId: string;
  moveInFrom: string;
  moveInUntil: string;
  minimumBudget: string;
  maximumBudget: string;
  preferredRoomType: string;
  requiredAmenities: string[];
};

const amenityOptions = ["Wi-Fi", "Parking", "Furnished", "Laundry"];
const roomTypes: Array<{ value: RentalInterestRoomType; label: string }> = [
  { value: "single_room", label: "Single room" },
  { value: "shared_room", label: "Shared room" },
  { value: "bachelor_flat", label: "Bachelor flat" },
  { value: "self_contained", label: "Self-contained" },
];

const statusLabels: Record<RentalInterestStatus, string> = {
  active: "Registered",
  waitlisted: "Waitlisted",
  contacted: "Contacted",
  invited_to_apply: "Invited to apply",
  converted: "Converted",
  withdrawn: "Withdrawn",
  expired: "Expired",
  closed: "Closed",
};

const emptyFilters: FilterFormState = {
  opportunityId: "",
  moveInFrom: "",
  moveInUntil: "",
  minimumBudget: "",
  maximumBudget: "",
  preferredRoomType: "",
  requiredAmenities: [],
};

function todayString(): string {
  const now = new Date();
  const localDate = new Date(now.getTime() - now.getTimezoneOffset() * 60_000);
  return localDate.toISOString().slice(0, 10);
}

function formatDate(value: string): string {
  const date = new Date(`${value}T00:00:00`);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat("en-ZA", { dateStyle: "medium" }).format(date);
}

function formatDateTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat("en-ZA", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function formatRent(value: string | number): string {
  const amount = Number(value);
  return Number.isFinite(amount)
    ? new Intl.NumberFormat("en-ZA", {
        style: "currency",
        currency: "ZAR",
        maximumFractionDigits: 0,
      }).format(amount)
    : "Budget unavailable";
}

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "The request could not be completed. Please try again.";
}

function getOpportunityPayload(
  form: OpportunityFormState,
): InterestOpportunityRequest {
  return {
    available_from: form.availableFrom,
    available_until: form.availableUntil === "" ? null : form.availableUntil,
    available_units:
      form.availableUnits === "" ? null : Number(form.availableUnits),
    max_active_registrations: Number(form.maxActiveRegistrations),
    waitlist_enabled: form.waitlistEnabled,
    expected_rental_duration_months:
      form.expectedRentalDurationMonths === ""
        ? null
        : Number(form.expectedRentalDurationMonths),
  };
}

function getFilters(form: FilterFormState): ReceivedRentalInterestFilters {
  const filters: ReceivedRentalInterestFilters = {};
  if (form.opportunityId !== "") {
    filters.opportunity_id = Number(form.opportunityId);
  }
  if (form.moveInFrom !== "") {
    filters.move_in_from = form.moveInFrom;
  }
  if (form.moveInUntil !== "") {
    filters.move_in_until = form.moveInUntil;
  }
  if (form.minimumBudget !== "") {
    filters.minimum_budget = Number(form.minimumBudget);
  }
  if (form.maximumBudget !== "") {
    filters.maximum_budget = Number(form.maximumBudget);
  }
  if (form.preferredRoomType !== "") {
    filters.preferred_room_type =
      form.preferredRoomType as RentalInterestRoomType;
  }
  if (form.requiredAmenities.length > 0) {
    filters.required_amenities = form.requiredAmenities;
  }
  return filters;
}

export default function LandlordRentalInterestsPanel({
  accessToken,
  listings,
  onNavigate,
}: LandlordRentalInterestsPanelProps) {
  const [opportunities, setOpportunities] = useState<InterestOpportunity[]>([]);
  const [interests, setInterests] = useState<LandlordRentalInterest[]>([]);
  const [isLoadingOpportunities, setIsLoadingOpportunities] = useState(true);
  const [isLoadingInterests, setIsLoadingInterests] = useState(true);
  const [opportunityError, setOpportunityError] = useState<string | null>(null);
  const [interestError, setInterestError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [editingListingId, setEditingListingId] = useState<number | null>(null);
  const [opportunityForm, setOpportunityForm] =
    useState<OpportunityFormState | null>(null);
  const [savingListingId, setSavingListingId] = useState<number | null>(null);
  const [closingOpportunityId, setClosingOpportunityId] = useState<
    number | null
  >(null);
  const [updatingInterestId, setUpdatingInterestId] = useState<number | null>(
    null,
  );
  const [filters, setFilters] = useState<FilterFormState>(emptyFilters);
  const [statusFilter, setStatusFilter] = useState("all");
  const [hasRegistrations, setHasRegistrations] = useState(false);
  const [appliedFilters, setAppliedFilters] = useState<ReceivedRentalInterestFilters>({});
  const availabilityHeading = useRef<HTMLHeadingElement>(null);
  const filtersApplied = Object.keys(appliedFilters).length > 0 || statusFilter !== "all";
  const hasPublishedWindow = opportunities.some((item) => item.availability_status !== "closed");
  const showRegistrations = hasRegistrations || hasPublishedWindow || isLoadingInterests || interestError !== null;
  const [sortOrder, setSortOrder] = useState("priority");

  useEffect(() => {
    let active = true;
    setIsLoadingOpportunities(true);
    setOpportunityError(null);
    getMyInterestOpportunities(accessToken)
      .then((items) => {
        if (active) {
          setOpportunities(items);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setOpportunityError(getErrorMessage(error));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingOpportunities(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken]);

  useEffect(() => {
    let active = true;
    setIsLoadingInterests(true);
    setInterestError(null);
    getReceivedRentalInterests(accessToken)
      .then((items) => {
        if (active) {
          setInterests(items);
          setHasRegistrations(items.length > 0);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setInterestError(getErrorMessage(error));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingInterests(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken]);

  const activeListings = listings.filter((listing) => listing.status === "active");
  const visibleInterests = useMemo(() => {
    const filtered = interests.filter(
      (interest) => statusFilter === "all" || interest.status === statusFilter,
    );
    if (sortOrder === "move_in") {
      filtered.sort((first, second) =>
        first.expected_move_in_date.localeCompare(second.expected_move_in_date),
      );
    } else if (sortOrder === "newest") {
      filtered.sort((first, second) =>
        second.registered_at.localeCompare(first.registered_at),
      );
    } else if (sortOrder === "budget_high") {
      filtered.sort(
        (first, second) =>
          Number(second.monthly_budget) - Number(first.monthly_budget),
      );
    } else if (sortOrder === "compatibility") {
      filtered.sort(
        (first, second) =>
          second.compatibility_score - first.compatibility_score,
      );
    }
    return filtered;
  }, [interests, sortOrder, statusFilter]);

  async function loadInterests(
    selectedFilters: ReceivedRentalInterestFilters,
  ): Promise<void> {
    setIsLoadingInterests(true);
    setInterestError(null);
    try {
      const items = await getReceivedRentalInterests(accessToken, selectedFilters);
      setInterests(items);
      setAppliedFilters(selectedFilters);
      if (Object.keys(selectedFilters).length === 0) setHasRegistrations(items.length > 0);
    } catch (error: unknown) {
      setInterestError(getErrorMessage(error));
    } finally {
      setIsLoadingInterests(false);
    }
  }

  function startEditingOpportunity(listing: Listing): void {
    const current = opportunities.find(
      (opportunity) => opportunity.listing_id === listing.listing_id,
    );
    const earliestDate =
      listing.date_available >= todayString()
        ? listing.date_available
        : todayString();
    setEditingListingId(listing.listing_id);
    setOpportunityForm({
      availableFrom: current?.available_from ?? earliestDate,
      availableUntil: current?.available_until ?? "",
      availableUnits:
        current?.available_units === null ||
        current?.available_units === undefined
          ? ""
          : String(current.available_units),
      maxActiveRegistrations: String(
        current?.max_active_registrations ?? 50,
      ),
      waitlistEnabled: current?.waitlist_enabled ?? false,
      expectedRentalDurationMonths:
        current?.expected_rental_duration_months === null ||
        current?.expected_rental_duration_months === undefined
          ? ""
          : String(current.expected_rental_duration_months),
    });
    setActionError(null);
    setNotice(null);
  }

  function cancelEditingOpportunity(): void {
    setEditingListingId(null);
    setOpportunityForm(null);
  }

  async function handleSaveOpportunity(
    event: FormEvent<HTMLFormElement>,
    listingId: number,
  ): Promise<void> {
    event.preventDefault();
    if (opportunityForm === null) {
      return;
    }
    setActionError(null);
    setNotice(null);
    setSavingListingId(listingId);
    try {
      const saved = await saveInterestOpportunity(
        accessToken,
        listingId,
        getOpportunityPayload(opportunityForm),
      );
      setOpportunities((items) => [
        ...items.filter((item) => item.opportunity_id !== saved.opportunity_id),
        saved,
      ]);
      setEditingListingId(null);
      setOpportunityForm(null);
      setNotice("Future availability was saved.");
    } catch (error: unknown) {
      setActionError(getErrorMessage(error));
    } finally {
      setSavingListingId(null);
    }
  }

  async function handleCloseOpportunity(
    opportunityId: number,
  ): Promise<void> {
    if (
      !window.confirm(
        "Close this future availability opportunity? Tenants will no longer be able to register.",
      )
    ) {
      return;
    }
    setActionError(null);
    setNotice(null);
    setClosingOpportunityId(opportunityId);
    try {
      const closed = await closeInterestOpportunity(accessToken, opportunityId);
      setOpportunities((items) =>
        items.map((item) =>
          item.opportunity_id === closed.opportunity_id ? closed : item,
        ),
      );
      setNotice("The future availability opportunity was closed.");
    } catch (error: unknown) {
      setActionError(getErrorMessage(error));
    } finally {
      setClosingOpportunityId(null);
    }
  }

  async function handleInterestStatus(
    interestId: number,
    status: "contacted" | "invited_to_apply" | "converted",
  ): Promise<void> {
    setActionError(null);
    setNotice(null);
    setUpdatingInterestId(interestId);
    try {
      const updated = await updateRentalInterestStatus(
        accessToken,
        interestId,
        status,
      );
      setInterests((items) =>
        items.map((item) =>
          item.interest_id === updated.interest_id ? updated : item,
        ),
      );
      setNotice(`Interest status changed to ${statusLabels[status]}.`);
    } catch (error: unknown) {
      setActionError(getErrorMessage(error));
    } finally {
      setUpdatingInterestId(null);
    }
  }

  async function handleApplyFilters(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault();
    await loadInterests(getFilters(filters));
  }

  async function handleClearFilters(): Promise<void> {
    setFilters(emptyFilters);
    setStatusFilter("all");
    setSortOrder("priority");
    await loadInterests({});
  }

  function updateFilter<K extends keyof FilterFormState>(
    key: K,
    value: FilterFormState[K],
  ): void {
    setFilters((current) => ({ ...current, [key]: value }));
  }

  const availability = (
    <section
      aria-labelledby="opportunity-management-heading"
      className="rental-interest-subsection"
    >
      <div className="rental-interest-subheading">
        <div>
          <h2 id="opportunity-management-heading" tabIndex={-1} ref={availabilityHeading}>Availability for future interest</h2>
          {activeListings.length > 0 && <p>Set the dates tenants can register interest for. Registration is free and does not reserve a room. The room keeps its current availability and advertised rent.</p>}
        </div>
      </div>
      {opportunityError !== null && (
        <p className="message message-error" role="alert">
          {opportunityError}
        </p>
      )}
      {isLoadingOpportunities && (
        <p className="rental-interest-inline-state" role="status">
          Loading your opportunities…
        </p>
      )}
      {!isLoadingOpportunities && opportunityError === null && activeListings.length === 0 && (
        <div className="future-interest-empty">
          <div>
            <h4>Get a room ready to accept interest</h4>
            <p>You need an active, approved room advertisement before you can set future availability.</p>
          </div>
          <AppLink href="/landlord/rooms" onNavigate={onNavigate} className="rental-interest-primary-button">Manage advertisements</AppLink>
        </div>
      )}
      {!isLoadingOpportunities && opportunityError === null && activeListings.length > 0 && !hasPublishedWindow && (
        <p>No future availability is open yet. Choose a room below and set its dates to start accepting interest.</p>
      )}
      {!isLoadingOpportunities && activeListings.length > 0 && (
        <div className="rental-interest-opportunity-grid">
          {activeListings.map((listing) => {
            const opportunity = opportunities.find(
              (item) => item.listing_id === listing.listing_id,
            );
            const isEditing = editingListingId === listing.listing_id;
            return (
              <article
                className="rental-interest-opportunity-card"
                key={listing.listing_id}
              >
                <div className="rental-interest-card-heading">
                  <div>
                    <h4>{listing.title}</h4>
                    <p>
                      {listing.area_name ?? listing.address} ·{" "}
                      {formatRent(listing.monthly_rent)}/month
                    </p>
                  </div>
                  {opportunity !== undefined && (
                    <span
                      className={`rental-interest-status status-${opportunity.availability_status}`}
                    >
                      {opportunity.availability_status === "open"
                        ? "Open"
                        : opportunity.availability_status === "full"
                          ? "Full"
                          : "Closed"}
                    </span>
                  )}
                </div>
                {opportunity !== undefined && (
                  <div className="rental-interest-opportunity-summary">
                    <p>
                      Expected availability:{" "}
                      {formatDate(opportunity.available_from)}
                      {opportunity.available_until !== null
                        ? ` to ${formatDate(opportunity.available_until)}`
                        : " onward"}
                    </p>
                    <p>
                      {opportunity.active_registration_count} active ·{" "}
                      {opportunity.waitlist_count} waitlisted · limit{" "}
                      {opportunity.max_active_registrations}
                    </p>
                    <p>
                      Waiting-list registration:{" "}
                      {opportunity.waitlist_enabled ? "Enabled" : "Disabled"}
                    </p>
                    {opportunity.expected_rental_duration_months !== null && (
                      <p>
                        Expected rental period:{" "}
                        {opportunity.expected_rental_duration_months} months
                      </p>
                    )}
                  </div>
                )}
                {!isEditing && (
                  <div className="rental-interest-actions">
                    <button
                      className="rental-interest-secondary-button"
                      onClick={() => startEditingOpportunity(listing)}
                      type="button"
                    >
                      {opportunity === undefined
                        ? "Set future availability"
                        : "Edit availability"}
                    </button>
                    {opportunity?.status === "open" && (
                      <button
                        className="rental-interest-text-button"
                        disabled={closingOpportunityId !== null}
                        onClick={() =>
                          void handleCloseOpportunity(
                            opportunity.opportunity_id,
                          )
                        }
                        type="button"
                      >
                        {closingOpportunityId === opportunity.opportunity_id
                          ? "Closing…"
                          : "Close"}
                      </button>
                    )}
                  </div>
                )}
                {isEditing && opportunityForm !== null && (
                  <form
                    className="rental-interest-form"
                    onSubmit={(event) =>
                      void handleSaveOpportunity(event, listing.listing_id)
                    }
                  >
                    <label>
                      Available from
                      <input
                        min={todayString()}
                        onChange={(event) =>
                          setOpportunityForm((current) =>
                            current === null
                              ? current
                              : {
                                  ...current,
                                  availableFrom: event.target.value,
                                },
                          )
                        }
                        required
                        type="date"
                        value={opportunityForm.availableFrom}
                      />
                    </label>
                    <label>
                      Available until (optional)
                      <input
                        min={opportunityForm.availableFrom || todayString()}
                        onChange={(event) =>
                          setOpportunityForm((current) =>
                            current === null
                              ? current
                              : {
                                  ...current,
                                  availableUntil: event.target.value,
                                },
                          )
                        }
                        type="date"
                        value={opportunityForm.availableUntil}
                      />
                    </label>
                    <label>
                      Available units (optional)
                      <input
                        max="500"
                        min="1"
                        onChange={(event) =>
                          setOpportunityForm((current) =>
                            current === null
                              ? current
                              : {
                                  ...current,
                                  availableUnits: event.target.value,
                                },
                          )
                        }
                        placeholder="No unit limit"
                        type="number"
                        value={opportunityForm.availableUnits}
                      />
                    </label>
                    <label>
                      Active registration limit
                      <input
                        max="500"
                        min="1"
                        onChange={(event) =>
                          setOpportunityForm((current) =>
                            current === null
                              ? current
                              : {
                                  ...current,
                                  maxActiveRegistrations: event.target.value,
                                },
                          )
                        }
                        required
                        type="number"
                        value={opportunityForm.maxActiveRegistrations}
                      />
                    </label>
                    <label>
                      Expected rental duration (months, optional)
                      <input
                        max="60"
                        min="1"
                        onChange={(event) =>
                          setOpportunityForm((current) =>
                            current === null
                              ? current
                              : {
                                  ...current,
                                  expectedRentalDurationMonths:
                                    event.target.value,
                                },
                          )
                        }
                        type="number"
                        value={
                          opportunityForm.expectedRentalDurationMonths
                        }
                      />
                    </label>
                    <label>
                      <input
                        checked={opportunityForm.waitlistEnabled}
                        onChange={(event) =>
                          setOpportunityForm((current) =>
                            current === null
                              ? current
                              : {
                                  ...current,
                                  waitlistEnabled:
                                    event.currentTarget.checked,
                                },
                          )
                        }
                        type="checkbox"
                      />
                      Allow waiting list
                    </label>
                    <p className="rental-interest-field-note">
                      When enabled, tenants must explicitly confirm before
                      joining the waiting list. Existing waitlisted tenants
                      remain eligible for priority promotion if a place
                      opens. The capacity cannot be lower than the current
                      active count.
                    </p>
                    <div className="rental-interest-actions">
                      <button
                        className="rental-interest-primary-button"
                        disabled={savingListingId !== null}
                        type="submit"
                      >
                        {savingListingId === listing.listing_id
                          ? "Saving…"
                          : opportunity?.status === "closed"
                            ? "Reopen opportunity"
                            : "Save availability"}
                      </button>
                      <button
                        className="rental-interest-text-button"
                        onClick={cancelEditingOpportunity}
                        type="button"
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );

  const registrations = (
    <section
      aria-labelledby="received-rental-interests-heading"
      className="rental-interest-subsection"
    >
      <div className="rental-interest-subheading">
        <div>
          <h2 id="received-rental-interests-heading">Tenant registrations</h2>
          {hasRegistrations && <p>Status updates do not send messages or create bookings.</p>}
        </div>
        {hasRegistrations && <label className="rental-interest-sort-control">
          Sort
          <select
            onChange={(event) => setSortOrder(event.target.value)}
            value={sortOrder}
          >
            <option value="priority">Recommended priority</option>
            <option value="compatibility">Compatibility score</option>
            <option value="move_in">Move-in date</option>
            <option value="newest">Newest registration</option>
            <option value="budget_high">Budget: high to low</option>
          </select>
        </label>}
      </div>
      {hasRegistrations && <details className="future-interest-filters">
        <summary>{filtersApplied ? "Filters (applied)" : "Filters"}</summary>
        <form className="rental-interest-filter-form" onSubmit={handleApplyFilters}>
          <label>
            Opportunity
            <select
              onChange={(event) =>
                updateFilter("opportunityId", event.target.value)
              }
              value={filters.opportunityId}
            >
              <option value="">All opportunities</option>
              {opportunities.map((opportunity) => (
                <option
                  key={opportunity.opportunity_id}
                  value={opportunity.opportunity_id}
                >
                  {opportunity.listing_title}
                </option>
              ))}
            </select>
          </label>
          <label>
            Move-in from
            <input
              onChange={(event) =>
                updateFilter("moveInFrom", event.target.value)
              }
              type="date"
              value={filters.moveInFrom}
            />
          </label>
          <label>
            Move-in until
            <input
              onChange={(event) =>
                updateFilter("moveInUntil", event.target.value)
              }
              type="date"
              value={filters.moveInUntil}
            />
          </label>
          <label>
            Minimum budget (R)
            <input
              min="0.01"
              onChange={(event) =>
                updateFilter("minimumBudget", event.target.value)
              }
              step="0.01"
              type="number"
              value={filters.minimumBudget}
            />
          </label>
          <label>
            Maximum budget (R)
            <input
              min="0.01"
              onChange={(event) =>
                updateFilter("maximumBudget", event.target.value)
              }
              step="0.01"
              type="number"
              value={filters.maximumBudget}
            />
          </label>
          <label>
            Preferred room type
            <select
              onChange={(event) =>
                updateFilter("preferredRoomType", event.target.value)
              }
              value={filters.preferredRoomType}
            >
              <option value="">Any room type</option>
              {roomTypes.map((roomType) => (
                <option key={roomType.value} value={roomType.value}>
                  {roomType.label}
                </option>
              ))}
            </select>
          </label>
          <fieldset className="rental-interest-amenities">
            <legend>Required amenities</legend>
            {amenityOptions.map((amenity) => (
              <label key={amenity}>
                <input
                  checked={filters.requiredAmenities.includes(amenity)}
                  onChange={(event) => {
                    const selected = new Set(filters.requiredAmenities);
                    if (event.currentTarget.checked) {
                      selected.add(amenity);
                    } else {
                      selected.delete(amenity);
                    }
                    updateFilter("requiredAmenities", Array.from(selected));
                  }}
                  type="checkbox"
                />
                {amenity}
              </label>
            ))}
          </fieldset>
          <div className="rental-interest-filter-actions">
            <label>
              Status
              <select
                onChange={(event) => setStatusFilter(event.target.value)}
                value={statusFilter}
              >
                <option value="all">All statuses</option>
                {Object.entries(statusLabels).map(([status, label]) => (
                  <option key={status} value={status}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <button
              className="rental-interest-primary-button"
              disabled={isLoadingInterests}
              type="submit"
            >
              Apply filters
            </button>
            <button
              className="rental-interest-secondary-button"
              disabled={isLoadingInterests}
              onClick={() => void handleClearFilters()}
              type="button"
            >
              Clear
            </button>
          </div>
        </form>
      </details>}

      {interestError !== null && (
        <div className="future-interest-empty">
          <p className="message message-error" role="alert">{interestError}</p>
          <button className="rental-interest-secondary-button" type="button" onClick={() => void loadInterests(appliedFilters)}>
            Retry registrations
          </button>
        </div>
      )}
      {isLoadingInterests && (
        <p className="rental-interest-inline-state" role="status">
          Loading tenant registrations…
        </p>
      )}
      {!isLoadingInterests &&
        interestError === null &&
        visibleInterests.length === 0 && (
          <div className="future-interest-empty">
            <p role="status">{filtersApplied ? "No registrations match these filters." : "No tenant interest yet."}</p>
            {filtersApplied && <button className="rental-interest-secondary-button" type="button" onClick={() => void handleClearFilters()}>
              Clear filters
            </button>}
            {!filtersApplied && hasPublishedWindow && <p>Registrations will appear here when tenants express interest.</p>}
          </div>
        )}
      {!isLoadingInterests && visibleInterests.length > 0 && (
        <ul className="rental-interest-list">
          {visibleInterests.map((interest) => {
            const opportunity = opportunities.find(
              (item) =>
                item.opportunity_id === interest.opportunity.opportunity_id,
            );
            const canUpdate =
              opportunity?.status === "open" &&
              (interest.status === "active" ||
                interest.status === "contacted" ||
                interest.status === "invited_to_apply");
            return (
              <li className="rental-interest-card" key={interest.interest_id}>
                <div className="rental-interest-card-heading">
                  <div>
                    <h4>{interest.tenant_name}</h4>
                    <p>
                      {interest.opportunity.listing_title} ·{" "}
                      {interest.opportunity.area_name}
                    </p>
                  </div>
                  <span
                    className={`rental-interest-status status-${interest.status}`}
                  >
                    {statusLabels[interest.status]}
                  </span>
                </div>
                <dl className="rental-interest-facts">
                  <div>
                    <dt>Move-in date</dt>
                    <dd>{formatDate(interest.expected_move_in_date)}</dd>
                  </div>
                  <div>
                    <dt>Duration</dt>
                    <dd>{interest.expected_duration_months} months</dd>
                  </div>
                  <div>
                    <dt>Monthly budget</dt>
                    <dd>{formatRent(interest.monthly_budget)}</dd>
                  </div>
                  <div>
                    <dt>Compatibility</dt>
                    <dd>{interest.compatibility_score}/100</dd>
                  </div>
                  <div>
                    <dt>Registered</dt>
                    <dd>{formatDateTime(interest.registered_at)}</dd>
                  </div>
                </dl>
                <div className="rental-interest-reasons">
                  <strong>Priority details</strong>
                  {interest.compatibility_reasons.length > 0 ? (
                    <ul>
                      {interest.compatibility_reasons.map((reason) => (
                        <li key={reason}>{reason}</li>
                      ))}
                    </ul>
                  ) : (
                    <p>No additional preference matches were recorded.</p>
                  )}
                </div>
                {interest.required_amenities.length > 0 && (
                  <p className="rental-interest-preferences">
                    Required amenities:{" "}
                    {interest.required_amenities.join(", ")}
                  </p>
                )}
                {interest.status === "waitlisted" && (
                  <p className="rental-interest-status-description">
                    This registration is waitlisted and does not occupy an
                    active place.
                  </p>
                )}
                <div className="rental-interest-actions">
                  {canUpdate && interest.status === "active" && (
                    <>
                      <button
                        className="rental-interest-secondary-button"
                        disabled={updatingInterestId !== null}
                        onClick={() =>
                          void handleInterestStatus(
                            interest.interest_id,
                            "contacted",
                          )
                        }
                        type="button"
                      >
                        Mark contacted
                      </button>
                      <button
                        className="rental-interest-primary-button"
                        disabled={updatingInterestId !== null}
                        onClick={() =>
                          void handleInterestStatus(
                            interest.interest_id,
                            "invited_to_apply",
                          )
                        }
                        type="button"
                      >
                        Invite to apply
                      </button>
                    </>
                  )}
                  {canUpdate && interest.status === "contacted" && (
                    <button
                      className="rental-interest-primary-button"
                      disabled={updatingInterestId !== null}
                      onClick={() =>
                        void handleInterestStatus(
                          interest.interest_id,
                          "invited_to_apply",
                        )
                      }
                      type="button"
                    >
                      Invite to apply
                    </button>
                  )}
                  {canUpdate && interest.status === "invited_to_apply" && (
                    <button
                      className="rental-interest-primary-button"
                      disabled={updatingInterestId !== null}
                      onClick={() =>
                        void handleInterestStatus(
                          interest.interest_id,
                          "converted",
                        )
                      }
                      type="button"
                    >
                      Mark converted
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );

  return (
    <div className="rental-interest-landlord-panel" id="future-interest">
      {hasRegistrations && (
        <div className="future-interest-actions">
          <button
            className="rental-interest-secondary-button"
            type="button"
            onClick={() => {
              availabilityHeading.current?.focus({ preventScroll: true });
              availabilityHeading.current?.scrollIntoView({ block: "start" });
            }}
          >
            Manage future availability
          </button>
        </div>
      )}

      {actionError !== null && (
        <p className="message message-error" role="alert">
          {actionError}
        </p>
      )}
      {notice !== null && (
        <p className="message message-success" role="status">
          {notice}
        </p>
      )}

      {hasRegistrations ? (
        <>{registrations}{availability}</>
      ) : (
        <>{availability}{showRegistrations && registrations}</>
      )}
    </div>
  );
}
