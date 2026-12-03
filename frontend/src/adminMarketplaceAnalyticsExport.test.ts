import { describe, expect, it } from "vitest";

import { buildAdminAnalyticsCsv } from "./adminMarketplaceAnalyticsExport";

describe("buildAdminAnalyticsCsv", () => {
  it("quotes CSV values and marks unavailable values explicitly", () => {
    const csv = buildAdminAnalyticsCsv([
      {
        section: "Inventory",
        metric: "Registered landlords",
        value: 12,
        definition: 'Current count of "landlord" roles.',
      },
      {
        section: "Payments",
        metric: "Exceptions",
        value: null,
        definition: "No payment records exist.",
      },
    ]);

    expect(csv).toContain('"Registered landlords","12"');
    expect(csv).toContain('"Current count of ""landlord"" roles."');
    expect(csv).toContain('"Exceptions","Unavailable"');
  });

  it("neutralizes spreadsheet formulas in string values", () => {
    const csv = buildAdminAnalyticsCsv([
      {
        section: "Source",
        metric: "Definition",
        value: "=IMPORTDATA(\"https://example.test\")",
        definition: "A recorded metric.",
      },
    ]);

    expect(csv).toContain(`"'=IMPORTDATA(""https://example.test"")"`);
  });
});
