import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  buildApiUrl,
  createSavedSearch,
  getPublicListingMapLocation,
  getAmenities,
  getMySavedListings,
  saveListing,
  deleteSavedListing,
  type SavedSearchCreateRequest,
  type SavedSearchRoomType,
} from "../api";
import type { UserProfile } from "../api";
import AppLink from "../components/AppLink";
import type { GoogleAddressSelection } from "../components/GoogleAddressSearch";
import type { ListingMapPoint } from "../components/ListingResultsMap";
import { marketplaceEmptyMessage } from "../components/accommodationPresentation";
import { useInventoryQuery } from "./useInventoryQuery";
import "./Marketplace.css";
import ListingGrid from "../components/ListingGrid";
import SearchFilters, {
  type ListingFilters,
} from "../components/SearchFilters";
import type { Listing } from "../components/ListingCard";
import type { Area } from "../types/listing";

type MapCoordinates = {
  latitude: number;
  longitude: number;
};

const LISTINGS_PAGE_SIZE = 50;
const ListingResultsMap = lazy(() => import("../components/ListingResultsMap"));

function getAvailabilityDateFromSearch(search: string): string {
  const value = new URLSearchParams(search).get("availableBy") ?? "";
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : "";
}

function isListing(value: unknown): value is Listing {
  if (typeof value !== "object" || value === null) {
    return false;
  }

  const listing = value as Record<string, unknown>;

  return (
    typeof listing.listing_id === "number" &&
    typeof listing.area_id === "number" &&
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

function isArea(value: unknown): value is Area {
  if (typeof value !== "object" || value === null) {
    return false;
  }

  const area = value as Record<string, unknown>;
  return typeof area.area_id === "number" && typeof area.name === "string";
}

function getFiltersFromSearch(search: string): ListingFilters {
  const params = new URLSearchParams(search);
  const roomType = getSavedSearchRoomType(params.get("roomType") ?? "");
  const minimumRent = params.get("minimumRent") ?? "";
  const maximumRent = params.get("maximumRent") ?? "";

  return {
    location: params.get("location") ?? "",
    roomType: roomType ?? "",
    minimumRent:
      minimumRent !== "" && Number.isFinite(Number(minimumRent))
        ? minimumRent
        : "",
    maximumRent:
      maximumRent !== "" && Number.isFinite(Number(maximumRent))
        ? maximumRent
        : "",
    amenities: params.getAll("amenity"),
  };
}

type ListingsPageProps = {
  accessToken: string | null;
  isAuthReady: boolean;
  onNavigate: (path: string) => void;
  onRetrySessionRestore: () => void;
  onSignOut: () => void;
  profile: UserProfile | null;
  sessionNotice: string | null;
  sessionRestoreError: string | null;
  locationSearch?: string;
};

function getDashboardPath(profile: UserProfile): string {
  if (profile.roles.includes("admin")) {
    return "/admin";
  }
  if (profile.roles.includes("landlord")) {
    return "/landlord";
  }
  return "/tenant";
}

function getSavedSearchRoomType(value: string): SavedSearchRoomType | null {
  switch (value) {
    case "single_room":
    case "shared_room":
    case "bachelor_flat":
    case "self_contained":
      return value;
    default:
      return null;
  }
}

export default function ListingsPage({
  accessToken,
  isAuthReady,
  onNavigate,
  onRetrySessionRestore,
  onSignOut,
  profile,
  sessionNotice,
  sessionRestoreError,
  locationSearch = "",
}: ListingsPageProps) {
  const [baseListings, setBaseListings] = useState<Listing[]>([]);
  const [radiusListings, setRadiusListings] = useState<Listing[]>([]);
  const [resultsView, setResultsView] = useState<"list" | "map">("list");
  const [areas, setAreas] = useState<Area[]>([]);
  const [showOptions, setShowOptions] = useState(false);
  const readAmenities = useCallback((signal: AbortSignal) => showOptions ? getAmenities(signal) : Promise.resolve([]), [showOptions]);
  const amenityRead = useInventoryQuery(readAmenities);
  const amenities = amenityRead.result.status === "success" ? amenityRead.result.data : [];
  const [filters, setFilters] = useState<ListingFilters>(() =>
    getFiltersFromSearch(locationSearch),
  );
  const [availableBy, setAvailableBy] = useState(() =>
    getAvailabilityDateFromSearch(locationSearch),
  );
  const [searchCenter, setSearchCenter] =
    useState<GoogleAddressSelection | null>(null);
  const [radius, setRadius] = useState<5 | 10>(5);
  const listings = searchCenter === null ? baseListings : radiusListings;
  const [isSearchingRadius, setIsSearchingRadius] = useState(false);
  const [radiusSearchRetryKey, setRadiusSearchRetryKey] = useState(0);
  const [radiusSearchError, setRadiusSearchError] = useState<string | null>(
    null,
  );
  const [listingMapLocations, setListingMapLocations] = useState<
    Map<number, MapCoordinates>
  >(() => new Map());
  const mapLocationAttemptedIds = useRef(new Set<number>());
  const [isLoadingMapLocations, setIsLoadingMapLocations] = useState(false);
  const [mapRetry, setMapRetry] = useState(0);
  const [mapLocationError, setMapLocationError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [hasMoreListings, setHasMoreListings] = useState(false);
  const [nextListingsOffset, setNextListingsOffset] = useState(0);
  const [baseListingsHasMore, setBaseListingsHasMore] = useState(false);
  const [baseListingsOffset, setBaseListingsOffset] = useState(0);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [auxiliaryError, setAuxiliaryError] = useState(false);
  const pageLoad = useRef<AbortController | null>(null);
  const committedHere = useRef<string | null>(null);
  const readSaved = useCallback((signal: AbortSignal) =>
    accessToken === null ? Promise.resolve([]) : getMySavedListings(accessToken, signal), [accessToken]);
  const savedRead = useInventoryQuery(readSaved);
  const [saveOverrides, setSaveOverrides] = useState<Record<number, boolean>>({});
  const [savingRoom, setSavingRoom] = useState<number | null>(null);
  const [saveRoomFeedback, setSaveRoomFeedback] = useState<{ error: boolean; label: string } | null>(null);
  const saveInFlight = useRef(false);
  const savedIds = new Set(savedRead.result.status === "success" ? savedRead.result.data.map((item) => item.listing_id) : []);
  for (const [id, saved] of Object.entries(saveOverrides)) {
    if (saved) savedIds.add(Number(id));
    else savedIds.delete(Number(id));
  }

  async function toggleSavedRoom(id: number) {
    if (accessToken === null || savedRead.result.status !== "success" || saveInFlight.current) return;
    saveInFlight.current = true;
    const alreadySaved = savedIds.has(id);
    setSavingRoom(id);
    setSaveRoomFeedback(null);
    try {
      if (alreadySaved) await deleteSavedListing(accessToken, id);
      else await saveListing(accessToken, id);
      setSaveOverrides((current) => ({ ...current, [id]: !alreadySaved }));
      setSaveRoomFeedback({ error: false, label: alreadySaved ? "Room removed from Saved." : "Room added to Saved." });
    } catch (error: unknown) {
      setSaveRoomFeedback({ error: true, label: error instanceof Error ? error.message : "Unable to update saved rooms." });
    } finally {
      saveInFlight.current = false;
      setSavingRoom(null);
    }
  }
  const [isSavingSearch, setIsSavingSearch] = useState(false);
  const [enableWhatsAppAlerts, setEnableWhatsAppAlerts] = useState(false);
  const [savedSearchError, setSavedSearchError] = useState<string | null>(null);
  const [savedSearchNotice, setSavedSearchNotice] = useState<string | null>(
    null,
  );

  const loadListings = useCallback(async (signal: AbortSignal) => {
    setIsLoading(true);
    setError(null);

    try {
      const listingsResponse = await fetch(
        buildApiUrl("/api/v1/listings?limit=" + LISTINGS_PAGE_SIZE + "&offset=0"), { signal },
      );
      if (!listingsResponse.ok) throw new Error("Listings request failed with status " + listingsResponse.status);
      const listingsPayload: unknown = await listingsResponse.json();
      if (signal.aborted) return;
      if (!Array.isArray(listingsPayload) || !listingsPayload.every(isListing)) {
        throw new Error("The listings response has an unexpected format.");
      }
      setBaseListings(listingsPayload);
      setNextListingsOffset(listingsPayload.length);
      const baseHasMore =
        listingsResponse.headers.get("X-Has-More") === "true";
      setBaseListingsHasMore(baseHasMore);
      setBaseListingsOffset(listingsPayload.length);
      setHasMoreListings(baseHasMore);
      setLoadMoreError(null);
      setListingMapLocations(
        new Map(
          listingsPayload.flatMap((listing) =>
            typeof listing.approximate_latitude === "number" &&
            Number.isFinite(listing.approximate_latitude) &&
            typeof listing.approximate_longitude === "number" &&
            Number.isFinite(listing.approximate_longitude)
              ? [
                  [
                    listing.listing_id,
                    {
                      latitude: listing.approximate_latitude,
                      longitude: listing.approximate_longitude,
                    },
                  ] as const,
                ]
              : [],
          ),
        ),
      );
      setMapLocationError(null);
    } catch (requestError) {
      if (signal.aborted) {
        return;
      }

      setError(
        requestError instanceof Error
          ? requestError.message
          : "Listings could not be loaded.",
      );
    } finally {
      if (!signal.aborted) {
        setIsLoading(false);
      }
    }
  }, []);

  const loadMoreListings = useCallback(async () => {
    if (pageLoad.current !== null || isLoadingMore || isSearchingRadius || !hasMoreListings) {
      return;
    }

    const params = new URLSearchParams({
      limit: String(LISTINGS_PAGE_SIZE),
      offset: String(nextListingsOffset),
    });
    if (searchCenter !== null) {
      params.set("latitude", String(searchCenter.latitude));
      params.set("longitude", String(searchCenter.longitude));
      params.set("radius_km", String(radius));
    }
    const controller = new AbortController();
    pageLoad.current = controller;
    setIsLoadingMore(true);
    setLoadMoreError(null);
    try {
      const response = await fetch(
        buildApiUrl(`/api/v1/listings?${params.toString()}`), { signal: controller.signal },
      );
      if (!response.ok) {
        throw new Error(`Listings request failed with status ${response.status}`);
      }
      const payload: unknown = await response.json();
      if (!Array.isArray(payload) || !payload.every(isListing)) {
        throw new Error("The listings response has an unexpected format.");
      }
      if (controller.signal.aborted) return;
      const setPageListings = searchCenter === null ? setBaseListings : setRadiusListings;
      setPageListings((current) => {
        const existingIds = new Set(
          current.map((listing) => listing.listing_id),
        );
        return [
          ...current,
          ...payload.filter((listing) => !existingIds.has(listing.listing_id)),
        ];
      });
      setNextListingsOffset((offset) => offset + payload.length);
      const hasMore = response.headers.get("X-Has-More") === "true";
      if (searchCenter === null) {
        setBaseListingsOffset((offset) => offset + payload.length);
        setBaseListingsHasMore(hasMore);
      }
      if (searchCenter !== null) {
        setListingMapLocations((current) => {
          const next = new Map(current);
          for (const listing of payload) {
            if (
              typeof listing.approximate_latitude === "number" &&
              typeof listing.approximate_longitude === "number"
            ) {
              next.set(listing.listing_id, {
                latitude: listing.approximate_latitude,
                longitude: listing.approximate_longitude,
              });
            }
          }
          return next;
        });
      }
      setHasMoreListings(hasMore);
    } catch (requestError: unknown) {
      if (controller.signal.aborted) return;
      setLoadMoreError(
        requestError instanceof Error
          ? requestError.message
          : "More rooms could not be loaded.",
      );
    } finally {
      if (pageLoad.current === controller) {
        pageLoad.current = null;
        setIsLoadingMore(false);
      }
    }
  }, [
    hasMoreListings,
    isLoadingMore,
    isSearchingRadius,
    nextListingsOffset,
    radius,
    searchCenter,
  ]);

  useEffect(() => {
    const controller = new AbortController();
    void loadListings(controller.signal);

    return () => controller.abort();
  }, [loadListings, reloadKey]);

  useEffect(() => {
    const controller = new AbortController();
    setAuxiliaryError(false);
    void fetch(buildApiUrl("/api/v1/areas"), { signal: controller.signal }).then(async (response) => {
      if (!response.ok) throw new Error();
      const values: unknown = await response.json();
      if (!Array.isArray(values) || !values.every(isArea)) throw new Error();
      if (!controller.signal.aborted) setAreas(values);
    }).catch(() => {
      if (!controller.signal.aborted) setAuxiliaryError(true);
    });
    return () => controller.abort();
  }, [reloadKey]);

  useEffect(() => {
    pageLoad.current?.abort();
    pageLoad.current = null;
    setIsLoadingMore(false);
    setLoadMoreError(null);
    return () => pageLoad.current?.abort();
  }, [searchCenter, radius, reloadKey]);

  useEffect(() => {
    if (committedHere.current === locationSearch) {
      committedHere.current = null;
      return;
    }
    setFilters(getFiltersFromSearch(locationSearch));
    setAvailableBy(getAvailabilityDateFromSearch(locationSearch));
    setSearchCenter(null);
  }, [locationSearch]);

  useEffect(() => {
    if (searchCenter === null) {
      setRadiusListings([]);
      setIsSearchingRadius(false);
      setRadiusSearchError(null);
      setHasMoreListings(baseListingsHasMore);
      setNextListingsOffset(baseListingsOffset);
      return;
    }

    const controller = new AbortController();
    const params = new URLSearchParams({
      latitude: String(searchCenter.latitude),
      longitude: String(searchCenter.longitude),
      radius_km: String(radius),
      limit: String(LISTINGS_PAGE_SIZE),
      offset: "0",
    });
    setRadiusListings([]);
    setIsSearchingRadius(true);
    setRadiusSearchError(null);
    setHasMoreListings(false);
    setNextListingsOffset(0);

    async function searchWithinRadius(): Promise<void> {
      try {
        const response = await fetch(
          buildApiUrl(`/api/v1/listings?${params.toString()}`),
          { signal: controller.signal },
        );
        if (!response.ok) {
          const errorPayload: unknown = await response.json();
          const detail =
            typeof errorPayload === "object" &&
            errorPayload !== null &&
            "detail" in errorPayload &&
            typeof errorPayload.detail === "string"
              ? errorPayload.detail
              : `Radius search failed with status ${response.status}.`;
          throw new Error(detail);
        }

        const payload: unknown = await response.json();
        if (!Array.isArray(payload) || !payload.every(isListing)) {
          throw new Error("The radius search response has an unexpected format.");
        }
        if (controller.signal.aborted) {
          return;
        }
        setRadiusListings(payload);
        setHasMoreListings(response.headers.get("X-Has-More") === "true");
        setNextListingsOffset(payload.length);
        setListingMapLocations((current) => {
          const next = new Map(current);
          for (const listing of payload) {
            if (
              typeof listing.approximate_latitude === "number" &&
              Number.isFinite(listing.approximate_latitude) &&
              typeof listing.approximate_longitude === "number" &&
              Number.isFinite(listing.approximate_longitude)
            ) {
              next.set(listing.listing_id, {
                latitude: listing.approximate_latitude,
                longitude: listing.approximate_longitude,
              });
            }
          }
          return next;
        });
      } catch (searchError: unknown) {
        if (!controller.signal.aborted) {
          setRadiusSearchError(
            searchError instanceof Error
              ? searchError.message
              : "Radius search could not be completed.",
          );
          setHasMoreListings(false);
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsSearchingRadius(false);
        }
      }
    }

    void searchWithinRadius();
    return () => controller.abort();
  }, [
    baseListingsHasMore,
    baseListingsOffset,
    radius,
    radiusSearchRetryKey,
    searchCenter,
  ]);

  useEffect(() => {
    mapLocationAttemptedIds.current.clear();
  }, [reloadKey]);

  const filteredListings = useMemo(() => {
    const locationQuery = filters.location.trim().toLocaleLowerCase();
    const roomTypeQuery = filters.roomType.trim().toLocaleLowerCase();
    const minimumRent =
      filters.minimumRent === "" ? null : Number(filters.minimumRent);
    const maximumRent =
      filters.maximumRent === "" ? null : Number(filters.maximumRent);
    const areaNames = new Map(
      areas.map((area) => [area.area_id, area.name.toLocaleLowerCase()]),
    );

    return listings.filter((listing) => {
      const rent = Number(listing.monthly_rent);
      if (!Number.isFinite(rent)) {
        return false;
      }

      const matchesLocation =
        searchCenter !== null ||
        locationQuery === "" ||
        listing.address.toLocaleLowerCase().includes(locationQuery) ||
        listing.area_name?.toLocaleLowerCase().includes(locationQuery) ===
          true ||
        areaNames
          .get(listing.area_id)
          ?.includes(locationQuery) === true;
      const matchesRoomType =
        roomTypeQuery === "" ||
        listing.room_type.toLocaleLowerCase() === roomTypeQuery;
      const matchesMinimumRent =
        minimumRent === null || rent >= minimumRent;
      const matchesMaximumRent =
        maximumRent === null || rent <= maximumRent;
      const matchesAmenities = filters.amenities.every((amenity) =>
        listing.amenities.includes(amenity),
      );
      const matchesAvailability =
        availableBy === "" || listing.date_available <= availableBy;

      return (
        matchesLocation &&
        matchesRoomType &&
        matchesMinimumRent &&
        matchesMaximumRent &&
        matchesAmenities &&
        matchesAvailability
      );
    });
  }, [
    areas,
    availableBy,
    filters,
    listings,
    searchCenter,
  ]);

  useEffect(() => {
    if (resultsView !== "map") { setIsLoadingMapLocations(false); return; }
    const unresolvedListings = filteredListings.filter(
      (listing) =>
        listing.has_map_location === true &&
        !mapLocationAttemptedIds.current.has(listing.listing_id) &&
        !listingMapLocations.has(listing.listing_id) &&
        (typeof listing.approximate_latitude !== "number" ||
          !Number.isFinite(listing.approximate_latitude) ||
          typeof listing.approximate_longitude !== "number" ||
          !Number.isFinite(listing.approximate_longitude)),
    );
    if (unresolvedListings.length === 0) {
      setIsLoadingMapLocations(false);
      return;
    }

    const controller = new AbortController();
    for (const listing of unresolvedListings) {
      mapLocationAttemptedIds.current.add(listing.listing_id);
    }
    setIsLoadingMapLocations(true);
    setMapLocationError(null);

    let completed = false;
    async function loadMissingLocations(): Promise<void> {
      const results = await Promise.all(
        unresolvedListings.map(async (listing) => {
          try {
            const location = await getPublicListingMapLocation(
              listing.listing_id,
              controller.signal,
            );
            return {
              listingId: listing.listing_id,
              point: {
                latitude: location.approximate_latitude,
                longitude: location.approximate_longitude,
              },
              error: null,
            };
          } catch (locationError: unknown) {
            return {
              listingId: listing.listing_id,
              point: null,
              error:
                locationError instanceof Error
                  ? locationError.message
                  : "A listing map location could not be loaded.",
            };
          }
        }),
      );

      if (controller.signal.aborted) {
        return;
      }
      completed = true;

      const resolvedLocations = results.filter(
        (
          result,
        ): result is typeof result & {
          point: MapCoordinates;
        } => result.point !== null,
      );
      setListingMapLocations((current) => {
        const next = new Map(current);
        for (const result of resolvedLocations) {
          next.set(result.listingId, result.point);
        }
        return next;
      });

      const failures = results.filter((result) => result.error !== null);
      if (failures.length > 0) {
        setMapLocationError(
          `${failures.length} map location(s) could not be loaded. ${failures[0].error}`,
        );
      }
      setIsLoadingMapLocations(false);
    }

    void loadMissingLocations();
    return () => {
      controller.abort();
      if (!completed) {
        for (const listing of unresolvedListings) {
          mapLocationAttemptedIds.current.delete(listing.listing_id);
        }
      }
    };
  }, [filteredListings, listingMapLocations, mapRetry, resultsView]);

  const hasActiveFilters =
    Object.values({
      location: filters.location,
      roomType: filters.roomType,
      minimumRent: filters.minimumRent,
      maximumRent: filters.maximumRent,
      availableBy,
    }).some((value) => value.trim() !== "") ||
    filters.amenities.length > 0 ||
    searchCenter !== null;
  const hasAdvancedSearchFilters =
    searchCenter !== null || availableBy !== "";

  const browseQuery = new URLSearchParams(locationSearch);
  for (const key of ["location", "roomType", "minimumRent", "maximumRent", "availableBy", "amenity"]) browseQuery.delete(key);
  for (const [key, value] of Object.entries({
    location: filters.location.trim(), roomType: filters.roomType,
    minimumRent: filters.minimumRent, maximumRent: filters.maximumRent, availableBy,
  })) if (value) browseQuery.set(key, value);
  for (const amenity of filters.amenities) browseQuery.append("amenity", amenity);
  const filterSearch = browseQuery.size > 0 ? "?" + browseQuery.toString() : "";
  const browsePath = "/" + filterSearch;

  function applyFilters() {
    if (filterSearch !== locationSearch) {
      committedHere.current = filterSearch;
      onNavigate(browsePath);
    }
    document.getElementById("room-results")?.focus();
  }

  function selectSearchLocation(selection: GoogleAddressSelection): void {
    setSearchCenter(selection);
    setFilters((current) => ({
      ...current,
      location: selection.displayAddress ?? selection.address,
    }));
  }

  const mapListings = useMemo(
    () =>
      filteredListings.flatMap((listing): ListingMapPoint[] => {
        const coordinates = listingMapLocations.get(listing.listing_id);
        return coordinates === undefined
          ? []
          : [
              {
                listingId: listing.listing_id,
                title: listing.title,
                monthlyRent: listing.monthly_rent,
                ...coordinates,
              },
            ];
      }),
    [filteredListings, listingMapLocations],
  );

  async function handleSaveSearch(): Promise<void> {
    if (accessToken === null || isSavingSearch) {
      return;
    }

    const payload: SavedSearchCreateRequest = {};
    const location = filters.location.trim();
    if (location !== "") {
      payload.location = location;
    }
    const roomType = getSavedSearchRoomType(filters.roomType);
    if (roomType !== null) {
      payload.room_type = roomType;
    }
    if (filters.minimumRent !== "") {
      payload.minimum_rent = Number(filters.minimumRent);
    }
    if (filters.maximumRent !== "") {
      payload.maximum_rent = Number(filters.maximumRent);
    }
    if (filters.amenities.length > 0) {
      payload.amenities = filters.amenities;
    }
    if (enableWhatsAppAlerts) {
      payload.alerts_enabled = true;
    }

    setIsSavingSearch(true);
    setSavedSearchError(null);
    setSavedSearchNotice(null);
    try {
      await createSavedSearch(accessToken, payload);
      setSavedSearchNotice("Search saved. You can view it from your dashboard.");
    } catch (saveError: unknown) {
      setSavedSearchError(
        saveError instanceof Error
          ? saveError.message
          : "Your search could not be saved.",
      );
    } finally {
      setIsSavingSearch(false);
    }
  }

  return (
    <main className="marketplace accommodation-market">
      <section className="market-content">
        <header className="market-topbar">
          <AppLink className="modern-brand" href="/" onNavigate={onNavigate}><span aria-hidden="true">R</span> Room Rentals</AppLink>
          <nav aria-label="Account">
            {!isAuthReady ? <span role="status">Checking your session...</span>
              : sessionRestoreError !== null ? <>
                <button className="secondary-button" onClick={onRetrySessionRestore} type="button">Retry session</button>
                <AppLink href={"/login?returnTo=" + encodeURIComponent(browsePath)} onNavigate={onNavigate}>Sign in</AppLink>
              </> : profile !== null ? <>
                <AppLink href={getDashboardPath(profile)} onNavigate={onNavigate}>Your dashboard</AppLink>
                <button className="secondary-button" onClick={onSignOut} type="button">Sign out</button>
              </> : <>
                <AppLink href={"/login?returnTo=" + encodeURIComponent(browsePath)} onNavigate={onNavigate}>Sign in</AppLink>
                <AppLink className="primary-button" href={"/register?returnTo=" + encodeURIComponent(browsePath)} onNavigate={onNavigate}>Create account</AppLink>
              </>}
          </nav>
        </header>
        <div className="market-title">
          <h1>Find a room to rent</h1>
          <p>Compare accommodation by area, monthly rent and move-in date.</p>
        </div>
        {sessionRestoreError !== null && (
          <p
            role="alert"
            style={{
              background: "#fff1f0",
              border: "1px solid #e6aaa5",
              borderRadius: 12,
              color: "#7c241d",
              margin: "0 0 24px",
              padding: 16,
            }}
          >
            {sessionRestoreError}
          </p>
        )}
        {sessionNotice !== null && (
          <p role="status" style={{ margin: "0 0 24px" }}>
            {sessionNotice}
          </p>
        )}

        <SearchFilters amenities={amenities} availableBy={availableBy} filters={filters}
          onAvailabilityChange={setAvailableBy} hasLocationSelection={searchCenter !== null}
          onChange={(nextFilters) => {
            if (nextFilters.location !== filters.location) setSearchCenter(null);
            setFilters(nextFilters);
          }}
          onLocationSelected={selectSearchLocation} onRadiusChange={setRadius} radius={radius}
          onAdvancedChange={setShowOptions} onApply={applyFilters}
          amenitiesUnavailable={amenityRead.result.status === "error"} onRetryAmenities={amenityRead.retry}
        />
        {auxiliaryError && <p className="tenant-feedback" role="status">
          Some area names could not be checked. <button type="button" onClick={() => setReloadKey((key) => key + 1)}>Retry catalogue lookups</button>
        </p>}
        {accessToken !== null && savedRead.result.status === "error" && <p className="tenant-feedback" role="alert">
          Saved rooms could not be checked. <button type="button" onClick={savedRead.retry}>Retry saved rooms</button>
        </p>}
        {saveRoomFeedback && <p className="tenant-feedback" role={saveRoomFeedback.error ? "alert" : "status"}>{saveRoomFeedback.label}</p>}
        {isLoading && (
          <div className="results-loading" aria-busy="true">
            <p role="status">Finding your next space...</p>
            <div className="room-grid loading-grid" aria-hidden="true">
              {[0, 1, 2].map(item => <div className="room-skeleton" key={item}><div /><span /><span /></div>)}
            </div>
          </div>
        )}

        {!isLoading && error && (
          <div
            role="alert"
            style={{
              background: "#fff1f0",
              border: "1px solid #e6aaa5",
              borderRadius: 12,
              padding: 20,
            }}
          >
            <p style={{ margin: "0 0 12px" }}>
              We couldn’t load rooms right now. {error}
            </p>
            <button
              onClick={() => setReloadKey((key) => key + 1)}
              style={{
                background: "#244b35",
                border: 0,
                borderRadius: 8,
                color: "white",
                cursor: "pointer",
                font: "inherit",
                padding: "10px 16px",
              }}
              type="button"
            >
              Try again
            </button>
          </div>
        )}

        {!isLoading && !error && (
          <>
            {radiusSearchError !== null && (
              <div role="alert">
                <p>{radiusSearchError}</p>
                <button
                  onClick={() =>
                    setRadiusSearchRetryKey((current) => current + 1)
                  }
                  type="button"
                >
                  Retry radius search
                </button>
              </div>
            )}
            {profile?.roles.includes("tenant") &&
              accessToken !== null &&
              hasActiveFilters && (
                <div style={{ margin: "-8px 0 24px" }}>
                {!hasAdvancedSearchFilters && (
                  <label
                    style={{
                      alignItems: "flex-start",
                      display: "flex",
                      gap: 8,
                      marginBottom: 12,
                    }}
                  >
                    <input
                      checked={enableWhatsAppAlerts}
                      onChange={(event) =>
                        setEnableWhatsAppAlerts(
                          event.currentTarget.checked,
                        )
                      }
                      type="checkbox"
                    />
                    <span>
                      Send me a WhatsApp alert when a new approved room
                      matches this search. Verified WhatsApp is required;
                      you can turn alerts off from your dashboard.
                    </span>
                  </label>
                )}
                {hasAdvancedSearchFilters ? (
                    <p role="status">
                      Saved searches do not yet retain radius or availability
                      date filters. Clear those filters to save this search.
                    </p>
                  ) : (
                    <button
                      className="secondary-button"
                      disabled={isSavingSearch}
                      onClick={() => void handleSaveSearch()}
                      type="button"
                    >
                      {isSavingSearch ? "Saving search…" : "Save this search"}
                    </button>
                  )}
                  {savedSearchError !== null && (
                    <p role="alert">{savedSearchError}</p>
                  )}
                  {savedSearchNotice !== null && (
                    <p role="status">{savedSearchNotice}</p>
                  )}
                </div>
              )}
          </>
        )}

        <section aria-labelledby="room-results">
          <div className="results-toolbar">
            <div>
              <h2 id="room-results" tabIndex={-1}>Search results</h2>
              {!isLoading && !error && !isSearchingRadius && radiusSearchError === null && filteredListings.length > 0 && (
                <p aria-live="polite">{filteredListings.length} matching {filteredListings.length === 1 ? "room" : "rooms"} in {listings.length} loaded
                  {hasMoreListings ? ". More rooms may match." : ". All pages for this search are loaded."}</p>
              )}
            </div>
            {filteredListings.length > 0 && <div className="view-switch" aria-label="Results view">
              <button type="button" aria-pressed={resultsView === "list"} onClick={() => setResultsView("list")}>List</button>
              <button type="button" aria-pressed={resultsView === "map"} onClick={() => setResultsView("map")}>Map &amp; list</button>
            </div>}
          </div>
          {isSearchingRadius && <p role="status">Checking room locations within {radius} km...</p>}
          {!isLoading && !error && !isSearchingRadius && radiusSearchError === null && filteredListings.length === 0 && (
            <p className="tenant-feedback" role="status">{marketplaceEmptyMessage(hasMoreListings || loadMoreError !== null, hasActiveFilters)}</p>
          )}
          {!isLoading && !error && filteredListings.length > 0 && (
            <div className="market-results" data-map={resultsView === "map" || undefined}>
              <ListingGrid listings={filteredListings} onNavigate={onNavigate} returnTo={browsePath}
                savedIds={savedIds} savingId={savingRoom}
                onToggleSave={accessToken !== null && savedRead.result.status === "success" ? (id) => void toggleSavedRoom(id) : undefined} />
              {resultsView === "map" && (
                <aside className="market-map" aria-label="Approximate room map">
                  {mapListings.length > 0 || searchCenter !== null ? (
                    <Suspense fallback={<p role="status">Loading map view...</p>}>
                      <ListingResultsMap listings={mapListings} onNavigate={(path) =>
                        onNavigate(path + (browsePath === "/" ? "" : "?browse=" + encodeURIComponent(browsePath)))}
                        radius={radius} searchCenter={searchCenter} />
                    </Suspense>
                  ) : !isLoadingMapLocations && !mapLocationError && <p>No approximate map locations for these loaded rooms.</p>}
                  {isLoadingMapLocations && <p role="status">Loading approximate map locations...</p>}
                  {mapLocationError !== null && <div className="tenant-feedback" role="alert">
                    {mapLocationError} You can continue with the room list.
                    <button type="button" className="secondary-button" onClick={() => {
                      mapLocationAttemptedIds.current.clear();
                      setMapRetry((attempt) => attempt + 1);
                    }}>Retry map locations</button>
                  </div>}
                </aside>
              )}
            </div>
          )}
        </section>
        {!isLoading &&
          !error &&
          hasMoreListings && (
            <div className="market-more">
              {loadMoreError !== null && (
                <p role="alert">{loadMoreError}</p>
              )}
              <button
                className="secondary-button"
                disabled={isLoadingMore}
                onClick={() => void loadMoreListings()}
                type="button"
              >
                {isLoadingMore ? "Loading rooms…" : "Load more rooms"}
              </button>
            </div>
          )}
      <footer className="market-footer"><AppLink href="/register" onNavigate={onNavigate}>List a room</AppLink></footer>
      </section>
    </main>
  );
}
