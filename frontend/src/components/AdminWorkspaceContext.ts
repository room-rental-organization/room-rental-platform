import { createContext, useContext } from "react";

import type { AdminPermission } from "../api";

export const AdminWorkspaceContext = createContext<{
  permissions: readonly AdminPermission[];
  confirmAction: (message: string) => Promise<boolean>;
} | null>(null);

export function useAdminWorkspace() {
  const context = useContext(AdminWorkspaceContext);
  if (context === null) throw new Error("Administrator controls require the admin workspace.");
  return context;
}
