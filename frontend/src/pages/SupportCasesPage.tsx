import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  createSupportCase,
  getMySupportCases,
  type SupportCaseCategory,
  type SupportCaseRecord,
  type UserProfile,
} from "../api";

type SupportCasesPageProps = {
  accessToken: string;
  profile: UserProfile;
  onBack: () => void;
};

const categories: Array<{ value: SupportCaseCategory; label: string }> = [
  { value: "account_assistance", label: "Account assistance" },
  { value: "listing_assistance", label: "Listing assistance" },
  { value: "verification_problem", label: "Verification problem" },
  {
    value: "payment_subscription_dispute",
    label: "Payment or subscription assistance",
  },
  { value: "technical_support", label: "Technical support" },
  { value: "other", label: "Other" },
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

export default function SupportCasesPage({
  accessToken,
  profile,
  onBack,
}: SupportCasesPageProps) {
  const [cases, setCases] = useState<SupportCaseRecord[]>([]);
  const [category, setCategory] =
    useState<SupportCaseCategory>("account_assistance");
  const [subject, setSubject] = useState("");
  const [details, setDetails] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function loadCases(): Promise<void> {
    try {
      setCases(await getMySupportCases(accessToken));
      setErrorMessage(null);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    void loadCases();
  }, [accessToken]);

  async function submitCase(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault();
    setIsSubmitting(true);
    setErrorMessage(null);
    setNotice(null);
    try {
      await createSupportCase(accessToken, { category, subject, details });
      setSubject("");
      setDetails("");
      setNotice("Your support request has been submitted.");
      await loadCases();
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <section className="admin-accounts-page">
      <header className="admin-accounts-header">
        <div>
          <p className="eyebrow">ROOM RENTALS · HELP</p>
          <h1>Support requests</h1>
          <p>
            Hi {profile.full_name}, send an assistance request or check its
            progress.
          </p>
        </div>
        <button className="secondary-button" onClick={onBack} type="button">
          Back to dashboard
        </button>
      </header>

      <p>
        To report suspicious users, harassment, misleading listings or payment
        requests, use the separate <strong>Report an issue</strong> workflow.
        Support requests do not replace safety reports.
      </p>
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

      <form className="admin-user-card" onSubmit={(event) => void submitCase(event)}>
        <h2>Request help</h2>
        <label>
          Topic
          <select
            onChange={(event) =>
              setCategory(
                categories.find(
                  (option) => option.value === event.target.value,
                )?.value ?? "other",
              )
            }
            value={category}
          >
            {categories.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Subject
          <input
            maxLength={160}
            minLength={4}
            onChange={(event) => setSubject(event.target.value)}
            required
            value={subject}
          />
        </label>
        <label>
          What do you need help with?
          <textarea
            maxLength={5000}
            minLength={10}
            onChange={(event) => setDetails(event.target.value)}
            required
            rows={5}
            value={details}
          />
        </label>
        <button
          className="primary-button"
          disabled={isSubmitting}
          type="submit"
        >
          {isSubmitting ? "Submitting…" : "Submit support request"}
        </button>
      </form>

      <section aria-labelledby="my-support-cases">
        <h2 id="my-support-cases">Your requests</h2>
        {isLoading ? (
          <p role="status">Loading your support requests…</p>
        ) : cases.length === 0 ? (
          <p>You have not submitted a support request.</p>
        ) : (
          <div className="admin-user-list">
            {cases.map((supportCase) => (
              <article className="admin-user-card" key={supportCase.case_id}>
                <div>
                  <strong>
                    #{supportCase.case_id} · {supportCase.subject}
                  </strong>
                  <p>
                    {
                      categories.find(
                        (option) => option.value === supportCase.category,
                      )?.label
                    }
                    {" · "}
                    {supportCase.status.replaceAll("_", " ")}
                    {" · Updated "}
                    {formatDate(supportCase.updated_at)}
                  </p>
                  <p>{supportCase.details}</p>
                  {supportCase.resolution_note !== null && (
                    <p>
                      <strong>Resolution:</strong>{" "}
                      {supportCase.resolution_note}
                    </p>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </section>
  );
}
