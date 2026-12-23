// Laci menu hamburger dashboard: tautan halaman lain, akun, dan loncat ke bagian dashboard.
import { qs, qsa } from "../utils/dom.js";

export function initNavMenu() {
  const drawer = qs("[data-nav-drawer]");
  const backdrop = qs("[data-nav-backdrop]");
  const toggle = qs("[data-nav-toggle]");
  if (!drawer || !backdrop || !toggle) return;

  function setOpen(open) {
    drawer.hidden = backdrop.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    if (open) qs("a, button", drawer)?.focus();
    else if (drawer.contains(document.activeElement)) toggle.focus();
  }

  toggle.addEventListener("click", () => setOpen(drawer.hidden));
  backdrop.addEventListener("click", () => setOpen(false));
  qs("[data-nav-close]", drawer).addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !drawer.hidden) setOpen(false); });
  qsa('a[href^="#"]', drawer).forEach((a) => a.addEventListener("click", () => setOpen(false)));
}
