import { useState } from "react";

export function usePageCursor() {
  const [trail, setTrail] = useState<Array<number | null>>([null]);
  const [hasPaged, setHasPaged] = useState(false);
  return {
    hasPaged,
    page: trail.length,
    cursor: trail[trail.length - 1],
    reset: () => { setTrail([null]); setHasPaged(false); },
    previous: () => setTrail((current) => current.length > 1 ? current.slice(0, -1) : current),
    next: (cursor: number) => {
      setHasPaged(true);
      setTrail((current) => current.includes(cursor) ? current : [...current, cursor]);
    },
  };
}

export function Pagination({
  page,
  nextCursor,
  hasPaged,
  onPrevious,
  onNext,
  label,
}: {
  page: number;
  nextCursor: number | null;
  hasPaged: boolean;
  onPrevious: () => void;
  onNext: (cursor: number) => void;
  label: string;
}) {
  if (!hasPaged && nextCursor === null) return null;
  return (
    <nav className="inventory-pagination" aria-label={label}>
      <button
        className="secondary-button"
        type="button"
        onClick={() => { if (page > 1) onPrevious(); }}
        aria-disabled={page === 1}
      >
        Previous
      </button>
      <span aria-live="polite">Page {page}</span>
      <button
        className="secondary-button"
        type="button"
        onClick={() => { if (nextCursor !== null) onNext(nextCursor); }}
        aria-disabled={nextCursor === null}
      >
        Next
      </button>
    </nav>
  );
}
