import { useEffect, useRef, useState } from "react";

import { createListing, getMyInventoryRoom, getMyInventorySummary, getMyListings, getMyProperty } from "../api";
import type { ListingCreateRequest } from "../types/listing";
import { isEligibleAdvertisementRoom, requiresAdvertisementVerification } from "./advertisementDuplication";

type SaveState =
  | { kind: "idle" | "saving" | "checking" | "available" | "ineligible" }
  | { kind: "linked" | "saved"; listingId: number }
  | { kind: "rejected" | "unverified"; error: unknown };

export function useDuplicateAdvertisementSave(accessToken: string, roomId?: number) {
  const [state, setState] = useState<SaveState>({ kind: "idle" });
  const pending = useRef<ListingCreateRequest | null>(null);
  const working = useRef(false);
  const lifetime = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => controller.abort();
  }, [accessToken, roomId]);

  const locked = state.kind !== "idle" && state.kind !== "rejected";
  useEffect(() => {
    if (!locked || state.kind === "saved" || state.kind === "linked") return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [locked, state.kind]);

  async function verify(targetId: number, lifetimeSignal: AbortSignal) {
    setState({ kind: "checking" });
    const signal = AbortSignal.any([lifetimeSignal, AbortSignal.timeout(20_000)]);
    try {
      const { data: room } = await getMyInventoryRoom(accessToken, targetId, signal);
      if (room.listing_id !== null) {
        if (!lifetimeSignal.aborted) setState({ kind: "linked", listingId: room.listing_id });
        return;
      }
      const property = isEligibleAdvertisementRoom(room) && room.property_id !== null
        ? (await getMyProperty(accessToken, room.property_id, signal)).data : null;
      if (!lifetimeSignal.aborted) setState({ kind: property?.archived_at === null ? "available" : "ineligible" });
    } catch (error) {
      if (!lifetimeSignal.aborted) setState({ kind: "unverified", error });
    }
  }

  async function write(payload: ListingCreateRequest, propertyId: number, recovering: boolean) {
    if (working.current || roomId === undefined || !lifetime.current) return;
    const lifetimeSignal = lifetime.current.signal;
    working.current = true;
    pending.current = payload;
    setState({ kind: "saving" });
    try {
      const listing = await createListing(
        accessToken, payload, roomId, AbortSignal.any([lifetimeSignal, AbortSignal.timeout(30_000)]),
      );
      if (lifetimeSignal.aborted) return;
      if (!Number.isSafeInteger(listing?.listing_id) || listing.listing_id <= 0 || listing.status !== "draft"
        || !Array.isArray(listing.photos) || listing.photos.length !== 0) {
        await verify(roomId, lifetimeSignal);
        return;
      }
      pending.current = null;
      setState({ kind: "saved", listingId: listing.listing_id });
      const signal = AbortSignal.any([lifetimeSignal, AbortSignal.timeout(20_000)]);
      // Navigation also mounts fresh owner views if any of these reads fail or are cancelled.
      void Promise.allSettled([
        getMyInventoryRoom(accessToken, roomId, signal),
        getMyInventorySummary(accessToken, propertyId, signal),
        getMyListings(accessToken, signal),
      ]);
    } catch (error) {
      if (lifetimeSignal.aborted) return;
      if (recovering || requiresAdvertisementVerification(error)) {
        await verify(roomId, lifetimeSignal);
      } else {
        pending.current = null;
        setState({ kind: "rejected", error });
      }
    } finally {
      working.current = false;
    }
  }

  return {
    state, locked,
    submit(payload: ListingCreateRequest, propertyId: number) {
      if (!pending.current && !locked) void write(payload, propertyId, false);
    },
    retry(propertyId: number) {
      if (state.kind === "available" && pending.current) void write(pending.current, propertyId, true);
    },
    async verifyAgain() {
      if (working.current || state.kind !== "unverified" || roomId === undefined || !lifetime.current) return;
      working.current = true;
      try {
        await verify(roomId, lifetime.current.signal);
      } finally {
        working.current = false;
      }
    },
  };
}

