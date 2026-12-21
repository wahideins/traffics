// Pemutar klip pelanggaran di dashboard (hanya putar; verifikasi ada di halaman Verifikator).
import { qs } from "../utils/dom.js";

export function initClipPlayer() {
  const dialog = qs("[data-clip-player]");
  if (!dialog) return;
  const video = qs("[data-cp-video]", dialog);
  const error = qs("[data-cp-error]", dialog);

  function close() {
    video.pause();
    video.removeAttribute("src");
    video.load();
    if (dialog.open) dialog.close();
  }

  // Delegasi: panel diganti HTML-nya tiap polling, jadi pendengar dipasang di dokumen.
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-open-clip]");
    if (!button) return;
    qs("[data-cp-title]", dialog).textContent = button.dataset.clipTitle || "Klip pelanggaran";
    qs("[data-cp-info]", dialog).textContent = button.dataset.clipInfo || "";
    error.hidden = true;
    video.src = button.dataset.clipUrl;
    video.load();
    if (!dialog.open) dialog.showModal();
    video.play().catch(() => {});
  });
  video.addEventListener("error", () => { error.hidden = !video.getAttribute("src"); });
  qs("[data-cp-close]", dialog).addEventListener("click", close);
  dialog.addEventListener("close", close);
  dialog.addEventListener("click", (e) => { if (e.target === dialog) close(); });
}
