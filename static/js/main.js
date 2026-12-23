// Titik masuk front-end dashboard.
import { startClock } from "./modules/clock.js";
import { showConnecting } from "./modules/connection.js";
import { initNavMenu } from "./modules/nav-menu.js";
import { initClipPlayer } from "./modules/clip-player.js";
import { initControls } from "./modules/controls.js";
import { refreshDependents, startPolling } from "./modules/panels.js";
import { subscribe } from "./state.js";

// Saat state berubah: muat ulang panel terkait, lalu simulasikan koneksi bila kamera berganti.
subscribe(async (_state, changedKeys) => {
  await refreshDependents(changedKeys);
  if (changedKeys.includes("camera")) showConnecting();
});

initControls();
initClipPlayer();
initNavMenu();
startClock();
startPolling();
