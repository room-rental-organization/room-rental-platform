import { useEffect, useState } from "react";

import {
  getAdminNotificationEvents,
  getAdminNotificationMetrics,
  getAdminNotifications,
  type AdminNotificationOutboxEvent,
  type AdminNotificationRecord,
  type NotificationOperationsMetrics,
} from "../api";
import "./AdminNotificationOperationsPanel.css";

type StatusFilter =
  | "all"
  | "pending"
  | "processing"
  | "sent"
  | "failed"
  | "cancelled";

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Unavailable"
    : new Intl.DateTimeFormat("en-ZA", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function errorText(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Notification operations are temporarily unavailable.";
}

export default function AdminNotificationOperationsPanel({
  accessToken,
}: {
  accessToken: string;
}) {
  const [metrics, setMetrics] =
    useState<NotificationOperationsMetrics | null>(null);
  const [notifications, setNotifications] = useState<
    AdminNotificationRecord[]
  >([]);
  const [outboxEvents, setOutboxEvents] = useState<
    AdminNotificationOutboxEvent[]
  >([]);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [reloadVersion, setReloadVersion] = useState(0);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError(null);
    const status = statusFilter === "all" ? undefined : statusFilter;
    void Promise.all([
      getAdminNotificationMetrics(accessToken),
      getAdminNotifications(accessToken, status),
      getAdminNotificationEvents(accessToken),
    ])
      .then(([nextMetrics, nextNotifications, nextEvents]) => {
        if (active) {
          setMetrics(nextMetrics);
          setNotifications(nextNotifications);
          setOutboxEvents(nextEvents);
        }
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(errorText(reason));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [accessToken, reloadVersion, statusFilter]);

  return (
    <section
      aria-labelledby="notification-operations-heading"
      className="admin-notification-operations"
      id="notification-operations"
    >
      <header className="admin-notification-operations-heading">
        <div>
          <p className="admin-section-eyebrow">DELIVERY OPERATIONS</p>
          <h2 id="notification-operations-heading">Notifications</h2>
          <p>
            Delivery status and retry health. Message bodies and recipient
            details are intentionally not shown.
          </p>
        </div>
        <button
          className="secondary-button"
          disabled={isLoading}
          onClick={() => setReloadVersion((version) => version + 1)}
          type="button"
        >
          Refresh
        </button>
      </header>

      {error !== null && (
        <p className="message message-error" role="alert">
          {error}
        </p>
      )}
      {isLoading && (
        <p className="admin-notification-state" role="status">
          Loading notification operations…
        </p>
      )}

      {metrics !== null && (
        <>
          <div className="admin-notification-counts">
            <article>
              <span>Pending</span>
              <strong>{metrics.pending_notifications}</strong>
            </article>
            <article>
              <span>Processing</span>
              <strong>{metrics.processing_notifications}</strong>
            </article>
            <article>
              <span>Delivered</span>
              <strong>{metrics.successfully_delivered_notifications}</strong>
            </article>
            <article>
              <span>Failed</span>
              <strong>{metrics.failed_notifications}</strong>
            </article>
            <article>
              <span>Stuck processing</span>
              <strong>{metrics.stuck_processing_notifications}</strong>
            </article>
            <article>
              <span>Failed / total attempts (15m)</span>
              <strong>
                {metrics.failed_delivery_attempts_15m}/
                {metrics.delivery_attempts_15m}
              </strong>
            </article>
            <article>
              <span>Oldest due age</span>
              <strong>
                {metrics.oldest_due_age_seconds === null
                  ? "—"
                  : `${Math.floor(metrics.oldest_due_age_seconds / 60)} min`}
              </strong>
            </article>
          </div>
          <div className="admin-notification-outbox-counts">
            <span>
              Scheduled event queue: {metrics.pending_outbox_events} pending
            </span>
            <span>
              {metrics.processing_outbox_events} processing ·{" "}
              {metrics.failed_outbox_events} failed
            </span>
          </div>

          <div className="admin-notification-metrics-grid">
            <section aria-labelledby="channel-performance-heading">
              <h3 id="channel-performance-heading">Channel performance</h3>
              {metrics.channel_performance.length === 0 ? (
                <p>No delivery attempts have been recorded.</p>
              ) : (
                <ul>
                  {metrics.channel_performance.map((channel) => (
                    <li key={channel.channel}>
                      <strong>{channel.channel.replace("_", " ")}</strong>
                      <span>
                        {channel.succeeded}/{channel.attempts} succeeded
                        {" · "}
                        {Math.round(channel.success_rate * 100)}%
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
            <section aria-labelledby="notification-failures-heading">
              <h3 id="notification-failures-heading">Common failure reasons</h3>
              {metrics.common_failure_reasons.length === 0 ? (
                <p>No delivery failures have been recorded.</p>
              ) : (
                <ul>
                  {metrics.common_failure_reasons.map((failure) => (
                    <li key={failure.reason}>
                      <span>{failure.reason}</span>
                      <strong>{failure.count}</strong>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </>
      )}

      <div className="admin-notification-list-heading">
        <h3>Notification queue and history</h3>
        <label>
          Status
          <select
            onChange={(event) => {
              const value = event.currentTarget.value;
              if (
                value === "all" ||
                value === "pending" ||
                value === "processing" ||
                value === "sent" ||
                value === "failed" ||
                value === "cancelled"
              ) {
                setStatusFilter(value);
              }
            }}
            value={statusFilter}
          >
            <option value="all">All statuses</option>
            <option value="pending">Pending</option>
            <option value="processing">Processing</option>
            <option value="sent">Delivered</option>
            <option value="failed">Failed</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </label>
      </div>
      {!isLoading && notifications.length === 0 && (
        <p className="admin-notification-state">
          No notifications match this status.
        </p>
      )}
      <ul className="admin-notification-records">
        {notifications.map((notification) => (
          <li key={notification.notification_id}>
            <div className="admin-notification-record-main">
              <strong>
                #{notification.notification_id} ·{" "}
                {notification.event_type.replaceAll("_", " ")}
              </strong>
              <span>
                {notification.status} · WhatsApp{" "}
                {notification.whatsapp_delivery_status}
              </span>
              <time dateTime={notification.scheduled_at}>
                Scheduled {formatDate(notification.scheduled_at)}
              </time>
            </div>
            <div className="admin-notification-record-attempts">
              <span>{notification.attempts} WhatsApp retries</span>
              {notification.delivery_attempts.map((attempt) => (
                <span
                  key={`${attempt.channel}-${attempt.attempt_number}`}
                >
                  {attempt.channel} #{attempt.attempt_number}: {attempt.outcome}
                  {attempt.error_details !== null
                    ? ` (${attempt.error_details})`
                    : ""}
                </span>
              ))}
            </div>
          </li>
        ))}
      </ul>
      <div className="admin-notification-list-heading">
        <h3>Scheduled event queue</h3>
      </div>
      {outboxEvents.length === 0 && !isLoading && (
        <p className="admin-notification-state">
          No scheduled or unprocessed events.
        </p>
      )}
      <ul className="admin-notification-records">
        {outboxEvents.map((event) => (
          <li key={event.outbox_event_id}>
            <div className="admin-notification-record-main">
              <strong>
                Event #{event.outbox_event_id} ·{" "}
                {event.event_type.replace(/_/g, " ")}
              </strong>
              <span>{event.status} · {event.attempts} attempts</span>
              <time dateTime={event.available_at}>
                Scheduled {formatDate(event.available_at)}
              </time>
            </div>
            {event.failure_recorded && (
              <div className="admin-notification-record-attempts">
                <span>Failure recorded; details withheld.</span>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
