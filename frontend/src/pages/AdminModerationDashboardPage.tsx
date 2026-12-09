import { useCallback, useEffect, useRef, useState } from "react";

import {
  approveListing, getRemovedListings, getListingModerationHistory, getPendingListings,
  getPublishedListings, hideListing, rejectListing, requestListingCorrections, restoreListing,
} from "../api";
import { accommodationDate, roomTypeLabel } from "../components/accommodationPresentation";
import { useAdminWorkspace } from "../components/AdminWorkspaceContext";
import AppLink from "../components/AppLink";
import type { Listing, ListingModerationRecord } from "../types/listing";
import { useInventoryQuery } from "./useInventoryQuery";
import "./AdminModerationDashboardPage.css";

const queues = {
  pending: { title: "Needs review", empty: "No listings are waiting for review.", read: getPendingListings },
  published: { title: "Approved", empty: "No approved listings in this queue.", read: getPublishedListings },
  removed: { title: "Removed", empty: "No listings have been removed.", read: getRemovedListings },
} as const;
const pageSize = 25;
type ListingView = keyof typeof queues;

function getErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The request could not be completed. Please try again.";
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : new Intl.DateTimeFormat("en-ZA", {
    dateStyle: "medium", timeStyle: "short",
  }).format(date);
}

export default function AdminModerationDashboardPage({ accessToken, onNavigate }: {
  accessToken: string;
  onNavigate: (path: string) => void;
}) {
  const { permissions, confirmAction } = useAdminWorkspace();
  const [listingView, setListingView] = useState<ListingView>("pending");
  const [selectedListingId, setSelectedListingId] = useState<number | null>(null);
  const reviewDialog = useRef<HTMLDialogElement>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [page, setPage] = useState(0);
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [histories, setHistories] = useState<Record<number, ListingModerationRecord[]>>({});
  const [expandedHistory, setExpandedHistory] = useState<number[]>([]);
  const [busyListingId, setBusyListingId] = useState<number | null>(null);
  const [historyLoadingId, setHistoryLoadingId] = useState<number | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const queue = queues[listingView];
  const read = useCallback((signal: AbortSignal) => queue.read(accessToken, signal), [queue, accessToken]);
  const listings = useInventoryQuery(read);
  const currentListings = listings.result.status === "success" ? listings.result.data : [];
  const selectedListing = currentListings.find(({ listing_id }) => listing_id === selectedListingId);

  useEffect(() => {
    if (selectedListing) {
      if (!reviewDialog.current?.open) reviewDialog.current?.showModal();
    } else {
      reviewDialog.current?.close();
    }
  }, [selectedListing]);

  const normalizedSearch = searchQuery.trim().toLocaleLowerCase();
  const filtered = currentListings.filter((listing) => [
    listing.title, listing.area_name ?? "", listing.address, roomTypeLabel(listing.room_type), String(listing.listing_id),
  ].some((value) => value.toLocaleLowerCase().includes(normalizedSearch)));
  const pageIndex = Math.max(0, Math.min(page, Math.ceil(filtered.length / pageSize) - 1));

  async function runAction(
    listingId: number, action: () => Promise<Listing>, successMessage: string, confirmationMessage: string,
  ): Promise<void> {
    if (busyListingId !== null || !await confirmAction(confirmationMessage)) return;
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
      setExpandedHistory((current) => current.filter((id) => id !== listingId));
      setSelectedListingId(null);
      listings.retry();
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
      <div><span className="eyebrow">{listing.area_name ?? roomTypeLabel(listing.room_type)}</span><h3>{listing.title}</h3><p>Listing #{listing.listing_id}</p></div>
      <div className="admin-row-price"><strong>R {Number(listing.monthly_rent).toLocaleString("en-ZA")}</strong><small>per month</small></div>
      <span className={`moderation-status ${isPublished ? "is-published" : "is-pending"}`}>{isPublished ? "Approved" : isRemoved ? "Removed" : "Needs review"}</span>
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
                  {roomTypeLabel(listing.room_type)}
                </p>
                <h3>{listing.title}</h3>
              </div>
              <span
                className={`moderation-status ${isPublished ? "is-published" : "is-pending"}`}
              >
                {isPublished ? "Approved" : isRemoved ? "Removed" : "Needs review"}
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
              <span>Advertised from {accommodationDate(listing.date_available) ?? "Date unavailable"}</span>
              <span>Deposit R {Number(listing.deposit_amount).toLocaleString("en-ZA")}</span><span>Listing #{listing.listing_id}</span>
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
                      `Approve listing #${listing.listing_id}? Publication still depends on the listing availability rules.`,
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
                  "The listing was restored. Public visibility depends on availability.",
                  `Restore listing #${listing.listing_id}?`,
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
      <dialog className="review-dialog" ref={reviewDialog} onCancel={() => setSelectedListingId(null)}
        onClose={() => setSelectedListingId(null)} aria-labelledby="review-dialog-heading">
        <header><h2 id="review-dialog-heading">Review this room</h2>
          <button className="secondary-button" type="button" onClick={() => setSelectedListingId(null)}>Close review</button>
        </header>
        {errorMessage && <p className="message message-error" role="alert">{errorMessage}</p>}
        {selectedListing && <ul className="review-dialog-content">{renderListing(selectedListing, listingView, true)}</ul>}
      </dialog>

      <div className="admin-dashboard-main">
        <header className="admin-topbar">
          <div className="admin-page-heading"><h1>Listing moderation</h1><p>Review submitted accommodation and moderation history.</p></div>
          {permissions.includes("reports.read") && <AppLink className="secondary-button" href="/admin/reports" onNavigate={onNavigate}>Review listing reports</AppLink>}
        </header>

        <section className="admin-moderation-panel" aria-labelledby="listings-heading">
          <div className="admin-listings-toolbar">
            <h2 id="listings-heading">{queue.title}</h2>
            <div aria-label="Filter listings by status" className="admin-listing-tabs" role="group">
              {(Object.keys(queues) as ListingView[]).map((view) =>
                <button type="button" key={view} aria-pressed={listingView === view} className={listingView === view ? "active" : ""}
                  onClick={() => { setListingView(view); setSelectedListingId(null); setPage(0); setErrorMessage(null); }}>
                  {queues[view].title}
                </button>)}
            </div>
          </div>
          <div className="admin-queue-search">
            <label className="workspace-filter">Search this queue
              <input type="search" value={searchQuery} placeholder="Title, area or listing ID"
                onChange={(event) => { setSearchQuery(event.target.value); setPage(0); }} />
            </label>
          </div>
          {notice && <p className="message message-success" role="status">{notice}</p>}
          {errorMessage && !selectedListing && <p className="message message-error" role="alert">{errorMessage}</p>}
          {listings.result.status === "loading" && <p className="admin-listings-state" role="status">Loading listings…</p>}
          {listings.result.status === "error" && <div className="admin-listings-state" role="alert">
            <p>This queue could not be loaded.</p>
            <button type="button" className="secondary-button" onClick={listings.retry}>Retry queue</button>
          </div>}
          {listings.result.status === "success" && (
            filtered.length === 0 ? <p className="admin-listings-state" role="status">
              {normalizedSearch ? "No listings match this search." : queue.empty}
            </p> : <>
              <p className="admin-queue-count" role="status">{filtered.length} {filtered.length === 1 ? "listing" : "listings"} in this view</p>
              <ul className="moderation-list">
                {filtered.slice(pageIndex * pageSize, (pageIndex + 1) * pageSize).map((listing) => renderListing(listing, listingView))}
              </ul>
              {filtered.length > pageSize && <nav className="admin-queue-pages" aria-label="Listing review pages">
                <button className="secondary-button" type="button" disabled={pageIndex === 0} onClick={() => setPage(pageIndex - 1)}>Previous page</button>
                <span>Page {pageIndex + 1} of {Math.ceil(filtered.length / pageSize)}</span>
                <button className="secondary-button" type="button" disabled={(pageIndex + 1) * pageSize >= filtered.length}
                  onClick={() => setPage(pageIndex + 1)}>Next page</button>
              </nav>}
            </>
          )}
        </section>
        <p className="admin-moderation-note">Approval and public availability follow separate rules. Corrections return the advertisement to draft.</p>
      </div>
    </main>
  );
}
