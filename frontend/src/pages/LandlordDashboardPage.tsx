import { useEffect, useState } from "react";
import type { FormEvent, ChangeEvent } from "react";

import {
  createListing,
  getAmenities,
  getAreas,
  getReceivedContactRequests,
  getMyListings,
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
import "./LandlordDashboardPage.css";

type LandlordDashboardPageProps = {
  accessToken: string;
  onNavigate: (path: string) => void;
  onProfileUpdated: (profile: UserProfile) => void;
  profile: UserProfile;
  onSignOut: () => void;
};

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

const roomTypes: Array<{
  value: ListingCreateRequest["room_type"];
  label: string;
}> = [
  { value: "single_room", label: "Single room" },
  { value: "shared_room", label: "Shared room" },
  { value: "bachelor_flat", label: "Bachelor flat" },
  { value: "self_contained", label: "Self-contained" },
];

function isRoomType(value: string): value is ListingCreateRequest["room_type"] {
  return roomTypes.some((roomType) => roomType.value === value);
}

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
}: LandlordDashboardPageProps) {
  const [activeView, setActiveView] = useState<DashboardView>("overview");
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

  function openWorkspace(view: DashboardView): void {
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
    let active = true;

    async function loadDashboard(): Promise<void> {
      try {
        const [myListings, availableAmenities] = await Promise.all([
          getMyListings(accessToken),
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
  }, [accessToken]);

  useEffect(() => {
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
  }, [accessToken, overviewRefreshVersion]);

  useEffect(() => {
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
  }, [accessToken, overviewRefreshVersion]);

  useEffect(() => {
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
  }, [accessToken]);

  useEffect(() => {
    setAccountProfile(profile);
    setProfileForm({
      fullName: profile.full_name,
      businessName: profile.business_name ?? "",
    });
  }, [profile]);

  useEffect(() => {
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
  }, [accessToken]);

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
    setForm((current) => ({ ...current, [field]: value }));
  }

  function updateAddress(value: string): void {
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
    setForm((current) => ({
      ...current,
      googlePlaceId: null,
      latitude: point.latitude,
      longitude: point.longitude,
    }));
  }

  function startEditing(listing: Listing): void {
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
  }

  function cancelEditing(): void {
    setMapSearchAddress("");
    setEditingListingId(null);
    setForm(emptyForm);
    setActiveView("listings");
    setErrorMessage(null);
    setNotice(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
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
      const payload: ListingCreateRequest = {
        area_id: area.area_id,
        title: form.title,
        description: form.description,
        room_type: form.roomType,
        monthly_rent: form.monthlyRent,
        deposit_amount: form.depositAmount,
        address: form.address,
        google_place_id: form.googlePlaceId,
        latitude: form.googlePlaceId === null ? form.latitude : null,
        longitude: form.googlePlaceId === null ? form.longitude : null,
        date_available: form.dateAvailable,
        amenities: form.amenities,
      };

      if (editingListingId === null) {
        await createListing(accessToken, payload);
        setNotice("Your listing was saved as a draft.");
      } else {
        await updateListing(accessToken, editingListingId, payload);
        setNotice("Your changes were saved as a draft.");
      }
      setEditingListingId(null);
      setForm(emptyForm);
      setMapSearchAddress("");
      await refreshListings();
      setActiveView("listings");
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsSaving(false);
    }
  }

  function startMarkVacant(listing: Listing): void {
    setEditingVacancyRecord(null);
    setVacancyListing(listing);
    setVacancyAvailabilityDate(listing.date_available);
    setVacancyRent(String(listing.monthly_rent));
    setVacancyOpenImmediately(false);
    setErrorMessage(null);
    setNotice(null);
  }

  function startEditingVacancy(vacancy: Vacancy): void {
    const listing = listings.find(
      (item) => item.listing_id === vacancy.listing_id,
    );
    if (listing === undefined) {
      setErrorMessage("The room for this vacancy could not be loaded.");
      return;
    }
    setEditingVacancyRecord(vacancy);
    setVacancyListing(listing);
    setVacancyAvailabilityDate(vacancy.availability_date);
    setVacancyRent(String(vacancy.monthly_rent));
    setVacancyOpenImmediately(false);
    setErrorMessage(null);
    setNotice(null);
  }

  function closeMarkVacant(): void {
    if (isSavingVacancy) {
      return;
    }
    setVacancyListing(null);
    setEditingVacancyRecord(null);
  }

  async function handleVacancySubmit(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault();
    if (vacancyListing === null) {
      return;
    }
    if (vacancyAvailabilityDate.trim() === "") {
      setErrorMessage("Enter the expected vacancy availability date.");
      return;
    }
    const rent = Number(vacancyRent);
    if (!Number.isFinite(rent) || rent <= 0) {
      setErrorMessage("Enter a valid monthly rent greater than zero.");
      return;
    }

    setIsSavingVacancy(true);
    setErrorMessage(null);
    setNotice(null);
    try {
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
        let finalVacancy: Vacancy = vacancy;
        if (vacancyOpenImmediately) {
          finalVacancy = await openVacancy(accessToken, vacancy.vacancy_id);
        }
        successMessage =
          finalVacancy.status === "open"
            ? "The vacancy is open."
            : "The vacancy was created as Upcoming.";
      }
      setVacancyListing(null);
      setEditingVacancyRecord(null);
      setNotice(successMessage);
      setVacancyRefreshVersion((version) => version + 1);
      setOverviewRefreshVersion((version) => version + 1);
      await refreshListings();
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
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
        ? "The listing is marked as available."
        : `The listing is marked as ${availabilityStatus}.`,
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
  const activeVacancyListingIds = new Set(
    overviewVacancies
      .filter((vacancy) =>
        ["upcoming", "open", "paused"].includes(vacancy.status),
      )
      .map((vacancy) => vacancy.listing_id),
  );
  const availableForVacancy = listings
    .filter(
      (listing) =>
        listing.status === "active" &&
        !activeVacancyListingIds.has(listing.listing_id),
    )
    .slice(0, 3);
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
  return (
    <main className="page-shell landlord-page" data-view={activeView}>
      {vacancyListing !== null && (
        <div
          aria-labelledby="vacancy-dialog-heading"
          aria-modal="true"
          className="vacancy-modal-backdrop"
          role="dialog"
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
                    ? "Mark room vacant"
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
            <form className="vacancy-form" onSubmit={handleVacancySubmit}>
              <label>
                Expected availability date
                <input
                  min={new Date().toISOString().slice(0, 10)}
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
              {editingVacancyRecord === null && (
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
                  disabled={isSavingVacancy}
                  type="submit"
                >
                  {isSavingVacancy
                    ? editingVacancyRecord === null
                      ? "Creating vacancy..."
                      : "Saving changes..."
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
          <p className="landlord-nav-label">WORKSPACE</p>
          <button
            type="button"
            aria-label="Dashboard"
            title="Dashboard"
            className={activeView === "overview" ? "active" : ""}
            aria-current={activeView === "overview" ? "page" : undefined}
            onClick={() => openWorkspace("overview")}
          >
            <span aria-hidden="true">▦</span> Dashboard
          </button>
          <p className="landlord-nav-label">ROOMS &amp; AVAILABILITY</p>
          <button
            type="button"
            aria-label="Listings"
            title="Listings"
            className={activeView === "listings" ? "active" : ""}
            aria-current={activeView === "listings" ? "page" : undefined}
            onClick={() => openWorkspace("listings")}
          >
            <span aria-hidden="true">⌂</span> Listings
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
            aria-label={
              pendingRequestCount > 0
                ? `Inquiries, ${pendingRequestCount} pending`
                : "Inquiries"
            }
            title={
              pendingRequestCount > 0
                ? `Inquiries, ${pendingRequestCount} pending`
                : "Inquiries"
            }
            className={activeView === "enquiries" ? "active" : ""}
            aria-current={activeView === "enquiries" ? "page" : undefined}
            onClick={() => openWorkspace("enquiries")}
          >
            <span aria-hidden="true">◷</span> Inquiries
            {pendingRequestCount > 0 && (
              <span className="landlord-nav-count">{pendingRequestCount}</span>
            )}
          </button>
          <button
            type="button"
            aria-label="Leads and rentals"
            title="Leads and rentals"
            className={activeView === "leads" ? "active" : ""}
            aria-current={activeView === "leads" ? "page" : undefined}
            onClick={() => openWorkspace("leads")}
          >
            <span aria-hidden="true">↗</span> Leads &amp; rentals
          </button>
          <button
            type="button"
            aria-label="Future interest"
            title="Future interest"
            className={activeView === "future" ? "active" : ""}
            aria-current={activeView === "future" ? "page" : undefined}
            onClick={() => openWorkspace("future")}
          >
            <span aria-hidden="true">⌁</span> Future interest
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
            aria-label="Trust verification"
            title="Trust verification"
            href="/landlord/trust"
            onNavigate={onNavigate}
          >
            <span aria-hidden="true">✓</span> Trust verification
          </AppLink>
          <button
            type="button"
            aria-label="Account"
            title="Account"
            className={activeView === "account" ? "active" : ""}
            aria-current={activeView === "account" ? "page" : undefined}
            onClick={() => openWorkspace("account")}
          >
            <span aria-hidden="true">◉</span> Account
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
        <header className="landlord-header">
          <div className="landlord-welcome">
            <span aria-hidden="true" className="landlord-welcome-avatar">
              {landlordInitials}
            </span>
            <p className="eyebrow">LANDLORD WORKSPACE</p>
            <h1>
              {activeView === "overview"
                ? `Good day, ${accountProfile.full_name.trim().split(/\s+/)[0]}`
                : ({
                    listings: "Your listings",
                    vacancies: "Vacancy management",
                    enquiries: "Tenant enquiries",
                    leads: "Leads & rentals",
                    future: "Future rental interests",
                    performance: "Listing performance",
                    account: "Account settings",
                    editor:
                      editingListingId === null
                        ? "Create a listing"
                        : "Edit listing",
                  } satisfies Record<Exclude<DashboardView, "overview">, string>)[
                    activeView
                  ]}
            </h1>
            <p>Manage your properties and keep up with tenant enquiries.</p>
          </div>
          <div className="landlord-header-tools">
            <label className="landlord-global-search">
              <span aria-hidden="true">⌕</span>
              <input
                aria-label="Search your listings"
                onChange={(event) => setListingSearch(event.target.value)}
                placeholder="Search your listings..."
                type="search"
                value={listingSearch}
              />
            </label>
            <span
              aria-label={`${pendingRequestCount} pending inquiries`}
              className="landlord-notification"
              title={`${pendingRequestCount} pending inquiries`}
            >
              ♧
              {pendingRequestCount > 0 && (
                <span aria-hidden="true" className="landlord-notification-dot" />
              )}
            </span>
            <button
              className="primary-button landlord-add-listing"
              onClick={() =>
                { setEditingListingId(null); setForm(emptyForm); setMapSearchAddress(""); setActiveView("editor"); }
              }
              type="button"
            >
              <span aria-hidden="true">+</span> Add a new listing
            </button>
          </div>
        </header>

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
                No vacancy records yet. Start by creating a vacancy for an
                existing active room below.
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
              aria-labelledby="landlord-create-vacancy-heading"
              className="landlord-panel landlord-overview-panel"
            >
              <div className="landlord-overview-panel-heading">
                <div>
                  <h3 id="landlord-create-vacancy-heading">
                    Create a vacancy for an existing room
                  </h3>
                  <p>
                    Choose an active room without an upcoming, open, or paused
                    vacancy.
                  </p>
                </div>
              </div>
              {overviewVacancyError !== null ? (
                <p className="landlord-empty-state">
                  Eligible rooms are unavailable until vacancy data loads.{" "}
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
              ) : isLoading || isLoadingOverviewVacancies ? (
                <p role="status">Loading eligible rooms...</p>
              ) : availableForVacancy.length === 0 ? (
                <p className="landlord-empty-state">
                  No active rooms are currently available to start a new
                  vacancy. Manage your listings or review existing vacancies.
                </p>
              ) : (
                <ul className="landlord-overview-room-list">
                  {availableForVacancy.map((listing) => (
                    <li key={listing.listing_id}>
                      <div>
                        <strong>{listing.title}</strong>
                        <span>
                          {listing.area_name ?? "Area unavailable"}
                          {" · "}
                          {formatRent(listing.monthly_rent)} / month
                        </span>
                        <small>
                          Room availability:{" "}
                          {listing.availability_status ?? "available"} ·
                          Available {formatListingDate(listing.date_available)}
                        </small>
                      </div>
                      <button
                        className="secondary-button"
                        onClick={() => startMarkVacant(listing)}
                        type="button"
                      >
                        Create vacancy
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <button
                className="landlord-overview-text-link"
                onClick={() => openWorkspace("vacancies")}
                type="button"
              >
                View all vacancy statuses and actions →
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
        {notice !== null && (
          <p className="message message-success" role="status">
            {notice}
          </p>
        )}

        {activeView === "overview" && !isLoading && (
          <RentalInterestNotificationsPanel
            accessToken={accessToken}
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
          <h2 id="landlord-account-heading">Account settings</h2>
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
            Manage messages and WhatsApp preferences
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
            focusVacancyId={notificationVacancyId}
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
              <h2 id="contact-requests-heading">Recent inquiries</h2>
              <p className="landlord-panel-subtitle">
                Messages from prospective tenants
              </p>
            </div>
            <button
              aria-label="Refresh inquiries"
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
                            `Listing #${contactRequest.listing_id}`}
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
        {activeView === "editor" && <section
          className="landlord-panel landlord-form-panel"
          aria-labelledby="listing-form-heading"
          id="listing-form"
        >
          <div className="landlord-section-heading">
            <div>
              <p className="landlord-section-eyebrow">PROPERTY MANAGEMENT</p>
              <h2 id="listing-form-heading">
                {editingListingId === null ? "Create a listing" : "Edit listing"}
              </h2>
            </div>
            <button className="secondary-button" type="button" onClick={cancelEditing}>Back to listings</button>
            <span className="landlord-form-hint">
              {editingListingId === null
                ? "New listings start as drafts"
                : `Editing listing #${editingListingId}`}
            </span>
          </div>
          <form className="landlord-form" onSubmit={handleSubmit}>
            <h3 className="editor-section-title">1. Introduce your room</h3>
            <label>
              Listing title
              <input
                maxLength={150}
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
                  If your area is not suggested, enter its name and it will be
                  saved with your listing.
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
                  placeholder="Enter the address for your listing"
                  required
                  value={form.address}
                />
              </label>
              <label>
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
              </label>
              <label>
                Available from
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
                Area suggestions could not be loaded: {areaSearchError} You can
                still enter any area name.
              </p>
            )}
            <div className="landlord-location-picker">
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
                draggable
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
            </div>
            <fieldset className="landlord-amenities">
              <legend>Amenities</legend>
              {amenities.map((amenity) => (
                <label key={amenity.amenity_id}>
                  <input
                    checked={form.amenities.includes(amenity.name)}
                    onChange={(event) => {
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
            <div className="landlord-form-actions">
              <button
                className="primary-button landlord-form-submit"
                disabled={isSaving}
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
          </form>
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
              <h2 id="my-listings-heading">Manage listings</h2>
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

          {isLoading && <p role="status">Loading your listings...</p>}
          {!isLoading && listings.length === 0 && (
            <p className="landlord-empty-state">
              You do not have any listings yet. Choose Add a new listing to create
              your first draft.
            </p>
          )}
          {!isLoading &&
            listings.length > 0 &&
            filteredListings.length === 0 && (
              <p className="landlord-empty-state">
                No listings match “{listingSearch}”. Try another search.
              </p>
            )}
          {!isLoading && filteredListings.length > 0 && (
            <ul className="landlord-list">
              {(activeView === "overview" ? filteredListings.slice(0, 3) : filteredListings).map((listing) => (
                <li className="landlord-listing" key={listing.listing_id}>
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
                      <small>Room listing</small>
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
                        <p>This listing has not been confirmed in over 30 days.</p>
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
                                "Your listing was submitted for moderation.",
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
                                `Close “${listing.title}”? It will no longer appear in public search and cannot be edited.`,
                              )
                            ) {
                              void handleListingAction(
                                listing.listing_id,
                                withdrawListing,
                                "Your listing was closed.",
                              );
                            }
                          }}
                          type="button"
                        >
                          Close listing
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
          <button className="secondary-button" type="button" onClick={() => openWorkspace("listings")}>View all {filteredListings.length} listings &rarr;</button>
        )}
        </section>
          </div>
        </div>

        <footer className="landlord-footer">
          <span>Room Rentals landlord workspace</span>
        </footer>
      </section>
    </main>
  );
}
