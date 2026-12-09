// Landing page: peta kamera (Leaflet + OpenStreetMap) dan gambar langsung tanpa deteksi.
// Gambar diambil lewat frame JPEG polos yang diperbarui berkala (ringan, tanpa overlay deteksi).
const root = document.querySelector("[data-landing]");
if (root) init(root);

const RETRY_MS = 4000;
const DEFAULT_VIEW = { center: [-2.5, 118], zoom: 5 }; // Indonesia

function init(root) {
  const $ = (sel) => root.querySelector(sel);
  const frame = $("[data-frame]");
  const img = $("[data-img]");
  const placeholder = $("[data-placeholder]");
  const nameEl = $("[data-name]");
  const statusEl = $("[data-status]");
  const listEl = $("[data-list]");
  const emptyEl = $("[data-empty]");
  const noteEl = $("[data-map-note]");
  const streamUrl = (code) => root.dataset.streamUrl.replace("__code__", encodeURIComponent(code));

  let cameras = [];
  let map = null;
  const markers = new Map();
  const slots = new Map(); // code -> wadah video di dalam balon pinpoint
  let activeCode = null;
  let retryTimer = null;
  let mountedInPopup = null; // kode kamera yang balonnya sedang memegang video

  const note = (text) => { noteEl.textContent = text; noteEl.hidden = !text; };

  /* ---- live view: satu <img> MJPEG, dipindah antara panel samping dan balon pinpoint ---- */
  function mount(slot) {
    slot.append(img);
    img.hidden = !img.dataset.live;
    placeholder.hidden = !!img.dataset.live || slot !== frame;
  }

  function stopFeed() {
    clearTimeout(retryTimer);
    retryTimer = null;
    img.removeAttribute("src"); // menutup koneksi MJPEG
    delete img.dataset.live;
  }

  function startFeed(code) {
    if (code !== activeCode || document.hidden) return;
    clearTimeout(retryTimer);
    delete img.dataset.live;
    statusEl.textContent = "Menghubungkan…";
    img.src = `${streamUrl(code)}?t=${Date.now()}`; // cache-buster: tiap sambungan baru
  }

  img.addEventListener("load", () => {
    if (!activeCode) return;
    img.dataset.live = "1";
    img.hidden = false;
    placeholder.hidden = true;
    statusEl.textContent = "Langsung";
    slots.forEach((s) => (s.msg.hidden = true));
  });
  img.addEventListener("error", () => {
    if (!activeCode || !img.getAttribute("src")) return;
    delete img.dataset.live;
    img.hidden = true;
    const text = "Belum ada gambar. Mencoba lagi…";
    statusEl.textContent = text;
    placeholder.textContent = text;
    placeholder.hidden = mountedInPopup !== null;
    slots.forEach((s) => { s.msg.hidden = false; s.msg.textContent = text; });
    const code = activeCode;
    retryTimer = setTimeout(() => startFeed(code), RETRY_MS);
  });

  function select(code, { pan = true } = {}) {
    const cam = cameras.find((c) => c.code === code);
    if (!cam) return;
    stopFeed();
    activeCode = code;
    nameEl.textContent = cam.name;
    img.alt = `Video langsung kamera ${cam.name}`;
    placeholder.textContent = "Menghubungkan ke kamera…";
    slots.forEach((s) => { s.msg.hidden = false; s.msg.textContent = "Menghubungkan ke kamera…"; });
    if (mountedInPopup !== code) { mountedInPopup = null; mount(frame); }
    listEl.querySelectorAll(".lp-item").forEach((b) => b.setAttribute("aria-current", String(b.dataset.code === code)));
    markers.forEach((m, c) => m.getElement()?.querySelector(".lp-pin")?.classList.toggle("is-active", c === code));
    if (map && pan) map.setView([cam.lat, cam.lng], Math.max(map.getZoom(), 15), { animate: true });
    if (map) markers.get(code)?.openPopup();
    try { history.replaceState(null, "", `#${encodeURIComponent(code)}`); } catch { /* abaikan */ }
    startFeed(code);
  }

  // Hemat bandwidth: hentikan video saat tab tidak terlihat.
  document.addEventListener("visibilitychange", () => {
    if (!activeCode) return;
    if (document.hidden) stopFeed();
    else startFeed(activeCode);
  });

  /* ---- peta ---- */
  function buildMap() {
    if (!window.L) {
      note("Peta tidak bisa dimuat (periksa koneksi internet). Pilih kamera dari daftar.");
      return;
    }
    map = L.map("lp-map", { zoomControl: true, scrollWheelZoom: true }).setView(DEFAULT_VIEW.center, DEFAULT_VIEW.zoom);
    L.tileLayer(root.dataset.tileUrl, {
      maxZoom: 19,
      attribution: root.dataset.tileAttribution,
      referrerPolicy: "strict-origin-when-cross-origin", // OSM menolak tile tanpa Referer
    }).addTo(map);
    const icon = L.divIcon({ className: "", html: '<div class="lp-pin"></div>', iconSize: [28, 28], iconAnchor: [14, 28] });
    cameras.forEach((cam) => {
      const marker = L.marker([cam.lat, cam.lng], { icon, title: cam.name, alt: cam.name, keyboard: true }).addTo(map);
      marker.bindPopup(buildPopup(cam), { minWidth: 300, maxWidth: 360, autoPanPadding: [20, 20] });
      marker.on("click", () => select(cam.code, { pan: false }));
      marker.on("popupopen", () => {  // video pindah ke balon di atas pinpoint
        mountedInPopup = cam.code;
        if (activeCode !== cam.code) select(cam.code, { pan: false });
        mount(slots.get(cam.code).slot);
      });
      marker.on("popupclose", () => {  // balon ditutup: video kembali ke panel samping
        if (mountedInPopup === cam.code) { mountedInPopup = null; mount(frame); }
      });
      markers.set(cam.code, marker);
    });
    if (cameras.length === 1) map.setView([cameras[0].lat, cameras[0].lng], 15);
    else if (cameras.length > 1) map.fitBounds(L.latLngBounds(cameras.map((c) => [c.lat, c.lng])), { padding: [40, 40], maxZoom: 16 });
  }

  // Balon di atas pinpoint: nama kamera + wadah video langsung.
  function buildPopup(cam) {
    const box = document.createElement("div");
    box.className = "lp-popup";
    const title = document.createElement("strong");
    title.textContent = cam.name;
    const slot = document.createElement("div");
    slot.className = "lp-popup__slot";
    const msg = document.createElement("p");
    msg.className = "lp-popup__msg";
    msg.textContent = "Menghubungkan ke kamera…";
    slot.append(msg);
    box.append(title, slot);
    slots.set(cam.code, { slot, msg });
    return box;
  }

  function renderList() {
    listEl.replaceChildren(...cameras.map((cam) => {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button";
      b.className = "lp-item";
      b.dataset.code = cam.code;
      b.textContent = cam.name;
      b.setAttribute("aria-current", "false");
      b.addEventListener("click", () => select(cam.code));
      li.append(b);
      return li;
    }));
    emptyEl.hidden = cameras.length > 0;
  }

  async function start() {
    try {
      const res = await fetch(root.dataset.camerasUrl, { headers: { Accept: "application/json" } });
      if (res.status === 401) { location.href = "/masuk/?next=/"; return; }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      cameras = (await res.json()).cameras || [];
    } catch (err) {
      note("Daftar kamera tidak bisa dimuat. Muat ulang halaman.");
      emptyEl.hidden = false;
      return;
    }
    renderList();
    const ready = () => {
      buildMap();
      const wanted = decodeURIComponent(location.hash.slice(1));
      if (cameras.some((c) => c.code === wanted)) select(wanted);
      else if (cameras.length === 1) select(cameras[0].code);
      else if (!cameras.length) note("Belum ada kamera yang diberi lokasi.");
    };
    // Leaflet dimuat defer; tunggu bila belum siap.
    if (window.L || document.readyState === "complete") ready();
    else window.addEventListener("load", ready, { once: true });
  }

  start();
}
