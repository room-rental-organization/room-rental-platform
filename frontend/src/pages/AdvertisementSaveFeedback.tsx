import { useEffect, useRef } from "react";

import AppLink from "../components/AppLink";
import { draftListingPath, listingManagementPath, propertyPath } from "./inventoryRoutes";
import { errorStatus, registrationError } from "./inventoryRegistrationFields";
import type { useDuplicateAdvertisementSave } from "./useDuplicateAdvertisementSave";

type Props = {
  save: ReturnType<typeof useDuplicateAdvertisementSave>;
  propertyId: number;
  onNavigate: (path: string) => void;
  onSignIn: () => void;
};

export default function AdvertisementSaveFeedback({ save, propertyId, onNavigate, onSignIn }: Props) {
  const { state } = save;
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (state.kind !== "idle" && state.kind !== "saving" && state.kind !== "checking") panel.current?.focus();
  }, [state.kind]);

  if (state.kind === "idle") return null;
  if (state.kind === "saving" || state.kind === "checking") {
    return <p className="inventory-feedback" role="status">
      {state.kind === "saving" ? "Saving your draft…" : "Checking whether this room already has an advertisement…"}
    </p>;
  }
  if (state.kind === "saved" || state.kind === "linked") {
    const saved = state.kind === "saved";
    return (
      <div className="inventory-feedback advertisement-save-feedback" ref={panel} tabIndex={-1}>
        <h3>{saved ? "Draft saved" : "This room has an advertisement"}</h3>
        <p role="status">{saved ? "You can edit the draft or add photos before submitting it for review."
          : "We found an advertisement for this room. Check its details to confirm whether it matches what you submitted."}</p>
        <div className="inventory-form-actions">
          <AppLink className="primary-button" href={saved ? draftListingPath(state.listingId) : listingManagementPath(state.listingId)} onNavigate={onNavigate}>
            {saved ? "Open draft editor" : "Verify existing advertisement"}
          </AppLink>
          <AppLink className="inventory-link" href={propertyPath(propertyId)} onNavigate={onNavigate}>Back to property</AppLink>
        </div>
      </div>
    );
  }
  const error = state.kind === "rejected" || state.kind === "unverified" ? state.error : null;
  return (
    <div className="inventory-feedback inventory-feedback-error advertisement-save-feedback" ref={panel} tabIndex={-1}>
      <p role="alert">{state.kind === "available" ? "We couldn't confirm the save. This room currently has no advertisement. You can retry with the same details."
        : state.kind === "ineligible" ? "This room is no longer eligible. Check the property before preparing another advertisement."
        : state.kind === "unverified" ? "We couldn't check this room. Your submitted details are preserved. Check the room before trying to save again."
        : registrationError(error, false)}</p>
      {save.locked && <p>If you leave or reload, open this room from the property and check for an advertisement before trying again.</p>}
      <div className="inventory-form-actions">
        {errorStatus(error) === 401 && <button type="button" className="secondary-button" onClick={onSignIn}>Sign in again</button>}
        {state.kind === "available" && <button type="button" className="primary-button" onClick={() => save.retry(propertyId)}>Retry same details</button>}
        {state.kind === "unverified" && errorStatus(error) !== 401 && (
          <button type="button" className="secondary-button" onClick={() => void save.verifyAgain()}>Check room again</button>
        )}
        <AppLink className="inventory-link" href={propertyPath(propertyId)} onNavigate={onNavigate}>Back to property</AppLink>
      </div>
    </div>
  );
}

