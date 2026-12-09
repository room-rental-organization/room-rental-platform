import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import {
  createSupportCase,
  getMySupportCases,
  type SupportCaseCategory,
  type SupportCaseStatus,
} from "../api";
import { useInventoryQuery } from "./useInventoryQuery";
import "./SupportCasesPage.css";

type SupportCasesPageProps = {
  accessToken: string;
  onBack: () => void;
};

const categories: Record<SupportCaseCategory, string> = {
  account_assistance: "Account assistance",
  listing_assistance: "Listing assistance",
  verification_problem: "Verification problem",
  payment_subscription_dispute: "Payment or subscription assistance",
  technical_support: "Technical support",
  other: "Other",
};

const statuses: Record<SupportCaseStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  waiting_on_user: "Waiting for your reply",
  resolved: "Resolved",
  closed: "Closed",
};

const updatedDate = new Intl.DateTimeFormat("en-ZA", {
  dateStyle: "medium", timeStyle: "short",
});

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : updatedDate.format(date);
}

export default function SupportCasesPage({ accessToken, onBack }: SupportCasesPageProps) {
  const readHistory = useCallback((signal: AbortSignal) => getMySupportCases(accessToken, signal), [accessToken]);
  const history = useInventoryQuery(readHistory);
  const [category, setCategory] = useState<SupportCaseCategory>("account_assistance");
  const [subject, setSubject] = useState("");
  const [details, setDetails] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [notice, setNotice] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const submission = useRef<AbortController | null>(null);
  useEffect(() => () => submission.current?.abort(), []);

  async function submitCase(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submission.current) return;

    const subjectText = subject.trim();
    const detailsText = details.trim();
    setNotice("");
    if (subjectText.length < 4 || detailsText.length < 10) {
      setSubmitError("Enter a subject of at least 4 characters and a description of at least 10 characters.");
      return;
    }

    const controller = new AbortController();
    submission.current = controller;
    setIsSubmitting(true);
    setSubmitError("");
    try {
      await createSupportCase(accessToken, { category, subject: subjectText, details: detailsText }, controller.signal);
      if (controller.signal.aborted) return;
      setSubject("");
      setDetails("");
      setNotice("Your support request has been submitted.");
      history.retry();
    } catch (error) {
      if (!controller.signal.aborted) setSubmitError(error instanceof Error ? error.message : "Your request could not be submitted. Please try again.");
    } finally {
      submission.current = null;
      if (!controller.signal.aborted) setIsSubmitting(false);
    }
  }

  return (
    <section className="support-page" aria-labelledby="support-page-title">
      <header className="workspace-heading">
        <div>
          <h1 id="support-page-title">Support requests</h1>
          <p>Get help with your account, listings, or verification.</p>
        </div>
        <button className="secondary-button" onClick={onBack} type="button">Back to dashboard</button>
      </header>

      <p className="support-safety">
        Use <strong>Report an issue</strong> for suspicious users, harassment, misleading listings, or suspicious payment requests.
      </p>

      <form className="workspace-card support-panel" aria-labelledby="request-help-title" onSubmit={(event) => void submitCase(event)}>
        <h2 id="request-help-title">Request help</h2>
        <div className="support-form-fields">
          <label className="support-field">
            Topic
            <select value={category} disabled={isSubmitting}
              onChange={(event) => setCategory(event.currentTarget.value as SupportCaseCategory)}>
              {Object.entries(categories).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label className="support-field">
            Subject
            <input name="subject" maxLength={160} minLength={4} required disabled={isSubmitting}
              value={subject} onChange={(event) => setSubject(event.currentTarget.value)} />
          </label>
          <label className="support-field support-field-details">
            What do you need help with?
            <textarea name="details" maxLength={5000} minLength={10} required rows={5} disabled={isSubmitting}
              value={details} onChange={(event) => setDetails(event.currentTarget.value)} />
          </label>
        </div>
        {submitError && <p className="message message-error" role="alert">{submitError}</p>}
        {notice && <p className="message message-success" role="status">{notice}</p>}
        <button className="primary-button support-submit" disabled={isSubmitting} type="submit">
          {isSubmitting ? "Submitting…" : "Submit support request"}
        </button>
      </form>

      <section className="workspace-card support-panel" aria-labelledby="my-support-cases">
        <h2 id="my-support-cases">Your requests</h2>
        {history.result.status === "loading" ? (
          <p role="status">Loading your support requests…</p>
        ) : history.result.status === "error" ? (
          <div className="support-history-error">
            <p role="alert">Your support requests could not be loaded.</p>
            <button className="secondary-button" type="button" onClick={history.retry}>Retry requests</button>
          </div>
        ) : history.result.data.length === 0 ? (
          <p className="support-empty">You have not submitted a support request yet.</p>
        ) : (
          <ul className="support-case-list">
            {history.result.data.map((supportCase) => (
              <li key={supportCase.case_id}>
                <article>
                  <div className="support-case-heading">
                    <h3>{supportCase.subject}</h3>
                    <span className="support-case-status">{statuses[supportCase.status]}</span>
                  </div>
                  <p className="support-case-context">
                    #{supportCase.case_id} · {categories[supportCase.category]} · Updated {formatDate(supportCase.updated_at)}
                  </p>
                  <p className="support-case-details">{supportCase.details}</p>
                  {supportCase.resolution_note !== null && (
                    <p className="support-case-details"><strong>Resolution:</strong> {supportCase.resolution_note}</p>
                  )}
                </article>
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
