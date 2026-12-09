import { useRef, useState } from "react";

import { ApiError } from "../api";

type Props = {
  archived: boolean;
  kind: "property" | "room";
  name: string;
  change: (action: "archive" | "restore") => Promise<void>;
  onSignOut: () => void;
};

function explainFailure(error: unknown): { messages: string[]; signIn?: boolean } {
  if (!(error instanceof ApiError)) {
    return { messages: ["The change could not be confirmed. Refresh the inventory before trying again."] };
  }
  if (error.code === "inventory_lifecycle_conflict" && error.detail && typeof error.detail === "object"
      && "blockers" in error.detail && Array.isArray(error.detail.blockers)) {
    const messages = error.detail.blockers.flatMap((blocker: unknown) =>
      blocker && typeof blocker === "object" && "message" in blocker && typeof blocker.message === "string"
        ? [blocker.message] : []);
    if (messages.length) return { messages };
  }
  if (error.statusCode === 401) return { messages: ["Your session expired. Sign in again to continue."], signIn: true };
  if (error.statusCode === 403 || error.statusCode === 404) {
    return { messages: ["This inventory is unavailable to your account."] };
  }
  if ([409, 412, 428].includes(error.statusCode)) {
    return { messages: ["This inventory has changed. Refresh to check its latest status."] };
  }
  if (error.statusCode === 503) return { messages: ["Archiving and restoring inventory are currently unavailable."] };
  return { messages: ["The change could not be confirmed. Refresh the inventory before trying again."] };
}

export default function InventoryLifecycleAction({ archived, kind, name, change, onSignOut }: Props) {
  const inFlight = useRef(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<ReturnType<typeof explainFailure> | null>(null);
  const action = archived ? "restore" : "archive";
  const label = archived ? "Restore " + kind : "Archive " + kind;

  async function confirmChange() {
    if (inFlight.current) return;
    const explanation = archived
      ? `This ${kind} will return to active inventory.`
      : kind === "property"
        ? "Archive the property's active rooms first. Historical records are kept."
        : "This room will leave active inventory. Historical records are kept.";
    if (!window.confirm(`${label} “${name}”?\n\n${explanation}`)) return;
    inFlight.current = true;
    setBusy(true);
    setFailure(null);
    try {
      await change(action);
    } catch (error) {
      setFailure(explainFailure(error));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" className="secondary-button" disabled={busy} onClick={() => void confirmChange()}
        aria-label={label + ": " + name}>
        {busy ? "Saving…" : label}
      </button>
      {failure && (
        <div className="inventory-feedback inventory-feedback-error" role="alert">
          {failure.messages.length === 1 ? <p>{failure.messages[0]}</p>
            : <ul>{failure.messages.map((message) => <li key={message}>{message}</li>)}</ul>}
          {failure.signIn && <button type="button" className="secondary-button" onClick={onSignOut}>Sign in again</button>}
        </div>
      )}
    </>
  );
}
