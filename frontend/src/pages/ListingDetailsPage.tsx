import { useEffect, useState } from "react";

import {
  ApiError,
  buildApiUrl,
  createContactRequest,
  deleteSavedListing,
  getAmenities,
  getMyRentalInterests,
  getPublicInterestOpportunities,
  getPublicListingMapLocation,
  getListingTrustSummary,
  getSavedListingStatus,
  saveListing,
  type InterestOpportunity,
  type RentalInterest,
  type RentalInterestStatus,
  type ListingTrustSummary,
} from "../api";
import AppLink from "../components/AppLink";
import RentalInterestRegistrationForm from "../components/RentalInterestRegistrationForm";
import { accommodationDate, roomTypeLabel } from "../components/accommodationPresentation";
import "./Marketplace.css";
import RoomMap from "../components/RoomMap";
import TrustStatusLabel from "../components/TrustStatusLabel";
import type { Listing } from "../components/ListingCard";
import type { Amenity } from "../types/listing";

type ListingDetailsPageProps = {
  accessToken: string | null;
  isAuthReady: boolean;
  isAuthenticated: boolean;
  isTenant: boolean;
  listingId: number;
  matchExposureId?: number | null;
  matchReview?: string | null;
  onReportListing?: (listingId: number) => void;
  onReportLandlord?: (listingId: number) => void;
  onNavigate: (path: string) => void;
  onRetrySessionRestore: () => void;
  sessionNotice: string | null;
  sessionRestoreError: string | null;
  browsePath?: string;
  signInPath?: string;
};

function isListing(value: unknown): value is Listing {
  if (typeof value !== "object" || value === null) {
    return false;
  }

  const listing = value as Record<string, unknown>;

  return (
    typeof listing.listing_id === "number" &&
    typeof listing.area_id === "number" &&
    (listing.area_name === undefined ||
      listing.area_name === null ||
      typeof listing.area_name === "string") &&
    typeof listing.title === "string" &&
    typeof listing.description === "string" &&
    typeof listing.room_type === "string" &&
    (typeof listing.monthly_rent === "string" ||
      typeof listing.monthly_rent === "number") &&
    (typeof listing.deposit_amount === "string" ||
      typeof listing.deposit_amount === "number") &&
    typeof listing.address === "string" &&
    typeof listing.date_available === "string" &&
    typeof listing.status === "string" &&
    typeof listing.created_at === "string" &&
    (listing.has_map_location === undefined ||
      typeof listing.has_map_location === "boolean") &&
    (listing.approximate_latitude === undefined ||
      listing.approximate_latitude === null ||
      (typeof listing.approximate_latitude === "number" &&
        Number.isFinite(listing.approximate_latitude))) &&
    (listing.approximate_longitude === undefined ||
      listing.approximate_longitude === null ||
      (typeof listing.approximate_longitude === "number" &&
        Number.isFinite(listing.approximate_longitude))) &&
    Array.isArray(listing.amenities) &&
    listing.amenities.every((amenity) => typeof amenity === "string") &&
    Array.isArray(listing.photos) &&
    listing.photos.every(
      (photo) =>
        typeof photo === "object" &&
        photo !== null &&
        typeof photo.photo_id === "number" &&
        typeof photo.url === "string" &&
        typeof photo.uploaded_at === "string",
    )
  );
}

function formatCurrency(value: string | number): string {
  const amount = Number(value);
  if (!Number.isFinite(amount)) {
    return "Amount unavailable";
  }

  return new Intl.NumberFormat("en-ZA", {
    style: "currency",
    currency: "ZAR",
    maximumFractionDigits: 2,
  }).format(amount);
}

function formatDate(value: string): string {
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }
  return new Intl.DateTimeFormat("en-ZA", { dateStyle: "medium" }).format(date);
}

function formatDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }
  return new Intl.DateTimeFormat("en-ZA", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

const activeInterestStatuses: RentalInterestStatus[] = [
  "active",
  "waitlisted",
  "contacted",
  "invited_to_apply",
];

const interestStatusLabels: Record<RentalInterestStatus, string> = {
  active: "Registered",
  waitlisted: "Waitlisted",
  contacted: "Contacted",
  invited_to_apply: "Invited to apply",
  converted: "Converted",
  withdrawn: "Withdrawn",
  expired: "Expired",
  closed: "Closed",
};

export default function ListingDetailsPage({
  accessToken,
  isAuthReady,
  isAuthenticated,
  isTenant,
  listingId,
  matchExposureId,
  matchReview,
  onReportListing,
  onReportLandlord,
  onNavigate,
  onRetrySessionRestore,
  sessionNotice,
  sessionRestoreError,
  browsePath = "/",
  signInPath = "/login",
}: ListingDetailsPageProps) {
  const [listing, setListing] = useState<Listing | null>(null);
  const [trustSummary, setTrustSummary] =
    useState<ListingTrustSummary | null>(null);
  const [trustSummaryError, setTrustSummaryError] = useState<string | null>(
    null,
  );
  const [publicMapPoint, setPublicMapPoint] = useState<{
    latitude: number;
    longitude: number;
  } | null>(null);
  const [mapLocationError, setMapLocationError] = useState<string | null>(null);
  const [isLoadingMapLocation, setIsLoadingMapLocation] = useState(false);
  const [showMap, setShowMap] = useState(false);
  const [mapAttempt, setMapAttempt] = useState(0);
  const [mapMissing, setMapMissing] = useState(false);
  const [trustAttempt, setTrustAttempt] = useState(0);
  const [isLoadingTrust, setIsLoadingTrust] = useState(true);
  const [listingAttempt, setListingAttempt] = useState(0);
  const hasLocation = listing?.has_map_location === true ||
    (typeof listing?.approximate_latitude === "number" && typeof listing?.approximate_longitude === "number");
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [contactRequestError, setContactRequestError] = useState<string | null>(
    null,
  );
  const [contactRequestNotice, setContactRequestNotice] = useState<
    string | null
  >(null);
  const [isSubmittingContactRequest, setIsSubmittingContactRequest] =
    useState(false);
  const [isSaved, setIsSaved] = useState(false);
  const [isLoadingSavedStatus, setIsLoadingSavedStatus] = useState(false);
  const [isUpdatingSavedStatus, setIsUpdatingSavedStatus] = useState(false);
  const [savedListingError, setSavedListingError] = useState<string | null>(
    null,
  );
  const [savedListingNotice, setSavedListingNotice] = useState<string | null>(
    null,
  );
  const [interestOpportunity, setInterestOpportunity] =
    useState<InterestOpportunity | null>(null);
  const [isLoadingInterestOpportunity, setIsLoadingInterestOpportunity] =
    useState(true);
  const [interestOpportunityError, setInterestOpportunityError] = useState<
    string | null
  >(null);
  const [existingInterest, setExistingInterest] =
    useState<RentalInterest | null>(null);
  const [isLoadingExistingInterest, setIsLoadingExistingInterest] =
    useState(false);
  const [interestStatusError, setInterestStatusError] = useState<string | null>(
    null,
  );
  const [interestFormOpen, setInterestFormOpen] = useState(false);
  const [interestNotice, setInterestNotice] = useState<string | null>(null);
  const [interestPreferences, setInterestPreferences] = useState<Amenity[]>([]);
  const [interestPreferencesError, setInterestPreferencesError] = useState<
    string | null
  >(null);

  function handleRegisterInterest(): void {
    setInterestNotice(null);
    if (accessToken === null) {
      onNavigate(signInPath);
      return;
    }
    setInterestFormOpen(true);
  }

  async function handleToggleSavedListing(): Promise<void> {
    if (accessToken === null) {
      return;
    }

    setSavedListingError(null);
    setSavedListingNotice(null);
    setIsUpdatingSavedStatus(true);
    try {
      if (isSaved) {
        await deleteSavedListing(accessToken, listingId);
        setIsSaved(false);
        setSavedListingNotice("Room removed from your saved listings.");
      } else {
        await saveListing(accessToken, listingId);
        setIsSaved(true);
        setSavedListingNotice("Room saved to your tenant dashboard.");
      }
    } catch (saveError: unknown) {
      setSavedListingError(
        saveError instanceof Error
          ? saveError.message
          : "The room could not be saved.",
      );
    } finally {
      setIsUpdatingSavedStatus(false);
    }
  }

  async function handleContactRequest(): Promise<void> {
    if (accessToken === null || isSubmittingContactRequest) return;

    setContactRequestError(null);
    setContactRequestNotice(null);
    setIsSubmittingContactRequest(true);
    try {
      if (matchExposureId != null) {
        await createContactRequest(
          accessToken,
          listingId,
          matchExposureId,
          matchReview,
        );
      } else {
        await createContactRequest(accessToken, listingId);
      }
      setContactRequestNotice("Your contact request was submitted.");
    } catch (requestError: unknown) {
      setContactRequestError(
        requestError instanceof ApiError
          ? requestError.message
          : requestError instanceof Error
            ? requestError.message
            : "Your contact request could not be submitted.",
      );
    } finally {
      setIsSubmittingContactRequest(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();

    async function loadListing(): Promise<void> {
      setIsLoading(true);
      setError(null);
      setListing(null);
      setPublicMapPoint(null);
      setMapMissing(false);
      try {
        const response = await fetch(
          buildApiUrl(`/api/v1/listings/${listingId}`),
          {
            signal: controller.signal,
          },
        );
        if (response.status === 404) {
          setError("This room could not be found or is no longer available.");
          return;
        }
        if (!response.ok) {
          throw new Error(`Request failed with status ${response.status}`);
        }

        const payload: unknown = await response.json();
        if (!isListing(payload)) {
          throw new Error("The listing response has an unexpected format.");
        }

        if (!controller.signal.aborted) setListing(payload);
      } catch (requestError) {
        if (controller.signal.aborted) {
          return;
        }

        setError(
          requestError instanceof Error
            ? requestError.message
            : "Listing details could not be loaded.",
        );
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      }
    }

    void loadListing();
    return () => controller.abort();
  }, [listingId, listingAttempt]);

  useEffect(() => {
    if (!listing) return;
    const controller = new AbortController();
    setTrustSummary(null);
    setTrustSummaryError(null);
    setIsLoadingTrust(true);
    void getListingTrustSummary(listingId, controller.signal).then((summary) => {
      const states = ["verified", "under_review", "rejected", "expired", "unverified"];
      if (!summary || typeof summary.verification_disclaimer !== "string" ||
          ![summary.phone_status, summary.identity_status, summary.property_authorization_status].every((value) => states.includes(value))) {
        throw new Error("Invalid trust response");
      }
      if (!controller.signal.aborted) setTrustSummary(summary);
    }).catch(() => {
      if (!controller.signal.aborted) setTrustSummaryError("Trust information is temporarily unavailable.");
    }).finally(() => {
      if (!controller.signal.aborted) setIsLoadingTrust(false);
    });
    return () => controller.abort();
  }, [listing, listingId, trustAttempt]);

  useEffect(() => {
    if (!showMap || !listing || !hasLocation || publicMapPoint !== null) return;
    if (typeof listing.approximate_latitude === "number" && typeof listing.approximate_longitude === "number") {
      setPublicMapPoint({ latitude: listing.approximate_latitude, longitude: listing.approximate_longitude });
      return;
    }
    const controller = new AbortController();
    setIsLoadingMapLocation(true);
    setMapLocationError(null);
    setMapMissing(false);
    void getPublicListingMapLocation(listingId, controller.signal).then((location) => {
      if (!controller.signal.aborted) setPublicMapPoint({
        latitude: location.approximate_latitude, longitude: location.approximate_longitude,
      });
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.statusCode === 404) setMapMissing(true);
      else setMapLocationError("The approximate map location could not be loaded.");
    }).finally(() => {
      if (!controller.signal.aborted) setIsLoadingMapLocation(false);
    });
    return () => controller.abort();
  }, [hasLocation, listing, listingId, mapAttempt, publicMapPoint, showMap]);

  useEffect(() => {
    let active = true;
    setIsLoadingInterestOpportunity(true);
    setInterestOpportunityError(null);
    setInterestOpportunity(null);
    setInterestFormOpen(false);
    setInterestNotice(null);
    setInterestPreferences([]);
    setInterestPreferencesError(null);

    getPublicInterestOpportunities()
      .then((opportunities) => {
        if (active) {
          setInterestOpportunity(
            opportunities.find((item) => item.listing_id === listingId) ?? null,
          );
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setInterestOpportunityError(
            requestError instanceof Error
              ? requestError.message
              : "Future availability could not be checked.",
          );
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingInterestOpportunity(false);
        }
      });

    return () => {
      active = false;
    };
  }, [listingId]);

  useEffect(() => {
    if (accessToken === null || interestOpportunity === null) {
      setExistingInterest(null);
      setIsLoadingExistingInterest(false);
      setInterestStatusError(null);
      return;
    }

    let active = true;
    setIsLoadingExistingInterest(true);
    setInterestStatusError(null);
    getMyRentalInterests(accessToken)
      .then((interests) => {
        if (active) {
          setExistingInterest(
            interests.find(
              (interest) =>
                interest.opportunity.opportunity_id ===
                  interestOpportunity.opportunity_id &&
                activeInterestStatuses.includes(interest.status),
            ) ?? null,
          );
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setInterestStatusError(
            requestError instanceof Error
              ? requestError.message
              : "Your registration status could not be checked.",
          );
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingExistingInterest(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, interestOpportunity]);

  useEffect(() => {
    if (
      !interestFormOpen ||
      accessToken === null ||
      interestPreferences.length > 0
    ) {
      return;
    }
    let active = true;
    getAmenities()
      .then((amenities) => {
        if (active) {
          setInterestPreferences(amenities);
          setInterestPreferencesError(null);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setInterestPreferencesError(
            requestError instanceof Error
              ? requestError.message
              : "Optional amenity preferences could not be loaded.",
          );
        }
      });
    return () => {
      active = false;
    };
  }, [accessToken, interestFormOpen, interestPreferences.length]);

  const opportunityCanRegister =
    interestOpportunity?.availability_status === "open" ||
    (interestOpportunity?.availability_status === "full" &&
      interestOpportunity.waitlist_enabled);
  const canAccessRegistration =
    isAuthReady && (isTenant || !isAuthenticated);

  useEffect(() => {
    if (accessToken === null) {
      setIsSaved(false);
      setIsLoadingSavedStatus(false);
      return;
    }

    let active = true;
    setIsLoadingSavedStatus(true);
    getSavedListingStatus(accessToken, listingId)
      .then((result) => {
        if (active) {
          setIsSaved(result.saved);
        }
      })
      .catch((statusError: unknown) => {
        if (active) {
          setSavedListingError(
            statusError instanceof Error
              ? statusError.message
              : "Saved listing status could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingSavedStatus(false);
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, listingId]);

  return (
    <main className="room-details-page accommodation-detail">
      <article>
        <AppLink className="market-details-nav" href={browsePath} onNavigate={onNavigate}>Back to rooms</AppLink>

        {sessionRestoreError !== null && (
          <div role="alert" style={{ color: "#9b2820", marginTop: 16 }}>
            <p>{sessionRestoreError}</p>
            <button onClick={onRetrySessionRestore} type="button">
              Retry session check
            </button>
            {" "}
            <AppLink href={signInPath} onNavigate={onNavigate}>
              Sign in
            </AppLink>
          </div>
        )}
        {sessionNotice !== null && (
          <p role="status" style={{ marginTop: 16 }}>
            {sessionNotice}
          </p>
        )}
        {isLoading && <p role="status">Loading room details…</p>}

        {!isLoading && error && (
          <p role="alert" style={{ color: "#9b2820", marginTop: 24 }}>
            {error} <button type="button" className="secondary-button" onClick={() => setListingAttempt((attempt) => attempt + 1)}>Retry room details</button>
          </p>
        )}

        {!isLoading && !error && listing && (
          <>
            <div className="detail-leading">
              <div className="detail-gallery" aria-label="Room photos">
                {listing.photos.length > 0 ? listing.photos.map((photo, index) => (
                  <img key={photo.photo_id} alt={"Room interior " + (index + 1) + " for " + listing.title}
                    src={photo.url} loading={index === 0 ? "eager" : "lazy"} decoding="async" />
                )) : <p className="detail-no-photo">No room photo available</p>}
              </div>
              <section className="detail-summary" aria-labelledby="room-detail-title">
                <p className="detail-room-kind">{listing.area_name || "Area not provided"} &middot; {roomTypeLabel(listing.room_type)}</p>
                <h1 id="room-detail-title">{listing.title}</h1>
                <dl className="detail-facts">
                  <div><dt>Monthly rent</dt><dd>{formatCurrency(listing.monthly_rent)}</dd></div>
                  <div><dt>Deposit</dt><dd>{formatCurrency(listing.deposit_amount)}</dd></div>
                  <div><dt>Advertised availability</dt><dd>{accommodationDate(listing.date_available) ?? "Ask about availability"}</dd></div>
                  <div><dt>Area</dt><dd>{listing.area_name || "Area not provided"}</dd></div>
                </dl>
                <div className="detail-actions">
            {isAuthReady && (
              <section
                aria-label="Contact request"
              >
                {accessToken !== null ? (
                  <button
                    className="primary-button"
                    disabled={isSubmittingContactRequest}
                    onClick={() => void handleContactRequest()}
                    type="button"
                  >
                    {isSubmittingContactRequest
                      ? "Submitting request…"
                      : "Request to contact"}
                  </button>
                ) : isAuthenticated ? (
                  <p role="status">
                    Contact requests are available to tenant accounts.
                  </p>
                ) : (
                  <p>
                    <AppLink href={signInPath} onNavigate={onNavigate}>
                      Sign in as a tenant
                    </AppLink>{" "}
                    to request contact.
                  </p>
                )}
                {contactRequestError !== null && (
                  <p role="alert" style={{ color: "#9b2820" }}>
                    {contactRequestError}{" "}
                    {matchExposureId != null && (
                      <AppLink href="/tenant?view=matches" onNavigate={onNavigate}>
                        Return to your rental matches
                      </AppLink>
                    )}
                  </p>
                )}
                {contactRequestNotice !== null && (
                  <p role="status">
                    {contactRequestNotice}{" "}
                    <AppLink href="/conversations" onNavigate={onNavigate}>
                      Open messages
                    </AppLink>
                  </p>
                )}
              </section>
            )}
            <section aria-label="Save room">
              {accessToken !== null ? (
                <button
                  className="secondary-button"
                  disabled={isLoadingSavedStatus || isUpdatingSavedStatus}
                  onClick={() => void handleToggleSavedListing()}
                  type="button"
                >
                  {isLoadingSavedStatus
                    ? "Checking saved status…"
                    : isUpdatingSavedStatus
                      ? "Updating…"
                      : isSaved
                        ? "Remove from saved rooms"
                        : "Save this room"}
                </button>
              ) : !isAuthenticated ? (
                <AppLink href={signInPath} onNavigate={onNavigate}>
                  Sign in as a tenant to save this room
                </AppLink>
              ) : null}
              {savedListingError !== null && (
                <p role="alert" style={{ color: "#9b2820" }}>
                  {savedListingError}
                </p>
              )}
              {savedListingNotice !== null && (
                <p role="status">{savedListingNotice}</p>
              )}
            </section>
                </div>
                {(onReportListing || onReportLandlord) && (
                  <details className="detail-safety">
                    <summary>Safety and reporting</summary>
                    {onReportListing && <button className="secondary-button" type="button" onClick={() => onReportListing(listingId)}>Report this listing</button>}
                    {onReportLandlord && <button className="secondary-button" type="button" onClick={() => onReportLandlord(listingId)}>Report this landlord</button>}
                  </details>
                )}
              </section>
            </div>
            <div className="detail-more">
              <div>
                <section className="detail-data-panel" aria-labelledby="room-description-heading">
                  <h2 id="room-description-heading">About this room</h2>
                  <p>{listing.description}</p>
                  {listing.amenities.length > 0 && <><h3>Amenities</h3><p>{listing.amenities.join(", ")}</p></>}
                </section>
                <section className="detail-data-panel" aria-labelledby="room-location-heading">
                  <h2 id="room-location-heading">Room location</h2>
                  {listing.address && <p>{listing.address}</p>}
                  {!hasLocation || mapMissing ? <p>No approximate map location is available.</p>
                    : !showMap ? <button type="button" className="secondary-button" onClick={() => setShowMap(true)}>Show approximate map</button>
                    : publicMapPoint !== null ? <RoomMap approximate label="Approximate room location" point={publicMapPoint} />
                    : mapLocationError !== null ? <div role="alert">{mapLocationError} <button type="button" className="secondary-button"
                        onClick={() => setMapAttempt((attempt) => attempt + 1)}>Retry map location</button></div>
                      : isLoadingMapLocation && <p role="status">Loading approximate map location...</p>}
                </section>
              </div>
            <section
              aria-labelledby="landlord-trust-heading" className="detail-data-panel"
              style={{
                background: "#f7f9fa",
                border: "1px solid #e3e7ed",
                borderRadius: 10,
                marginTop: 16,
                padding: 18,
              }}
            >
              <h2 id="landlord-trust-heading">Landlord trust information</h2>
              {isLoadingTrust && <p role="status">Checking trust information...</p>}
              {trustSummaryError !== null && <div role="alert">
                <p>{trustSummaryError}</p>
                <button type="button" className="secondary-button" onClick={() => setTrustAttempt((attempt) => attempt + 1)}>Retry trust information</button>
              </div>}
              {trustSummary !== null && (
                <>
                  <dl
                    style={{
                      display: "grid",
                      gap: "10px 20px",
                      gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
                    }}
                  >
                    <div>
                      <dt>Phone</dt>
                      <dd>
                        <TrustStatusLabel
                          confirmedAt={trustSummary.phone_confirmed_at}
                          status={trustSummary.phone_status}
                        />
                      </dd>
                    </div>
                    <div>
                      <dt>Identity</dt>
                      <dd>
                        <TrustStatusLabel
                          confirmedAt={trustSummary.identity_confirmed_at}
                          status={trustSummary.identity_status}
                        />
                      </dd>
                    </div>
                    <div>
                      <dt>Property authorization</dt>
                      <dd>
                        <TrustStatusLabel
                          confirmedAt={
                            trustSummary.property_authorization_confirmed_at
                          }
                          status={trustSummary.property_authorization_status}
                        />
                      </dd>
                    </div>
                    <div>
                      <dt>Listing moderation</dt>
                      <dd>
                        {trustSummary.listing_moderation_status ?? "Not available"}
                      </dd>
                    </div>
                    <div>
                      <dt>Last updated</dt>
                      <dd>{formatDateTime(trustSummary.listing_updated_at)}</dd>
                    </div>
                    {trustSummary.listing_moderated_at !== null && (
                      <div>
                        <dt>Last moderated</dt>
                        <dd>
                          {formatDateTime(trustSummary.listing_moderated_at)}
                        </dd>
                      </div>
                    )}
                    <div>
                      <dt>Active listings</dt>
                      <dd>{trustSummary.active_listing_count}</dd>
                    </div>
                    <div>
                      <dt>Account created</dt>
                      <dd>
                        {formatDateTime(trustSummary.account_created_at)}
                      </dd>
                    </div>
                  </dl>
                  <p style={{ color: "#596579", fontSize: 13 }}>
                    {trustSummary.verification_disclaimer}
                  </p>
                </>
              )}
            </section>
            </div>
            {isLoadingInterestOpportunity && isAuthReady && (
              <p role="status" style={{ marginTop: 24 }}>
                Checking future availability…
              </p>
            )}
            {interestOpportunityError !== null && isAuthReady && (
              <p role="alert" style={{ color: "#9b2820", marginTop: 24 }}>
                Future-interest availability could not be checked:{" "}
                {interestOpportunityError}
              </p>
            )}
            {interestOpportunity !== null && (
              <section
                aria-label="Future rental interest"
                style={{ marginTop: 28 }}
              >
                <h2>Future availability</h2>
                <p>
                  {interestOpportunity.address} · {interestOpportunity.area_name} ·{" "}
                  {formatCurrency(interestOpportunity.monthly_rent)}/month
                </p>
                <p>
                  Expected from {formatDate(interestOpportunity.available_from)}
                  {interestOpportunity.available_until !== null
                    ? ` to ${formatDate(interestOpportunity.available_until)}`
                    : ""}
                  {interestOpportunity.available_units !== null
                    ? ` · ${interestOpportunity.available_units} unit(s) expected`
                    : ""}
                </p>
                {interestOpportunity.expected_rental_duration_months !==
                  null && (
                  <p>
                    Expected rental period:{" "}
                    {interestOpportunity.expected_rental_duration_months}{" "}
                    months
                  </p>
                )}
                <p>
                  Opportunity status:{" "}
                  {interestOpportunity.availability_status === "open"
                    ? "Open"
                    : interestOpportunity.availability_status === "full"
                      ? "Full"
                      : "Closed"}
                  {" · "}Active registration capacity:{" "}
                  {interestOpportunity.active_registration_count}/
                  {interestOpportunity.max_active_registrations}
                  {interestOpportunity.waitlist_count > 0
                    ? ` · ${interestOpportunity.waitlist_count} on the waitlist`
                    : ""}
                </p>
                {interestOpportunity.availability_status === "closed" && (
                  <p role="status">
                    This opportunity is closed to new registrations.
                  </p>
                )}
                {interestOpportunity.availability_status === "full" && (
                    <p role="status">
                      The active registration capacity is full.
                      {interestOpportunity.waitlist_enabled
                        ? " If you submit the form, you will be asked to explicitly confirm joining the waiting list."
                        : " Waiting-list registration is unavailable."}
                    </p>
                )}
                {existingInterest !== null ? (
                  <p role="status">
                    Your interest is {interestStatusLabels[existingInterest.status].toLowerCase()}.{" "}
                    <AppLink href="/tenant?view=interests" onNavigate={onNavigate}>
                      View your future interests
                    </AppLink>
                  </p>
                ) : canAccessRegistration &&
                  opportunityCanRegister &&
                  interestStatusError === null ? (
                  <>
                    <button
                      className="primary-button"
                      disabled={isLoadingExistingInterest}
                      onClick={handleRegisterInterest}
                      type="button"
                    >
                      {isLoadingExistingInterest
                        ? "Checking registration…"
                        : "Register Interest"}
                    </button>
                    {interestFormOpen && isTenant && accessToken !== null && (
                      <div className="rental-interest-existing">
                        <p>
                          Registering is free and does not reserve the room.
                          No payment or deposit is required. A registration
                          does not guarantee accommodation.
                        </p>
                        {interestPreferencesError !== null && (
                          <p role="alert">
                            Optional amenity preferences could not be loaded:{" "}
                            {interestPreferencesError}
                          </p>
                        )}
                        <RentalInterestRegistrationForm
                          accessToken={accessToken}
                          amenities={interestPreferences}
                          key={interestOpportunity.opportunity_id}
                          onRegistered={(interest) => {
                            setExistingInterest(interest);
                            setInterestFormOpen(false);
                            setInterestNotice(
                              interest.status === "waitlisted"
                                ? "You joined the waitlist."
                                : "Your interest was registered.",
                            );
                          }}
                          opportunity={interestOpportunity}
                        />
                        <button
                          className="rental-interest-text-button"
                          onClick={() => setInterestFormOpen(false)}
                          type="button"
                        >
                          Cancel
                        </button>
                      </div>
                    )}
                  </>
                ) : isAuthenticated && !isTenant ? (
                  <p role="status">
                    Future rental interest registration is available to tenant
                    accounts.
                  </p>
                ) : !isAuthenticated &&
                  isAuthReady &&
                  opportunityCanRegister ? (
                  <button
                    className="primary-button"
                    onClick={handleRegisterInterest}
                    type="button"
                  >
                    Register Interest
                  </button>
                ) : null}
                {interestStatusError !== null && (
                  <p role="alert" style={{ color: "#9b2820" }}>
                    Your registration status could not be checked:{" "}
                    {interestStatusError}
                  </p>
                )}
                {interestNotice !== null && (
                  <p role="status">
                    {interestNotice}{" "}
                    <AppLink href="/tenant" onNavigate={onNavigate}>
                      Manage your interests
                    </AppLink>
                  </p>
                )}
              </section>
            )}
          </>
        )}
      </article>
    </main>
  );
}
