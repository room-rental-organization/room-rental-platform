import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";

import {
  ApiError,
  activateMyReadyToMoveParticipation,
  createMyTenantRentalProfile,
  getAreas,
  getAmenities,
  getMyRentalProfileMatches,
  getMyReadyToMoveStatus,
  pauseMyReadyToMoveParticipation,
  reactivateMyReadyToMoveParticipation,
  updateMyTenantRentalProfile,
  withdrawMyReadyToMoveParticipation,
  type ReadyToMoveStatus,
  type TenantRentalProfile,
  type TenantVacancyMatchPage,
  type TenantRentalProfileUpdate,
} from "../api";
import AppLink from "./AppLink";
import NotificationPreferencesPanel from "./NotificationPreferencesPanel";
import TrustStatusLabel from "./TrustStatusLabel";
import type { Amenity, Area } from "../types/listing";
import "./TenantRentalProfilePage.css";

type RentalProfileForm = {
  minimumBudget: string;
  maximumBudget: string;
  preferredRoomType: TenantRentalProfileUpdate["preferred_room_type"] | "";
  expectedMoveInDate: string;
  expectedDurationMonths: string;
  preferredAreaIds: number[];
  requiredAmenities: string[];
};

const emptyForm: RentalProfileForm = {
  minimumBudget: "",
  maximumBudget: "",
  preferredRoomType: "",
  expectedMoveInDate: "",
  expectedDurationMonths: "",
  preferredAreaIds: [],
  requiredAmenities: [],
};

const roomTypes: Array<{
  value: NonNullable<TenantRentalProfileUpdate["preferred_room_type"]>;
  label: string;
}> = [
  { value: "single_room", label: "Single room" },
  { value: "shared_room", label: "Shared room" },
  { value: "bachelor_flat", label: "Bachelor flat" },
  { value: "self_contained", label: "Self-contained" },
];

const missingFieldLabels: Record<
  TenantRentalProfile["completeness"]["missing_fields"][number],
  string
> = {
  preferred_locations: "Choose at least one preferred location",
  maximum_budget: "Add a maximum monthly budget",
  expected_move_in_date: "Add an expected move-in date",
};

function formFromProfile(profile: TenantRentalProfile): RentalProfileForm {
  return {
    minimumBudget:
      profile.minimum_budget === null ? "" : String(profile.minimum_budget),
    maximumBudget:
      profile.maximum_budget === null ? "" : String(profile.maximum_budget),
    preferredRoomType: profile.preferred_room_type ?? "",
    expectedMoveInDate: profile.expected_move_in_date ?? "",
    expectedDurationMonths:
      profile.expected_duration_months === null
        ? ""
        : String(profile.expected_duration_months),
    preferredAreaIds: profile.preferred_locations.map((area) => area.area_id),
    requiredAmenities: profile.required_amenities,
  };
}

function getTodayDate(): string {
  const today = new Date();
  const month = String(today.getMonth() + 1).padStart(2, "0");
  const day = String(today.getDate()).padStart(2, "0");
  return `${today.getFullYear()}-${month}-${day}`;
}

function getErrorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function formatConsentDate(value: string | null): string {
  if (value === null) {
    return "No consent has been recorded.";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Consent date unavailable.";
  }
  return `Consent recorded ${new Intl.DateTimeFormat("en-ZA", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date)}.`;
}

function formatMatchDate(value: string): string {
  const date = new Date(`${value}T12:00:00`);
  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }
  return new Intl.DateTimeFormat("en-ZA", { dateStyle: "medium" }).format(date);
}

function formatMatchDateTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat("en-ZA", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function formatMatchRent(value: string | number): string {
  const rent = Number(value);
  return Number.isFinite(rent)
    ? `R ${rent.toLocaleString("en-ZA", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })}`
    : "Rent unavailable";
}

export function TenantVacancyMatchesView({
  profile,
  status,
  matches,
  isLoading,
  isLoadingMore,
  needsProfileUpdate,
  error,
  onNavigate,
  onRetry,
  onLoadMore,
  requestedVacancyId,
}: {
  profile: TenantRentalProfile;
  status: ReadyToMoveStatus;
  matches: TenantVacancyMatchPage | null;
  isLoading: boolean;
  isLoadingMore: boolean;
  needsProfileUpdate: boolean;
  error: string | null;
  onNavigate: (path: string) => void;
  onRetry: () => void;
  onLoadMore: () => void;
  requestedVacancyId?: number | null;
}) {
  const hasCurrentConsent =
    status.participation_status === "active" && status.consent_is_current;
  const missingFields = profile.completeness.missing_fields.map(
    (field) => missingFieldLabels[field],
  );
  const requestedVacancyMissing =
    requestedVacancyId !== undefined &&
    requestedVacancyId !== null &&
    hasCurrentConsent &&
    profile.completeness.is_complete &&
    !needsProfileUpdate &&
    !isLoading &&
    error === null &&
    matches !== null &&
    !matches.items.some((match) => match.vacancy_id === requestedVacancyId);

  return (
    <section
      aria-labelledby="tenant-vacancy-matches-heading"
      className="tenant-vacancy-matches"
    >
      <header className="rental-profile-section-heading">
        <div>
          <p className="rental-profile-eyebrow">PERSONALIZED SUGGESTIONS</p>
          <h2 id="tenant-vacancy-matches-heading" tabIndex={-1}>
            Open vacancies matched to you
          </h2>
        </div>
        <AppLink
          className="rental-profile-secondary-button"
          href="/"
          onNavigate={onNavigate}
        >
          Browse all rooms
        </AppLink>
      </header>
      <p className="tenant-vacancy-matches-disclaimer">
        Preference matches are suggestions only. A match is not an enquiry,
        landlord acceptance, or confirmed booking, and does not reserve a room.
      </p>
      {requestedVacancyMissing && (
        <p className="tenant-vacancy-matches-notice" role="status">
          {matches?.has_more
            ? "This vacancy is not in the current results page. Load more current matches to check whether it is still available."
            : "This vacancy is no longer in your current open matches. It may have closed or may no longer fit your rental preferences."}
        </p>
      )}

      {!hasCurrentConsent ? (
        <p className="tenant-vacancy-matches-notice" role="status">
          {status.participation_status === "paused"
            ? "Your Ready-to-Move participation is paused. Reactivate it to view suitable vacancies."
            : status.participation_status === "active"
              ? "Accept the current Ready-to-Move consent to view suitable vacancies."
              : "Activate Ready-to-Move participation with your consent to view suitable vacancies."}
        </p>
      ) : !profile.completeness.is_complete || needsProfileUpdate ? (
        <div className="tenant-vacancy-matches-notice" role="status">
          <p>
            Update your rental profile to calculate matches. Keeping your
            preferences current can improve suggestions.
          </p>
          {missingFields.length > 0 && (
            <ul>
              {missingFields.map((field) => (
                <li key={field}>{field}</li>
              ))}
            </ul>
          )}
        </div>
      ) : isLoading && matches === null ? (
        <p role="status">Finding suitable open vacancies…</p>
      ) : error !== null && matches === null ? (
        <div>
          <p className="message message-error" role="alert">
            Suitable vacancies could not be loaded: {error}
          </p>
          <button
            className="rental-profile-secondary-button"
            onClick={onRetry}
            type="button"
          >
            Try again
          </button>
        </div>
      ) : matches === null || matches.items.length === 0 ? (
        <p className="tenant-vacancy-matches-notice" role="status">
          No suitable open vacancies are available right now. Review your
          preferred areas, budget, room type, and move-in date, or check again
          later.
        </p>
      ) : (
        <>
          <div className="tenant-vacancy-match-toolbar">
            <p className="tenant-vacancy-matches-count">
              Showing {matches.items.length} of {matches.total} suitable open
              vacancies.
            </p>
            <button
              className="rental-profile-secondary-button"
              onClick={onRetry}
              type="button"
            >
              Refresh suggestions
            </button>
          </div>
          {error !== null && (
            <p className="message message-error" role="alert">
              More vacancies could not be loaded: {error}
            </p>
          )}
          <ol className="tenant-vacancy-match-list">
            {matches.items.map((match) => (
              <li
                className="tenant-vacancy-match-card"
                id={`tenant-vacancy-match-${match.vacancy_id}`}
                key={match.vacancy_id}
              >
                <header className="tenant-vacancy-match-heading">
                  <div>
                    <span className="tenant-vacancy-match-label">
                      {match.vacancy_status.replace(/_/g, " ")} vacancy ·
                      preference match
                    </span>
                    <h3>{match.room_title}</h3>
                  </div>
                  <strong>
                    {Number(match.compatibility_score).toFixed(2)}/100
                    <span> compatibility</span>
                  </strong>
                </header>
                <dl className="tenant-vacancy-match-details">
                  <div>
                    <dt>Monthly rent</dt>
                    <dd>{formatMatchRent(match.monthly_rent)}</dd>
                  </div>
                  <div>
                    <dt>Location</dt>
                    <dd>{match.area_name}</dd>
                  </div>
                  <div>
                    <dt>Available from</dt>
                    <dd>{formatMatchDate(match.availability_date)}</dd>
                  </div>
                  <div>
                    <dt>Accommodation</dt>
                    <dd>{match.room_type.replace(/_/g, " ")}</dd>
                  </div>
                </dl>
                <dl className="tenant-vacancy-match-details">
                  <div>
                    <dt>Landlord phone</dt>
                    <dd>
                      <TrustStatusLabel
                        confirmedAt={match.landlord_trust.phone_confirmed_at}
                        status={match.landlord_trust.phone_status}
                      />
                    </dd>
                  </div>
                  <div>
                    <dt>Landlord identity</dt>
                    <dd>
                      <TrustStatusLabel
                        confirmedAt={
                          match.landlord_trust.identity_confirmed_at
                        }
                        status={match.landlord_trust.identity_status}
                      />
                    </dd>
                  </div>
                  <div>
                    <dt>Property authorization</dt>
                    <dd>
                      <TrustStatusLabel
                        confirmedAt={
                          match.landlord_trust
                            .property_authorization_confirmed_at
                        }
                        status={
                          match.landlord_trust
                            .property_authorization_status
                        }
                      />
                    </dd>
                  </div>
                  <div>
                    <dt>Listing moderation</dt>
                    <dd>
                      {match.landlord_trust.listing_moderation_status?.replace(
                        /^./,
                        (status) => status.toUpperCase(),
                      ) ?? "Not available"}
                    </dd>
                  </div>
                  <div>
                    <dt>Listing last updated</dt>
                    <dd>{formatMatchDateTime(match.listing_updated_at)}</dd>
                  </div>
                  <div>
                    <dt>Vacancy last updated</dt>
                    <dd>{formatMatchDateTime(match.vacancy_updated_at)}</dd>
                  </div>
                </dl>
                <p className="tenant-vacancy-match-disclaimer">
                  {match.landlord_trust.verification_disclaimer}
                </p>
                <ul className="tenant-vacancy-match-reasons">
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
                <AppLink
                  className="rental-profile-secondary-button"
                  href={`/listings/${match.listing_id}?match_exposure_id=${match.match_exposure_id}${match.match_review ? "#match-review=" + encodeURIComponent(match.match_review) : ""}`}
                  onNavigate={onNavigate}
                >
                  View room and vacancy
                </AppLink>
              </li>
            ))}
          </ol>
          {matches.has_more && (
            <button
              className="rental-profile-secondary-button"
              disabled={isLoadingMore}
              onClick={onLoadMore}
              type="button"
            >
              {isLoadingMore ? "Loading more vacancies…" : "Load more vacancies"}
            </button>
          )}
        </>
      )}
    </section>
  );
}

export function TenantSuitableVacancies({
  accessToken,
  onNavigate,
  profile,
  status,
  requestedVacancyId = null,
}: {
  accessToken: string;
  onNavigate: (path: string) => void;
  profile: TenantRentalProfile;
  status: ReadyToMoveStatus;
  requestedVacancyId?: number | null;
}) {
  const [matches, setMatches] = useState<TenantVacancyMatchPage | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [needsProfileUpdate, setNeedsProfileUpdate] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);
  const canViewMatches =
    status.participation_status === "active" &&
    status.consent_is_current &&
    profile.completeness.is_complete;

  useEffect(() => {
    if (
      requestedVacancyId === null ||
      !matches?.items.some((match) => match.vacancy_id === requestedVacancyId)
    ) {
      return;
    }
    const frame = window.requestAnimationFrame(() => {
      document
        .getElementById(`tenant-vacancy-match-${requestedVacancyId}`)
        ?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [matches, requestedVacancyId]);

  useEffect(() => {
    let active = true;
    if (!canViewMatches) {
      setMatches(null);
      setNeedsProfileUpdate(false);
      setError(null);
      setIsLoading(false);
      return () => {
        active = false;
      };
    }

    setMatches(null);
    setNeedsProfileUpdate(false);
    setError(null);
    setIsLoading(true);
    void getMyRentalProfileMatches(accessToken)
      .then((result) => {
        if (active) {
          setMatches(result);
        }
      })
      .catch((requestError: unknown) => {
        if (!active) {
          return;
        }
        if (
          requestError instanceof ApiError &&
          requestError.statusCode === 409
        ) {
          setNeedsProfileUpdate(true);
          return;
        }
        setError(
          requestError instanceof Error
            ? requestError.message
            : "Please try again.",
        );
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, canViewMatches, profile, retryCount]);

  async function loadMore(): Promise<void> {
    if (matches === null || isLoadingMore) {
      return;
    }
    setIsLoadingMore(true);
    setError(null);
    try {
      const nextPage = await getMyRentalProfileMatches(
        accessToken,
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
    } catch (requestError: unknown) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Please try again.",
      );
    } finally {
      setIsLoadingMore(false);
    }
  }

  return (
    <TenantVacancyMatchesView
      error={error}
      isLoading={isLoading}
      isLoadingMore={isLoadingMore}
      matches={matches}
      needsProfileUpdate={needsProfileUpdate}
      onLoadMore={() => void loadMore()}
      onNavigate={onNavigate}
      onRetry={() => setRetryCount((current) => current + 1)}
      profile={profile}
      requestedVacancyId={requestedVacancyId}
      status={status}
    />
  );
}

export function ProfileCompletenessIndicator({
  profile,
}: {
  profile: TenantRentalProfile;
}) {
  const { percentage, missing_fields: missingFields } = profile.completeness;
  return (
    <section
      aria-labelledby="rental-profile-completion-heading"
      className="rental-profile-completeness"
    >
      <div className="rental-profile-completeness-heading">
        <div>
          <h3 id="rental-profile-completion-heading">Profile completeness</h3>
          <p>
            Add the required details to make your profile eligible for
            discovery.
          </p>
        </div>
        <strong>{percentage}%</strong>
      </div>
      <progress
        aria-label={`Rental profile ${percentage}% complete`}
        max={100}
        value={percentage}
      />
      {missingFields.length > 0 && (
        <ul className="rental-profile-missing-fields">
          {missingFields.map((field) => (
            <li key={field}>{missingFieldLabels[field]}</li>
          ))}
        </ul>
      )}
      {missingFields.length === 0 && (
        <p className="rental-profile-complete-note">
          Your profile meets the minimum requirements for discovery.
        </p>
      )}
    </section>
  );
}

export function ReadyToMoveParticipationCard({
  status,
  onAction,
  isUpdating,
  consentConfirmed,
  onConsentChange,
  onRequestWithdraw,
  isConfirmingWithdrawal,
  onCancelWithdraw,
  onConfirmWithdraw,
}: {
  status: ReadyToMoveStatus;
  onAction: (action: "activate" | "pause" | "reactivate") => void;
  isUpdating: boolean;
  consentConfirmed: boolean;
  onConsentChange: (confirmed: boolean) => void;
  onRequestWithdraw: () => void;
  isConfirmingWithdrawal: boolean;
  onCancelWithdraw: () => void;
  onConfirmWithdraw: () => void;
}) {
  const needsFreshConsent =
    status.participation_status === "inactive" ||
    !status.consent_is_current;
  const statusDescription = {
    active: status.consent_is_current
      ? "Active: your eligible rental profile can be discovered by authorized landlords."
      : "Consent update needed: your profile is hidden from landlord discovery until you accept the current terms.",
    paused:
      "Paused: your profile is temporarily hidden from landlord discovery.",
    inactive:
      "Inactive: you are not participating in the Ready-to-Move pool.",
  }[status.participation_status];
  const statusLabel =
    status.participation_status === "active" && !status.consent_is_current
      ? "consent update needed"
      : status.participation_status;

  return (
    <section
      aria-labelledby="ready-to-move-heading"
      className="ready-to-move-card"
    >
      <div className="rental-profile-section-heading">
        <div>
          <p className="rental-profile-eyebrow">OPTIONAL PARTICIPATION</p>
          <h2 id="ready-to-move-heading">Ready-to-Move</h2>
        </div>
        <span
          className={`rental-profile-status status-${
            status.participation_status === "active" &&
            !status.consent_is_current
              ? "consent-required"
              : status.participation_status
          }`}
        >
          {statusLabel}
        </span>
      </div>
      <p className="ready-to-move-status-description">{statusDescription}</p>
      <p className="ready-to-move-consent-date">
        {formatConsentDate(status.consented_at)}
      </p>

      <div className="ready-to-move-explanation">
        <h3>What landlords can see</h3>
        <p>
          If you opt in, authorized landlords can discover your eligible
          preferences: preferred locations, budget, room type, move-in date,
          rental duration, and selected amenities.
        </p>
        <p>
          Your phone number, email address, identity documents, and other
          private account information are not shown in this profile.
        </p>
      </div>
      <p className="ready-to-move-disclaimer">
        Taking part is optional. Activation does not guarantee accommodation or
        contact from a landlord.
      </p>

      {needsFreshConsent && (
        <div className="ready-to-move-consent">
          <label>
            <input
              checked={consentConfirmed}
              onChange={(event) => onConsentChange(event.target.checked)}
              type="checkbox"
            />
            <span>
              I agree to let authorized landlords discover the rental
              preferences listed above. I understand this is optional and
              does not guarantee accommodation or contact.
            </span>
          </label>
          <button
            className="rental-profile-primary-button"
            disabled={isUpdating || !consentConfirmed}
            onClick={() => onAction("activate")}
            type="button"
          >
            {isUpdating
              ? "Activating…"
              : status.participation_status === "paused"
                ? "Accept updated consent and reactivate"
                : status.participation_status === "active"
                  ? "Accept updated consent to continue"
                  : "Confirm consent and activate"}
          </button>
        </div>
      )}

      {status.participation_status === "paused" &&
        status.consent_is_current && (
          <button
            className="rental-profile-primary-button"
            disabled={isUpdating}
            onClick={() => onAction("reactivate")}
            type="button"
          >
            {isUpdating ? "Reactivating…" : "Reactivate participation"}
          </button>
        )}

      {status.participation_status === "active" && (
        <button
          className="rental-profile-secondary-button"
          disabled={isUpdating}
          onClick={() => onAction("pause")}
          type="button"
        >
          {isUpdating ? "Pausing…" : "Pause participation"}
        </button>
      )}

      {(status.participation_status === "active" ||
        status.participation_status === "paused") &&
        (isConfirmingWithdrawal ? (
          <div
            aria-labelledby="ready-to-move-withdraw-heading"
            className="ready-to-move-withdraw-confirmation"
            role="alertdialog"
          >
            <h3 id="ready-to-move-withdraw-heading">
              Withdraw from Ready-to-Move?
            </h3>
            <p>
              Your profile will no longer be discoverable. Your saved rental
              preferences will remain available to you.
            </p>
            <div className="rental-profile-actions">
              <button
                className="rental-profile-secondary-button"
                disabled={isUpdating}
                onClick={onCancelWithdraw}
                type="button"
              >
                Keep participating
              </button>
              <button
                className="rental-profile-danger-button"
                disabled={isUpdating}
                onClick={onConfirmWithdraw}
                type="button"
              >
                {isUpdating ? "Withdrawing…" : "Confirm withdrawal"}
              </button>
            </div>
          </div>
        ) : (
          <button
            className="rental-profile-text-button"
            disabled={isUpdating}
            onClick={onRequestWithdraw}
            type="button"
          >
            Withdraw from the pool
          </button>
        ))}
    </section>
  );
}

export default function TenantRentalProfilePage({
  accessToken,
  onNavigate,
}: {
  accessToken: string;
  onNavigate: (path: string) => void;
}) {
  const [profile, setProfile] = useState<TenantRentalProfile | null>(null);
  const [status, setStatus] = useState<ReadyToMoveStatus | null>(null);
  const [areas, setAreas] = useState<Area[]>([]);
  const [amenities, setAmenities] = useState<Amenity[]>([]);
  const [form, setForm] = useState<RentalProfileForm>(emptyForm);
  const [areaSearch, setAreaSearch] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isUpdatingParticipation, setIsUpdatingParticipation] = useState(false);
  const [consentConfirmed, setConsentConfirmed] = useState(false);
  const [isConfirmingWithdrawal, setIsConfirmingWithdrawal] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);

  useEffect(() => {
    let isCurrent = true;

    async function loadProfile() {
      setIsLoading(true);
      setLoadError(null);
      try {
        const [loadedProfile, loadedStatus, loadedAreas, loadedAmenities] =
          await Promise.all([
            createMyTenantRentalProfile(accessToken),
            getMyReadyToMoveStatus(accessToken),
            getAreas(),
            getAmenities(),
          ]);
        if (!isCurrent) {
          return;
        }
        setProfile(loadedProfile);
        setStatus(loadedStatus);
        setForm(formFromProfile(loadedProfile));
        setAreas(loadedAreas);
        setAmenities(loadedAmenities);
      } catch (error: unknown) {
        if (isCurrent) {
          setLoadError(
            getErrorMessage(error, "Your rental profile could not be loaded."),
          );
        }
      } finally {
        if (isCurrent) {
          setIsLoading(false);
        }
      }
    }

    void loadProfile();
    return () => {
      isCurrent = false;
    };
  }, [accessToken, loadAttempt]);

  const visibleAreas = useMemo(() => {
    const query = areaSearch.trim().toLocaleLowerCase();
    return query === ""
      ? areas
      : areas.filter((area) => area.name.toLocaleLowerCase().includes(query));
  }, [areaSearch, areas]);

  function updateForm<K extends keyof RentalProfileForm>(
    key: K,
    value: RentalProfileForm[K],
  ) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setActionError(null);
    setActionNotice(null);

    const minimumBudget =
      form.minimumBudget.trim() === "" ? null : Number(form.minimumBudget);
    const maximumBudget =
      form.maximumBudget.trim() === "" ? null : Number(form.maximumBudget);
    const expectedDurationMonths =
      form.expectedDurationMonths.trim() === ""
        ? null
        : Number(form.expectedDurationMonths);

    if (
      (minimumBudget !== null &&
        (!Number.isFinite(minimumBudget) || minimumBudget < 0)) ||
      (maximumBudget !== null &&
        (!Number.isFinite(maximumBudget) || maximumBudget < 0))
    ) {
      setFormError("Budgets must be valid amounts of zero or more.");
      return;
    }
    if (
      minimumBudget !== null &&
      maximumBudget !== null &&
      minimumBudget > maximumBudget
    ) {
      setFormError("Minimum budget cannot be greater than maximum budget.");
      return;
    }
    if (
      expectedDurationMonths !== null &&
      (!Number.isInteger(expectedDurationMonths) ||
        expectedDurationMonths < 1 ||
        expectedDurationMonths > 60)
    ) {
      setFormError("Rental duration must be between 1 and 60 months.");
      return;
    }
    if (
      form.expectedMoveInDate !== "" &&
      form.expectedMoveInDate < getTodayDate()
    ) {
      setFormError("Expected move-in date cannot be in the past.");
      return;
    }
    if (form.requiredAmenities.length > 4) {
      setFormError("Choose no more than four amenities.");
      return;
    }

    const changes: TenantRentalProfileUpdate = {
      minimum_budget: minimumBudget,
      maximum_budget: maximumBudget,
      preferred_room_type:
        form.preferredRoomType === "" ? null : form.preferredRoomType,
      expected_move_in_date:
        form.expectedMoveInDate === "" ? null : form.expectedMoveInDate,
      expected_duration_months: expectedDurationMonths,
      preferred_area_ids: form.preferredAreaIds,
      required_amenities: form.requiredAmenities,
    };

    setIsSaving(true);
    try {
      const updatedProfile = await updateMyTenantRentalProfile(
        accessToken,
        changes,
      );
      setProfile(updatedProfile);
      setForm(formFromProfile(updatedProfile));
      setActionNotice("Your rental preferences have been saved.");
    } catch (error: unknown) {
      setFormError(
        getErrorMessage(error, "Your rental preferences could not be saved."),
      );
    } finally {
      setIsSaving(false);
    }
  }

  async function updateParticipation(
    action: "activate" | "pause" | "reactivate",
  ) {
    if (status === null || profile === null) {
      return;
    }
    setIsUpdatingParticipation(true);
    setActionError(null);
    setActionNotice(null);
    try {
      let updatedStatus: ReadyToMoveStatus;
      if (action === "activate") {
        updatedStatus = await activateMyReadyToMoveParticipation(
          accessToken,
          status.current_consent_version,
        );
        setActionNotice("Your Ready-to-Move participation is active.");
        setConsentConfirmed(false);
      } else if (action === "pause") {
        updatedStatus = await pauseMyReadyToMoveParticipation(accessToken);
        setActionNotice("Your profile is paused and hidden from discovery.");
      } else {
        updatedStatus = await reactivateMyReadyToMoveParticipation(accessToken);
        setActionNotice("Your Ready-to-Move participation is active again.");
      }
      setStatus(updatedStatus);
      setProfile((current) =>
        current === null
          ? current
          : {
              ...current,
              participation_status: updatedStatus.participation_status,
              consent_version: updatedStatus.consent_version,
              consented_at: updatedStatus.consented_at,
            },
      );
      setIsConfirmingWithdrawal(false);
    } catch (error: unknown) {
      setActionError(
        getErrorMessage(error, "Your participation status could not be updated."),
      );
    } finally {
      setIsUpdatingParticipation(false);
    }
  }

  async function confirmWithdrawal() {
    setIsUpdatingParticipation(true);
    setActionError(null);
    setActionNotice(null);
    try {
      const updatedStatus =
        await withdrawMyReadyToMoveParticipation(accessToken);
      setStatus(updatedStatus);
      setProfile((current) =>
        current === null
          ? current
          : {
              ...current,
              participation_status: updatedStatus.participation_status,
              consent_version: updatedStatus.consent_version,
              consented_at: updatedStatus.consented_at,
            },
      );
      setIsConfirmingWithdrawal(false);
      setActionNotice(
        "You have withdrawn from the pool. Your rental preferences have been kept.",
      );
    } catch (error: unknown) {
      setActionError(
        getErrorMessage(error, "Your participation could not be withdrawn."),
      );
    } finally {
      setIsUpdatingParticipation(false);
    }
  }

  function toggleArea(areaId: number) {
    const nextAreaIds = form.preferredAreaIds.includes(areaId)
      ? form.preferredAreaIds.filter((currentId) => currentId !== areaId)
      : [...form.preferredAreaIds, areaId];
    updateForm("preferredAreaIds", nextAreaIds);
  }

  function toggleAmenity(amenityName: string) {
    const nextAmenities = form.requiredAmenities.includes(amenityName)
      ? form.requiredAmenities.filter((currentName) => currentName !== amenityName)
      : form.requiredAmenities.length >= 4
        ? form.requiredAmenities
        : [...form.requiredAmenities, amenityName];
    updateForm("requiredAmenities", nextAmenities);
  }

  if (isLoading) {
    return (
      <section className="tenant-rental-profile-page">
        <p className="tenant-inline-state" role="status">
          Loading your rental profile…
        </p>
      </section>
    );
  }

  if (loadError !== null || profile === null || status === null) {
    return (
      <section className="tenant-rental-profile-page">
        <header className="rental-profile-page-heading">
          <p className="rental-profile-eyebrow">YOUR RENTAL PROFILE</p>
          <h2>One profile for your next move</h2>
        </header>
        <p className="message message-error" role="alert">
          {loadError ?? "Your rental profile is unavailable right now."}
        </p>
        <button
          className="rental-profile-secondary-button"
          onClick={() => setLoadAttempt((attempt) => attempt + 1)}
          type="button"
        >
          Try again
        </button>
      </section>
    );
  }

  return (
    <section
      aria-labelledby="rental-profile-heading"
      className="tenant-rental-profile-page"
    >
      <header className="rental-profile-page-heading">
        <div>
          <p className="rental-profile-eyebrow">YOUR RENTAL PROFILE</p>
          <h2 id="rental-profile-heading">One profile for your next move</h2>
          <p>
            Save your preferences once and update them whenever your plans
            change.
          </p>
        </div>
      </header>

      {actionError !== null && (
        <p className="message message-error" role="alert">
          {actionError}
        </p>
      )}
      {actionNotice !== null && (
        <p className="message message-success" role="status">
          {actionNotice}
        </p>
      )}

      <ProfileCompletenessIndicator profile={profile} />

      <form className="rental-profile-form" onSubmit={saveProfile}>
        <div className="rental-profile-section-heading">
          <div>
            <p className="rental-profile-eyebrow">YOUR PREFERENCES</p>
            <h2>Rental requirements</h2>
          </div>
        </div>

        <fieldset className="rental-profile-fieldset">
          <legend>Preferred locations</legend>
          <label className="rental-profile-field">
            <span>Filter locations</span>
            <input
              onChange={(event) => setAreaSearch(event.target.value)}
              placeholder="Search areas"
              type="search"
              value={areaSearch}
            />
          </label>
          <div
            aria-label="Available locations"
            className="rental-profile-choice-grid"
            role="group"
          >
            {visibleAreas.length === 0 ? (
              <p className="rental-profile-hint">
                {areas.length === 0
                  ? "No locations are available yet."
                  : "No locations match your search."}
              </p>
            ) : (
              visibleAreas.map((area) => (
                <label className="rental-profile-choice" key={area.area_id}>
                  <input
                    checked={form.preferredAreaIds.includes(area.area_id)}
                    onChange={() => toggleArea(area.area_id)}
                    type="checkbox"
                  />
                  <span>{area.name}</span>
                </label>
              ))
            )}
          </div>
        </fieldset>

        <div className="rental-profile-fields-grid">
          <label className="rental-profile-field">
            <span>Minimum monthly budget (optional)</span>
            <span className="rental-profile-input-prefix">
              <span aria-hidden="true">R</span>
              <input
                min="0"
                onChange={(event) =>
                  updateForm("minimumBudget", event.target.value)
                }
                placeholder="No minimum"
                step="0.01"
                type="number"
                value={form.minimumBudget}
              />
            </span>
          </label>
          <label className="rental-profile-field">
            <span>Maximum monthly budget</span>
            <span className="rental-profile-input-prefix">
              <span aria-hidden="true">R</span>
              <input
                min="0"
                onChange={(event) =>
                  updateForm("maximumBudget", event.target.value)
                }
                placeholder="Add your maximum"
                step="0.01"
                type="number"
                value={form.maximumBudget}
              />
            </span>
          </label>
          <label className="rental-profile-field">
            <span>Preferred room type</span>
            <select
              onChange={(event) =>
                updateForm(
                  "preferredRoomType",
                  event.target.value as RentalProfileForm["preferredRoomType"],
                )
              }
              value={form.preferredRoomType ?? ""}
            >
              <option value="">Any room type</option>
              {roomTypes.map((roomType) => (
                <option key={roomType.value} value={roomType.value}>
                  {roomType.label}
                </option>
              ))}
            </select>
          </label>
          <label className="rental-profile-field">
            <span>Expected move-in date</span>
            <input
              min={getTodayDate()}
              onChange={(event) =>
                updateForm("expectedMoveInDate", event.target.value)
              }
              type="date"
              value={form.expectedMoveInDate}
            />
          </label>
          <label className="rental-profile-field">
            <span>Expected rental duration (optional)</span>
            <span className="rental-profile-input-suffix">
              <input
                min="1"
                max="60"
                onChange={(event) =>
                  updateForm("expectedDurationMonths", event.target.value)
                }
                placeholder="Any duration"
                type="number"
                value={form.expectedDurationMonths}
              />
              <span>months</span>
            </span>
          </label>
        </div>

        <fieldset className="rental-profile-fieldset">
          <legend>Additional requirements (amenities)</legend>
          <p className="rental-profile-hint">
            Choose up to four amenities you would like in your next room.
          </p>
          <div className="rental-profile-choice-grid">
            {amenities.map((amenity) => (
              <label className="rental-profile-choice" key={amenity.amenity_id}>
                <input
                  checked={form.requiredAmenities.includes(amenity.name)}
                  disabled={
                    form.requiredAmenities.length >= 4 &&
                    !form.requiredAmenities.includes(amenity.name)
                  }
                  onChange={() => toggleAmenity(amenity.name)}
                  type="checkbox"
                />
                <span>{amenity.name}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {formError !== null && (
          <p className="message message-error" role="alert">
            {formError}
          </p>
        )}
        <button
          className="rental-profile-primary-button"
          disabled={isSaving}
          type="submit"
        >
          {isSaving ? "Saving preferences…" : "Save rental preferences"}
        </button>
      </form>

      <ReadyToMoveParticipationCard
        consentConfirmed={consentConfirmed}
        isConfirmingWithdrawal={isConfirmingWithdrawal}
        isUpdating={isUpdatingParticipation}
        onAction={(action) => {
          if (action === "activate" && !profile.completeness.is_complete) {
            setActionError(
              "Complete the required profile details before activating.",
            );
            return;
          }
          void updateParticipation(action);
        }}
        onCancelWithdraw={() => setIsConfirmingWithdrawal(false)}
        onConfirmWithdraw={() => void confirmWithdrawal()}
        onConsentChange={setConsentConfirmed}
        onRequestWithdraw={() => setIsConfirmingWithdrawal(true)}
        status={status}
      />
      <NotificationPreferencesPanel
        accessToken={accessToken}
        onNavigate={onNavigate}
        audience="tenant"
      />
    </section>
  );
}
