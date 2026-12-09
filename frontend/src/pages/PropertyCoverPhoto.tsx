import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import { deleteMyPropertyCover, getMyPropertyCover, uploadMyPropertyCover, type InventoryProperty } from "../api";
import { useInventoryQuery } from "./useInventoryQuery";

async function prepareCover(file: File): Promise<File> {
  const bitmap = await createImageBitmap(file);
  try {
    const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const drawing = canvas.getContext("2d");
    if (!drawing) throw new Error("Your browser could not prepare this image.");
    drawing.fillStyle = "#ffffff";
    drawing.fillRect(0, 0, canvas.width, canvas.height);
    drawing.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const image = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.84));
    if (!image || image.size > 2 * 1024 * 1024) throw new Error("Choose a smaller cover photo.");
    return new File([image], "property-cover.jpg", { type: "image/jpeg" });
  } finally {
    bitmap.close();
  }
}

export default function PropertyCoverPhoto({
  accessToken, property,
}: { accessToken: string; property: InventoryProperty }) {
  const read = useCallback((signal: AbortSignal) => getMyPropertyCover(accessToken, property.property_id, signal),
    [accessToken, property.property_id]);
  const cover = useInventoryQuery(read);
  const image = cover.result.status === "success" ? cover.result.data : null;
  const [url, setUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [failure, setFailure] = useState("");
  const mutation = useRef<AbortController | null>(null);
  useEffect(() => () => mutation.current?.abort(), []);
  useEffect(() => {
    if (!image) { setUrl(null); return; }
    const preview = URL.createObjectURL(image);
    setUrl(preview);
    return () => URL.revokeObjectURL(preview);
  }, [image]);

  async function changePhoto(file: File | null) {
    if (mutation.current || property.archived_at !== null) return;
    setFailure("");
    setMessage("");
    if (file && (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 15 * 1024 * 1024)) {
      setFailure("Choose a JPEG, PNG or WebP image of 15 MB or less.");
      return;
    }
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    try {
      if (file) {
        const prepared = await prepareCover(file);
        if (controller.signal.aborted) return;
        await uploadMyPropertyCover(accessToken, property.property_id, prepared, controller.signal);
      }
      else await deleteMyPropertyCover(accessToken, property.property_id, controller.signal);
      if (controller.signal.aborted) return;
      cover.retry();
      setMessage(file ? "Cover photo saved." : "Cover photo removed.");
    } catch (error) {
      if (!controller.signal.aborted) setFailure(error instanceof Error ? error.message : "The cover photo could not be saved.");
    } finally {
      if (mutation.current === controller) {
        mutation.current = null;
        if (!controller.signal.aborted) setBusy(false);
      }
    }
  }

  function selectPhoto(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (file) void changePhoto(file);
  }

  return (
    <section className="property-cover" aria-label="Property cover photo">
      {url && <img src={url} alt={property.name + " cover photo"} />}
      {cover.result.status === "loading" && <p role="status">Loading cover photo…</p>}
      {cover.result.status === "error" && <p role="status">Cover photo unavailable. <button type="button" onClick={cover.retry}>Retry</button></p>}
      {property.archived_at === null && cover.result.status !== "loading" && (
        <div className="property-cover-controls">
          <label className="property-photo-upload">{image ? "Replace cover photo" : "Add cover photo"}
            <input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={selectPhoto} />
          </label>
          {image && <button className="secondary-button" type="button" disabled={busy} onClick={() => void changePhoto(null)}>Remove photo</button>}
          <small>Private to your landlord workspace. JPEG, PNG or WebP up to 15 MB.</small>
        </div>
      )}
      {busy && <p role="status">Saving cover photo…</p>}
      {message && <p role="status">{message}</p>}
      {failure && <p role="alert">{failure}</p>}
    </section>
  );
}
