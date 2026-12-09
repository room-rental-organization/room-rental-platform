import type { InventoryProperty } from "../api";
import type { Area } from "../types/listing";
import type { AdvertisementMap } from "./bulkAdvertisementFields";

export function findPropertyLocality(areas: Area[], property?: InventoryProperty | null): Area | undefined {
  return areas.find((area) => area.area_id === property?.area_id);
}

export function propertyAdvertisementLocation(property: InventoryProperty, area?: Area | null) {
  if (!area || property.area_id !== area.area_id || !area.name.trim()) return null;
  const saved = property.location;
  let map: AdvertisementMap | null = null;
  if (saved?.google_place_id) {
    map = { placeId: saved.google_place_id };
  } else if (saved?.latitude != null && saved.longitude != null) {
    // Only the property should retain owner-supplied exact coordinates.
    map = {
      latitude: Number(saved.latitude.toFixed(2)),
      longitude: Number(saved.longitude.toFixed(2)),
    };
  }
  return { area_id: area.area_id, address: area.name, map };
}
