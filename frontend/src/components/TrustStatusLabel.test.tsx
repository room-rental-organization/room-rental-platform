import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import TrustStatusLabel from "./TrustStatusLabel";

describe("TrustStatusLabel", () => {
  it("displays an approved indicator with its confirmation date", () => {
    const markup = renderToStaticMarkup(
      <TrustStatusLabel
        confirmedAt="2026-11-30T08:00:00Z"
        status="verified"
      />,
    );

    expect(markup).toContain("trust-status--verified");
    expect(markup).toContain("Last confirmed");
  });

  it("never styles expired verification as verified", () => {
    const markup = renderToStaticMarkup(
      <TrustStatusLabel
        confirmedAt="2025-01-01T08:00:00Z"
        status="expired"
      />,
    );

    expect(markup).toContain("Expired");
    expect(markup).toContain("Last confirmed");
    expect(markup).not.toContain("trust-status--verified");
  });

  it("shows a confirmation date only for confirmed statuses", () => {
    const markup = renderToStaticMarkup(
      <TrustStatusLabel
        confirmedAt="2025-01-01T08:00:00Z"
        status="under_review"
      />,
    );

    expect(markup).toContain("Under review");
    expect(markup).not.toContain("Last confirmed");
    expect(markup).not.toContain("trust-status--verified");
  });

  it("never styles rejected verification as approved", () => {
    const markup = renderToStaticMarkup(
      <TrustStatusLabel
        confirmedAt="2025-01-01T08:00:00Z"
        status="rejected"
      />,
    );

    expect(markup).toContain("Rejected");
    expect(markup).not.toContain("Last confirmed");
    expect(markup).not.toContain("trust-status--verified");
  });
});
