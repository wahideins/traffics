// Landing page: peta kamera (Leaflet + OpenStreetMap) dan daftar kamera.
// Video MJPEG tanpa deteksi baru disambungkan setelah pengguna membuka balon pinpoint
// (klik penanda atau item daftar) dan diputus lagi saat balon ditutup.
const root = document.querySelector("[data-landing]");
if (root) init(root);

const RETRY_MS = 4000;
const DEFAULT_VIEW = { center: [-2.5, 118], zoom: 5 }; // Indonesia

function init(root) {
  const $ = (sel) => root.querySelector(sel);
  const listEl = $("[data-list]");
  const emptyEl = $("[data-empty]");
  const noteEl = $("[data-map-note]");
  const streamUrl = (code) => root.dataset.streamUrl.replace("__code__", encodeURIComponent(code));

  let cameras = [];
  let map = null;
  const markers = new Map();
  const popups = new Map(); // code -> { box, slot, msg, fsBtn }
  let dialog = null; // cadangan bila Leaflet tidak termuat

  // Satu <img> MJPEG dipakai bergantian; tidak ada sambungan video selama tidak ada balon terbuka.
  const img = new Image();
  img.className = "lp-img";
  img.hidden = true;
  let activeCode = null;
  let retryTimer = null;

  const note = (text) => { noteEl.textContent = text; noteEl.hidden = !text; };
  const mark = (code) => listEl.querySelectorAll(".lp-item").forEach((b) => b.setAttribute("aria-current", String(b.dataset.code === code)));
  const message = (code, text) => {
    const p = popups.get(code);
    if (!p) return;
    p.msg.textContent = text;
    p.msg.hidden = !text;
  };

  /* ---- video ---- */
  function stopFeed() {
    clearTimeout(retryTimer);
    retryTimer = null;
    img.removeAttribute("src"); // menutup sambungan MJPEG
    img.hidden = true;
  }

  function startFeed() {
    if (!activeCode || document.hidden) return;
    clearTimeout(retryTimer);
    img.hidden = true;
    message(activeCode, "Menghubungkan ke kamera…");
    img.src = `${streamUrl(activeCode)}?t=${Date.now()}`; // cache-buster: tiap sambungan baru
  }

  img.addEventListener("load", () => {
    if (!activeCode) return;
    img.hidden = false;
    message(activeCode, "");
  });
  img.addEventListener("error", () => {
    if (!activeCode || !img.getAttribute("src")) return;
    img.hidden = true;
    message(activeCode, "Belum ada gambar. Mencoba lagi…");
    retryTimer = setTimeout(startFeed, RETRY_MS);
  });

  function openFeed(code) {
    const p = popups.get(code);
    if (!p) return;
    stopFeed();
    activeCode = code;
    img.alt = `Video langsung kamera ${cameras.find((c) => c.code === code)?.name || ""}`;
    p.slot.prepend(img);
    mark(code);
    startFeed();
  }

  function closeFeed(code) {
    if (activeCode !== code) return;
    leaveFullscreen(popups.get(code));
    stopFeed();
    activeCode = null;
    img.remove();
    mark(null);
  }

  // Hemat bandwidth: hentikan video saat tab tidak terlihat, sambung lagi saat kembali.
  document.addEventListener("visibilitychange", () => {
    if (!activeCode) return;
    if (document.hidden) stopFeed();
    else startFeed();
  });

  /* ---- layar penuh (satu-satunya kontrol video) ---- */
  const fsElement = () => document.fullscreenElement || document.webkitFullscreenElement || null;

  function isFullscreen(p) {
    return fsElement() === p.slot || p.slot.classList.contains("is-pseudo-fs");
  }

  function setFsLabel(p) {
    const on = isFullscreen(p);
    p.fsBtn.setAttribute("aria-label", on ? "Keluar layar penuh" : "Layar penuh");
    p.fsBtn.title = on ? "Keluar layar penuh (Esc)" : "Layar penuh";
    p.fsBtn.dataset.on = on ? "1" : "";
  }

  function toggleFullscreen(p) {
    if (isFullscreen(p)) return leaveFullscreen(p);
    const request = p.slot.requestFullscreen || p.slot.webkitRequestFullscreen;
    if (request) {
      Promise.resolve(request.call(p.slot)).catch(() => pseudoFs(p, true));
    } else {
      pseudoFs(p, true); // mis. iPhone: tanpa API layar penuh untuk elemen
    }
  }

  function pseudoFs(p, on) {
    p.slot.classList.toggle("is-pseudo-fs", on);
    setFsLabel(p);
  }

  function leaveFullscreen(p) {
    if (!p) return;
    if (fsElement() === p.slot) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    pseudoFs(p, false);
  }

  const onFsChange = () => popups.forEach(setFsLabel);
  document.addEventListener("fullscreenchange", onFsChange);
  document.addEventListener("webkitfullscreenchange", onFsChange);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") popups.forEach((p) => p.slot.classList.contains("is-pseudo-fs") && pseudoFs(p, false));
  });

  /* ---- balon pinpoint ---- */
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
    const fsBtn = document.createElement("button");
    fsBtn.type = "button";
    fsBtn.className = "lp-fs";
    fsBtn.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>';
    const entry = { box, slot, msg, fsBtn };
    fsBtn.addEventListener("click", () => toggleFullscreen(entry));
    setFsLabel(entry);
    slot.append(msg, fsBtn);
    box.append(title, slot);
    popups.set(cam.code, entry);
    return box;
  }

  // Buka balon kamera: di peta (Leaflet) atau, bila peta tidak termuat, di dialog.
  function showCamera(code) {
    const cam = cameras.find((c) => c.code === code);
    if (!cam) return;
    if (map && markers.has(code)) {
      map.setView([cam.lat, cam.lng], Math.max(map.getZoom(), 15), { animate: true });
      markers.get(code).openPopup(); // memicu "popupopen" -> openFeed
      return;
    }
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.className = "dialog lp-dialog";
      dialog.addEventListener("close", () => closeFeed(dialog.dataset.code));
      dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });
      document.body.append(dialog);
    }
    const close = document.createElement("button");
    close.type = "button";
    close.className = "dialog__close";
    close.setAttribute("aria-label", "Tutup");
    close.textContent = "×";
    close.addEventListener("click", () => dialog.close());
    dialog.dataset.code = code;
    dialog.replaceChildren(close, popups.get(code).box);
    dialog.showModal();
    openFeed(code);
  }

  /* ---- peta dan daftar ---- */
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
      marker.bindPopup(popups.get(cam.code).box, { minWidth: 300, maxWidth: 360, autoPanPadding: [20, 20] });
      marker.on("popupopen", () => {
        markers.forEach((m, c) => m.getElement()?.querySelector(".lp-pin")?.classList.toggle("is-active", c === cam.code));
        openFeed(cam.code);
      });
      marker.on("popupclose", () => {
        marker.getElement()?.querySelector(".lp-pin")?.classList.remove("is-active");
        closeFeed(cam.code);
      });
      markers.set(cam.code, marker);
    });
    if (cameras.length === 1) map.setView([cameras[0].lat, cameras[0].lng], 15);
    else if (cameras.length > 1) map.fitBounds(L.latLngBounds(cameras.map((c) => [c.lat, c.lng])), { padding: [40, 40], maxZoom: 16 });
  }

  function renderList() {
    listEl.replaceChildren(...cameras.map((cam) => {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button";
      b.className = "lp-item";
      b.dataset.code = cam.code;
      b.setAttribute("aria-current", "false");
      const name = document.createElement("span");
      name.textContent = cam.name;
      const hint = document.createElement("span");
      hint.className = "lp-item__hint";
      hint.textContent = "Lihat video";
      b.append(name, hint);
      b.addEventListener("click", () => showCamera(cam.code));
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
    cameras.forEach(buildPopup);
    renderList();
    const ready = () => {
      buildMap();
      if (!cameras.length) note("Belum ada kamera yang diberi lokasi.");
    };
    // Leaflet dimuat defer; tunggu bila belum siap.
    if (window.L || document.readyState === "complete") ready();
    else window.addEventListener("load", ready, { once: true });
  }

  start();
}
