import { useEffect, useState } from "react";

import {
  getAdminAuditEvents,
  type AdminAuditEvent,
  type UserProfile,
} from "../api";

type AdminAuditEventsPageProps = {
  accessToken: string;
  profile: UserProfile;
  onBackToDashboard: () => void;
  onSignOut: () => void;
};

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Security audit records are temporarily unavailable.";
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat("en-ZA", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

export default function AdminAuditEventsPage({
  accessToken,
  profile,
  onBackToDashboard,
  onSignOut,
}: AdminAuditEventsPageProps) {
  const [events, setEvents] = useState<AdminAuditEvent[]>([]);
  const [actorUserId, setActorUserId] = useState("");
  const [resourceType, setResourceType] = useState("");
  const [filters, setFilters] = useState({
    actorUserId: "",
    resourceType: "",
  });
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setErrorMessage(null);
    void getAdminAuditEvents(accessToken, {
      actor_user_id: filters.actorUserId
        ? Number(filters.actorUserId)
        : undefined,
      resource_type: filters.resourceType || undefined,
      limit: 100,
    })
      .then((records) => {
        if (active) setEvents(records);
      })
      .catch((error: unknown) => {
        if (active) setErrorMessage(getErrorMessage(error));
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [accessToken, filters]);

  return (
    <main className="page-shell">
      <section
        aria-labelledby="admin-audit-heading"
        style={{
          background: "#f7f8fa",
          border: "1px solid #e3e7ed",
          borderRadius: 14,
          margin: "0 auto",
          maxWidth: 1200,
          padding: 28,
          width: "100%",
        }}
      >
        <header
          style={{
            alignItems: "center",
            display: "flex",
            flexWrap: "wrap",
            gap: 12,
            justifyContent: "space-between",
          }}
        >
          <div>
            <p className="eyebrow">ADMIN WORKSPACE · SECURITY</p>
            <h1 id="admin-audit-heading">Security audit log</h1>
            <p>Append-only records · Welcome, {profile.full_name}.</p>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              className="secondary-button"
              onClick={onBackToDashboard}
              type="button"
            >
              Operations home
            </button>
            <button
              className="secondary-button"
              onClick={onSignOut}
              type="button"
            >
              Sign out
            </button>
          </div>
        </header>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            setFilters({
              actorUserId: actorUserId.trim(),
              resourceType: resourceType.trim(),
            });
          }}
          style={{
            alignItems: "end",
            display: "flex",
            flexWrap: "wrap",
            gap: 12,
            margin: "20px 0",
          }}
        >
          <label>
            Actor user ID
            <input
              min="1"
              onChange={(event) => setActorUserId(event.currentTarget.value)}
              type="number"
              value={actorUserId}
            />
          </label>
          <label>
            Resource type
            <input
              maxLength={64}
              onChange={(event) => setResourceType(event.currentTarget.value)}
              value={resourceType}
            />
          </label>
          <button className="primary-button" type="submit">
            Apply filters
          </button>
        </form>

        <p>
          The log excludes passwords, tokens, document contents and private
          message content. Sensitive reasons are redacted before storage.
        </p>
        {errorMessage !== null && (
          <p className="message message-error" role="alert">
            {errorMessage}
          </p>
        )}
        {isLoading && <p role="status">Loading audit records...</p>}
        {!isLoading && !errorMessage && events.length === 0 && (
          <p>No audit events match these filters.</p>
        )}
        <ol
          aria-label="Security audit events"
          style={{ display: "grid", gap: 12, paddingLeft: 24 }}
        >
          {events.map((event) => (
            <li key={event.event_id}>
              <strong>{event.action_type.replaceAll("_", " ")}</strong>
              {" · "}
              {event.outcome}
              {" · "}
              {event.actor_role}
              {event.actor_user_id === null
                ? ""
                : ` #${event.actor_user_id}`}
              {" · "}
              {event.resource_type}
              {event.resource_id === null ? "" : ` #${event.resource_id}`}
              {" · "}
              {formatDate(event.created_at)}
              {event.request_id !== null && (
                <small> · Request {event.request_id}</small>
              )}
              {event.reason !== null && <p>{event.reason}</p>}
            </li>
          ))}
        </ol>
      </section>
    </main>
  );
}
