import { useEffect, useRef, useState } from "react";

import {
  approveListing,
  getRemovedListings,
  getListingModerationHistory,
  getPendingListings,
  getPublishedListings,
  hideListing,
  rejectListing,
  requestListingCorrections,
  restoreListing,
  type UserProfile,
} from "../api";
import type {
  Listing,
  ListingModerationRecord,
} from "../types/listing";
import "./AdminModerationDashboardPage.css";

type AdminModerationDashboardPageProps = {
  accessToken: string;
  profile: UserProfile;
  onOpenAdminHome: () => void;
  onOpenUsers: () => void;
  onOpenVacancies: () => void;
  onOpenNotifications: () => void;
  onOpenLeads: () => void;
  onOpenReports: () => void;
  onOpenTrust: () => void;
  onSignOut: () => void;
};

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "The request could not be completed. Please try again.";
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Date unavailable";
  }
  return new Intl.DateTimeFormat("en-ZA", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export default function AdminModerationDashboardPage({
  accessToken,
  profile,
  onOpenAdminHome,
  onOpenUsers,
  onOpenVacancies,
  onOpenNotifications,
  onOpenLeads,
  onOpenReports,
  onOpenTrust,
  onSignOut,
}: AdminModerationDashboardPageProps) {
  const [selectedListingId, setSelectedListingId] = useState<number | null>(null);
  const reviewDialog = useRef<HTMLDialogElement>(null);
  const [pendingListings, setPendingListings] = useState<Listing[]>([]);
  const [publishedListings, setPublishedListings] = useState<Listing[]>([]);
  const [removedListings, setRemovedListings] = useState<Listing[]>([]);
  const [listingView, setListingView] = useState<
    "pending" | "published" | "removed"
  >("pending");
  const [searchQuery, setSearchQuery] = useState("");
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [histories, setHistories] = useState<
    Record<number, ListingModerationRecord[]>
  >({});
  const [expandedHistory, setExpandedHistory] = useState<number[]>([]);
  const [busyListingId, setBusyListingId] = useState<number | null>(null);
  const [historyLoadingId, setHistoryLoadingId] = useState<number | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const selectedListing = [
    ...pendingListings,
    ...publishedListings,
    ...removedListings,
  ].find((item) => item.listing_id === selectedListingId);
  useEffect(() => {
    if (selectedListing !== undefined) {
      if (!reviewDialog.current?.open) reviewDialog.current?.showModal();
    } else {
      reviewDialog.current?.close();
    }
  }, [selectedListing]);
  const currentListings =
    listingView === "pending"
      ? pendingListings
      : listingView === "published"
        ? publishedListings
        : removedListings;
  const normalizedSearch = searchQuery.trim().toLocaleLowerCase();
  const filteredListings = currentListings.filter((listing) =>
    [
      listing.title,
      listing.address,
      listing.room_type.replaceAll("_", " "),
      String(listing.listing_id),
    ].some((value) => value.toLocaleLowerCase().includes(normalizedSearch)),
  );

  async function refreshListings(): Promise<void> {
    const [pending, published, removed] = await Promise.all([
      getPendingListings(accessToken),
      getPublishedListings(accessToken),
      getRemovedListings(accessToken),
    ]);
    setPendingListings(pending);
    setPublishedListings(published);
    setRemovedListings(removed);
  }

  useEffect(() => {
    let active = true;

    async function loadDashboard(): Promise<void> {
      try {
        const [pending, published, removed] = await Promise.all([
          getPendingListings(accessToken),
          getPublishedListings(accessToken),
          getRemovedListings(accessToken),
        ]);
        if (active) {
          setPendingListings(pending);
          setPublishedListings(published);
          setRemovedListings(removed);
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

  async function runAction(
    listingId: number,
    action: () => Promise<Listing>,
    successMessage: string,
    confirmationMessage: string,
  ): Promise<void> {
    if (!window.confirm(confirmationMessage)) {
      return;
    }
    setBusyListingId(listingId);
    setErrorMessage(null);
    setNotice(null);
    try {
      await action();
      setNotice(successMessage);
      setHistories((current) => {
        const next = { ...current };
        delete next[listingId];
        return next;
      });
      setExpandedHistory((current) =>
        current.filter((id) => id !== listingId),
      );
      await refreshListings();
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setBusyListingId(null);
    }
  }

  async function toggleHistory(listingId: number): Promise<void> {
    setErrorMessage(null);
    if (expandedHistory.includes(listingId)) {
      setExpandedHistory((current) =>
        current.filter((id) => id !== listingId),
      );
      return;
    }

    setExpandedHistory((current) => [...current, listingId]);
    if (histories[listingId] !== undefined) {
      return;
    }

    setHistoryLoadingId(listingId);
    try {
      const history = await getListingModerationHistory(
        accessToken,
        listingId,
      );
      setHistories((current) => ({ ...current, [listingId]: history }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
      setExpandedHistory((current) =>
        current.filter((id) => id !== listingId),
      );
    } finally {
      setHistoryLoadingId(null);
    }
  }

  function renderListing(
    listing: Listing,
    view: "pending" | "published" | "removed",
    detail = false,
  ) {
    const isPublished = view === "published";
    const isRemoved = view === "removed";
    if (!detail) return <li className="admin-listing-row" key={listing.listing_id}>
      {listing.photos[0] ? <img src={listing.photos[0].url} alt="" loading="lazy" /> : <span className="admin-row-placeholder" aria-hidden="true">&#8962;</span>}
      <div><span className="eyebrow">{listing.area_name ?? listing.room_type.replaceAll("_", " ")}</span><h3>{listing.title}</h3><p>{listing.address}</p></div>
      <div className="admin-row-price"><strong>R {Number(listing.monthly_rent).toLocaleString("en-ZA")}</strong><small>per month</small></div>
      <span className={`moderation-status ${isPublished ? "is-published" : "is-pending"}`}>{isPublished ? "Published" : isRemoved ? "Removed" : "Needs review"}</span>
      <button className="secondary-button" type="button" onClick={() => setSelectedListingId(listing.listing_id)} aria-label={`Review ${listing.title}`}>Review &rarr;</button>
    </li>;

    const reason = reasons[listing.listing_id] ?? "";
    const historyIsExpanded = expandedHistory.includes(listing.listing_id);
    const history = histories[listing.listing_id];

    return (
      <li className="moderation-listing" key={listing.listing_id}>
        <div className="moderation-listing-main">
          {listing.photos[0] !== undefined ? (
            <img
              alt={`Room photo for ${listing.title}`}
              className="moderation-listing-cover"
              src={listing.photos[0].url}
            />
          ) : (
            <div className="moderation-listing-cover moderation-listing-no-photo">
              <span aria-hidden="true">⌂</span>
              <small>No photo</small>
            </div>
          )}
          <div className="moderation-listing-copy">
            <div className="moderation-listing-heading">
              <div>
                <p className="moderation-listing-type">
                  {listing.room_type.replaceAll("_", " ")}
                </p>
                <h3>{listing.title}</h3>
              </div>
              <span
                className={`moderation-status ${isPublished ? "is-published" : "is-pending"}`}
              >
                {isPublished ? "Published" : isRemoved ? "Removed" : "Needs review"}
              </span>
            </div>
            <p className="moderation-listing-description">
              {listing.description}
            </p>
            <p className="moderation-listing-address">{listing.address}</p>
            <div className="moderation-listing-meta">
              <strong>
                R {Number(listing.monthly_rent).toLocaleString("en-ZA")}
                <span> / month</span>
              </strong>
              <span>Available {listing.date_available}</span>
              <span>Listing #{listing.listing_id}</span>
            </div>
          </div>
        </div>

        <label className="moderation-reason">
          {isPublished
            ? "Reason for hiding this listing"
            : isRemoved
              ? "Reason for restoring this listing"
              : "Decision reason (required to reject or request corrections)"}
          <textarea
            onChange={(event) =>
              setReasons((current) => ({
                ...current,
                [listing.listing_id]: event.target.value,
              }))
            }
            rows={2}
            value={reason}
          />
        </label>

        <div className="moderation-actions">
          {view === "pending" && (
            <>
              <button
                className="primary-button"
                disabled={busyListingId === listing.listing_id}
                onClick={() =>
                  void runAction(
                    listing.listing_id,
                    () =>
                      approveListing(
                        accessToken,
                        listing.listing_id,
                        reason.trim() || undefined,
                      ),
                    "The listing was approved.",
                      `Approve listing #${listing.listing_id}? It will be published to users.`,
                  )
                }
                type="button"
              >
                Approve
              </button>
              <button
                className="secondary-button"
                disabled={
                  busyListingId === listing.listing_id || !reason.trim()
                }
                onClick={() =>
                  void runAction(
                    listing.listing_id,
                    () =>
                      requestListingCorrections(
                        accessToken,
                        listing.listing_id,
                        reason,
                      ),
                    "Corrections were requested and the listing was returned to drafts.",
                      `Request corrections for listing #${listing.listing_id} and remove it from review?`,
                  )
                }
                type="button"
              >
                Request corrections
              </button>
              <button
                className="secondary-button danger-button"
                disabled={
                  busyListingId === listing.listing_id || !reason.trim()
                }
                onClick={() =>
                  void runAction(
                    listing.listing_id,
                    () =>
                      rejectListing(
                        accessToken,
                        listing.listing_id,
                        reason,
                      ),
                    "The listing was returned to the landlord for changes.",
                      `Reject listing #${listing.listing_id}?`,
                  )
                }
                type="button"
              >
                Reject
              </button>
            </>
          )}
          {view === "published" && (
            <button
              className="secondary-button danger-button"
              disabled={
                busyListingId === listing.listing_id || !reason.trim()
              }
              onClick={() =>
                void runAction(
                  listing.listing_id,
                  () =>
                    hideListing(accessToken, listing.listing_id, reason),
                  "The published listing was hidden.",
                  `Hide listing #${listing.listing_id} from public search?`,
                )
              }
              type="button"
            >
              Hide listing
            </button>
          )}
          {view === "removed" && (
            <button
              className="primary-button"
              disabled={
                busyListingId === listing.listing_id || !reason.trim()
              }
              onClick={() =>
                void runAction(
                  listing.listing_id,
                  () =>
                    restoreListing(accessToken, listing.listing_id, reason),
                  "The listing was restored to public search.",
                  `Restore listing #${listing.listing_id} to public search?`,
                )
              }
              type="button"
            >
              Restore listing
            </button>
          )}
          <button
            className="secondary-button"
            disabled={historyLoadingId === listing.listing_id}
            onClick={() => void toggleHistory(listing.listing_id)}
            type="button"
          >
            {historyLoadingId === listing.listing_id
              ? "Loading history..."
              : historyIsExpanded
                ? "Hide history"
                : "View history"}
          </button>
        </div>

        {historyIsExpanded && (
          <div className="moderation-history">
            <h4>Moderation history</h4>
            {history?.length === 0 && <p>No moderation decisions yet.</p>}
            {history !== undefined && history.length > 0 && (
              <ol>
                {history.map((item) => (
                  <li key={item.moderation_id}>
                    <strong>{item.decision}</strong>
                    {" · "}
                    {formatDate(item.decided_at)}
                    {" · Admin #"}
                    {item.admin_id}
                    {item.reason && <p>{item.reason}</p>}
                  </li>
                ))}
              </ol>
            )}
          </div>
        )}
      </li>
    );
  }

  return (
    <main className="admin-dashboard">
      <dialog className="review-dialog" ref={reviewDialog} onCancel={() => setSelectedListingId(null)} onClose={() => setSelectedListingId(null)} aria-labelledby="review-dialog-heading">
        <header><div><p className="eyebrow">LISTING DETAILS</p><h2 id="review-dialog-heading">Review this room</h2></div><button className="secondary-button" type="button" onClick={() => setSelectedListingId(null)} aria-label="Close listing review">Close &times;</button></header>
        {notice && <p className="message message-success" role="status">{notice}</p>}
        {errorMessage && <p className="message message-error" role="alert">{errorMessage}</p>}
        {selectedListing && (
          <ul className="review-dialog-content">
            {renderListing(
              selectedListing,
              selectedListing.status === "removed"
                ? "removed"
                : selectedListing.status === "active"
                  ? "published"
                  : "pending",
              true,
            )}
          </ul>
        )}
      </dialog>
      <aside className="admin-sidebar" aria-label="Admin navigation">
        <a className="admin-brand" href="/" aria-label="Room Rentals home">
          <span aria-hidden="true">R</span>
          <strong>Room Rentals</strong>
        </a>
        <p className="admin-nav-label">WORKSPACE</p>
        <nav className="admin-sidebar-nav">
          <button
            className="admin-nav-item"
            onClick={onOpenAdminHome}
            type="button"
          >
            <span aria-hidden="true">⌂</span>
            Operations home
          </button>
          <button
            className="admin-nav-item"
            onClick={onOpenUsers}
            type="button"
          >
            <span aria-hidden="true">♙</span>
            Users and accounts
          </button>
          <button className="admin-nav-item active" type="button">
            <span aria-hidden="true">▦</span>
            Listings
          </button>
          <button
            className="admin-nav-item"
            onClick={onOpenVacancies}
            type="button"
          >
            <span aria-hidden="true">⌂</span>
            Vacancies
          </button>
          <button
            className="admin-nav-item"
            onClick={onOpenReports}
            type="button"
          >
            <span aria-hidden="true">⚑</span>
            Reports
          </button>
          <button
            className="admin-nav-item"
            onClick={onOpenLeads}
            type="button"
          >
            <span aria-hidden="true">⚑</span>
            Lead disputes
          </button>
          <button
            className="admin-nav-item"
            onClick={onOpenTrust}
            type="button"
          >
            <span aria-hidden="true">✓</span>
            Trust review
          </button>
          <button
            className="admin-nav-item"
            onClick={onOpenNotifications}
            type="button"
          >
            <span aria-hidden="true">◷</span>
            Notifications
          </button>
          <a className="admin-nav-item" href="/">
            <span aria-hidden="true">↗</span>
            Browse rooms
          </a>
        </nav>
        <div className="admin-sidebar-account">
          <span className="admin-avatar" aria-hidden="true">
            {profile.full_name
              .split(/\s+/)
              .slice(0, 2)
              .map((part) => part[0] ?? "")
              .join("")
              .toUpperCase()}
          </span>
          <span className="admin-account-name">{profile.full_name}</span>
        </div>
      </aside>

      <div className="admin-dashboard-main">
        <header className="admin-topbar">
          <div className="admin-page-heading">
            <p className="admin-eyebrow">ADMIN WORKSPACE</p>
            <h1>Listings</h1>
            <p>Review submissions and manage published rooms.</p>
          </div>
          <div className="admin-topbar-actions">
            <label className="admin-search">
              <span aria-hidden="true">⌕</span>
              <span className="visually-hidden">Search listings</span>
              <input
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Search by title, address or ID"
                type="search"
                value={searchQuery}
              />
            </label>
            <button
              className="primary-button admin-reports-button"
              onClick={onOpenReports}
              type="button"
            >
              Open reports
            </button>
            <button
              className="secondary-button"
              onClick={onOpenTrust}
              type="button"
            >
              Trust queue
            </button>
            <button
              className="admin-topbar-signout"
              onClick={onSignOut}
              type="button"
            >
              Sign out
            </button>
          </div>
        </header>

        <div className="admin-dashboard-content">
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

          <section className="admin-stats" aria-label="Listing overview">
            <article className="admin-stat-card pending-stat">
              <span className="admin-stat-mark" aria-hidden="true">
                !
              </span>
              <div>
                <p>Needs review</p>
                <strong>{isLoading ? "..." : pendingListings.length}</strong>
                <small>Listings awaiting a decision</small>
              </div>
            </article>
            <article className="admin-stat-card published-stat">
              <span className="admin-stat-mark" aria-hidden="true">
                ✓
              </span>
              <div>
                <p>Published</p>
                <strong>{isLoading ? "..." : publishedListings.length}</strong>
                <small>Listings currently published</small>
              </div>
            </article>
            <article className="admin-stat-card total-stat">
              <span className="admin-stat-mark" aria-hidden="true">
                ▦
              </span>
              <div>
                <p>Listings in view</p>
                <strong>
                  {isLoading ? "..." : pendingListings.length + publishedListings.length}
                </strong>
                <small>Pending and published listings</small>
              </div>
            </article>
          </section>

          <section
            className="admin-moderation-panel"
            aria-labelledby="listings-heading"
          >
            <div className="admin-listings-toolbar">
              <div>
                <p className="admin-section-eyebrow">PROPERTY MANAGEMENT</p>
                <h2 id="listings-heading">
                  {listingView === "pending"
                    ? "Review queue"
                    : listingView === "published"
                      ? "Published listings"
                      : "Removed listings"}
                </h2>
              </div>
              <div
                aria-label="Filter listings by status"
                className="admin-listing-tabs"
                role="group"
              >
                <button
                  aria-pressed={listingView === "pending"}
                  className={listingView === "pending" ? "active" : ""}
                  onClick={() => setListingView("pending")}
                  type="button"
                >
                  Needs review <span>{pendingListings.length}</span>
                </button>
                <button
                  aria-pressed={listingView === "published"}
                  className={listingView === "published" ? "active" : ""}
                  onClick={() => setListingView("published")}
                  type="button"
                >
                  Published <span>{publishedListings.length}</span>
                </button>
                <button
                  aria-pressed={listingView === "removed"}
                  className={listingView === "removed" ? "active" : ""}
                  onClick={() => setListingView("removed")}
                  type="button"
                >
                  Removed <span>{removedListings.length}</span>
                </button>
              </div>
            </div>

            {isLoading && (
              <p className="admin-listings-state" role="status">
                Loading listings...
              </p>
            )}
            {!isLoading && filteredListings.length === 0 && (
              <p className="admin-listings-state">
                {normalizedSearch.length > 0
                  ? "No listings match your search."
                  : listingView === "pending"
                    ? "No listings are waiting for review."
                    : listingView === "published"
                      ? "No published listings are available to hide."
                      : "No removed listings are available to restore."}
              </p>
            )}
            <ul className="moderation-list">
              {filteredListings.map((listing) =>
                renderListing(listing, listingView),
              )}
            </ul>
          </section>
          <p className="admin-moderation-note">
            Approving publishes a listing when it is available. Corrections
            return it to draft. Hiding removes a published listing from public
            search, and restoration is recorded as a new moderation decision.
          </p>
        </div>
      </div>
    </main>
  );
}
