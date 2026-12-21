// Beri tiap sel tabel admin atribut data-label dari judul kolomnya, agar CSS ponsel bisa
// menumpuk baris menjadi kartu ("Kamera: DEPAN") tanpa teks terpotong.
import { qsa } from "../utils/dom.js";

function label(table) {
  const heads = qsa("thead th", table).map((th) => th.textContent.trim());
  qsa("tbody tr", table).forEach((tr) => {
    [...tr.children].forEach((td, i) => {
      if (td.tagName === "TD" && !td.hasAttribute("colspan") && heads[i] && !td.dataset.label) td.dataset.label = heads[i];
    });
  });
}

export function initTableLabels() {
  const run = () => qsa("table.admin-table").forEach(label);
  run();
  new MutationObserver(run).observe(document.body, { childList: true, subtree: true });
}
