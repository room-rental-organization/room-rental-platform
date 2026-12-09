import { useState } from "react";
import type { Listing } from "../types/listing";
import { accommodationDate, roomTypeLabel } from "./accommodationPresentation";
import AppLink from "./AppLink";

export type { Listing, ListingPhoto } from "../types/listing";

const currency = new Intl.NumberFormat("en-ZA", { style: "currency", currency: "ZAR", maximumFractionDigits: 2 });

export default function ListingCard({ listing, onNavigate, isSaved, saving, onToggleSave, returnTo }: {
  listing: Listing;
  onNavigate: (path: string) => void;
  isSaved?: boolean;
  saving?: boolean;
  onToggleSave?: () => void;
  returnTo?: string;
}) {
  const [imageFailed, setImageFailed] = useState(false);
  const date = accommodationDate(listing.effective_availability_date ?? listing.date_available);
  const amount = Number(listing.monthly_rent);
  const deposit = listing.deposit_amount == null ? null : Number(listing.deposit_amount);
  const href = "/listings/" + listing.listing_id + (returnTo && returnTo !== "/" ? "?browse=" + encodeURIComponent(returnTo) : "");
  return (
    <article className="room-card" aria-labelledby={"listing-" + listing.listing_id}>
      <div className="room-card-media">
        <AppLink className="room-card-image" href={href} onNavigate={onNavigate} aria-label={"View " + listing.title}>
          {listing.photos[0] && !imageFailed
            ? <img alt={"Room interior for " + listing.title} src={listing.photos[0].url} loading="lazy" decoding="async" onError={() => setImageFailed(true)} />
            : <div className="room-photo-placeholder"><small>No photo available</small></div>}
        </AppLink>
        {onToggleSave && <button type="button" className="room-card-save"
          aria-label={(isSaved ? "Remove saved room: " : "Save room: ") + listing.title}
          aria-pressed={Boolean(isSaved)} disabled={saving} onClick={onToggleSave}>{isSaved ? "Saved" : "Save"}</button>}
      </div>
      <div className="room-card-body">
        <p className="room-card-location">{listing.area_name || "Area not provided"} &middot; {roomTypeLabel(listing.room_type)}</p>
        <h3 id={"listing-" + listing.listing_id}><AppLink href={href} onNavigate={onNavigate}>{listing.title}</AppLink></h3>
        <p className="room-card-rent"><strong>{Number.isFinite(amount) ? currency.format(amount) : "Rent unavailable"}</strong>{Number.isFinite(amount) && " / month"}</p>
        <p className="room-card-availability">{date ? (listing.availability_source === "vacancy" ? "Available from " : "Advertised from ") + date : "Ask about availability"}
          {deposit !== null && Number.isFinite(deposit) && <> · {currency.format(deposit)} deposit</>}</p>
        {listing.amenities.length > 0 && <div className="room-amenities" aria-label="Amenities">
          {listing.amenities.slice(0, 3).map((amenity) => <span key={amenity}>{amenity}</span>)}
          {listing.amenities.length > 3 && <span>+{listing.amenities.length - 3}</span>}
        </div>}
        <AppLink className="room-card-action" href={href} onNavigate={onNavigate} aria-label={"View details for " + listing.title}>
          View room and enquire <span aria-hidden="true">&rarr;</span>
        </AppLink>
      </div>
    </article>
  );
}
