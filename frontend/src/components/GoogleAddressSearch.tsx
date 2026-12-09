import { useEffect, useRef, useState } from "react";

import { loadGoogleMapsLibraries } from "../googleMaps";
import "./RoomMap.css";

export type GoogleAddressSelection = {
  placeId: string;
  address: string;
  displayAddress: string | null;
  latitude: number;
  longitude: number;
  suburb: string | null;
  city: string | null;
  postalCode: string | null;
};

type GoogleAddressSearchProps = {
  value: string;
  onChange: (value: string) => void;
  onResultSelected: (result: GoogleAddressSelection) => void;
  includeAddressComponents?: boolean;
};

const propertyAddressTypes = ["street_address", "premise", "subpremise"];

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Google Maps address search could not be loaded.";
}

export default function GoogleAddressSearch({
  value,
  onChange,
  onResultSelected,
  includeAddressComponents = false,
}: GoogleAddressSearchProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const onChangeRef = useRef(onChange);
  const onResultSelectedRef = useRef(onResultSelected);
  const valueRef = useRef(value);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    onChangeRef.current = onChange;
    onResultSelectedRef.current = onResultSelected;
    valueRef.current = value;
  }, [onChange, onResultSelected, value]);

  useEffect(() => {
    let active = true;
    let autocomplete: google.maps.places.PlaceAutocompleteElement | null = null;

    async function mountAutocomplete(): Promise<void> {
      try {
        const { places } = await loadGoogleMapsLibraries();
        if (!active || containerRef.current === null) {
          return;
        }

        autocomplete = new places.PlaceAutocompleteElement({
          locationBias: {
            east: 33.2,
            north: -22.1,
            south: -35.1,
            west: 16.4,
          },
          placeholder: includeAddressComponents ? "Search for the property street address" : "Search an address or area",
          ...(includeAddressComponents && { includedPrimaryTypes: propertyAddressTypes }),
          requestedRegion: "za",
          maxlength: 200,
        });
        autocomplete.description = includeAddressComponents
          ? "Type the street address you already know and choose its match."
          : "Type an address or area and select a Google Maps suggestion.";
        autocomplete.value = valueRef.current;
        autocomplete.className = "google-address-autocomplete";
        autocomplete.addEventListener("input", () => {
          onChangeRef.current(autocomplete?.value ?? "");
        });
        autocomplete.addEventListener("gmp-error", () => {
          if (active) {
            setErrorMessage(
              "Google Maps could not retrieve suggestions. Check that Places API (New) is enabled and this website is allowed for the browser API key.",
            );
          }
        });
        autocomplete.addEventListener("gmp-select", (event) => {
          void selectPlace(
            event as google.maps.places.PlacePredictionSelectEvent,
          );
        });
        containerRef.current.replaceChildren(autocomplete);
        setErrorMessage(null);
      } catch (error: unknown) {
        if (active) {
          setErrorMessage(getErrorMessage(error));
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    }

    let selectionRevision = 0;
    async function selectPlace(
      event: google.maps.places.PlacePredictionSelectEvent,
    ): Promise<void> {
      const selection = ++selectionRevision;
      try {
        const place = event.placePrediction.toPlace();
        await place.fetchFields({
          fields: ["id", "formattedAddress", "location", ...(includeAddressComponents ? ["addressComponents", "types"] : [])],
        });
        const location = place.location?.toJSON();
        if (
          !place.id ||
          !location ||
          !Number.isFinite(location.lat) ||
          !Number.isFinite(location.lng)
        ) {
          throw new Error("Google Maps did not return a location for this place.");
        }

        if (!active || selection !== selectionRevision) return;
        if (includeAddressComponents && !place.types?.some((type) => propertyAddressTypes.includes(type))) {
          throw new Error("Select a street address or enter the property address manually.");
        }
        const address = place.formattedAddress?.trim() || (includeAddressComponents ? "" : valueRef.current.trim());
        if (!address) {
          throw new Error("Enter an address before selecting a Google result.");
        }
        const component = (...types: string[]) => types.map((type) => place.addressComponents?.find((item) => item.types.includes(type))?.longText?.trim()).find(Boolean) ?? null;
        setErrorMessage(null);
        onChangeRef.current(address);
        onResultSelectedRef.current({
          placeId: place.id,
          address,
          displayAddress: place.formattedAddress ?? null,
          latitude: location.lat,
          longitude: location.lng,
          suburb: component("sublocality_level_1", "sublocality", "neighborhood"),
          city: component("locality", "postal_town"),
          postalCode: component("postal_code"),
        });
      } catch (error: unknown) {
        if (active && selection === selectionRevision) {
          setErrorMessage(getErrorMessage(error));
        }
      }
    }

    void mountAutocomplete();
    return () => {
      active = false;
      autocomplete?.remove();
    };
  }, [includeAddressComponents]);

  useEffect(() => {
    const autocomplete = containerRef.current?.firstElementChild;
    if (
      autocomplete instanceof HTMLElement &&
      "value" in autocomplete &&
      (autocomplete as google.maps.places.PlaceAutocompleteElement).value !==
        value
    ) {
      (autocomplete as google.maps.places.PlaceAutocompleteElement).value =
        value;
    }
  }, [value]);

  return (
    <div className="google-address-search">
      <div className="google-address-search-input" ref={containerRef} />
      {isLoading && <small role="status">Loading Google Maps address search…</small>}
      {errorMessage !== null && (
        <small className="address-search-error" role="alert">
          Address search is unavailable: {errorMessage}
        </small>
      )}
      {errorMessage === null && !isLoading && (
        <small className="google-address-search-hint">
          Start typing an address or area. Google Maps will show matching
          suggestions below the search; select one to position the map.
        </small>
      )}
      <small>
        Address searches are processed by Google Maps Platform.{" "}
        <a
          href="https://policies.google.com/privacy"
          rel="noreferrer"
          target="_blank"
        >
          Learn about Google’s privacy policy.
        </a>
      </small>
    </div>
  );
}
