import ListingCard, { type Listing } from "./ListingCard";

export default function ListingGrid({ listings, onNavigate, savedIds, savingId, onToggleSave, returnTo }: {
  listings: Listing[];
  onNavigate: (path: string) => void;
  savedIds?: Set<number>;
  savingId?: number | null;
  onToggleSave?: (listingId: number) => void;
  returnTo?: string;
}) {
  return (
    <ul className="room-grid">
      {listings.map((listing) => (
        <li key={listing.listing_id}>
          <ListingCard listing={listing} onNavigate={onNavigate} returnTo={returnTo}
            isSaved={savedIds?.has(listing.listing_id)} saving={savingId != null}
            onToggleSave={onToggleSave ? () => onToggleSave(listing.listing_id) : undefined} />
        </li>
      ))}
    </ul>
  );
}
