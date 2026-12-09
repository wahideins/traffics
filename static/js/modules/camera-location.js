// Admin: atur lokasi kamera di peta (tempel "lat, lng" dari Google Maps / OpenStreetMap).
import { postForm } from "../api.js";

export function initCameraLocation(root, onDone) {
  root.addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-location]");
    if (!btn) return;
    const value = window.prompt(
      `Lokasi ${btn.dataset.name} di peta.\nTulis: lintang, bujur (contoh: -6.2088, 106.8456).\nKlik kanan titik di Google Maps untuk menyalin koordinat. Kosongkan untuk menghapus.`,
      btn.dataset.value || "",
    );
    if (value === null) return;
    const form = new FormData();
    form.set("location", value);
    btn.disabled = true;
    const res = await postForm(btn.dataset.url, form);
    btn.disabled = false;
    if (!res.ok) return window.alert(res.data?.message || `Gagal (HTTP ${res.status}).`);
    onDone?.();
  });
}
