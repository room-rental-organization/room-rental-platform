import { useEffect, useState } from "react";

export type InventoryResult<T> =
  | { status: "loading" }
  | { status: "success"; data: T }
  | { status: "error"; error: unknown };

export function useInventoryQuery<T>(request: (signal: AbortSignal) => Promise<T>) {
  const [attempt, setAttempt] = useState(0);
  const [completed, setCompleted] = useState<{
    request: typeof request;
    attempt: number;
    result: InventoryResult<T>;
  } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void request(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) {
          setCompleted({ request, attempt, result: { status: "success", data } });
        }
      },
      (error: unknown) => {
        if (!controller.signal.aborted) {
          setCompleted({ request, attempt, result: { status: "error", error } });
        }
      },
    );
    return () => controller.abort();
  }, [request, attempt]);

  const result: InventoryResult<T> =
    completed?.request === request && completed.attempt === attempt
      ? completed.result
      : { status: "loading" };
  return { result, retry: () => setAttempt((current) => current + 1) };
}

