import type { InventoryProperty } from "../api";
import AppLink from "../components/AppLink";
import type { Area } from "../types/listing";
import { propertyPath } from "./inventoryRoutes";
import { propertyAdvertisementLocation } from "./propertyLocality";
import "./PropertyAdvertisementLocation.css";

export default function PropertyAdvertisementLocation({ property, area, onNavigate }: {
  property: InventoryProperty;
  area?: Area | null;
  onNavigate: (path: string) => void;
}) {
  const location = propertyAdvertisementLocation(property, area);
  const city = property.location?.city?.trim();
  const suburb = property.location?.suburb?.trim();
  return (
    <section className="inherited-advertisement-location" aria-label="Registered property location">
      <strong>{property.name}</strong>
      {property.private_address && <p>Private property address: {property.private_address}</p>}
      {(suburb || city) && <p>Registered locality: {[suburb, city].filter(Boolean).join(", ")}</p>}
      {location ? (
        <>
          <p>Public locality: <strong>{location.address}</strong></p>
          <p>{location.map ? "Renters see an approximate map location." : "This property has no saved map location."}</p>
        </>
      ) : property.area_id === null ? (
        <p>Set an approved public locality on the property to reuse it for every room.</p>
      ) : null}
      <AppLink className="inventory-link" href={propertyPath(property.property_id) + "/edit"} onNavigate={onNavigate}>
        Edit property location
      </AppLink>
    </section>
  );
}
