// Penampil klip pelanggaran dengan verifikasi (benar / salah deteksi / reset) dan navigasi antar klip.
import { postForm } from "../api.js";
import { qs, qsa } from "../utils/dom.js";

const LABELS = { unverified: "Belum diverifikasi", confirmed: "Terverifikasi", rejected: "Salah deteksi" };

export function initClipViewer(root) {
  const dialog = qs("[data-clip-viewer]", root);
  const table = qs("[data-violations]", root);
  if (!dialog || !table) return;
  const video = qs("[data-cv-video]", dialog);
  const info = qs("[data-cv-info]", dialog);
  const badge = qs("[data-cv-badge]", dialog);
  const note = qs("[data-cv-note]", dialog);
  const status = qs("[data-cv-status]", dialog);
  const videoErr = qs("[data-cv-videoerr]", dialog);
  const prev = qs("[data-cv-prev]", dialog);
  const next = qs("[data-cv-next]", dialog);
  let current = null;

  const rows = () => qsa("[data-violation]", table).filter((r) => r.dataset.ready === "1");

  function say(text, kind = "info") {
    status.textContent = text;
    status.className = `form-status form-status--${kind}`;
  }

  function paintBadge(el, verification) {
    el.className = `admin-verify admin-verify--${verification}`;
    el.textContent = LABELS[verification] || verification;
  }

  function open(row) {
    current = row;
    const d = row.dataset;
    qs("[data-cv-title]", dialog).textContent = d.type;
    info.textContent = `${d.detail} · ${d.camera} · ${d.when} · ${d.lane}`;
    paintBadge(badge, d.verification);
    note.value = d.note || "";
    say("");
    videoErr.hidden = true;
    video.src = d.clipUrl;
    video.load();
    const list = rows();
    const i = list.indexOf(row);
    prev.disabled = i <= 0;
    next.disabled = i < 0 || i >= list.length - 1;
    if (!dialog.open) dialog.showModal();
    video.play().catch(() => {});
  }

  function close() {
    video.pause();
    video.removeAttribute("src");
    video.load();
    if (dialog.open) dialog.close();
  }

  function step(delta) {
    const list = rows();
    const target = list[list.indexOf(current) + delta];
    if (target) open(target);
  }

  async function decide(decision) {
    if (!current) return;
    const form = new FormData();
    form.set("decision", decision);
    form.set("note", note.value);
    dialog.querySelectorAll("[data-cv-decide]").forEach((b) => (b.disabled = true));
    const res = await postForm(current.dataset.verifyUrl, form);
    dialog.querySelectorAll("[data-cv-decide]").forEach((b) => (b.disabled = false));
    if (!res.ok) return say(res.data?.message || `Gagal (HTTP ${res.status}).`, "error");
    current.dataset.verification = decision;
    current.dataset.note = decision === "unverified" ? "" : note.value.trim();
    paintBadge(qs("[data-verify-badge]", current), decision);
    qs("[data-verify-meta]", current).textContent = current.dataset.note ? ` · ${current.dataset.note}` : "";
    paintBadge(badge, decision);
    if (decision === "unverified") note.value = "";
    say(res.data.message || "Tersimpan.", "ok");
    // Lanjut ke klip berikutnya setelah menilai, agar peninjauan beruntun cepat.
    if (decision !== "unverified" && !next.disabled) setTimeout(() => dialog.open && step(1), 500);
  }

  table.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-view-clip]");
    if (btn) open(btn.closest("[data-violation]"));
  });
  qs("[data-cv-close]", dialog).addEventListener("click", close);
  dialog.addEventListener("cancel", () => video.pause());
  dialog.addEventListener("close", () => { video.pause(); video.removeAttribute("src"); video.load(); current = null; });
  video.addEventListener("error", () => { if (video.getAttribute("src")) videoErr.hidden = false; });
  prev.addEventListener("click", () => step(-1));
  next.addEventListener("click", () => step(1));
  qsa("[data-cv-decide]", dialog).forEach((b) => b.addEventListener("click", () => decide(b.dataset.cvDecide)));
}
