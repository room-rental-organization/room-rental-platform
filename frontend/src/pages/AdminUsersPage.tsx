import { useEffect, useState } from "react";

import {
  changeAdminPermission,
  getAccountModerationHistory,
  getAdminPermissionCatalog,
  getAdminRoleHistory,
  getAdminUserPermissionHistory,
  getAdminUserPermissions,
  getAdminUsers,
  grantLandlordRole,
  restrictAccount,
  restoreAccount,
  type AccountModerationHistoryRecord,
  type AdminPermission,
  type AdminPermissionHistoryRecord,
  type AdminRoleAssignmentHistoryRecord,
  type AdminUserRecord,
  type UserProfile,
} from "../api";
import { useAdminWorkspace } from "../components/AdminWorkspaceContext";
import "./AdminUsersPage.css";

type AdminUsersPageProps = {
  accessToken: string;
  profile: UserProfile;
  onBackToDashboard: () => void;
  onSignOut: () => void;
};

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "The request could not be completed. Please try again.";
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

export default function AdminUsersPage({
  accessToken,
  profile,
}: AdminUsersPageProps) {
  const { permissions, confirmAction } = useAdminWorkspace();
  const [retryVersion, setRetryVersion] = useState(0);
  const [users, setUsers] = useState<AdminUserRecord[]>([]);
  const [query, setQuery] = useState("");
  const [role, setRole] = useState("");
  const [restrictionFilter, setRestrictionFilter] = useState<
    "all" | "active" | "restricted"
  >("all");
  const [appliedFilters, setAppliedFilters] = useState({
    query: "",
    role: "",
    restriction: "all" as "all" | "active" | "restricted",
  });
  const [accountHistory, setAccountHistory] = useState<
    Record<number, AccountModerationHistoryRecord[]>
  >({});
  const [roleHistory, setRoleHistory] = useState<
    Record<number, AdminRoleAssignmentHistoryRecord[]>
  >({});
  const [permissionCatalog, setPermissionCatalog] = useState<
    AdminPermission[] | null
  >(null);
  const [userPermissions, setUserPermissions] = useState<
    Record<number, AdminPermission[]>
  >({});
  const [permissionHistory, setPermissionHistory] = useState<
    Record<number, AdminPermissionHistoryRecord[]>
  >({});
  const [expandedHistory, setExpandedHistory] = useState<number[]>([]);
  const [expandedPermissions, setExpandedPermissions] = useState<number[]>([]);
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [selectedPermission, setSelectedPermission] = useState<
    Record<number, AdminPermission | "">
  >({});
  const [busyUserId, setBusyUserId] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function loadHistory(userId: number): Promise<void> {
    const [accountEntries, roleEntries] = await Promise.all([
      getAccountModerationHistory(accessToken, userId),
      getAdminRoleHistory(accessToken, userId),
    ]);
    setAccountHistory((current) => ({ ...current, [userId]: accountEntries }));
    setRoleHistory((current) => ({ ...current, [userId]: roleEntries }));
  }

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setErrorMessage(null);
    void getAdminUsers(accessToken, {
        query: appliedFilters.query || undefined,
        role:
          appliedFilters.role === ""
            ? undefined
            : (appliedFilters.role as "tenant" | "landlord" | "admin"),
        restricted:
          appliedFilters.restriction === "all"
            ? undefined
            : appliedFilters.restriction === "restricted",
        limit: 100,
      })
      .then((nextUsers) => {
        if (active) {
          setUsers(nextUsers);
        }
      })
      .catch((error: unknown) => {
        if (active) setErrorMessage(getErrorMessage(error));
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [accessToken, appliedFilters, retryVersion]);

  async function reloadUsers(): Promise<void> {
    setUsers(
      await getAdminUsers(accessToken, {
        query: appliedFilters.query || undefined,
        role:
          appliedFilters.role === ""
            ? undefined
            : (appliedFilters.role as "tenant" | "landlord" | "admin"),
        restricted:
          appliedFilters.restriction === "all"
            ? undefined
            : appliedFilters.restriction === "restricted",
        limit: 100,
      }),
    );
  }

  async function toggleHistory(userId: number): Promise<void> {
    if (expandedHistory.includes(userId)) {
      setExpandedHistory((current) => current.filter((id) => id !== userId));
      return;
    }
    setExpandedHistory((current) => [...current, userId]);
    setErrorMessage(null);
    try {
      await loadHistory(userId);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
      setExpandedHistory((current) => current.filter((id) => id !== userId));
    }
  }

  async function togglePermissions(userId: number): Promise<void> {
    if (expandedPermissions.includes(userId)) {
      setExpandedPermissions((current) =>
        current.filter((id) => id !== userId),
      );
      return;
    }
    setExpandedPermissions((current) => [...current, userId]);
    setErrorMessage(null);
    try {
      const [catalog, grants, history] = await Promise.all([
        permissionCatalog === null
          ? getAdminPermissionCatalog(accessToken)
          : Promise.resolve(permissionCatalog),
        getAdminUserPermissions(accessToken, userId),
        getAdminUserPermissionHistory(accessToken, userId),
      ]);
      setPermissionCatalog(catalog);
      setUserPermissions((current) => ({ ...current, [userId]: grants }));
      setPermissionHistory((current) => ({ ...current, [userId]: history }));
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
      setExpandedPermissions((current) =>
        current.filter((id) => id !== userId),
      );
    }
  }

  async function changeRestriction(
    user: AdminUserRecord,
    action: "restrict" | "restore",
  ): Promise<void> {
    const reason = reasons[user.user_id]?.trim() ?? "";
    if (reason.length === 0) {
      setErrorMessage("Enter a reason before changing account access.");
      return;
    }
    const verb = action === "restrict" ? "restrict" : "restore";
    if (
      !await confirmAction(
        `Confirm ${verb} access for ${user.full_name} (account #${user.user_id})?`,
      )
    ) {
      return;
    }
    setBusyUserId(user.user_id);
    setErrorMessage(null);
    setNotice(null);
    try {
      if (action === "restrict") {
        await restrictAccount(accessToken, user.user_id, reason);
      } else {
        await restoreAccount(accessToken, user.user_id, reason);
      }
      setNotice(`Account #${user.user_id} was ${action === "restrict" ? "restricted" : "restored"}.`);
      await reloadUsers();
      if (expandedHistory.includes(user.user_id)) {
        try {
          await loadHistory(user.user_id);
        } catch (error: unknown) {
          setErrorMessage(
            `The account change succeeded, but its history could not be refreshed: ${getErrorMessage(error)}`,
          );
        }
      }
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setBusyUserId(null);
    }
  }

  async function addLandlordRole(user: AdminUserRecord): Promise<void> {
    const reason = reasons[user.user_id]?.trim() ?? "";
    if (reason.length === 0) {
      setErrorMessage("Enter a reason before granting the landlord role.");
      return;
    }
    if (
      !await confirmAction(
        `Grant the landlord role to ${user.full_name} (account #${user.user_id})?`,
      )
    ) {
      return;
    }
    setBusyUserId(user.user_id);
    setErrorMessage(null);
    try {
      const result = await grantLandlordRole(
        accessToken,
        user.user_id,
        reason,
      );
      setNotice(
        result.granted
          ? `Landlord role granted to account #${user.user_id}.`
          : `Account #${user.user_id} already has the landlord role.`,
      );
      await reloadUsers();
      if (expandedHistory.includes(user.user_id)) {
        try {
          await loadHistory(user.user_id);
        } catch (error: unknown) {
          setErrorMessage(
            `The role change succeeded, but its history could not be refreshed: ${getErrorMessage(error)}`,
          );
        }
      }
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setBusyUserId(null);
    }
  }

  async function changePermission(
    user: AdminUserRecord,
    action: "grant" | "revoke",
  ): Promise<void> {
    const permission = selectedPermission[user.user_id];
    const reason = reasons[user.user_id]?.trim() ?? "";
    if (permission === undefined || permission === "") {
      setErrorMessage("Select a permission to change.");
      return;
    }
    if (reason.length === 0) {
      setErrorMessage("Enter a reason for the permission change.");
      return;
    }
    if (
      !await confirmAction(
        `${action === "grant" ? "Grant" : "Revoke"} ${permission} for ${user.full_name}?`,
      )
    ) {
      return;
    }
    setBusyUserId(user.user_id);
    setErrorMessage(null);
    try {
      const nextPermissions = await changeAdminPermission(
        accessToken,
        user.user_id,
        permission,
        reason,
        action,
      );
      const nextHistory = await getAdminUserPermissionHistory(
        accessToken,
        user.user_id,
      );
      setUserPermissions((current) => ({
        ...current,
        [user.user_id]: nextPermissions,
      }));
      setPermissionHistory((current) => ({
        ...current,
        [user.user_id]: nextHistory,
      }));
      setNotice(`Permission ${permission} was ${action === "grant" ? "granted" : "revoked"}.`);
    } catch (error: unknown) {
      setErrorMessage(getErrorMessage(error));
    } finally {
      setBusyUserId(null);
    }
  }

  const canRestrict = permissions.includes("accounts.restrict");
  const canGrantRoles = permissions.includes("accounts.roles");
  const canManagePermissions = permissions.includes("permissions.manage");

  return (
    <main className="page-shell">
      <section className="admin-accounts-page" aria-labelledby="admin-users-heading">
        <header className="admin-accounts-header">
          <div>
            <p className="eyebrow">ADMIN WORKSPACE · ACCOUNT MANAGEMENT</p>
            <h1 id="admin-users-heading">Users and accounts</h1>
            <p>Search account records without exposing contact details.</p>
          </div>
        </header>

        <form
          className="admin-accounts-filters"
          onSubmit={(event) => {
            event.preventDefault();
            setAppliedFilters({
              query: query.trim(),
              role,
              restriction: restrictionFilter,
            });
          }}
        >
          <label>
            Search by name or account ID
            <input
              maxLength={100}
              onChange={(event) => setQuery(event.currentTarget.value)}
              type="search"
              value={query}
            />
          </label>
          <label>
            Role
            <select
              onChange={(event) => setRole(event.currentTarget.value)}
              value={role}
            >
              <option value="">All roles</option>
              <option value="tenant">Tenant</option>
              <option value="landlord">Landlord</option>
              <option value="admin">Administrator</option>
            </select>
          </label>
          <label>
            Account status
            <select
              onChange={(event) =>
                setRestrictionFilter(
                  event.currentTarget.value as
                    | "all"
                    | "active"
                    | "restricted",
                )
              }
              value={restrictionFilter}
            >
              <option value="all">All accounts</option>
              <option value="active">Active</option>
              <option value="restricted">Restricted</option>
            </select>
          </label>
          <button className="primary-button" type="submit">
            Apply filters
          </button>
        </form>

        {errorMessage !== null && (
          <div className="message message-error" role="alert"><p>{errorMessage}</p>
            <button type="button" className="secondary-button" onClick={() => setRetryVersion((version) => version + 1)}>Reload accounts</button>
          </div>
        )}
        {notice !== null && (
          <p className="message message-success" role="status">
            {notice}
          </p>
        )}
        {isLoading && <p role="status">Loading accounts...</p>}
        {!isLoading && errorMessage === null && users.length === 0 && <p>No accounts match these filters.</p>}

        <ol className="admin-account-list">
          {users.map((user) => {
            const reason = reasons[user.user_id] ?? "";
            const grants = userPermissions[user.user_id] ?? [];
            const selected = selectedPermission[user.user_id] ?? "";
            return (
              <li className="admin-account-card" key={user.user_id}>
                <header>
                  <div>
                    <h2>{user.full_name}</h2>
                    <p>
                      Account #{user.user_id} · {user.roles.join(", ")} ·{" "}
                      Joined{" "}
                      {formatDate(user.created_at)}
                    </p>
                  </div>
                  <span className={`account-state ${user.is_suspended ? "restricted" : ""}`}>
                    {user.is_suspended ? "Restricted" : "Active"}
                  </span>
                </header>

                <details className="admin-context">
                  <summary>Review account</summary>
                  <div className="admin-context-inner">
                {(canRestrict || canGrantRoles || canManagePermissions) && <label>
                  Administrative reason
                  <textarea
                    maxLength={1000}
                    onChange={(event) =>
                      setReasons((current) => ({
                        ...current,
                        [user.user_id]: event.target.value,
                      }))
                    }
                    rows={2}
                    value={reason}
                  />
                </label>}

                <div className="admin-account-actions">
                  {canRestrict &&
                    !user.is_suspended &&
                    !user.roles.includes("admin") &&
                    user.user_id !== profile.user_id && (
                    <button
                      className="secondary-button danger-button"
                      disabled={busyUserId === user.user_id}
                      onClick={() => void changeRestriction(user, "restrict")}
                      type="button"
                    >
                      Restrict account
                    </button>
                  )}
                  {canRestrict &&
                    user.is_suspended &&
                    !user.roles.includes("admin") &&
                    user.user_id !== profile.user_id && (
                    <button
                      className="primary-button"
                      disabled={
                        busyUserId === user.user_id ||
                        user.user_id === profile.user_id
                      }
                      onClick={() => void changeRestriction(user, "restore")}
                      type="button"
                    >
                      Restore account
                    </button>
                  )}
                  {canGrantRoles &&
                    !user.roles.includes("landlord") &&
                    !user.roles.includes("admin") && (
                      <button
                        className="secondary-button"
                        disabled={busyUserId === user.user_id}
                        onClick={() => void addLandlordRole(user)}
                        type="button"
                      >
                        Grant landlord role
                      </button>
                    )}
                  <button
                    className="secondary-button"
                    onClick={() => void toggleHistory(user.user_id)}
                    type="button"
                  >
                    {expandedHistory.includes(user.user_id)
                      ? "Hide account history"
                      : "View account history"}
                  </button>
                  {canManagePermissions && user.roles.includes("admin") && (
                    <button
                      className="secondary-button"
                      onClick={() => void togglePermissions(user.user_id)}
                      type="button"
                    >
                      {expandedPermissions.includes(user.user_id)
                        ? "Hide permissions"
                        : "Manage administrator permissions"}
                    </button>
                  )}
                </div>

                {expandedHistory.includes(user.user_id) && (
                  <section aria-label={`History for account ${user.user_id}`}>
                    <h3>Account restriction history</h3>
                    {accountHistory[user.user_id] === undefined ? <p role="status">Loading account history…</p> : accountHistory[user.user_id].length === 0 ? (
                      <p>No restriction actions recorded.</p>
                    ) : (
                      <ol>
                        {(accountHistory[user.user_id] ?? []).map((item) => (
                          <li key={item.history_id}>
                            {item.action} · administrator #{item.actor_user_id} ·{" "}
                            {formatDate(item.created_at)} · {item.reason}
                          </li>
                        ))}
                      </ol>
                    )}
                    <h3>Role assignment history</h3>
                    {roleHistory[user.user_id] === undefined ? <p role="status">Loading role history…</p> : roleHistory[user.user_id].length === 0 ? (
                      <p>No administrator role assignment actions recorded.</p>
                    ) : (
                      <ol>
                        {(roleHistory[user.user_id] ?? []).map((item) => (
                          <li key={item.history_id}>
                            {item.role_name} {item.action} · administrator #
                            {item.actor_user_id} · {formatDate(item.created_at)} ·{" "}
                            {item.reason}
                          </li>
                        ))}
                      </ol>
                    )}
                  </section>
                )}

                {expandedPermissions.includes(user.user_id) && (
                  <section aria-label={`Permissions for account ${user.user_id}`}>
                    <h3>Granted permissions</h3>
                    {grants.length === 0 ? (
                      <p>No permissions are assigned.</p>
                    ) : (
                      <ul>
                        {grants.map((permission) => (
                          <li key={permission}>{permission}</li>
                        ))}
                      </ul>
                    )}
                    <label>
                      Permission
                      <select
                        onChange={(event) =>
                          setSelectedPermission((current) => ({
                            ...current,
                            [user.user_id]: event.target.value as
                              | AdminPermission
                              | "",
                          }))
                        }
                        value={selected}
                      >
                        <option value="">Select permission</option>
                        {(permissionCatalog ?? []).map((permission) => (
                          <option key={permission} value={permission}>
                            {permission}
                          </option>
                        ))}
                      </select>
                    </label>
                    <div className="admin-account-actions">
                      <button
                        className="primary-button"
                        disabled={busyUserId === user.user_id}
                        onClick={() => void changePermission(user, "grant")}
                        type="button"
                      >
                        Grant selected permission
                      </button>
                      <button
                        className="secondary-button danger-button"
                        disabled={
                          busyUserId === user.user_id ||
                          user.user_id === profile.user_id
                        }
                        onClick={() => void changePermission(user, "revoke")}
                        type="button"
                      >
                        Revoke selected permission
                      </button>
                    </div>
                    <h3>Permission change history</h3>
                    {(permissionHistory[user.user_id] ?? []).length === 0 ? (
                      <p>No permission changes recorded.</p>
                    ) : (
                      <ol>
                        {(permissionHistory[user.user_id] ?? []).map((item) => (
                          <li key={item.history_id}>
                            {item.permission} {item.action} ·{" "}
                            {item.actor_type === "system"
                              ? "System migration"
                              : `administrator #${item.actor_user_id}`}{" "}
                            · {formatDate(item.created_at)} · {item.reason}
                          </li>
                        ))}
                      </ol>
                    )}
                  </section>
                )}
                  </div>
                </details>
              </li>
            );
          })}
        </ol>
      </section>
    </main>
  );
}
