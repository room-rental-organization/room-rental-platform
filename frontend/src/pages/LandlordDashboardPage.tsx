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
  getMyLeadSummary,
  getMyTrustVerifications,
  type ContactRequest,
  type InventoryRoomRead,
  type LeadConversionSummary,
  type ListingAvailability,
  type TrustVerificationRequest,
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
import LandlordInventoryPage, { ManagedSpaceUsage, type InventoryView } from "./LandlordInventoryPage";
import { duplicateTargetPath, focusedVacancyPath, listingManagementPath, propertyPath, PROPERTIES_PATH } from "./inventoryRoutes";
import AdvertisementSaveFeedback from "./AdvertisementSaveFeedback";
import { AdvertisementReadFeedback } from "./AdvertisementTargetPicker";
import { advertisementRoomTypes as roomTypes, isAdvertisementSource, isEligibleAdvertisementRoom, isRoomType, readAdvertisementSources } from "./advertisementDuplication";
import { useDuplicateAdvertisementSave } from "./useDuplicateAdvertisementSave";
import { canCreateQuickVacancy, vacancyError } from "./inventoryVacancyActions";
import { registrationError } from "./inventoryRegistrationFields";
import { useInventoryQuery } from "./useInventoryQuery";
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
  focusedVacancy?: { vacancyId: number; propertyId: number };
};

type QuickVacancyTarget = { roomId: number; propertyId: number; listingId: number; today: string };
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
}: LandlordDashboardPageProps) {
  const [activeView, setActiveView] = useState<DashboardView>(advertiseRoomId === undefined ? initialView : "editor");
  const showInventory = inventoryView !== undefined;
  const duplicating = duplicateAdvertisement !== undefined;
  const duplicateSave = useDuplicateAdvertisementSave(accessToken, duplicateAdvertisement?.roomId);
  const [chosenSource, setChosenSource] = useState(duplicateAdvertisement?.sourceId ?? null);
  const [appliedSource, setAppliedSource] = useState<number | null>(null);
  const [reviewedSuggestions, setReviewedSuggestions] = useState(false);
  const [showTargetMap, setShowTargetMap] = useState(false);
  const targetTitle = useRef<HTMLInputElement>(null);
  const inventoryPropertyId = inventoryView?.kind === "property" ? inventoryView.propertyId : null;
  const draftOpened = useRef(false);
  const listingSaveInFlight = useRef(false);
  const [advertSignInRequired, setAdvertSignInRequired] = useState(false);
  const loadAdvertRoom = useCallback(async (signal: AbortSignal) => {
    if (advertiseRoomId === undefined) return null;
    const { data: room } = await getMyInventoryRoom(accessToken, advertiseRoomId, signal);
    const parent = isEligibleAdvertisementRoom(room) && room.property_id !== null
      ? (await getMyProperty(accessToken, room.property_id, signal)).data : null;
    return { room, ready: parent !== null && parent.archived_at === null };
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
  const [notificationVacancyId, setNotificationVacancyId] = useState<
    number | null
  >(null);
  const [notificationLeadId, setNotificationLeadId] = useState<number | null>(
    null,
  );
  const [overviewRefreshVersion, setOverviewRefreshVersion] = useState(0);
  const [overviewVacancies, setOverviewVacancies] = useState<Vacancy[]>([]);
  const [overviewVacancySummary, setOverviewVacancySummary] =
    useState<VacancySummary | null>(null);
  const [isLoadingOverviewVacancies, setIsLoadingOverviewVacancies] =
    useState(true);
  const [overviewVacancyError, setOverviewVacancyError] = useState<
    string | null
  >(null);
  const [overviewLeadSummary, setOverviewLeadSummary] =
    useState<LeadConversionSummary | null>(null);
  const [isLoadingOverviewLeads, setIsLoadingOverviewLeads] = useState(true);
  const [overviewLeadError, setOverviewLeadError] = useState<string | null>(
    null,
  );
  const [trustRequests, setTrustRequests] = useState<
    TrustVerificationRequest[] | null
  >(null);
  const [trustError, setTrustError] = useState<string | null>(null);
  const [isLoadingTrust, setIsLoadingTrust] = useState(true);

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

  function openWorkspace(view: DashboardView): void {
    if (showInventory || advertiseRoomId !== undefined || draftToEditId !== undefined || focusedVacancy !== undefined) {
      const path = view === "overview" ? "/landlord"
        : view === "listings" ? "/landlord/rooms"
        : view === "vacancies" ? "/landlord/vacancies"
        : "/landlord#" + view;
      onNavigate(path);
      return;
    }
    setActiveView(view);
    if (view === "overview") {
      setOverviewRefreshVersion((version) => version + 1);
    }
    window.scrollTo({ top: 0 });
  }

  function openNotificationEnquiry(requestId: number): void {
    openWorkspace("enquiries");
    window.requestAnimationFrame(() => {
      document
        .getElementById(`landlord-contact-request-${requestId}`)
        ?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  }

  function openNotificationVacancy(vacancyId: number): void {
    setNotificationVacancyId(vacancyId);
    openWorkspace("vacancies");
  }

  function openNotificationLead(leadId: number): void {
    setNotificationLeadId(leadId);
    openWorkspace("leads");
  }

  async function refreshListings(): Promise<void> {
    setListings(await getMyListings(accessToken));
  }

  useEffect(() => {
    const query = form.areaName.trim();
    if (query.length < 2) {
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
  }, [form.areaName]);

  useEffect(() => {
    if (showInventory) return;
    let active = true;

    async function loadDashboard(): Promise<void> {
      try {
        const [myListings, availableAmenities] = await Promise.all([
          duplicating ? Promise.resolve([]) : getMyListings(accessToken),
          getAmenities(),
        ]);
        if (active) {
          setListings(myListings);
          setAmenities(availableAmenities);
        }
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
    if (showInventory) return;
    let active = true;
    async function loadOverviewVacancies(): Promise<void> {
      setIsLoadingOverviewVacancies(true);
      setOverviewVacancyError(null);
      setOverviewVacancies([]);
      setOverviewVacancySummary(null);
      try {
        const [vacancies, summary] = await Promise.all([
          getMyVacancies(accessToken),
          getMyVacancySummary(accessToken),
        ]);
        if (active) {
          setOverviewVacancies(vacancies);
          setOverviewVacancySummary(summary);
        }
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
    return () => {
      active = false;
    };
  }, [accessToken, overviewRefreshVersion, showInventory]);

  useEffect(() => {
    if (showInventory) return;
    let active = true;
    async function loadOverviewLeads(): Promise<void> {
      setIsLoadingOverviewLeads(true);
      setOverviewLeadError(null);
      setOverviewLeadSummary(null);
      try {
        const summary = await getMyLeadSummary(accessToken);
        if (active) {
          setOverviewLeadSummary(summary);
        }
      } catch (error: unknown) {
        if (active) {
          setOverviewLeadError(getErrorMessage(error));
        }
      } finally {
        if (active) {
          setIsLoadingOverviewLeads(false);
        }
      }
    }
    void loadOverviewLeads();
    return () => {
      active = false;
    };
  }, [accessToken, overviewRefreshVersion, showInventory]);

  useEffect(() => {
    if (showInventory) return;
    let active = true;
    async function loadTrustRequests(): Promise<void> {
      setIsLoadingTrust(true);
      setTrustError(null);
      try {
        const requests = await getMyTrustVerifications(accessToken);
        if (active) {
          setTrustRequests(requests);
        }
      } catch (error: unknown) {
        if (active) {
          setTrustError(getErrorMessage(error));
        }
      } finally {
        if (active) {
          setIsLoadingTrust(false);
        }
      }
    }
    void loadTrustRequests();
    return () => {
      active = false;
    };
  }, [accessToken, showInventory]);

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
            ? { ...request, status: updatedRequest.status }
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
    return {
      area_id: areaId,
      title: form.title,
      description: form.description,
      room_type: roomType,
      monthly_rent: form.monthlyRent,
      deposit_amount: form.depositAmount,
      address: form.address,
      google_place_id: form.googlePlaceId,
      latitude: form.googlePlaceId === null ? form.latitude : null,
      longitude: form.googlePlaceId === null ? form.longitude : null,
      date_available: form.dateAvailable,
      amenities: form.amenities,
    };
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (listingSaveInFlight.current || (advertiseRoomId !== undefined && !advertSelection?.ready)) return;
    if (form.areaName.trim() === "") {
      setErrorMessage("Enter the area or suburb for this room.");
      return;
    }
    if (form.address.trim() === "") {
      setErrorMessage("Enter or select the room address.");
      return;
    }
    if (!isRoomType(form.roomType)) {
      setErrorMessage("Choose a valid room type.");
      return;
    }

    if (duplicating) {
      if (!sourceReviewed || duplicateSave.locked || !advertSelection?.ready || advertSelection.room.property_id === null) return;
      const area = areaChoices.find((item) => item.name.trim().toLowerCase() === form.areaName.trim().toLowerCase());
      if (!area) {
        setErrorMessage("Choose an existing area or suburb from the suggestions.");
        return;
      }
      if (!form.title.trim() || !form.description.trim() || !form.dateAvailable) {
        setErrorMessage("Enter a title, description and advertised availability date.");
        return;
      }
      setErrorMessage(null);
      duplicateSave.submit(listingInput(area.area_id, form.roomType), advertSelection.room.property_id);
      return;
    }

    listingSaveInFlight.current = true;
    setAdvertSignInRequired(false);
    setIsSaving(true);
    setErrorMessage(null);
    setNotice(null);

    try {
      const area = await resolveArea(accessToken, form.areaName.trim());
      setAreas((current) =>
        current.some((existing) => existing.area_id === area.area_id)
          ? current
          : [...current, area],
      );
      const payload = listingInput(area.area_id, form.roomType);

      if (editingListingId === null) {
        const listing = await createListing(accessToken, payload, advertiseRoomId);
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
        if (error.statusCode === 409) advertRoomQuery.retry();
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
      startMarkVacant(listing);
      const today = latest.room.rental_state.as_of_date;
      setQuickTarget({ roomId, propertyId, listingId, today });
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
    setErrorMessage(null);
    setNotice(null);
    try {
      await action(accessToken, listingId);
      setNotice(successMessage);
      await refreshListings();
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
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
  const openVacancies = overviewVacancies.filter(
    (vacancy) => vacancy.status === "open",
  );
  const recentlyFilledVacancies = overviewVacancies
    .filter((vacancy) => vacancy.status === "filled")
    .sort((first, second) =>
      (second.completed_at ?? second.updated_at).localeCompare(
        first.completed_at ?? first.updated_at,
      ),
    )
    .slice(0, 3);
  const trustStatus = trustRequests
    ?.slice()
    .sort((first, second) =>
      second.updated_at.localeCompare(first.updated_at),
    )[0]?.status;

  const normalizedListingSearch = listingSearch.trim().toLocaleLowerCase();
  const landlordInitials = accountProfile.full_name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toLocaleUpperCase() ?? "")
    .join("");
  const filteredListings = listings.filter((listing) => {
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
    listings: "Rooms",
    vacancies: "Vacancies",
    enquiries: "Enquiries",
    leads: "Leads & Rentals",
    future: "Future Tenant Interest",
    performance: "Performance",
    account: "Account & Settings",
    editor: duplicating ? "Duplicate Advertisement Details" : advertiseRoomId !== undefined ? "Create advertisement" : editingListingId === null ? "Add a room" : "Edit a room",
  };
  const workspaceDescriptions: Record<DashboardView, string> = {
    overview: "A summary of vacancy status, upcoming availability and recent activity.",
    listings: "Manage your existing rooms and their information.",
    vacancies:
      "Manage room availability, expected availability dates and vacancy lifecycle.",
    enquiries: "Review initial tenant requests linked to specific vacancies.",
    leads:
      "Track tenants from enquiry through contact, viewing, offer and final rental outcome.",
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
                <dt>Address</dt>
                <dd>{vacancyListing.address}</dd>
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
      <aside aria-label="Landlord workspace" className="landlord-sidebar">
        <AppLink
          aria-label="Room Rentals landlord dashboard"
          className="landlord-brand"
          href="/landlord"
          onNavigate={onNavigate}
        >
          <span aria-hidden="true" className="landlord-brand-mark">
            R
          </span>
          <span>
            <strong>Room Rentals</strong>
            <small>LANDLORD PORTAL</small>
          </span>
        </AppLink>
        <nav aria-label="Dashboard sections" className="landlord-sidebar-nav">
          <button
            type="button"
            aria-label="Dashboard"
            title="Dashboard"
            className={!showInventory && activeView === "overview" ? "active" : ""}
            aria-current={!showInventory && activeView === "overview" ? "page" : undefined}
            onClick={() => openWorkspace("overview")}
          >
            <span aria-hidden="true">▦</span> Dashboard
          </button>
          <p className="landlord-nav-label">WORKSPACE</p>
          <AppLink
            aria-label="My Properties"
            title="My Properties"
            href={PROPERTIES_PATH}
            onNavigate={onNavigate}
            className={showInventory || duplicating ? "active" : undefined}
            aria-current={showInventory || duplicating ? "page" : undefined}
          >
            <span aria-hidden="true">&#9635;</span> My Properties
          </AppLink>
          <button
            type="button"
            aria-label="Rooms"
            title="Rooms"
            className={activeView === "listings" ? "active" : ""}
            aria-current={activeView === "listings" ? "page" : undefined}
            onClick={() => openWorkspace("listings")}
          >
            <span aria-hidden="true">⌂</span> Rooms
          </button>
          <button
            type="button"
            aria-label="Vacancies"
            title="Vacancies"
            className={activeView === "vacancies" ? "active" : ""}
            aria-current={activeView === "vacancies" ? "page" : undefined}
            onClick={() => openWorkspace("vacancies")}
          >
            <span aria-hidden="true">◷</span> Vacancies
          </button>
          <p className="landlord-nav-label">TENANT PIPELINE</p>
          <button
            type="button"
            aria-label={
              pendingRequestCount > 0
                ? `Enquiries, ${pendingRequestCount} pending`
                : "Enquiries"
            }
            title={
              pendingRequestCount > 0
                ? `Enquiries, ${pendingRequestCount} pending`
                : "Enquiries"
            }
            className={activeView === "enquiries" ? "active" : ""}
            aria-current={activeView === "enquiries" ? "page" : undefined}
            onClick={() => openWorkspace("enquiries")}
          >
            <span aria-hidden="true">✉</span> Enquiries
            {pendingRequestCount > 0 && (
              <span className="landlord-nav-count">{pendingRequestCount}</span>
            )}
          </button>
          <button
            type="button"
            aria-label="Leads & Rentals"
            title="Leads & Rentals"
            className={activeView === "leads" ? "active" : ""}
            aria-current={activeView === "leads" ? "page" : undefined}
            onClick={() => openWorkspace("leads")}
          >
            <span aria-hidden="true">↗</span> Leads &amp; Rentals
          </button>
          <AppLink
            aria-label="Messages"
            title="Messages"
            href="/conversations"
            onNavigate={onNavigate}
          >
            <span aria-hidden="true">▤</span> Messages
          </AppLink>
          <button
            type="button"
            aria-label="Future Tenant Interest"
            title="Future Tenant Interest"
            className={activeView === "future" ? "active" : ""}
            aria-current={activeView === "future" ? "page" : undefined}
            onClick={() => openWorkspace("future")}
          >
            <span aria-hidden="true">⌛</span> Future Tenant Interest
          </button>
          <p className="landlord-nav-label">BUSINESS</p>
          <button
            type="button"
            aria-label="Performance"
            title="Performance"
            className={activeView === "performance" ? "active" : ""}
            aria-current={activeView === "performance" ? "page" : undefined}
            onClick={() => openWorkspace("performance")}
          >
            <span aria-hidden="true">▥</span> Performance
          </button>
          <AppLink
            aria-label="Trust & Verification"
            title="Trust & Verification"
            href="/landlord/trust"
            onNavigate={onNavigate}
          >
            <span aria-hidden="true">✓</span> Trust &amp; Verification
          </AppLink>
          <button
            type="button"
            aria-label="Account & Settings"
            title="Account & Settings"
            className={activeView === "account" ? "active" : ""}
            aria-current={activeView === "account" ? "page" : undefined}
            onClick={() => openWorkspace("account")}
          >
            <span aria-hidden="true">⚙</span> Account &amp; Settings
          </button>
        </nav>
        <div className="landlord-sidebar-bottom">
          <AppLink href="/" onNavigate={onNavigate}>
            Browse public rooms
          </AppLink>
          <AppLink href="/support" onNavigate={onNavigate}>
            Support requests
          </AppLink>
          <button onClick={onSignOut} type="button">
            <span aria-hidden="true">↪</span> Sign out
          </button>
        </div>
      </aside>
      <section className="landlord-dashboard">
        {inventoryView !== undefined ? (
          <LandlordInventoryPage
            accessToken={accessToken}
            onNavigate={onNavigate}
            onSignOut={onInventoryReauthenticate ?? onSignOut}
            onCreateVacancy={(room) => void startQuickVacancy(room)}
            vacancyLoadingId={quickLoadingId}
            rentalRefresh={inventoryRentalRefresh}
            onBulkVacanciesSaved={() => {
              setInventoryRentalRefresh((version) => version + 1);
              setOverviewRefreshVersion((version) => version + 1);
              setVacancyRefreshVersion((version) => version + 1);
            }}
            vacancyFeedback={quickFeedback?.propertyId === inventoryPropertyId ? quickFeedback : null}
            view={inventoryView}
          />
        ) : <>
        <header className="landlord-header">
          <div className="landlord-welcome">
            <span aria-hidden="true" className="landlord-welcome-avatar">
              {landlordInitials}
            </span>
            <p className="eyebrow">LANDLORD WORKSPACE</p>
            <h1>
              {activeView === "overview"
                ? `Good day, ${accountProfile.full_name.trim().split(/\s+/)[0]}`
                : workspaceTitles[activeView]}
            </h1>
            <p>{workspaceDescriptions[activeView]}</p>
          </div>
          <div className="landlord-header-tools">
            <label className="landlord-global-search">
              <span aria-hidden="true">⌕</span>
              <input
                aria-label="Search your rooms"
                onChange={(event) => setListingSearch(event.target.value)}
                placeholder="Search your rooms..."
                type="search"
                value={listingSearch}
              />
            </label>
            <span
              aria-label={`${pendingRequestCount} pending enquiries`}
              className="landlord-notification"
              title={`${pendingRequestCount} pending enquiries`}
            >
              ♧
              {pendingRequestCount > 0 && (
                <span aria-hidden="true" className="landlord-notification-dot" />
              )}
            </span>
            {!duplicating && <button
              className="primary-button landlord-add-listing"
              onClick={() =>
                { setEditingListingId(null); setForm(emptyForm); setMapSearchAddress(""); setActiveView("editor"); }
              }
              type="button"
            >
              <span aria-hidden="true">+</span> Add a new room
            </button>}
          </div>
        </header>

        {activeView === "overview" && (
          <ManagedSpaceUsage
            accessToken={accessToken}
            onNavigate={onNavigate}
            onSignOut={onInventoryReauthenticate ?? onSignOut}
            refreshVersion={overviewRefreshVersion}
          />
        )}

        <section
          hidden={activeView !== "overview"}
          aria-labelledby="landlord-overview-heading"
          className="landlord-overview"
          id="overview"
        >
          <div className="landlord-section-heading">
            <div>
              <p className="landlord-section-eyebrow">ROOM-FILLING WORKSPACE</p>
              <h2 id="landlord-overview-heading">Vacancy overview</h2>
            </div>
            <button
              className="secondary-button"
              disabled={isLoadingOverviewVacancies || isLoadingContactRequests}
              onClick={() => {
                setOverviewRefreshVersion((version) => version + 1);
                void refreshContactRequests();
              }}
              type="button"
            >
              Refresh workspace
            </button>
          </div>
          <div aria-label="Vacancy status summary" className="landlord-overview-vacancy-counts">
            {(
              [
                ["open", "Open vacancies"],
                ["upcoming", "Upcoming"],
                ["paused", "Paused"],
                ["filled", "Filled"],
              ] as const
            ).map(([key, label]) => (
              <button
                className={`landlord-overview-vacancy-count vacancy-count-${key}`}
                key={key}
                onClick={() => openWorkspace("vacancies")}
                type="button"
              >
                <span>{label}</span>
                <strong>
                  {isLoadingOverviewVacancies || overviewVacancySummary === null
                    ? "—"
                    : overviewVacancySummary[key]}
                </strong>
              </button>
            ))}
          </div>
          {overviewVacancyError !== null && (
            <p className="message message-error" role="alert">
              Vacancy overview could not be loaded: {overviewVacancyError}{" "}
              <button
                className="landlord-inline-retry"
                onClick={() =>
                  setOverviewRefreshVersion((version) => version + 1)
                }
                type="button"
              >
                Try again
              </button>
            </p>
          )}
          {isLoadingOverviewVacancies && (
            <p role="status">Loading vacancies and availability...</p>
          )}
          {!isLoadingOverviewVacancies &&
            overviewVacancyError === null &&
            overviewVacancySummary?.total_vacancies === 0 && (
              <p className="landlord-empty-state">
                No vacancy records yet. Create one from the Vacancies workspace.
              </p>
            )}

          <div className="landlord-overview-columns">
            <section
              aria-labelledby="landlord-upcoming-vacancies-heading"
              className="landlord-panel landlord-overview-panel"
            >
              <div className="landlord-overview-panel-heading">
                <div>
                  <h3 id="landlord-upcoming-vacancies-heading">
                    Upcoming availability
                  </h3>
                  <p>Rooms with a scheduled vacancy date and rent.</p>
                </div>
                <button
                  className="secondary-button"
                  onClick={() => openWorkspace("vacancies")}
                  type="button"
                >
                  Manage vacancies
                </button>
              </div>
              {!isLoadingOverviewVacancies &&
                overviewVacancyError === null &&
                upcomingVacancies.length === 0 && (
                  <p className="landlord-empty-state">
                    No upcoming vacancies are scheduled.
                  </p>
                )}
              {upcomingVacancies.length > 0 && (
                <ul className="landlord-overview-vacancy-list">
                  {upcomingVacancies.map((vacancy) => (
                    <li key={vacancy.vacancy_id}>
                      <div>
                        <strong>
                          {listings.find(
                            (listing) =>
                              listing.listing_id === vacancy.listing_id,
                          )?.title ?? `Room #${vacancy.listing_id}`}
                        </strong>
                        <span>
                          Available {formatListingDate(vacancy.availability_date)}
                          {" · "}
                          {formatRent(vacancy.monthly_rent)} / month
                        </span>
                      </div>
                      <span className="landlord-vacancy-status vacancy-status-upcoming">
                        Upcoming
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {openVacancies.length > 0 && (
                <div className="landlord-open-vacancies">
                  <h4>Open now</h4>
                  <ul className="landlord-overview-vacancy-list">
                    {openVacancies.slice(0, 3).map((vacancy) => (
                      <li key={vacancy.vacancy_id}>
                        <div>
                          <strong>
                            {listings.find(
                              (listing) =>
                                listing.listing_id === vacancy.listing_id,
                            )?.title ?? `Room #${vacancy.listing_id}`}
                          </strong>
                          <span>
                            Available{" "}
                            {formatListingDate(vacancy.availability_date)}
                            {" · "}
                            {formatRent(vacancy.monthly_rent)} / month
                          </span>
                        </div>
                        <span className="landlord-vacancy-status vacancy-status-open">
                          Open
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {!isLoadingOverviewVacancies &&
                overviewVacancyError === null &&
                recentlyFilledVacancies.length > 0 && (
                  <div className="landlord-recently-filled">
                    <h4>Recently filled</h4>
                    <ul className="landlord-overview-vacancy-list">
                      {recentlyFilledVacancies.map((vacancy) => (
                        <li key={vacancy.vacancy_id}>
                          <div>
                            <strong>
                              {listings.find(
                                (listing) =>
                                  listing.listing_id === vacancy.listing_id,
                              )?.title ?? `Room #${vacancy.listing_id}`}
                            </strong>
                            <span>
                              Filled{" "}
                              {formatListingDate(
                                vacancy.completed_at ?? vacancy.updated_at,
                              )}
                            </span>
                          </div>
                          <span className="landlord-vacancy-status vacancy-status-filled">
                            Filled
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
            </section>

            <section
              aria-labelledby="landlord-action-queue-heading"
              className="landlord-panel landlord-overview-panel"
            >
              <div className="landlord-overview-panel-heading">
                <div>
                  <h3 id="landlord-action-queue-heading">Needs your attention</h3>
                  <p>Open the relevant queue to take the next step.</p>
                </div>
              </div>
              <div className="landlord-overview-action-list">
                <button
                  onClick={() => openWorkspace("enquiries")}
                  type="button"
                >
                  <span>Outstanding enquiries</span>
                  <strong>
                    {isLoadingContactRequests || contactRequestError !== null
                      ? "—"
                      : pendingRequestCount}
                  </strong>
                </button>
                <button onClick={() => openWorkspace("leads")} type="button">
                  <span>Viewings requiring follow-up</span>
                  <strong>
                    {isLoadingOverviewLeads || overviewLeadSummary === null
                      ? "—"
                      : overviewLeadSummary.stages.viewing_scheduled}
                  </strong>
                </button>
              </div>
              {contactRequestError !== null && (
                <p className="message message-error" role="alert">
                  Enquiries could not be loaded: {contactRequestError}
                </p>
              )}
              {overviewLeadError !== null && (
                <p className="message message-error" role="alert">
                  Lead activity could not be loaded: {overviewLeadError}{" "}
                  <button
                    className="landlord-inline-retry"
                    onClick={() =>
                      setOverviewRefreshVersion((version) => version + 1)
                    }
                    type="button"
                  >
                    Try again
                  </button>
                </p>
              )}
              <div className="landlord-overview-potential-matches">
                <h4>Potential tenants</h4>
                <p>
                  Matches include tenants with current Ready-to-Move
                  participation. Only preferences approved for sharing are
                  returned by the matching service.
                </p>
                <button
                  className="landlord-overview-text-link"
                  onClick={() => openWorkspace("vacancies")}
                  type="button"
                >
                  {openVacancies.length === 0
                    ? "Open a vacancy to review eligible tenant matches →"
                    : "Review matches under your open vacancies →"}
                </button>
              </div>
            </section>
          </div>

          <div className="landlord-overview-columns">
            <section
              aria-labelledby="landlord-vacancy-actions-heading"
              className="landlord-panel landlord-overview-panel"
            >
              <div className="landlord-overview-panel-heading">
                <div>
                  <h3 id="landlord-vacancy-actions-heading">
                    Create and manage vacancies
                  </h3>
                  <p>
                    Create vacancies for eligible rooms and manage their
                    lifecycle in the Vacancies workspace.
                  </p>
                </div>
              </div>
              <button
                className="secondary-button"
                onClick={() => openWorkspace("vacancies")}
                type="button"
              >
                Go to vacancies
              </button>
            </section>

            <section
              aria-labelledby="landlord-enquiry-pipeline-heading"
              className="landlord-panel landlord-overview-panel"
            >
              <div className="landlord-overview-panel-heading">
                <div>
                  <h3 id="landlord-enquiry-pipeline-heading">
                    Enquiry pipeline
                  </h3>
                  <p>Counts use the existing lead lifecycle statuses.</p>
                </div>
                <button
                  className="secondary-button"
                  onClick={() => openWorkspace("leads")}
                  type="button"
                >
                  Open lead pipeline
                </button>
              </div>
              {isLoadingOverviewLeads ? (
                <p role="status">Loading lead pipeline...</p>
              ) : overviewLeadError !== null ? (
                <p className="landlord-empty-state">
                  Pipeline stages are unavailable until lead data loads.
                </p>
              ) : overviewLeadSummary !== null ? (
                <dl className="landlord-overview-pipeline">
                  {(
                    [
                      ["new", "New"],
                      ["contacted", "Contact initiated"],
                      ["viewing_scheduled", "Viewing arranged"],
                      ["viewing_completed", "Viewing completed"],
                      ["interested", "Offer / decision pending"],
                      ["rented", "Rented"],
                      ["unsuccessful", "Closed"],
                    ] as const
                  ).map(([key, label]) => (
                    <div key={key}>
                      <dt>{label}</dt>
                      <dd>{overviewLeadSummary.stages[key]}</dd>
                    </div>
                  ))}
                </dl>
              ) : null}
            </section>
          </div>

          <section
            aria-labelledby="landlord-business-account-heading"
            className="landlord-panel landlord-overview-account"
          >
            <div className="landlord-overview-panel-heading">
              <div>
                <h3 id="landlord-business-account-heading">
                  Account and business management
                </h3>
                <p>Verification is optional and reviewed by the trust team.</p>
              </div>
            </div>
            <div className="landlord-overview-account-grid">
              <div>
                <span>Verification status</span>
                <strong>
                  {isLoadingTrust
                    ? "Loading..."
                    : trustError !== null
                      ? "Unavailable"
                      : trustStatus === undefined
                        ? "Not started"
                        : trustStatus.replaceAll("_", " ")}
                </strong>
                {trustError !== null && (
                  <p className="landlord-account-status-error">
                    {trustError}
                  </p>
                )}
                <AppLink
                  className="landlord-overview-text-link"
                  href="/landlord/trust"
                  onNavigate={onNavigate}
                >
                  Open verification centre →
                </AppLink>
              </div>
              <div>
                <span>Subscription and payments</span>
                <strong>Not available in this portal</strong>
                <p>
                  Subscription, payment, and renewal records are not currently
                  provided by the platform.
                </p>
              </div>
              <div>
                <span>Account actions</span>
                <strong>Profile and communications</strong>
                <button
                  className="landlord-overview-text-link"
                  onClick={() => openWorkspace("account")}
                  type="button"
                >
                  Manage account settings →
                </button>
              </div>
            </div>
          </section>
        </section>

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
            accessToken={accessToken}
            listings={listings}
          />
        )}

        {activeView === "performance" && (
          <LandlordPerformanceAnalyticsPanel
            accessToken={accessToken}
            listings={listings}
          />
        )}

        <section
          aria-labelledby="landlord-account-heading"
          className="landlord-panel landlord-account-panel"
          hidden={activeView !== "account"}
        >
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
            href="/conversations"
            onNavigate={onNavigate}
          >
            Manage conversations and WhatsApp relay settings
          </AppLink>
        </section>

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
        {activeView === "vacancies" && (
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
            openFocusedMatches={notificationVacancyId !== null}
            onViewRegisteredInterest={() => openWorkspace("future")}
            onVacancyChanged={refreshAfterVacancyChange}
            refreshVersion={vacancyRefreshVersion}
          />
        )}

        <div
          className="landlord-dashboard-grid"
          hidden={
            activeView === "overview" ||
            activeView === "leads" ||
            activeView === "vacancies"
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
            {duplicating && appliedSource !== null && <p className="landlord-form-hint">Enter a new title, area, advertised address and date for this room.</p>}
            <fieldset className="advertisement-form-fields" disabled={duplicating && (appliedSource === null || duplicateSave.locked)}>
            <h3 className="editor-section-title">1. Introduce your room</h3>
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
            <h3 className="editor-section-title">2. Location, price &amp; availability</h3>
            <div className="landlord-form-grid">
              <label>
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
                  {duplicating ? "Choose an existing area from the suggestions."
                    : "If your area is not suggested, enter its name and it will be saved with your room."}
                </small>
              </label>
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
                Monthly rent (R)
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
              <label>
                Address (shown to renters)
                <input
                  autoComplete="street-address"
                  maxLength={255}
                  onChange={(event) => updateAddress(event.currentTarget.value)}
                  placeholder="Enter the address for your room"
                  required
                  value={form.address}
                />
                {duplicating && <small>The advertised address will be visible to renters once the advertisement is published.</small>}
              </label>
              {(!duplicating || showTargetMap) && <label>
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
                {duplicating && <small>This date is advertised on the listing. It does not create a vacancy.</small>}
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
            {duplicating && <button className="secondary-button advertisement-map-toggle" type="button"
              aria-expanded={showTargetMap} onClick={() => setShowTargetMap((current) => !current)}>
              {showTargetMap ? "Hide map options" : "Add a map location (optional)"}
            </button>}
            {(!duplicating || showTargetMap) && <div className="landlord-location-picker">
              <h3>Room location preview</h3>
              <p>
                Your exact pin is private. Public room details will show only
                an approximate location.
              </p>
              <p>
                Drag the pin to adjust its location. Moving it clears the
                selected Google Place ID and saves the adjusted coordinates.
              </p>
              <RoomMap
                draggable={!duplicateSave.locked}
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
            {duplicating && <label className="advertisement-suggestion-confirmation">
              <input type="checkbox" checked={reviewedSuggestions} onChange={(event) => setReviewedSuggestions(event.target.checked)} />
              <span>I reviewed the suggested details for this room, including its description for room-specific claims, personal information and verification or approval claims.</span>
            </label>}
            <div className="landlord-form-actions">
              <button
                className="primary-button landlord-form-submit"
                disabled={isSaving || (duplicating && !sourceReviewed)}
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
              <h2 id="my-listings-heading">Room inventory</h2>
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
              You do not have any rooms yet. Choose Add a new room to create
              your first draft.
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
              {(activeView === "overview" ? filteredListings.slice(0, 3) : filteredListings).map((listing) => (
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
                          onClick={() => {
                            if (
                              window.confirm(
                                `Close “${listing.title}”? The room will no longer appear in public search and cannot be edited.`,
                              )
                            ) {
                              void handleListingAction(
                                listing.listing_id,
                                withdrawListing,
                                "Your room was closed.",
                              );
                            }
                          }}
                          type="button"
                        >
                          Close room
                        </button>
                      </>
                    )}
                  </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        {activeView === "overview" && filteredListings.length > 3 && (
          <button className="secondary-button" type="button" onClick={() => openWorkspace("listings")}>View all {filteredListings.length} rooms &rarr;</button>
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
