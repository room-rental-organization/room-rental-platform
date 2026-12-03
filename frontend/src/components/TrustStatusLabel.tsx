import type { PublicTrustStatus } from "../api";
import "./TrustStatusLabel.css";

const statusLabels: Record<PublicTrustStatus, string> = {
  verified: "Verified",
  under_review: "Under review",
  rejected: "Rejected",
  expired: "Expired",
  unverified: "Not verified",
};

function formatConfirmedAt(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat("en-ZA", {
    dateStyle: "medium",
  }).format(date);
}

export default function TrustStatusLabel({
  status,
  confirmedAt,
}: {
  status: PublicTrustStatus;
  confirmedAt?: string | null;
}) {
  const confirmedDate =
    (status === "verified" || status === "expired") &&
    confirmedAt !== undefined &&
    confirmedAt !== null
      ? formatConfirmedAt(confirmedAt)
      : "";

  return (
    <span className="trust-status-value">
      <span className={`trust-status trust-status--${status}`}>
        {statusLabels[status]}
      </span>
      {confirmedDate !== "" && (
        <small>
          Last confirmed{" "}
          <time dateTime={confirmedAt ?? undefined}>{confirmedDate}</time>
        </small>
      )}
    </span>
  );
}
