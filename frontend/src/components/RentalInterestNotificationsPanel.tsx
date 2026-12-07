import { useEffect, useState } from "react";

import {
  getMyNotificationHistory,
  getMyUnreadNotificationCount,
  markAllNotificationsRead,
  markNotificationRead,
  type Notification,
} from "../api";
import "./RentalInterestPanels.css";

type RentalInterestNotificationsPanelProps = {
  accessToken: string;
  onNavigate: (path: string) => void;
  onOpenEnquiry?: (requestId: number) => void;
  onOpenLead?: (leadId: number) => void;
  onOpenVacancy?: (vacancyId: number) => void;
  vacancyActionLabel?: string;
  onOpenProfile?: () => void;
  compact?: boolean;
  onViewHistory?: () => void;
  audience?: "tenant" | "landlord";
};

const HISTORY_PAGE_SIZE = 20;

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat("en-ZA", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

export default function RentalInterestNotificationsPanel({
  accessToken,
  onNavigate,
  onOpenEnquiry,
  onOpenLead,
  onOpenVacancy,
  vacancyActionLabel = "View vacancy",
  onOpenProfile,
  compact = false,
  onViewHistory,
  audience = "tenant",
}: RentalInterestNotificationsPanelProps) {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [unreadCount, setUnreadCount] = useState<number | null>(null);
  const [unreadError, setUnreadError] = useState<string | null>(null);
  const [updatingId, setUpdatingId] = useState<number | null>(null);
  const [isMarkingAllRead, setIsMarkingAllRead] = useState(false);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [reloadVersion, setReloadVersion] = useState(0);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setLoadError(null);
    setUnreadError(null);
    setUnreadCount(null);
    getMyNotificationHistory(accessToken, HISTORY_PAGE_SIZE, 0)
      .then((page) => {
        if (active) {
          setNotifications(page.items);
          setHasMore(page.has_more);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setLoadError(
            error instanceof Error
              ? error.message
              : "Notifications could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });
    getMyUnreadNotificationCount(accessToken)
      .then((result) => {
        if (active) {
          setUnreadCount(result.unread_count);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setUnreadError(
            error instanceof Error
              ? error.message
              : "Unread notification count could not be loaded.",
          );
        }
      });

    return () => {
      active = false;
    };
  }, [accessToken, reloadVersion]);

  async function markAsRead(notificationId: number): Promise<void> {
    setActionError(null);
    setUpdatingId(notificationId);
    try {
      const updated = await markNotificationRead(
        accessToken,
        notificationId,
      );
      const wasUnread = notifications.some(
        (item) =>
          item.notification_id === notificationId && item.read_at === null,
      );
      setNotifications((items) =>
        items.map((item) =>
          item.notification_id === updated.notification_id ? updated : item,
        ),
      );
      if (wasUnread) {
        try {
          const result = await getMyUnreadNotificationCount(accessToken);
          setUnreadCount(result.unread_count);
          setUnreadError(null);
        } catch (error: unknown) {
          setUnreadCount(null);
          setUnreadError(
            error instanceof Error
              ? error.message
              : "Unread notification count could not be refreshed.",
          );
        }
      }
    } catch (error: unknown) {
      setActionError(
        error instanceof Error
          ? error.message
          : "The notification could not be marked as read.",
      );
    } finally {
      setUpdatingId(null);
    }
  }

  async function markAllAsRead(): Promise<void> {
    setActionError(null);
    setIsMarkingAllRead(true);
    try {
      const result = await markAllNotificationsRead(accessToken);
      setNotifications((items) =>
        items.map((item) =>
          item.read_at === null
            ? { ...item, read_at: result.read_at }
            : item,
        ),
      );
      try {
        const unread = await getMyUnreadNotificationCount(accessToken);
        setUnreadCount(unread.unread_count);
        setUnreadError(null);
      } catch (error: unknown) {
        setUnreadCount(null);
        setUnreadError(
          error instanceof Error
            ? error.message
            : "Unread notification count could not be refreshed.",
        );
      }
    } catch (error: unknown) {
      setActionError(
        error instanceof Error
          ? error.message
          : "Notifications could not be marked as read.",
      );
    } finally {
      setIsMarkingAllRead(false);
    }
  }

  async function loadOlder(): Promise<void> {
    setIsLoadingMore(true);
    setLoadError(null);
    try {
      const page = await getMyNotificationHistory(
        accessToken,
        HISTORY_PAGE_SIZE,
        notifications.length,
      );
      setNotifications((items) => [...items, ...page.items]);
      setHasMore(page.has_more);
    } catch (error: unknown) {
      setLoadError(
        error instanceof Error
          ? error.message
          : "Older notifications could not be loaded.",
      );
    } finally {
      setIsLoadingMore(false);
    }
  }

  return (
    <section
      aria-labelledby="notifications-heading"
      className="rental-interest-notifications tenant-panel"
    >
      <div className="tenant-panel-heading">
        <div>
          <p className="tenant-eyebrow tenant-eyebrow-muted">
            UPDATES
          </p>
          <h2 id="notifications-heading">
            {compact ? "Recent updates" : "Notifications"}
          </h2>
        </div>
        <div className="rental-interest-notification-summary">
          <button
            aria-label="Refresh notifications"
            className="rental-interest-text-button"
            disabled={isLoading || isLoadingMore}
            onClick={() => setReloadVersion((version) => version + 1)}
            type="button"
          >
            Refresh
          </button>
          {unreadCount !== null && (
            <span className="rental-interest-badge">
              {unreadCount} unread
            </span>
          )}
          {unreadCount !== null && unreadCount > 0 && (
            <button
              className="rental-interest-text-button"
              disabled={isMarkingAllRead || updatingId !== null}
              onClick={() => void markAllAsRead()}
              type="button"
            >
              {isMarkingAllRead ? "Saving…" : "Mark all read"}
            </button>
          )}
        </div>
      </div>
      <p className="rental-interest-notification-intro">
        {audience === "landlord"
          ? "Review vacancy, enquiry and other platform activity. Future Tenant Interest registrations are managed separately."
          : "Review updates about your enquiries, vacancy matches and saved searches."}
      </p>
      {isLoading && (
        <p className="tenant-inline-state" role="status">
          Loading notifications…
        </p>
      )}
      {loadError !== null && (
        <div className="message message-error" role="alert">
          <p>{loadError}</p>
          <button
            className="rental-interest-text-button"
            onClick={() => setReloadVersion((version) => version + 1)}
            type="button"
          >
            Retry
          </button>
        </div>
      )}
      {actionError !== null && (
        <p className="message message-error" role="alert">
          {actionError}
        </p>
      )}
      {unreadError !== null && (
        <div className="message message-error" role="alert">
          <p>Unread count unavailable: {unreadError}</p>
          <button
            className="rental-interest-text-button"
            onClick={() => setReloadVersion((version) => version + 1)}
            type="button"
          >
            Retry
          </button>
        </div>
      )}
      {!isLoading && loadError === null && notifications.length === 0 && (
        <p className="rental-interest-empty-filter">
          {audience === "landlord"
            ? "Vacancy, enquiry and other landlord activity updates will appear here."
            : "Updates about your enquiries, vacancy matches and saved searches will appear here."}
        </p>
      )}
      {notifications.length > 0 && (
        <ul className="rental-interest-notification-list">
          {(compact ? notifications.slice(0, 5) : notifications).map(
            (notification) => {
              const listingIds = Array.from(
                new Set([
                  ...(notification.listing_id === null
                    ? []
                    : [notification.listing_id]),
                  ...notification.digest_items.flatMap((item) =>
                    item.listing_id === null ? [] : [item.listing_id],
                  ),
                ]),
              );
              const vacancyId = notification.vacancy_id;
              const leadId = notification.lead_id;
              const hasVacancyAction =
                vacancyId !== null && onOpenVacancy !== undefined;
              return (
                <li
                  className={
                    notification.read_at === null
                      ? "rental-interest-notification unread"
                      : "rental-interest-notification"
                  }
                  key={notification.notification_id}
                >
                  <div>
                    <strong>{notification.title}</strong>
                    <p>{notification.body}</p>
                    <time dateTime={notification.created_at}>
                      {formatDate(notification.created_at)}
                    </time>
                  </div>
                  <div className="rental-interest-notification-actions">
                    {vacancyId !== null && onOpenVacancy !== undefined && (
                      <button
                        className="rental-interest-secondary-button"
                        onClick={() => onOpenVacancy(vacancyId)}
                        type="button"
                      >
                        {vacancyActionLabel}
                      </button>
                    )}
                    {!hasVacancyAction &&
                      listingIds.map((listingId) => (
                        <button
                          className="rental-interest-secondary-button"
                          key={`notification-listing-${listingId}`}
                          onClick={() =>
                            onNavigate(`/listings/${listingId}`)
                          }
                          type="button"
                        >
                          View room
                        </button>
                      ))}
                    {leadId !== null && onOpenLead !== undefined && (
                      <button
                        className="rental-interest-secondary-button"
                        onClick={() => onOpenLead(leadId)}
                        type="button"
                      >
                        View rental activity
                      </button>
                    )}
                    {notification.contact_request_id !== null &&
                      onOpenEnquiry !== undefined &&
                      (leadId === null || onOpenLead === undefined) && (
                      <button
                        className="rental-interest-secondary-button"
                        onClick={() => {
                          const requestId =
                            notification.contact_request_id;
                          if (requestId !== null) {
                            onOpenEnquiry(requestId);
                          }
                        }}
                        type="button"
                      >
                        View enquiry
                      </button>
                    )}
                    {notification.tenant_profile_id !== null &&
                      vacancyId === null &&
                      onOpenProfile !== undefined && (
                      <button
                        className="rental-interest-secondary-button"
                        onClick={onOpenProfile}
                        type="button"
                      >
                        Review rental profile
                      </button>
                    )}
                    {notification.read_at === null && (
                    <button
                      className="rental-interest-text-button"
                      disabled={updatingId !== null}
                      onClick={() =>
                        void markAsRead(notification.notification_id)
                      }
                      type="button"
                    >
                      {updatingId === notification.notification_id
                        ? "Saving…"
                        : "Mark read"}
                    </button>
                    )}
                  </div>
                </li>
              );
            },
          )}
        </ul>
      )}
      {compact && onViewHistory !== undefined && (
        <button
          className="rental-interest-secondary-button"
          onClick={onViewHistory}
          type="button"
        >
          View notification history
        </button>
      )}
      {!compact && hasMore && (
        <button
          className="rental-interest-secondary-button"
          disabled={isLoadingMore}
          onClick={() => void loadOlder()}
          type="button"
        >
          {isLoadingMore ? "Loading…" : "Load older notifications"}
        </button>
      )}
    </section>
  );
}
