import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  confirmWhatsAppVerification,
  getAccountPhoneVerificationStatus,
  getMyListings,
  getMyTrustVerifications,
  resubmitTrustVerification,
  startAccountPhoneVerification,
  submitTrustVerification,
  uploadTrustVerificationEvidence,
  type AccountPhoneVerificationStatus,
  type TrustVerificationRequest,
  type TrustVerificationType,
  type UserProfile,
} from "../api";
import type { Listing } from "../types/listing";

type LandlordTrustPageProps = {
  accessToken: string;
  profile: UserProfile;
  workspaceRole: "tenant" | "landlord";
  onBackToDashboard: () => void;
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

function statusLabel(status: TrustVerificationRequest["status"]): string {
  return status.replaceAll("_", " ");
}

export default function LandlordTrustPage({
  accessToken,
  profile,
  workspaceRole,
  onBackToDashboard,
}: LandlordTrustPageProps) {
  const [requests, setRequests] = useState<TrustVerificationRequest[]>([]);
  const [listings, setListings] = useState<Listing[]>([]);
  const [phoneStatus, setPhoneStatus] =
    useState<AccountPhoneVerificationStatus | null>(null);
  const [verificationType, setVerificationType] =
    useState<TrustVerificationType>(
      workspaceRole === "tenant" ? "tenant_identity" : "landlord_identity",
    );
  const [listingId, setListingId] = useState("");
  const [statement, setStatement] = useState("");
  const [evidenceDocument, setEvidenceDocument] = useState<File | null>(null);
  const evidenceInputRef = useRef<HTMLInputElement | null>(null);
  const [evidenceRequestId, setEvidenceRequestId] = useState<number | null>(
    null,
  );
  const [resubmissionId, setResubmissionId] = useState<number | null>(null);
  const [verificationTask, setVerificationTask] = useState<"phone" | "request" | "history" | null>(null);
  const taskPanel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (verificationTask !== null) taskPanel.current?.querySelector("h2")?.focus();
  }, [verificationTask]);
  const [phoneCode, setPhoneCode] = useState("");
  const [phoneConsent, setPhoneConsent] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSendingCode, setIsSendingCode] = useState(false);
  const [isConfirmingCode, setIsConfirmingCode] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function refresh(): Promise<void> {
    const [currentRequests, currentListings, phoneStatus] = await Promise.all([
      getMyTrustVerifications(accessToken),
      workspaceRole === "landlord"
        ? getMyListings(accessToken)
        : Promise.resolve([]),
      getAccountPhoneVerificationStatus(accessToken),
    ]);
    setRequests(currentRequests);
    setListings(currentListings);
    setPhoneStatus(phoneStatus);
  }

  useEffect(() => {
    setVerificationType(
      workspaceRole === "tenant" ? "tenant_identity" : "landlord_identity",
    );
  }, [workspaceRole]);

  useEffect(() => {
    let active = true;
    async function load(): Promise<void> {
      try {
        await refresh();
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
    void load();
    return () => {
      active = false;
    };
  }, [accessToken, workspaceRole]);

  async function uploadSelectedEvidence(requestId: number): Promise<void> {
    if (evidenceDocument === null) {
      return;
    }
    await uploadTrustVerificationEvidence(
      accessToken,
      requestId,
      evidenceDocument,
    );
    setEvidenceDocument(null);
    if (evidenceInputRef.current !== null) {
      evidenceInputRef.current.value = "";
    }
    setEvidenceRequestId(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsSubmitting(true);
    setErrorMessage(null);
    setNotice(null);
    try {
      let updatedRequest: TrustVerificationRequest;
      if (resubmissionId !== null) {
        updatedRequest = await resubmitTrustVerification(
          accessToken,
          resubmissionId,
          statement.trim(),
        );
        setNotice("Your updated verification request was resubmitted.");
      } else {
        updatedRequest = await submitTrustVerification(accessToken, {
          verification_type: verificationType,
          ...(verificationType === "property_authorization"
            ? { listing_id: Number(listingId) }
            : {}),
          evidence_statement: statement.trim(),
        });
        setNotice("Your verification request was submitted for review.");
      }
      setStatement("");
      setListingId("");
      setResubmissionId(null);
      setEvidenceRequestId(updatedRequest.request_id);
      if (evidenceDocument !== null) {
        setNotice(
          "Request saved. Upload the selected supporting document to complete your submission.",
        );
      }
      await refresh();
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsSubmitting(false);
    }
  }

  async function sendPhoneCode(): Promise<void> {
    setIsSendingCode(true);
    setErrorMessage(null);
    setNotice(null);
    try {
      const result = await startAccountPhoneVerification(accessToken);
      setNotice(result.detail);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsSendingCode(false);
    }
  }

  async function confirmPhoneCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsConfirmingCode(true);
    setErrorMessage(null);
    setNotice(null);
    try {
      await confirmWhatsAppVerification(accessToken, phoneCode.trim());
      const phoneStatus = await getAccountPhoneVerificationStatus(accessToken);
      setPhoneStatus(phoneStatus);
      setPhoneCode("");
      setNotice(
        phoneStatus.verified
          ? "Your account phone number is verified."
          : "The WhatsApp number was verified, but it does not match your account phone number.",
      );
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsConfirmingCode(false);
    }
  }

  const phoneVerified = phoneStatus?.verified === true;

  async function handleEvidenceUpload(): Promise<void> {
    if (evidenceRequestId === null || evidenceDocument === null) {
      return;
    }
    setIsSubmitting(true);
    setErrorMessage(null);
    setNotice(null);
    try {
      await uploadSelectedEvidence(evidenceRequestId);
      setNotice("Supporting document uploaded securely.");
      await refresh();
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="page-shell workspace-verification">
      <section
        aria-labelledby="trust-heading"
        style={{
          background: "#fff",
          border: "1px solid #e7e9ed",
          borderRadius: 14,
          margin: "0 auto",
          maxWidth: 920,
          padding: 28,
          width: "100%",
        }}
      >
        <button
          className="secondary-button"
          hidden={workspaceRole === "landlord"}
          onClick={onBackToDashboard}
          type="button"
        >
          Back to {workspaceRole} dashboard
        </button>
        <p className="eyebrow" style={{ marginTop: 24 }}>
          {workspaceRole === "tenant" ? "Tenant" : "Landlord"} workspace · Trust
          centre
        </p>
        <h1 id="trust-heading">
          {workspaceRole === "landlord"
            ? "Trust & Verification"
            : "Verification centre"}
        </h1>
        <p className="intro">
          Verification is reviewed by an administrator. It confirms checks at a
          point in time and does not guarantee that a person or property is
          completely risk-free.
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
        {isLoading ? (
          <p role="status">Loading your trust status...</p>
        ) : (
          <>
            <nav className="workspace-checklist" aria-label="Verification checklist">
              <button type="button" className="secondary-button" aria-pressed={verificationTask === "phone"}
                onClick={() => setVerificationTask("phone")}>WhatsApp phone ownership · {phoneVerified ? "Verified" : "Action required"}</button>
              <button type="button" className="secondary-button" aria-pressed={verificationTask === "request"}
                onClick={() => setVerificationTask("request")}>
                {workspaceRole === "tenant" ? "Request identity review" : "Request identity or property authorization review"}
              </button>
              <button type="button" className="secondary-button" aria-pressed={verificationTask === "history"}
                onClick={() => setVerificationTask("history")}>
                Review verification requests ({requests.length})
              </button>
            </nav>
            <div ref={taskPanel}>
            {verificationTask === "phone" && <section
              aria-labelledby="phone-trust-heading"
              style={{
                background: "#f7f9fa",
                border: "1px solid #e3e7ed",
                borderRadius: 10,
                marginBottom: 24,
                padding: 20,
              }}
            >
              <h2 id="phone-trust-heading" tabIndex={-1}>WhatsApp phone ownership</h2>
              <p>
                Status:{" "}
                <strong>
                  {phoneStatus?.status.replaceAll("_", " ") ??
                    (isLoading ? "Loading" : "Unavailable")}
                </strong>
              </p>
              {phoneStatus?.submitted_at !== null &&
                phoneStatus?.submitted_at !== undefined && (
                  <p>Submitted {formatDate(phoneStatus.submitted_at)}.</p>
                )}
              {phoneStatus?.reviewed_at !== null &&
                phoneStatus?.reviewed_at !== undefined && (
                  <p>Verified {formatDate(phoneStatus.reviewed_at)}.</p>
                )}
              {phoneStatus?.expires_at !== null &&
                phoneStatus?.expires_at !== undefined && (
                  <p>Phone verification expires {formatDate(phoneStatus.expires_at)}.</p>
                )}
              {!phoneVerified && (
                <>
                  <label style={{ display: "flex", gap: 9, marginBottom: 12 }}>
                    <input
                      checked={phoneConsent}
                      onChange={(event) =>
                        setPhoneConsent(event.target.checked)
                      }
                      type="checkbox"
                    />
                    I agree to verify my account number via WhatsApp. This also
                    links WhatsApp and opts this account into the existing
                    WhatsApp messaging flow.
                  </label>
                  <button
                    className="primary-button"
                    disabled={!phoneConsent || isSendingCode}
                    onClick={() => void sendPhoneCode()}
                    type="button"
                  >
                    {isSendingCode ? "Sending code..." : "Send verification code"}
                  </button>
                  <form
                    onSubmit={(event) => void confirmPhoneCode(event)}
                    style={{
                      alignItems: "end",
                      display: "flex",
                      flexWrap: "wrap",
                      gap: 10,
                      marginTop: 14,
                    }}
                  >
                    <label style={{ display: "grid", gap: 6 }}>
                      Six-digit code
                      <input
                        autoComplete="one-time-code"
                        inputMode="numeric"
                        maxLength={6}
                        onChange={(event) => setPhoneCode(event.target.value)}
                        pattern="[0-9]{6}"
                        required
                        value={phoneCode}
                      />
                    </label>
                    <button
                      className="secondary-button"
                      disabled={isConfirmingCode || phoneCode.length !== 6}
                      type="submit"
                    >
                      {isConfirmingCode ? "Checking..." : "Verify phone"}
                    </button>
                  </form>
                </>
              )}
            </section>}

            {verificationTask === "request" && <section
              aria-labelledby="verification-form-heading"
              style={{
                borderBottom: "1px solid #e7ecef",
                marginBottom: 24,
                paddingBottom: 24,
              }}
            >
              <h2 id="verification-form-heading" tabIndex={-1}>
                {resubmissionId === null
                  ? `Request ${workspaceRole === "tenant" ? "tenant identity" : "landlord identity or property authorization"} review`
                  : "Resubmit verification information"}
              </h2>
              <p>
                Do not enter identity numbers or bank details in your statement.
                Documents are encrypted in storage and accessible only to
                authorized administrators. Evidence is deleted after the
                configured retention period (30 days by default) following a
                decision, or following expiry if no decision is made.
              </p>
              <p>
                Requests that are not decided expire after the configured
                pending period (90 days by default). You can submit updated
                information after expiry.
              </p>
              {resubmissionId === null && (
                <>
                  {workspaceRole === "landlord" && (
                    <label
                      style={{ display: "grid", gap: 6, marginBottom: 12 }}
                    >
                      Verification type
                      <select
                        onChange={(event) =>
                          setVerificationType(
                            event.target.value as TrustVerificationType,
                          )
                        }
                        value={verificationType}
                      >
                        <option value="landlord_identity">
                          Landlord identity
                        </option>
                        <option value="property_authorization">
                          Property authorization
                        </option>
                      </select>
                    </label>
                  )}
                  {verificationType === "property_authorization" && (
                    <label
                      style={{
                        display: "grid",
                        gap: 6,
                        marginBottom: 12,
                      }}
                    >
                      Room
                      <select
                        onChange={(event) => setListingId(event.target.value)}
                        required
                        value={listingId}
                      >
                        <option value="">Select one of your rooms</option>
                        {listings.map((listing) => (
                          <option
                            key={listing.listing_id}
                            value={listing.listing_id}
                          >
                            {listing.title} · #{listing.listing_id}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </>
              )}
              <form className="auth-form" onSubmit={(event) => void handleSubmit(event)}>
                <label>
                  Non-sensitive statement
                  <textarea
                    maxLength={1000}
                    minLength={10}
                    onChange={(event) => setStatement(event.target.value)}
                    placeholder={
                      verificationType !== "property_authorization"
                        ? "Describe the identity information you are submitting for administrator review. Do not include identity numbers."
                        : "Describe your authority to advertise this property. Do not include document numbers."
                    }
                    required
                    rows={4}
                    value={statement}
                  />
                </label>
                <label style={{ display: "grid", gap: 6 }}>
                  Supporting document (PDF, JPEG or PNG, up to 10 MB)
                  <input
                    accept="application/pdf,image/jpeg,image/png"
                    onChange={(event) =>
                      setEvidenceDocument(event.target.files?.[0] ?? null)
                    }
                    ref={evidenceInputRef}
                    type="file"
                  />
                </label>
                {evidenceRequestId !== null && (
                  <p>
                    Upload target: verification request #{evidenceRequestId}.
                    Administrators need at least one document before they can
                    decide the request.
                  </p>
                )}
                {evidenceRequestId !== null && evidenceDocument !== null && (
                  <button
                    className="secondary-button"
                    disabled={isSubmitting}
                    onClick={() => void handleEvidenceUpload()}
                    type="button"
                  >
                    Upload document to this request
                  </button>
                )}
                <div style={{ display: "flex", gap: 8 }}>
                  <button
                    className="primary-button"
                    disabled={isSubmitting}
                    type="submit"
                  >
                    {isSubmitting ? "Submitting..." : "Submit for review"}
                  </button>
                  {resubmissionId !== null && (
                    <button
                      className="secondary-button"
                      onClick={() => {
                        setResubmissionId(null);
                        setStatement("");
                      }}
                      type="button"
                    >
                      Cancel
                    </button>
                  )}
                </div>
              </form>
            </section>}

            {verificationTask === "history" && <section aria-labelledby="verification-history-heading">
              <h2 id="verification-history-heading" tabIndex={-1}>Your verification requests</h2>
              {requests.length === 0 ? (
                <p>No verification requests yet.</p>
              ) : (
                <ol style={{ display: "grid", gap: 12, paddingLeft: 20 }}>
                  {requests.map((request) => (
                    <li key={request.request_id}>
                      <strong>
                        {request.verification_type === "tenant_identity"
                          ? "Tenant identity"
                          : request.verification_type === "landlord_identity"
                            ? "Landlord identity"
                            : `Property authorization · Room #${request.listing_id}`}
                      </strong>
                      {" · "}
                      <span className="role-chip">
                        {statusLabel(request.status)}
                      </span>
                      <p>Submitted {formatDate(request.submitted_at)}</p>
                      {request.decision_reason !== null && (
                        <p>{request.decision_reason}</p>
                      )}
                      {request.reviewed_at !== null && (
                        <p>Reviewed {formatDate(request.reviewed_at)}.</p>
                      )}
                      {request.expires_at !== null && (
                        <p>Verification expires {formatDate(request.expires_at)}.</p>
                      )}
                      {(request.status === "rejected" ||
                        request.status === "needs_information") && (
                        <button
                          className="secondary-button"
                          onClick={() => {
                            setVerificationTask("request");
                            setResubmissionId(request.request_id);
                            setVerificationType(request.verification_type);
                            setStatement("");
                            window.scrollTo({ top: 0, behavior: "smooth" });
                          }}
                          type="button"
                        >
                          Resubmit
                        </button>
                      )}
                      {request.status === "pending" && (
                        <button
                          className="secondary-button"
                          onClick={() => {
                            setVerificationTask("request");
                            setEvidenceRequestId(request.request_id);
                            window.scrollTo({ top: 0, behavior: "smooth" });
                          }}
                          type="button"
                        >
                          Select for document upload
                        </button>
                      )}
                    </li>
                  ))}
                </ol>
              )}
            </section>}
            </div>
          </>
        )}
        <p style={{ color: "#667780", fontSize: 13, marginTop: 24 }}>
          Signed in as {profile.full_name}. Verification does not constitute a
          guarantee of safety.
        </p>
      </section>
    </main>
  );
}
