import type { AdminPermission } from "../api";

export const adminSections = [
  { id: "overview", label: "Overview", icon: "▦" },
  { id: "accounts", label: "Accounts", icon: "◎" },
  { id: "review", label: "Review", icon: "✓" },
  { id: "cases", label: "Cases", icon: "⚑" },
  { id: "operations", label: "Operations", icon: "···" },
] as const;

type AdminSection = typeof adminSections[number]["id"];
export type AdminDestination = {
  path: string;
  label: string;
  section: AdminSection;
  permission: AdminPermission;
};

export const adminDestinations: readonly AdminDestination[] = [
  { path: "/admin/users", label: "Users and accounts", section: "accounts", permission: "accounts.read" },
  { path: "/admin/listings", label: "Listing moderation", section: "review", permission: "listings.review" },
  { path: "/admin/trust", label: "Verification", section: "review", permission: "verification.review" },
  { path: "/admin/reports", label: "Reports", section: "cases", permission: "reports.read" },
  { path: "/admin/leads", label: "Rental disputes", section: "cases", permission: "disputes.read" },
  { path: "/admin/support", label: "Support cases", section: "cases", permission: "support.read" },
  { path: "/admin/abuse", label: "Abuse indicators", section: "cases", permission: "abuse.read" },
  { path: "/admin/vacancies", label: "Vacancy oversight", section: "operations", permission: "vacancies.read" },
  { path: "/admin/notifications", label: "Notification operations", section: "operations", permission: "notifications.read" },
  { path: "/admin/analytics", label: "Marketplace analytics", section: "operations", permission: "operations.read" },
  { path: "/admin/audit", label: "Security audit log", section: "operations", permission: "audit.read" },
];

export function adminReturnPath(input: string, origin: string): string | null {
  if (!input.startsWith("/") || input.startsWith("//")) return null;
  try {
    const destination = new URL(input, origin);
    if (destination.origin !== origin) return null;
    const path = destination.pathname;
    return path === "/admin" || adminDestinations.some((item) => item.path === path) ? path : null;
  } catch {
    return null;
  }
}
