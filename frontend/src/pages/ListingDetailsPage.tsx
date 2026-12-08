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
      onNavigate(
        `/login?returnTo=${encodeURIComponent(`/listings/${listingId}`)}`,
      );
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
    if (accessToken === null) {
      return;
    }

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
      setPublicMapPoint(null);
      setMapLocationError(null);
      setIsLoadingMapLocation(false);
      setTrustSummary(null);
      setTrustSummaryError(null);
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

        setListing(payload);
        try {
          setTrustSummary(await getListingTrustSummary(listingId));
        } catch (trustError: unknown) {
          if (!controller.signal.aborted) {
            setTrustSummaryError(
              trustError instanceof Error
                ? trustError.message
                : "Trust information could not be loaded.",
            );
          }
        }
        if (
          typeof payload.approximate_latitude === "number" &&
          typeof payload.approximate_longitude === "number"
        ) {
          setPublicMapPoint({
            latitude: payload.approximate_latitude,
            longitude: payload.approximate_longitude,
          });
        } else if (payload.has_map_location === true) {
          setIsLoadingMapLocation(true);
          try {
            const location = await getPublicListingMapLocation(
              listingId,
              controller.signal,
            );
            setPublicMapPoint({
              latitude: location.approximate_latitude,
              longitude: location.approximate_longitude,
            });
          } catch (locationError: unknown) {
            if (!controller.signal.aborted) {
              if (
                locationError instanceof ApiError &&
                locationError.statusCode === 404
              ) {
                setMapLocationError(null);
              } else {
                setMapLocationError(
                  locationError instanceof Error
                    ? locationError.message
                    : "The map location could not be loaded.",
                );
              }
            }
          } finally {
            if (!controller.signal.aborted) {
              setIsLoadingMapLocation(false);
            }
          }
        }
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
  }, [listingId]);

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
    <main className="room-details-page"
      style={{
        minHeight: "100vh",
        background: "#f7f8fa",
        color: "#182230",
        fontFamily: "system-ui, sans-serif",
        padding: "48px 24px",
      }}
    >
      <article
        style={{
          background: "white",
          border: "1px solid #e3e7ed",
          borderRadius: 14,
          margin: "0 auto",
          maxWidth: 800,
          padding: 28,
        }}
      >
        <AppLink
          href="/"
          onNavigate={onNavigate}
          style={{ color: "#244b35", fontWeight: 600, textDecoration: "none" }}
        >
          ← Back to rooms
        </AppLink>

        {sessionRestoreError !== null && (
          <div role="alert" style={{ color: "#9b2820", marginTop: 16 }}>
            <p>{sessionRestoreError}</p>
            <button onClick={onRetrySessionRestore} type="button">
              Retry session check
            </button>
            {" "}
            <AppLink href="/login" onNavigate={onNavigate}>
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
            {error}
          </p>
        )}

        {!isLoading && !error && listing && (
          <>
            {listing.photos.length > 0 ? (
              <div
                aria-label="Room photos"
                style={{
                  display: "grid",
                  gap: 12,
                  gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
                  marginTop: 24,
                }}
              >
                {listing.photos.map((photo, index) => (
                  <img
                    key={photo.photo_id}
                    alt={`Room interior ${index + 1} for ${listing.title}`}
                    src={photo.url}
                    style={{
                      borderRadius: 10,
                      height: 260,
                      objectFit: "cover",
                      width: "100%",
                    }}
                  />
                ))}
              </div>
            ) : (
              <div
                aria-hidden="true"
                style={{
                  alignItems: "center",
                  background: "linear-gradient(135deg, #dce9df, #f1e8d8)",
                  borderRadius: 10,
                  color: "#355b43",
                  display: "flex",
                  fontWeight: 600,
                  height: 260,
                  justifyContent: "center",
                  marginTop: 24,
                }}
              >
                Room photos are not available yet
              </div>
            )}
            <p style={{ color: "#476b55", margin: "24px 0 6px" }}>
              {listing.room_type.replaceAll("_", " ")}
            </p>
            <h1 style={{ fontSize: 32, margin: "0 0 16px" }}>
              {listing.title}
            </h1>
            {onReportListing !== undefined && (
              <button
                className="secondary-button"
                onClick={() => onReportListing(listing.listing_id)}
                type="button"
              >
                Report this listing
              </button>
            )}
            {onReportLandlord !== undefined && (
              <button
                className="secondary-button"
                onClick={() => onReportLandlord(listing.listing_id)}
                type="button"
              >
                Report this landlord
              </button>
            )}
            <section
              aria-labelledby="landlord-trust-heading"
              style={{
                background: "#f7f9fa",
                border: "1px solid #e3e7ed",
                borderRadius: 10,
                marginTop: 16,
                padding: 18,
              }}
            >
              <h2 id="landlord-trust-heading">Landlord trust information</h2>
              {trustSummaryError !== null && (
                <p role="status">Trust information is temporarily unavailable.</p>
              )}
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
                        {new Intl.DateTimeFormat("en-ZA", {
                          dateStyle: "medium",
                        }).format(new Date(trustSummary.account_created_at))}
                      </dd>
                    </div>
                  </dl>
                  <p style={{ color: "#596579", fontSize: 13 }}>
                    {trustSummary.verification_disclaimer}
                  </p>
                </>
              )}
            </section>
            <p style={{ color: "#596579", lineHeight: 1.7 }}>
              {listing.description}
            </p>
            <dl
              style={{
                display: "grid",
                gap: 16,
                gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
                marginTop: 28,
              }}
            >
              <div>
                <dt style={{ color: "#596579" }}>Monthly rent</dt>
                <dd style={{ fontWeight: 700, margin: "4px 0 0" }}>
                  {formatCurrency(listing.monthly_rent)}
                </dd>
              </div>
              <div>
                <dt style={{ color: "#596579" }}>Deposit</dt>
                <dd style={{ fontWeight: 700, margin: "4px 0 0" }}>
                  {formatCurrency(listing.deposit_amount)}
                </dd>
              </div>
              <div>
                <dt style={{ color: "#596579" }}>Address</dt>
                <dd style={{ margin: "4px 0 0" }}>{listing.address}</dd>
              </div>
              <div>
                <dt style={{ color: "#596579" }}>Area</dt>
                <dd style={{ margin: "4px 0 0" }}>
                  {listing.area_name ?? `Area #${listing.area_id}`}
                </dd>
              </div>
              <div>
                <dt style={{ color: "#596579" }}>Available from</dt>
                <dd style={{ margin: "4px 0 0" }}>
                  {formatDate(listing.date_available)}
                </dd>
              </div>
              {listing.amenities.length > 0 && (
                <div>
                  <dt style={{ color: "#596579" }}>Amenities</dt>
                  <dd style={{ margin: "4px 0 0" }}>
                    {listing.amenities.join(", ")}
                  </dd>
                </div>
              )}
            </dl>
            <section aria-label="Room location" style={{ marginTop: 28 }}>
              <h2 style={{ fontSize: 20, marginBottom: 8 }}>Room location</h2>
              {publicMapPoint !== null ? (
                <RoomMap
                  approximate
                  label="Approximate room location"
                  point={publicMapPoint}
                />
              ) : isLoadingMapLocation ? (
                <p role="status">Loading approximate map location…</p>
              ) : mapLocationError !== null ? (
                <p role="alert">{mapLocationError}</p>
              ) : (
                <p style={{ color: "#596579" }}>
                  The landlord has not added a map location.
                </p>
              )}
            </section>
            <section aria-label="Save room" style={{ marginTop: 24 }}>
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
                <AppLink href="/login" onNavigate={onNavigate}>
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
            {isAuthReady && (
              <section
                aria-label="Contact request"
                style={{ marginTop: 28 }}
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
                    <AppLink href="/login" onNavigate={onNavigate}>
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
                    <AppLink href="/tenant" onNavigate={onNavigate}>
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
