import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";

import {
  ApiError,
  getMyProfile,
  login,
  registerAccount,
  type UserProfile,
} from "./api";
import AppLink from "./components/AppLink";
import type { DashboardRole } from "./pages/DashboardPage";
import { advertisedRoomId, draftListingId, matchDuplicateAdvertisement, matchFocusedVacancyPath, matchInventoryPath } from "./pages/inventoryRoutes";
import "./App.css";

const AssistantWidget = lazy(() => import("./components/AssistantWidget"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const AdminReportsPage = lazy(() => import("./pages/AdminReportsPage"));
const AdminLeadDisputesPage = lazy(() => import("./pages/AdminLeadDisputesPage"));
const AdminTrustDashboardPage = lazy(() => import("./pages/AdminTrustDashboardPage"));
const AdminModerationDashboardPage = lazy(() => import("./pages/AdminModerationDashboardPage"));
const AdminOperationsDashboardPage = lazy(() => import("./pages/AdminOperationsDashboardPage"));
const AdminMarketplaceAnalyticsPage = lazy(() => import("./pages/AdminMarketplaceAnalyticsPage"));
const AdminUsersPage = lazy(() => import("./pages/AdminUsersPage"));
const AdminVacanciesPage = lazy(() => import("./pages/AdminVacanciesPage"));
const AdminAuditEventsPage = lazy(() => import("./pages/AdminAuditEventsPage"));
const AdminSupportCasesPage = lazy(() => import("./pages/AdminSupportCasesPage"));
const AdminAbuseIndicatorsPage = lazy(() => import("./pages/AdminAbuseIndicatorsPage"));
const AdminNotificationOperationsPanel = lazy(() => import("./components/AdminNotificationOperationsPanel"));
const ConversationsPage = lazy(() => import("./pages/ConversationsPage"));
const TenantWorkspace = lazy(() => import("./components/TenantWorkspace"));
const LandlordWorkspace = lazy(() => import("./components/LandlordWorkspace"));
const LandlordDashboardPage = lazy(() => import("./pages/LandlordDashboardPage"));
const LandlordTrustPage = lazy(() => import("./pages/LandlordTrustPage"));
const ListingDetailsPage = lazy(() => import("./pages/ListingDetailsPage"));
const ListingsPage = lazy(() => import("./pages/ListingsPage"));
const TenantReportsPage = lazy(() => import("./pages/TenantReportsPage"));
const SupportCasesPage = lazy(() => import("./pages/SupportCasesPage"));

type AuthMode = "login" | "register";
type RegistrationRole = "tenant" | "landlord";
type FormFields = {
  fullName: string;
  phoneNo: string;
  email: string;
  password: string;
  businessName: string;
};

const AUTH_TOKEN_STORAGE_KEY = "room-rental-access-token";

const emptyForm: FormFields = {
  fullName: "",
  phoneNo: "",
  email: "",
  password: "",
  businessName: "",
};

function getDashboardRole(roles: string[]): DashboardRole {
  if (roles.includes("admin")) {
    return "admin";
  }
  if (roles.includes("landlord")) {
    return "landlord";
  }
  if (roles.includes("tenant")) {
    return "tenant";
  }

  throw new Error("Your account has no supported role. Please contact support.");
}

function getTenantReturnPath(): string | null {
  const params = new URLSearchParams(window.location.search);
  const raw = params.get("returnTo") ?? window.location.pathname + window.location.search;
  if (!raw.startsWith("/") || raw.startsWith("//")) return null;
  try {
    const destination = new URL(raw, window.location.origin);
    if (destination.origin !== window.location.origin) return null;
    if (!/^(?:\/|\/listings\/[1-9]\d*\/?|\/tenant(?:\/trust|\/reports(?:\/[1-9]\d*)?)?|\/conversations|\/support)$/.test(destination.pathname)) return null;
    const proof = destination.pathname.startsWith("/listings/")
      ? new URLSearchParams(window.location.hash.slice(1)).get("match-review") : null;
    return destination.pathname + destination.search + (proof === null ? "" : "#match-review=" + encodeURIComponent(proof));
  } catch {
    return null;
  }
}

function tenantAuthenticationLink(mode: "login" | "register", returnTo: string | null): string {
  if (returnTo === null) return "/" + mode;
  const [path, fragment] = returnTo.split("#", 2);
  return "/" + mode + "?returnTo=" + encodeURIComponent(path) + (fragment ? "#" + fragment : "");
}

const landlordSections = ["overview", "listings", "vacancies", "enquiries", "leads", "matches", "future", "performance", "account", "more"] as const;

function landlordSection(pathname: string, hash: string) {
  if (/^\/landlord\/rooms\/?$/.test(pathname)) return "listings";
  if (/^\/landlord\/vacancies\/?$/.test(pathname)) return "vacancies";
  return landlordSections.find((section) => hash === "#" + section) ?? "overview";
}

function isLandlordDestination(input: string): boolean {
  if (!input.startsWith("/") || input.startsWith("//")) return false;
  try {
    const destination = new URL(input, window.location.origin);
    if (destination.origin !== window.location.origin) return false;
    const path = destination.pathname;
    const inventory = matchInventoryPath(path);
    return path === "/landlord" || path === "/landlord/trust" || path === "/conversations" || path === "/support"
      || (inventory !== null && inventory.kind !== "missing") || advertisedRoomId(path) !== null
      || matchDuplicateAdvertisement(path) !== null || draftListingId(path) !== null || matchFocusedVacancyPath(path) !== null
      || /^\/landlord\/(rooms|vacancies)\/?$/.test(path);
  } catch {
    return false;
  }
}

function App() {
  const [location, setLocation] = useState(window.location.href);
  const { pathname, search, hash } = new URL(location);
  const [mode, setMode] = useState<AuthMode>(
    window.location.pathname === "/register" ? "register" : "login",
  );
  const [registrationRole, setRegistrationRole] =
    useState<RegistrationRole>("tenant");
  const [fields, setFields] = useState<FormFields>(emptyForm);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [isAuthReady, setIsAuthReady] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [sessionRestoreError, setSessionRestoreError] = useState<string | null>(
    null,
  );
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [restoreAttempt, setRestoreAttempt] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const submitInFlight = useRef(false);
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    let isCurrent = true;

    async function restoreSession() {
      setIsAuthReady(false);
      setSessionRestoreError(null);
      setSessionNotice(null);

      let savedToken: string | null;
      try {
        savedToken = window.sessionStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
      } catch {
        if (isCurrent) {
          setSessionRestoreError(
            "Browser session storage is unavailable. Enable it and sign in again.",
          );
          setIsAuthReady(true);
        }
        return;
      }

      if (!savedToken) {
        if (isCurrent) {
          setIsAuthReady(true);
        }
        return;
      }

      try {
        const restoredProfile = await getMyProfile(savedToken);
        getDashboardRole(restoredProfile.roles);
        if (isCurrent) {
          setAccessToken(savedToken);
          setProfile(restoredProfile);
        }
      } catch (error: unknown) {
        if (!isCurrent) {
          return;
        }

        if (error instanceof ApiError && error.statusCode === 401) {
          try {
            window.sessionStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
            setSessionNotice("Your session expired. Please sign in again.");
          } catch {
            setSessionRestoreError(
              "Your session expired, but browser storage could not be cleared. Please close this tab after signing in again.",
            );
          }
        } else {
          setSessionRestoreError(
            error instanceof Error
              ? `We couldn't verify your saved session: ${error.message}`
              : "We couldn't verify your saved session. Check your connection and try again.",
          );
        }
      } finally {
        if (isCurrent) {
          setIsAuthReady(true);
        }
      }
    }

    void restoreSession();
    return () => {
      isCurrent = false;
    };
  }, [restoreAttempt]);

  useEffect(() => {
    function syncPathname() {
      setLocation(window.location.href);
      setMode(window.location.pathname === "/register" ? "register" : "login");
    }

    window.addEventListener("popstate", syncPathname);
    window.addEventListener("hashchange", syncPathname);
    return () => {
      window.removeEventListener("popstate", syncPathname);
      window.removeEventListener("hashchange", syncPathname);
    };
  }, []);

  function navigate(path: string) {
    const destination = new URL(path, window.location.href);
    if (destination.origin !== window.location.origin) {
      window.location.assign(destination.href);
      return;
    }
    window.history.pushState(null, "", destination.href);
    setLocation(destination.href);
    setMode(destination.pathname === "/register" ? "register" : "login");
    window.scrollTo({ top: 0 });
  }

  function renderLandlordWorkspace(page: ReactNode) {
    if (profile === null || accessToken === null) return page;
    return (
      <LandlordWorkspace key={profile.user_id + ":" + accessToken} pathname={pathname} search={search} hash={hash}
        name={profile.full_name} onNavigate={navigate} onSignOut={handleSignOut}
        assistant={profile.roles.includes("admin") ? undefined : <Suspense fallback={null}>
          <AssistantWidget accessToken={accessToken} onNavigate={navigate} role="landlord" placement="header" />
        </Suspense>}>
        {page}
      </LandlordWorkspace>
    );
  }

  function renderTenantWorkspace(page: ReactNode) {
    if (profile === null || accessToken === null || !profile.roles.includes("tenant")) return page;
    return (
      <TenantWorkspace key={profile.user_id + ":" + accessToken} pathname={pathname} search={search} onNavigate={navigate}
        onSignOut={handleSignOut} assistant={profile.roles.includes("admin") ? null : <Suspense fallback={null}>
          <AssistantWidget accessToken={accessToken} onNavigate={navigate} role="tenant" placement="header" />
        </Suspense>}>
        {page}
      </TenantWorkspace>
    );
  }

  function updateField(field: keyof FormFields, value: string) {
    setFields((currentFields) => ({ ...currentFields, [field]: value }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitInFlight.current) return;
    submitInFlight.current = true;
    setErrorMessage(null);
    setSessionRestoreError(null);
    setSessionNotice(null);
    setNotice(null);
    setIsSubmitting(true);

    try {
      if (mode === "register") {
        const returnPath = getTenantReturnPath();
        await registerAccount({
          full_name: fields.fullName,
          phone_no: fields.phoneNo,
          email: fields.email,
          password: fields.password,
          role: registrationRole,
          ...(registrationRole === "landlord" && fields.businessName.trim()
            ? { business_name: fields.businessName }
            : {}),
        });
        setMode("login");
        setRegistrationRole("tenant");
        setFields((currentFields) => ({
          ...emptyForm,
          email: currentFields.email,
        }));
        navigate(
          returnPath === null
            ? "/login"
            : tenantAuthenticationLink("login", returnPath),
        );
        setNotice("Your account is ready. Sign in with your new credentials.");
        return;
      }

      const tokenResponse = await login({
        email: fields.email,
        password: fields.password,
      });
      const currentProfile = await getMyProfile(tokenResponse.access_token);
      const dashboardRole = getDashboardRole(currentProfile.roles);
      window.sessionStorage.setItem(
        AUTH_TOKEN_STORAGE_KEY,
        tokenResponse.access_token,
      );
      setAccessToken(tokenResponse.access_token);
      setProfile(currentProfile);
      setFields(emptyForm);
      setShowPassword(false);
      setSessionRestoreError(null);
      setSessionNotice(null);
      const returnPath = getTenantReturnPath();
      const landlordReturn = new URLSearchParams(window.location.search).get("returnTo") ?? pathname + search + hash;
      if (currentProfile.roles.includes("landlord") && isLandlordDestination(landlordReturn)) {
        navigate(landlordReturn);
      } else {
        navigate(
          currentProfile.roles.includes("tenant") && returnPath !== null
            ? returnPath
            : `/${dashboardRole}`,
        );
      }
    } catch (error: unknown) {
      setErrorMessage(
        error instanceof Error
          ? error.message
          : "We could not complete your request. Please try again.",
      );
    } finally {
      submitInFlight.current = false;
      setIsSubmitting(false);
    }
  }

  function handleSignOut() {
    clearSession("/");
  }

  function clearSession(nextPath: string) {
    let storageError: string | null = null;
    try {
      window.sessionStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    } catch {
      storageError =
        "The saved session could not be cleared from this tab. Close this tab to discard it.";
    }

    setAccessToken(null);
    setProfile(null);
    setFields(emptyForm);
    setErrorMessage(storageError);
    setSessionRestoreError(null);
    setSessionNotice(null);
    setNotice(null);
    navigate(storageError === null ? nextPath : "/login");
  }

  function retrySessionRestore() {
    setSessionRestoreError(null);
    setSessionNotice(null);
    setRestoreAttempt((attempt) => attempt + 1);
  }

  const listingMatch = pathname.match(/^\/listings\/(\d+)\/?$/);
  if (listingMatch !== null) {
    const listingId = Number(listingMatch[1]);
    const rawExposureId = new URLSearchParams(search).get("match_exposure_id");
    const parsedExposureId =
      rawExposureId !== null && /^\d+$/.test(rawExposureId)
        ? Number(rawExposureId)
        : null;
    if (Number.isSafeInteger(listingId) && listingId > 0) {
      const browse = new URLSearchParams(search).get("browse");
      const browsePath = browse && /^\/(?:\?[^#]*)?$/.test(browse) ? browse : "/";
      const signInPath = tenantAuthenticationLink("login", pathname + search + hash);
      const page = (
        <ListingDetailsPage
          key={listingId + ":" + (accessToken ?? "anonymous")}
          browsePath={browsePath}
          signInPath={signInPath}
          accessToken={
            profile?.roles.includes("tenant") === true ? accessToken : null
          }
          isAuthReady={isAuthReady}
          isAuthenticated={profile !== null}
          isTenant={profile?.roles.includes("tenant") === true}
          listingId={listingId}
          matchExposureId={
            parsedExposureId !== null &&
            Number.isSafeInteger(parsedExposureId) &&
            parsedExposureId > 0
              ? parsedExposureId
              : null
          }
          onNavigate={navigate}
          matchReview={new URLSearchParams(hash.slice(1)).get("match-review")}
          onReportListing={
            profile !== null &&
            accessToken !== null &&
            (profile.roles.includes("tenant") ||
              profile.roles.includes("landlord"))
              ? (id) => navigate(`/reports/${id}`)
              : undefined
          }
          onReportLandlord={
            profile !== null &&
            accessToken !== null &&
            (profile.roles.includes("tenant") ||
              profile.roles.includes("landlord"))
              ? (id) => navigate(`/reports/${id}?target=landlord`)
              : undefined
          }
          onRetrySessionRestore={retrySessionRestore}
          sessionNotice={sessionNotice}
          sessionRestoreError={sessionRestoreError}
        />
      );
      return profile?.roles.includes("tenant") ? renderTenantWorkspace(page) : page;
    }
  }

  if (profile !== null && /^\/landlord(?:\/|$)/.test(pathname) && !profile.roles.includes("landlord")) {
    return <main className="page-shell workspace-state">
      <h1>Landlord access required</h1>
      <p>This workspace is available to landlord accounts.</p>
      <AppLink href={"/" + getDashboardRole(profile.roles)} onNavigate={navigate}>Go to your dashboard</AppLink>
    </main>;
  }

  const tenantReportMatch = pathname.match(
    /^\/(?:tenant\/)?reports(?:\/(\d+))?\/?$/,
  );
  const reportQuery = new URLSearchParams(window.location.search);
  const requestedLeadId = Number(reportQuery.get("lead_id"));
  const initialLeadId =
    Number.isSafeInteger(requestedLeadId) && requestedLeadId > 0
      ? requestedLeadId
      : undefined;
  const requestedReportTarget = reportQuery.get("target");
  const initialReportTarget =
    requestedReportTarget === "landlord"
      ? "landlord"
      : requestedReportTarget === "lead" &&
          profile?.roles.includes("tenant") === true
        ? "lead"
        : "listing";
  if (
    tenantReportMatch !== null &&
    profile !== null &&
    accessToken !== null &&
    (profile.roles.includes("tenant") || profile.roles.includes("landlord"))
  ) {
    const page = (
      <TenantReportsPage
        accessToken={accessToken}
        initialLeadId={
          initialReportTarget === "lead" ? initialLeadId : undefined
        }
        initialListingId={
          tenantReportMatch[1] === undefined
            ? undefined
            : Number(tenantReportMatch[1])
        }
        initialTarget={initialReportTarget}
        onBackToDashboard={() =>
          navigate(
            profile.roles.includes("landlord") ? "/landlord" : "/tenant",
          )
        }
        profile={profile}
      />
    );
    return profile.roles.includes("landlord") ? renderLandlordWorkspace(page) : renderTenantWorkspace(page);
  }

  if (
    pathname === "/support" &&
    profile !== null &&
    accessToken !== null &&
    (profile.roles.includes("tenant") || profile.roles.includes("landlord"))
  ) {
    const page = (
      <SupportCasesPage
        accessToken={accessToken}
        onBack={() =>
          navigate(
            profile.roles.includes("landlord") ? "/landlord" : "/tenant",
          )
        }
        profile={profile}
      />
    );
    return profile.roles.includes("landlord") ? renderLandlordWorkspace(page) : renderTenantWorkspace(page);
  }

  if (
    pathname === "/admin/support" &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return (
      <AdminSupportCasesPage
        accessToken={accessToken}
        onBack={() => navigate("/admin")}
        profile={profile}
      />
    );
  }

  if (
    pathname === "/admin/abuse" &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return (
      <AdminAbuseIndicatorsPage
        accessToken={accessToken}
        onBack={() => navigate("/admin")}
        profile={profile}
      />
    );
  }

  if (
    pathname === "/admin/audit" &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return (
      <AdminAuditEventsPage
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
        onSignOut={handleSignOut}
        profile={profile}
      />
    );
  }

  if (
    pathname === "/admin/users" &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return (
      <AdminUsersPage
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
        onSignOut={handleSignOut}
        profile={profile}
      />
    );
  }

  if (
    pathname === "/admin/vacancies" &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return (
      <AdminVacanciesPage
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
        onSignOut={handleSignOut}
        profile={profile}
      />
    );
  }

  if (
    pathname === "/admin/notifications" &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return (
      <main className="page-shell">
        <section className="admin-accounts-page">
          <header className="admin-accounts-header">
            <div>
              <p className="eyebrow">ADMIN WORKSPACE · OPERATIONS</p>
              <h1>Notification operations</h1>
            </div>
            <button
              className="secondary-button"
              onClick={() => navigate("/admin")}
              type="button"
            >
              Operations home
            </button>
          </header>
          <AdminNotificationOperationsPanel accessToken={accessToken} />
        </section>
      </main>
    );
  }

  if (
    pathname === "/admin/analytics" &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return (
      <AdminMarketplaceAnalyticsPage
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
        onSignOut={handleSignOut}
      />
    );
  }

  if (
    pathname === "/admin/leads" &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return (
      <AdminLeadDisputesPage
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
        onSignOut={handleSignOut}
        profile={profile}
      />
    );
  }

  if (
    (pathname === "/admin/reports" || pathname === "/admin/listings") &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return pathname === "/admin/reports" ? (
      <AdminReportsPage
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
        onOpenLeadDisputes={() => navigate("/admin/leads")}
        onSignOut={handleSignOut}
        profile={profile}
      />
    ) : (
      <AdminModerationDashboardPage
        accessToken={accessToken}
        onOpenAdminHome={() => navigate("/admin")}
        onOpenLeads={() => navigate("/admin/leads")}
        onOpenNotifications={() => navigate("/admin/notifications")}
        onOpenReports={() => navigate("/admin/reports")}
        onOpenTrust={() => navigate("/admin/trust")}
        onOpenUsers={() => navigate("/admin/users")}
        onOpenVacancies={() => navigate("/admin/vacancies")}
        onSignOut={handleSignOut}
        profile={profile}
      />
    );
  }

  if (
    pathname === "/admin/trust" &&
    profile !== null &&
    accessToken !== null &&
    profile.roles.includes("admin")
  ) {
    return (
      <AdminTrustDashboardPage
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
        profile={profile}
      />
    );
  }

  if (
    (pathname === "/landlord/trust" || pathname === "/tenant/trust") &&
    profile !== null &&
    accessToken !== null &&
    (pathname === "/landlord/trust"
      ? profile.roles.includes("landlord")
      : profile.roles.includes("tenant"))
  ) {
    const workspaceRole = pathname.startsWith("/tenant/") ? "tenant" : "landlord";
    const page = (
      <LandlordTrustPage
        accessToken={accessToken}
        onBackToDashboard={() => navigate(`/${workspaceRole}`)}
        profile={profile}
        workspaceRole={workspaceRole}
      />
    );
    return workspaceRole === "landlord" ? renderLandlordWorkspace(page) : renderTenantWorkspace(page);
  }

  if (
    pathname === "/conversations" &&
    profile !== null &&
    accessToken !== null &&
    (profile.roles.includes("tenant") || profile.roles.includes("landlord"))
  ) {
    const page = (
      <ConversationsPage
        key={accessToken}
        accessToken={accessToken}
        locationSearch={search}
        onNavigate={navigate}
        onSignOut={handleSignOut}
        profile={profile}
      />
    );
    return profile.roles.includes("landlord") ? renderLandlordWorkspace(page) : renderTenantWorkspace(page);
  }

  if (pathname === "/") {
    const page = (
      <ListingsPage
        key={accessToken ?? "public"} locationSearch={search}
        accessToken={
          profile?.roles.includes("tenant") === true ? accessToken : null
        }
        isAuthReady={isAuthReady}
        onNavigate={navigate}
        onRetrySessionRestore={retrySessionRestore}
        onSignOut={handleSignOut}
        profile={profile}
        sessionNotice={sessionNotice}
        sessionRestoreError={sessionRestoreError}
      />
    );
    return profile?.roles.includes("tenant") ? renderTenantWorkspace(page) : page;
  }

  if (!isAuthReady) {
    return (
      <main className="page-shell">
        <p role="status">Checking your session…</p>
      </main>
    );
  }

  const inventoryView = matchInventoryPath(pathname);
  const duplicateAdvertisement = matchDuplicateAdvertisement(pathname);
  const selectedAdvertRoomId = duplicateAdvertisement?.roomId ?? advertisedRoomId(pathname);
  const selectedDraftId = draftListingId(pathname);
  const focusedVacancy = matchFocusedVacancyPath(pathname);
  const isRentalWorkspace = selectedAdvertRoomId !== null || selectedDraftId !== null || focusedVacancy !== null
    || /^\/landlord\/(rooms|vacancies)\/?$/.test(pathname);
  if (profile !== null && accessToken !== null && (inventoryView !== null || isRentalWorkspace || (
    pathname === "/landlord"
  ))) {
    const initialView = focusedVacancy !== null ? "vacancies" : selectedDraftId !== null ? "listings"
      : inventoryView === null ? landlordSection(pathname, hash) : "overview";
    return renderLandlordWorkspace(
      <LandlordDashboardPage
        key={profile.user_id + ":" + accessToken + ":" + (inventoryView === null ? pathname + ":" + search + ":" + hash : "inventory")}
        accessToken={accessToken}
        advertiseRoomId={selectedAdvertRoomId ?? undefined}
        duplicateAdvertisement={duplicateAdvertisement ?? undefined}
        draftToEditId={selectedDraftId ?? undefined}
        focusedVacancy={focusedVacancy ?? undefined}
        initialView={initialView}
        locationSearch={search}
        inventoryView={inventoryView ?? undefined}
        onNavigate={navigate}
        onProfileUpdated={setProfile}
        onSignOut={handleSignOut}
        onInventoryReauthenticate={() => clearSession("/login?expired=1&returnTo=" + encodeURIComponent(pathname + search + hash))}
        profile={profile}
      />,
    );
  }

  if (
    profile !== null &&
    accessToken !== null &&
    ["tenant", "admin"].includes(pathname.slice(1))
  ) {
    const dashboardRole = getDashboardRole(profile.roles);
    if (pathname === `/${dashboardRole}`) {
      if (dashboardRole === "admin") {
        return (
          <AdminOperationsDashboardPage
            accessToken={accessToken}
            onNavigate={navigate}
            onSignOut={handleSignOut}
            profile={profile}
          />
        );
      }

      return renderTenantWorkspace(
        <DashboardPage
          key={accessToken} locationSearch={search}
          accessToken={accessToken}
          onNavigate={navigate}
          onOpenReports={() => navigate("/tenant/reports")}
          onOpenSupport={() => navigate("/support")}
          onSignOut={handleSignOut}
          profile={profile}
          role={dashboardRole}
        />,
      );
    }
  }

  if (profile !== null && profile.roles.includes("landlord") && pathname.startsWith("/landlord/")) {
    return renderLandlordWorkspace(
      <main className="page-shell workspace-state">
        <h1>Workspace page not found</h1>
        <p>Check the address or return to your properties.</p>
        <AppLink href="/landlord/properties" onNavigate={navigate}>Go to properties</AppLink>
      </main>,
    );
  }

  const isRegistering = mode === "register";

  return (
    <main className="auth-shell">
      <aside className="auth-story">
        <AppLink className="modern-brand" href="/" onNavigate={navigate}>
          <span>R</span> Room Rentals
        </AppLink>
        <div>
          <p className="eyebrow">A SPACE FOR YOUR NEXT CHAPTER</p>
          <h2>Good things start<br />with a place to call home.</h2>
          <p>Find your next room. Meet your next tenant. Make your next move with confidence.</p>
          <div className="auth-home-art" aria-hidden="true"><span>&#8962;</span></div>
        </div>
        <p className="auth-story-foot">Your search. Your space. Your next chapter.</p>
      </aside>
      <section className="auth-card" aria-labelledby="auth-heading">
        <p className="eyebrow">Room Rentals</p>
        <h1 id="auth-heading">
          {isRegistering ? "Create your account" : (sessionNotice?.includes("expired") || new URLSearchParams(search).get("expired") === "1") ? "Session expired" : "Welcome back"}
        </h1>
        <p className="intro">
          {isRegistering
            ? "Choose how you’ll use Room Rentals."
            : "Sign in to continue to your account."}
        </p>

        {notice !== null && (
          <p className="message message-success" role="status">
            {notice}
          </p>
        )}
        {errorMessage !== null && (
          <p className="message message-error" role="alert">
            {errorMessage}
          </p>
        )}
        {sessionRestoreError !== null && (
          <div className="message message-error" role="alert">
            <p>{sessionRestoreError}</p>
            <button
              className="text-button"
              onClick={retrySessionRestore}
              type="button"
            >
              Retry session check
            </button>
          </div>
        )}
        {sessionNotice !== null && (
          <p className="message message-error" role="status">
            {sessionNotice}
          </p>
        )}

        <form className="auth-form" onSubmit={handleSubmit}>
          {isRegistering && (
            <>
              <fieldset className="role-picker">
                <legend>I want to...</legend>
                <div className="role-options">
                  <button
                    aria-pressed={registrationRole === "tenant"}
                    className={`role-option${registrationRole === "tenant" ? " selected" : ""}`}
                    onClick={() => setRegistrationRole("tenant")}
                    type="button"
                  >
                    <span className="role-option-title">I need a room</span>
                    <span className="role-option-description">
                      Browse and find a place to rent
                    </span>
                  </button>
                  <button
                    aria-pressed={registrationRole === "landlord"}
                    className={`role-option${registrationRole === "landlord" ? " selected" : ""}`}
                    onClick={() => setRegistrationRole("landlord")}
                    type="button"
                  >
                    <span className="role-option-title">
                      I have a room to rent
                    </span>
                    <span className="role-option-description">
                      Offer a room to prospective tenants
                    </span>
                  </button>
                </div>
              </fieldset>
              <label>
                Full name
                <input
                  autoComplete="name"
                  maxLength={150}
                  onChange={(event) => updateField("fullName", event.target.value)}
                  required
                  value={fields.fullName}
                />
              </label>
              <label>
                Phone number
                <input
                  autoComplete="tel"
                  maxLength={20}
                  onChange={(event) => updateField("phoneNo", event.target.value)}
                  placeholder="+27 82 123 4567 or 082 123 4567"
                  required
                  type="tel"
                  value={fields.phoneNo}
                />
              </label>
            </>
          )}

          <label>
            Email
            <input
              autoComplete="email"
              onChange={(event) => updateField("email", event.target.value)}
              required
              type="email"
              value={fields.email}
            />
          </label>
          <label>
            Password
            <input
              autoComplete={isRegistering ? "new-password" : "current-password"}
              maxLength={128}
              minLength={isRegistering ? 8 : 1}
              onChange={(event) => updateField("password", event.target.value)}
              required
              type={showPassword ? "text" : "password"}
              value={fields.password}
            />
          </label>
          <div className="password-tools">
            <label>
              <input
                type="checkbox"
                checked={showPassword}
                onChange={(event) => setShowPassword(event.target.checked)}
              />
              Show password
            </label>
            {isRegistering && <small>Use 8 to 128 characters.</small>}
          </div>

          {isRegistering && registrationRole === "landlord" && (
            <label>
              Business name <span className="optional-label">Optional</span>
              <input
                autoComplete="organization"
                maxLength={150}
                onChange={(event) =>
                  updateField("businessName", event.target.value)
                }
                value={fields.businessName}
              />
            </label>
          )}

          <button
            className="primary-button"
            disabled={isSubmitting}
            type="submit"
          >
            {isSubmitting
              ? "Please wait..."
              : isRegistering
                ? "Create account"
                : "Sign in"}
          </button>
        </form>

        <p className="switch-mode">
          {isRegistering ? "Already have an account?" : "New to the platform?"}{" "}
          <button
            className="text-button"
            disabled={isSubmitting}
            onClick={() => {
              const nextMode = isRegistering ? "login" : "register";
              setMode(nextMode);
              navigate(tenantAuthenticationLink(nextMode, getTenantReturnPath()));
              setErrorMessage(null);
              setNotice(null);
            }}
            type="button"
          >
            {isRegistering ? "Sign in" : "Create an account"}
          </button>
        </p>
        <p className="switch-mode">
          <AppLink className="text-button" href="/" onNavigate={navigate}>
            Browse rooms
          </AppLink>
        </p>
      </section>
    </main>
  );
}

export default App;
