import { setQuerySession } from "./queryClient";
import { useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";

import {
  ApiError,
  getMyProfile,
  login,
  registerAccount,
  type AssistantRole,
  type UserProfile,
} from "./api";
import AppLink from "./components/AppLink";
import { WorkspaceShell } from "./components/WorkspaceChrome";
import AssistantWidget from "./components/AssistantWidget";
import DashboardPage, { type DashboardRole } from "./pages/DashboardPage";
import AdminReportsPage from "./pages/AdminReportsPage";
import AdminLeadDisputesPage from "./pages/AdminLeadDisputesPage";
import AdminTrustDashboardPage from "./pages/AdminTrustDashboardPage";
import AdminModerationDashboardPage from "./pages/AdminModerationDashboardPage";
import AdminOperationsDashboardPage from "./pages/AdminOperationsDashboardPage";
import AdminMarketplaceAnalyticsPage from "./pages/AdminMarketplaceAnalyticsPage";
import AdminUsersPage from "./pages/AdminUsersPage";
import AdminVacanciesPage from "./pages/AdminVacanciesPage";
import AdminAuditEventsPage from "./pages/AdminAuditEventsPage";
import AdminSupportCasesPage from "./pages/AdminSupportCasesPage";
import AdminAbuseIndicatorsPage from "./pages/AdminAbuseIndicatorsPage";
import AdminNotificationOperationsPanel from "./components/AdminNotificationOperationsPanel";
import ConversationsPage from "./pages/ConversationsPage";
import LandlordDashboardPage from "./pages/LandlordDashboardPage";
import LandlordTrustPage from "./pages/LandlordTrustPage";
import ListingDetailsPage from "./pages/ListingDetailsPage";
import ListingsPage from "./pages/ListingsPage";
import TenantReportsPage from "./pages/TenantReportsPage";
import SupportCasesPage from "./pages/SupportCasesPage";
import "./App.css";
import RentalWorkspacePage from "./features/rentals/WorkspacePage";
import AccountSecurityPage from "./pages/AccountSecurityPage";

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

function getListingReturnPath(): string | null {
  const returnTo = new URLSearchParams(window.location.search).get("returnTo");
  return returnTo !== null && /^\/listings\/\d+\/?$/.test(returnTo)
    ? returnTo
    : null;
}

function App() {
  const sessionEpoch = useRef(0);
  const [pathname, setPathname] = useState(window.location.pathname);
  const [search, setSearch] = useState(window.location.search);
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
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    let isCurrent = true;
    const epoch = sessionEpoch.current;

    async function restoreSession() {
      setIsAuthReady(false);
      setSessionRestoreError(null);
      setSessionNotice(null);

      let savedToken: string | null;
      try {
        savedToken = window.sessionStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
      } catch {
        if (isCurrent && epoch === sessionEpoch.current) {
          setSessionRestoreError(
            "Browser session storage is unavailable. Enable it and sign in again.",
          );
          setIsAuthReady(true);
        }
        return;
      }

      if (!savedToken) {
        if (isCurrent && epoch === sessionEpoch.current) {
          setIsAuthReady(true);
        }
        return;
      }

      try {
        const restoredProfile = await getMyProfile(savedToken);
        getDashboardRole(restoredProfile.roles);
        if (isCurrent && epoch === sessionEpoch.current) {
          setQuerySession(savedToken);
          setAccessToken(savedToken);
          setProfile(restoredProfile);
        }
      } catch (error: unknown) {
        if (!isCurrent || epoch !== sessionEpoch.current) {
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
        if (isCurrent && epoch === sessionEpoch.current) {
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
      setPathname(window.location.pathname);
      setSearch(window.location.search);
      setMode(window.location.pathname === "/register" ? "register" : "login");
    }

    window.addEventListener("popstate", syncPathname);
    return () => window.removeEventListener("popstate", syncPathname);
  }, []);

  function navigate(path: string) {
    const destination = new URL(path, window.location.href);
    if (destination.origin !== window.location.origin) {
      window.location.assign(destination.href);
      return;
    }
    window.history.pushState(null, "", destination.href);
    setPathname(destination.pathname);
    setSearch(destination.search);
    setMode(destination.pathname === "/register" ? "register" : "login");
    window.scrollTo({ top: 0 });
  }

  function renderWithAssistant(page: ReactNode): ReactNode {
    if (
      profile === null ||
      accessToken === null ||
      profile.roles.includes("admin") ||
      (!profile.roles.includes("tenant") && !profile.roles.includes("landlord"))
    ) {
      return page;
    }

    const role: AssistantRole = profile.roles.includes("landlord")
      ? "landlord"
      : "tenant";
    return (
      <>
        {page}
        <AssistantWidget
          accessToken={accessToken}
          key={profile.user_id}
          onNavigate={navigate}
          role={role}
        />
      </>
    );
  }

  function updateField(field: keyof FormFields, value: string) {
    setFields((currentFields) => ({ ...currentFields, [field]: value }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setSessionRestoreError(null);
    setSessionNotice(null);
    setNotice(null);
    setIsSubmitting(true);

    try {
      if (mode === "register") {
        const returnPath = getListingReturnPath();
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
        navigate(returnPath === null ? "/verify-email" : `/verify-email?returnTo=${encodeURIComponent(returnPath)}`);
        setNotice("Check your email to verify your new account before signing in.");
        return;
      }

      const loginEpoch = sessionEpoch.current;
      const tokenResponse = await login({
        email: fields.email,
        password: fields.password,
      });
      const currentProfile = await getMyProfile(tokenResponse.access_token);
      if (loginEpoch !== sessionEpoch.current) return;
      sessionEpoch.current += 1;
      const dashboardRole = getDashboardRole(currentProfile.roles);
      window.sessionStorage.setItem(
        AUTH_TOKEN_STORAGE_KEY,
        tokenResponse.access_token,
      );
      setQuerySession(tokenResponse.access_token);
      setAccessToken(tokenResponse.access_token);
      setIsAuthReady(true);
      setProfile(currentProfile);
      setFields(emptyForm);
      setShowPassword(false);
      setSessionRestoreError(null);
      setSessionNotice(null);
      const returnPath = getListingReturnPath();
      navigate(
        currentProfile.roles.includes("tenant") && returnPath !== null
          ? returnPath
          : `/${dashboardRole}`,
      );
    } catch (error: unknown) {
      if (error instanceof ApiError && error.code === "EMAIL_NOT_VERIFIED") {
        setFields(current => ({ ...current, password: "" }));
        navigate("/verify-email");
        return;
      }
      setErrorMessage(
        error instanceof Error
          ? error.message
          : "We could not complete your request. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleSignOut() {
    sessionEpoch.current += 1;
    setIsAuthReady(true);
    let storageError: string | null = null;
    try {
      window.sessionStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    } catch {
      storageError =
        "The saved session could not be cleared from this tab. Close this tab to discard it.";
    }

    setQuerySession(null);
    setAccessToken(null);
    setProfile(null);
    setFields(emptyForm);
    setErrorMessage(storageError);
    setSessionRestoreError(null);
    setSessionNotice(null);
    setNotice(null);
    navigate(storageError === null ? "/" : "/login");
  }

  function retrySessionRestore() {
    setSessionRestoreError(null);
    setSessionNotice(null);
    setRestoreAttempt((attempt) => attempt + 1);
  }

  if (pathname === "/verify-email" || pathname === "/forgot-password" || pathname === "/reset-password") {
    return <AccountSecurityPage key={`${pathname}-${search}`} path={pathname} initialEmail={fields.email}
      onNavigate={navigate} onPasswordReset={() => {
        handleSignOut();
        navigate("/login");
        setNotice("Your password has changed. Sign in with your new password.");
      }} />;
  }

  const listingMatch = pathname.match(/^\/listings\/(\d+)\/?$/);
  if (listingMatch !== null) {
    const listingId = Number(listingMatch[1]);
    const rawExposureId = new URLSearchParams(
      window.location.search,
    ).get("match_exposure_id");
    const parsedExposureId =
      rawExposureId !== null && /^\d+$/.test(rawExposureId)
        ? Number(rawExposureId)
        : null;
    if (Number.isSafeInteger(listingId) && listingId > 0) {
      return renderWithAssistant(
        <ListingDetailsPage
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
          onReportListing={
            profile !== null &&
            accessToken !== null &&
            (profile.roles.includes("tenant") ||
              profile.roles.includes("landlord"))
              ? (id) => navigate(`/${profile.roles.includes("landlord") ? "landlord" : "tenant"}/reports/${id}`)
              : undefined
          }
          onReportLandlord={
            profile !== null &&
            accessToken !== null &&
            (profile.roles.includes("tenant") ||
              profile.roles.includes("landlord"))
              ? (id) => navigate(`/${profile.roles.includes("landlord") ? "landlord" : "tenant"}/reports/${id}?target=landlord`)
              : undefined
          }
          onRetrySessionRestore={retrySessionRestore}
          sessionNotice={sessionNotice}
          sessionRestoreError={sessionRestoreError}
        />,
      );
    }
  }

  const tenantReportMatch = pathname.match(
    /^\/(tenant|landlord)\/reports(?:\/(\d+))?\/?$/,
  );
  const rentalWorkspaceMatch = pathname.match(/^\/(landlord|tenant|admin)\/(leads|verification|disputes)\/?$/);
  if (rentalWorkspaceMatch !== null && isAuthReady && profile !== null && accessToken !== null) {
    const role = rentalWorkspaceMatch[1] as "landlord" | "tenant" | "admin";
    const view = rentalWorkspaceMatch[2];
    const allowed = profile.roles.includes(role) &&
      (view === "leads" || (view === "verification" && role !== "tenant") || (view === "disputes" && role === "admin"));
    if (!allowed) {
      const accountRole = getDashboardRole(profile.roles);
      return <WorkspaceShell role={accountRole} currentPath={pathname} title="Access unavailable" profile={profile} onNavigate={navigate} onSignOut={handleSignOut}><p>This workspace is not available for your account.</p><AppLink href={`/${accountRole}`} onNavigate={navigate}>Return to your dashboard</AppLink></WorkspaceShell>;
    }
    return renderWithAssistant(<RentalWorkspacePage key={`${role}-${view}-${profile.user_id}`} role={role} profile={profile} path={`/${role}/${view}`} token={accessToken} onNavigate={navigate} onSignOut={handleSignOut} />);
  }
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
    profile.roles.includes(tenantReportMatch[1])
  ) {
    return renderWithAssistant(
      <WorkspaceShell role={tenantReportMatch[1] as "landlord" | "tenant"} currentPath={`/${tenantReportMatch[1]}/reports`} title="Reports" profile={profile} onNavigate={navigate} onSignOut={handleSignOut}>
      <TenantReportsPage
        role={tenantReportMatch[1] as "landlord" | "tenant"}
        accessToken={accessToken}
        initialLeadId={
          initialReportTarget === "lead" ? initialLeadId : undefined
        }
        initialListingId={
          tenantReportMatch[2] === undefined
            ? undefined
            : Number(tenantReportMatch[2])
        }
        initialTarget={initialReportTarget}
        onBackToDashboard={() => navigate(`/${tenantReportMatch[1]}`)}
        profile={profile}
      />
      </WorkspaceShell>,
    );
  }

  if (
    pathname === "/support" &&
    profile !== null &&
    accessToken !== null &&
    (profile.roles.includes("tenant") || profile.roles.includes("landlord"))
  ) {
    const workspaceRole = profile.roles.includes("landlord")
      ? "landlord"
      : "tenant";
    return renderWithAssistant(
      <WorkspaceShell
        role={workspaceRole}
        currentPath="/support"
        title="Support requests"
        showHeader={false}
        profile={profile}
        onNavigate={navigate}
        onSignOut={handleSignOut}
      >
        <SupportCasesPage
          accessToken={accessToken}
          onBack={() => navigate(`/${workspaceRole}`)}
          profile={profile}
        />
      </WorkspaceShell>,
    );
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
        onSignOut={handleSignOut}
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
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
    (pathname === "/admin/leads" || pathname === "/admin/lead-disputes") &&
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
      <WorkspaceShell role="admin" currentPath="/admin/reports" title="Reports" profile={profile} onNavigate={navigate} onSignOut={handleSignOut}>
      <AdminReportsPage
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
        onOpenLeadDisputes={() => navigate("/admin/lead-disputes")}
        onSignOut={handleSignOut}
        profile={profile}
      />
      </WorkspaceShell>
    ) : (
      <AdminModerationDashboardPage
        onNavigate={navigate}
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
      <WorkspaceShell role="admin" currentPath="/admin/trust" title="Verification" showHeader={false} profile={profile} onNavigate={navigate} onSignOut={handleSignOut}>
      <AdminTrustDashboardPage embedded
        accessToken={accessToken}
        onBackToDashboard={() => navigate("/admin")}
        profile={profile}
      />
      </WorkspaceShell>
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
    return renderWithAssistant(
      <WorkspaceShell role={workspaceRole} currentPath={pathname} title="Verification" showHeader={false} profile={profile} onNavigate={navigate} onSignOut={handleSignOut}>
      <LandlordTrustPage embedded
        accessToken={accessToken}
        onBackToDashboard={() => navigate(`/${workspaceRole}`)}
        profile={profile}
        workspaceRole={workspaceRole}
      />
      </WorkspaceShell>,
    );
  }

  if (
    pathname === "/conversations" &&
    profile !== null &&
    accessToken !== null &&
    (profile.roles.includes("tenant") || profile.roles.includes("landlord"))
  ) {
    return renderWithAssistant(
      <WorkspaceShell role={profile.roles.includes("landlord") ? "landlord" : "tenant"} currentPath="/conversations" title="Messages" profile={profile} onNavigate={navigate} onSignOut={handleSignOut}>
      <ConversationsPage
        accessToken={accessToken}
        onNavigate={navigate}
        profile={profile}
      />
      </WorkspaceShell>,
    );
  }

  if (pathname === "/") {
    return renderWithAssistant(
      <ListingsPage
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
      />,
    );
  }

  if (!isAuthReady) {
    return (
      <main className="page-shell">
        <p role="status">Checking your session…</p>
      </main>
    );
  }

  if (
    profile !== null &&
    accessToken !== null &&
    ["tenant", "landlord", "admin"].includes(pathname.slice(1))
  ) {
    const dashboardRole = getDashboardRole(profile.roles);
    if (pathname === `/${dashboardRole}`) {
      if (dashboardRole === "landlord") {
        return renderWithAssistant(
          <LandlordDashboardPage
            view={new URLSearchParams(search).get("view") ?? "overview"}
            accessToken={accessToken}
            onNavigate={navigate}
            onProfileUpdated={(updatedProfile) =>
              setProfile(updatedProfile)
            }
            onSignOut={handleSignOut}
            profile={profile}
          />,
        );
      }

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

      return renderWithAssistant(
        <DashboardPage
          view={new URLSearchParams(search).get("view") ?? "overview"}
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

  if (profile !== null && accessToken !== null && /^\/(tenant|landlord|admin)(?:\/|$)/.test(pathname)) {
    const role = getDashboardRole(profile.roles);
    return <WorkspaceShell role={role} currentPath={pathname} title="Access unavailable" profile={profile} onNavigate={navigate} onSignOut={handleSignOut}><p>This page is not available for your account.</p><AppLink href={`/${role}`} onNavigate={navigate}>Return to your dashboard</AppLink></WorkspaceShell>;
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
          {isRegistering ? "Create your account" : "Welcome back"}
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
          {!isRegistering && <AppLink href="/forgot-password" onNavigate={navigate}>Forgot password?</AppLink>}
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
              navigate(nextMode === "register" ? "/register" : "/login");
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
