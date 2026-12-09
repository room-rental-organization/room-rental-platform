import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent, ChangeEvent } from "react";

import {
  ApiError,
  createListing,
  getMyInventoryRoom,
  getMyProperty,
  getAmenities,
  getAreas,
  getReceivedContactRequests,
  getMyListings,
  getListingVacancyHistory,
  respondToContactRequest,
  submitListing,
  resolveArea,
  updateListing,
  updateListingAvailability,
  updateMyProfile,
  uploadListingPhoto,
  createVacancy,
  openVacancy,
  updateMyVacancy,
  withdrawListing,
  getMyVacancies,
  getMyVacancySummary,
  type ContactRequest,
  type InventoryProperty,
  type InventoryRoomRead,
  type ListingAvailability,
  type UserProfile,
  type Vacancy,
  type VacancySummary,
} from "../api";
import AppLink from "../components/AppLink";
import GoogleAddressSearch, {
  type GoogleAddressSelection,
} from "../components/GoogleAddressSearch";
import LandlordLeadsPanel from "../components/LandlordLeadsPanel";
import LandlordRentalInterestsPanel from "../components/LandlordRentalInterestsPanel";
import LandlordPerformanceAnalyticsPanel from "../components/LandlordPerformanceAnalyticsPanel";
import LandlordVacancyManagementPanel from "../components/LandlordVacancyManagementPanel";
import NotificationPreferencesPanel from "../components/NotificationPreferencesPanel";
import RentalInterestNotificationsPanel from "../components/RentalInterestNotificationsPanel";
import RoomMap, { type MapPoint } from "../components/RoomMap";
import type {
  Amenity,
  Area,
  Listing,
  ListingCreateRequest,
} from "../types/listing";
import { MoreDestinations, WorkspaceHeader } from "../components/LandlordWorkspace";
import LandlordInventoryPage, { ManagedSpaceUsage, type InventoryView } from "./LandlordInventoryPage";
import { chooseAdvertisementRoomPath, duplicateTargetPath, focusedVacancyPath, listingManagementPath, propertyPath, PROPERTIES_PATH } from "./inventoryRoutes";
import AdvertisementSaveFeedback from "./AdvertisementSaveFeedback";
import { AdvertisementReadFeedback } from "./AdvertisementTargetPicker";
import { advertisementRoomTypes as roomTypes, isAdvertisementSource, isEligibleAdvertisementRoom, isRoomType, readAdvertisementSources } from "./advertisementDuplication";
import { useDuplicateAdvertisementSave } from "./useDuplicateAdvertisementSave";
import { canCreateQuickVacancy, vacancyError } from "./inventoryVacancyActions";
import { registrationError } from "./inventoryRegistrationFields";
import { useInventoryQuery } from "./useInventoryQuery";
import { propertyAdvertisementLocation } from "./propertyLocality";
import PropertyAdvertisementLocation from "./PropertyAdvertisementLocation";
import { savedAdvertisementTerms } from "./bulkAdvertisementFields";
import "./LandlordDashboardPage.css";

type LandlordDashboardPageProps = {
  accessToken: string;
  onNavigate: (path: string) => void;
  onProfileUpdated: (profile: UserProfile) => void;
  profile: UserProfile;
  onSignOut: () => void;
  onInventoryReauthenticate?: () => void;
  initialView?: Exclude<DashboardView, "editor">;
  inventoryView?: InventoryView;
  advertiseRoomId?: number;
  duplicateAdvertisement?: { roomId: number; sourceId?: number };
  draftToEditId?: number;
  locationSearch?: string;
  focusedVacancy?: { vacancyId: number; propertyId: number };
};

type QuickVacancyTarget = {
  roomId: number;
  propertyId: number;
  listingId: number;
  today: string;
  property: InventoryProperty;
  area?: Area;
};
type VacancyFormCheck = { kind: "ready" | "refresh" | "changed"; vacancyId?: number };

type ListingFormFields = {
  areaName: string;
  title: string;
  description: string;
  roomType: ListingCreateRequest["room_type"] | "";
  monthlyRent: string;
  depositAmount: string;
  address: string;
  googlePlaceId: string | null;
  latitude: number | null;
  longitude: number | null;
  dateAvailable: string;
  amenities: string[];
};

type DashboardView =
  | "overview"
  | "listings"
  | "vacancies"
  | "enquiries"
  | "leads"
  | "matches"
  | "more"
  | "future"
  | "performance"
  | "account"
  | "editor";

const emptyForm: ListingFormFields = {
  areaName: "",
  title: "",
  description: "",
  roomType: "",
  monthlyRent: "",
  depositAmount: "",
  address: "",
  googlePlaceId: null,
  latitude: null,
  longitude: null,
  dateAvailable: "",
  amenities: [],
};

function isListingAvailability(
  value: string,
): value is ListingAvailability {
  return ["available", "reserved", "occupied"].includes(value);
}

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "The request could not be completed. Please try again.";
}

function getStatusLabel(status: string): string {
  switch (status) {
    case "draft":
      return "Draft";
    case "pending":
      return "Awaiting moderation";
    case "active":
      return "Active";
    case "closed":
      return "Closed";
    case "taken":
      return "Taken";
    case "removed":
      return "Removed";
    case "expired":
      return "Expired";
    default:
      return status;
  }
}

function formatRequestDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }

  return new Intl.DateTimeFormat("en-ZA", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function formatListingDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }

  return new Intl.DateTimeFormat("en-ZA", {
    dateStyle: "medium",
  }).format(date);
}

function formatRent(value: string | number): string {
  return `R ${Number(value).toLocaleString("en-ZA", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function isListingOutdated(listing: Listing): boolean {
  const lastUpdated = new Date(listing.updated_at ?? listing.created_at);
  return (
    !Number.isNaN(lastUpdated.getTime()) &&
    Date.now() - lastUpdated.getTime() > 30 * 24 * 60 * 60 * 1000
  );
}

export default function LandlordDashboardPage({
  accessToken,
  onNavigate,
  onProfileUpdated,
  profile,
  onSignOut,
  onInventoryReauthenticate,
  initialView = "overview",
  inventoryView,
  advertiseRoomId,
  duplicateAdvertisement,
  draftToEditId,
  focusedVacancy,
  locationSearch = "",
}: LandlordDashboardPageProps) {
  const [activeView, setActiveView] = useState<DashboardView>(advertiseRoomId === undefined ? initialView : "editor");
  const showInventory = inventoryView !== undefined;
  const duplicating = duplicateAdvertisement !== undefined;
  const propertyAdvert = advertiseRoomId !== undefined;
  const duplicateSave = useDuplicateAdvertisementSave(accessToken, duplicateAdvertisement?.roomId);
  const [chosenSource, setChosenSource] = useState(duplicateAdvertisement?.sourceId ?? null);
  const [appliedSource, setAppliedSource] = useState<number | null>(null);
  const [reviewedSuggestions, setReviewedSuggestions] = useState(false);
  const targetTitle = useRef<HTMLInputElement>(null);
  const inventoryPropertyId = inventoryView?.kind === "property" ? inventoryView.propertyId : null;
  const draftOpened = useRef(false);
  const listingSaveInFlight = useRef(false);
  const [listingActionId, setListingActionId] = useState<number | null>(null);
  const listingActionInFlight = useRef(false);
  const [advertSignInRequired, setAdvertSignInRequired] = useState(false);
  const loadAdvertRoom = useCallback(async (signal: AbortSignal) => {
    if (advertiseRoomId === undefined) return null;
    const { data: room } = await getMyInventoryRoom(accessToken, advertiseRoomId, signal);
    const parent = isEligibleAdvertisementRoom(room) && room.property_id !== null
      ? (await getMyProperty(accessToken, room.property_id, signal)).data : null;
    return { room, property: parent, ready: parent !== null && parent.archived_at === null };
  }, [accessToken, advertiseRoomId]);
  const advertRoomQuery = useInventoryQuery(loadAdvertRoom);
  const advertSelection = advertRoomQuery.result.status === "success" ? advertRoomQuery.result.data : null;
  const linkedAdvert = advertSelection?.room.listing_id;
  const advertError = advertRoomQuery.result.status === "error" ? advertRoomQuery.result.error : null;
  const advertBackPath = advertSelection?.room.property_id != null
    ? propertyPath(advertSelection.room.property_id) : PROPERTIES_PATH;

  useEffect(() => {
    if (!duplicating && linkedAdvert != null) onNavigate(listingManagementPath(linkedAdvert));
  }, [duplicating, linkedAdvert, onNavigate]);
  const canLoadSources = duplicating && advertSelection?.ready === true;
  const loadSources = useCallback((signal: AbortSignal) =>
    canLoadSources ? readAdvertisementSources(accessToken, signal) : Promise.resolve([]),
  [accessToken, canLoadSources]);
  const sources = useInventoryQuery(loadSources);
  const sourceOptions = sources.result.status === "success" ? sources.result.data : [];
  const selectedSource = sourceOptions.find((source) => source.id === chosenSource);
  const sourceReviewed = selectedSource !== undefined && selectedSource.id === appliedSource && reviewedSuggestions;
  useEffect(() => {
    if (appliedSource !== null) targetTitle.current?.focus();
  }, [appliedSource]);
  const [listings, setListings] = useState<Listing[]>([]);
  const [contactRequests, setContactRequests] = useState<ContactRequest[]>([]);
  const [accountProfile, setAccountProfile] = useState(profile);
  const [profileForm, setProfileForm] = useState({
    fullName: profile.full_name,
    businessName: profile.business_name ?? "",
  });
  const [profileError, setProfileError] = useState<string | null>(null);
  const [profileNotice, setProfileNotice] = useState<string | null>(null);
  const [isSavingProfile, setIsSavingProfile] = useState(false);
  const [areas, setAreas] = useState<Area[]>([]);
  const [areaSuggestions, setAreaSuggestions] = useState<Area[]>([]);
  const [areaSearchError, setAreaSearchError] = useState<string | null>(null);
  const [amenities, setAmenities] = useState<Amenity[]>([]);
  const [form, setForm] = useState<ListingFormFields>(emptyForm);
  const seededPropertyRoom = useRef<number | null>(null);
  const registeredAreaId = propertyAdvert && advertSelection?.ready ? advertSelection.property?.area_id ?? null : null;
  const readRegisteredLocality = useCallback(async (signal: AbortSignal) => {
    if (registeredAreaId === null) return null;
    const catalogue = await getAreas(undefined, signal);
    return catalogue.find(({ area_id }) => area_id === registeredAreaId) ?? null;
  }, [registeredAreaId]);
  const registeredLocality = useInventoryQuery(readRegisteredLocality);
  const propertyArea = registeredLocality.result.status === "success" ? registeredLocality.result.data : null;
  const registeredProperty = advertSelection?.property;
  const inheritedLocation = registeredProperty ? propertyAdvertisementLocation(registeredProperty, propertyArea) : null;
  const localityNeedsReview = propertyAdvert && inheritedLocation === null;
  useEffect(() => {
    if (!propertyAdvert || !advertSelection?.ready || seededPropertyRoom.current === advertSelection.room.rentable_space_id) return;
    seededPropertyRoom.current = advertSelection.room.rentable_space_id;
    const defaults = savedAdvertisementTerms(advertSelection.room, undefined, []);
    setForm((current) => ({
      ...current, title: current.title || advertSelection.room.name,
      description: current.description || defaults.description || "",
      roomType: current.roomType || defaults.room_type || "",
      monthlyRent: current.monthlyRent || defaults.monthly_rent || "",
      depositAmount: current.depositAmount || defaults.deposit_amount || "",
    }));
  }, [propertyAdvert, advertSelection]);
  const seededRoomAmenities = useRef<number | null>(null);
  useEffect(() => {
    if (!propertyAdvert || !advertSelection?.ready || !amenities.length) return;
    const room = advertSelection.room;
    if (seededRoomAmenities.current === room.rentable_space_id) return;
    seededRoomAmenities.current = room.rentable_space_id;
    const defaults = savedAdvertisementTerms(room, advertSelection.property?.facility_ids, amenities);
    setForm((current) => current.amenities.length ? current : {
      ...current, amenities: defaults.amenities ?? [],
    });
  }, [propertyAdvert, advertSelection, amenities]);
  const [mapSearchAddress, setMapSearchAddress] = useState("");
  const [editingListingId, setEditingListingId] = useState<number | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [isLoadingContactRequests, setIsLoadingContactRequests] =
    useState(true);
  const [listingSearch, setListingSearch] = useState("");
  const [contactRequestError, setContactRequestError] = useState<
    string | null
  >(null);
  const [contactRequestNotice, setContactRequestNotice] = useState<
    string | null
  >(null);
  const [updatingContactRequestId, setUpdatingContactRequestId] = useState<
    number | null
  >(null);
  const [vacancyListing, setVacancyListing] = useState<Listing | null>(null);
  const [vacancyAvailabilityDate, setVacancyAvailabilityDate] = useState("");
  const [vacancyRent, setVacancyRent] = useState("");
  const [vacancyOpenImmediately, setVacancyOpenImmediately] = useState(false);
  const [isSavingVacancy, setIsSavingVacancy] = useState(false);
  const [quickTarget, setQuickTarget] = useState<QuickVacancyTarget | null>(null);
  const [quickLoadingId, setQuickLoadingId] = useState<number | null>(null);
  const [inventoryRentalRefresh, setInventoryRentalRefresh] = useState(0);
  const [quickFeedback, setQuickFeedback] = useState<{
    propertyId: number; message: string; error?: boolean; signIn?: boolean;
  } | null>(null);
  const [vacancyFormCheck, setVacancyFormCheck] = useState<VacancyFormCheck>({ kind: "ready" });
  const [vacancySignInRequired, setVacancySignInRequired] = useState(false);
  const vacancyRequest = useRef(false);
  const quickOpening = useRef<AbortController | null>(null);
  const vacancyDialog = useRef<HTMLDivElement>(null);
  const [editingVacancyRecord, setEditingVacancyRecord] =
    useState<Vacancy | null>(null);
  const [vacancyRefreshVersion, setVacancyRefreshVersion] = useState(0);
  const query = new URLSearchParams(locationSearch);
  const requestedId = (name: string) => {
    const id = Number(query.get(name));
    return Number.isSafeInteger(id) && id > 0 ? id : null;
  };
  const notificationVacancyId = requestedId("vacancy");
  const notificationLeadId = requestedId("lead");
  const notificationEnquiryId = requestedId("enquiry");
  const [overviewRefreshVersion, setOverviewRefreshVersion] = useState(0);
  const [overviewVacancies, setOverviewVacancies] = useState<Vacancy[]>([]);
  const [upcomingError, setUpcomingError] = useState<string | null>(null);
  const [overviewVacancySummary, setOverviewVacancySummary] =
    useState<VacancySummary | null>(null);
  const [isLoadingOverviewVacancies, setIsLoadingOverviewVacancies] =
    useState(true);
  const [overviewVacancyError, setOverviewVacancyError] = useState<
    string | null
  >(null);
  useEffect(() => {
    setQuickLoadingId(null);
    return () => {
      quickOpening.current?.abort();
      quickOpening.current = null;
    };
  }, [accessToken, inventoryPropertyId]);

  useEffect(() => {
    if (quickTarget !== null && quickTarget.propertyId !== inventoryPropertyId) {
      setVacancyListing(null);
      setQuickTarget(null);
    }
  }, [inventoryPropertyId, quickTarget]);

  useEffect(() => {
    if (vacancyListing === null) return;
    const previous = document.activeElement;
    const dialog = vacancyDialog.current;
    if (dialog === null) return;
    dialog.querySelector<HTMLElement>('input[type="date"]')?.focus();
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape" && !vacancyRequest.current) {
        event.preventDefault();
        setVacancyListing(null);
        setEditingVacancyRecord(null);
        setQuickTarget(null);
      }
      if (event.key !== "Tab" || dialog === null) return;
      const controls = Array.from(dialog.querySelectorAll<HTMLElement>(
        "button:not(:disabled), input:not(:disabled), a[href]",
      )).filter((control) => control.getClientRects().length > 0);
      const first = controls[0];
      const last = controls.at(-1);
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    }
    dialog.addEventListener("keydown", handleKey);
    return () => {
      dialog.removeEventListener("keydown", handleKey);
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, [vacancyListing]);

  useEffect(() => {
    if (vacancyFormCheck.kind === "changed") {
      vacancyDialog.current?.querySelector<HTMLAnchorElement>("a.inventory-link")?.focus();
    }
  }, [vacancyFormCheck.kind]);

  function openNotificationEnquiry(requestId: number) {
    onNavigate("/landlord?enquiry=" + requestId + "#enquiries");
  }

  function openNotificationVacancy(vacancyId: number) {
    onNavigate("/landlord/vacancies?vacancy=" + vacancyId);
  }

  function openNotificationLead(leadId: number) {
    onNavigate("/landlord?lead=" + leadId + "#leads");
  }

  async function refreshListings(): Promise<void> {
    setListings(await getMyListings(accessToken));
  }

  useEffect(() => {
    const query = form.areaName.trim();
    if (propertyAdvert || query.length < 2) {
      setAreaSuggestions([]);
      setAreaSearchError(null);
      return;
    }

    let active = true;
    const timeout = window.setTimeout(() => {
      void getAreas(query)
        .then((matches) => {
          if (active) {
            setAreaSuggestions(matches);
            setAreaSearchError(null);
          }
        })
        .catch((error: unknown) => {
          if (active) {
            setAreaSearchError(getErrorMessage(error));
          }
        });
    }, 250);

    return () => {
      active = false;
      window.clearTimeout(timeout);
    };
  }, [form.areaName, propertyAdvert]);

  useEffect(() => {
    if (showInventory) return;
    let active = true;

    async function loadDashboard(): Promise<void> {
      if (duplicating) {
        setIsLoading(false);
        return;
      }
      try {
        const myListings = await getMyListings(accessToken);
        if (active) setListings(myListings);
      } catch (error: unknown) {
        if (active) {
          setErrorMessage(getErrorMessage(error));
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    }

    void loadDashboard();
    return () => {
      active = false;
    };
  }, [accessToken, duplicating, showInventory]);

  useEffect(() => {
    if (showInventory || activeView !== "editor") return;
    let active = true;
    void getAmenities().then((items) => {
      if (active) setAmenities(items);
    }).catch((error: unknown) => {
      if (active) setErrorMessage(getErrorMessage(error));
    });
    return () => { active = false; };
  }, [activeView, showInventory]);

  useEffect(() => {
    if (showInventory || activeView !== "overview") return;
    let active = true;
    async function loadOverviewVacancies(): Promise<void> {
      setIsLoadingOverviewVacancies(true);
      setOverviewVacancyError(null);
      setUpcomingError(null);
      setOverviewVacancies([]);
      setOverviewVacancySummary(null);
      try {
        const summary = await getMyVacancySummary(accessToken);
        if (active) setOverviewVacancySummary(summary);
      } catch (error: unknown) {
        if (active) {
          setOverviewVacancyError(getErrorMessage(error));
        }
      } finally {
        if (active) {
          setIsLoadingOverviewVacancies(false);
        }
      }
    }
    void loadOverviewVacancies();
    void getMyVacancies(accessToken).then((vacancies) => {
      if (active) setOverviewVacancies(vacancies);
    }).catch((error: unknown) => {
      if (active) setUpcomingError(getErrorMessage(error));
    });
    return () => {
      active = false;
    };
  }, [accessToken, activeView, overviewRefreshVersion, showInventory]);

  useEffect(() => {
    setAccountProfile(profile);
    setProfileForm({
      fullName: profile.full_name,
      businessName: profile.business_name ?? "",
    });
  }, [profile]);

  useEffect(() => {
    if (showInventory) return;
    let active = true;

    async function loadContactRequests(): Promise<void> {
      try {
        const requests = await getReceivedContactRequests(accessToken);
        if (active) {
          setContactRequests(requests);
          setContactRequestError(null);
        }
      } catch (error: unknown) {
        if (active) {
          setContactRequestError(getErrorMessage(error));
        }
      } finally {
        if (active) {
          setIsLoadingContactRequests(false);
        }
      }
    }

    void loadContactRequests();
    return () => {
      active = false;
    };
  }, [accessToken, showInventory]);

  useEffect(() => {
    const fragment = window.location.hash;
    if (showInventory || activeView !== "listings" || isLoading || !/^#landlord-listing-\d+$/.test(fragment)) {
      return;
    }
    const listing = document.getElementById(fragment.slice(1));
    listing?.focus({ preventScroll: true });
    listing?.scrollIntoView({ block: "start" });
  }, [activeView, isLoading, showInventory]);

  useEffect(() => {
    if (activeView !== "enquiries" || isLoadingContactRequests || notificationEnquiryId === null) return;
    const target = document.getElementById("landlord-contact-request-" + notificationEnquiryId);
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: "nearest" });
  }, [activeView, isLoadingContactRequests, notificationEnquiryId]);

  async function refreshContactRequests(): Promise<void> {
    setIsLoadingContactRequests(true);
    setContactRequestError(null);
    try {
      setContactRequests(await getReceivedContactRequests(accessToken));
    } catch (error: unknown) {
      setContactRequestError(getErrorMessage(error));
    } finally {
      setIsLoadingContactRequests(false);
    }
  }

  async function handleContactRequestDecision(
    requestId: number,
    decision: "approved" | "rejected",
  ): Promise<void> {
    setContactRequestError(null);
    setContactRequestNotice(null);
    setUpdatingContactRequestId(requestId);
    try {
      const updatedRequest = await respondToContactRequest(
        accessToken,
        requestId,
        decision,
      );
      setContactRequests((requests) =>
        requests.map((request) =>
          request.request_id === updatedRequest.request_id
            ? { ...request, ...updatedRequest }
            : request,
        ),
      );
      setOverviewRefreshVersion((version) => version + 1);
      setContactRequestNotice(
        decision === "approved"
          ? "Contact request approved."
          : "Contact request rejected.",
      );
    } catch (error: unknown) {
      setContactRequestError(getErrorMessage(error));
    } finally {
      setUpdatingContactRequestId(null);
    }
  }

  function updateField(
    field: keyof ListingFormFields,
    value: string,
  ): void {
    if (duplicateSave.locked) return;
    setReviewedSuggestions(false);
    setForm((current) => ({ ...current, [field]: value }));
  }

  function updateAddress(value: string): void {
    if (duplicateSave.locked) return;
    setReviewedSuggestions(false);
    setMapSearchAddress(value);
    setForm((current) => ({
      ...current,
      address: value,
      googlePlaceId: null,
      ...(value === current.address
        ? {}
        : {
            latitude: null,
            longitude: null,
          }),
    }));
  }

  function selectAddress(result: GoogleAddressSelection): void {
    if (duplicateSave.locked) return;
    setReviewedSuggestions(false);
    setMapSearchAddress(result.displayAddress ?? result.address);
    setForm((current) => ({
      ...current,
      address: result.address,
      googlePlaceId: result.placeId,
      latitude: result.latitude,
      longitude: result.longitude,
    }));
  }

  function updateMapPoint(point: MapPoint): void {
    if (duplicateSave.locked) return;
    setReviewedSuggestions(false);
    setForm((current) => ({
      ...current,
      googlePlaceId: null,
      latitude: point.latitude,
      longitude: point.longitude,
    }));
  }

  const startEditing = useCallback((listing: Listing): void => {
    setMapSearchAddress(listing.address);
    setEditingListingId(listing.listing_id);
    setActiveView("editor");
    setForm({
      areaName:
        listing.area_name ??
        areas.find((area) => area.area_id === listing.area_id)?.name ??
        "",
      title: listing.title,
      description: listing.description,
      roomType: isRoomType(listing.room_type) ? listing.room_type : "",
      monthlyRent: String(listing.monthly_rent),
      depositAmount: String(listing.deposit_amount),
      address: listing.address,
      googlePlaceId: listing.google_place_id ?? null,
      latitude: listing.latitude ?? null,
      longitude: listing.longitude ?? null,
      dateAvailable: listing.date_available,
      amenities: [...listing.amenities],
    });
    setErrorMessage(null);
    setNotice(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [areas]);

  useEffect(() => {
    if (draftToEditId === undefined || isLoading || draftOpened.current) return;
    draftOpened.current = true;
    const listing = listings.find((item) => item.listing_id === draftToEditId);
    if (listing?.status === "draft") startEditing(listing);
    else if (listing !== undefined) onNavigate(listingManagementPath(listing.listing_id));
    else setErrorMessage("This draft is unavailable to your account.");
  }, [draftToEditId, isLoading, listings, onNavigate, startEditing]);

  function cancelEditing(): void {
    if (advertiseRoomId !== undefined) {
      onNavigate(advertBackPath);
      return;
    }
    if (draftToEditId !== undefined) {
      onNavigate(listingManagementPath(draftToEditId));
      return;
    }
    setMapSearchAddress("");
    setEditingListingId(null);
    setForm(emptyForm);
    setActiveView("listings");
    setErrorMessage(null);
    setNotice(null);
  }

  function listingInput(areaId: number, roomType: ListingCreateRequest["room_type"]): ListingCreateRequest {
    const map = inheritedLocation?.map;
    return {
      area_id: areaId,
      title: form.title,
      description: form.description,
      room_type: roomType,
      monthly_rent: form.monthlyRent,
      deposit_amount: form.depositAmount,
      address: inheritedLocation?.address ?? form.address,
      google_place_id: propertyAdvert ? (map && "placeId" in map ? map.placeId : null) : form.googlePlaceId,
      latitude: propertyAdvert ? (map && "latitude" in map ? map.latitude : null) : form.googlePlaceId === null ? form.latitude : null,
      longitude: propertyAdvert ? (map && "longitude" in map ? map.longitude : null) : form.googlePlaceId === null ? form.longitude : null,
      date_available: form.dateAvailable,
      amenities: form.amenities,
    };
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (listingSaveInFlight.current || (advertiseRoomId !== undefined && !advertSelection?.ready)
      || (propertyAdvert && (!reviewedSuggestions || localityNeedsReview))) return;
    if (!propertyAdvert && form.areaName.trim() === "") {
      setErrorMessage("Enter the area or suburb for this room.");
      return;
    }
    if (!propertyAdvert && form.address.trim() === "") {
      setErrorMessage("Enter or select the room address.");
      return;
    }
    if (!isRoomType(form.roomType)) {
      setErrorMessage("Choose a valid room type.");
      return;
    }

    if (duplicating) {
      if (!sourceReviewed || duplicateSave.locked || !advertSelection?.ready || advertSelection.room.property_id === null) return;
      if (!inheritedLocation) return;
      if (!form.title.trim() || !form.description.trim() || !form.dateAvailable) {
        setErrorMessage("Enter a title, description and advertised availability date.");
        return;
      }
      setErrorMessage(null);
      duplicateSave.submit(listingInput(inheritedLocation.area_id, form.roomType), advertSelection.room.property_id);
      return;
    }

    listingSaveInFlight.current = true;
    setAdvertSignInRequired(false);
    setIsSaving(true);
    setErrorMessage(null);
    setNotice(null);

    try {
      const area = propertyArea ?? await resolveArea(accessToken, form.areaName.trim());
      setAreas((current) =>
        current.some((existing) => existing.area_id === area.area_id)
          ? current
          : [...current, area],
      );
      const payload = listingInput(area.area_id, form.roomType);

      if (editingListingId === null) {
        const listing = await createListing(accessToken, payload, advertiseRoomId, undefined, advertSelection?.room.row_version);
        if (advertiseRoomId !== undefined) {
          onNavigate(listingManagementPath(listing.listing_id));
          return;
        }
        setNotice("Your room was saved as a draft.");
      } else {
        await updateListing(accessToken, editingListingId, payload);
        if (draftToEditId !== undefined) {
          onNavigate(listingManagementPath(editingListingId));
          return;
        }
        setNotice("Your changes were saved as a draft.");
      }
      setEditingListingId(null);
      setForm(emptyForm);
      setMapSearchAddress("");
      await refreshListings();
      setActiveView("listings");
    } catch (error: unknown) {
      setErrorMessage(advertiseRoomId === undefined ? getErrorMessage(error) : registrationError(error, false));
      if (advertiseRoomId !== undefined && error instanceof ApiError) {
        if (error.statusCode === 401) setAdvertSignInRequired(true);
        if ([409, 412].includes(error.statusCode)) advertRoomQuery.retry();
      }
    } finally {
      listingSaveInFlight.current = false;
      setIsSaving(false);
    }
  }

  function startMarkVacant(listing: Listing): void {
    setQuickTarget(null);
    setVacancyFormCheck({ kind: "ready" });
    setVacancySignInRequired(false);
    setEditingVacancyRecord(null);
    setVacancyListing(listing);
    setVacancyAvailabilityDate(listing.date_available);
    setVacancyRent(String(listing.monthly_rent));
    setVacancyOpenImmediately(false);
    setErrorMessage(null);
    setNotice(null);
  }

  async function getQuickRoom(roomId: number, propertyId: number, signal?: AbortSignal) {
    const [{ data: room }, { data: property }] = await Promise.all([
      getMyInventoryRoom(accessToken, roomId, signal),
      getMyProperty(accessToken, propertyId, signal),
    ]);
    return {
      room,
      property,
      eligible: room.property_id === propertyId && canCreateQuickVacancy(room, property.archived_at === null),
    };
  }

  async function startQuickVacancy(room: InventoryRoomRead): Promise<void> {
    const { property_id: propertyId, listing_id: listingId, rentable_space_id: roomId } = room;
    if (propertyId === null || listingId === null || inventoryPropertyId !== propertyId
      || quickOpening.current !== null || vacancyRequest.current || vacancyListing !== null) return;
    const controller = new AbortController();
    quickOpening.current = controller;
    setQuickLoadingId(roomId);
    setQuickFeedback(null);
    try {
      const [latest, ownedListings] = await Promise.all([
        getQuickRoom(roomId, propertyId, controller.signal),
        getMyListings(accessToken, controller.signal),
      ]);
      if (controller.signal.aborted) return;
      const listing = ownedListings.find((item) => item.listing_id === listingId && item.status === "active");
      if (!latest.eligible || latest.room.listing_id !== listingId || listing === undefined) {
        setQuickFeedback({ propertyId, message: "This room changed. Review its latest rental state.", error: true });
        setInventoryRentalRefresh((version) => version + 1);
        return;
      }
      const { property } = latest;
      const area = property.area_id === listing.area_id && listing.area_name
        ? { area_id: listing.area_id, name: listing.area_name }
        : property.area_id === null ? undefined : await getAreas(undefined, controller.signal)
          .then((choices) => choices.find((candidate) => candidate.area_id === property.area_id))
          .catch(() => undefined);
      if (controller.signal.aborted) return;
      startMarkVacant(listing);
      setVacancyRent(latest.room.advertisement_defaults?.monthly_rent || String(listing.monthly_rent));
      const today = latest.room.rental_state.as_of_date;
      setQuickTarget({ roomId, propertyId, listingId, today, property, area });
      if (listing.date_available < today) setVacancyAvailabilityDate(today);
    } catch (error: unknown) {
      if (!controller.signal.aborted) {
        setQuickFeedback({
          propertyId, message: vacancyError(error), error: true, signIn: error instanceof ApiError && error.statusCode === 401,
        });
      }
    } finally {
      if (quickOpening.current === controller) {
        quickOpening.current = null;
        setQuickLoadingId(null);
      }
    }
  }

  function startEditingVacancy(vacancy: Vacancy): void {
    const listing = listings.find(
      (item) => item.listing_id === vacancy.listing_id,
    );
    if (listing === undefined) {
      setErrorMessage("The room for this vacancy could not be loaded.");
      return;
    }
    setQuickTarget(null);
    setVacancyFormCheck({ kind: "ready" });
    setVacancySignInRequired(false);
    setEditingVacancyRecord(vacancy);
    setVacancyListing(listing);
    setVacancyAvailabilityDate(vacancy.availability_date);
    setVacancyRent(String(vacancy.monthly_rent));
    setVacancyOpenImmediately(false);
    setErrorMessage(null);
    setNotice(null);
  }

  function closeMarkVacant(): void {
    if (vacancyRequest.current) return;
    setVacancyListing(null);
    setEditingVacancyRecord(null);
    setQuickTarget(null);
  }

  function refreshRentalViews() {
    setInventoryRentalRefresh((version) => version + 1);
    setVacancyRefreshVersion((version) => version + 1);
    setOverviewRefreshVersion((version) => version + 1);
  }

  async function checkVacancyAfterFailure(message: string): Promise<void> {
    if (vacancyListing === null) return;
    setVacancyFormCheck({ kind: "refresh" });
    try {
      let check: VacancyFormCheck;
      if (quickTarget !== null) {
        const latest = await getQuickRoom(quickTarget.roomId, quickTarget.propertyId);
        const vacancyId = latest.room.rental_state?.active_vacancy?.vacancy_id;
        const unchanged = latest.eligible && latest.room.listing_id === quickTarget.listingId;
        check = { kind: unchanged ? "ready" : "changed", vacancyId };
      } else {
        const records = await getListingVacancyHistory(accessToken, vacancyListing.listing_id);
        const active = records.find((record) => ["upcoming", "open", "paused"].includes(record.status));
        const canRetry = editingVacancyRecord === null
          ? active === undefined : active?.vacancy_id === editingVacancyRecord.vacancy_id;
        check = { kind: canRetry ? "ready" : "changed", vacancyId: active?.vacancy_id };
      }
      setVacancyFormCheck(check);
      const recovery = check.kind === "changed" && check.vacancyId !== undefined
        ? " An active vacancy exists for this room. Open it to continue."
        : " Review the current state before continuing.";
      setErrorMessage(message + " The latest vacancy state has been checked." + recovery);
      refreshRentalViews();
    } catch (error: unknown) {
      if (error instanceof ApiError && error.statusCode === 401) setVacancySignInRequired(true);
      setErrorMessage(message + " Refresh vacancy state before trying again.");
    }
  }

  async function refreshVacancyForm(): Promise<void> {
    if (vacancyRequest.current) return;
    vacancyRequest.current = true;
    setIsSavingVacancy(true);
    try {
      await checkVacancyAfterFailure("The previous submission needs review.");
    } finally {
      vacancyRequest.current = false;
      setIsSavingVacancy(false);
    }
  }

  async function handleVacancySubmit(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault();
    if (vacancyListing === null || vacancyRequest.current || vacancyFormCheck.kind !== "ready") return;
    if (vacancyAvailabilityDate.trim() === "") {
      setErrorMessage("Enter the expected vacancy availability date.");
      return;
    }
    const rent = Number(vacancyRent);
    if (!Number.isFinite(rent) || rent <= 0) {
      setErrorMessage("Enter a valid monthly rent greater than zero.");
      return;
    }

    vacancyRequest.current = true;
    setIsSavingVacancy(true);
    setVacancySignInRequired(false);
    setErrorMessage(null);
    setNotice(null);
    let created = false;
    try {
      if (quickTarget !== null) {
        const latest = await getQuickRoom(quickTarget.roomId, quickTarget.propertyId);
        if (!latest.eligible || latest.room.listing_id !== quickTarget.listingId) {
          setVacancyFormCheck({ kind: "changed", vacancyId: latest.room.rental_state?.active_vacancy?.vacancy_id });
          setErrorMessage("This room changed. Review the latest rental state before continuing.");
          refreshRentalViews();
          return;
        }
      }
      let successMessage: string;
      if (editingVacancyRecord !== null) {
        await updateMyVacancy(accessToken, editingVacancyRecord.vacancy_id, {
          availability_date: vacancyAvailabilityDate,
          monthly_rent: rent,
        });
        successMessage = "Vacancy details updated.";
      } else {
        const vacancy = await createVacancy(
          accessToken,
          vacancyListing.listing_id,
          {
            availability_date: vacancyAvailabilityDate,
            monthly_rent: rent,
          },
        );
        created = true;
        let finalVacancy: Vacancy = vacancy;
        if (quickTarget === null && vacancyOpenImmediately) {
          finalVacancy = await openVacancy(accessToken, vacancy.vacancy_id);
        }
        successMessage =
          finalVacancy.status === "open"
            ? "The vacancy is open."
            : "The vacancy was created as Upcoming.";
      }
      setVacancyListing(null);
      setEditingVacancyRecord(null);
      setQuickTarget(null);
      refreshRentalViews();
      if (quickTarget !== null) setQuickFeedback({ propertyId: quickTarget.propertyId, message: successMessage });
      else {
        setNotice(successMessage);
        void refreshListings().catch(() => setErrorMessage("Vacancy saved. Refresh Rooms to see the latest listing details."));
      }
    } catch (error: unknown) {
      if (error instanceof ApiError && error.statusCode === 401) setVacancySignInRequired(true);
      const message = created ? "The vacancy was created. Its latest status needs review." : vacancyError(error);
      await checkVacancyAfterFailure(message);
    } finally {
      vacancyRequest.current = false;
      setIsSavingVacancy(false);
    }
  }

  async function handleListingAction(
    listingId: number,
    action: (token: string, id: number) => Promise<Listing>,
    successMessage: string,
  ): Promise<void> {
    if (listingActionInFlight.current) return;
    listingActionInFlight.current = true;
    setListingActionId(listingId);
    setErrorMessage(null);
    setNotice(null);
    try {
      await action(accessToken, listingId);
      setNotice(successMessage);
      await refreshListings();
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      listingActionInFlight.current = false;
      setListingActionId(null);
    }
  }

  async function refreshAfterVacancyChange(): Promise<void> {
    setOverviewRefreshVersion((version) => version + 1);
    await Promise.all([refreshListings(), refreshContactRequests()]);
  }

  async function handlePhotoSelected(
    listingId: number,
    event: ChangeEvent<HTMLInputElement>,
  ): Promise<void> {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (file === undefined) {
      return;
    }

    setErrorMessage(null);
    setNotice(null);
    try {
      await uploadListingPhoto(accessToken, listingId, file);
      setNotice("The photo was uploaded.");
      await refreshListings();
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      input.value = "";
    }
  }

  async function handleAvailabilityChange(
    listing: Listing,
    availabilityStatus: ListingAvailability,
  ): Promise<void> {
    if (
      availabilityStatus !== "available" &&
      !window.confirm(
        `Mark “${listing.title}” as ${availabilityStatus}? It will be hidden from public search.`,
      )
    ) {
      return;
    }

    await handleListingAction(
      listing.listing_id,
      (token, listingId) =>
        updateListingAvailability(token, listingId, availabilityStatus),
      availabilityStatus === "available"
        ? "The room is marked as available."
        : `The room is marked as ${availabilityStatus}.`,
    );
  }

  async function handleProfileSubmit(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault();
    setProfileError(null);
    setProfileNotice(null);
    setIsSavingProfile(true);
    try {
      const updatedProfile = await updateMyProfile(accessToken, {
        full_name: profileForm.fullName.trim(),
        business_name:
          profileForm.businessName.trim() === ""
            ? null
            : profileForm.businessName.trim(),
      });
      onProfileUpdated(updatedProfile);
      setAccountProfile(updatedProfile);
      setProfileForm({
        fullName: updatedProfile.full_name,
        businessName: updatedProfile.business_name ?? "",
      });
      setProfileNotice("Your profile details were updated.");
    } catch (error: unknown) {
      setProfileError(getErrorMessage(error));
    } finally {
      setIsSavingProfile(false);
    }
  }

  const areaNames = new Map(areas.map((area) => [area.area_id, area.name]));
  const pendingRequestCount = contactRequests.filter(
    (request) => request.status === "pending",
  ).length;
  const upcomingVacancies = overviewVacancies
    .filter((vacancy) => vacancy.status === "upcoming")
    .sort((first, second) =>
      first.availability_date.localeCompare(second.availability_date),
    )
    .slice(0, 3);
  const draftCount = listings.filter((item) => item.status === "draft").length;
  const moderationCount = listings.filter((item) => item.status === "pending" || item.status === "rejected" || item.status === "removed").length;

  const normalizedListingSearch = listingSearch.trim().toLocaleLowerCase();
  const listingStatusFilter = query.get("status") ?? "";
  const filteredListings = listings.filter((listing) => {
    if (listingStatusFilter === "draft" && listing.status !== "draft") return false;
    if (listingStatusFilter === "moderation" && !["pending", "rejected", "removed"].includes(listing.status)) return false;
    if (normalizedListingSearch === "") {
      return true;
    }

    return [
      listing.title,
      listing.address,
      listing.area_name ?? areaNames.get(listing.area_id) ?? "",
      listing.room_type.replaceAll("_", " "),
      getStatusLabel(listing.status),
      listing.availability_status ?? "available",
    ].some((value) =>
      value.toLocaleLowerCase().includes(normalizedListingSearch),
    );
  });
  const areaChoices = Array.from(
    new Map(
      [...areas, ...areaSuggestions].map((area) => [
        area.name.toLocaleLowerCase(),
        area,
      ]),
    ).values(),
  );
  const workspaceTitles: Record<
    Exclude<DashboardView, "overview">,
    string
  > = {
    listings: "Advertisements",
    vacancies: "Vacancies",
    enquiries: "Enquiries",
    leads: "Leads & Rentals",
    matches: "Matches",
    more: "More",
    future: "Future Tenant Interest",
    performance: "Performance",
    account: "Account & Settings",
    editor: duplicating ? "Duplicate Advertisement Details" : advertiseRoomId !== undefined ? "Create advertisement" : editingListingId === null ? "Add a room" : "Edit a room",
  };
  const workspaceDescriptions: Record<DashboardView, string> = {
    overview: "See what needs attention across your properties.",
    listings: "Prepare and manage advertisements for your registered rooms.",
    vacancies:
      "Manage room availability, expected availability dates and vacancy lifecycle.",
    enquiries: "Review initial tenant requests linked to specific vacancies.",
    leads:
      "Track tenants from enquiry through contact, viewing, offer and final rental outcome.",
    matches: "Review anonymous Ready-to-Move matches for open vacancies.",
    more: "Manage your account and find additional workspace tools.",
    future:
      "Review tenants registered for accommodation that may become available later.",
    performance:
      "Review recorded vacancy, enquiry, viewing and rental outcomes.",
    account: "Update your profile and manage the platform notifications you receive.",
    editor:
      duplicating ? "Review suggested details and prepare a draft for a different room." : advertiseRoomId !== undefined
        ? "Create a draft advertisement for the selected room."
        : editingListingId === null
        ? "Add information for a new room."
        : "Update the information for this room.",
  };
  return (
    <main className="page-shell landlord-page" data-view={showInventory || duplicating ? "properties" : activeView}>
      {vacancyListing !== null && (
        <div
          aria-labelledby="vacancy-dialog-heading"
          aria-modal="true"
          className="vacancy-modal-backdrop"
          role="dialog"
          ref={vacancyDialog}
        >
          <section className="vacancy-modal">
            <div className="vacancy-modal-heading">
              <div>
                <p className="landlord-section-eyebrow">
                  {editingVacancyRecord === null
                    ? "NEW VACANCY"
                    : "VACANCY MANAGEMENT"}
                </p>
                <h2 id="vacancy-dialog-heading">
                  {editingVacancyRecord === null
                    ? quickTarget === null ? "Mark room vacant" : "Create upcoming vacancy"
                    : "Edit vacancy"}
                </h2>
              </div>
              <button
                aria-label={
                  editingVacancyRecord === null
                    ? "Close Mark Vacant"
                    : "Close Edit Vacancy"
                }
                className="vacancy-modal-close"
                disabled={isSavingVacancy}
                onClick={closeMarkVacant}
                type="button"
              >
                ×
              </button>
            </div>
            <dl className="vacancy-room-review">
              <div>
                <dt>Room</dt>
                <dd>{vacancyListing.title}</dd>
              </div>
              <div>
                <dt>Type</dt>
                <dd>{vacancyListing.room_type.replaceAll("_", " ")}</dd>
              </div>
              <div>
                <dt>Advertised locality</dt>
                <dd>{vacancyListing.area_name || "Locality unavailable"}</dd>
              </div>
              <div>
                <dt>
                  {editingVacancyRecord === null ? "Current rent" : "Vacancy rent"}
                </dt>
                <dd>
                  {formatRent(
                    editingVacancyRecord?.monthly_rent ??
                      vacancyListing.monthly_rent,
                  )}{" "}
                  / month
                </dd>
              </div>
            </dl>
            {quickTarget && <PropertyAdvertisementLocation property={quickTarget.property} area={quickTarget.area} onNavigate={onNavigate} />}
            {errorMessage !== null && (
              <p className="message message-error" role="alert">
                {errorMessage}
              </p>
            )}
            {quickTarget !== null && vacancyFormCheck.kind !== "changed"
              && <p>Record when this room will be available. Existing occupancies are preserved.</p>}
            {vacancySignInRequired && (
              <button type="button" className="secondary-button" onClick={onInventoryReauthenticate ?? onSignOut}>Sign in again</button>
            )}
            {vacancyFormCheck.kind === "refresh" && (
              <button type="button" className="secondary-button" disabled={isSavingVacancy} onClick={() => void refreshVacancyForm()}>
                Refresh vacancy state
              </button>
            )}
            {vacancyFormCheck.kind === "changed" && (
              <AppLink className="inventory-link" onNavigate={onNavigate}
                href={quickTarget !== null && vacancyFormCheck.vacancyId !== undefined
                  ? focusedVacancyPath(vacancyFormCheck.vacancyId, quickTarget.propertyId) : "/landlord/vacancies"}>
                Review vacancies
              </AppLink>
            )}
            <form className="vacancy-form" hidden={vacancyFormCheck.kind === "changed"} onSubmit={handleVacancySubmit}>
              <label>
                Expected availability date
                <input
                  min={quickTarget?.today ?? new Date().toISOString().slice(0, 10)}
                  onChange={(event) =>
                    setVacancyAvailabilityDate(event.target.value)
                  }
                  required
                  type="date"
                  value={vacancyAvailabilityDate}
                />
              </label>
              <label>
                Vacancy rent per month
                <span className="vacancy-rent-input">
                  <span>R</span>
                  <input
                    min="0.01"
                    onChange={(event) => setVacancyRent(event.target.value)}
                    required
                    step="0.01"
                    type="number"
                    value={vacancyRent}
                  />
                </span>
              </label>
              {editingVacancyRecord === null && quickTarget === null && (
                <fieldset className="vacancy-opening-choice">
                  <legend>When should this vacancy open?</legend>
                  <label>
                    <input
                      checked={!vacancyOpenImmediately}
                      name="vacancy-opening"
                      onChange={() => setVacancyOpenImmediately(false)}
                      type="radio"
                    />
                    <span>
                      <strong>Upcoming</strong>
                      <small>Keep it inactive until I explicitly open it.</small>
                    </span>
                  </label>
                  <label>
                    <input
                      checked={vacancyOpenImmediately}
                      name="vacancy-opening"
                      onChange={() => setVacancyOpenImmediately(true)}
                      type="radio"
                    />
                    <span>
                      <strong>Open immediately</strong>
                      <small>Make this vacancy Open after creation.</small>
                    </span>
                  </label>
                </fieldset>
              )}
              <div className="vacancy-modal-actions">
                <button
                  className="secondary-button"
                  disabled={isSavingVacancy}
                  onClick={closeMarkVacant}
                  type="button"
                >
                  Cancel
                </button>
                <button
                  className="primary-button"
                  disabled={isSavingVacancy || vacancyFormCheck.kind !== "ready"}
                  type="submit"
                >
                  {isSavingVacancy
                    ? vacancyFormCheck.kind === "refresh" ? "Checking vacancy state..."
                      : editingVacancyRecord === null ? "Creating vacancy..." : "Saving changes..."
                    : editingVacancyRecord === null
                      ? "Confirm vacancy"
                      : "Save vacancy changes"}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
      <section className="landlord-dashboard">
        {inventoryView !== undefined ? (
          <LandlordInventoryPage
            accessToken={accessToken}
            onNavigate={onNavigate}
            onSignOut={onInventoryReauthenticate ?? onSignOut}
            onCreateVacancy={(room) => void startQuickVacancy(room)}
            vacancyLoadingId={quickLoadingId}
            rentalRefresh={inventoryRentalRefresh}
            onInventoryChanged={() => setOverviewRefreshVersion((version) => version + 1)}
            onBulkVacanciesSaved={() => {
              setInventoryRentalRefresh((version) => version + 1);
              setOverviewRefreshVersion((version) => version + 1);
              setVacancyRefreshVersion((version) => version + 1);
            }}
            vacancyFeedback={quickFeedback?.propertyId === inventoryPropertyId ? quickFeedback : null}
            advancedRooms={query.get("view") === "rooms"}
            view={inventoryView}
          />
        ) : <>
        <WorkspaceHeader
          title={activeView === "overview" ? "Good day, " + accountProfile.full_name.trim().split(/\s+/)[0] : workspaceTitles[activeView]}
          description={workspaceDescriptions[activeView]}
          action={activeView === "overview"
            ? <AppLink className="primary-button" href={PROPERTIES_PATH} onNavigate={onNavigate}>Manage properties</AppLink>
            : activeView === "listings" ? <AppLink className="primary-button landlord-add-listing"
                href={chooseAdvertisementRoomPath()} onNavigate={onNavigate}>
                Prepare advertisement
              </AppLink> : undefined}
        />
        {activeView === "overview" && (
          <div className="workspace-overview">
            <div className="workspace-overview-stats">
              <ManagedSpaceUsage
                accessToken={accessToken}
                onNavigate={onNavigate}
                onSignOut={onInventoryReauthenticate ?? onSignOut}
                refreshVersion={overviewRefreshVersion}
                compact
              />
              <section className="workspace-card" aria-labelledby="workspace-open-vacancies">
                <h2 id="workspace-open-vacancies">Open vacancies</h2>
                {isLoadingOverviewVacancies ? <p role="status">Loading vacancies...</p>
                  : overviewVacancyError !== null ? <p role="alert">{overviewVacancyError}</p>
                  : overviewVacancySummary !== null && <p className="workspace-metric">{overviewVacancySummary.open}</p>}
              </section>
              <section className="workspace-card" aria-labelledby="workspace-pending-enquiries">
                <h2 id="workspace-pending-enquiries">Pending enquiries</h2>
                {isLoadingContactRequests ? <p role="status">Loading enquiries...</p>
                  : contactRequestError !== null ? <p role="alert">{contactRequestError}</p>
                  : <p className="workspace-metric">{pendingRequestCount}</p>}
              </section>
            </div>
            <section className="workspace-card" aria-labelledby="workspace-queue-title">
              <div className="inventory-section-heading">
                <h2 id="workspace-queue-title">Needs attention</h2>
                <button className="secondary-button" type="button" onClick={() => {
                  setOverviewRefreshVersion((version) => version + 1);
                  void refreshContactRequests();
                  void refreshListings().catch((error: unknown) => setErrorMessage(getErrorMessage(error)));
                }}>Refresh workspace</button>
              </div>
              {upcomingError !== null && <p role="alert">Upcoming vacancies could not be checked. {upcomingError}</p>}
              <ul className="workspace-queue">
                {!isLoadingContactRequests && contactRequestError === null && pendingRequestCount > 0 && (
                  <li><AppLink href="/landlord#enquiries" onNavigate={onNavigate}>Review pending enquiries <span>{pendingRequestCount}</span></AppLink></li>
                )}
                {draftCount > 0 && (
                  <li><AppLink href="/landlord/rooms?status=draft" onNavigate={onNavigate}>Continue advertisement drafts <span>{draftCount}</span></AppLink></li>
                )}
                {moderationCount > 0 && (
                  <li><AppLink href="/landlord/rooms?status=moderation" onNavigate={onNavigate}>Review advertisement moderation <span>{moderationCount}</span></AppLink></li>
                )}
                {upcomingVacancies.length > 0 && (
                  <li><AppLink href="/landlord/vacancies" onNavigate={onNavigate}>Review upcoming vacancy <span>{formatListingDate(upcomingVacancies[0].availability_date)}</span></AppLink></li>
                )}
                <li><AppLink href="/landlord/properties/review" onNavigate={onNavigate}>Review inventory reconciliation <span aria-hidden="true">&rarr;</span></AppLink></li>
              </ul>
            </section>
          </div>
        )}
        {activeView === "more" && <MoreDestinations onNavigate={onNavigate} />}
        {activeView === "listings" && (
          <div className="inventory-actions">
            <label className="workspace-filter">Search advertisements
              <input type="search" value={listingSearch} onChange={(event) => setListingSearch(event.target.value)} />
            </label>
            {listingStatusFilter && <button type="button" className="secondary-button"
              onClick={() => onNavigate("/landlord/rooms")}>Show all advertisements</button>}
          </div>
        )}

        {errorMessage !== null && (
          <p className="message message-error" role="alert">
            {errorMessage}
          </p>
        )}
        {advertSignInRequired && (
          <button className="secondary-button" type="button" onClick={onInventoryReauthenticate ?? onSignOut}>
            Sign in again
          </button>
        )}
        {notice !== null && (
          <p className="message message-success" role="status">
            {notice}
          </p>
        )}

        {activeView === "overview" && !isLoading && (
          <RentalInterestNotificationsPanel
            accessToken={accessToken}
            audience="landlord"
            onNavigate={onNavigate}
            onOpenEnquiry={openNotificationEnquiry}
            onOpenLead={openNotificationLead}
            onOpenVacancy={openNotificationVacancy}
            vacancyActionLabel="Review tenant match"
          />
        )}

        {activeView === "future" && !isLoading && (
          <LandlordRentalInterestsPanel
            key={accessToken}
            accessToken={accessToken}
            listings={listings}
            onNavigate={onNavigate}
          />
        )}

        {activeView === "performance" && (
          <LandlordPerformanceAnalyticsPanel
            accessToken={accessToken}
            listings={listings}
          />
        )}

        {activeView === "account" && <section aria-labelledby="landlord-account-heading" className="landlord-panel landlord-account-panel">
          <p className="landlord-section-eyebrow">YOUR PROFILE</p>
          <h2 id="landlord-account-heading">Profile details</h2>
          <p className="landlord-panel-subtitle">
            Update your name and business name. Email changes are not available
            here.
          </p>
          {profileError !== null && (
            <p className="message message-error" role="alert">
              {profileError}
            </p>
          )}
          {profileNotice !== null && (
            <p className="message message-success" role="status">
              {profileNotice}
            </p>
          )}
          <form
            className="landlord-profile-form"
            onSubmit={(event) => void handleProfileSubmit(event)}
          >
            <label>
              Full name
              <input
                autoComplete="name"
                maxLength={150}
                onChange={(event) =>
                  setProfileForm((current) => ({
                    ...current,
                    fullName: event.currentTarget.value,
                  }))
                }
                required
                value={profileForm.fullName}
              />
            </label>
            <label>
              Business name <span className="landlord-form-hint">Optional</span>
              <input
                maxLength={150}
                onChange={(event) =>
                  setProfileForm((current) => ({
                    ...current,
                    businessName: event.currentTarget.value,
                  }))
                }
                value={profileForm.businessName}
              />
            </label>
            <button
              className="primary-button landlord-form-submit"
              disabled={isSavingProfile}
              type="submit"
            >
              {isSavingProfile ? "Saving profile..." : "Save profile"}
            </button>
          </form>
          <dl className="landlord-account-details">
            <div>
              <dt>Email address</dt>
              <dd>{accountProfile.email}</dd>
            </div>
            <div>
              <dt>Member since</dt>
              <dd>{formatListingDate(accountProfile.created_at)}</dd>
            </div>
          </dl>
          <NotificationPreferencesPanel
            accessToken={accessToken}
            onNavigate={onNavigate}
            audience="landlord"
          />
          <AppLink
            className="landlord-account-messages-link"
            href="/conversations?view=settings"
            onNavigate={onNavigate}
          >
            WhatsApp relay settings
          </AppLink>
        </section>}

        {activeView === "leads" && (
          <LandlordLeadsPanel
            accessToken={accessToken}
            contactRequests={contactRequests}
            focusLeadId={notificationLeadId}
            listings={listings}
            onNavigate={onNavigate}
          />
        )}

        {activeView === "vacancies" && focusedVacancy !== undefined && (
          <div className="inventory-actions">
            <AppLink className="inventory-link" href={propertyPath(focusedVacancy.propertyId)} onNavigate={onNavigate}>
              Back to property
            </AppLink>
            <AppLink className="inventory-link" href="/landlord/vacancies" onNavigate={onNavigate}>View all vacancies</AppLink>
          </div>
        )}
        {(activeView === "vacancies" || activeView === "matches") && (
          <LandlordVacancyManagementPanel
            accessToken={accessToken}
            contactRequests={contactRequests}
            contactRequestError={contactRequestError}
            isLoadingContactRequests={isLoadingContactRequests}
            isLoadingListings={isLoading}
            listings={listings}
            onMarkVacant={startMarkVacant}
            onEditVacancy={startEditingVacancy}
            focusVacancyId={notificationVacancyId ?? focusedVacancy?.vacancyId}
            focusedOnly={focusedVacancy !== undefined}
            matchesOnly={activeView === "matches"}
            openFocusedMatches={notificationVacancyId !== null}
            onViewRegisteredInterest={() => onNavigate("/landlord#future")}
            onVacancyChanged={refreshAfterVacancyChange}
            refreshVersion={vacancyRefreshVersion}
          />
        )}

        <div
          className="landlord-dashboard-grid"
          hidden={
            activeView === "overview" ||
            activeView === "leads" ||
            activeView === "vacancies" || activeView === "matches" || activeView === "more"
          }
        >
          <aside className="landlord-inquiries-column" hidden={activeView !== "overview" && activeView !== "enquiries"}>
          <section
            className="landlord-panel landlord-inquiries-panel"
            aria-labelledby="contact-requests-heading"
          >
          <div className="landlord-listings-heading">
            <div>
              <h2 id="contact-requests-heading">Tenant requests</h2>
            </div>
            <button
              aria-label="Refresh enquiries"
              className="landlord-icon-button"
              disabled={isLoadingContactRequests}
              onClick={() => void refreshContactRequests()}
              type="button"
            >
              ↻
            </button>
          </div>
          <AppLink
            className="landlord-inquiry-messages-link"
            href="/conversations"
            onNavigate={onNavigate}
          >
            Open messages <span aria-hidden="true">→</span>
          </AppLink>
          {contactRequestError !== null && (
            <p className="message message-error" role="alert">
              {contactRequestError}
            </p>
          )}
          {contactRequestNotice !== null && (
            <p className="message message-success" role="status">
              {contactRequestNotice}
            </p>
          )}
          {isLoadingContactRequests && (
            <p role="status">Loading contact requests...</p>
          )}
          {!isLoadingContactRequests &&
            contactRequestError === null &&
            contactRequests.length === 0 && (
              <p className="landlord-empty-state">
                You have not received any contact requests.
              </p>
            )}
          {!isLoadingContactRequests &&
            contactRequests.length > 0 && (
              <ul className="landlord-list">
                {contactRequests.map((contactRequest) => (
                  <li
                    className="landlord-contact-request"
                    id={`landlord-contact-request-${contactRequest.request_id}`}
                      tabIndex={-1}
                    key={contactRequest.request_id}
                  >
                    <div className="landlord-listing-header">
                      <div>
                        <h3>{contactRequest.tenant_name ?? "Tenant enquiry"}</h3>
                        <p>
                          {contactRequest.listing_title ??
                            listings.find(
                              (listing) =>
                                listing.listing_id === contactRequest.listing_id,
                            )?.title ??
                            `Room #${contactRequest.listing_id}`}
                        </p>
                        {contactRequest.listing_address && (
                          <p>{contactRequest.listing_address}</p>
                        )}
                        <p>
                          Requested{" "}
                          {formatRequestDate(contactRequest.requested_at)}
                        </p>
                      </div>
                      <span
                        className={`listing-status status-${contactRequest.status}`}
                      >
                        {contactRequest.status}
                      </span>
                    </div>
                    {contactRequest.status === "pending" && (
                      <div className="landlord-listing-actions">
                        <button
                          className="secondary-button"
                          disabled={updatingContactRequestId !== null}
                          onClick={() =>
                            void handleContactRequestDecision(
                              contactRequest.request_id,
                              "approved",
                            )
                          }
                          type="button"
                        >
                          {updatingContactRequestId ===
                          contactRequest.request_id
                            ? "Updating..."
                            : "Approve"}
                        </button>
                        <button
                          className="secondary-button danger-button"
                          disabled={updatingContactRequestId !== null}
                          onClick={() =>
                            void handleContactRequestDecision(
                              contactRequest.request_id,
                              "rejected",
                            )
                          }
                          type="button"
                        >
                          Reject
                        </button>
                      </div>
                    )}
                    {contactRequest.conversation_id !== null &&
                      contactRequest.conversation_id !== undefined && (
                        <AppLink
                          className="landlord-request-conversation-link"
                          href={`/conversations?conversation_id=${contactRequest.conversation_id}`}
                          onNavigate={onNavigate}
                        >
                          Open conversation
                        </AppLink>
                      )}
                  </li>
                ))}
              </ul>
            )}
        </section>
          </aside>

          <div className="landlord-primary-column" hidden={activeView === "enquiries" || activeView === "future"}>
        {activeView === "editor" && advertiseRoomId !== undefined && !advertSelection?.ready && (
          <section className="landlord-panel" aria-label="Selected room">
            {duplicating && linkedAdvert != null ? (
              <>
                <p>This room already has an advertisement.</p>
                <AppLink className="inventory-link" href={listingManagementPath(linkedAdvert)} onNavigate={onNavigate}>Open existing advertisement</AppLink>
              </>
            ) : advertRoomQuery.result.status === "loading" || linkedAdvert != null ? (
              <p role="status">{linkedAdvert != null ? "Opening the linked listing?" : "Checking the selected room?"}</p>
            ) : (
              <>
                <p role="alert">{advertError === null ? "Only an active room in an active property can be advertised."
                  : registrationError(advertError, false)}</p>
                {advertError instanceof ApiError && advertError.statusCode === 401 ? (
                  <button type="button" className="secondary-button" onClick={onInventoryReauthenticate ?? onSignOut}>Sign in again</button>
                ) : advertError !== null && (
                  <button type="button" className="secondary-button" onClick={advertRoomQuery.retry}>Try again</button>
                )}
              </>
            )}
            <AppLink className="inventory-link" href={advertBackPath} onNavigate={onNavigate}>Back to inventory</AppLink>
          </section>
        )}
        {activeView === "editor" && (advertiseRoomId === undefined || advertSelection?.ready) && <section
          className="landlord-panel landlord-form-panel"
          aria-labelledby="listing-form-heading"
          id="listing-form"
        >
          <div className="landlord-section-heading">
            <div>
              <p className="landlord-section-eyebrow">PROPERTY MANAGEMENT</p>
              <h2 id="listing-form-heading">Room details</h2>
            </div>
            <button className="secondary-button" type="button" disabled={isSaving} onClick={cancelEditing}>
              {advertiseRoomId === undefined ? "Back to rooms" : "Back to property"}
            </button>
            <span className="landlord-form-hint">
              {advertiseRoomId !== undefined && advertSelection !== null
                ? "Advertisement for " + advertSelection.room.name
                : editingListingId === null
                ? "New rooms start as drafts"
                : `Editing room #${editingListingId}`}
            </span>
          </div>
          {duplicating && advertSelection?.room.property_id != null && (
            <AdvertisementSaveFeedback
              save={duplicateSave}
              propertyId={advertSelection.room.property_id}
              onNavigate={onNavigate}
              onSignIn={onInventoryReauthenticate ?? onSignOut}
            />
          )}
          {duplicating && duplicateSave.state.kind !== "saved" && (
            <fieldset className="advertisement-source landlord-form" disabled={duplicateSave.locked}>
              <legend>Source advertisement</legend>
              <AdvertisementReadFeedback {...sources} onSignOut={onInventoryReauthenticate ?? onSignOut} label="your advertisements" />
              {sources.result.status === "success" && (sourceOptions.length ? (
                <>
                  <label>Owned advertisement
                    <select value={selectedSource?.id ?? ""} onChange={(event) => {
                      setChosenSource(Number(event.target.value) || null);
                      setReviewedSuggestions(false);
                    }}>
                      <option value="">Choose an advertisement</option>
                      {sourceOptions.map((source) => (
                        <option key={source.id} value={source.id}>{source.label} ({getStatusLabel(source.status)})</option>
                      ))}
                    </select>
                  </label>
                  {chosenSource !== null && !selectedSource && <p role="alert">This advertisement is unavailable as a source.</p>}
                  <button className="secondary-button" type="button" disabled={!selectedSource} onClick={() => {
                    if (!selectedSource || duplicateSave.locked) return;
                    setForm((current) => ({ ...current, ...selectedSource.suggestions, amenities: [...selectedSource.suggestions.amenities] }));
                    setAppliedSource(selectedSource.id);
                    setReviewedSuggestions(false);
                  }}>Use suggested details</button>
                  {appliedSource !== null && <p role="status">Suggestions are editable. Review the description, room type, rent, deposit and amenities for the target room.</p>}
                </>
              ) : <p>No owned draft or active advertisement is available as a source.</p>)}
            </fieldset>
          )}
          {(!duplicating || (appliedSource !== null && duplicateSave.state.kind !== "saved")) && <form className="landlord-form" onSubmit={handleSubmit}>
            {duplicating && appliedSource !== null && <p className="landlord-form-hint">Review the title and enter the advertised date for this room.</p>}
            <fieldset className="advertisement-form-fields" disabled={duplicating && (appliedSource === null || duplicateSave.locked)}>
            {registeredProperty && propertyAdvert && <div>
              <PropertyAdvertisementLocation property={registeredProperty} area={propertyArea} onNavigate={onNavigate} />
              {registeredAreaId !== null && localityNeedsReview && (registeredLocality.result.status === "loading" ? (
                <p role="status">Loading the registered locality…</p>
              ) : (
                <div className="inventory-feedback inventory-feedback-error">
                  <p role="status">{registeredLocality.result.status === "error"
                    ? "The registered locality is temporarily unavailable. Your other entries are still here."
                    : "The saved locality could not be found in the area catalogue."}</p>
                  {registeredLocality.result.status === "error" && (
                    <button type="button" className="secondary-button" onClick={registeredLocality.retry}>Retry locality</button>
                  )}
                </div>
              ))}
            </div>}
            <h3 className="editor-section-title">{propertyAdvert ? "Review advertisement" : "1. Introduce your room"}</h3>
            <label>
              Room title
              <input
                maxLength={150}
                ref={targetTitle}
                onChange={(event) => updateField("title", event.target.value)}
                required
                value={form.title}
              />
            </label>
            <label>
              Description
              <textarea
                onChange={(event) =>
                  updateField("description", event.target.value)
                }
                required
                rows={4}
                value={form.description}
              />
            </label>
            {!propertyAdvert && <h3 className="editor-section-title">2. Location, price &amp; availability</h3>}
            <div className="landlord-form-grid">
              {!propertyAdvert && <label>
                Area or suburb
                <input
                  autoComplete="off"
                  list="landlord-area-suggestions"
                  maxLength={150}
                  onChange={(event) =>
                    updateField("areaName", event.target.value)
                  }
                  placeholder="Search or enter an area or suburb"
                  required
                  value={form.areaName}
                />
                <datalist id="landlord-area-suggestions">
                  {areaChoices.map((area) => (
                    <option key={area.area_id} value={area.name} />
                  ))}
                </datalist>
                <small className="landlord-area-hint">
                  If your area is not suggested, enter its name and it will be saved with your room.
                </small>
              </label>}
              <label>
                Room type
                <select
                  onChange={(event) =>
                    updateField("roomType", event.target.value)
                  }
                  required
                  value={form.roomType}
                >
                  <option value="">Choose a room type</option>
                  {roomTypes.map((roomType) => (
                    <option key={roomType.value} value={roomType.value}>
                      {roomType.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {propertyAdvert ? "Monthly rent per whole room (R)" : "Monthly rent (R)"}
                <input
                  min="0.01"
                  onChange={(event) =>
                    updateField("monthlyRent", event.target.value)
                  }
                  required
                  step="0.01"
                  type="number"
                  value={form.monthlyRent}
                />
              </label>
              <label>
                Deposit (R)
                <input
                  min="0"
                  onChange={(event) =>
                    updateField("depositAmount", event.target.value)
                  }
                  required
                  step="0.01"
                  type="number"
                  value={form.depositAmount}
                />
              </label>
              {!propertyAdvert && <label>
                Address (shown to renters)
                <input
                  autoComplete="street-address"
                  maxLength={255}
                  onChange={(event) => updateAddress(event.currentTarget.value)}
                  placeholder="Enter the address for your room"
                  required
                  value={form.address}
                />
              </label>}
              {!propertyAdvert && <label>
                Search and select an address
                <GoogleAddressSearch
                  onChange={updateAddress}
                  onResultSelected={selectAddress}
                  value={mapSearchAddress}
                />
                <small>
                  Search suggestions appear as you type. Select a Google Maps
                  result to fill in the room address and place it on the map.
                </small>
              </label>}
              <label>
                Available from
                {(duplicating || propertyAdvert) && <small>This date is advertised on the listing. It does not create a vacancy.</small>}
                <input
                  onChange={(event) =>
                    updateField("dateAvailable", event.target.value)
                  }
                  required
                  type="date"
                  value={form.dateAvailable}
                />
              </label>
            </div>
            {areaSearchError !== null && (
              <p className="landlord-area-search-error" role="status">
                Area suggestions could not be loaded: {areaSearchError} {duplicating ? "Change the search to try again." : "You can still enter any area name."}
              </p>
            )}
            {!propertyAdvert && <div className="landlord-location-picker">
              <h3>Room location preview</h3>
              <p>
                Your exact pin is private. Public room details will show only
                an approximate location.
              </p>
              <p>
                You can adjust a pin supplied independently. A location selected from Google Maps uses its Place ID.
              </p>
              <RoomMap
                draggable={!duplicateSave.locked && !form.googlePlaceId}
                label="Choose the room's map location"
                onPointChange={updateMapPoint}
                placeId={form.googlePlaceId}
                point={
                  form.latitude === null || form.longitude === null
                    ? null
                    : {
                        latitude: form.latitude,
                        longitude: form.longitude,
                      }
                }
              />
            </div>}
            <fieldset className="landlord-amenities">
              <legend>Amenities</legend>
              {amenities.map((amenity) => (
                <label key={amenity.amenity_id}>
                  <input
                    checked={form.amenities.includes(amenity.name)}
                    onChange={(event) => {
                      if (duplicateSave.locked) return;
                      setReviewedSuggestions(false);
                      const selected = new Set(form.amenities);
                      if (event.currentTarget.checked) {
                        selected.add(amenity.name);
                      } else {
                        selected.delete(amenity.name);
                      }
                      setForm((current) => ({
                        ...current,
                        amenities: Array.from(selected),
                      }));
                    }}
                    type="checkbox"
                  />
                  {amenity.name}
                </label>
              ))}
            </fieldset>
            {propertyAdvert && !duplicating && !localityNeedsReview && <label className="advertisement-suggestion-confirmation">
              <input type="checkbox" required checked={reviewedSuggestions} onChange={(event) => setReviewedSuggestions(event.target.checked)} />
              <span>I confirm the advertised locality, whole-room rent, deposit, date and room details. This saves a private draft for separate moderation and vacancy steps.</span>
            </label>}
            {duplicating && <label className="advertisement-suggestion-confirmation">
              <input type="checkbox" checked={reviewedSuggestions} onChange={(event) => setReviewedSuggestions(event.target.checked)} />
              <span>I reviewed the suggested details for this room, including its description for room-specific claims, personal information and verification or approval claims.</span>
            </label>}
            <div className="landlord-form-actions">
              <button
                className="primary-button landlord-form-submit"
                disabled={isSaving || (duplicating && !sourceReviewed) || (propertyAdvert && (localityNeedsReview || !reviewedSuggestions))}
                type="submit"
              >
                {isSaving
                  ? "Saving..."
                  : editingListingId === null
                    ? "Save draft"
                    : "Save changes"}
              </button>
              {editingListingId !== null && (
                <button
                  className="secondary-button"
                  disabled={isSaving}
                  onClick={cancelEditing}
                  type="button"
                >
                  Cancel editing
                </button>
              )}
            </div>
            </fieldset>
          </form>}
        </section>}

        <section
          className="landlord-panel landlord-listings-panel"
          hidden={activeView !== "listings"}
          aria-labelledby="my-listings-heading"
          id="listings"
        >
          <div className="landlord-listings-heading">
            <div>
              <p className="landlord-section-eyebrow">YOUR PROPERTIES</p>
              <h2 id="my-listings-heading">Room advertisements</h2>
            </div>
            <button
              className="secondary-button"
              disabled={isLoading}
              onClick={() => {
                setIsLoading(true);
                void Promise.all([
                  refreshListings(),
                  getAmenities(),
                ])
                  .then(([, availableAmenities]) => {
                    setAmenities(availableAmenities);
                  })
                  .catch((error: unknown) =>
                    setErrorMessage(getErrorMessage(error)),
                  )
                  .finally(() => setIsLoading(false));
              }}
              type="button"
            >
              Refresh
            </button>
          </div>

          {isLoading && <p role="status">Loading your rooms...</p>}
          {!isLoading && listings.length === 0 && (
            <p className="landlord-empty-state">
              No advertisements yet. Choose a registered room to prepare a draft.
            </p>
          )}
          {!isLoading &&
            listings.length > 0 &&
            filteredListings.length === 0 && (
              <p className="landlord-empty-state">
                No rooms match “{listingSearch}”. Try another search.
              </p>
            )}
          {!isLoading && filteredListings.length > 0 && (
            <ul className="landlord-list">
              {filteredListings.map((listing) => (
                <li
                  className="landlord-listing"
                  id={"landlord-listing-" + listing.listing_id}
                  key={listing.listing_id}
                  tabIndex={-1}
                >
                  {listing.photos.length > 0 ? (
                    <img
                      alt={`Room interior for ${listing.title}`}
                      className="landlord-listing-cover"
                      src={listing.photos[0].url}
                    />
                  ) : (
                    <div
                      aria-hidden="true"
                      className="landlord-listing-cover landlord-listing-placeholder"
                    >
                      <span>⌂</span>
                      <small>Room</small>
                    </div>
                  )}
                  <div className="landlord-listing-card-content">
                  <div className="landlord-listing-header">
                    <div>
                      <h3>{listing.title}</h3>
                      <p>
                        {listing.area_name ??
                          areaNames.get(listing.area_id) ??
                          "Area unavailable"}
                        {" · "}
                        {listing.room_type.replaceAll("_", " ")}
                      </p>
                    </div>
                    <span className={`listing-status status-${listing.status}`}>
                      {getStatusLabel(listing.status)}
                    </span>
                  </div>
                  <span
                    className={`listing-status availability-status availability-${listing.availability_status ?? "available"}`}
                  >
                    {listing.availability_status ?? "available"}
                  </span>
                  <p className="landlord-listing-summary">
                    R {Number(listing.monthly_rent).toLocaleString("en-ZA")} /
                    month · Available {listing.date_available}
                  </p>
                  <p className="landlord-listing-dates">
                    Created {formatListingDate(listing.created_at)} · Last
                    updated{" "}
                    {formatListingDate(
                      listing.updated_at ?? listing.created_at,
                    )}
                  </p>
                  {listing.status === "active" &&
                    (listing.availability_status ?? "available") ===
                      "available" &&
                    isListingOutdated(listing) && (
                      <div className="landlord-stale-listing">
                        <p>This room has not been confirmed in over 30 days.</p>
                        <button
                          className="secondary-button"
                          onClick={() =>
                            void handleAvailabilityChange(
                              listing,
                              "available",
                            )
                          }
                          type="button"
                        >
                          Confirm still available
                        </button>
                      </div>
                    )}
                  {listing.amenities.length > 0 && (
                    <p className="landlord-listing-summary">
                      Amenities: {listing.amenities.join(", ")}
                    </p>
                  )}
                  {listing.photos.length > 0 && (
                    <div className="landlord-photo-list landlord-extra-photos">
                      {listing.photos.map((photo) => (
                        <img
                          alt={`Room photo for ${listing.title}`}
                          key={photo.photo_id}
                          src={photo.url}
                        />
                      ))}
                    </div>
                  )}
                  <div className="landlord-listing-actions">
                    {isAdvertisementSource(listing) && (
                      <AppLink className="inventory-link" href={duplicateTargetPath(listing.listing_id)} onNavigate={onNavigate}>
                        Duplicate Advertisement Details
                      </AppLink>
                    )}
                    {listing.status !== "closed" && (
                      <>
                        <button
                          className="secondary-button"
                          onClick={() => startEditing(listing)}
                          type="button"
                        >
                          Edit
                        </button>
                        {listing.status === "active" && (
                          <button
                            className="secondary-button"
                            onClick={() => startMarkVacant(listing)}
                            type="button"
                          >
                            Mark vacant
                          </button>
                        )}
                        {listing.status === "draft" && (
                          <button
                            className="secondary-button"
                            onClick={() =>
                              void handleListingAction(
                                listing.listing_id,
                                submitListing,
                                "Your room was submitted for moderation.",
                              )
                            }
                            type="button"
                          >
                            Submit for review
                          </button>
                        )}
                        <label className="photo-upload-button">
                          Add photo
                          <input
                            accept="image/jpeg,image/png,image/webp"
                            onChange={(event) =>
                              void handlePhotoSelected(listing.listing_id, event)
                            }
                            type="file"
                          />
                        </label>
                        {listing.status === "active" && (
                          <label className="landlord-availability-control">
                            Room availability
                            <select
                              aria-label={`Room availability for ${listing.title}`}
                              onChange={(event) => {
                                const value = event.currentTarget.value;
                                if (isListingAvailability(value)) {
                                  void handleAvailabilityChange(
                                    listing,
                                    value,
                                  );
                                }
                              }}
                              value={
                                listing.availability_status ?? "available"
                              }
                            >
                              <option value="available">Available</option>
                              <option value="reserved">Reserved</option>
                              <option value="occupied">Occupied</option>
                            </select>
                          </label>
                        )}
                        <button
                          className="secondary-button danger-button"
                          disabled={listingActionId !== null}
                          onClick={() => {
                            if (
                              window.confirm(
                                `Close “${listing.title}”? This closes the advertisement in public search. The room stays in your property inventory.`,
                              )
                            ) {
                              void handleListingAction(
                                listing.listing_id,
                                withdrawListing,
                                "Advertisement closed. The room is still in your property inventory.",
                              );
                            }
                          }}
                          type="button"
                        >
                          {listingActionId === listing.listing_id ? "Closing advertisement..." : "Close advertisement"}
                        </button>
                      </>
                    )}
                  </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
          </div>
        </div>

        </>}

        <footer className="landlord-footer">
          <span>Room Rentals landlord workspace</span>
        </footer>
      </section>
    </main>
  );
}
