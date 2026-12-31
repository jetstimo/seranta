# -*- coding: utf-8 -*-
"""3.15.73: TITIK HP YANG BUKAN BANGUNAN (kebun, hutan, lahan kosong hijau, badan jalan).

Review TANJUNG RAMAN RW 03 (31 Des 2026): data HP lengkap dan benar, tetapi banyak titiknya jatuh di kebun atau di jalan.
Denah bangunan saja tidak cukup: perumahan baru sering belum ada di denah (rumah nyata akan ikut tertuduh). Jadi sebuah
titik baru ditandai bila DUA bukti yang tidak saling bergantung sepakat:
  1. denah Overture Maps (OSM + Microsoft + Google): tidak ada bangunan di dekat titik, DAN
  2. citra satelit (Esri World Imagery zoom 18, +-0,6 m/piksel) di sekitar titik memang
     - tanaman (hampir semua piksel hijau), atau
     - badan jalan (titik di as jalan dan permukaannya rata, abu-abu, bukan atap).
Alasan REJECT (keputusan pengguna 31 Des 2026) hanya bila tiga syarat terpenuhi, supaya bisa dipertanggungjawabkan:
  a. bangunan terdekat di denah > 10 m (toleransi GPS ponsel yang sama dengan aturan HP di luar boundary),
  b. >= 92 % lingkaran 10 m di citra berupa tanaman (tidak ada atap, pekarangan rumah atau jalan di dalamnya),
  c. citranya diambil <= 18 bulan lalu (tanggal per titik dari Esri, ditulis di temuan): rumah baru tidak tertuduh.
Selain itu = catatan penting, hanya bila citranya <= 24 bulan.
3.15.75 (tinjauan 183 cluster / 33.081 HP, dicocokkan ke citra Google yang lebih baru): salah tuduh datang dari citra LAMA
(rumah berdiri setelah citra 21 dan 31 bulan) dan citra BERKABUT (atap tersamar kehijauan). Maka umur citra dibatasi seperti di
atas dan citra berkabut (tidak ada bagian gelap dalam 40 m) tidak dinilai. Keduanya dihitung di laporan, bukan temuan. Uji 31 Des 2026: 2.989 bangunan denah di 8 cluster dinilai seolah tidak ada
di denah: 17 tampak tanaman; 16 di antaranya memang tidak ada bangunannya di citra, 1 atap gelap (dicegah TOLAK_SEBAR).
Awan, tanah terbuka, atap, dan titik yang meragukan TIDAK ditandai. Citra/denah tidak ada = 'tidak dicek', bukan temuan.
Citra hanya diunduh di sekitar titik yang jauh dari denah. Sama di plugin QGIS, Simpul dan Seranta Web.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later.
"""
import json
import math
import os
import sys
import time

import numpy as np

try:
    from . import _log
    from . import bakp as _bakp
    from . import overture as _ov
except ImportError:
    import _log
    import bakp as _bakp
    import overture as _ov

ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer"
ZOOM = 18
HIJAU_JAUH_M = 8.0      # bangunan terdekat di denah lebih jauh dari ini (galat GPS ponsel +-5 m + denah +-3 m)
HIJAU_R_M = 7.0         # lingkaran yang dinilai di citra
HIJAU_MIN = 0.92        # bagian piksel tanaman
TOLAK_M = 10.0          # syarat reject: jarak denah dan jari-jari lingkaran citra
TOLAK_SEBAR = 22.0      # syarat reject: sebaran terang 5 m di sekitar titik; lebih = ada tepi bangunan (mis. atap gelap)
CITRA_TOLAK_BLN = 18    # syarat reject: umur citra paling tua (salah tuduh termuda di uji: 21 bulan)
CITRA_CATAT_BLN = 24    # lebih tua / tanpa tanggal = tidak dinilai (dihitung di laporan)
KABUT_R_M = 40.0        # kabut dinilai di lingkaran ini
KABUT_GELAP = 40.0      # persentil 5 kanal tergelap; citra jernih umumnya 0-37, kabut tipis 47-65, kabut tebal 77-101 (uji)
SIMPAN_HARI = 90        # ubin / tanggal citra diambil ulang setelah sekian hari
JALAN_JAUH_M = 5.0
JALAN_AS_M = 2.0        # jarak titik ke as jalan
JALAN_R_M = 2.0
JALAN_BUKAN = ("footway", "path", "steps", "track", "pedestrian")
KX = 111320.0
KY = 110574.0


def _seg(ax, ay, bx, by):
    q = (bx - ax) ** 2 + (by - ay) ** 2
    t = max(0.0, min(1.0, -(ax * (bx - ax) + ay * (by - ay)) / q)) if q else 0.0
    return math.hypot(ax + t * (bx - ax), ay + t * (by - ay))


class _Grid:
    """Ruas garis (meter) per kotak 50 m; jarak dicari di kotak titik + tetangganya."""
    def __init__(self, garis):
        self.g = {}
        for i, pts in enumerate(garis):
            for a, b in zip(pts, pts[1:]):
                for u in range(int(min(a[0], b[0]) // 50), int(max(a[0], b[0]) // 50) + 1):
                    for v in range(int(min(a[1], b[1]) // 50), int(max(a[1], b[1]) // 50) + 1):
                        self.g.setdefault((u, v), []).append((i, a, b))

    def jarak(self, x, y, luas=False):
        """Jarak ke garis terdekat (99 = > 50 m); luas=True: garis = cincin, titik di dalamnya = 0."""
        m, u0, v0, potong, dilihat = 99.0, int(x // 50), int(y // 50), {}, set()
        for u in (u0 - 1, u0, u0 + 1):
            for v in (v0 - 1, v0, v0 + 1):
                for i, a, b in self.g.get((u, v), ()):
                    if (i, a, b) in dilihat:
                        continue
                    dilihat.add((i, a, b))
                    ax, ay, bx, by = a[0] - x, a[1] - y, b[0] - x, b[1] - y
                    m = min(m, _seg(ax, ay, bx, by))
                    if luas and (ay > 0) != (by > 0) and (bx - ax) * (-ay) / (by - ay) + ax > 0:
                        potong[i] = potong.get(i, 0) + 1
        return 0.0 if any(n % 2 for n in potong.values()) else m


def _piksel(lon, lat):
    n = 256.0 * 2 ** ZOOM
    s = math.sin(math.radians(lat))
    return (lon + 180.0) / 360.0 * n, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n


class _Citra:
    def __init__(self, cache_dir, limit_s):
        self.dir = os.path.join(cache_dir, "citra_hp") if cache_dir else None
        self.akhir = time.time() + limit_s
        self.mem, self.ada, self.gagal = {}, {}, ""

    def _unduh(self, url, nama):
        import urllib.request
        p = os.path.join(self.dir, nama) if self.dir else None
        lama = None
        try:
            if p and os.path.isfile(p):
                with open(p, "rb") as fh:
                    lama = fh.read()
                if time.time() - os.path.getmtime(p) < SIMPAN_HARI * 86400:
                    return lama
        except OSError as e:                     # sedang ditulis proses lain: unduh sendiri
            _log.note(e)
        if not _ov.AKTIF or time.time() > self.akhir:
            return lama
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Seranta"})
            with urllib.request.urlopen(req, timeout=15) as r:   # nosec B310 - alamat tetap (Esri, https)
                d = r.read()
        except Exception as e:                   # noqa: BLE001 - offline / server: dilaporkan 'tidak dicek'
            self.gagal = str(e)[:80]
            return lama
        if p:
            try:
                os.makedirs(self.dir, exist_ok=True)
                tmp = "%s.%d.tmp" % (p, os.getpid())
                with open(tmp, "wb") as fh:
                    fh.write(d)
                os.replace(tmp, p)
            except OSError as e:
                _log.note(e)
        return d

    def _blok(self, tx, ty):
        """Ubin yang citranya benar-benar ada (zoom yang tidak ada dijawab gambar pengganti): layanan tilemap, blok 8 x 8."""
        x, y = tx // 8 * 8, ty // 8 * 8
        d = self._unduh("%s/tilemap/%d/%d/%d/8/8" % (ESRI, ZOOM, y, x), "p_%d_%d.json" % (x, y))
        try:
            j = json.loads(d.decode("utf-8")) if d else {}
            v = j.get("data") or []
            w = int((j.get("location") or {}).get("width") or 8)
            return {(x + i % w, y + i // w) for i, s in enumerate(v) if s}
        except (ValueError, AttributeError, TypeError) as e:
            _log.note(e)
            return set()

    @staticmethod
    def _semua(fn, items):
        if sys.platform == "emscripten" or len(items) < 2:
            return [fn(i) for i in items]
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            return list(ex.map(fn, items))

    def tanggal(self, titik):
        """{(lon, lat): 'YYYYMMDD'} tanggal pengambilan citra tajam di titik (terlama bila beberapa); tidak diketahui = ''.
        Satu pertanyaan per petak +-55 m."""
        petak = {}
        for lon, lat in titik:
            petak.setdefault((round(lon * 2000), round(lat * 2000)), (lon, lat))

        def satu(k):
            lon, lat = petak[k]
            url = (ESRI + "/identify?f=json&geometryType=esriGeometryPoint&sr=4326&layers=all&tolerance=0&returnGeometry=false"
                   "&imageDisplay=400,400,96&geometry=%.6f,%.6f&mapExtent=%.6f,%.6f,%.6f,%.6f"
                   % (lon, lat, lon - 0.001, lat - 0.001, lon + 0.001, lat + 0.001))
            d = self._unduh(url, "t_%d_%d.json" % k)
            try:
                tgl = []
                for r in (json.loads(d.decode("utf-8")).get("results") or []) if d else []:
                    a = r.get("attributes") or {}
                    s = str(a.get("DATE (YYYYMMDD)") or "")
                    if len(s) == 8 and s.isdigit() and float(a.get("RESOLUTION (M)") or 99) <= 1.2:
                        tgl.append(s)
                return min(tgl) if tgl else ""
            except (ValueError, AttributeError, TypeError) as e:
                _log.note(e)
                return ""
        ks = sorted(petak)
        peta = dict(zip(ks, self._semua(satu, ks)))
        return {(lon, lat): peta[(round(lon * 2000), round(lat * 2000))] for lon, lat in titik}

    def siapkan(self, ubin):
        ubin = sorted(ubin)
        blok = sorted({(x // 8, y // 8) for x, y in ubin})
        semua = self._semua
        self.ada = dict(zip(blok, semua(lambda b: self._blok(b[0] * 8, b[1] * 8), blok)))
        ubin = [t for t in ubin if t in self.ada[(t[0] // 8, t[1] // 8)]]
        isi = semua(lambda t: self._unduh("%s/tile/%d/%d/%d" % (ESRI, ZOOM, t[1], t[0]), "%d_%d_%d.jpg" % (ZOOM, t[0], t[1])), ubin)
        for t, d in zip(ubin, isi):              # dibuka di utas utama (QImage)
            a = _bakp.decode_image(d) if d else None
            if a is not None and a.shape[:2] == (256, 256):
                self.mem[t] = a.astype(np.int32)

    def kabut(self, lon, lat):
        """Citra berkabut / berawan tipis: tidak ada piksel gelap (bayangan, daun) di sekitar titik; None = tidak diketahui."""
        q = self.lingkaran(lon, lat, KABUT_R_M)
        return None if q is None else bool(np.percentile(q.min(axis=1), 5) > KABUT_GELAP)

    def lingkaran(self, lon, lat, r_m):
        """Piksel (n, 3) dalam r_m dari titik, atau None bila sebagian citranya tidak ada."""
        X, Y = _piksel(lon, lat)
        r = r_m / (156543.034 * math.cos(math.radians(lat)) / 2 ** ZOOM)
        out = []
        for y in range(int(Y - r), int(Y + r) + 1):
            for x in range(int(X - r), int(X + r) + 1):
                if (x + 0.5 - X) ** 2 + (y + 0.5 - Y) ** 2 <= r * r:
                    a = self.mem.get((x // 256, y // 256))
                    if a is None:
                        return None
                    out.append(a[y % 256, x % 256])
        return np.array(out)


def ubin_titik(lon, lat, r_m):
    X, Y = _piksel(lon, lat)
    r = r_m / (156543.034 * math.cos(math.radians(lat)) / 2 ** ZOOM) + 1
    return {(int(X + a) // 256, int(Y + b) // 256) for a in (-r, r) for b in (-r, r)}


def tanaman(q):
    """Bagian piksel tanaman: hijau melebihi merah dan biru, tidak terang (atap pucat / kebiruan tidak lolos)."""
    r, g, b = q[:, 0], q[:, 1], q[:, 2]
    return float(((g - r >= 5) & (g - b >= 9) & (g <= 150)).mean())


def permukaan_jalan(q):
    """Permukaan rata, abu-abu, tidak terang: aspal/beton jalan. Atap merah, seng terang, awan dan pohon tidak lolos."""
    m = q.mean(axis=0)
    return bool(60 <= m.mean() <= 125 and m.max() - m.min() <= 31 and m[0] - m[2] <= 31 and q.mean(axis=1).std() <= 6.5)


def periksa(titik, cache_dir, cari_lain=(), limit_s=120.0):
    """titik: [(lon, lat)] -> (hasil, keterangan); hasil None = tidak dicek.
    hasil: [(indeks, 'hijau'|'jalan', jarak bangunan m, tanggal citra 'YYYYMMDD' atau '', reject?)]"""
    if not titik:
        return [], "tidak ada titik HP"
    lons, lats = [t[0] for t in titik], [t[1] for t in titik]
    bb = (min(lons) - 0.002, min(lats) - 0.002, max(lons) + 0.002, max(lats) + 0.002)
    kx = KX * math.cos(math.radians(sum(lats) / len(lats)))
    bang, src = _ov.load(cache_dir, bb, cari_lain=cari_lain)
    if not bang:
        return None, src if bang is None else "denah bangunan kosong di wilayah ini"
    g = _Grid([[(x * kx, y * KY) for x, y in list(b["pts"]) + [b["pts"][0]]] for b in bang])
    jb = [g.jarak(x * kx, y * KY, True) for x, y in titik]
    jauh = [i for i, d in enumerate(jb) if d > JALAN_JAUH_M]
    if not jauh:
        return [], "semua titik di / dekat bangunan (denah Overture)"
    jalan, _s = _ov.load_jalan(cache_dir, bb, cari_lain=cari_lain)
    gj = _Grid([[(x * kx, y * KY) for x, y in j["pts"]] for j in jalan or [] if j["hw"] not in JALAN_BUKAN])
    citra = _Citra(cache_dir, limit_s)
    citra.siapkan(set().union(*(ubin_titik(titik[i][0], titik[i][1], TOLAK_M) for i in jauh)))
    out, buta = [], 0
    for i in jauh:
        x, y = titik[i]
        q = citra.lingkaran(x, y, HIJAU_R_M)
        if q is None:
            buta += 1
            continue
        if jb[i] > HIJAU_JAUH_M and tanaman(q) >= HIJAU_MIN:
            q = citra.lingkaran(x, y, TOLAK_M)
            out.append((i, "hijau", jb[i], q is not None and jb[i] > TOLAK_M and tanaman(q) >= HIJAU_MIN
                        and float(citra.lingkaran(x, y, 5.0).mean(axis=1).std()) <= TOLAK_SEBAR))
        elif gj.jarak(x * kx, y * KY) <= JALAN_AS_M and permukaan_jalan(citra.lingkaran(x, y, JALAN_R_M)):
            out.append((i, "jalan", jb[i], False))
    if buta == len(jauh):
        return None, "citra satelit zoom %d tidak tersedia%s" % (ZOOM, (" (%s)" % citra.gagal) if citra.gagal else "")
    if out:
        citra.siapkan(set().union(*(ubin_titik(titik[o[0]][0], titik[o[0]][1], KABUT_R_M) for o in out)))
    n0 = len(out)
    out = [o for o in out if citra.kabut(*titik[o[0]]) is False]
    n_kabut = n0 - len(out)
    tgl = citra.tanggal([titik[o[0]] for o in out])
    b_tolak, b_catat = (time.strftime("%Y%m%d", time.localtime(time.time() - b * 30.4375 * 86400))
                        for b in (CITRA_TOLAK_BLN, CITRA_CATAT_BLN))
    lama = [o for o in out if tgl[titik[o[0]]] < b_catat]           # tanpa tanggal ('') ikut di sini
    out = [(i, j, d, tgl[titik[i]], ok and tgl[titik[i]] >= b_tolak) for i, j, d, ok in out if tgl[titik[i]] >= b_catat]
    return out, "%d dari %d titik > %.0f m dari denah bangunan dinilai di citra%s" % (
        len(jauh) - buta, len(jauh), JALAN_JAUH_M, ("; %d tanpa citra" % buta if buta else "")
        + ("; %d titik tidak dinilai: citranya berkabut" % n_kabut if n_kabut else "")
        + ("; %d titik tidak dinilai: citranya lebih tua dari %d bulan atau tanpa tanggal" % (len(lama), CITRA_CATAT_BLN)
           if lama else ""))