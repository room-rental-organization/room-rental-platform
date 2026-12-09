import { describe, expect, it } from "vitest";
import { adminDestinations, adminReturnPath } from "./adminRoutes";

const origin = "https://rooms.example.test";

describe("administrator return destinations", () => {
  it("allows installed admin destinations without forwarding query data", () => {
    expect(adminReturnPath("/admin", origin)).toBe("/admin");
    for (const { path } of adminDestinations) {
      expect(adminReturnPath(path + "?returnTo=/account#untrusted", origin)).toBe(path);
    }
  });

  it.each(["/admin/future", "/administrator", "/tenant", "//other.test/admin", "/\\other.test/admin", "https://rooms.example.test/admin"])(
    "rejects unrelated, undeclared or external paths (%s)", (destination) => {
      expect(adminReturnPath(destination, origin)).toBeNull();
    },
  );
});
