import { useEffect, useState } from "react";

import {
  addAdminSupportCaseNote,
  assignAdminSupportCase,
  getAdminSupportCaseHistory,
  getAdminSupportCases,
  getMyAdminPermissions,
  updateAdminSupportCase,
  type AdminPermission,
  type AdminSupportCaseRecord,
  type SupportCaseCategory,
  type SupportCaseHistoryRecord,
  type SupportCasePriority,
  type SupportCaseStatus,
  type UserProfile,
} from "../api";

type AdminSupportCasesPageProps = {
  accessToken: string;
  profile: UserProfile;
  onBack: () => void;
};

const statuses: SupportCaseStatus[] = [
  "open",
  "in_progress",
  "waiting_on_user",
  "resolved",
  "closed",
];
const priorities: SupportCasePriority[] = ["low", "normal", "high", "urgent"];
const categories: SupportCaseCategory[] = [
  "account_assistance",
  "listing_assistance",
  "verification_problem",
  "payment_subscription_dispute",
  "technical_support",
  "other",
];

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Support cases are temporarily unavailable.";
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

export default function AdminSupportCasesPage({
  accessToken,
  profile,
  onBack,
}: AdminSupportCasesPageProps) {
  const [cases, setCases] = useState<AdminSupportCaseRecord[]>([]);
  const [permissions, setPermissions] = useState<AdminPermission[]>([]);
  const [statusFilter, setStatusFilter] = useState<SupportCaseStatus | "">("open");
  const [categoryFilter, setCategoryFilter] = useState<SupportCaseCategory | "">("");
  const [query, setQuery] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [histories, setHistories] = useState<
    Record<number, SupportCaseHistoryRecord[]>
  >({});
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [nextStatuses, setNextStatuses] = useState<
    Record<number, SupportCaseStatus>
  >({});
  const [nextPriorities, setNextPriorities] = useState<
    Record<number, SupportCasePriority>
  >({});
  const [busyCaseId, setBusyCaseId] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function loadCases(): Promise<void> {
    try {
      const currentCases = await getAdminSupportCases(accessToken, {
        status: statusFilter || undefined,
        category: categoryFilter || undefined,
        query: appliedQuery || undefined,
      });
      setCases(currentCases);
      setErrorMessage(null);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    }
  }

  useEffect(() => {
    let active = true;
    async function load(): Promise<void> {
      try {
        const [currentPermissions, currentCases] = await Promise.all([
          getMyAdminPermissions(accessToken),
          getAdminSupportCases(accessToken, {
            status: statusFilter || undefined,
            category: categoryFilter || undefined,
            query: appliedQuery || undefined,
          }),
        ]);
        if (active) {
          setPermissions(currentPermissions);
          setCases(currentCases);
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
  }, [accessToken, appliedQuery, categoryFilter, statusFilter]);

  const canManage = permissions.includes("support.manage");

  async function runAction(
    caseId: number,
    action: () => Promise<unknown>,
  ): Promise<void> {
    setBusyCaseId(caseId);
    setErrorMessage(null);
    setNotice(null);
    try {
      await action();
      await loadCases();
      setNotice(`Support case #${caseId} was updated.`);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setBusyCaseId(null);
    }
  }

  async function toggleHistory(caseId: number): Promise<void> {
    if (histories[caseId] !== undefined) {
      setHistories((current) => {
        const next = { ...current };
        delete next[caseId];
        return next;
      });
      return;
    }
    try {
      const history = await getAdminSupportCaseHistory(accessToken, caseId);
      setHistories((current) => ({ ...current, [caseId]: history }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    }
  }

  return (
    <main className="page-shell">
      <section className="admin-accounts-page">
        <header className="admin-accounts-header">
          <div>
            <p className="eyebrow">ADMIN WORKSPACE · CUSTOMER SUPPORT</p>
            <h1>Support cases</h1>
            <p>Review and document assistance requests. Safety allegations remain in Reports.</p>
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
        <form
          className="admin-user-card"
          onSubmit={(event) => {
            event.preventDefault();
            setAppliedQuery(query.trim());
          }}
        >
          <label>
            Search subject or record / requester ID
            <input
              onChange={(event) => setQuery(event.target.value)}
              value={query}
            />
          </label>
          <label>
            Status
            <select
              onChange={(event) =>
                setStatusFilter(
                  statuses.find((value) => value === event.target.value) ?? "",
                )
              }
              value={statusFilter}
            >
              <option value="">All statuses</option>
              {statuses.map((status) => (
                <option key={status} value={status}>{status.replaceAll("_", " ")}</option>
              ))}
            </select>
          </label>
          <label>
            Category
            <select
              onChange={(event) =>
                setCategoryFilter(
                  categories.find((value) => value === event.target.value) ?? "",
                )
              }
              value={categoryFilter}
            >
              <option value="">All categories</option>
              {categories.map((category) => (
                <option key={category} value={category}>
                  {category.replaceAll("_", " ")}
                </option>
              ))}
            </select>
          </label>
          <button className="secondary-button" type="submit">Search</button>
        </form>

        {isLoading ? (
          <p role="status">Loading support cases…</p>
        ) : cases.length === 0 ? (
          <p>No support cases match these filters.</p>
        ) : (
          <div className="admin-user-list">
            {cases.map((supportCase) => (
              <article className="admin-user-card" key={supportCase.case_id}>
                <div>
                  <strong>#{supportCase.case_id} · {supportCase.subject}</strong>
                  <p>
                    Requester #{supportCase.requester_user_id}
                    {" · "}{supportCase.category.replaceAll("_", " ")}
                    {" · "}{supportCase.status.replaceAll("_", " ")}
                    {" · "}{supportCase.priority}
                    {" · Created "}{formatDate(supportCase.created_at)}
                  </p>
                  <p>{supportCase.details}</p>
                  <p>
                    Assigned to{" "}
                    {supportCase.assigned_admin_user_id === null
                      ? "nobody"
                      : `admin #${supportCase.assigned_admin_user_id}`}
                  </p>
                  {supportCase.resolution_note !== null && (
                    <p><strong>Resolution:</strong> {supportCase.resolution_note}</p>
                  )}
                  {canManage && (
                    <div className="admin-user-actions">
                      <button
                        className="secondary-button"
                        disabled={
                          busyCaseId === supportCase.case_id ||
                          supportCase.assigned_admin_user_id === profile.user_id
                        }
                        onClick={() =>
                          void runAction(supportCase.case_id, () =>
                            assignAdminSupportCase(
                              accessToken,
                              supportCase.case_id,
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
                        Status
                        <select
                          onChange={(event) =>
                            setNextStatuses((current) => ({
                              ...current,
                              [supportCase.case_id]:
                                statuses.find(
                                  (value) => value === event.target.value,
                                ) ?? supportCase.status,
                            }))
                          }
                          value={nextStatuses[supportCase.case_id] ?? supportCase.status}
                        >
                          {statuses.map((status) => (
                            <option key={status} value={status}>
                              {status.replaceAll("_", " ")}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label>
                        Priority
                        <select
                          onChange={(event) =>
                            setNextPriorities((current) => ({
                              ...current,
                              [supportCase.case_id]:
                                priorities.find(
                                  (value) => value === event.target.value,
                                ) ?? supportCase.priority,
                            }))
                          }
                          value={nextPriorities[supportCase.case_id] ?? supportCase.priority}
                        >
                          {priorities.map((priority) => (
                            <option key={priority} value={priority}>{priority}</option>
                          ))}
                        </select>
                      </label>
                      <label>
                        Decision / update note
                        <textarea
                          onChange={(event) =>
                            setNotes((current) => ({
                              ...current,
                              [supportCase.case_id]: event.target.value,
                            }))
                          }
                          rows={2}
                          value={notes[supportCase.case_id] ?? ""}
                        />
                      </label>
                      <button
                        className="primary-button"
                        disabled={
                          busyCaseId === supportCase.case_id ||
                          ((nextStatuses[supportCase.case_id] ?? supportCase.status) ===
                            supportCase.status &&
                            (nextPriorities[supportCase.case_id] ?? supportCase.priority) ===
                              supportCase.priority) ||
                          ((nextStatuses[supportCase.case_id] ?? supportCase.status) ===
                            "resolved" ||
                            (nextStatuses[supportCase.case_id] ?? supportCase.status) ===
                              "closed") &&
                            !(notes[supportCase.case_id]?.trim())
                        }
                        onClick={() =>
                          void runAction(supportCase.case_id, () => {
                            const nextStatus =
                              nextStatuses[supportCase.case_id] ?? supportCase.status;
                            const nextPriority =
                              nextPriorities[supportCase.case_id] ?? supportCase.priority;
                            const note = notes[supportCase.case_id]?.trim();
                            return updateAdminSupportCase(
                              accessToken,
                              supportCase.case_id,
                              {
                                ...(nextStatus === supportCase.status
                                  ? {}
                                  : { status: nextStatus }),
                                ...(nextPriority === supportCase.priority
                                  ? {}
                                  : { priority: nextPriority }),
                                ...(note ? { note } : {}),
                              },
                            );
                          })
                        }
                        type="button"
                      >
                        Save case changes
                      </button>
                      <button
                        className="secondary-button"
                        disabled={
                          busyCaseId === supportCase.case_id ||
                          !(notes[supportCase.case_id]?.trim())
                        }
                        onClick={() =>
                          void runAction(supportCase.case_id, async () => {
                            const history = await addAdminSupportCaseNote(
                              accessToken,
                              supportCase.case_id,
                              notes[supportCase.case_id],
                            );
                            setHistories((current) => ({
                              ...current,
                              [supportCase.case_id]: history,
                            }));
                            setNotes((current) => ({
                              ...current,
                              [supportCase.case_id]: "",
                            }));
                          })
                        }
                        type="button"
                      >
                        Add internal note
                      </button>
                    </div>
                  )}
                  <button
                    className="secondary-button"
                    onClick={() => void toggleHistory(supportCase.case_id)}
                    type="button"
                  >
                    {histories[supportCase.case_id] === undefined
                      ? "View history"
                      : "Hide history"}
                  </button>
                  {histories[supportCase.case_id] !== undefined && (
                    <ol>
                      {histories[supportCase.case_id].map((entry) => (
                        <li key={entry.history_id}>
                          {entry.action.replaceAll("_", " ")}
                          {" · Admin / user #"}{entry.actor_user_id}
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
