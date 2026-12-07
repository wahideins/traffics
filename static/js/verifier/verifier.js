// Halaman verifikator: buka klip, beri keputusan, pindah antar klip (pintasan keyboard).
import { postForm } from "../api.js";
import { qs, qsa } from "../utils/dom.js";

const LABELS = { unverified: "Belum diverifikasi", confirmed: "Terverifikasi", rejected: "Salah deteksi" };
const root = qs("[data-verifier]");
if (root) init(root);

function init(root) {
  qsa("[data-autosubmit]", root).forEach((el) => el.addEventListener("change", () => el.form.submit()));

  const dialog = qs("[data-viewer]", root);
  const list = qs("[data-list]", root);
  if (!dialog || !list) return;
  const video = qs("[data-video]", dialog);
  const note = qs("[data-note]", dialog);
  const status = qs("[data-status]", dialog);
  const big = qs("[data-badge-big]", dialog);
  const by = qs("[data-by]", dialog);
  const videoErr = qs("[data-videoerr]", dialog);
  const prev = qs("[data-prev]", dialog);
  const next = qs("[data-next]", dialog);
  let current = null;
  let busy = false;

  const cards = () => qsa("[data-violation]", list);
  const say = (text, kind = "info") => {
    status.textContent = text;
    status.className = `form-status form-status--${kind}`;
  };
  const paint = (el, v) => {
    el.className = `admin-verify admin-verify--${v}`;
    el.textContent = LABELS[v] || v;
  };

  function show(card) {
    current = card;
    const d = card.dataset;
    qs("[data-title]", dialog).textContent = d.type;
    qs("[data-info]", dialog).textContent =
      [d.detail, d.camera, d.when, d.lane].filter(Boolean).join(" · ");
    paint(big, d.verification);
    by.textContent = d.by ? `oleh ${d.by}` : "";
    note.value = d.note || "";
    say("");
    videoErr.hidden = true;
    video.src = d.clipUrl;
    video.load();
    const all = cards();
    const i = all.indexOf(card);
    prev.disabled = i <= 0;
    next.disabled = i >= all.length - 1;
    if (!dialog.open) dialog.showModal();
    video.play().catch(() => {});
  }

  function step(delta) {
    const all = cards();
    const target = all[all.indexOf(current) + delta];
    if (target) show(target);
  }

  function bump(counter, delta) {
    const el = qs(`[data-count="${counter}"]`, root);
    if (el) el.textContent = Math.max(0, Number(el.textContent) + delta);
  }

  async function decide(decision) {
    if (!current || busy) return;
    const card = current;
    const before = card.dataset.verification;
    if (before === decision) return say("Sudah berstatus itu.");
    busy = true;
    qsa("[data-decide]", dialog).forEach((b) => (b.disabled = true));
    const form = new FormData();
    form.set("decision", decision);
    form.set("note", note.value);
    const res = await postForm(card.dataset.verifyUrl, form);
    busy = false;
    qsa("[data-decide]", dialog).forEach((b) => (b.disabled = false));
    if (!res.ok) return say(res.data?.message || `Gagal (HTTP ${res.status}).`, "error");

    const d = card.dataset;
    d.verification = decision;
    d.note = decision === "unverified" ? "" : note.value.trim();
    d.by = res.data.by || "";
    paint(qs("[data-badge]", card), decision);
    qs("[data-meta]", card).textContent = [d.by && `Oleh ${d.by}`, d.note].filter(Boolean).join(" · ");
    paint(big, decision);
    by.textContent = d.by ? `oleh ${d.by}` : "";
    bump(before, -1);
    bump(decision, +1);
    say(res.data.message || "Tersimpan.", "ok");
    // Setelah menilai, langsung ke klip berikutnya agar peninjauan beruntun cepat.
    if (decision !== "unverified" && !next.disabled) setTimeout(() => dialog.open && current === card && step(1), 450);
  }

  list.addEventListener("click", (e) => {
    const open = e.target.closest("[data-open]");
    if (open) show(open.closest("[data-violation]"));
  });
  qs("[data-close]", dialog).addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    video.pause();
    video.removeAttribute("src");
    video.load();
    current = null;
  });
  video.addEventListener("error", () => { if (video.getAttribute("src")) videoErr.hidden = false; });
  prev.addEventListener("click", () => step(-1));
  next.addEventListener("click", () => step(1));
  qsa("[data-decide]", dialog).forEach((b) => b.addEventListener("click", () => decide(b.dataset.decide)));

  dialog.addEventListener("keydown", (e) => {
    if (e.target === note || e.ctrlKey || e.metaKey || e.altKey) return;
    const key = e.key.toLowerCase();
    if (key === "b") decide("confirmed");
    else if (key === "s") decide("rejected");
    else if (key === "r") decide("unverified");
    else if (e.key === "ArrowRight" && e.target !== video) step(1);
    else if (e.key === "ArrowLeft" && e.target !== video) step(-1);
    else return;
    e.preventDefault();
  });
}
