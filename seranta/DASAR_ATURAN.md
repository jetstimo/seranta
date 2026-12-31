# Dasar Teknis Aturan QC — Seranta - FTTH Design Assistant (v3.3.0)

Copyright (C) 2026 Joseph Edward Timothy Siahaan (GPL-3.0-or-later + syarat tambahan pasal 7, lihat LICENSE). Dokumen ini menjelaskan **untuk apa** setiap
pemeriksaan dilakukan dan **dari mana** setiap ambang berasal. Nilai yang dipakai plugin tersimpan di
`profiles/*.json` (profil standar). Setiap parameter di sana memuat nilai, kategori dasar, sumber, dan status
pengesahan. Setiap temuan mencatat `profile_id` dan `rule_version` (2026.10-r1).

## Kontrak keluaran QC (spesifikasi O.2, selaras ISO 19157)
| Tingkat | Arti | Dihitung lolos? |
|---|---|---|
| **ERROR** | Pelanggaran terverifikasi terhadap aturan yang berlaku. Wajib diperbaiki atau disetujui sebagai pengecualian. | tidak |
| **WARNING** | Potensi ketidaksesuaian atau aturan yang perlu ditinjau, mis. 50–60 m di atas Perwal, atau 120–150 m yang butuh justifikasi. | tidak (perlu review) |
| **INFO** | Petunjuk atau peluang optimasi. | — |
| **UNVERIFIED** | Data atau aturan belum cukup untuk memutuskan, mis. BOM, paket Feeder, atau layer Voronoi tidak ada. | **tidak pernah** |
| **PASS** | Aturan dijalankan dengan data lengkap dan tidak ada temuan. | ya |

ISO 19157:2013 / 19157-1:2023 menetapkan bahwa hasil kesesuaian (`DQ_ConformanceResult.pass`) hanya boleh berasal
dari evaluasi yang benar-benar dijalankan. Karena itu UNVERIFIED tidak pernah ditulis sebagai lolos.

Status review temuan dicatat di Navigator QC: OPEN, VERIFIED, FALSE_POSITIVE, APPROVED_EXCEPTION, RESOLVED.
APPROVED_EXCEPTION wajib disertai alasan dan nama pemberi persetujuan (X-04).

## Kategori dasar
- **REGULASI**: regulasi Indonesia.
- **STANDAR**: ITU-T, GR-1209, atau standar konstruksi jaringan distribusi.
- **PRAKTIK**: praktik industri (operator/vendor) yang dikutip jurnal atau dokumen teknis.
- **RISET**: jurnal peer-review.
- **INTERNAL**: kebijakan internal, yaitu Handbook KMZ dan config desain otomatis. Sah sebagai kebijakan proyek, tetapi bukan standar nasional.

Parameter berstatus **NOT_APPROVED** adalah parameter rekayasa yang masih harus dikalibrasi atau disahkan,
mis. sudut belok, toleransi snap, dan toleransi FAT ke tiang.

## Referensi utama
- **Permen PU 20/PRT/M/2010** Ps. 12(6): utilitas di atas tanah ≥ 5 m dari permukaan jalan tertinggi. Status "Berlaku" di JDIH BPK dan NSPK Bina Marga; tidak ditemukan Permen PUPR pengganti. PP 34/2006: ruang bebas jalan arteri/kolektor ≥ 5 m.
- **Perwal Yogyakarta 13/2018**, **Perwal Pekalongan 21/2024** (lendutan kabel ≥ 6 m), **Perwal Tangerang Selatan 3/2019 jo. 47/2019** Ps. 5J: jarak antar tiang ≤ 50 m. **Rancangan Permenkominfo 2018** (Pedoman Teknis Infrastruktur Bersama): ≤ 50 m, belum diundangkan sehingga hanya acuan. **Buku pedoman konstruksi jaringan distribusi TR (2010)**: span TR ≤ 50 m; tiang sudut > 30° wajib tambat.
- **ITU-T G.984.2 (08/2019, in force)**: B+ 13–28 dB, C+ 17–32 dB. **ITU-T G.9807.1** (XGS-PON): N1 29, N2 31, E1 33 dB.
- **GR-1209** (datasheet splitter PLC): 1:4 7,0–7,3 dB (maks 7,7), 1:8 10,2–10,5 (maks 11,2), 1:16 13,5–13,7 (maks 14,2). Nilai **maks** dipakai sebagai worst-case.
- **Farooq dkk., arXiv:1509.05958**: serat 0,35 dB/km, konektor ≈ 0,2 dB, splice 0,1 dB, margin 3 dB.
- **spesifikasi teknis FTTH operator nasional** (PED F-002-2015; Dokumen Instalasi PPJ FTTH 2013): kelenturan kabel 2 % panjang gawang; ODP-8/16; slack 5 m sebelum dan sesudah closure; tiang 7 m di sisi jalan dan 9 m saat melintas jalan (juga RKS FO Diskominfo Jateng 2024).
- **GPS.gov**: GPS ponsel ±4,9 m di langit terbuka. **Merry & Bettinger, PLOS ONE 14(7) e0219890 (2019)**: galat 7–13 m di perkotaan.
- **K-Means/K-Medoids penempatan ODP** (Transient Undip 2019, 2023): mendukung FAT di medoid HP yang digeser ke tiang.
- **Handbook KMZ internal** (34 kasus QC hlm. 22–40) dan **config desain otomatis** splitter 1x4 / 1x8: FAT 8–16 (target 15), MAXPPDIST 120/130 m, FDT 384/480 HP, splitter 1:4 maks 12 / 1:8 maks 8, COLO ≤ 1 km, slack 250 m, loop ≤ 100 m / 2 span.

## Alat 1 — keputusan Reject / Approve dengan catatan (kajian 3.15.8)
Prinsip: **setiap pelanggaran aturan/standar review = REJECT**, tanpa ambang jumlah (keputusan pengguna 22 Nov 2026: "jarak
tiang ke rumah > 50 m tetap ketat tidak boleh, begitu pula tiang ke tiang > 60 m"). APPROVE DENGAN CATATAN hanya untuk hal
yang bukan pelanggaran aturan: estimasi yang perlu dicek lapangan, batas regulasi daerah yang belum tentu berlaku, data
pembanding usang, dan info.

| Golongan alasan REJECT | Kode | Aturan yang dilanggar |
|---|---|---|
| Jarak HP ke tiang | HP_JAUH_DARI_TIANG (> 50 m) | Standar 1; Handbook kasus 12 |
| Jarak tiang ke tiang | RENTANG_NP_NP / RENTANG_NP_EP (> 60 m) | Standar 9; USDA RUS 1751F-630 |
| Tiang tanpa route | TIANG_NGANGGUR (tiang baru tidak dilewati jalur) | masukan pengguna 23 Nov 2026 |
| Kabel harus ditumpu tiang | JALUR_TANPA_TIANG, UJUNG_JALUR_TANPA_TIANG, WARN_SIMPANG_TANPA_TIANG, JALUR_TERPUTUS | sama dengan batas span; sambungan & tambat di tiang (FOA; ITU-T G.984.1) |
| HP dobel / data tidak cocok | HP_DUPLIKAT_*, HP_HPDB_TIDAK_ADA_DI_KMZ, HP_KMZ_TIDAK_ADA_DI_HPDB, ADMIN_ | Standar 3 dan 4 |
| Area & izin | HP_LUAR_FUNNEL, HP_LUAR_BOUNDARY, HP/TIANG_DI_AREA_TANPA_IZIN, HP_DI_FUNNEL_LAIN, HP_DI_RFS_*, FUNNEL_SENDIRI_REJECT, BOUNDARY_TIDAK_ADA | Standar 2, 5, 6 |
| Dobel dengan cluster lain | CLUSTER_GANDA_DESAIN, HP_DUPLIKAT_LINTAS_CLUSTER, HP_DI_BOUNDARY_CLUSTER_LAIN, WARN_BOUNDARY_BERIRISAN_CLUSTER_LAIN (tiang di/dicatat cluster lain = catatan BOQ sejak 23 Nov 2026) | Standar 2 dan 4 (HP & BOQ dihitung dua kali) |
| BAKP (izin warga) | UNV_BAKP_NOT_SUPPLIED (BAKP tidak dilampirkan; BAKP kelurahan di folder induk / cluster saudara sewilayah dipakai bersama dengan catatan), BAKP_HP_KURANG, BAKP tempelan/diedit, ID BAKP beda | Standar 8 |
| Hukum persilangan | JALUR_MELINTAS_OBSTACLE (data obstacle tim), WARN_JALUR_MELINTAS_REL_NONAKTIF, JALUR_MELINTAS_TOL, JALUR_MELINTAS_REL, **WARN_TIANG_DEKAT_JALAN_TOL (< 15 m)**, **WARN_TIANG_DEKAT_REL (< 10 m, rel aktif)** | PP 23/2024; PP 34/2006 Ps. 40; PM Perhubungan 36/2011 Ps. 7 & 11 (3.15.8: tiang di rumija tol / ruang sisi rel aktif kini alasan reject, setara memotong tol/rel) |

**Masukan pengguna 23 Nov 2026 (3.15.8):**
1. Wilayah: kelurahan & kecamatan HPDB dan BAKP merujuk FINDIM (hpdb attributes). Beda wilayah atau ejaan = REJECT; kelurahan
   yang tidak ada di FINDIM kini selalu REJECT (dulu peringatan bila FINDIM > 90 hari). Daftar periksa BAKP menulis wilayah
   FINDIM sebagai nilai wajib; nama file BAKP yang menyebut kelurahan/kecamatan lain di kota yang sama =
   WARN_BAKP_WILAYAH_LAIN_DI_NAMA_FILE (hanya bila wilayah HPDB cocok FINDIM).
2. Tiang yang masuk/tercatat di cluster lain (WARN_TIANG_GANDA_LINTAS_CLUSTER, TIANG_BARU_GANDA_SAUDARA) = catatan BOQ, bukan
   alasan reject.
3. Tiang baru tanpa route (TIANG_NGANGGUR) = REJECT.
4. 1 PIC: HP duplikat dengan cluster lain tetap REJECT; kemungkinan duplikat (WARN/INFO_HP_MUNGKIN_DUPLIKAT_LINTAS_CLUSTER)
   wajib tertulis di remarks sebagai catatan.
5. OBSTACLE tim ('Obstacle (Rel KAI, Toll, dll).kmz' di folder referensi): jalur kabel yang memotong rel KA aktif/non aktif,
   jalan tol, rencana tol, kawasan hutan lindung/industri/militer, atau memotong/menyusuri (>= 20 m dalam 10 m) jalan rencana
   penurunan kabel = JALUR_MELINTAS_OBSTACLE (ERROR, REJECT). Rel KA non aktif dari OSM (bukan rel lori) juga REJECT.

**NO SPACE = lahan kosong (keputusan pengguna 24 Nov 2026):** poligon 'NO SPACE' di folder BOUNDARY bukan area tolak izin. Tiang & jalur yang lewat = boleh; HP di dalamnya = WARN_HP_DI_AREA_NO_SPACE (cek poligon/koordinat). Area bertuliskan tidak dapat izin / tanpa izin / ditolak / DROP tetap HP/TIANG_DI_AREA_TANPA_IZIN (REJECT).

**Siapa yang salah (lintas cluster, 3.15.8):** bila funnel kedua cluster berbeda, tiang dobel, HP di BOUNDARY cluster lain
dan BOUNDARY bertumpuk dinilai menurut funnel. Cluster yang tiang/BOUNDARY-nya keluar dari funnel sendiri = alasan reject;
cluster yang benar (tiang/HP/irisan di funnel sendiri) cukup catatan INFO_TIANG_MILIK_CLUSTER_INI_DICATAT_SAUDARA,
INFO_HP_BENAR_BOUNDARY_SAUDARA_MASUK, INFO_BOUNDARY_SAUDARA_MASUK_FUNNEL_INI (uji Tomohon Matani Satu, Minahasa Tuutu &
Tataaran Patar, 23 Nov 2026). Tanpa data funnel atau bila titik di kedua/tidak di funnel mana pun: kedua cluster tetap reject.

**Nomor rumah sama di cluster tetangga (3.15.8):** bukan HP duplikat bila tiap rumah ada di BOUNDARY clusternya sendiri
(tidak di BOUNDARY cluster lain) dan masing-masing bagian dari deret nomor clusternya di jalan itu (nomor n+-1/n+-2 dalam
30 m) - penomoran rumah per RT/RW (uji Tegal Pedagangan: Jl. Jeruk No 06-08 RW 04 RT 2 vs RW 03 RT 03, +-25 m).
INFO_HP_NOMOR_SAMA_DERET_BEDA, cek citra bila ragu.

Bukan alasan reject (catatan): HP > 50 m hanya bila diukur lewat jalur/akses (estimasi, cek akses), span 50-60 m (batas
regulasi daerah), HP yang dijangkau tiang cluster
saudara 1 PIC, persilangan jalan besar (izin rutin penyelenggara jalan), rel nonaktif (izin aset KAI), ID cluster yang belum
ada di FINDIM usang.
## Alat 1 — QC strand
| Pemeriksaan | Nilai (profil APD_1X4) | Tingkat | Dasar |
|---|---|---|---|
| Jarak HP ke tiang terdekat | > 50 m | ERROR | INTERNAL (Handbook kasus 12), sejalan span 50 m |
| HP di RFS DONE / RFS EXT / funnel aktif lain | ada | ERROR | Standar Review Strand |
| Wilayah HPDB vs FINDIM | beda | ERROR | data resmi operator |
| HP duplikat koordinat (≤ 0,5 m) / ID | ada | ERROR | satu rumah satu homepass |
| Kemungkinan duplikat | 0,5–**5 m** (naik dari 3 m), nomor rumah sama/kosong | INFO | RISET: GPS ponsel 4,9 m |
| HP duplikat **lintas cluster** (folder cluster saudara di folder induk) | koordinat ≤ 0,5 m; label survei ?NNN / nama usaha sama ≤ **25 m** (25–50 m WARNING); no. rumah biasa sama ≤ **15 m** (≤ 30 m bila nama jalan sama) | ERROR | pola temuan tim QC (review Jambi 2026); RISET: GPS ponsel 7–13 m urban |
| HP duplikat **label** di dalam satu cluster (HP_DUPLIKAT_LABEL) | label survei sama <= 25 m, nomor rumah sama <= 15 m (3.15.52: nomor rumah 15-30 m di jalan yang sama = WARN_HP_LABEL_SAMA) | WARNING penting (3.15.53, WARN_HP_DUPLIKAT_LABEL) | pola temuan tim QC |
| Mungkin duplikat lintas cluster | nama mirip ≥ 85 % ≤ 30 m; dua titik ≤ 2 m beda label; label umum (RUKO-1, TOKO 2) sama 5–25 m | WARNING | salah ketik / satu bangunan / nomor unit dipakai ulang per deret |
| Label umum sama (kata generik + nomor unit) | ERROR hanya ≤ **5 m** (`generic_label_match_m`); 5–25 m WARNING cek citra; > 25 m tidak dilaporkan | ERROR / WARNING | review Tomohon 2026 (RUKO-1 L3 vs Ruko-1 L7, 17 m, deret bersambung); RISET: GPS ponsel 4,9 m langit terbuka |
| Kemungkinan duplikat lintas cluster | 0,5–5 m, no. rumah kosong | INFO | GPS.gov 4,9 m |
| HP di dalam BOUNDARY cluster saudara | > 10 m dari garis = ERROR; ≤ 10 m = INFO tepi | ERROR/INFO | Standar Review Strand; toleransi GPS ponsel |
| BOUNDARY tumpang tindih dengan cluster saudara | irisan berisi HP dan lebar > 10 m = WARNING; irisan tipis = INFO | WARNING/INFO | satu rumah satu cluster |
| ID cluster dipakai cluster lain | ID 9–12 digit di nama file HPDB/KMZ sama | WARNING/INFO | ID cluster unik |
| HP di luar Funnel | > **15 m** dari tepi = ERROR; ≤ 15 m = INFO tepi (naik dari 10 m) | ERROR/INFO | RISET: 7–13 m urban |
| Rentang tiang NP–NP / NP–EP (sepanjang jalur) | > 60 m | ERROR | INTERNAL (Handbook kasus 9) |
| Rentang 50–60 m | di atas Perwal | **WARNING** hanya di kota ber-Perwal 50 m (Kota Yogyakarta/Pekalongan/Tangsel); daerah lain tidak ditulis (3.15.33) | REGULASI daerah |
| Profil "Perwal ketat" | > 50 m | ERROR | Perwal Yogyakarta/Pekalongan |
| Kabel rendah tengah bentang | tinggi klem − **2 %**·L < 5 m (6 m pada profil Perwal) | INFO | Permen PU 20/2010; praktik operator 2 % |
| Ujung jalur tanpa tiang (derajat 1) | ada | ERROR | praktik operator: tambat akhir di tiang |
| Belokan tanpa tiang | ≥ 30° WARNING; 15–30° INFO; sambungan lurus **tidak** ditandai | WARNING/INFO | pedoman konstruksi jaringan distribusi TR (NOT_APPROVED, kalibrasi) |
| Percabangan tanpa tiang | ada | WARNING | Handbook: jalur harus ada akses pole |
| Tiang nganggur | NP tidak dilewati jalur = WARNING (tahap survei; tikor di keterangan); EP = INFO (boleh) | WARNING/INFO | Handbook kasus 25; aturan tim QC: NP tidak boleh nganggur, EP/tiang feeder boleh |
| HP jauh lewat jalur/akses | garis lurus ≤ 50 m tetapi tiang → jalur → rumah > 55 m (50 m + galat GPS 5 m) | WARNING | Handbook 50 m; drop mengikuti akses ke tiang (lead-in path, Biarri FOND) |
| HP akses dalam | rumah > 40 m dari jalur survei terdekat (rumah lapis kedua/ketiga; 30 m + galat GPS 10 m) | WARNING | izin warga/BAKP; parameter desain (NOT_APPROVED) |
| BAKP | tidak ada sumber = UNVERIFIED (BAKP_NOT_SUPPLIED); dikenali dari isi/ID cluster = UNVERIFIED kandidat (BAKP_UNRECOGNIZED); dipilih manual = BAKP_MAPPED | — | spesifikasi O.1 / X-01 |
| Manifest input | jumlah HP shp = csv = HPDB, ID unik dengan format H00001, koordinat di Indonesia, ROADS tidak kosong | PASS/ERROR/UNVERIFIED | Langkah Input Desain Otomatis APD |

### Turunan teori (kabel tengah bentang, lendutan 2 %)
| Tiang | Tinggi klem* | Tengah bentang 40 m | Tengah bentang 50 m | vs 5,0 m |
|---|---|---|---|---|
| 6 m | ±4,5 m | ±3,7 m | ±3,5 m | hanya gang |
| 7 m | ±5,4 m | ±4,6 m | ±4,4 m | tidak untuk crossing → tiang 9 m |
| 9 m | ±7,2 m | ±6,4 m | ±6,2 m | lolos (juga 6 m Perwal) |

\*Tinggi klem = H − (10 % H + 0,6 m) − 0,3 m. Rumus tanam 10 % + 0,6 m (RUS 1724E-200) memberi hasil yang mirip dengan aturan tanam 1/6 panjang tiang.

### Mengapa perlu cek lintas cluster (3.5.8)
Sub-cluster satu wilayah survei (contoh review Jambi: Pasir Putih RT 05, RT 22, RT 23, RT 24) berada di dalam **satu**
poligon Funnel induk ("RT 023 PASIR PUTIH", HP plan 2192) dan memakai BAKP induk yang sama. Cek Funnel (standar 2 dan 5)
karena itu selalu lolos, padahal titik HP yang sama disalin ke dua cluster dan BOUNDARY KMZ saling tumpang tindih.
Pembanding yang benar adalah HPDB + KMZ cluster saudara. Saran cluster pemilik: (1) cluster yang BOUNDARY-nya memuat rumah;
(2) bila keduanya/tidak satu pun, cluster yang rumahnya lebih dalam di BOUNDARY (selisih ≥ 3 m); (3) bila setara, cluster
dengan tiang terdekat (kabel drop lebih pendek). Parameter `cross_name_match_m` berstatus NOT_APPROVED (perlu kalibrasi).

## Alat 2 — Alokasi FDT & FAT (estimasi)
| Langkah | Nilai | Dasar |
|---|---|---|
| FAT minimum | ceil(HP/16); 16 = 2 × 1:8 (ODP-16) | PRAKTIK operator; INTERNAL config 8–16 |
| HP–FAT | drop + jalur ≤ 120 m (path length seperti MAXPPDIST desain otomatis) | INTERNAL config |
| Satu FAT per tiang | FAT tidak bertumpuk di tiang yang sama | Handbook kasus 30 |
| Kapasitas FDT | 24 FAT = 384 HP; dibatasi juga oleh output splitter tersisa | INTERNAL |
| Penugasan | FDT terdekat ≤ 1 km diisi penuh dulu | RISET (Kim dkk., EJOR 2011); INTERNAL |
| Minimum FAT per FDT existing | FDT existing dengan sisa < 4 FAT dilewati (kecuali cukup untuk semua sisa FAT) | INTERNAL, NOT_APPROVED: satu rute 24D (±12 FAT) dari FDT jauh untuk 1–3 FAT tidak efisien; Handbook "penuhi satu FDT dulu" |
| FDT kode sama | ikon dengan kode sama ≤ 150 m = satu perangkat; desain cluster sendiri di Design Lite tidak dihitung dua kali | Handbook kasus 14; kode FDT unik per perangkat |
| Link budget | serat 0,35 dB/km + splitter **worst-case** 1:4 7,7 + 1:8 11,2 dB + 4 × 0,5 + 10 × 0,1 + margin 3 dB ≤ B+ 28 / C+ 32 dB | STANDAR ITU-T G.984.2, GR-1209 |

Dengan feeder 5 km, konfigurasi 1:4 × 1:8 (1:32) menghasilkan ±26,7 dB. Hasil ini masih ≤ 28 dB, tetapi sisa margin hanya ±1,3 dB.

## Alat 1 — catatan hasil uji lapangan 3.3.0
- Tanpa toleransi (3.15.8, keputusan pengguna 22 Nov 2026): setiap kelebihan dari batas, walau di bawah 1 m, adalah pelanggaran dan alasan reject (dulu selisih <= 1 m hanya catatan "ukur ulang").
- Titik foto bukti (sub-folder EVIDANCE/EVIDENCE di dalam folder HP) dipakai untuk memasangkan HPDB, tetapi tidak dilaporkan sebagai HP lebih.

## Alat 4 — QC APD pasca-desain (34 kasus Handbook KMZ)
| Aturan (rule_id) | Kasus | Logika ringkas | Tingkat | Data kurang → |
|---|---|---|---|---|
| SERVED | Tools hlm. 3–4 | SERVED tidak terlayani / SUPID kosong / CONNSTATUS beda dari mayoritas | ERROR / WARNING | UNVERIFIED |
| FAT_COVERAGE | 8 | HP di luar semua poligon (toleransi tepi 0,5 m), tumpang tindih, HP di coverage FAT lain | ERROR / WARNING | UNVERIFIED |
| CABLE_END | 1, 34 | Graf kabel: ujung derajat 1 tanpa FAT ≤ 3 m. Closure = INFO. Ekor > 100 m atau > 2 span = WARNING | ERROR / WARNING | UNVERIFIED |
| MULTI_FDT | 2, 22 | Induk FAT dari SUPID, hirarki ELEMENTID, dan awalan kode. Klaim ganda = ERROR. Per FDT: HP ≤ 384, splitter ≤ 12, premises ikon = jumlah HP | ERROR | UNVERIFIED |
| FAT_HP_DISTANCE | 15 | Anggota FAT = HP (endpoint keluaran desain) di dalam poligon FAT Coverage milik FAT itu (tanpa coverage: SUPID). MAXPPDIST > 150 m ERROR; 120–150 m WARNING. Tanpa MAXPPDIST: jarak **sepanjang jalur kabel** (Dijkstra) + drop dari tiang/garis drop ke rumah; garis lurus hanya bila jalur tidak tersambung (batas bawah) | ERROR / WARNING | UNVERIFIED |
| FAT_CODE | 11, 32 | Nomor D-xx melompat, kode ganda, awalan beda dari FDT, urutan vs SUPDIST, panjang label | WARNING / INFO | UNVERIFIED |
| FAT_ON_POLE | 3 | FAT > 2 m dari tiang (FAT melayang) | WARNING | UNVERIFIED |
| POLE_IDLE | 25 | Tiang **NP** > 7 m dari semua kabel distribusi/feeder = ERROR dengan tikor. EP boleh nganggur (dicatat, bukan temuan); tiang yang dilewati feeder dan tiang di seberang jalan (3–7 m) dihitung dipakai | ERROR | UNVERIFIED |
| SPAN_APD | 9 | Rentang antar tiang berurutan di sepanjang kabel > 60 m ERROR, > 50 m WARNING. Tiang penopang = tiang ≤ 7 m dari garis kabel (lebar jalur jalan sedang 2 × 3,5 m), termasuk tiang di seberang jalan (kabel menyeberang kiri-kanan) | ERROR / WARNING | UNVERIFIED |
| FAT_CENTER | 6, 33 | Rata-rata jarak HP ke FAT > 1,5 × titik paling sentral; grouping melewati FAT lain | INFO (REVIEW) | UNVERIFIED |
| SLACK | 21 | Jarak antar penanda slack > 250 m | WARNING | UNVERIFIED_SLACK |
| CROSSING | 17, 19, 27 | Kabel memotong layer rel/tol | WARNING | UNVERIFIED_REFERENCE |
| FDT_COLO_NEW | 13, 14 | Matriks bagian N: FDT hilang di Feeder/Distribusi = ERROR; posisi bergeser > 5 m = ERROR; NEW: FAT tak tersambung graf = ERROR; status UNKNOWN = UNVERIFIED | ERROR | UNVERIFIED_DATASET |
| BOM | 22, 23, 29 | HP/FAT/FDT/tiang/closure harus sama persis. Kabel: desain + slack 10 m per perangkat ± 5 %. Satuan km dinormalkan ke meter. Item existing dipisahkan | ERROR / WARNING | UNVERIFIED_BOM |
| KMZ_APD | 5, 18, 20, 28, 31 | Folder wajib dan rename (Homepass, FAT Coverage), ikon X, warna kabel 24/48/96/144, keterangan kabel, folder Existing untuk COLO, visibilitas | ERROR / WARNING / INFO | UNVERIFIED |

Kasus 16 (COLO ke cluster DROP), 24 (jenis tiang vs strand), 26 (alokasi tube), 27 (tiang 9 m di jalan lebar) dan 30
(tumpang tindih dengan existing) membutuhkan data Macro, splice plan, atau kelas jalan. Tanpa data tersebut kasus
ini dilaporkan **UNVERIFIED**, bukan lolos. Kasus 23/26 dicek oleh alat 3 dari splice plan.


## Tambahan 3.6.0 (review Jambi, Tegal, Minahasa — Oktober 2026)
| Kode | Logika | Tingkat | Dasar |
|---|---|---|---|
| CLUSTER_LAIN_DIGABUNG | ≥ 5 HP (dan ≥ 10 % HP) di satu Funnel aktif milik cluster lain (bukan RFS, bukan reject). Dilaporkan sekali, HP itu tidak dilaporkan lagi sebagai HP_DI_FUNNEL_LAIN/HP_LUAR_FUNNEL | ERROR | Satu cluster satu ID/Funnel; FINDIM OLT CLUSTER |
| BOUNDARY_MEMUAT_CLUSTER_LAIN | BOUNDARY KMZ cluster ini memuat ≥ 50 % (min. 5) HP cluster saudara = BOUNDARY induk/gabungan yang belum dipotong setelah split. Cluster saudara mendapat satu INFO_HP_DI_BOUNDARY_INDUK_CLUSTER_LAIN (bukan ERROR per HP) | ERROR | Satu rumah satu cluster; review Jambi 2026 (Bagan Pete RT 04 memuat 158/212 HP Pinang Merah, 85/93 HP Simpang Rimbo) |
| INFO_SATU_PIC_DESAIN | Cluster saudara ≤ 2 km dengan: tiang sama koordinat (≤ 1 m), jalur kabel tersambung (≤ 1,5 m), atau sub-folder KMZ ber-ID cluster lain = satu jaringan; BAKP identik atau BOUNDARY ≤ 5 m (jarak ≤ 300 m) = kemungkinan 1 PIC | INFO | Review paket bersama |
| WARN_TIANG_GANDA_LINTAS_CLUSTER | Tiang cluster ini ≤ 1 m dari tiang cluster saudara | WARNING (menghalangi Approve di remarks) | Satu tiang satu catatan BOQ |
| INFO_HP_TEPI_FUNNEL_LAIN | HP ≤ toleransi Funnel (15 m) di dalam Funnel lain dan ≤ 15 m dari/di dalam Funnel sendiri | INFO | Galat GPS ponsel 4,9 m (GPS.gov), 7–13 m urban (PLOS ONE 2019) |
| TIANG_DUPLIKAT_KMZ | Titik tiang di KMZ koordinat sama atau ≤ 1 m (dua folder) | ERROR (sejak 3.15.59) | BOQ |
| WARN_POLE_SHEET_BEDA_KMZ | Sheet tiang HPDB: tinggi beda, posisi > 5 m, baris koordinat ganda | WARNING | Konsistensi HPDB-KMZ |
| WARN_HP_TANPA_EVIDENCE | HP tanpa foto ≤ 5 m atau berlabel sama ≤ 30 m (Evidence*.xlsx + folder EVIDENCE KMZ) | WARNING | Standar Review Strand |
| WARN_CLUSTER_NAME_KOSONG | CLUSTER_NAME kosong/'-' | WARNING | Format HPDB |
| WARN_ADMIN_FINDIM_TIDAK_KONSISTEN | Baris FINDIM pembanding tidak konsisten di dalam barisnya sendiri (kolom deskriptif vs kolom akhir: kota/kabupaten beda dan kelurahan/kecamatan beda) - 3.15.8 | WARNING (bukan alasan reject; standar 3 [CEK] belum terverifikasi) | Data referensi cacat |
| WARN_CLUSTER_GANDA_DESAIN | Desain di FDT sekitar (<= 1,5x batas colo) bernama cluster sama/mirip dengan ID lain - 3.15.8 | WARNING (standar 6 [CEK]) | Cegah cluster ganda / double tagging |
| INFO_ADMIN_ID_CLUSTER_TIDAK_TERDAFTAR | ID tidak ada di OLT CLUSTER dan lebih besar dari ID terbesar berawalan 7 digit sama | WARNING | Data referensi tertinggal |
| Duplikat label | Nomor rumah sama di blok berbeda (HOMEPASS_ADDRESS_BLOCK terisi keduanya) bukan duplikat | — | Alamat |
| Tinggi tiang | 'NP-11' (tanda hubung) = nomor urut; NP+angka tanpa 'M' hanya 6/7/9 m | — | Review Jambi |
| BAKP | Semua halaman (maks 40); set baru = halaman mirip halaman 1 (beda hash ≤ 50 dari 256 bit; uji: awal set 11–38, lainnya ≥ 87) | — | — |

Remarks otomatis (remarks.py): status Reject bila ada ERROR atau WARNING penghalang (BOUNDARY tumpang tindih ber-HP, tiang
dua cluster, ID ganda); temuan berselisih ≤ 1 m dari batas (rentang, jarak HP-tiang) dan FINDIM yang tertinggal hanya menjadi
catatan; stempel tempelan di BAKP gabungan yang hanya ada di sebagian set dicantumkan sebagai "cek", bukan otomatis reject;
belokan tepat di batas sudut (≤ batas + 1°) dengan tiang ≤ 25 m dari belokan hanya catatan. Pasangan label survei sama dan
irisan BOUNDARY ditulis dengan nomor baris HPDB asli (baris HP cluster saudara disebut dengan ID cluster-nya).

Cek grup 1 PIC (grup.py): anggota grup = cluster yang terhubung sinyal INFO_SATU_PIC_DESAIN secara berantai (A-B dan
B-C = satu grup). Status grup Reject bila salah satu anggota Reject; Belum lengkap bila ada anggota yang folder-nya tidak
ada; total HP grup menentukan kebutuhan splitter/FDT bersama; tiang yang tercatat di dua KMZ dihitung sekali.

Mode batch: hasil "cluster jauh" (> 2 km, HPDB tidak dibaca) disimpan bersama kotak batasnya dan dihitung ulang untuk
cluster berikutnya, sehingga cluster yang jauh dari cluster pertama tetap dibandingkan dengan tetangganya.

## Batasan
- Dokumen operator asli tidak tersedia daring. Angka operator diambil dari salinan dan kutipan jurnal, dan nilainya bervariasi (drop 100–200 m).
- Lampiran Kominfo 2018 masih berupa rancangan, dan Perwal hanya berlaku di kotanya masing-masing. Karena itu nilai 50 m dijadikan WARNING pada profil bawaan dan ERROR pada profil "Perwal ketat". Sebelum go-live, tim perizinan perlu memastikan Perda/Perwal di kota proyek.
- Toleransi BOM (5 %) dan sudut belok (15°/30°) adalah parameter rekayasa (NOT_APPROVED). Keduanya harus dikalibrasi dengan desain nyata dan disahkan reviewer.
- Arti kode CONNSTATUS desain otomatis belum terdokumentasi di handbook. Plugin hanya menandai nilai yang berbeda dari mayoritas.
- Semua hasil adalah alat bantu. Keputusan desain dan pengecualian tetap berada pada desainer dan reviewer.

## Tambahan 3.6.1 — stabilitas dan invariansi wilayah

- **Jarak**: semua jarak pendek di modul murni Python (lintas cluster, sheet Pole, evidence, grup) memakai jari-jari kelengkungan ellipsoid WGS84 di lintang setempat (`geodesi.py`), sama dengan pengukuran ellipsoid QGIS. Galat maks 1,3e-8 terhadap Vincenty di 11 LS – 60 LU (sebelumnya konstanta ekuator, galat s.d. 0,04 %). Toleransi 0,5 m / 1 m / 5 m / 25 m bermakna sama di Aceh, Jawa, NTT maupun Papua.
- **Grid pencarian tetangga** berukuran meter: sel bujur diperlebar 1/cos(lintang terjauh), indeks memakai floor; pasangan di tepi radius tidak pernah terlewat (240 kasus uji tepi radius, 0 terlewat).
- **Toleransi snap jalur ke tiang** dikonversi ke derajat dari skala WGS84 di lintang cluster.
- **Urutan tetap**: cluster saudara dibandingkan berurutan (kode, nama, folder); kecocokan setara dipilih berdasarkan urutan baris; penelusuran folder (referensi, BAKP, evidence) diurutkan. Temuan dan remarks tidak bergantung urutan folder di disk/ZIP maupun hash seed Python.
- **Luas irisan BOUNDARY** dibulatkan sesuai resolusi sampel (1 / 5 / 10 / 100 m²) agar tidak menampilkan ketelitian semu.
- **Penulisan hasil**: shapefile hasil yang .shx/.dbf-nya tidak terbentuk (file lama masih dipegang koneksi OGR di Windows) dilaporkan sebagai gagal tulis, tidak lolos diam-diam.
- **Uji di QGIS 3.40.14**: 209 (+210 lewat grup), 213, 210 dijalankan dua kali dengan urutan terbalik → semua QC_TEMUAN, layer QC/*, REMARKS, LAPORAN_INPUT dan REKAP_GRUP identik.
- **Uji**: grup Minahasa (209/210, 211/213) dan Jambi (Pinang Merah, Simpang Rimbo, Bagan Pete) dipindah ke Aceh, Papua, NTT, Kalimantan, Jakarta + 5 urutan acak + ulang + 4 hash seed → 33 + 4 run, 0 beda temuan dan remarks.

## Tambahan 3.8.0 — anggota FAT dari FAT Coverage, jarak sepanjang jalur, tiang seberang jalan, akses rumah

Permintaan tim QC (dokumen *improve QC QGIS*) dan kasus grup lapangan (HP > 50 m dari tiang; rumah di belakang rumah lain):

- **Rumah terlalu jauh dari FAT (alat 4)**: anggota FAT kini ditentukan oleh **poligon FAT Coverage** milik FAT (endpoint
  keluaran desain otomatis). HP yang SUPID-nya menunjuk FAT jauh tetapi letaknya di coverage FAT lain tidak lagi membuat
  FAT itu "terlalu jauh" (kesalahan SUPID tetap dilaporkan oleh FAT_COVERAGE sebagai HP_WRONG_FAT_AREA). Jarak diukur
  **sepanjang jalur kabel** (graf kabel distribusi/pancingan/drop, Dijkstra) sampai tiang drop terdekat lalu ke rumah, atau
  sampai ujung garis drop bila digambar. Garis temuan di peta mengikuti jalur itu. Dasar: desain otomatis menghitung
  MAXPPDIST lewat jalur; drop mengikuti *lead-in path* ke tiang/struktur terdekat (Biarri FOND, *drop tier settings*).
- **Rentang tiang (alat 4)**: tiang sampai **7 m** dari garis kabel dihitung tiang penopang (tiang di seberang jalan, kabel
  menyeberang kiri-kanan). 7 m = lebar jalur jalan sedang 2 × 3,50 m (Permen PU 19/PRT/M/2011 Lampiran, telah diganti
  Permen PUPR 5/2023 — acuan orde besaran). Contoh dokumen: tiang tengah 4–5 m dari garis tidak lagi menghasilkan bentang palsu.
- **Tiang nganggur**: NP yang tidak dilewati kabel = ERROR (alat 4) / WARNING (alat 1, tahap survei) dengan **tikor**
  (lintang, bujur) di keterangan dan remarks. EP dan tiang yang dilewati kabel feeder boleh (aturan tim QC).
- **Akses rumah (alat 1, `akses.py`)**: jarak tiang → rumah dihitung juga lewat jalur survei (menyusuri jalur lalu masuk ke
  rumah). HP_JAUH_LEWAT_JALUR (sejak 3.15.47 alasan reject; sebelumnya WARN_HP_JAUH_LEWAT_JALUR) bila > 55 m (50 m + galat GPS 5 m) padahal garis lurusnya ≤ 50 m; INFO_HP_AKSES_DALAM bila
  rumah > 40 m (asumsi desain rumah lapis pertama < 30 m dari jalan, perlu kalibrasi, + galat GPS urban 10 m) dari jalur survei terdekat (rumah lapis kedua/ketiga — akses masuk drop perlu dicek, izin melintas pekarangan / BAKP).
  Batasan: hanya jalan/gang yang digambar sebagai jalur survei yang dikenal; gang yang belum digambar membuat rumah tampak
  "dalam" (karena itu WARNING, bukan ERROR).
- **HP dibackup cluster lain (arahan pengguna 4 Des 2026, 3.15.20)**: HP > 50 m ke tiang cluster sendiri tetapi <= 50 m ke tiang cluster lain (beda funnel, data ada di batch/1 PIC) yang dilewati jalur kabel cluster itu = INFO_HP_TERCOVER_TIANG_SAUDARA ("DIBACKUP cluster lain"), bukan reject; koordinasikan FAT/drop dengan cluster tersebut. Berlaku juga untuk drop lewat jalan depan dan gang tanpa tiang. Menggantikan pembatasan 3.14.0 di bawah (Kakaskasen Ling. 5 dan WAILAN L06 kini tercover; status tetap Reject karena alasan lain).
- **Wilayah HPDB = FINDIM, satu cek ketat (3.15.20)**: tulisan kelurahan, kecamatan, kota/kabupaten dan provinsi (AC-AF) harus identik dengan FINDIM, sebagai bagian standar 3 dan selalu aktif. Kolom final FINDIM kosong -> acuan dari kolom deskriptif ('Kelurahan Manembo-nembo Atas' -> 'MANEMBO-NEMBO ATAS', 'Kota Bitung' -> 'KOTA BITUNG', 'Kabupaten Minahasa' -> 'KAB. MINAHASA'). Beda ejaan, tanda hubung, spasi, huruf atau awalan KOTA/KAB. = HPDB_WILAYAH_BEDA_FINDIM (**REJECT**, keputusan pengguna 4 Des 2026 sore; 3.15.20 sempat warning; laporan menjelaskan tiap kolom: tertulis, FINDIM, dan letak bedanya). **Rujukan cadangan (3.15.21):** patokan utama tetap FINDIM; bila kelurahan tidak ada di FINDIM, wilayah HPDB dibandingkan dengan data resmi Kemendagri (Kepmendagri No 300.2.2-2138 Tahun 2025; berkas WILAYAH_KEMENDAGRI_*.sql di folder referensi, sumber github.com/cahyadsn/wilayah, MIT). Terdaftar di Kemendagri & tulisan identik = WARN_ADMIN_KELURAHAN_BELUM_DI_FINDIM (minta FINDIM terbaru); tulisan beda = HPDB_WILAYAH_BEDA_FINDIM (reject, acuan Kemendagri); tidak ada di keduanya = ADMIN_KELURAHAN_TIDAK_ADA (reject).
- **Tiang bersama 1 PIC lintas funnel (kajian Pinokalan 27 Nov 2026, 3.15.12)**: HP > 50 m ke tiang cluster sendiri tetapi <= 50 m ke tiang cluster saudara 1 PIC yang DILINTASI KABEL CLUSTER INI (<= 3 m dari jalur sendiri) = INFO_HP_TERCOVER_TIANG_SAUDARA, bukan reject: tiang itu tiang bersama yang hanya dicatat sekali di KMZ saudara; FAT cluster ini bisa dipasang di sana. Berlaku juga untuk drop lewat jalan depan. Tiang saudara beda funnel yang hanya dilewati kabel saudara TETAP tidak dihitung (keputusan 3.14.0, Kakaskasen Ling. 7 tetap Reject). Pinokalan: 20 HP tercover di jalur sendiri 0,3-2,1 m; 0354 H00068 (tiang saudara 46 m dari jalur sendiri) tetap HP_JAUH_DARI_TIANG.
- **HP di luar Funnel = ketat 0 m (keputusan pengguna 25 Nov 2026, Griya Andika B-12 4,5 m & B-13 11,4 m)**: toleransi tepi Funnel bawaan dulu 15 m (galat GPS) sehingga HP yang jelas di luar garis Funnel hanya INFO. Titik HP KMZ digambar di atas citra, bukan GPS; sesuai prinsip 'lebih 1 m tetap reject', bawaan FUN_TOL = 0 m: HP di luar garis Funnel = HP_LUAR_FUNNEL (ERROR). Parameter Advanced tetap bisa diisi bila tim memutuskan lain.

## Tambahan 3.15.14 - jalan/gang tanpa tiang berisi beberapa rumah = WARNING PENTING (CIBURUY RW 02, 1 Des 2026)
Reviewer meminta tiang di -6.836582, 107.475631: rumah 58, NN-45, NN-37, NN-51 menghadap jalan samping tanpa tiang; drop dari satu tiang di pojok jalan utama 31-52 m (semua <= 50 m garis lurus, jadi bukan pelanggaran batas). WARN_GANG_PERLU_TIANG: >= 3 HP yang jalan depannya tidak dilewati jalur dan drop lewat jalan > 30 m, dikelompokkan per jalan (titik jalan depan <= 30 m berantai), dengan >= 2 HP > 40 m (80 % batas). Usulan titik tiang = titik di garis tengah jalan itu yang membuat drop terjauh paling pendek. Bukan alasan reject (tidak membuat palsu pada aturan 50 m), tetapi selalu disebut di remarks; pada cluster Reject ditulis 'Catatan penting: ...'. Kalibrasi: tanpa syarat >= 2 HP > 40 m desain revisi kena 3 lokasi lain (30-34 m / satu rumah 48 m); dengan syarat ini tinggal lokasi reviewer (desain lama) dan satu lokasi 6 rumah 32-48 m (rumah 47, 48, 49, 78, 80, 82) yang polanya sama. Syarat ketiga: satu tiang di usulan titik harus menyelesaikan masalahnya (drop terjauh dari usulan <= 30 m dan turun >= 15 m); deretan panjang 15-19 rumah di antara dua jalan (Pinokalan) tidak lolos syarat ini. Usulan titik: di antara titik yang memenuhi, yang paling dekat tiang yang ada (bentang baru terpendek). 1 PIC: gang yang rumahnya terjangkau tiang bersama (dilintasi kabel cluster ini) dinilai ulang dan tidak dicatat bila tidak lagi memenuhi. Hasil uji 39 kasus: 11 lokasi di 7 cluster (CIBURUY lama: lokasi reviewer, usulan 24 m dari titik reviewer; Gorontalo, Pepedan, Pinokalan, Matani), status tidak ada yang berubah. Saklar profil: gang_perlu_tiang. Usulan dipilih dari titik-titik di garis tengah jalan OSM (tiap 3 m) agar tidak jatuh di atap rumah; 10 lokasi diperiksa pada citra satelit (gambar verifikasi), semua menunjukkan rumah berjajar di jalan tanpa jalur/tiang.

## Tambahan 3.15.14 - ujung jalur di batas Funnel cluster tetangga = WARNING (MATANI DUA Ling. 10, 1 Des 2026)
Jalur Ling. 10 keluar boundary-nya dan berhenti 1,2 m dari batas Funnel LINGKUNGAN 9-MATANI DUA; menurut pengguna tidak apa-apa: itu titik sambung ke jaringan cluster tetangga (tiang bersama dicatat sekali, di KMZ tetangga). UJUNG_JALUR_TANPA_TIANG menjadi WARN_UJUNG_JALUR_DI_FUNNEL_SAUDARA bila: ujung <= snap 10 m dari tepi Funnel cluster lain yang aktif (bukan RFS, bukan berstatus reject/drop) dengan nama wilayah sama (nama Funnel tanpa LINGKUNGAN/RT/RW/DUSUN + nomor; MATANI DUA = MATANI DUA), DAN data cluster tetangga tidak ikut dijalankan (tidak ada tiang cluster saudara <= 150 m dari ujung). Bila data tetangga ikut dijalankan, aturan 1 PIC yang memutuskan: ujung di tiang saudara = INFO, tanpa tiang = tetap reject. Uji 40 kasus: hanya kasus ini yang berubah. Saklar profil: ujung_di_funnel_saudara.

## Tambahan 3.15.15 - 1 PIC yang gambarnya tidak rapi (WAILAN 6 cluster, 1 Des 2026)
1. HP yang berada di Funnel cluster LAIN (CLUSTER_LAIN_DIGABUNG, data tetangga digabung ke HPDB/KMZ ini) bukan rumah cluster ini: jarak ke tiang dinilai terhadap seluruh jaringan 1 PIC (tiang saudara yang dilewati jalur saudara itu, <= 50 m) -> INFO_HP_TERCOVER_TIANG_SAUDARA; drop lewat jalan juga. Akar masalahnya (data cluster lain digabung) tetap alasan reject. WAILAN: 34 HP 'jauh' (L08 baris 59-72 168 m ke NP-17) ternyata 8-35 m dari tiang L11/L08/L04.
2. Tiang cluster saudara 1 PIC BEDA funnel yang berdiri di atas jalur cluster ini (<= 3 m, toleransi tiang sendiri) dan dilewati jalur saudaranya = tiang bersama: memecah rentang dan menjadi tiang di ujung/belokan/percabangan jalur (sama dengan logika 3.15.12 untuk drop HP). L11 NP6-02 - NP6-01 98,8 m ditumpu NP-12 (1,3 m) & NP-13 (0,6 m) L08.
3. Funnel milik cluster = Funnel yang terdaftar di FINDIM dengan ID cluster ini (bila memuat >= 20 % HP), bukan sekadar Funnel dengan HP terbanyak (L04: 31 HP Ling. 4 vs 33 HP Ling. 5).
Tetap: HP di Funnel SENDIRI yang hanya terjangkau tiang saudara yang tidak dilintasi kabel cluster ini = HP_JAUH_DARI_TIANG (keputusan 3.14.0 Kakaskasen; WAILAN L06 baris 6, 7, 34). Uji: status semua kasus tidak berubah; Kakaskasen/Pinokalan/Gorontalo/Procot/Matani hanya ujung/belokan/rentang yang ternyata di tiang saudara di atas jalur sendiri. **3.15.13 (27 Nov 2026, DUKUHWRINGIN RW 03 H00007 = 0,18 m):** bawaan FUN_TOL = 0,5 m. HP yang <= 0,5 m di luar garis Funnel dianggap DI GARIS (INFO_HP_TEPI_FUNNEL), karena garis Funnel dan titik HP sama-sama digambar tangan di atas citra (geser citra 1-3 m) sehingga selisih di bawah 0,5 m tidak bisa dibedakan dan tak terlihat oleh reviewer. Lebih dari 0,5 m tetap HP_LUAR_FUNNEL (Griya Andika 4,5 m & 11,4 m tetap reject).
- **Drop lewat jalan depan (alat 1, `akses_drop.py`, 3.15.10; masukan reviewer 25 Nov 2026, Procot RW 02)**: rumah menghadap jalan yang TIDAK dilewati jalur kabel; tiang terdekat di jalan lain < 50 m garis lurus tetapi garis itu melintas rumah/pekarangan lain. Panjang drop diukur lewat ruang jalan (jaringan jalan OpenStreetMap semua kelas, termasuk gang): rumah -> jalan depan -> lurus di atas koridor jalan (+-9 m dari garis tengah) atau menyusuri jalan -> tiang. Drop langsung tetap sah bila bagian garis lurus di luar ruang jalan tidak lebih dari halaman rumah itu sendiri (+3 m). > 55 m (50 m + galat GPS 5 m) = HP_DROP_LEWAT_JALAN_DEPAN (ERROR, reject); 50-55 m = WARNING (ukur ulang). Rumah > 40 m dari jalan OSM mana pun (gang belum dipetakan) tidak dinilai; OSM tidak terjangkau = 'TIDAK DICEK' di laporan. Uji kepekaan 25 Nov 2026: Procot 7/108 HP, Gorontalo RW 01 5/330, Karundang 2/288, Cianjur 0/310, Kepandean 0/124 - semuanya rumah yang jalan depannya tanpa jalur kabel.
- **Kecepatan**: titik-dalam-poligon memakai indeks kotak-batas (FAT_COVERAGE 6.000 HP × 300 poligon: 10,1 s → 0,1 s),
  jarak titik-ke-kabel memakai indeks ruas (`SegGrid`), FAT_CENTER memakai indeks FAT. Seluruh aturan inti untuk 6.000 HP
  / 1.052 tiang / 300 FAT: 10,2 s → 1,4 s; hasil aturan lain tidak berubah (5 berkas uji lama tetap lulus).

## Tambahan 3.8.2 — lintas cluster mode KMZ saja / KMZ 1 PIC (review Tomohon & Pematangsiantar, November 2026)
- **Cluster saudara mode KMZ saja**: pada folder tanpa HPDB (termasuk KMZ "1 PIC" yang dipecah ke `_KMZ_PER_AREA`), folder
  saudara yang hanya berisi KMZ survei ikut dibandingkan. Sebelumnya saudara wajib ber-HPDB sehingga 7 lingkungan Kakaskasen
  tercatat "Cluster saudara dibandingkan: 0" dan 15 tiang yang sama koordinat di Lingk. 4 & 6 lolos. Mode ber-HPDB tidak berubah.
- **BOUNDARY di akar area**: placemark poligon yang diletakkan langsung di folder area (tanpa folder BOUNDARY) dibungkus folder
  BOUNDARY saat KMZ dipecah, bila area itu belum punya folder BOUNDARY.
- **Label survei mode KMZ saja**: nama titik KMZ (`? -37`) dipakai sebagai label untuk cek label sama di dalam cluster dan lintas
  cluster (aturan 25 m / 25–50 m tidak berubah).
- **Penomoran label urut diulang** (`seq_labels_restart`): bila ≥ 5 label ?NNN dan ≥ 50 % label urut cluster yang lebih kecil juga
  ada di cluster saudara, tetapi median jarak pasangan berlabel sama > 2 × 50 m, label urut tidak dipakai sebagai pengenal
  lintas cluster untuk pasangan itu (KMZ 1 PIC Tomohon: 72–98 % label sama, median 116–699 m). Duplikat tetap dinilai dari
  koordinat (≤ 0,5 m ERROR, 0,5–5 m INFO) dan nama usaha/bangunan.
- **Jalur berimpit (info)**: panjang ruas jalur yang searah (≤ 20°) dan ≤ 2 m dari jalur cluster saudara, dilaporkan bila ≥ 30 m.
  Bukan kesalahan: dua kabel boleh lewat ruas tiang yang sama; kesalahan BOQ adalah tiang yang dicatat di dua KMZ
  (WARN_TIANG_GANDA_LINTAS_CLUSTER, tetap ≤ 1 m).
- **Remarks**: HP yang sudah disebut "> 50 m ke tiang" tidak disebut lagi sebagai "jauh dari jalur/akses"; kelebihan < 0,05 m dari
  batas ditulis "< 0,1 m"; ID cluster yang belum ada di FINDIM berumur > 90 hari menjadi catatan (findim_stale), bukan alasan reject.
- **BAKP**: PDF dengan object stream terkompresi (PDF 1.5+, CamScanner) kini terbaca per halaman; ID 9–12 digit di judul/subjek
  PDF yang berbeda dari ID cluster → WARN_BAKP_ID_METADATA_BEDA (bukan penghalang, wajib dicocokkan manual).
- **Evidence**: folder `EVIDEN` dikenali; folder foto di luar folder HP (mis. `Dokumentasi`) dilaporkan sebagai foto umum, tidak
  dipakai untuk cek "HP tanpa foto".

## Tambahan 3.9.2 — label umum & peta dasar (review Tomohon, November 2026)
- **Label umum** (`generic_unit`): kata generik (RUKO, TOKO, KIOS, KOS, WARUNG, RUMAH, KANTOR, ...) + nomor unit
  ('RUKO-1', 'Toko 2', 'KIOS A3', 'Kos No 12'). Nomor seperti ini diulang di tiap deret bangunan/lingkungan, jadi label sama
  bukan bukti rumah yang sama: ERROR hanya ≤ 5 m, 5–25 m WARNING "cek citra", > 25 m tidak dilaporkan. Hanya mempersempit
  jenis 'nama usaha'; nama khas, nomor urut survei dan nomor rumah biasa memakai aturan lama.
- **Hubungan deret** (`series_relation`): bila kedua cluster punya ≥ 2 unit berlabel umum yang sama, celah terdekat antarderet
  dibandingkan dengan jarak antarunit (median tetangga terdekat). Celah > 1,5 × jarak antarunit = deret bersambung (kemungkinan
  unit berbeda); selain itu deret saling tumpang (kemungkinan disurvei dua kali). Hanya keterangan; tingkat tetap WARNING.
- **Peta dasar** QGIS (Esri World Imagery / OpenStreetMap) hanya latar pembuktian; tidak dipakai dalam perhitungan QC.

## Tambahan 3.10.0 — strand, grup 1 PIC dan konsistensi (review strand Jambi Suka Karya, 13 cluster RT, November 2026)
- **Strand / wilayah induk** (`grup.strands`): cluster dengan funnel cluster sama, file BAKP identik, file TSSR identik, atau
  satu grup 1 PIC disatukan (union-find, transitif) menjadi satu strand. Strand bisa berisi beberapa sub-jaringan yang
  terpisah jauh (Suka Karya: 10 + 3 cluster, terpisah +-300 m). Dokumen (BAKP/TSSR) dinilai di level strand, desain
  (boundary, tiang, FDT) per sub-jaringan. Laporan `REKAP_STRAND_<nama>.txt/.csv` + remarks strand <= 255 karakter.
  Strand tidak mengubah status cluster.
- **TSSR strand**: TSSR yang identik (SHA-256) dengan TSSR cluster lain tidak lagi dibandingkan jumlah HP-nya dengan HPDB
  cluster ini (dulu 13 cluster tertulis "TSSR 1242 HP vs HPDB n HP"); temuan WARN_TSSR_DIPAKAI_BERSAMA (catatan, bukan
  penghalang, sama dengan WARN_TSSR_HP_BEDA). Rekap strand membandingkan HP TSSR dengan total HPDB strand.
- **HP di irisan BOUNDARY**: satu sumber angka per pasangan. "n HP masuk boundary X" yang seluruhnya berada di irisan
  dengan X digabung ke frasa "boundary tumpang tindih dgn X", memakai prioritas & sifat penghalang frasa HP di boundary.
  Kedua cluster kini menyebut baris HP yang sama (dulu RT 03 "4 HP" karena ambang 10 m, RT 11 "8 HP"). Ambang 10 m tetap
  menentukan ERROR per HP. Frasa irisan diurutkan dari luas terbesar dan punya tiga tingkat (rinci / ringkas / jumlah).
- **Penyusunan remarks**: versi rinci sebuah alasan penghalang tidak dipakai bila menutup versi terpendek alasan penghalang
  berikutnya. Diuji pada 5.200 kombinasi temuan nyata: status tidak pernah berubah; jenis temuan lain menghasilkan teks
  identik dengan 3.9.5.
- **Irisan vs bersinggungan (grup)**: irisan < 100 m2 tanpa HP (+-2 m x 50 m garis batas yang digambar tangan) dicatat
  "bersinggungan", tidak dihitung sebagai pasangan tumpang tindih.
- **Tiang ganda lintas cluster**: jenis tiang dibaca seperti cek span (EP/EXT/TE = eksisting, NP/T6/baru = baru). Tiang BARU
  di dua KMZ = BOQ tiang baru ganda; tiang EKSISTING di kedua KMZ = catatan sewa/attachment ganda (bukan BOQ tiang baru).
  Kode temuan & tingkat tidak berubah.
- **Jalur berimpit simetris**: dihitung dua arah (A->B dan B->A), diambil yang terbesar, sehingga kedua cluster menyebut
  angka yang sama.
- **Rencana FDT grup** (`grup.fdt_plan`): colo setiap anggota satu jaringan dibandingkan; lebih dari satu rencana (FDT
  existing berbeda dan/atau FDT baru) = TIDAK TERPADU; dua anggota ke FDT yang sama dicek terhadap kapasitas FDT. Sisa
  kapasitas FDT grup < 5 % ditandai "cadangan tipis".
- **CLUSTER_NAME campur** (WARN_HPDB_CLUSTER_NAME_CAMPUR, standar 3): nama dibandingkan setelah normalisasi penulisan
  ('RT16' = 'RT 016' = 'RT 16'); cluster pemilik = nama dengan RT yang sama dengan nama folder, lalu terbanyak. Label minoritas
  yang sama dengan cluster saudara disebut "kemungkinan HP pindahan". Variasi penulisan saja = info di laporan.
- **BOUNDARY memotong diri** (WARN_BOUNDARY_TIDAK_VALID, standar 2): uji silang antarruas tidak bersebelahan (OGC Simple
  Features: poligon sah tanpa sisi bersilang); titik potong dilaporkan.
- **Nama berkas** (INFO_NAMA_FILE_HP_BEDA): jumlah HP di nama KMZ/TSSR/BAKP dibandingkan dengan isi HPDB (info, tidak masuk
  remarks).
- **Wilayah sheet lain** (standar 3, info): kombinasi kelurahan/kecamatan/kota sheet tiang dibandingkan dulu dengan sheet
  homepass yang sudah sesuai FINDIM; isi kolom yang tertukar (KECAMATAN berisi nama kelurahan) dilaporkan "tertukar", tidak
  lagi dicocokkan ke FINDIM (dulu menghasilkan wilayah jauh seperti 'Kabupaten Kerinci').

## Tambahan 3.11.0 — 1 PIC / berdampingan sebagai satu wilayah (revisi pembuat, 5 November 2026)
- **Boundary bertumpuk diterima**: dalam pasangan cluster 1 PIC / berdampingan (satu jaringan, BOUNDARY bersinggungan/
  berdampingan <= 5 m, atau BAKP identik dalam 300 m) yang **satu funnel** (funnel cluster = funnel aktif/RFS EXT yang memuat
  HP terbanyak, dari data referensi), irisan BOUNDARY (INFO_BOUNDARY_BERIRISAN_1PIC) dan HP di BOUNDARY saudara
  (INFO_HP_DI_BOUNDARY_SAUDARA_1PIC) menjadi catatan, bukan alasan reject. Tanpa data referensi funnel, toleransi hanya
  berlaku bila ada bukti satu wilayah induk (BAKP identik, TSSR identik, atau BOUNDARY induk sama).
- **Lintas funnel tetap salah**: funnel kedua cluster diketahui dan berbeda -> HP_DI_BOUNDARY_CLUSTER_LAIN /
  WARN_BOUNDARY_BERIRISAN_CLUSTER_LAIN tetap (ERROR/penghalang) dengan keterangan "LINTAS FUNNEL". Cek HP di funnel lain,
  cluster lain digabung, RFS DONE/EXT tidak berubah.
- **Tetap dikaji**: HP duplikat lintas cluster (rumah sama di dua HPDB), tiang ganda, BOUNDARY induk yang memuat sebagian
  besar HP cluster lain (belum dipotong) dan BOUNDARY identik tetap seperti 3.10 - itu bukan "bertumpuk", melainkan satu rumah
  di dua cluster atau boundary yang belum dibuat per cluster.
- **HP > 50 m tercover tiang saudara** (INFO_HP_TERCOVER_TIANG_SAUDARA): HP yang garis lurusnya > batas (hp_pole_max_m) ke
  semua tiang cluster sendiri, tetapi <= batas yang sama ke tiang cluster saudara yang ditoleransi (satu funnel/wilayah induk)
  **yang dilewati jalur kabel cluster itu (<= 5 m dari ruas sejak 3.12.0; 3.11.0: 2 m)**, menjadi catatan dengan nama tiang, jenis tiang dan saran desain
  (drop dari tiang bersama atau pindahkan HP). Tiang saudara yang tidak dilewati jalur tidak dihitung (review Suka Karya: 39
  HP > 50 m; 27 tercover tiang ber-jalur, 12 tetap reject; tanpa syarat jalur 39 akan lolos semua). Standar 1 dihitung ulang.
- **Akses lewat jalur** (WARN_HP_JAUH_LEWAT_JALUR) tetap peringatan, karena graf akses hanya memuat jalur cluster sendiri;
  tiang saudara <= batas dicatat sebagai alternatif. **Diganti 3.15.47** (lihat Tambahan 3.15.47 di bawah).
- Saklar profil `cross_1pic_overlap_ok` dan `cross_1pic_pole_cover` (bawaan true). Bila false, hasil identik dengan 3.10.0
  (diuji pada batch Suka Karya).

## Tambahan 3.12.0 — jalur cluster ditumpu tiang cluster saudara 1 PIC (kajian folder REVIEW STRAND Suka Karya, 5 Nov 2026)
Dasar (sumber dapat diperiksa):
- **Bentang = jarak dua titik tumpu kabel berurutan.** USDA Rural Utilities Service, Bulletin 1751F-630 *Design of Aerial
  Plant* (1996), Definitions: "Span Length: The horizontal distance between two adjacent supporting points of a cable";
  Corning Cable Systems, Application Engineering Note AEN 14 *Sag and Tension - General* (rev. 5): "Span length - the
  straight line-of-sight distance between consecutive poles". Tiang cluster saudara yang menumpu kabel memutus bentang.
- **Tiang sudut & ujung bertreklam.** USDA RUS Bulletin 1751F-650 *Aerial Plant Guying and Anchoring* (1996) ps. 3.1-3.5
  (guy untuk sudut 5-60 derajat, dua head guy >= 60 derajat; "deadend guy ... to hold the pole at the end of a line"). Standar
  tidak mensyaratkan tiang milik cluster/penyelenggara yang sama.
- **Pemanfaatan bersama tiang.** UU 36/1999 tentang Telekomunikasi ps. 34A-34B (sisipan UU 11/2020 Cipta Kerja jo. UU 6/2023):
  pemilik infrastruktur pasif wajib membuka akses pemanfaatan bersama; SE Kepala Otorita IKN 011/SE/Kepala-Otorita IKN/X/2023
  Lampiran I B.4: tiang "dimanfaatkan secara bersama".
- **Batas bentang regulasi daerah 50 m**: contoh Peraturan Wali Kota Tangerang Selatan 47/2019 ps. 5J ("jarak antara tiang
  penyangga fiber optik paling jauh 50 meter").
- **Toleransi posisi**: GPS ponsel 4,9 m di langit terbuka (GPS.gov), 7-13 m di permukiman (Merry & Bettinger, PLOS ONE
  14(7) e0219890, 2019). Data REVIEW STRAND: 296 dari 303 tiang (98 %) <= 5 m dari jalur KMZ-nya sendiri, hanya 68 % <= 2 m.

Aturan (saklar profil `cross_1pic_route_support`, bawaan true; berlaku hanya untuk pasangan yang ditoleransi 3.11:
1 PIC/berdampingan & satu funnel/wilayah induk):
- Tiang cluster saudara dihitung bila <= 5 m (POLE_ROUTE_M) dari jalur cluster saudara itu (bagian jaringannya).
- **Rentang**: tiang saudara <= 3 m (POLE_ON_LINE_M, sama dengan tiang cluster sendiri) dari garis rentang memecah rentang;
  rentang terpanjang yang tersisa dinilai ulang dengan batas yang sama (<= 50 m INFO_RENTANG_DITUMPU_TIANG_SAUDARA,
  50-60 m INFO_RENTANG_REGULASI, > 60 m RENTANG_* dengan nilai baru dan panjang tanpa tiang saudara di keterangan).
- **Belokan / ujung jalur / percabangan tanpa tiang**: simpul <= snap_m (parameter snap yang sama untuk tiang cluster sendiri)
  dari tiang saudara -> INFO_TITIK_JALUR_DI_TIANG_SAUDARA dengan pengingat treklam/tambat akhir di tiang itu.
- Bila bagian 1 PIC gagal dihitung, semua temuan dikembalikan seperti sebelum bagian itu (cek inti tidak ikut gagal).
Hasil REVIEW STRAND: KOTA RT 04 NP-08 - NP-06 240 m -> 53 m (5 tiang RT 05); RT 10 NP6-10 - NP6-12 547 m -> 154 m (6 tiang
RT 07); 23 belokan/ujung jalur di tiang saudara; tidak ada rentang lain yang lolos, karena tiang saudara terdekat 3,2-5,8 m dari
garis (di luar toleransi 3 m tiang sendiri).
Saklar ketiga aturan 1 PIC false -> hasil identik dengan 3.10.0 (diuji pada batch Suka Karya).

## Tambahan 3.13.0 — integritas jalur: satu jaringan kabel utuh yang ditumpu tiang (revisi pembuat 6 Nov 2026)
Masalah: cek rentang lama hanya menilai bagian jalur yang **kedua ujungnya tiang**. Bagian jalur yang berujung di titik tanpa
tiang (ujung jalur, percabangan) atau yang tidak punya tiang sama sekali tidak pernah diukur sepanjang jalurnya; lingkar jalur
yang semua titiknya bukan tiang tidak ditelusuri sama sekali; garis yang bersilang tanpa simpul, garis yang terputus, dan garis
yang digambar dua kali tidak terdeteksi. Ujung jalur dan percabangan tanpa tiang sudah tercatat di QC_TEMUAN tetapi tidak
masuk remarks, sehingga cluster bisa 'Approve' walau jalurnya tidak bisa dibangun.

Dasar (sumber dapat diperiksa):
- **Bentang = jarak dua titik tumpu kabel berurutan** (USDA RUS Bulletin 1751F-630, Definitions; Corning AEN 14). Kabel di
  antara tiang dan titik tanpa tiang tetap kabel tanpa tumpuan; panjangnya diukur **sepanjang jalur** sampai tiang terdekat
  dan dinilai dengan batas bentang yang sama (Handbook 60 m; regulasi daerah 50 m).
- **Ujung jalur di tiang tambat akhir**: USDA RUS Bulletin 1751F-650 ps. 3.5 (deadend guy "to hold the pole at the end of a
  line").
- **Sambungan/percabangan di tiang**: Fiber Optic Association, *Aerial Workmanship* (foa.org/tech/ref/OSP_Construction/
  Aerial_Workmanship.html): "Splice closures should be attached to poles"; "All loops of cable must be secured to a pole at
  the end of the span"; "no loose hanging cables along the span".
- **Satu jaringan**: ITU-T G.984.1 ps. 1 ("one-to-many relationship between the OLT and the ONU/ONTs") dan ps. 3.6 (ODN
  "realizes the optical transmission from the OLT towards the users"): bagian jalur yang tidak tersambung ke jaringan
  cluster tidak bisa dialiri serat dari FDT cluster itu.
- **BOQ kabel**: panjang kabel dihitung dari panjang garis jalur; garis yang digambar dua kali menggandakan panjang kabel.

Aturan (saklar profil `route_integrity`, bawaan true; false = perilaku 3.12, termasuk remarks):
| Kode | Tingkat | Aturan |
|---|---|---|
| JALUR_TANPA_TIANG | ERROR (reject) | (a) bagian jalur tanpa satu pun tiang (berapa pun panjangnya >= 1 m); (b) ujung jalur > 60 m sepanjang jalur dari tiang terakhir; (c) dua tiang yang dihubungkan lewat percabangan tanpa tiang > 60 m (50-60 m = INFO_RENTANG_REGULASI; EP-EP tidak dinilai, sama dengan rentang biasa). Tiang <= 3 m dari garis memecah bagian ini (aturan tiang sendiri). |
| JALUR_TERPUTUS | ERROR (reject) | bagian jalur yang bertiang tetapi celahnya ke jalur cluster lain > snap_m (10 m). Cluster > 1 FDT (HP > kapasitas FDT) -> WARN_JALUR_TERPUTUS. Celah <= snap_m = celah gambar: ujungnya sudah dinilai sebagai ujung jalur. |
| UJUNG_JALUR_TANPA_TIANG | ERROR (reject, baru masuk remarks) | sama dengan sebelumnya; keterangan ditambah panjang kabel sepanjang jalur dari tiang terakhir. |
| WARN_SIMPANG_TANPA_TIANG | WARNING penghalang (reject, baru masuk remarks) | percabangan > snap_m dari tiang = sambungan tergantung di bentang. Juga percabangan yang tidak disatukan di simpul: ujung garis yang berhenti/melewati <= 3 m (POLE_ON_LINE_M) dari garis lain, atau titik sudut garis yang diletakkan <= 0,5 m di garis lain (menggantikan temuan ujung jalur di titik itu). Derajat simpul dihitung dari tetangga BERBEDA: garis rangkap yang berakhir di titik sudut garis lain bukan percabangan; ujung bolak-balik = ujung jalur. |
| WARN_JALUR_BERSILANG_TANPA_TIANG | WARNING (catatan) | dua garis jalur menyilang/menempel (sudut >= 10 derajat) tanpa simpul bersama dan > snap_m dari tiang: bisa percabangan tanpa tiang atau dua kabel terpisah -> ditinjau. |
| WARN_JALUR_BERTUMPUK | WARNING (catatan) | ruas jalur sejajar (sudut < 10 derajat) berjarak <= 1 m sepanjang >= 5 m (galat GPS ponsel 4,9 m, GPS.gov): garis digambar dua kali/bolak-balik; panjang jalur tanpa tumpukan dicatat di laporan. |
| INFO_JALUR_TERSAMBUNG_LEWAT_SAUDARA | INFO | jalur terputus yang <= snap_m dari jalur cluster saudara 1 PIC (pasangan yang ditoleransi 3.11). |

1 PIC (aturan 3.12 berlaku sama): JALUR_TANPA_TIANG dipotong di tiang cluster saudara yang dilewati jalurnya dan <= 3 m dari
garis; bagian terpanjang yang tersisa dinilai ulang (<= 50 m INFO_RENTANG_DITUMPU_TIANG_SAUDARA, 50-60 m INFO_RENTANG_REGULASI,
> 60 m tetap JALUR_TANPA_TIANG). Persilangan <= snap_m dari tiang saudara -> INFO_TITIK_JALUR_DI_TIANG_SAUDARA.
KMZ tanpa titik tiang atau tanpa garis jalur (alat berhenti) kini menghasilkan remarks **Reject** di rekap batch, bukan hanya
'GAGAL'.

Uji (data REVIEW STRAND Suka Karya, 13 cluster, dan 7 skenario sintetis dari RT 07 asli):
- Bentangan tanpa tumpuan > 60 m diperiksa ulang secara independen (geopandas, geometri ROADS tersnap, tumpuan = tiang
  sendiri/saudara <= 3 m): semua bentangan terdeteksi Seranta (RENTANG_* / JALUR_TANPA_TIANG); bagian lain di rentang yang
  sama kini disebut di keterangan (RT 16: 109,1 m dan 65,6 m).
- RT 18: ujung jalur 72 m garis lurus = 237 m kabel tanpa tiang sendiri; ditumpu 4 tiang RT 06/RT 10, terpanjang 53,6 m
  (WARN regulasi, bukan reject). RT 11: span NP6-22 ke tiang T6 KOTA RT 04 61,8 m dan ujung jalur 56,8 m tanpa tiang (kini
  masuk remarks). RT 03: 3 percabangan tanpa simpul (2 di tiang RT 11 = catatan, 1 berjarak 49 m dari tiang = reject).
- Garis bertumpuk: KOTA RT 04 71 m, RT 03 49/59/78 m (cabang digambar bolak-balik), RT 05 11 m, RT 09 50 m, RT 11 92 m,
  RT 16 59 m = sama dengan audit geometri independen.
- Sintetis: garis 150 m tanpa tiang, garis putus 85 m di antara dua tiang (tiang di celah jadi nganggur), ujung diperpanjang
  120 m, garis rangkap 212 m, cabang dari tengah bentang, KMZ tanpa tiang -> semua terdeteksi sesuai kode di atas; RT 07 asli
  tanpa temuan jalur.
- Saklar `route_integrity` false -> 13 cluster, 458 temuan identik 3.12.0; remarks identik pada 5.200 kombinasi temuan;
  dua kali jalan -> identik.

### Tambahan 3.13.0 (lanjutan): jaringan sampai ke FDT, tiang & jalur di luar BOUNDARY
| Kode | Tingkat | Aturan dan dasar |
|---|---|---|
| COLO_TITIK_MASUK_TIDAK_DI_JALUR | WARNING (std 7) | tiang terdekat ke FDT colo (titik masuk kabel) tidak dilewati jalur cluster: kabel dari FDT tidak tersambung ke jaringan (ITU-T G.984.1 ps. 1 & 3.6). |
| COLO_HP_TIDAK_TERJANGKAU_JALUR | WARNING (std 7) | HP yang tiang terdekatnya ada di bagian jalur yang tidak tersambung ke tiang titik masuk colo: serat dari FDT tidak sampai. Bagian yang tersambung lewat jalur cluster saudara 1 PIC dikecualikan. Hanya bila ada rekomendasi colo (Design Lite di folder referensi). |
| WARN_TIANG_LUAR_BOUNDARY | WARNING (std 2) | tiang NP > 10 m (bnd_tol, toleransi yang sama dengan HP: GPS ponsel + garis tangan) di luar BOUNDARY cluster: izin warga (BAKP) berlaku untuk wilayah cluster (Standar Review Strand). EP -> INFO_TIANG_EP_LUAR_BOUNDARY (tidak ada tiang baru). |
| WARN_JALUR_LUAR_BOUNDARY | WARNING (std 2) | bentangan jalur >= 10 m yang > 10 m di luar BOUNDARY: boleh bila feeder ke FDT/cluster lain (sebutkan di desain), bukan alasan reject. |
| INFO_TIANG_JALUR_DI_BOUNDARY_SAUDARA | INFO | tiang/jalur di atas yang berada di BOUNDARY cluster saudara 1 PIC (pasangan yang ditoleransi 3.11). |
Uji: KOTA RT 04 2 tiang (37,9 m dan 25,7 m) + 100 m jalur di luar boundary sendiri, semuanya di boundary RT 03 -> catatan
(sama dengan ukuran geopandas independen); RT 09 10 m -> catatan. Sintetis: jalur + tiang 55 m keluar boundary -> kedua
peringatan; FDT di dekat bagian utama jalur yang terputus -> 8 HP bagian lain tidak terjangkau; FDT di jaringan utuh -> tanpa
temuan. Belokan >= 30 derajat tanpa tiang tetap peringatan seperti sebelumnya (keputusan kebijakan pembuat; mengubahnya
menggeser hasil lama).


## Tambahan 3.14.0 — berkas dikenali dari isinya, remarks sederhana, jenis data otomatis (revisi pembuat 8 Nov 2026)
**Pengenalan berkas (kenali.py)** — nama dipakai lebih dulu bila jelas (hasil lama tidak bergeser); isi dipakai bila nama
tidak ada, salah ketik, atau lebih dari satu kandidat. Berkas dibaca sebagai DATA (zip + XML/teks, batas ukuran).
| Berkas | Ciri isi (= syarat pembacanya) | Nama yang juga dikenali |
|---|---|---|
| Daftar homepass (HPDB) | baris judul berisi LATITUDE & LONGITUDE dalam 20 baris pertama (syarat pembaca HPDB) | HPDB, HPBD, HDPB, HPDP, HP DB, HP DATABASE, HOMEPASS, HOMEPAS (jarak edit Damerau <= 1) |
| KMZ survei | titik di folder HP/HOMEPASS (+ garis jalur / folder tiang), atau tiang + jalur | — |
| Design Lite | folder FDT dengan data SPLITTERS | DESIGN LITE |
| Funnel | poligon tanpa titik/garis, folder funnel/RFS | FUNNEL |
| attributes | workbook dengan sheet FINDIM / OLT CLUSTER | attribut/atribut/FINDIM |
| TSSR | teks .docx memuat TSSR / Site Survey / Site Profile | TSSR, SITE PROFILE/SURVEY |
| BAKP | (sudah ada sejak 3.5) teks PDF Berita Acara/Kesepakatan/Perijinan | BAKP, BKAP, BAPK (jarak edit 1) |
Cadangan (OLD, LAMA, BACKUP, COPY, '(1)') dibuang bila masih ada kandidat lain. KMZ cluster lain yang tersalin ke folder
tidak dipilih bila kemiripan nama dengan HPDB jelas menunjuk KMZ lain (ID cluster sama = cocok; nomor RT/RW beda = bukan
pasangan; jumlah HP di nama diabaikan karena berubah setelah revisi).

**Satu folder berisi banyak cluster** (banyak KMZ survei, atau banyak HPDB + KMZ + dokumen): disalin ke
`_PER_BERKAS/<nama>/` dan diperiksa per cluster (cluster lain = saudara). Pasangan HPDB–KMZ–BAKP–TSSR dari kemiripan
nama; bila ragu (selisih skor < 0,15 atau skor < 0,5) tidak dipasangkan. Uji: folder '1 pic design' (13 KMZ Suka Karya +
1 KMZ 1 PIC Tomohon 7 lingkungan) dulu berhenti 'More than one KMZ'; kini 20 cluster diperiksa. Folder campuran 3 cluster
(HPDB+KMZ+BAKP+TSSR): 3 pasangan benar.

**Remarks sederhana (bawaan)** — masukan pengguna: kalimat pendek seperti "ada homepass duplikat dengan cluster X, ada
homepass dari tiang lebih 50 meter, ada tiang duplikat dengan cluster X, mohon dicek kembali keseluruhannya". Status dan
urutan SAMA dengan remarks rinci (alasan reject dulu); rincian (baris, jarak, nilai) tetap di REMARKS.txt, laporan, dan
kolom `remarks_rinci` REMARKS_BATCH.csv. Pilihan "Detailed" di Advanced = gaya lama.

**Jenis data dinilai otomatis** — tiap cluster: "1 PIC / berdampingan dengan ..." (satu jaringan: tiang sama / jalur
tersambung / KMZ memuat folder cluster lain; berdampingan: BAKP sama atau boundary <= 5 m dan dekat) atau "cluster
mandiri". Aturan reject sama untuk keduanya; toleransi 1 PIC (3.11-3.12) hanya berlaku bila terdeteksi 1 PIC.

**Diuji dan DITOLAK: nama wilayah induk sebagai bukti satu funnel.** Usulan: tanpa data funnel/dokumen, cluster
bertetangga dengan nama induk sama ('SUKA KARYA KOTA BARU RT 09/16', 'LINGKUNGAN 1..7-KAKASKASEN') dianggap satu wilayah.
Uji di QGIS pengguna dengan data funnel asli (08-11-2026): 13 RT Suka Karya memang satu funnel, tetapi 7 lingkungan
KAKASKASEN masing-masing funnel SENDIRI. Dengan aturan nama, LINGKUNGAN 7 lolos 'Approve dgn catatan' (tiang lintas funnel
ikut dihitung) padahal dengan data funnel hasilnya Reject. Nama tidak membedakan kedua kasus -> tidak dipakai. Tanpa data
funnel/BAKP/TSSR, boundary bertumpuk tetap tidak ditoleransi (aman) dan laporan menyebut funnel belum dicek; jalankan dengan
folder data referensi untuk keputusan 1 PIC yang benar.


## Standar 10 – persilangan jalan tol / rel / jalan besar / sungai (3.15.0)

Data: © OpenStreetMap contributors (ODbL, openstreetmap.org/copyright). Urutan sumber: (1) paket data jalan lokal di
folder referensi (*OSM*.gpkg/.geojson/.shp, atau ekstrak Geofabrik *.osm.pbf yang diubah sekali menjadi paket ringkas);
(2) cache 30 hari; (3) server Overpass publik, berurutan (tidak paralel), satu kueri kecil per wilayah. API penyuntingan
api.openstreetmap.org tidak dipakai (OSMF API Usage Policy: "not for read-only purposes or projects"). Kebijakan:
operations.osmfoundation.org/policies/api/, wiki.openstreetmap.org/wiki/Overpass_API,
dev.overpass-api.de/overpass-doc/en/preface/commons.html, osmfoundation.org/wiki/Licence/Attribution_Guidelines. Klasifikasi
OSM bukan status hukum jalan; temuan adalah indikasi untuk ditinjau. Kajian 10 Nov 2026, hanya sumber resmi
(peraturan.bpk.go.id, jdih.pu.go.id, perizinan.pu.go.id, bphn.go.id, portal.djka.kemenhub.go.id, sda.pu.go.id, ITU-T).

| Kode | Kondisi | Tingkat | Dasar |
|---|---|---|---|
| JALUR_MELINTAS_TOL | rentang memotong highway=motorway/motorway_link, toll=yes, atau tol sedang dibangun | ERROR | PP 23/2024 tentang Jalan Tol (mencabut PP 15/2005 jo. PP 17/2021); Permen PU 6/2025 (izin pemanfaatan rumija tol); Portal Perizinan PU: izin rumija tol oleh Dirjen Bina Marga atas rekomendasi teknis BPJT & BUJT, contoh "Crossing Utilitas (Pipa/Kabel)"; Permen PU 20/PRT/M/2010 Ps. 3 mengecualikan jalan tol |
| JALUR_MELINTAS_REL | memotong railway=rail/light_rail/narrow_gauge (bukan terowongan) | ERROR | PM Perhubungan 36/2011 Ps. 7 (di atas rel: >= 6,20 m dari kepala rel, >= 10 m dari as rel terluar), Ps. 8 (di bawah: >= 150 cm di bawah subgrade, mulai >= 10 m dari sisi terluar jalur), Ps. 11-12 (izin Dirjen + izin prinsip penyelenggara prasarana); PP 56/2009 Ps. 59, 82 |
| WARN_JALUR_MELINTAS_JALAN_BESAR | memotong trunk/primary, atau lanes >= 4, atau width >= 14 m | WARNING | PP 34/2006 Ps. 32 (jalan raya >= 2 lajur/arah @ 3,5 m), Ps. 35 (ruang bebas 5 m / 1,5 m), Ps. 40 (rumija jalan raya >= 25 m); Permen PU 20/PRT/M/2010 Ps. 4, 5, 12 |
| WARN_TIANG_DEKAT_JALAN_TOL | tiang NP baru < 15 m dari jalur tol | WARNING, alasan reject sejak 3.15.8 | PP 34/2006 Ps. 40 ayat 1 (rumija jalan bebas hambatan >= 30 m) |
| WARN_TIANG_DEKAT_REL | tiang NP baru < 10 m dari as rel | WARNING, alasan reject sejak 3.15.8 | PM 36/2011 Ps. 7 huruf b; PP 56/2009 Ps. 59 ayat 1, Ps. 82 |
| TIANG_BARU_DI_JALAN_BESAR | tiang NP baru <= setengah perkerasan + bahu 2 m + galat 1 m dari as jalan besar; ada tiang di perkerasan atau >= 2 tiang (3.15.51) | ERROR | Pd T-13-2004-B; Permen PU 20/PRT/M/2010 Ps. 12-13 |
| WARN_TIANG_DI_BAHU_JALAN_BESAR | hanya 1 tiang, di pita bahu (3.15.51) | WARNING | idem (galat garis as OSM 1-3 m) |
| HP_DROP_MENYEBERANG_JALAN_BESAR | semua tiang <= batas HP-tiang di seberang jalan besar/tol/rel aktif (3.15.51) | ERROR | Permen PU 20/PRT/M/2010 Ps. 12 ayat 6 |
| KABEL_RENDAH_DI_ATAS_JALAN_BESAR | perkiraan tinggi kabel di tengah bentang penyeberangan < 4,7 m (3.15.51) | ERROR | Permen PU 20/PRT/M/2010 Ps. 12 ayat 6; NESC 232-1 |
| INFO_JALUR_MELINTAS_JALAN_SEDANG | memotong secondary/tertiary (sudut >= 25°) | INFO | Permen PU 20/PRT/M/2010 Ps. 5, 12 ayat 6 |
| INFO_JALUR_MELINTAS_SUNGAI | memotong waterway=river/canal | INFO | Permen PUPR 28/PRT/M/2015 Ps. 22; Permen PUPR 3/2023 |
| WARN_JALUR_MELINTAS_REL_NONAKTIF | memotong railway=disused/abandoned/preserved/razed atau disused:/abandoned:/razed:railway, historic=railway, atau garis di file lokal *REL_NONAKTIF* / *ASET_KAI* (3.15.8: dilengkapi kueri Overpass khusus, cache 180 hari) | WARNING | PP 56/2009 Ps. 59 ayat 1 (bangunan di ruang milik jalur KA wajib izin pemilik prasarana); izin pemanfaatan aset KAI (Daop/Divre) |
| INFO_JALUR_MELINTAS_REL_LORI | rel nonaktif bernama/operator lori, Decauville, PG, PTPN, usage=industrial, atau gauge < 1000 mm | INFO | bukan jalur KA umum, bukan aset KAI; izin pemilik lahan PG/PTPN bila masih miliknya |

Pembanding internasional: NESC (IEEE C2) Tabel 232-1 (kabel komunikasi: 4,7 m di atas jalan, 7,2 m di atas rel);
ITU-T L.56/L.158 (kabel optik sepanjang rel). Desain di atas rel disarankan >= 7 m.
Batasan: kedalaman crossing tol & dasar sungai tidak diatur angka nasional (ditetapkan BUJT / BBWS); hasil "tidak ada
persilangan" bukan jaminan bila ruas baru belum terpetakan di OSM.

## Tambahan 3.15.17 - Funnel tim tumpang tindih (SUMURPECUNG RW 22, 2 Des 2026)
1. HP yang berada DI DALAM Funnel cluster sendiri dan juga lebih dari 0,5 m di dalam Funnel AKTIF cluster lain = WARN_HP_IRISAN_FUNNEL_LAIN (WARNING, bukan reject): dua Funnel di data referensi tim saling tumpang tindih (H00117 di persil 199 m2 yang digambar di Funnel RW 022 dan RW 009). Vendor tidak bisa memperbaiki data Funnel; risikonya rumah diajukan dua kali -> pastikan tidak ada di HPDB cluster lain itu dan minta tim Funnel merapikan irisannya. Saklar profil: irisan_funnel_warning.
2. Tetap reject: HP yang HANYA berada di Funnel cluster lain (tidak di Funnel sendiri, aturan ketat 3.15.11) dan HP di area RFS DONE.

## Tambahan 3.15.18 - Standar template HPDB & folder POLE KMZ (arahan pengguna "UPDATE SERANTA 2 DES 2026", keputusan REJECT)
Acuan: HPDB_202505IFT_.xlsx sheet HP MANAGEMENT. Isian lanjutan "Strict standard ..." (TEMPLATE_STD, bawaan aktif) untuk mematikan saat memeriksa data lama.
1. HPDB_HEADER_TIDAK_SESUAI (reject): judul kolom A-AP (42 kolom) harus sama persis dengan template - urutan, huruf besar/kecil, ejaan. Spasi di awal/akhir sel diabaikan (template sendiri menulis 'HOMEPASS_BUSINESS_SEGMENT '). Kolom setelah AP = WARN_HPDB_KOLOM_TAMBAHAN (warning). Per 3 Des 2026 seluruh 52 HPDB data uji/RESUBMIT memakai template lama 63 kolom (HOMEPASS_HOUSE_NUMBER, CUSTOMER_ACTIVATION_DATE, CUSTOMER_BILLING_CYCLE, NNI1_HOSTNAME di AP).
1b. HPDB_SHEET_TIDAK_SESUAI (reject, 3.15.28, arahan atasan pengguna 7 Des 2026): nama sheet data HP harus 'HP MANAGEMENT' atau 'HPDB'. Huruf besar/kecil dan spasi di awal/akhir/ganda diabaikan; ejaan lain ('ROW to COLUMN', 'Sheet1', 'HP_MANAGEMENT') = reject. Hanya untuk HPDB Excel (CSV tidak bersheet). Berlaku juga di HPDB Check & Fix (dulu INFO).
2. HPDB_ISIAN_WAJIB_SALAH (reject; sel merah template): C = 'IFORTE SOLUSI INFOTEK'; T = JALAN / GANG / LORONG (JL, GG salah); X terisi (nomor apa pun, '?-24' sah; kosong/'-' salah); AC-AG terisi; AH-AI koordinat terisi; AJ = HOME / NON-HOME ('NON HOME' tanpa tanda hubung salah). Baris dinilai bila >= 3 sel terisi.
2b. HPDB_ISI_DI_LUAR_TABEL (reject; tambahan 3.15.23, arahan pengguna 4 Des 2026, HPDB DUSUN DARUSSALAM): sel berisi pada baris di bawah judul di kolom yang tidak berjudul (kanan kolom terakhir atau kolom kosong di tengah) = catatan/coretan kerja yang tertinggal (contoh: label rumah dan 'ok' / 'Nooook' di kolom BM-BN). HPDB hanya boleh berisi tabel template. Berlaku di Survey QC dan Cek HPDB. Baris yang hanya berisi koordinat tanpa data HP lain (sisa tempelan kolom lat/long di bawah tabel, contoh JAYAMEKAR RW 02 baris 145-282) juga termasuk di sini dan TIDAK dihitung sebagai HP.
2c. HPDB_KOORDINAT_TERGESER (reject; 3.15.23, JAYAMEKAR RW 02): baris HPDB yang koordinatnya tepat (<= toleransi pasangan) di titik KMZ berlabel lain, sedangkan titik KMZ berlabel sama dengan baris itu berjarak > hp_shift_max (30 m). Penyebab umum: kolom koordinat ditempel bergeser/ganda, sehingga HPDB tampak 'koordinat sama' padahal KMZ (Google Earth) tidak punya duplikat. Pola tempel ganda dan baris koordinat sisa disebut di temuan. Sejak 3.15.27 (BITUNG MANEMBO NEMBO ATAS Ling. 02): bila kolom HOMEPASS_ADDRESS_BLOCK terisi, blok + nomor rumah (A + 18 = 'A-18', 'B-05' = B + 5) yang cocok dengan label titik KMZ dalam hp_shift_max adalah rumah yang sama, bukan koordinat tergeser walau ada titik survei '?-18' di tempat lain.
2d. HPDB_KOORDINAT_SALINAN_CLUSTER_LAIN (reject; 3.15.26, TEGAL JATIRAWA RW 02, 7 Des 2026): >= 60% HP (min. 5) berkoordinat sama persis (<= 0,5 m) dengan HP cluster saudara berkode lain, label pasangan <= 20% sama, dan >= 80% titik itu di luar BOUNDARY cluster ini (> 10 m) serta di dalam BOUNDARY cluster saudara = kolom koordinat HPDB disalin dari HPDB cluster lain (label diganti). Satu temuan untuk satu akar masalah: temuan per HP akibat koordinat salinan (di luar boundary, jauh dari tiang, di luar/di funnel lain, tanpa pasangan KMZ) tetap ditampilkan dengan keterangan akar masalahnya, tetapi tidak menjadi alasan reject terpisah; Funnel yang dipilih dari letak HP tidak dipakai sebagai pembanding RT/RW. Arah kebalikannya (cluster saudara yang menyalin) hanya dicatat di laporan cluster ini. Label sama = versi lain cluster yang sama (aturan lama, dilewati).
3. Kolom AC-AF dibandingkan FINDIM seperti sebelumnya (ADMIN_*); kolom AG kode pos yang beda FINDIM = HPDB_KODE_POS_BEDA_FINDIM (reject; dulu hanya info).
4. KMZ_FOLDER_POLE_TIDAK_SESUAI (reject): subfolder langsung di folder POLE hanya 'NP 6M', 'NP 7M', 'NP 9M', 'EP' (nama persis, boleh tidak lengkap). Nama lain (NP6, NP 7, 6M, T6, NEW POLE, EXT POLE, NP_6M), titik tiang langsung di POLE, atau KMZ tanpa folder POLE = reject. Isi di dalam subfolder baku tidak dinilai.

## Tambahan 3.15.19 - gang tanpa tiang tanpa data jalan & penataan tingkat temuan (3 Des 2026)
- KARAWANG PERUM GRIYA SINAR MAS (979 HP): jalur kabel hanya di jalan keliling, 83 tiang semua di mulut gang; semua HP <= 44 m ke tiang (lolos 50 m) tetapi drop 30-44 m berjajar di atas gang tanpa tiang dan satu tiang menanggung sampai 30 HP. Cek WARN_GANG_PERLU_TIANG 3.15.14 (berbasis OSM) hanya mencatat gang yang selesai dengan SATU tiang usulan, sehingga gang panjang (Griya, juga Pinokalan) terlewat.
- Pola dikenali dari geometri: HP > 30 m dari tiang terdekat (<= batas), > 20 m dari jalur kabel mana pun, berkelompok <= 30 m, minimal 8 HP dan >= 2 HP > 35 m -> WARN_GANG_PERLU_TIANG (catatan penting di remarks, bukan reject karena semua drop <= 50 m) dengan usulan titik tiang tengah gang sampai drop kelompok <= 30 m. Kalibrasi 26 cluster nyata: Griya Sinar Mas (13 usulan) dan satu kelompok 10 HP Girian Atas L04; uji Pinokalan L01/L06 kini juga mendapat catatan (status tetap Reject). Tidak bergantung data jalan OSM.
- Audit 26 cluster nyata: tiga peringatan muncul di sebagian besar cluster dan jarang mengubah keputusan reviewer -> menjadi catatan (INFO), tidak masuk remarks dan tidak membuat standar [CEK]: INFO_RENTANG_REGULASI (rentang 50-60 m, masih <= 60 m Handbook; 25/26 cluster), INFO_HP_AKSES_DALAM (HP > 40 m dari jalur survei; 18/26 cluster; kasus nyata sudah ditangkap WARN_HP_JAUH_LEWAT_JALUR, HP_DROP_LEWAT_JALAN_DEPAN dan cek gang), INFO_ADMIN_ID_CLUSTER_TIDAK_TERDAFTAR (12/26 cluster).
- HPDB Check & Fix (alat baru, arahan pengguna 3 Des 2026: header WAJIB sesuai Excel template HP MANAGEMENT). Simulasi
  7 cluster RESUBMIT 2: semua HPDB vendor masih format lama 63 kolom (judul baris 5, sheet 'ROW to COLUMN'), beda di
  X/AM/AN/AP + 21 kolom tambahan, AJ 'NON HOME' tanpa tanda hubung -> semua reject. Header tetap keputusan reject;
  jalan keluarnya: alat menyusun ulang HPDB ke template persis (judul baris 2, data baris 3, 42 kolom, kolom J
  'HOMEPASS_BUSINESS_SEGMENT ' berspasi seperti template) di folder _HPDB_SESUAI_TEMPLATE. Bukti: Dukuhwringin dengan
  HPDB hasil alat -> Survey QC 'Header HPDB kolom A-AP: sama persis dengan template', tanpa temuan isian wajib.
- Acuan TULISAN wilayah (AC-AG): kolom *_final_* FINDIM; bila kosong (ID baru: Girian, Griya), daftar wilayah resmi di
  template (sheet FINAL-PROVINCE/FINAL-CITY/FINAL-KECAMATAN/FINAL-KELURAHAN/KODE POS, sumber rumus VLOOKUP kode pos
  template). Kolom deskriptif FINDIM ('Kelurahan Girian Atas', 'Kabupaten Karawang') tidak pernah dipakai sebagai tulisan.
  Kode pos: Griya 41371 -> 41377, Sumedang 45363 -> 45360 (acuan template/FINDIM).
- Kolom M IOH_BUSINESS_AREA: rumus template = region menurut CITY (sheet Region/FINAL-CITY: KOTA BITUNG SPRO, KAB. TEGAL
  CJRO); vendor menulis kode kota (BIT, SLW). Diubah hanya bila daftar wilayah template menyebut region yang sama
  (KAB. SUMEDANG: rumus BRO vs daftar WJRO -> dibiarkan, catatan konfirmasi ke IOH).
- Tidak dikarang: nomor rumah (kolom X berisi label survei '?-1' atau nama toko = peringatan), kelurahan yang tidak ada
  di FINDIM, kota/provinsi yang beda nyata -> sel merah 'isi manual'.
- Keputusan pengguna 3 Des 2026 "utamanya harus identik dengan FINDIM": dengan standar template aktif, tulisan AC-AF
  yang wilayahnya cocok tetapi tidak identik dengan kolom final FINDIM = HPDB_WILAYAH_TULISAN_BEDA_FINDIM (3.15.19 reject; sejak 3.15.20 HPDB_WILAYAH_BEDA_FINDIM warning; mis.
  Panancangan 'SERANG' vs 'KOTA SERANG'). Kolom final kosong (ID baru: Gorontalo Dembe Jaya, Tomohon Matani, seluruh
  Bogor di FINDIM 9 Nov 2022) = INFO_HPDB_WILAYAH_FINDIM_FINAL_KOSONG, bukan reject; daftar wilayah template hanya
  pembanding. Alat HPDB Check & Fix: perbedaan dengan daftar template = peringatan/sel konfirmasi, tidak diubah otomatis.
- KOTA vs KABUPATEN dibedakan (city_kind): adm_norm membuang KOTA/KAB sehingga Kota Bogor = Kabupaten Bogor; FINDIM
  memuat 9 kelurahan bernama sama di keduanya (Tajur, Sukasari, Cibadak, Batu Tulis ...). Kini jenis kota yang tertulis
  harus sama dengan baris FINDIM (Pondok Rajeg Kec. Cibinong ditulis KOTA BOGOR -> BEDA_KOTA; dulu lolos), dan 'BOGOR'
  tanpa jenis untuk kelurahan yang ada di keduanya (kecamatan tidak membedakan) -> BEDA_KOTA dengan dua saran.
- Perbaikan bug: sebagian besar temuan ID "belum di OLT CLUSTER" itu salah baca. Baris baru di sheet FINDIM 'OLT CLUSTER IOH' sering hanya berisi Cluster ID + nama, tanpa kolom OLT, dan baris berkolom < 3 dilewati. Kini baris ini dibaca, dengan OLT "(OLT belum diisi di FINDIM)", dan cache FINDIM versi 4. Contoh: Girian Atas L01-L06, Slawi Kulon, Lampermai (cek HPDB 3 Des 2026), serta 23 cluster uji.

## Tambahan 3.15.29 - satu paket Survey QC & ringkasan reject 1 halaman (arahan pengguna 7 Des 2026)
- Cek HPDB tidak lagi alat terpisah: Survey QC sudah memuat semua cek HPDB (sheet, header, isian wajib, wilayah, kode pos,
  isi di luar tabel, pasangan HPDB-KMZ menurut lat-long). Bila ada temuan HPDB, Survey QC sekaligus menyusun HPDB perbaikan
  ke template persis di INPUT_<cluster>\HPDB_PERBAIKAN (mesin yang sama dengan HPDB Check & Fix; data asli tidak diubah).
- LAPORAN_QC.docx = 1 halaman untuk desainer awal: hanya alasan REJECT (status, remarks, tabel alasan). Tiap alasan berisi
  judul, rincian, maks. 2 bukti spesifik (ID temuan, baris HPDB/label, nilai vs aturan, koordinat), '+N lokasi lain',
  perbaikan, dan peta bukti untuk temuan berlokasi. Catatan/peringatan/info tidak masuk. Tanpa reject: satu kalimat.
- Sumber alasan = remarks.alasan_reject: hanya frasa remarks yang blocking (sama dengan keputusan REJECT), satu baris per
  akar masalah. Tidak ada aturan baru dan tidak ada temuan yang dinaikkan menjadi reject; ringkasan hanya menyajikan ulang.
- RINGKASAN_QC.html: bagian atas = ringkasan yang sama dengan Word; detail lengkap (peta, semua standar, semua temuan)
  dilipat di balik tombol untuk reviewer.
- 3.15.30 (arahan pengguna 7 Des 2026: 'copy koordinat dan lain-lain yang tadinya ada ... jangan hilang'): halaman 1
  Word tetap ringkasan reject, ditambah koordinat + tautan Google Maps per alasan berpeta; mulai halaman 2 lampiran
  lengkap seperti sebelum 3.15.29 (ringkasan per aturan, SEMUA temuan dengan lokasi lat/lon, tautan Maps, gambar peta,
  kolom catatan reviewer). HTML: tiap alasan diberi koordinat + tombol 'Salin koordinat', Satelit/Earth 3D dan tautan
  ke temuannya; detail lengkap (tombol Koordinat, Salin tautan, Salin gambar, Data sumber) TERBUKA bawaan. Peta temuan
  interaktif (Citra satelit / Peta jalan OSM / tanpa peta dasar) kembali langsung tampil (3.15.29 menaruhnya di luar
  layar); kepala laporan kembali memuat tombol saring tingkat, 'Jalur aturan' dan profil desain.
- Verifikasi data nyata (7 Des 2026): MANEMBO NEMBO ATAS L02 - rentang NP-63/NP-05 309 m dan NP-02/NP-03 125 m dicek ulang
  independen dari KMZ; label '?-47' dan '?-55' memang tertulis dua kali di HPDB (baris 40/41, 49/50). JATIRAWA RW 02 - Funnel
  ID 2292637189 = 'RW 003 JATIRAWA' dan 87 HP berjarak s/d 979 m dari tiang KMZ (koordinat HPDB tidak sesuai KMZ).
- BOUNDARY dikenali walau salah ketik / bernama lain (LHOKSEUMAWE DUSUN MERIAM, 7 Des 2026: folder 'Boundarry' ->
  dulu reject palsu 'KMZ tanpa poligon BOUNDARY'). (1) Pola nama menerima huruf dobel/hilang (Boundarry, Boundry, Boudary,
  Boundery, Boundaries, Boundary_1) dan tidak menangkap Border/Bonder/Boundless; diuji pada 5403 nama folder dari 622 KMZ/KML
  nyata: satu-satunya perubahan = 'Boundarry'. (2) Bila tetap tidak ada folder BOUNDARY, poligon dipilih MENURUT ISI: poligon
  bukan Funnel/RFS/area larangan/folder tiang-jalur yang memuat >= 60% (min. 3) titik homepass KMZ (tiang bila tanpa HP) dan
  jelas terbanyak (poligon kedua < separuhnya); satu-satunya poligon tanpa titik acuan juga diterima. Dicatat sebagai
  INFO_BOUNDARY_NAMA_FOLDER (bukan alasan reject) dengan nama folder, nama poligon dan isinya. Kasus regresi:
  meriam_boundarry, meriam_boundary_isi.
- HPDB perbaikan ditulis penulis XML murni Seranta (tanpa openpyxl): openpyxl.Workbook() membuat QGIS crash (access
  violation) setelah pipeline Survey QC penuh (uji MINAHASA). Hasil identik sel per sel dengan versi openpyxl pada 6 cluster.

## Tambahan 3.15.31 - koordinat HPDB keluar Funnel, titik KMZ di dalam (PEKALONGAN JERUKSARI RW 07, 7 Des 2026)
- Kasus: 8 'HP di luar funnel' 0,5-3,0 m (baris 25, 29, 39, 61, 105, 108, 133, 134). Dicek ulang independen (OGR, UTM 49S):
  jarak koordinat HPDB ke tepi Funnel 'RW 007 JERUKSARI' sama dengan Seranta, TETAPI titik KMZ rumah yang sama (no. rumah
  '?-19', '?-23', ... = nama titik KMZ) semuanya DI DALAM Funnel (1,8-4,9 m dari tepi). Yang keluar hanya koordinat HPDB,
  bergeser 4,8-6,4 m dari titik KMZ. Desainer yang membuka KMZ di Google Earth tidak menemukan HP di luar Funnel.
- Aturan: bila koordinat HPDB > toleransi tepi di luar Funnel sendiri DAN titik KMZ pasangannya (pasangan HPDB-KMZ standar 4,
  folder HP, bukan titik evidence) di dalam Funnel sendiri -> HP_LUAR_FUNNEL_HPDB (ERROR, standar 5, layer S5_HPDB_LUAR_FUNNEL)
  dengan garis HPDB->KMZ di peta. Tetap REJECT (koordinat HPDB adalah data yang diserahkan), tetapi perbaikannya 'samakan
  koordinat HPDB dengan titik KMZ', bukan 'keluarkan HP'. Temuan HP_BERGESER baris yang sama dilebur (satu akar masalah).
- HP tanpa pasangan KMZ, atau yang titik KMZ-nya juga di luar Funnel, tetap HP_LUAR_FUNNEL seperti sebelumnya.

## Tambahan 3.15.32 - ejaan kelurahan beda FINDIM diputuskan dengan data resmi Kemendagri (KAB. KARAWANG RW 001 KARANGPAWITAN, 8 Des 2026)
- Kasus: HPDB 187 baris 'KARANGPAWITAN / KARAWANG BARAT / KAB. KARAWANG' dilaporkan 'KOTA beda (KAB. CIAMIS), KECAMATAN beda
  (KAWALI)'. Penyebab: FINDIM menulis kelurahan ini 'Karawangpawitan' (KWG1-KAN01, Kec. Karawang Barat), sehingga nama persis
  'Karangpawitan' hanya ditemukan di Kab. Ciamis (CMS1-KAN02). Kemendagri 32.15.01.1010: Kelurahan Karangpawitan, Kec. Karawang
  Barat, Kab. Karawang - HPDB benar, FINDIM salah ketik.
- Aturan: bila nama kelurahan persis hanya ada di kota lain, tetapi di kota (dan kecamatan) yang ditulis HPDB ada kelurahan
  berejaan mirip (>= 0,8), statusnya BEDA_EJAAN_KELURAHAN (bukan beda kota/kecamatan), lalu diputuskan dengan Kemendagri
  (arahan pengguna: "meskipun FINDIM salah tetapi ada backup yang resmi dan valid"):
  - HPDB = Kemendagri -> wilayah OK terhadap data resmi; WARN_ADMIN_EJAAN_FINDIM_BEDA_RESMI (catatan, bukan reject: laporkan
    ejaan FINDIM). Acuan tulisan = kelurahan Kemendagri + kecamatan/kota/provinsi FINDIM.
  - FINDIM = Kemendagri -> ejaan HPDB salah: ADMIN_BEDA_EJAAN_KELURAHAN (reject, standar 3) dengan tulisan yang benar.
  - Kemendagri tidak memutuskan -> ADMIN_BEDA_EJAAN_KELURAHAN (reject, tulis sesuai FINDIM).
- Data Kemendagri (Kepmendagri 300.2.2-2138/2025, cahyadsn/wilayah, lisensi MIT; data publik, bukan data internal) ikut di
  plugin (assets/wilayah_kemendagri.json.gz). Berkas WILAYAH_KEMENDAGRI_*.sql di folder referensi tetap didahulukan bila ada.
- Sheet tiang (Pole) dibandingkan dengan wilayah sheet homepass yang akhirnya OK (FINDIM atau Kemendagri), dan daftar BAKP
  menyebut nama resmi Kemendagri beserta ejaan FINDIM.
- Kelurahan yang ada di kota yang sama tetapi kecamatan lain tetap BEDA_KECAMATAN; saran ejaan mirip di kecamatan yang ditulis
  HPDB kini ikut disebut (mis. MEKARJAYA Kec. Karawang Barat -> 'Mekarjati').

## Tambahan 3.15.33 - Word temuan reject 1 halaman & keluaran berbahasa umum (arahan pengguna 9 Des 2026)

Dasar: arahan pengguna - Word yang diunduh hanya bagian reject, 1 halaman, lebih detail, bahasa tidak kaku; untuk 1 PIC
desain (cluster yang tidak berdiri sendiri) semua bukti reject terangkum dalam 1 halaman; Word dan Excel bersifat umum
karena diteruskan ke pihak lain.

- Word per cluster (`<KODE>_LAPORAN_QC.docx`): 1 halaman, hanya alasan reject yang sama persis dengan keputusan remarks
  (tidak ada penilaian baru). Tiap alasan: apa yang salah, rincian, bukti (isi data / titik), koordinat + tautan Google
  Maps, peta kecil, dan cara membetulkan. Kepadatan huruf dan peta menyesuaikan (4 tingkat, terkecil 7 pt) agar tetap 1
  halaman; bila alasan terlalu banyak, sisanya tetap disebut satu per satu di baris "Juga harus dibetulkan".
- Rincian semua temuan (dulu lampiran mulai halaman 2) tidak dibuang: berkas terpisah `<KODE>_RINCIAN_TEMUAN.docx`
  (lokasi, Google Maps, gambar peta tiap temuan) dan tombol "Rincian semua temuan (Word)" di HTML.
- Grup 1 PIC desain: 1 halaman untuk seluruh grup. Masalah yang sama di beberapa cluster ditulis sekali, kolom bukti
  menyebut cluster yang kena dan buktinya masing-masing; tabel status per cluster menunjuk nomor poin yang harus
  dibetulkan. Batch: 1 halaman per grup 1 PIC dan 1 halaman per cluster berdiri sendiri yang reject. Status dan remarks
  tambahan yang diubah reviewer di HTML ikut diisi saat Word diunduh; salinan tanpa isian reviewer ditulis ke
  `<nama>_HASIL_REVIEW.docx` di samping HTML gabungan.
- Word dan Excel tanpa nama alat, versi, nama pembuat (properti dokumen), atau nama berkas kerja internal (HTML,
  QC_TEMUAN, QC_GAMBAR, Navigator). Nomor temuan F-xxxx tidak ditulis di Word 1 halaman (hanya berarti di laporan internal).

## Tambahan 3.15.33 - Jarak tiang ke tiang: reject > 60 m, Perwal 50 m hanya peringatan (arahan pengguna 9 Des 2026)

- Batas reject jarak tiang ke tiang (RENTANG_NP_NP / RENTANG_NP_EP) selalu > 60 m untuk semua daerah. Pilihan lama
  'Strict local regulation: span > 50 m ERROR' (profil REGULASI_KETAT) tidak lagi dipakai untuk deteksi: pilihan itu
  tertinggal di dialog QGIS dan membuat cluster Kota Serang (SUKAJAYA PONTANG RW 02) reject karena span 50-60 m.
- Rentang 50-60 m: WARN_RENTANG_REGULASI_DAERAH (peringatan, masuk remarks sebagai catatan, BUKAN alasan reject) hanya bila
  kolom CITY HPDB = kota yang Perwal-nya membatasi 50 m: Kota Yogyakarta (Perwal 13/2018), Kota Pekalongan (Perwal
  21/2024; KAB. PEKALONGAN tidak termasuk, 'PEKALONGAN' tanpa awalan hanya bila kecamatannya Pekalongan Barat/Timur/
  Utara/Selatan), Kota Tangerang Selatan (Perwal 47/2019). Daerah lain: tidak ditulis (dulu INFO_RENTANG_REGULASI di
  semua cluster).
- Pilihan kedua 'always warn 50-60 m' untuk kota lain yang punya aturan 50 m sendiri: tetap peringatan, tidak reject.
- Aturan lain tidak berubah: uji ketahanan 48 kasus dibandingkan dengan acuan beku (status, remarks, jumlah temuan per kode
  sama; hanya INFO_RENTANG_REGULASI yang hilang).

## Tambahan 3.15.34 - KMZ dengan awalan namespace tanpa deklarasi (9 Des 2026)

- KML berisi elemen sisa ekspor Google Earth Pro seperti '<ns2:link rel="app" ...>' tanpa 'xmlns:ns2' dulu gagal dibaca
  ('unbound prefix') dan cluster hilang dari laporan batch (BANCARKEMBAR RW 08). xml_toleran.py menambahkan deklarasi
  pengganti untuk awalan itu hanya bila parser gagal; isi survei terbaca sama. Tidak ada aturan QC yang berubah.
- HTML batch menyebut cluster yang gagal diproses beserta alasannya (baris 'Gagal diproses (cek ulang)').

## Tambahan 3.15.35 - Server Overpass maps.mail.ru dikeluarkan (9 Des 2026)

- Rantai sertifikat maps.mail.ru tidak dipercaya Windows di sebagian laptop; QGIS memunculkan dialog 'SSL Errors' di tengah QC.
  Data jalan OSM diambil dari overpass-api.de dan overpass.private.coffee (+ cache 30 hari). Tidak ada aturan QC yang berubah.

## Tambahan 3.15.36 - Arahan 'UPDATE SERANTA' (9 Des 2026)

- HPDB_HEADER_TIDAK_SESUAI (reject): judul kolom A-BK (63 kolom) sama persis dengan REFERENSI HEADER TERBARU. Kolom baru AP-BJ:
  NNI1_HOSTNAME, NNI2_HOSTNAME, OLT_RACK, OLT_ID, OLT_CODE, FDT_ID, FDT_CODE, FDT_LATITUDE, FDT_LONGITUDE, FAT_ID, FAT_CODE,
  FAT_LATITUDE, FAT_LONGITUDE, FAT_PORT_ID, OLT_FRAME, OLT_SLOT, OLT_PORT, OLT_LATITUDE, OLT_LONGITUDE, ONT_SERIAL_NUMBER,
  ONT_MAC_ADDRESS; DWELLING_TYPE pindah dari AP ke BK. HPDB template lama (berakhir di AP) = reject.
- Kolom AK-BK: judul wajib sama, isi bebas (kosong, '-', atau terisi) - tidak dicek. Isian wajib lain (C, T, X, AC-AG, AH/AI,
  AJ) tetap seperti sebelumnya.
- HP_DROP_LEWAT_JALAN_DEPAN / WARN_HP_DROP_LEWAT_JALAN_DEPAN dicabut (AKSES_DROP_AKTIF = False): tidak dicek lagi.
- Folder POLE KMZ tetap: subfolder bernama persis NP 6M / NP 7M / NP 9M / EP, urutan bebas, tidak harus lengkap.
- Alat Cek & Perbaiki HPDB menulis 63 kolom, judul baris 1, data mulai baris 2 (seperti REFERENSI HEADER TERBARU).

## Tambahan 3.15.47 - HP lewat jalur/akses > batas = REJECT (arahan pengguna 12 Des 2026, TOMOHON KAKASKASEN DUA)

- WARN_HP_JAUH_LEWAT_JALUR (peringatan) menjadi **HP_JAUH_LEWAT_JALUR (ERROR, alasan reject, standar 1)**. Ambang deteksi
  tidak berubah: garis lurus HP ke tiang <= 50 m, tetapi jarak tiang -> rumah lewat jalur survei (menyusuri jalur lalu masuk
  ke rumah, `akses.py`) > 55 m (batas 50 m + galat GPS ponsel 5 m, GPS.gov). Standar 1 ikut [CEK].
- 1 PIC (drop boleh dari tiang cluster saudara, arahan 4 Des 2026): jarak lewat jalur dinilai ulang pada jaringan gabungan
  (jalur cluster ini + jalur cluster saudara; tiang cluster ini + tiang saudara <= 5 m dari jalurnya). Tiang menyambung
  jalur yang berbeda (tiang bersama). Hasil <= 55 m -> INFO_HP_AKSES_LEWAT_TIANG_SAUDARA (catatan: desain drop dari tiang
  itu, catat sebagai tiang bersama); selebihnya tetap reject. Menggantikan catatan 'alternatif tiang saudara' 3.11.0.
- Cek gang tanpa tiang (WARN_GANG_PERLU_TIANG, jarak lewat ruang jalan OSM > 30 m) tidak berubah: tetap WARNING PENTING.

## Tambahan 3.15.48 - panjang drop realistis: tarikan terpendek yang tidak melintas rumah lain (kajian TOMOHON, 12 Des 2026)

- Ukuran 'lewat jalur' 3.15.47 adalah jalur SIKU (menyusuri kabel lalu tegak lurus masuk) = panjang maksimum. Di lapangan
  drop ditarik menyerong langsung dari tiang selama tidak melintas di atas rumah lain (H00071 Ling. 08: siku 56 m, lurus
  39,7 m di atas jalan). Garis lurus juga keliru bila memotong rumah lain.
- 3.15.48 (`drop_bebas.py`): penghalang = denah bangunan OpenStreetMap (way[building]) kecuali bangunan rumah itu sendiri
  (memuat titik HP atau <= 3 m darinya, galat GPS). Tarikan sah bila potongannya di dalam bangunan lain <= 1 m (sentuhan
  tepi/galat gambar). Drop = minimum dari garis lurus tiang -> rumah yang sah dan (susur jalur sampai titik r, tiap 1 m) +
  serong r -> rumah yang sah. Tidak ada tarikan sah -> ukuran siku.
- Hanya dinilai untuk HP yang garis lurusnya <= 50 m dan siku > 50 m. Batas **tegas 50 m** (arahan pengguna: kedua kondisi
  reject, tanpa toleransi) bila denah bangunan tersedia; denah tidak tersedia (offline/OSM kosong) -> aturan 3.15.47
  (siku > 55 m) dan laporan menulis 'denah bangunan tidak tersedia, cek manual'. 1 PIC: cara ukur sama pada jaringan gabungan.
- Temuan membawa garis drop (rumah -> titik belok -> tiang) untuk peta temuan.
- Sumber denah bangunan (berurutan, pemeriksaan tidak pernah menunggu lama): (1) paket offline lokal
  `osm_bangunan_paket_*.gpkg` di cache Seranta (< 1 s); (2) cache/server Overpass, paling lama 10 detik, terpisah dari
  pemutus sirkuit jalan/rel/gang; (3) bila gagal: aturan 3.15.47 + 'cek manual', wilayah (kotak 0,25 derajat) dicatat di
  antrean dan, bila ada .osm.pbf data jalan offline, diekstrak di latar belakang QGIS setelah jendela Survey QC ditutup
  (~4 menit untuk .pbf seluruh Indonesia). Uji 12 Des 2026: paket .pbf vs Overpass pada kotak yang sama 4.269 = 4.269
  bangunan, identik. maps.mail.ru tidak dipakai (dicabut 3.15.35: sertifikat tidak dipercaya Windows di sebagian laptop).
- Perbaikan jaringan: server Overpass yang menjawab HTTP 200 berisi "error" (mis. klien diblokir) dulu dianggap data kosong
  dan disimpan ke cache -> cek jalan/gang/bangunan berjalan tanpa data tanpa tanda. Kini dianggap ditolak, server cadangan
  dicoba, cache semacam itu diabaikan.

## Tambahan 3.15.49 - cek isian task Salesforce (arahan pengguna 14 Des 2026)
- Urutan: HPDB dibandingkan FINDIM dulu (tidak berubah), lalu isian task Salesforce 'APD FTTH Task Management'
  dibandingkan dengan data cluster. Tanpa login: Seranta tidak pernah membuka Salesforce dan tidak memakai password.
- Sumber data Salesforce = berkas yang disimpan pengguna, dikenali dari isinya (judul 'Cluster ID Temporary'), di folder
  referensi (2 tingkat), folder cluster, atau folder induk batch:
  - ekspor Report / List View (CSV atau XLSX; satu berkas untuk banyak task, cocok untuk 1 PIC multi-cluster);
  - salinan teks halaman task (Ctrl+A, Ctrl+C, simpan .txt).
  Task dipilih menurut Cluster ID Temporary = ID cluster; bila tidak ada, menurut Cluster Name + kelurahan (ID di
  Salesforce salah ketik -> dilaporkan). Beberapa berkas: yang terbaru menang.
- Kolom dan acuannya (semua beda = REJECT SALESFORCE_ISIAN_BEDA, standar 3):
  - Cluster ID Temporary dan Task Temporary Cluster -> ID cluster (nama berkas/folder HPDB);
  - Cluster Name -> CLUSTER_COMMERCIAL_NAME HPDB (nilai terbanyak; contoh Lhokseumawe 'HAGU SELATAN DUSUN MERIAM');
  - Kota, Kecamatan, Kelurahan -> tulisan FINDIM untuk wilayah HPDB (findim_tulisan; contoh LSM1-KWE01
    'KAMPUNG JAWA LHOKSEUMAWE', Kec. BANDA SAKTI, KOTA LHOKSEUMAWE); bila FINDIM tidak memutuskan -> tulisan HPDB;
  - Cluster ID LMS -> Plan_OLT Funnel milik cluster ini (contoh 'KOTA LHOKSEUMAWE POP 1').
  Huruf besar/kecil dan spasi ganda diabaikan; ejaan, tanda hubung, tanda baca dan nomor harus sama ('LINGKUNGAN 7'
  vs '07', 'TOMOHON POP 1' vs 'TOMOHON-POP 1' = beda). Acuan kosong -> kolom itu 'tidak dicek' (bukan reject).
- Berkas Salesforce ada tetapi task cluster ini tidak ada -> WARN_SALESFORCE_TASK_TIDAK_ADA (filter Report).
- Tanpa berkas Salesforce: laporan, status dan remarks sama persis dengan 3.15.48.
- Batch: REKAP_BATCH memuat bagian 'ISIAN SALESFORCE' dan CEK_SALESFORCE_<waktu>.csv (satu baris per kolom per
  cluster: isian Salesforce, seharusnya, acuan, hasil) untuk mengoreksi banyak task sekaligus.
- Jumlah Homepass (arahan pengguna 14 Des 2026): harus = jumlah HP di HPDB cluster itu (dan KMZ; HPDB vs KMZ tetap
  dinilai di standar 4). Beda = REJECT, kecuali TAKE OUT tercatat dan Salesforce = HPDB + jumlah take out ->
  WARN_SALESFORCE_HP_TAKE_OUT (bukan reject; perbarui Salesforce). Take out tercatat dari:
  - titik di folder bernama TAKE OUT / TAKEOUT pada KMZ cluster (bukan HP cluster: tidak dihitung, tidak dipasangkan
    ke HPDB); titik itu yang masih ada di HPDB (<= 1,5 m) = WARN_HP_TAKE_OUT_MASIH_DI_HPDB;
  - catatan 'take out N HP' di Remark PIC Design / Remark Revisi Salesforce.
- Parent TMP Cluster tidak dicek (arahan pengguna 14 Des 2026).

## Tambahan 3.15.50 - halaman dan screenshot task Salesforce (arahan pengguna 14 Des 2026)
- Sumber baru selain ekspor Report: tombol 'Tempel halaman Salesforce' (QGIS: Seranta Home; Simpul: Data library dan
  halaman Seranta; Seranta Web: bagian 'Salesforce task pages'). Yang ditempel: teks halaman task (Ctrl+A, Ctrl+C) atau
  screenshot (Win+Shift+S). Disimpan sebagai SF_<ID cluster>_<waktu>.txt/.png di folder SALESFORCE (QGIS: di folder
  referensi; Simpul: pustaka 'salesforce'; Web: penyimpanan browser). Tempelan baru untuk ID yang sama memindahkan yang
  lama ke .arsip (tidak dibaca, tidak dihapus).
- Screenshot juga boleh ditaruh langsung di folder referensi (2 tingkat), folder induk batch atau folder cluster (hanya
  yang langsung di folder itu; foto evidence di subfolder tidak dibaca). Foto kamera (EXIF), foto WhatsApp/kamera menurut
  nama dan gambar < 12 KB atau < 480x240 piksel dilewati. Gambar hanya dipakai bila memuat 'Cluster ID Temporary' (atau
  'Task Temporary Cluster') dan minimal dua isian lain.
- Hanya task yang Cluster ID Temporary-nya = ID cluster yang diperiksa yang dipakai: screenshot cluster lain di folder
  yang sama (cluster sebelumnya, cluster saudara) tidak mempengaruhi hasil.
- Pembaca screenshot (OCR) = Tesseract 5.5, data 'eng' tessdata_fast, OEM LSTM, PSM 11 (teks tersebar). Gambar
  disiapkan sama di semua platform: latar putih, diperbesar 2x piksel-ganda bila sisi terpanjang <= 2600 px. QGIS dan
  Simpul memakai komponen 'ocr' Simpul sebagai proses terpisah; Seranta Web memakai tesseract.js-core (WebAssembly) di
  browser. Uji 13 varian (1280-2000 px, PNG/JPEG/WEBP, potongan panel): isian identik di desktop dan Web. Hasil OCR
  disimpan per isi berkas (SHA-256), jadi tiap screenshot dibaca sekali.
- Isian diambil dari POSISI kata (label lalu nilai di kanannya), bukan dari tata letak atau angka keyakinan OCR. Label
  boleh salah satu huruf ('luster Name') bila hanya satu label yang sedekat itu. Titik dan koma pada nilai screenshot
  disamakan menjadi titik; titik/koma tunggal di akhir nilai >= 4 huruf dibuang.
- Penilaian (teks tempelan dan ekspor: tetap persis seperti 3.15.49). Isian dari SCREENSHOT yang berbeda HANYA karena
  huruf/angka mirip (O/Q/D-0, I/L-1, S-5, Z-2, B-8, G-6, RN-M, VV-W), tanda baca/spasi, atau tidak tertangkap OCR =
  WARN_SALESFORCE_OCR_RAGU (cek ulang, bukan reject). Beda lain = REJECT SALESFORCE_ISIAN_BEDA.
- Screenshot ada tetapi pembaca belum terpasang (plugin QGIS tanpa Simpul) -> WARN_SALESFORCE_TASK_TIDAK_ADA dengan
  alasan; tidak pernah diam-diam.
- 1 PIC: laporan memuat 'task Salesforce cluster saudara ada X dari Y; belum ada: ...' dan menandai isian yang sama
  dengan milik cluster saudara (jumlah HP, nama) sebagai 'kemungkinan TERTUKAR' (alasan reject tetap sama).

## Tambahan 3.15.49 - drop lewat jalur tanpa cek manual (kajian 14 Des 2026)

Kajian BANYUMAS PERUMNAS TELUK (19 temuan) dan CIANJUR MUKA RW 05 (11 temuan) 'HP > 50 m bila diukur lewat jalan':
server OpenStreetMap tidak terjangkau di laptop pemeriksa, jadi tanpa denah bangunan Seranta memakai jalur siku
(menyusuri SATU ruas jalur terdekat lalu tegak lurus) dan langsung reject bila > 55 m. Dengan denah bangunan: 11 dari 11 temuan keliru di CIANJUR dan 11 dari 19 di BANYUMAS (drop sebenarnya 15-48 m, mis. H00054 lurus 16 m terbaca
56 m); sisa 8 HP BANYUMAS memang tidak punya tarikan bebas rumah <= 50 m.
Perubahan:
- Diuji lalu TIDAK dipakai: menghitung jarak lewat jalur dari ruas lain (<= ruas terdekat + 10 m) menghapus 4 temuan
  TOMOHON yang sudah dipastikan reject, karena jalan masuk dari ruas itu belum terbukti bebas rumah lain. Tarikan dari
  ruas mana pun yang terbukti bebas bangunan sudah dinilai drop_bebas.ukur (akses.SLACK_M = 0).
- Denah bangunan hanya dipakai bila >= 50 % rumah HP cluster ada di/<= 3 m dari bangunan terpetakan
  (drop_bebas.CAKUP_MIN). Denah bolong membuat tarikan lurus tampak bebas padahal melintas rumah.
- Sumber denah UTAMA = Overture Maps (bangunan OSM + Microsoft + Google Open Buildings, konflasi tanpa poligon ganda,
  ODbL; bangunan_overture.py). Hanya ubin zoom 14 (+-2,4 km, +-0,7 MB, +-3 detik) di sekitar cluster diambil dari
  berkas PMTiles Overture (HTTP Range, CORS terbuka) lalu disimpan di cache; rilis terbaru diutamakan, tanpa internet
  ubin rilis lama yang tersimpan tetap dipakai. Pembaca PMTiles + ubin vektor ditulis dalam Python murni -> plugin QGIS,
  Simpul dan Seranta Web memakai data dan aturan IDENTIK (uji 14 Des 2026: BANYUMAS 12 HP > batas di desktop dan di
  browser). Cadangan bila Overture tidak terjangkau: paket OSM lokal -> server Overpass.
  Alasan bukan OSM saja: OSM tidak tersedia di browser (Overpass sering menolak) sehingga hasil Web dan QGIS bisa
  berbeda (BANYUMAS 12 vs 8), dan Overture lebih lengkap (BANYUMAS 90 % vs 79 % rumah HP terpetakan, CIANJUR 97 % vs
  95 %). 4 HP tambahan BANYUMAS (H00264, H00302-H00304) terhalang bangunan Microsoft/Google (keyakinan 0,67-0,76) di
  celah OSM; bangunan ML yang sama mengisi rumah HP yang tidak terpetakan di OSM. TOMOHON: 4 reject terkonfirmasi tetap.
  Diuji lalu tidak dipakai: petak satelit Microsoft langsung (100-200 MB per wilayah, perlu GDAL, server tidak
  mengizinkan browser) -> hanya QGIS yang bisa; bangunannya sudah termasuk di Overture.
- Tetap tanpa denah yang lengkap (tanpa internet dan belum ada paket) -> WARN_HP_JAUH_LEWAT_JALUR (peringatan, bukan
  alasan reject), karena jalur siku hanya perkiraan kasar.
- Diuji: proksi 'titik HP lain = rumah' tanpa denah hanya cocok 68-81 % dengan denah nyata -> tidak dipakai.

## Tambahan 3.15.49 - run awal cepat tanpa mengurangi akurasi (arahan pengguna 14 Des 2026)

- Cache tile Funnel / Design Lite / kabel Design Lite / feeder versi terbaru dibangun di LATAR BELAKANG (QgsTask, tanpa
  jendela) 10 detik setelah QGIS terbuka, 6 detik setelah aplikasi Seranta terbuka, dan setelah folder referensi
  dipilih (siapkan_cache_referensi). Survey QC pertama tidak lagi menunggu pembacaan Funnel EXISTING 81 MB (+-30 detik);
  bila cache belum selesai, Run membangunnya sendiri seperti dulu.
- Pembaca koordinat KML jalur cepat (_ring_xy): isi cache identik dengan versi lama (110/110 berkas cache sama byte
  per byte; uji Funnel EXISTING/NEW CITY + Design Lite 18-11-2026).
- Ubin Overture yang ditaruh di folder referensi bersama (overture_bangunan\<rilis>\14_x_y.json.gz, disalin dari
  cache) dipakai langsung -> laptop tanpa internet tetap mendapat denah yang sama.
- Denah bangunan dibaca hanya bila ada HP yang lewat jalur > 50 m (sekali per cluster); dari paket lokal < 1 detik.
- Diuji, tidak dipakai: paket bangunan OSM seluruh Indonesia sekali jalan = 18,6 menit, 44 juta bangunan, 9,5 GB
  (terlalu besar); paket per wilayah 0,25 derajat (+-60 MB) tetap dipakai.
- Kemampuan sama di ketiga platform: Seranta Web juga mengambil denah Overture (disimpan di penyimpanan browser).

## Tambahan 3.15.49 - akurasi SAMA di QGIS, Simpul dan Seranta Web (arahan pengguna 14 Des 2026)

Sumber data yang dulu bergantung pada server Overpass (sering menolak, dan diblokir dari browser) diganti sumber yang
bisa dibaca identik oleh ketiga platform (Python murni, tanpa GDAL):
- JALAN LOKAL (gang/akses rumah, gang perlu tiang): sumber utama jalan Overture Maps (tema transportation, turunan
  OpenStreetMap), modul overture.py. Ubin z14 dipotong tepat di batas ubin dan ujung ruas di batas disambung lagi, agar
  jalan tidak ganda dan jaringan tetap tersambung. Uji 14 Des 2026 terhadap ekstrak OSM 27-11-2026: panjang jalan
  BANYUMAS 73,0 vs 73,1 km, CIANJUR 95,3 vs 96,2 km; selisih jarak akses per HP <= 0,3 m (ketelitian ubin +-0,6 m).
  Ruas pendek OSM tetap ada (digabung ke segmen tetangga; contoh way 1209258761 Kakaskasen). Cadangan: paket .osm.pbf
  lokal -> server Overpass.
- REL KA NONAKTIF: data seluruh Indonesia dibundel di mesin (assets/rel_nonaktif_osm.json.gz, 2.749 ruas, 0,5 MB, ODbL,
  disaring dengan classify() yang sama), dibuat dari ekstrak OSM Geofabrik dan diperbarui tiap rilis. Overture tidak
  memuat rel nonaktif. Uji: Jawa 2.214 ruas / 3.922 km vs unduhan Overpass pulau 2.231 / 3.934 km; Sulawesi 9 = 9;
  selisih Sumatra = ruas Malaysia/Singapura di kotak pulau. File aset KAI lokal tetap ditambahkan bila ada.
- PERBAIKAN BUG: sejak aturan 'drop lewat jalan depan' dicabut (3.15.36, AKSES_DROP_AKTIF = False) kode masih
  MENGHAPUS temuan HP_JAUH_LEWAT_JALUR dan INFO_HP_AKSES_DALAM untuk HP yang akses jalannya > 55 m tanpa pengganti.
  Akibatnya reject 'lewat jalur' yang sah hilang dan hasil bergantung pada data jalan lokal. Kini penghapusan hanya bila
  aturan itu aktif. Dampak suite 48 kasus: status cluster tidak berubah; temuan yang dulu tersembunyi muncul (TOMOHON
  KAKASKASEN 1 ?-39 59,5 m, KAKASKASEN 2 ?-57 61,6 m, GORONTALO DEMBE JAYA RW 01 +1 HP; INFO akses dalam/tiang saudara).

## Tambahan 3.15.51 - jalur & tiang menyusuri jalan besar, drop menyeberang jalan raya (kasus TOMOHON KAKASKASEN DUA Lingk. 02 & 08, 15 Des 2026)

Temuan pemeriksa (gambar TEMUAN): jalur dan tiang baru dibangun di sepanjang Jalan Raya Tomohon (jalan nasional/arteri),
rumah di seberang jalan raya dilayani drop dari tiang di sisi lain ('aman untuk dropcore'). Kajian: layak reject.

| Kode | Kondisi | Tingkat |
|---|---|---|
| TIANG_BARU_DI_JALAN_BESAR | tiang NP baru berjarak <= setengah lebar perkerasan + bahu 2 m + galat peta 1 m dari garis as jalan besar; ada tiang di dalam perkerasan, >= 2 tiang di bahu, atau jalur menyusuri pita badan/bahu (sejajar as) >= 30 m | ERROR (reject) |
| WARN_TIANG_DI_BAHU_JALAN_BESAR | hanya satu tiang di pita bahu dan jalur tidak menyusuri jalan (bisa galat garis as OSM) | WARNING (cek citra) |
| HP_DROP_MENYEBERANG_JALAN_BESAR | semua tiang (cluster ini + saudara 1 PIC) dalam batas HP-tiang berada di seberang jalan besar / tol / rel aktif | ERROR (reject) |
| KABEL_RENDAH_DI_ATAS_JALAN_BESAR | perkiraan tinggi kabel di tengah bentang penyeberangan jalan besar < 4,7 m | ERROR (reject) |

Dasar: Pd T-13-2004-B (utilitas di atas tanah di luar badan jalan, > 0,5 m dari tepi perkerasan); Permen PU 20/PRT/M/2010
Pasal 12-13 (tiang >= 1 m dari tepi bahu/trotoar, di sisi terluar rumija, izin penyelenggara jalan; ruang bebas kabel udara
>= 5 m, Pasal 12 ayat 6); PP 34/2006 Pasal 32 (lajur 3,5 m). Kabel drop ringan dan melendut, tidak dirancang menyeberangi
jalan raya; penyeberangan hanya lewat rentang distribusi antar tiang. Tidak ditemukan dokumen publik yang mengatur drop
menyeberang jalan; aturan ini mengikuti praktik umum dan ruang bebas jalan.

Lebar perkerasan dari tag OSM width, atau lanes x 3,5 m, atau 2 lajur (7 m) bila tidak tercatat. Tiang ujung rentang yang
memang menyeberang jalan besar dikecualikan (persilangan dinilai sendiri). HP yang titiknya di badan jalan tidak dinilai;
HP tanpa tiang dalam batas dinilai cek HP jauh. Saklar profil: tiang_di_jalan_besar, drop_menyeberang_jalan_besar.
Tiang dekat tol/rel aktif (sejak 3.15.8 alasan reject) kini juga tertulis ERROR di ringkasan standar 10; tiang dekat rel
NONAKTIF tetap peringatan (koridor rel nonaktif sering sudah menjadi jalan, persilangannya sudah reject).

Kalibrasi (42 KMZ unik di laptop pembuat dengan data jalan): 24 dekat jalan besar; tiang di perkerasan di 5 cluster, di
pita bahu 0-3 m di 9 cluster; drop menyeberang di 6 cluster. Regresi 12 cluster dekat jalan besar 3.15.50 vs 3.15.51: status
tidak berubah (semua sudah reject karena alasan lain); alasan baru muncul di 5 cluster (Tataaran Patar 01 & 02, Tuutu 02,
Matani Satu 01 & 02). Tomohon Lingk. 08: 8 tiang di badan/bahu Jalan Raya Tomohon + 6 HP drop menyeberang; Lingk. 02:
1 HP drop menyeberang + NP7 di bahu dengan jalur menyusuri Jalan Raya Tomohon +-100 m (reject; Lingk. 08: +-457 m).
HP ?-1 s/d ?-6 Lingk. 02 tidak ditandai: terjangkau NP-14/NP-15 cluster saudara 575 di sisi yang sama (12-47 m). Suite uji ketahanan 48 kasus: satu-satunya perubahan status adalah
TOMOHON MATANI SATU Lingk. 01 (Approve -> Reject: NP-07/08/09 di tepi badan Jalan Raya Tondano-Tomohon, 32 rumah di sisi
utara hanya terjangkau drop menyeberang); diperiksa pada citra Esri World Imagery: garis as OSM tepat di badan jalan, pola
sama dengan kasus Tomohon yang di-reject pemeriksa. Kasus lain hanya bertambah alasan (semua sudah reject).

Batasan: status jalan nasional/provinsi tidak tersedia di OSM (yang dipakai kelas trunk/primary); lebar jalan sering tidak
bertag sehingga dipakai 7 m; posisi garis as OSM bisa bergeser 1-3 m.

## Tambahan 3.15.52 - arahan tim: tiang di badan/bahu jalan besar dan label HP sama berjauhan bukan reject (15 Des 2026)

Informasi tim atas dua temuan contoh ('tidak usah reject'):
1. 'Ada tiang baru di badan/bahu jalan besar' (contoh: 13 tiang di Jalan Mayjend. Sutoyo / Kapten Sudibyo) -> kode
   WARN_TIANG_DI_JALAN_BESAR, WARNING PENTING (IMPORTANT_WARN): status cluster tidak berubah, tetapi selalu disebut di
   remarks ('Catatan penting: ...') dan di laporan dengan tikor, jarak ke as dan dasar aturan, agar izin penyelenggara
   jalan dipastikan. Kode TIANG_BARU_DI_JALAN_BESAR dan WARN_TIANG_DI_BAHU_JALAN_BESAR (3.15.51) tidak dipakai lagi.
2. 'Ada homepass duplikat (label sama)' nomor rumah '118' berjarak 28,8 m -> nomor rumah BIASA (angka) yang sama dan
   hanya cocok lewat perluasan 'jalan yang sama' (> 15 m s.d. 30 m) = WARN_HP_LABEL_SAMA (cek citra), karena nomor rumah
   dipakai ulang di RT/deret lain. TIDAK berubah: label survei ('?-71', '?327', nama usaha) sama <= 25 m tetap reject (pola
   temuan tim QC review Jambi), nomor rumah sama <= 15 m tetap reject, label umum ('RUKO 1') <= 5 m tetap reject.
Uji keakuratan perubahan: UJI_KETAHANAN/uji_beda_versi.py (3.15.51 vs 3.15.52 pada seluruh korpus uji + Tomohon).
Tetap alasan reject: HP_DROP_MENYEBERANG_JALAN_BESAR, KABEL_RENDAH_DI_ATAS_JALAN_BESAR, HP_DUPLIKAT_KOORDINAT,
HP_DUPLIKAT_ID, jalur memotong tol/rel, tiang dekat tol/rel aktif.

## Tambahan 3.15.53 - arahan tim: label sama dengan koordinat berbeda bukan reject (16 Des 2026)

Contoh: Pekalongan Curug RW 03, label survei '?-15' (17,3 m) dan '?-101' (23,5 m), koordinat berbeda. Arahan tim: 'bukan
koordinat sama -> tidak usah reject'. HP_DUPLIKAT_LABEL di dalam cluster menjadi WARN_HP_DUPLIKAT_LABEL, WARNING PENTING
(IMPORTANT_WARN): status tidak berubah karena temuan ini, tetapi selalu disebut di remarks ('Catatan penting') dan laporan
dengan baris HPDB, label, jarak dan tikor. Batas jarak deteksi tidak berubah. Tetap reject: HP_DUPLIKAT_KOORDINAT (titik
berimpit <= 0,5 m) dan HP_DUPLIKAT_ID.

Tambahan 3.15.53 kedua - bekas rel yang sudah dibongkar (arahan tim 16 Des 2026)
Contoh: Tegal Pekauman RW 05, EP-08 - EP-10 memotong OSM way 1566691741 railway=abandoned; citra Esri: tidak ada rel
(bekas jalur di tepi jalan raya sudah tertutup bangunan/bahu jalan), data obstacle tim kosong dalam 400 m. Arahan tim:
'kalau sebenarnya nonaktif tapi berbentuk rel tetap reject'. Maka:
- rel masih terpasang: railway=disused/preserved, disused:railway, file aset KAI lokal -> WARN_JALUR_MELINTAS_REL_NONAKTIF,
  tetap alasan reject (BLOCKING_WARN, tidak berubah);
- rel sudah dibongkar: railway=abandoned/razed, abandoned:railway, razed:railway, historic=railway (kunci railway utama
  menang) -> WARN_JALUR_MELINTAS_BEKAS_REL, peringatan cek citra/lapangan (bukan reject);
- obstacle tim tetap reject; persilangan obstacle tim tidak lagi digabung dengan persilangan bekas rel OSM.
Dasar: wiki OSM Key:abandoned:railway / railway=abandoned (rel dan bantalan sudah diangkat) dan railway=disused (rel masih
ada, tidak dipakai). Tiang dekat rel nonaktif tidak berubah.

Tambahan 3.15.53 ketiga - obstacle tim harus nyata (arahan tim 16 Des 2026: 'setiap obstacle baik dari data tim atau
OSM kondisinya harus real ada')
Data obstacle tim (Obstacle (Rel KAI, Toll, dll).kmz, 23-11-2026) tidak mencatat kondisi fisik, maka persilangan jenis yang
bisa berubah dibuktikan dengan OSM di titik yang sama (<= 30 m, qc obstacle_bukti_osm_m):
- rel nonaktif tim: OSM rel aktif atau rel nonaktif yang relnya masih terpasang -> JALUR_MELINTAS_OBSTACLE (reject);
  OSM hanya bekas rel yang sudah dibongkar -> WARN_OBSTACLE_REL_DIBONGKAR (peringatan); OSM tidak punya data -> reject
  (data tim dianggap benar sampai ada bukti sebaliknya).
- rencana tol tim: OSM tol beroperasi/sedang dibangun -> reject; belum ada -> WARN_OBSTACLE_RENCANA_TOL (peringatan penting).
- tol beroperasi, rel aktif, hutan lindung, kawasan industri, kawasan militer, jalan rencana penurunan kabel: tidak berubah
  (reject). Kawasan = batas wilayah legal; penurunan kabel = kebijakan pemerintah setempat.
Sebaran pada data tim (titik tengah tiap garis): rel nonaktif 217 = 66 bekas rel dibongkar (peringatan), 16 OSM rel aktif,
53 rel masih terpasang, 82 tanpa data OSM (ketiganya tetap reject); rencana tol 9 = semuanya sudah ada/dibangun di OSM
(tetap reject). Citra Esri: contoh Kudus -6.815048, 110.830231 (bekas rel kini jalan permukiman, tanpa rel) dan contoh
-7.24986, 110.540359 (koridor rel utuh) sesuai penilaian OSM.

Tambahan 3.15.54 - nama file HPDB wajib memuat Cluster ID (arahan tim 16 Des 2026)
- Contoh benar: HPDB_2292634153_SLAWI WETAN RW 01_225HP.xlsx, HPDB_BANDA ACEH_2356732335_LAMPULO ... .xlsx (ID 9-12 digit).
- HPDB_NAMA_FILE_TANPA_ID (ERROR, reject): nama file HPDB tidak memuat Cluster ID.
- HPDB_NAMA_FILE_ID_BEDA (ERROR, reject): Cluster ID di nama file HPDB bukan ID cluster yang dicek.
- ID cluster yang dicek (cluster_id_acuan) TIDAK diambil dari nama HPDB: nama folder cluster; bila folder tanpa ID, nama
  file KMZ + nama dokumen di KMZ + isi TSSR (harus sepakat satu ID); folder induk hanya bila sumber itu tanpa ID sama
  sekali (folder induk bisa berisi beberapa cluster). Tanpa acuan, hanya cek 'tanpa ID' yang berlaku.
- Bila HPDB_NAMA_FILE_ID_BEDA, ID BAKP dicocokkan ke ID cluster yang dicek (dulu BAKP yang benar ikut dituduh ID beda).

Tambahan 3.15.55 - kepala REMARKS/LAPORAN memakai ID cluster yang dicek
- Bila HPDB_NAMA_FILE_ID_BEDA, baris 'ID' di REMARKS.txt dan 'Cluster : ... ID' di LAPORAN_INPUT menulis ID cluster yang
  sebenarnya dicek (cluster_id_acuan), bukan ID dari nama HPDB yang salah. Temuan dan keputusan tidak berubah.
- Perbaikan ukuran drop (kajian TEGAL PECABEAN RW 03, 16 Des 2026): tiang yang berdiri di tengah garis jalur (<= 3 m,
  bukan titik sudut; sama dengan pemecahan rentang tiang ke tiang) kini juga simpul graf akses (akses.py / drop_bebas.py).
  Dulu ruas jalur tidak dipecah di tiang itu, jadi drop dan jarak lewat jalur diukur dari tiang di ujung ruas: H00060
  tertulis 90.8 m dari NP-03 padahal 52 m dari NP-02 (tetap reject, > 50 m); H00061-H00063 tertulis 68-91 m padahal
  <= 50 m. Batas 50 m dan cara ukur lain tidak berubah.

## Tambahan 3.15.56 - wilayah yang tidak boleh dilewati kabel (arahan tim 16 Des 2026)

Arahan tim: "Ada info dari tim untuk KAI Passive. Kadang bentuknya ada rel kadang udah jadi jalan atau rumah orang,
tapi tetep pemiliknya KAI ... ketika kabel melintang di wilayah ini berarti reject", dan "bukan hanya KAI, tapi
wilayah-wilayah yang tidak boleh dilewati juga harus masuk".

1. **Jalur KA nonaktif (KAI passive) = alasan reject bila lahannya masih milik penyelenggara perkeretaapian**
   (KAI, KCIC/Whoosh, LRT, MRT, KRL, Railink, DJKA ...), apa pun kondisi fisiknya: relnya masih ada, sudah dibongkar,
   menjadi jalan, atau ditempati rumah (grondkaart KAI; ruang milik jalur KA, PP 56/2009 Pasal 59 ayat 1). Arahan
   lanjutan tim: "pastikan ini masih properti KAI ... Whoosh atau LRT dan sebagainya". Bukti kepemilikan:
   - data obstacle tim (folder Rel Non Aktif Jawa/Sumatera + Wikimapia) = daftar KAI passive -> JALUR_MELINTAS_OBSTACLE;
   - file aset KAI di folder referensi (*REL_NONAKTIF* / *ASET_KAI*);
   - OpenStreetMap: operator/owner penyelenggara KA, usage=main/branch/freight/spur/tourism (jalur KA umum), atau rel
     masih terpasang (railway=disused/preserved) -> WARN_JALUR_MELINTAS_REL_NONAKTIF (penghalang persetujuan).
   Tanpa bukti (bekas rel tanpa operator/usage di OSM), trem kota lama, atau pemilik lain (mis. PLTU, pengembang) =
   WARN_JALUR_MELINTAS_BEKAS_REL (peringatan: pastikan status lahan). Obstacle tim yang di titik sama menurut OSM jelas
   bukan milik KA (lori, trem, operator lain) = WARN_OBSTACLE_REL_DIBONGKAR (peringatan). Rel lori pabrik
   gula/perkebunan tetap catatan. Bila garis OSM sama dengan garis file aset KAI, bukti milik KAI dipakai. Uji: bekas
   rel Tegal (OSM abandoned, tanpa operator) = peringatan; dengan file aset KAI berisi garis yang sama = REJECT.
2. **Jalur kabel lewat area tanpa izin = alasan reject.** Poligon di folder BOUNDARY yang ditandai vendor tanpa izin
   (bukan 'NO SPACE' / lahan kosong): HP dan tiang di dalamnya sudah reject sejak 3.9.5; kini jalur kabel yang melewatinya
   >= 5 m (WARN_JALUR_LEWAT_AREA_TANPA_IZIN) juga penghalang persetujuan.
3. **Enklave kawasan hutan lindung dibaca.** Poligon Kawasan Hutan Lindung di data obstacle tim memuat 361 lubang
   (innerBoundaryIs: permukiman/lahan di dalam kawasan yang bukan hutan lindung). Dulu hanya garis luar yang dibaca,
   sehingga jalur di enklave dianggap masuk kawasan (reject keliru). Indeks obstacle versi 3 menyimpan lubangnya; indeks
   dibangun ulang sekali.

4. **Kawasan terlarang = alasan reject** (arahan tim: "semua kawasan terlarang yang secara teori tidak boleh
   dilintasi kabel atau ada tiang di situ atau justru ada HP nyasar"). Jalur yang masuk/memotong kawasan
   (JALUR_MELINTAS_KAWASAN_TERLARANG), tiang BARU di dalamnya (TIANG_DI_KAWASAN_TERLARANG) dan HP di dalamnya
   (HP_DI_KAWASAN_TERLARANG) = ERROR. Sumber: poligon OpenStreetMap yang dibundel (assets/kawasan_terlarang_osm.json.gz,
   ekstrak 27-11-2026, 4.946 poligon: istana kepresidenan 17, parlemen 3, militer 1.667, markas kepolisian 347, lapas/rutan
   223, kedutaan 98, bandara 592, pembangkit 338, gardu induk 94, migas 203, lahan perkeretaapian 309, konservasi 1.055)
   dan poligon kawasan obstacle tim (hutan lindung, industri, militer; untuk tiang & HP - jalurnya sudah
   JALUR_MELINTAS_OBSTACLE). Enklave (lubang poligon) bukan kawasan. TIDAK termasuk (bukan kawasan terlarang menurut hukum
   atau data OSM-nya banyak salah tag): kantor pemerintahan biasa (19.087 poligon, ada bank/kelurahan), pos polisi kecil,
   gardu distribusi, keraton, perumahan dinas, sekolah/tempat ibadah/pasar yang salah bertag militer.

Tidak berubah: jalan tol, rel aktif, kawasan industri, kawasan militer, jalan rencana penurunan kabel = reject; rencana
tol yang belum dibangun menurut OSM = peringatan penting (3.15.53).

## Tambahan 3.15.58 - cluster di luar semua Funnel & gang tanpa tiang = REJECT (18 Des 2026)
- GORONTALO DULOMO UTARA RW 02 (2170538558, 257 HP): ID cluster tidak ada di file Funnel 17-12-2026 dan tidak ada HP di
  dalam poligon Funnel mana pun (Funnel terdekat DULOMO SELATAN-RW 002 +-556 m). Sebelumnya Seranta hanya menandai standar 5
  [CEK] tanpa temuan (temuan HP_LUAR_FUNNEL dihitung terhadap Funnel milik cluster, yang di sini tidak ada), sehingga
  remarks bisa Approve. Kini: CLUSTER_LUAR_FUNNEL = REJECT, satu temuan untuk semua HP yang di luar SEMUA poligon Funnel
  (lebih dari toleransi tepi), dengan garis sebaran HP di peta. Syarat: file Funnel mencakup lokasi (ada poligon <= 1 km);
  bila file Funnel tidak mencakup kota itu, tetap 'tambahkan Funnel kota ini' (tidak bisa dinilai). Standar 6 menulis
  'TIDAK ADA Boundary Funnel untuk cluster ini' (dulu 'data referensi tidak tersedia').
- LHOKSEUMAWE KAMPUNG JAWA DUSUN GEUCHIK NOERIMAN (2357037954, 317 HP): dua blok rumah tanpa tiang/jalur di gangnya,
  drop 31-38 m dari tiang di jalan keliling melintas di atas atap rumah lain (reviewer: lingkaran di Google Earth). Blok
  selatan (16 HP) sudah tertangkap sebagai WARNING PENTING; blok utara (5 HP drop 31-37 m) terlewat karena ambang pola
  mulut gang 8 rumah. Kini: GANG_TANPA_TIANG = REJECT bila >= 5 HP drop > 30 m tanpa tiang/jalur di gangnya (kedua
  detektor: jalan lokal OSM dan pola mulut gang); 3-4 HP tetap WARN_GANG_PERLU_TIANG (warning penting). Ambang pola mulut
  gang 8 -> 5 rumah (syarat lain tetap: > 30 m dari tiang, > 20 m dari jalur, saling <= 30 m, >= 2 rumah > 35 m). Bila
  tiang bersama 1 PIC menurunkan sisa rumah di bawah 5, temuan turun menjadi warning penting.


## Tambahan 3.15.59 - NO SPACE berisi rumah & tiang ganda di KMZ = REJECT (18 Des 2026)

Arahan pengguna (review BENGKULU KANDANG LIMUN RW 04): data yang bertentangan dengan dirinya sendiri adalah alasan reject.

- **HP_DI_AREA_NO_SPACE (REJECT):** koordinat HPDB lebih dari 1 m di dalam poligon 'NO SPACE' / 'lahan kosong' yang digambar surveyor di folder BOUNDARY. Surveyor sendiri menandai lahan itu tanpa rumah. HP yang <= 1 m dari garis tetap WARN_HP_DI_AREA_NO_SPACE (garis lahan kosong lazim digambar menempel atap/pagar; galat gambar). Tiang dan jalur di lahan kosong tetap boleh (keputusan 24 Nov 2026 tidak berubah).
- **TIANG_DUPLIKAT_KMZ (REJECT, dulu WARN_TIANG_DUPLIKAT_KMZ):** dua titik tiang berimpit (koordinat sama atau <= 1 m) di KMZ. Satu tiang fisik tercatat dua kali: jumlah tiang di BOQ ganda dan tingginya bisa tidak pasti. Titik berjarak > 1 m dianggap dua tiang berbeda.

## Tambahan 3.15.60 - deret HP duplikat lintas cluster & arsip HP (18 Des 2026)

Kasus: review TEGAL PECABEAN RW 06 (2292637164) dan GROBOG WETAN RW 07 (2292637143) yang berdampingan. Satu deret rumah di
sisi utara jalan (+-75 m) tercatat di kedua cluster: 10 pasangan HP <= 5 m (7 pasangan <= 3 m). Nomor rumah kosong / label
urut diulang per cluster, sehingga tiap pasangan hanya INFO_HP_MUNGKIN_DUPLIKAT_LINTAS_CLUSTER dan standar 4 tampil OK.
Design Lite Tegal hanya memuat FDT + kabel (tanpa titik HP), sehingga cluster yang dicek terpisah tidak punya pembanding.

| Aturan | Tingkat | Dasar |
|---|---|---|
| >= 3 HP bernomor kosong, masing-masing <= 3 m dari HP cluster lain (pasangan satu-satu), saling bersambung <= 30 m | ERROR HP_DUPLIKAT_LINTAS_CLUSTER | satu titik berdekatan bisa rumah bersebelahan di batas cluster; satu DERET pasangan = rumah yang sama disurvei dua cluster. 3 m < galat GPS ponsel urban (7-13 m) tetapi < lebar muka rumah umum (4-6 m) |
| Pasangan tunggal / deret < 3 / jarak 3-5 m | INFO (tidak berubah) | |
| Arsip HP: tiap run yang mencatat rencana colo menyimpan HP, BOUNDARY dan tiang cluster ke ARSIP_HP_CLUSTER.json di folder referensi (kunci = kode cluster, entri > 365 hari dibuang) | - | arsip tidak pernah ikut terbit (data internal) |
| Cluster arsip <= 2 km yang bukan folder saudara dan bukan cluster ini (kode / ID cluster sama) dibandingkan dengan aturan HP duplikat lintas cluster yang sama | sama dengan cluster saudara | BOUNDARY/tiang/jalur cluster arsip tidak dinilai (hanya HP duplikat) |

Seranta Web tidak punya folder referensi yang bisa ditulis (sama dengan COLO_RENCANA.csv), jadi arsip HP hanya di QGIS dan
Simpul. Suite uji mematikan pencatatan colo, jadi arsip tidak ditulis dan hasil uji tidak bergantung urutan run.


Tambahan 3.15.60 - desain lama yang HP-nya belum dibandingkan:

| Aturan | Tingkat | Dasar |
|---|---|---|
| Desain Design Lite ber-ID lain yang kabelnya <= 15 m dari >= 3 HP cluster ini (Tegal: 9 dari 10 HP dobel <= 10 m dari kabel lama; 3 = aturan deret); bila ID cluster ini tidak diketahui, desain bernama sama dianggap desain sendiri; padahal HP-nya tidak ikut dibandingkan (bukan folder saudara, tidak di arsip) | standar 4 [--] 'Desain lama belum dibandingkan' + daftar ID di laporan; BUKAN temuan / alasan reject | Design Lite tidak memuat titik HP desain, jadi duplikat dengan desain itu tidak bisa dinilai: standar 4 tidak boleh [OK]. Kajian 18-12-2026 (86 pasangan tetangga, 51 cluster): menebak HP dobel dari kabel hanya tepat 9 dari 63 (14%) dan alarm palsu di 20 dari 84 pasangan normal, jadi kabel hanya dipakai untuk menunjuk ID yang perlu dibandingkan |
| Link strand cluster lama dari salinan halaman Salesforce tersimpan (isian 'Link Strand / Site File') | ditulis di daftar | link dibuka pengguna sendiri di browser (login oleh pengguna); Seranta tidak login |
| Pengisian arsip dari folder cluster lama di laptop (lintas_cluster.arsip_isi): pembaca sama dengan cluster saudara, versi ganda = HPDB terbaru, folder tanpa ID cluster dilewati, entri hasil cek Seranta yang tidak lebih lama tidak ditimpa | - | hasil banding dari arsip = hasil bila folder itu ditaruh sebagai saudara |


## Tambahan 3.15.61 - folder referensi bersama tim (18 Des 2026)

Kasus TEGAL: PECABEAN RW 06 dicek di laptop yang tidak pernah mengecek GROBOG WETAN RW 07, sehingga arsip HP laptop itu
kosong. Arsip dan rencana colo kini bisa dipakai bersama lewat satu folder OneDrive / Google Drive yang tersinkron.

| Aturan | Tingkat | Dasar |
|---|---|---|
| Tiap komputer MENULIS berkasnya sendiri: ARSIP_HP_CLUSTER_<komputer>.json dan COLO_RENCANA_<komputer>.csv (tulis atomik) | - | satu berkas hanya ditulis satu komputer: tidak ada yang saling menimpa dan sinkronisasi tidak membuat konflik yang menghilangkan data |
| Setiap run MEMBACA semua berkas yang cocok pola (berkas tiap komputer, berkas lama tanpa nama komputer, salinan konflik OneDrive/Drive); kode cluster sama -> catatan bertanggal terbaru (tanggal sama: berkas yang diubah paling akhir) | sama dengan 3.15.60 | satu berkas lama saja = hasil identik dengan 3.15.60 (diuji pada COLO 74 baris dan arsip 58 cluster) |
| Rencana colo cluster yang diulang di komputer lain: baris baru menggantikan baris lama; tanpa rekomendasi lagi -> baris tanpa FDT (pembatalan) | sama dengan 3.15.60 | dulu baris lama dihapus dari satu berkas; kini berkas komputer lain tidak disentuh |
| Komputer baru tanpa folder referensi: folder OneDrive/Google Drive yang berisi arsip/colo tim + Funnel/Design Lite dipakai otomatis (QGIS: isian folder referensi; Simpul: folder sumber pustaka) | - | hanya nama berkas yang dicocokkan; tidak ada yang dikirim ke luar laptop |
| Tidak ada data pembanding lintas cluster sama sekali (0 cluster saudara dibandingkan, arsip HP kosong, Design Lite tidak ada) | standar 4 [--] 'Pembanding lintas cluster', bukan [OK]; bukan temuan / alasan reject | HP yang sama dengan cluster lain tidak bisa dinilai tanpa data pembanding |

Simpul menarik berkas bersama dari folder sumber sebelum analisis dan mengirim berkas komputer ini sesudahnya. Seranta Web
membaca berkas bersama yang ikut dipilih bersama folder referensi, tetapi catatannya tetap di browser (tidak dikirim balik).

## Tambahan 3.15.62 - desain lama yang belum dibandingkan = REJECT (18 Des 2026)

Keputusan pengguna (kasus TEGAL PECABEAN RW 06 vs GROBOG WETAN RW 07): tanda standar 4 [--] 'Desain lama belum dibandingkan'
(3.15.60) dijadikan alasan reject. Syarat pemicu TIDAK berubah (kabel desain Design Lite ber-ID lain <= 15 m dari >= 3 HP,
HP desain itu tidak ikut dibandingkan).

| Aturan | Tingkat | Dasar |
|---|---|---|
| HP_DEKAT_DESAIN_LAMA: satu temuan per desain lama (titik = HP terdekat ke kabelnya, nilai = jumlah HP <= 15 m, baris HPDB) | ERROR (standar 4 [CEK]), REJECT | satu rumah satu desain; tanpa titik HP desain lama, rumah belum terbukti tidak dobel |
| Strand desain itu ditaruh di samping folder cluster / folder pembanding, atau desain itu sudah ada di arsip HP | temuan hilang; diganti hasil pasti HP_DUPLIKAT_LINTAS_CLUSTER (bila ada rumah dobel) | perbandingan rumah per rumah menggantikan penanda kabel |

Yang dinilai adalah 'rumah belum terbukti tidak dobel', BUKAN tebakan rumah mana yang dobel. Kajian 3.15.60 tetap berlaku:
kabel saja hanya tepat 14% untuk menebak HP dobel, dan penanda ini juga muncul di 20 dari 84 pasangan cluster tetangga yang
normal. Akibatnya reject ini bisa muncul pada cluster yang rumahnya ternyata tidak dobel; reject hilang sendiri setelah strand
lama dibandingkan. Korpus uji 3.15.61 -> 3.15.62: lihat HASIL_BEDA_3.15.61_3.15.62.json.

## 3.15.71 - Drop menyeberang jalan sekunder (kasus MEKARMUKTI RW 010, 22 Des 2026)

HP_DROP_MENYEBERANG_JALAN_BESAR juga berlaku untuk jalan OSM secondary yang jarak antar bangunan di kiri-kanannya >= 10 m.
Garis as OSM bisa meleset beberapa meter, maka as dikoreksi ke tengah koridor bangunan (denah bangunan, +-20 m dari tiang),
tiang harus > 1 m dari as terkoreksi, dan jarak tegak lurus tiang-rumah >= 10 m (perkerasan 7 m + bahu 2 m + galat 1 m).
Tanpa denah bangunan = catatan di laporan, bukan reject. Jalan tertiary/desa tidak dinilai. Ini keputusan pengguna, bukan
kutipan peraturan. Saklar profil: drop_menyeberang_jalan_sekunder.

## 3.15.73 - Titik HP bukan di bangunan (kasus TANJUNG RAMAN RW 03, 31 Des 2026)

HP_BUKAN_BANGUNAN = alasan reject bila SEMUA terpenuhi: bangunan terdekat di denah Overture > 10 m (toleransi GPS); >= 92 %
lingkaran 10 m di citra Esri World Imagery (zoom 18) berupa tanaman; sebaran terang 5 m di sekitar titik <= 22 (tidak ada tepi
bangunan); citra diambil <= 3 tahun lalu (tanggalnya ditulis di temuan). Selain itu, termasuk titik di badan jalan, hanya
catatan (WARN_HP_BUKAN_BANGUNAN). Tanah terbuka dan titik meragukan tidak ditandai; tanpa citra/denah = tidak dicek.
Uji: 2.989 bangunan denah di 8 cluster dinilai seolah tidak ada di denah: 17 tampak tanaman, 16 di antaranya tidak terlihat
bangunannya di citra, 1 atap gelap (dasar batas sebaran 22, baru satu contoh). 36 titik reject dilihat satu per satu: semuanya
kebun/semak. Batas: rumah yang dibangun setelah tanggal citra atau tertutup pohon bisa tertuduh (sanggah dengan foto lapangan).
Angka-angka ini hasil uji dan keputusan pengguna, bukan kutipan peraturan. Saklar profil: hp_bukan_bangunan.

## 3.15.74 - Funnel dicocokkan lewat ID cluster; berkas kota tanpa tanggal (31 Des 2026)

Funnel cluster ini dipilih dari ID cluster (Cluster_ID / ID_Cluster / Site_ID), lalu nama FINDIM, lalu letak HP. Dua area bernama
sama dengan ID berbeda = dua cluster (mis. dua DUSUN I); area tanpa ID dinilai seperti sebelumnya. HP_Plan dan Plan_OLT dibaca
apa pun besar-kecil huruf nama kolomnya. Berkas "Boundary <KOTA>" tanpa kata Funnel, dengan atau tanpa tanggal, dikenali dari isinya
(minimal 5 area ber-ID cluster dan HP plan, tanpa titik/garis), jadi batas satu cluster dari vendor tidak dianggap Funnel.

## 3.15.75 - Titik HP bukan bangunan lebih hati-hati; Funnel dikenali dari isi (31 Des 2026)

Tinjauan 183 cluster (33.081 HP) memakai aturan 3.15.73: 58 reject, 76 catatan. Titik yang dicek ke citra Google yang lebih baru:
salah tuduh berasal dari citra lama (rumah berdiri setelah citra 21 dan 31 bulan) dan citra berkabut (TANJUNG TELANG DUSUN 5:
13 reject, atap tersamar kehijauan). Perubahan: reject hanya bila citra <= 18 bulan (dulu 3 tahun); catatan hanya bila citra
<= 24 bulan (dulu tanpa batas); citra berkabut (persentil 5 kanal tergelap dalam 40 m > 40; kabut tipis 47-65, kabut tebal 77-101)
tidak dinilai. Yang tidak dinilai dihitung di laporan, bukan temuan. Syarat lain tetap.
Uji salah tuduh: 8.235 bangunan denah di 183 cluster dinilai seolah tidak ada di denah: aturan lama 59 reject, aturan baru 16
(15 tempat berbeda),
dan di citra ke-15 titik itu memang tidak terlihat bangunan (denahnya keliru). Batas: karena umur citra dihitung dari
tanggal pemeriksaan, cluster yang sama bisa turun dari reject ke catatan bila citranya menua. Angka hasil uji, bukan kutipan.

Funnel dikenali dari isi apa pun nama berkasnya (mis. "Lhokseumawe.kmz"): minimal 5 ID cluster berbeda dan kolom jumlah HP, area
saja tanpa titik/garis. KMZ survei, batas satu cluster dari vendor, Design Lite, feeder dan obstacle tidak ikut terbaca.

## 3.15.75 - Arah drop (CIANJUR GUNTENG, 31 Des 2026)

- WARN_HP_ARAH_DROP (pertanyaan, bukan reject): tiang terdekat melayani blok lain, tiang blok sendiri > batas dan <= 75 m, nomor rumah terputus dari deret bloknya. Uji: 822 rumah berblok di 11 cluster, hanya A07 dan A08 yang tertandai. Rumah tanpa huruf blok tidak bisa dinilai cara ini.
- KONFIRMASI_DROP*.txt di folder cluster ('A08 = NP6-58' atau 'baris 35 = NP6-58'): jarak lurus ke tiang itu > batas = HP_DROP_KONFIRMASI_JAUH (reject); baris yang tidak cocok = WARN_KONFIRMASI_DROP_TIDAK_COCOK.
- Nama jalan HPDB diuji sebagai pengganti blok dan DITOLAK: 133 rumah di 12 cluster tertandai, kebanyakan keliru.

## 3.15.76 - Jawaban arah drop langsung di HTML (1 Jan 2027)
- Aturan dan batas tidak berubah. Kotak di RINGKASAN_QC.html: salin pesan, pilih tiang jawaban mitra, status dan remarks langsung keluar.
- Jawaban tersimpan (Downloads: KONFIRMASI_DROP_<ID>.txt) hanya dipakai bila sidik rumah + tiang sama persis; berkas di folder cluster tetap didahulukan.
- Pertanyaan juga muncul tanpa HPDB (nomor rumah dari ID titik KMZ). Indeks obstacle aman bila dua Seranta berjalan bersamaan.
