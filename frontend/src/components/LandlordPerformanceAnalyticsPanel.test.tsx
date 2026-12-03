import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import LandlordPerformanceAnalyticsPanel from "./LandlordPerformanceAnalyticsPanel";
import type { Listing } from "../types/listing";

describe("landlord performance analytics panel", () => {
  it("offers period and owned-listing filters without tenant details", () => {
    const listing: Listing = {
      listing_id: 12,
      area_id: 3,
      title: "Garden room",
      description: "Private room",
      room_type: "single_room",
      monthly_rent: "4200.00",
      deposit_amount: "4200.00",
      address: "1 Main Road",
      date_available: "2026-03-01",
      status: "active",
      created_at: "2026-01-01T00:00:00",
      photos: [],
      amenities: [],
    };
    const secondRoom = {
      ...listing,
      listing_id: 13,
      title: "Back room",
    };

    const markup = renderToStaticMarkup(
      <LandlordPerformanceAnalyticsPanel
        accessToken="landlord-token"
        listings={[listing, secondRoom]}
      />,
    );

    expect(markup).toContain("Performance analytics");
    expect(markup).toContain("Apply filters");
    expect(markup).toContain("Garden room (#12)");
    expect(markup).toContain("Property");
    expect(markup.match(/1 Main Road/g)).toHaveLength(1);
    expect(markup).toContain("No tenant contact details");
    expect(markup).not.toContain("tenant_id");
    expect(markup).not.toContain("tenant@example.com");
  });
});
