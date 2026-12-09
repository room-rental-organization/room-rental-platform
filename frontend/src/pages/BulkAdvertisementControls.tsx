import type { Amenity } from "../types/listing";
import { advertisementRoomTypes, isRoomType } from "./advertisementDuplication";
import {
  applyCommonRoomDetails, resetAdvertisementOverride, sharedAdvertisementFields,
  type AdvertisementTarget, type PreparationIssue, type SharedAdvertisementFields,
} from "./bulkAdvertisementFields";

type SharedField = keyof SharedAdvertisementFields;
const sharedKeys = Object.keys(sharedAdvertisementFields) as SharedField[];

function fieldFeedback(id: string, field: string, issues: PreparationIssue[]) {
  const messages = [...new Set(issues.filter((issue) => issue.field === field).map(({ message }) => message))];
  return {
    props: { "aria-invalid": messages.length > 0 || undefined, "aria-describedby": messages.length ? id : undefined },
    message: messages.length > 0 && <span className="draft-field-error" id={id}>{messages.join(" ")}</span>,
  };
}

export function advertisementValue(fields: SharedAdvertisementFields, key: SharedField): string {
  if (key === "room_type") return advertisementRoomTypes.find((type) => type.value === fields.room_type)?.label ?? "Choose a room type";
  if (key === "amenities") return fields.amenities.join(", ") || "None";
  if (key === "monthly_rent" || key === "deposit_amount") return fields[key] ? "R " + fields[key] : "Enter an amount";
  return fields.description || "Enter a description";
}

function AdvertisementSharedField({ name, fields, amenities, issues, id, onChange, optional = false }: {
  name: SharedField;
  fields: SharedAdvertisementFields;
  amenities: Amenity[];
  issues: PreparationIssue[];
  id: string;
  optional?: boolean;
  onChange: (patch: Partial<SharedAdvertisementFields>) => void;
}) {
  const feedback = fieldFeedback(id + "-errors", name, issues);
  const label = sharedAdvertisementFields[name];
  if (name === "amenities") return (
    <fieldset className="draft-amenities" {...feedback.props}>
      <legend>{label}</legend>
      {amenities.map((amenity) => (
        <label key={amenity.amenity_id} className="draft-checkbox">
          <input type="checkbox" checked={fields.amenities.includes(amenity.name)} onChange={(event) => {
            const selected = event.target.checked ? [...fields.amenities, amenity.name]
              : fields.amenities.filter((item) => item !== amenity.name);
            onChange({ amenities: selected });
          }} />
          {amenity.name}
        </label>
      ))}
      {amenities.length === 0 && <p>No amenities available to select.</p>}
      {feedback.message}
    </fieldset>
  );
  return (
    <label htmlFor={id}>
      {label}
      {name === "description" ? (
        <textarea id={id} rows={4} required={!optional} value={fields.description} {...feedback.props}
          onChange={(event) => onChange({ description: event.target.value })} />
      ) : name === "room_type" ? (
        <select id={id} value={fields.room_type} required={!optional} {...feedback.props} onChange={(event) => {
          const value = event.target.value;
          onChange({ room_type: isRoomType(value) ? value : "" });
        }}>
          <option value="">Choose a room type</option>
          {advertisementRoomTypes.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}
        </select>
      ) : (
        <input id={id} inputMode="decimal" required={!optional} value={fields[name]} {...feedback.props}
          onChange={(event) => onChange({ [name]: event.target.value })} />
      )}
      {feedback.message}
    </label>
  );
}

export function AdvertisementDefaultsEditor({ fields, amenities, issues, onChange, idPrefix = "draft-default-", optional = false, hideAmenities = false, hideRoomType = false }: {
  fields: SharedAdvertisementFields;
  amenities: Amenity[];
  issues: PreparationIssue[];
  onChange: (patch: Partial<SharedAdvertisementFields>) => void;
  idPrefix?: string;
  optional?: boolean;
  hideAmenities?: boolean;
  hideRoomType?: boolean;
}) {
  return (
    <div className="draft-field-grid">
      {sharedKeys.filter((key) => (!hideAmenities || key !== "amenities") && (!hideRoomType || key !== "room_type")).map((key) => (
        <AdvertisementSharedField key={key} name={key} id={idPrefix + key} {...{ fields, amenities, issues, onChange, optional }} />
      ))}
    </div>
  );
}

export function RoomAdvertisementEditor({ target, defaults, amenities, issues, onChange }: {
  target: AdvertisementTarget;
  defaults: SharedAdvertisementFields;
  amenities: Amenity[];
  issues: PreparationIssue[];
  onChange: (target: AdvertisementTarget) => void;
}) {
  const { details, room } = target;
  const controlId = "draft-room-" + room.rentable_space_id + "-";
  const fields = { ...defaults, ...target.overrides };

  return (
    <div className="draft-editor landlord-form">
      <div className="draft-field-grid">
        <label htmlFor={controlId + "title"}>Advertisement title
          <input id={controlId + "title"} required maxLength={150} value={details.title}
            {...fieldFeedback(controlId + "title-errors", "title", issues).props}
            onChange={(event) => onChange(applyCommonRoomDetails(target, { title: event.target.value }))} />
          {fieldFeedback(controlId + "title-errors", "title", issues).message}
        </label>
        <label htmlFor={controlId + "date_available"}>Advertised availability date
          <input id={controlId + "date_available"} type="date" required value={details.date_available}
            {...fieldFeedback(controlId + "date_available-errors", "date_available", issues).props}
            onChange={(event) => onChange(applyCommonRoomDetails(target, { date_available: event.target.value }))} />
          {fieldFeedback(controlId + "date_available-errors", "date_available", issues).message}
        </label>
      </div>
      <div className="draft-override-heading">
        <h4>Shared fields in this advertisement</h4>
        {Object.keys(target.overrides).length > 0 && (
          <button type="button" className="secondary-button" onClick={() => onChange(resetAdvertisementOverride(target))}>Reset all to shared defaults</button>
        )}
      </div>
      <div className="draft-override-grid">
        {sharedKeys.map((key) => {
          const overridden = target.overrides[key] !== undefined;
          return (
            <div className="draft-override" key={key}>
              <div className="draft-override-heading">
                <strong>{sharedAdvertisementFields[key]}</strong>
                <span>{overridden ? "Room override" : "Shared default"}</span>
              </div>
              {overridden ? (
                <AdvertisementSharedField name={key} id={controlId + key} {...{ fields, amenities, issues }}
                  onChange={(patch) => onChange({ ...target, overrides: { ...target.overrides, ...patch } })} />
              ) : <p className="draft-multiline">{advertisementValue(fields, key)}</p>}
              <button type="button" className="secondary-button" onClick={() => onChange(overridden
                ? resetAdvertisementOverride(target, key) : { ...target, overrides: { ...target.overrides, [key]: defaults[key] } })}>
                {overridden ? "Reset " + sharedAdvertisementFields[key].toLowerCase() : "Override " + sharedAdvertisementFields[key].toLowerCase()}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}

