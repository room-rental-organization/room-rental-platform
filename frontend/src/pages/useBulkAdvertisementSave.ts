import { useEffect, useRef, useState } from "react";

import {
  createMyBulkAdvertisementDrafts, getMyInventoryRooms, getMyInventorySummary, getMyListings,
  type BulkAdvertisementRequest, type BulkAdvertisementResponse,
} from "../api";
import {
  BULK_ADVERTISEMENT_ROOM_PAGE_SIZE, describeAdvertisementFailure, isConfirmedAdvertisementResponse,
} from "./bulkAdvertisementFields";

type Failure = ReturnType<typeof describeAdvertisementFailure>;

export function useBulkAdvertisementSave(accessToken: string, propertyId: number, onRejection: (failure: Failure) => void) {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [saved, setSaved] = useState<BulkAdvertisementResponse | null>(null);
  const attempted = useRef<BulkAdvertisementRequest | null>(null);
  const working = useRef(false);
  const lifetime = useRef<AbortController | null>(null);
  const locked = busy || failure?.unresolved === true;

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => controller.abort();
  }, [accessToken, propertyId]);

  useEffect(() => {
    if (!locked) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [locked]);

  async function send(payload: BulkAdvertisementRequest, wasUncertain: boolean) {
    const active = lifetime.current?.signal;
    if (!active || active.aborted || working.current) return;
    working.current = true;
    attempted.current = payload;
    setBusy(true);
    setFailure(null);
    try {
      const signal = AbortSignal.any([active, AbortSignal.timeout(30_000)]);
      const { status, result } = await createMyBulkAdvertisementDrafts(accessToken, propertyId, payload, signal);
      if (active.aborted) return;
      if (!isConfirmedAdvertisementResponse(status, result, propertyId, payload)) {
        throw new Error("Unexpected bulk draft response");
      }
      attempted.current = null;
      setSaved(result);

      const refreshSignal = AbortSignal.any([active, AbortSignal.timeout(20_000)]);
      void Promise.allSettled([
        getMyInventoryRooms(accessToken, { propertyId, archived: false, limit: BULK_ADVERTISEMENT_ROOM_PAGE_SIZE, cursor: null }, refreshSignal),
        getMyInventorySummary(accessToken, propertyId, refreshSignal),
        getMyInventorySummary(accessToken, undefined, refreshSignal),
        getMyListings(accessToken, refreshSignal),
      ]);
    } catch (error) {
      if (active.aborted) return;
      const next = describeAdvertisementFailure(error, payload, wasUncertain);
      if (!next.unresolved) {
        attempted.current = null;
        onRejection(next);
      }
      setFailure(next);
    } finally {
      working.current = false;
      if (!active.aborted) setBusy(false);
    }
  }

  return {
    saved, busy, locked, failure,
    submit(build: (uuid: string) => BulkAdvertisementRequest) {
      if (!working.current && !attempted.current && !locked && !saved) void send(build(crypto.randomUUID()), false);
    },
    retry() {
      if (failure?.canRetry && attempted.current) void send(attempted.current, true);
    },
    clearResolvedFailure() {
      if (!locked) setFailure(null);
    },
  };
}

