import { useEffect, useState } from "react";

import {
  addAdminAbuseIndicatorNote,
  assignAdminAbuseIndicator,
  getAdminAbuseIndicatorHistory,
  getAdminAbuseIndicators,
  getMyAdminPermissions,
  updateAdminAbuseIndicator,
  type AbuseIndicatorHistoryRecord,
  type AbuseIndicatorRecord,
  type AbuseIndicatorStatus,
  type AdminPermission,
  type UserProfile,
} from "../api";

type AdminAbuseIndicatorsPageProps = {
  accessToken: string;
  profile: UserProfile;
  onBack: () => void;
};

const reviewStatuses = [
  "investigating",
  "false_positive",
  "confirmed",
  "resolved",
] as const satisfies readonly AbuseIndicatorStatus[];
const indicatorStatuses: AbuseIndicatorStatus[] = [
  "open",
  "investigating",
  "false_positive",
  "confirmed",
  "resolved",
];

const signalLabels: Record<AbuseIndicatorRecord["signal_type"], string> = {
  repeated_reports: "Repeated reports",
  listing_activity: "Frequent listing activity",
  failed_authentication: "Repeated failed sign-ins",
  frequent_enquiries: "Frequent enquiries",
  duplicate_enquiries: "Duplicate enquiry attempts",
  contact_sharing_attempts: "Blocked contact-sharing attempts",
  unusual_admin_activity: "Unusually frequent administrator activity",
};

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Abuse indicators are temporarily unavailable.";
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

export default function AdminAbuseIndicatorsPage({
  accessToken,
  profile,
  onBack,
}: AdminAbuseIndicatorsPageProps) {
  const [indicators, setIndicators] = useState<AbuseIndicatorRecord[]>([]);
  const [permissions, setPermissions] = useState<AdminPermission[]>([]);
  const [statusFilter, setStatusFilter] = useState<AbuseIndicatorStatus | "">(
    "open",
  );
  const [histories, setHistories] = useState<
    Record<number, AbuseIndicatorHistoryRecord[]>
  >({});
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [nextStatuses, setNextStatuses] = useState<
    Record<number, (typeof reviewStatuses)[number]>
  >({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function loadIndicators(): Promise<void> {
    try {
      setIndicators(
        await getAdminAbuseIndicators(accessToken, {
          status: statusFilter || undefined,
        }),
      );
      setErrorMessage(null);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    }
  }

  useEffect(() => {
    let active = true;
    async function load(): Promise<void> {
      try {
        const [currentPermissions, currentIndicators] = await Promise.all([
          getMyAdminPermissions(accessToken),
          getAdminAbuseIndicators(accessToken, {
            status: statusFilter || undefined,
          }),
        ]);
        if (active) {
          setPermissions(currentPermissions);
          setIndicators(currentIndicators);
          setErrorMessage(null);
        }
      } catch (error: unknown) {
        if (active) setErrorMessage(getErrorMessage(error));
      } finally {
        if (active) setIsLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [accessToken, statusFilter]);

  const canManage = permissions.includes("abuse.manage");

  async function runAction(
    indicatorId: number,
    action: () => Promise<unknown>,
  ): Promise<void> {
    setBusyId(indicatorId);
    setErrorMessage(null);
    setNotice(null);
    try {
      await action();
      await loadIndicators();
      setNotice(`Indicator #${indicatorId} was updated.`);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setBusyId(null);
    }
  }

  async function toggleHistory(indicatorId: number): Promise<void> {
    if (histories[indicatorId] !== undefined) {
      setHistories((current) => {
        const next = { ...current };
        delete next[indicatorId];
        return next;
      });
      return;
    }
    try {
      const history = await getAdminAbuseIndicatorHistory(accessToken, indicatorId);
      setHistories((current) => ({ ...current, [indicatorId]: history }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    }
  }

  return (
    <main className="page-shell">
      <section className="admin-accounts-page">
        <header className="admin-accounts-header">
          <div>
            <p className="eyebrow">ADMIN WORKSPACE · INVESTIGATIONS</p>
            <h1>Abuse indicators</h1>
            <p>
              Indicators are investigation leads, not confirmed violations.
              They never trigger account restrictions automatically.
            </p>
          </div>
          <button className="secondary-button" onClick={onBack} type="button">
            Operations home
          </button>
        </header>
        {errorMessage !== null && (
          <p className="message message-error" role="alert">{errorMessage}</p>
        )}
        {notice !== null && (
          <p className="message message-success" role="status">{notice}</p>
        )}
        <label>
          Indicator status
          <select
            onChange={(event) =>
              setStatusFilter(
                indicatorStatuses.find(
                  (status) => status === event.target.value,
                ) ?? "",
              )
            }
            value={statusFilter}
          >
            <option value="open">Open</option>
            <option value="investigating">Investigating</option>
            <option value="false_positive">False positive</option>
            <option value="confirmed">Confirmed</option>
            <option value="resolved">Resolved</option>
            <option value="">All statuses</option>
          </select>
        </label>

        {isLoading ? (
          <p role="status">Loading abuse indicators…</p>
        ) : indicators.length === 0 ? (
          <p>No indicators match this status.</p>
        ) : (
          <div className="admin-user-list">
            {indicators.map((indicator) => (
              <article className="admin-user-card" key={indicator.indicator_id}>
                <div>
                  <strong>
                    #{indicator.indicator_id} · {signalLabels[indicator.signal_type]}
                  </strong>
                  <p>
                    {indicator.priority.toUpperCase()} · {indicator.status.replaceAll("_", " ")}
                    {" · "}Subject {indicator.subject_type} #{indicator.subject_id}
                    {indicator.related_resource_id === null
                      ? ""
                      : ` · Related ${indicator.related_resource_type ?? "record"} #${indicator.related_resource_id}`}
                  </p>
                  <p>
                    {indicator.observation_count} observed against a threshold of{" "}
                    {indicator.threshold} in {indicator.window_minutes} minutes.
                    {" Last detected "}{formatDate(indicator.last_detected_at)}.
                  </p>
                  <p>
                    Assigned to{" "}
                    {indicator.assigned_admin_user_id === null
                      ? "nobody"
                      : `admin #${indicator.assigned_admin_user_id}`}
                  </p>
                  {canManage && indicator.status !== "false_positive" &&
                    indicator.status !== "confirmed" &&
                    indicator.status !== "resolved" && (
                      <div className="admin-user-actions">
                        <button
                          className="secondary-button"
                          disabled={
                            busyId === indicator.indicator_id ||
                            indicator.assigned_admin_user_id === profile.user_id
                          }
                          onClick={() =>
                            void runAction(indicator.indicator_id, () =>
                              assignAdminAbuseIndicator(
                                accessToken,
                                indicator.indicator_id,
                                profile.user_id,
                                "Assigned to self for investigation.",
                              ),
                            )
                          }
                          type="button"
                        >
                          Assign to me
                        </button>
                        <label>
                          Investigation outcome
                          <select
                            onChange={(event) =>
                              setNextStatuses((current) => ({
                                ...current,
                                [indicator.indicator_id]:
                                  reviewStatuses.find(
                                    (value) => value === event.target.value,
                                  ) ?? "investigating",
                              }))
                            }
                            value={nextStatuses[indicator.indicator_id] ?? "investigating"}
                          >
                            {reviewStatuses.map((status) => (
                              <option key={status} value={status}>
                                {status.replaceAll("_", " ")}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          Investigation note / outcome reason
                          <textarea
                            onChange={(event) =>
                              setNotes((current) => ({
                                ...current,
                                [indicator.indicator_id]: event.target.value,
                              }))
                            }
                            rows={3}
                            value={notes[indicator.indicator_id] ?? ""}
                          />
                        </label>
                        <button
                          className="primary-button"
                          disabled={
                            busyId === indicator.indicator_id ||
                            !(notes[indicator.indicator_id]?.trim())
                          }
                          onClick={() =>
                            void runAction(indicator.indicator_id, () =>
                              updateAdminAbuseIndicator(
                                accessToken,
                                indicator.indicator_id,
                                nextStatuses[indicator.indicator_id] ?? "investigating",
                                notes[indicator.indicator_id],
                              ),
                            )
                          }
                          type="button"
                        >
                          Record investigation
                        </button>
                        <button
                          className="secondary-button"
                          disabled={
                            busyId === indicator.indicator_id ||
                            !(notes[indicator.indicator_id]?.trim())
                          }
                          onClick={() =>
                            void runAction(indicator.indicator_id, async () => {
                              const history = await addAdminAbuseIndicatorNote(
                                accessToken,
                                indicator.indicator_id,
                                notes[indicator.indicator_id],
                              );
                              setHistories((current) => ({
                                ...current,
                                [indicator.indicator_id]: history,
                              }));
                              setNotes((current) => ({
                                ...current,
                                [indicator.indicator_id]: "",
                              }));
                            })
                          }
                          type="button"
                        >
                          Add investigation note
                        </button>
                      </div>
                    )}
                  {indicator.resolution_note !== null && (
                    <p><strong>Documented outcome:</strong> {indicator.resolution_note}</p>
                  )}
                  <button
                    className="secondary-button"
                    onClick={() => void toggleHistory(indicator.indicator_id)}
                    type="button"
                  >
                    {histories[indicator.indicator_id] === undefined
                      ? "View history"
                      : "Hide history"}
                  </button>
                  {histories[indicator.indicator_id] !== undefined && (
                    <ol>
                      {histories[indicator.indicator_id].map((entry) => (
                        <li key={entry.history_id}>
                          {entry.action.replaceAll("_", " ")}
                          {" · Admin #"}{entry.actor_user_id}
                          {" · "}{formatDate(entry.created_at)}
                          {entry.note === null ? "" : ` · ${entry.note}`}
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
