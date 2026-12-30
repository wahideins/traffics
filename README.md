# TrafficSense — Dashboard analitik lalu lintas CCTV (front-end)

Dashboard memakai Django. Status tahap ini:

- **Nyata:** menambah/menghapus kamera RTSP, tes koneksi, dan video langsung (RTSP → MJPEG di browser).
- **Tanpa data contoh:** dashboard kosong sampai admin menambahkan kamera di Pengaturan; angka baru muncul dari deteksi sungguhan.
- **Klip pelanggaran di dashboard:** panel "Klip pelanggaran" dan tombol "Lihat klip" di log kejadian memutar klip pelanggaran kecepatan/lawan arah (hanya putar; verifikasi di halaman Verifikator).
- **Deteksi nyata (butuh model):** untuk kamera RTSP, hitungan per arah dan kelas, kecepatan,
  lawan arah, kepadatan, status arus, dan kejadian dihitung dari video. Tanpa model, panel
  analitik kamera RTSP kosong ("—") dengan penjelasan, bukan angka palsu.

## Menjalankan

Data (kamera, pengaturan, status hitungan, rekaman, pelanggaran, akun) disimpan di **MySQL**.

1. Buat database dan pengguna (MySQL/MariaDB):

```sql
CREATE DATABASE trafficsense CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'trafficsense'@'localhost' IDENTIFIED BY 'ganti-sandi';
GRANT ALL ON trafficsense.* TO 'trafficsense'@'localhost';
```

2. Siapkan konfigurasi. Semua nilai penting (kunci rahasia, basis data, host, lokasi data) dibaca dari berkas **`.env`**:

```bash
copy .env.example .env       # PowerShell/CMD; di Linux/macOS: cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(50))"   # tempel hasilnya ke DJANGO_SECRET_KEY
```

Isi `DJANGO_SECRET_KEY` dan `TRAFFICSENSE_DB_PASSWORD` di `.env`; daftar lengkap variabel ada di `.env.example`. `.env` masuk `.gitignore` (jangan di-commit). Variabel lingkungan sistem tetap mengalahkan `.env`. Bila `DJANGO_DEBUG=0`, kunci rahasia wajib diisi (min. 32 karakter) atau server menolak mulai.

3. Pasang dan jalankan:

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser     # akun admin
python manage.py import_data_lama    # hanya bila punya data/ versi lama (cameras.json, settings.json, rekaman); aman diulang, --dry-run untuk simulasi
python manage.py runserver
```

Coba cepat tanpa MySQL: `TRAFFICSENSE_DB=sqlite` di `.env`. Bila `mysqlclient` gagal dipasang di Windows, PyMySQL dipakai otomatis (`pip install pymysql`).

## Landing page publik (`/`)

Halaman depan tanpa login: peta (Leaflet + OpenStreetMap, dimuat dari CDN sehingga butuh internet) dengan penanda tiap kamera, dan daftar kamera di sampingnya. Tidak ada video yang diputar saat halaman dibuka: video langsung **tanpa deteksi** baru tersambung setelah pengunjung mengklik penanda di peta atau item daftar (balon muncul di atas pinpoint) dan diputus lagi saat balon ditutup. Satu-satunya kontrol video adalah tombol layar penuh. Dashboard analitik pindah ke `/dashboard/` (tetap butuh login).

- Kamera baru muncul di peta setelah diberi lokasi: Pengaturan → Kamera → **Lokasi**, tempel `lintang, bujur` (klik kanan titik di Google Maps untuk menyalin, mis. `-7.7828, 110.3671`). Kosongkan untuk menyembunyikan kamera dari landing.
- Video berupa live view MJPEG tanpa deteksi di balon pinpoint. Berhenti saat tab tidak terlihat; maksimal 20 penonton bersamaan (`TRAFFICSENSE_LANDING_MAX_STREAMS`). Tiap penonton menyalakan pembaca kamera bila belum jalan.
- Yang keluar ke publik hanya kode, nama, dan koordinat kamera; URL stream dan kredensial tidak pernah dikirim.
- **Pertimbangkan privasi** sebelum membuka ke internet: siapa pun bisa melihat gambar kamera yang diberi lokasi. Untuk menutup landing (wajib login), jalankan dengan `TRAFFICSENSE_LANDING_PUBLIC=0`.
- Setelah memperbarui, jalankan `python manage.py migrate` (migrasi 0003 menambah kolom lokasi).

Folder khusus: `views/landing/`, `services/landing/`, `templates/landing/`, `static/js/landing/`, `static/css/landing/`.

## Halaman verifikator (`/verifikasi/`)

Antrean klip pelanggaran untuk diperiksa manual: tab status (belum diverifikasi / terverifikasi / salah deteksi / semua) dengan hitungan, filter kamera dan jenis, halaman 24 klip. Klik kartu untuk memutar klip; **B** = benar pelanggaran, **S** = salah deteksi, **R** = reset, panah kiri/kanan = pindah klip. Setelah menilai, klip berikutnya terbuka otomatis. Tiap keputusan mencatat nama pemeriksa dan waktu (juga terlihat di daftar pelanggaran admin).

Folder khusus per peran (admin tetap di lokasi lamanya):

```
views/verifier/          access.py (verifier_only), queue.py (halaman, klip, gambar, putusan)
services/verifier/       access.py (peran), queue.py (filter, halaman; murni), queue_view.py (data)
services/roles.py        aturan peran (murni)
templates/verifier/      queue.html, forbidden.html
static/js/verifier/      verifier.js
static/css/verifier/     verifier.css
```

Setelah memperbarui, jalankan `python manage.py migrate` (migrasi 0002 menambah kolom `verified_by`).

## Login dan akun

- Semua halaman butuh login (`/masuk/`); sesi 8 jam. Pengguna biasa hanya melihat dashboard.
- **Verifikator** (grup `Verifikator`) membuka dashboard dan halaman `/verifikasi/`; setelah login langsung diarahkan ke sana. Peran diberikan admin di Pengaturan → Akun pengguna (saat menambah akun, atau tombol "Jadikan verifikator").
- **Admin** (staf/superuser) membuka semuanya: Pengaturan, Verifikasi, dashboard. Admin dibuat hanya lewat `python manage.py createsuperuser`.
- Akun pengguna biasa ditambah, diganti sandinya, dinonaktifkan, atau dihapus di Pengaturan → Akun pengguna. Sandi divalidasi (min. 8 karakter, bukan sandi umum); login salah berulang dibatasi sementara.
- Di belakang HTTPS atur `DJANGO_SECURE_COOKIES=1` (dan `DJANGO_CSRF_TRUSTED_ORIGINS` bila lewat proxy) di `.env`.
- URL kamera (termasuk kredensialnya) tersimpan apa adanya di tabel `dashboard_camera`; batasi akses ke database.

Buka http://127.0.0.1:8000/ . Pilihan kamera, rentang waktu, dan filter kejadian
ikut tersimpan di URL (`?camera=CAM-01&range=1h&event_type=wrong`).

Tes:

```bash
python manage.py test apps.dashboard
```

## Rekaman

Selama kamera menyala (dan Perekaman = Nyala di panel Pengaturan), video disimpan per berkas
(bawaan 5 menit, 10 fps, lebar maks 960 px) di `data/recordings/<kamera>/<tanggal>/`. Indeksnya
(waktu, durasi, ukuran, status) ada di SQLite `data/recordings.sqlite3` (pustaka standar, tanpa migrasi).
Dengan ffmpeg (PATH atau `imageio-ffmpeg`) hasilnya H.264; tanpa itu OpenCV menulis WebM/VP8. Keduanya bisa diputar di browser. Bila total melebihi "Batas penyimpanan" (bawaan 20 GB), berkas tertua dihapus otomatis.
Lihat, putar, unduh, dan hapus di Pengaturan > Rekaman. Lokasi: `TRAFFICSENSE_RECORDINGS_DIR`, `TRAFFICSENSE_RECORDINGS_DB`.

## Klip pelanggaran

Tiap pelanggaran kecepatan atau lawan arah menyimpan klip (bawaan 5 detik sebelum + 5 detik sesudah
kejadian) beserta gambar cuplikan dengan kotak kendaraan, dan dicatat di tabel `violations` pada SQLite yang sama.
Berjalan sendiri (tidak bergantung perekaman terus-menerus), tetapi butuh deteksi aktif. Pelanggaran yang
berdekatan berbagi satu klip. Batas bawaan 5 GB; klip tertua dihapus otomatis. Lihat, putar, unduh, hapus di
Pengaturan > Daftar pelanggaran. "Lihat klip" membuka pemutar dengan verifikasi: **Benar, pelanggaran**, **Salah deteksi**, atau **Reset**, plus catatan opsional dan tombol sebelumnya/berikutnya (otomatis lanjut setelah menilai). Daftar bisa disaring per status; saat batas penyimpanan terlampaui, klip "Salah deteksi" dihapus lebih dulu dan yang terverifikasi paling akhir. Format: H.264 bila ada ffmpeg (di PATH, atau lewat paket `imageio-ffmpeg` di requirements.txt); tanpa itu OpenCV menulis WebM/VP8, yang juga bisa diputar langsung di browser.

## Kamera RTSP dan HLS (.m3u8)

Selain `rtsp://`, tautan `http(s)://…/playlist.m3u8` (HLS live) juga diterima di dialog Tambah kamera. Frame HLS diatur waktunya sesuai timestamp stream agar kecepatan tidak melonjak saat segmen diunduh serentak. Stream **ZoneMinder** (`http://server/cgi-bin/nph-zms?mode=jpeg&monitor=1&maxfps=5&user=…&pass=…`, juga `/zms` dan `.mjpg`) diterima sebagai MJPEG; taruh `user`/`pass` di tautan (bagian sandi disamarkan di tampilan). Playlist VOD (berakhir) akan terputus lalu disambung ulang terus-menerus; pakai HLS live. Login Basic untuk HLS hanya bila server menerimanya; token di query string lebih umum.

Klik **Tambah kamera**, isi nama dan tautan RTSP (`rtsp://host:554/path`), nama pengguna/sandi
(opsional), lalu **Tes koneksi** dan **Simpan**. Kamera tersimpan di `data/cameras.json`
(bisa diganti lewat `TRAFFICSENSE_CAMERA_STORE`). Video baru dibuka saat ada yang menonton dan
dihentikan 20 detik setelah penonton terakhir pergi.

Uji tanpa kamera asli (butuh `ffmpeg`):

```bash
python tools/fake_rtsp_server.py --user cctv --password rahasia   # rtsp://127.0.0.1:8554/live
```

Variabel lingkungan opsional: `TRAFFICSENSE_RTSP_TRANSPORT` (tcp/udp), `TRAFFICSENSE_STREAM_MAX_WIDTH`,
`TRAFFICSENSE_STREAM_JPEG_QUALITY`, `TRAFFICSENSE_STREAM_MAX_FPS`.
Semuanya (plus lebar/tinggi maksimum dan lebar minimum tayangan, lebar minimum sumber, batas fps baca dan fps sumber ZoneMinder,
batas waktu buka/baca, jeda sambung ulang, dan henti saat tak ditonton) juga bisa diatur di Pengaturan > Aliran video. Berlaku untuk semua kamera.

Struktur tambahan deteksi: `detection/` (detector, bytetrack, calibration, analyzer, pipeline, manager), `runtime.py` (menyalakan stream + deteksi), `services/live_analytics.py` (angka → template).

**Keamanan (penting sebelum dipakai di luar jaringan tepercaya):**

- Dashboard belum punya login. Siapa pun yang bisa membukanya bisa menambah kamera, yang membuat
  *server* menyambung ke alamat tersebut. Pasang autentikasi atau batasi akses jaringan.
- Sandi disimpan sebagai teks biasa di `data/cameras.json` (izin 0600, masuk `.gitignore`).
  Produksi: gunakan secret manager atau enkripsi.
- Sandi dikirim dari browser ke server saat menyimpan; gunakan HTTPS.
- Sandi tidak pernah dirender ke HTML maupun log (ditampilkan `••••`).
- Alamat link-local/metadata cloud, multicast, dan alamat tak valid ditolak; alamat LAN (10.x, 192.168.x) diizinkan karena CCTV memang di sana.
- Satu penonton memakai satu thread server; dengan beberapa worker gunicorn, tiap worker membuka pembacanya sendiri.

## Deteksi kendaraan

1. Di komputer berinternet, ekspor model YOLO ke ONNX (sekali saja):
   ```bash
   pip install ultralytics
   yolo export model=yolov8n.pt format=onnx imgsz=640
   ```
2. Jalankan server dengan `TRAFFICSENSE_MODEL=/jalur/yolov8n.onnx python manage.py runserver`.
   Kamera RTSP yang tersimpan langsung dinyalakan dan dihitung terus, ada atau tidak ada yang membuka dashboard.
3. Buka **Pengaturan → Kamera → Kalibrasi** (halaman penuh), lalu klik di atas gambar kamera:
   - **Arah A**: dua titik searah lalu lintas Arah A. Garis hitung otomatis tegak lurus panah (geser posisinya dengan slider).
   - **Median** (opsional): satu titik di pemisah jalur. Sisi tempat panah berada = jalur Arah A. Tanpa median (atau centang "jalan satu arah") deteksi lawan arah mati.
   - **Jarak referensi**: dua titik di jalan beserta jarak aslinya (meter). Tanpa ini kecepatan dan pelanggaran batas tidak dihitung.
   - **Area deteksi** (opsional, sangat disarankan di CPU): dua sudut yang membingkai jalan. Hanya bagian ini yang dikirim ke model, sehingga kendaraan jauh tampil lebih besar dan langit/bangunan tidak ikut diproses.
   - **Zona lajur** (opsional, maks. 8): gambar poligon berwarna dan beri nama (mis. "Lajur 1"). Klik sudut-sudutnya, tutup dengan klik titik pertama atau Enter; seret titik untuk menggeser, klik dua kali untuk menghapus titik. Tiap kendaraan yang titik tapaknya (tengah-bawah kotak) berada di zona diberi label "zona X,X dtk" (waktu tinggal) pada video, dan tabel di halaman kalibrasi menampilkan jumlah sekarang, jumlah masuk, rata-rata, dan terlama. Centang "Pratinjau langsung" untuk melihat video beranotasi.
   - **Arah zona**: tiap zona punya arah lalu lintas (searah panah Arah A, berlawanan, atau dua arah). Kendaraan yang bergerak berlawanan dengan arah zonanya dicatat sebagai lawan arah di zona itu.
   - **Semua pengukuran hanya di dalam zona** (opsional): deteksi hanya pada kotak pembatas zona (piksel di luar ditutup abu-abu, lebih ringan di CPU), dan seluruh penghitungan berasal dari zona: kendaraan dihitung per kelas saat selesai melewati zona (arah menurut gerak sebenarnya), kecepatan rata-rata kunjungan, pelanggaran batas kecepatan, lawan arah, kepadatan terhadap luas zona. Garis hitung, median, dan Area deteksi diabaikan. Tanpa opsi ini, zona tetap menampilkan statistiknya sendiri tetapi hitungan dashboard memakai garis hitung.

Yang dilakukan: YOLO (mobil, motor, bus, truk) → pelacak ByteTrack → hitung saat melintas garis → kecepatan dari
perpindahan titik tapak × skala → lawan arah dari gerak berlawanan arah jalur → kepadatan dari luas kotak
terhadap frame. Hitungan harian dan grafik disimpan di `data/analytics/` tiap 30 detik (reset tiap pergantian hari).

Perangkat keras: `TRAFFICSENSE_PROVIDER` = `auto` (bawaan: CUDA, lalu DirectML, lalu CPU) / `cpu` / `cuda` / `dml`.
**RF-DETR (Roboflow):** ekspor ke ONNX di komputer berinternet: `pip install rfdetr`, lalu
`from rfdetr import RFDETRBase; RFDETRBase().export()` (varian lain: `RFDETRNano`, `RFDETRSmall`, `RFDETRMedium`, `RFDETRLarge`). Unggah `inference_model.onnx` di Pengaturan > Model deteksi.
Model DETR dikenali otomatis dari dua keluarannya (kotak dan logit kelas); tanpa NMS, praprosesnya resize biasa dengan normalisasi ImageNet. Hanya model COCO bawaan
(mobil, motor, bus, truk) yang dipetakan; model hasil latih sendiri dengan kelas lain akan diberi peringatan. Bisa dijalankan lewat ONNX Runtime maupun OpenVINO.
**Segmentasi (YOLOv8/v11-seg):** ekspor `yolo export model=yolov8n-seg.pt format=onnx imgsz=640` (atau `format=openvino`), lalu unggah seperti model biasa.
Terdeteksi otomatis (dua keluaran: deteksi + prototipe mask). Kendaraan digambar mengikuti bentuk maskenya (Pengaturan > *Gambar mask segmentasi*), dan
kepadatan bisa dihitung dari luas mask (*Kepadatan dari luas mask*; luas mask ~60-70% luas kotak, turunkan *Luas kendaraan saat dianggap penuh* setara).
Hitungan, kecepatan, dan arah tetap memakai kotak. Model seg lebih lambat sedikit daripada model kotak.

RF-DETR lebih akurat tetapi jauh lebih berat daripada YOLO nano; di CPU i5 generasi 6, coba varian Nano/Small dan turunkan *Frekuensi deteksi*.

**OpenVINO (opsional, CPU/GPU Intel):** `pip install openvino`, lalu pilih *Mesin inferensi* = OpenVINO dan *Perangkat* = CPU atau GPU Intel di Pengaturan > Deteksi
(atau `TRAFFICSENSE_BACKEND=openvino`, `TRAFFICSENSE_PROVIDER=cpu|gpu|auto`). OpenVINO membaca `.onnx` langsung, jadi model yang sama bisa dibandingkan. Untuk FP16/INT8:
`yolo export model=yolov8n.pt format=openvino half=True` atau `int8=True data=coco8.yaml` (kalibrasi lebih baik dengan gambar dari kamera Anda), lalu unggah `.xml` dan `.bin`
di folder hasil ekspor. Perangkat yang tak tersedia (mis. GPU) otomatis diganti CPU dan dicatat di hasil uji.

Untuk GPU di Windows, ganti paket: `pip uninstall onnxruntime` lalu `pip install onnxruntime-directml` (GPU apa pun yang mendukung DirectX 12)
atau `onnxruntime-gpu` (NVIDIA + CUDA). Status dan waktu inferensi tampil di bawah video ("Deteksi: x fps · y ms · CPU/DML/CUDA").

Variabel opsional: `TRAFFICSENSE_DETECT_FPS` (5), `TRAFFICSENSE_DETECT_CONF` (0,35),
`TRAFFICSENSE_AUTOSTART=0` (jangan menyalakan kamera saat server hidup), `TRAFFICSENSE_STATE_DIR`.

**Batas akurasi (baca sebelum memakai angkanya):**

- Skala kecepatan memakai satu nilai meter-per-piksel; perspektif (jauh/dekat) membuat galat. Pilih jarak referensi di dekat garis hitung, sejajar jalan.
- Kepadatan adalah perkiraan dari luas kotak (penuh = 30% frame), bukan okupansi jalan sebenarnya; sesuaikan `FULL_OCCUPANCY` di `detection/analyzer.py` per lokasi.
- Pelacak ByteTrack (`detection/bytetrack.py`, tanpa dependensi baru): deteksi berskor rendah (antara "Ambang skor rendah" dan "Ambang skor") dipakai untuk mempertahankan kendaraan yang sudah dilacak, bukan membuka track baru. Tanpa fitur penampakan (re-ID), kendaraan yang lama saling menutup tetap bisa tertukar.
- Satu pipeline per kamera memakai CPU; naikkan `TRAFFICSENSE_DETECT_FPS` hanya bila perlu.
- Inferensi model YOLO asli belum diuji di lingkungan pengembangan ini (tanpa berkas model dan jaringan); yang diuji adalah dekode keluaran, pelacak, dan penganalisis dengan deteksi skrip.

## Struktur folder

```
trafficsense/
├── manage.py
├── requirements.txt
├── config/                       # Konfigurasi proyek Django
│   ├── settings.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── apps/
│   └── dashboard/                # Satu-satunya app saat ini
│       ├── urls.py               # Rute: halaman + endpoint panel
│       ├── views/
│       │   ├── pages.py          # Halaman penuh (index)
│       │   └── panels.py         # Potongan HTML per panel (+ daftar panel)
│       ├── services/             # Lapisan data (tanpa impor Django)
│       │   ├── constants.py      # Kelas kendaraan, level arus, rentang, filter
│       │   ├── cameras.py        # Katalog kamera
│       │   ├── params.py         # Validasi ?camera=&range=&event_type=
│       │   ├── metrics.py        # Arus, hitungan, kecepatan, per arah
│       │   ├── series.py         # Data grafik kongesti dan volume
│       │   ├── vehicles.py       # Kotak deteksi di pratinjau kamera
│       │   ├── events.py         # Log kejadian + ringkasan lawan arah
│       │   ├── formatting.py     # Format angka (ID) dan angka aman-CSS
│       │   └── context.py        # Merakit konteks template
│       └── tests/
│           ├── test_services.py
│           └── test_views.py
├── templates/
│   ├── base.html
│   ├── includes/                 # Dipakai lintas halaman
│   │   ├── styles.html           # Daftar stylesheet (satu tempat)
│   │   └── icon.html             # Ikon SVG
│   └── dashboard/
│       ├── index.html            # Susunan halaman (hanya include)
│       ├── components/           # Potongan kecil yang dipakai ulang
│       │   ├── kpi_card.html
│       │   ├── legend.html
│       │   └── axis_x.html
│       └── partials/             # Satu berkas = satu panel
│           ├── header.html
│           ├── camera_tabs.html
│           ├── camera_feed.html
│           ├── feed_hud.html
│           ├── flow_status.html
│           ├── kpi_cards.html
│           ├── range_toggle.html
│           ├── vehicle_counts.html
│           ├── volume_chart.html
│           ├── congestion_chart.html
│           ├── speed_chart.html
│           ├── wrong_way.html
│           └── events_log.html
└── static/
    ├── css/
    │   ├── tokens.css            # Warna (aksen biru), font, radius
    │   ├── base.css
    │   ├── layout.css
    │   └── components/           # Satu berkas CSS per komponen
    └── js/
        ├── main.js               # Titik masuk
        ├── config.js             # Konfigurasi dari <body data-*>
        ├── state.js              # State + sinkron ke URL
        ├── api.js                # fetch panel
        ├── utils/dom.js
        └── modules/
            ├── panels.js         # Muat ulang panel (berkala dan saat state berubah)
            ├── controls.js       # Klik kamera / rentang / filter
            ├── connection.js     # Simulasi status koneksi RTSP
            └── clock.js
```

Aturan penamaan: nama berkas partial = nama panel = nilai `data-panel`
(mis. `flow_status.html` → `data-panel="flow_status"`). CSS dipisah per komponen
visual di `static/css/components/` (mis. `flow-status.css`, `camera-feed.css`).

## Cara kerja

Halaman dirender penuh oleh Django, lalu JS memperbarui **panel per panel**: browser
meminta `/panels/<nama>/?camera=…&range=…&event_type=…`, Django merender partial yang
sama dengan yang dipakai halaman utama, dan JS menggantikan elemen lamanya. Tidak ada
markup yang ditulis dua kali.

Atribut pada elemen panel mengatur perilakunya:

| Atribut | Arti |
|---|---|
| `data-panel="nama"` | Nama panel (harus terdaftar di `views/panels.py`) |
| `data-refresh="live"` | Ikut diperbarui tiap `REFRESH_INTERVAL_MS` (default 2 detik) |
| `data-depends="camera range eventType"` | Dimuat ulang paksa saat state tersebut berubah |

Pembaruan otomatis ditunda selagi pengguna menunjuk atau memfokuskan panel itu, agar klik
tidak hilang.

## Menambah panel baru

1. Buat `templates/dashboard/partials/<nama>.html` dengan elemen akar ber-`data-panel`.
2. Daftarkan di `PANEL_TEMPLATES` pada `views/panels.py`.
3. `{% include %}` di `templates/dashboard/index.html`.
4. Tambah data yang dibutuhkan di `services/context.py`.
5. Buat `static/css/components/<nama>.css` dan daftarkan di `templates/includes/styles.html`.

## Menyambungkan backend nanti

Ganti isi `services/` (metrics, series, vehicles, events, cameras) dengan sumber data
nyata yang mengembalikan bentuk dict yang sama; view dan template tidak perlu diubah.
Tombol "Lihat klip" belum terhubung. Struktur tambahan: `services/{rtsp_url,camera_form,camera_store,registry,camera_admin}.py`
(logika kamera, tanpa Django), `streaming/` (pembaca RTSP, MJPEG, tes koneksi), `views/cameras.py`, `tools/` (RTSP palsu untuk uji).

## Catatan

- Locale `id` membuat Django menampilkan desimal berkoma (12,5). Angka yang masuk ke
  atribut `style` diformat sebagai string bertitik lewat `css_number()`; jangan kirim
  float mentah ke style.
- Produksi: set `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, jalankan
  `collectstatic`, dan sajikan berkas statis lewat web server atau WhiteNoise.
- Font memakai Google Fonts (Inter, Space Grotesk); tanpa internet dipakai font sistem.

## Panel admin (`/pengaturan/`)

Atur model deteksi dan parameter tanpa menyunting environment:

- **Laporan harian** (menu dashboard > Laporan harian, `/laporan/`): ringkasan satu hari per kamera: total dan jam tersibuk, jumlah per jam, jenis dan arah, sebaran kecepatan, pelanggaran. Bisa dicetak/disimpan PDF dan diunduh CSV (pemisah titik koma). Ringkasan hari yang selesai disimpan otomatis bersama keadaan analitik (maks. 120 hari); riwayat baru mulai terkumpul sejak versi ini berjalan.
- **Model**: unggah model YOLO atau RF-DETR (`.onnx`) atau model OpenVINO (pilih `.xml` dan `.bin` sekaligus; maks 400 MB), uji kecepatan di komputer ini, pakai, atau hapus. Tombol uji bisa mencoba mesin (ONNX Runtime/OpenVINO) dan perangkat (CPU/GPU) sementara untuk membandingkan kecepatan tanpa mengubah pengaturan. Berkas ada di `data/models/` (ubah dengan `TRAFFICSENSE_MODELS_DIR`).
- **Parameter**: perangkat (CPU/CUDA/DirectML), ukuran masukan, ambang skor, NMS, fps deteksi, pelacakan, kepadatan, serta transport/lebar/kualitas/fps tayangan. Tersimpan di `data/settings.json`; "Kembalikan ke bawaan" menghapusnya. Menyimpan memulai ulang semua kamera.
- **Kamera**: mulai ulang, reset hitungan, lihat kinerja (fps, ms, perangkat).

Akses: hanya akun admin (lihat Login dan akun).

Catatan: tambah, hapus, sambung ulang, dan kalibrasi kamera ada di halaman Pengaturan (khusus admin); dashboard hanya menampilkan video dan analitik.
