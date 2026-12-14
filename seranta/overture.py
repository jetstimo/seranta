# -*- coding: utf-8 -*-
"""3.15.49: DATA OVERTURE MAPS (denah bangunan + jalan lokal) - Python murni, SAMA di plugin QGIS, Simpul dan Seranta Web.

Overture Maps Foundation menerbitkan data gabungan OpenStreetMap + Microsoft + Google Open Buildings (ODbL) sebagai
berkas PMTiles (ubin vektor) yang boleh dibaca dari browser (CORS terbuka) dan per potongan (HTTP Range). Seranta hanya
mengambil ubin zoom 14 (+-2,4 km) di sekitar cluster:
- tema buildings      : denah bangunan (drop tanpa melintas rumah lain), +-0,7 MB / ubin (uji 14 Des 2026: Banyumas
                         11.084 bangunan, Cianjur 10.495);
- tema transportation : semua kelas jalan sampai gang/setapak (akses drop, gang perlu tiang), +-0,6-1,2 MB / ubin.
Ketelitian koordinat ubin z14 = 2,4 km / 4096 = +-0,6 m; titik di tepi ubin tetangga berimpit persis (grid global sama),
jadi jaringan jalan tetap tersambung antar-ubin.

Tanpa GDAL / pustaka biner: pembaca PMTiles v3 dan decoder Mapbox Vector Tile (protobuf) ditulis di sini, sehingga
Seranta Web (Pyodide) dan Simpul (tanpa QGIS) mendapat data dan hasil yang IDENTIK dengan plugin QGIS. Ubin yang sudah
diambil disimpan di cache Seranta (web: penyimpanan browser); rilis Overture terbaru diutamakan, tanpa internet ubin rilis
lama yang tersimpan (cache / folder referensi bersama) tetap dipakai.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later.
"""
import gzip
import json
import math
import os
import re
import struct
import time

try:
    from . import _log
except ImportError:
    import _log

BUCKET = "https://overturemaps-extras-us-west-2.s3.us-west-2.amazonaws.com/"
RILIS_CADANGAN = "2026-11-18.0"         # dipakai bila daftar rilis tidak bisa dibaca
RILIS_HARI = 7                          # nama rilis terbaru dicek ulang paling cepat tiap 7 hari
ZOOM = 14
SUMBER = "denah bangunan Overture Maps (OSM + Microsoft + Google Open Buildings, ODbL)"
SUMBER_JALAN = "jalan Overture Maps (OpenStreetMap, ODbL)"
SUB = "overture_bangunan"
SUB_JALAN = "overture_jalan"
AKTIF = True            # uji ketahanan mematikan unduhan (hanya cache beku)
_MEM = {}
# kelas jalan Overture -> nilai highway OSM yang dipakai akses_drop.HW_LOCAL ('unknown' = highway=road)
KELAS_JALAN = {"motorway": "motorway", "trunk": "trunk", "primary": "primary", "secondary": "secondary",
               "tertiary": "tertiary", "unclassified": "unclassified", "residential": "residential",
               "living_street": "living_street", "service": "service", "track": "track", "pedestrian": "pedestrian",
               "footway": "footway", "path": "path", "steps": "steps", "unknown": "road"}


# ---------------------------------------------------------------- jaringan ----------------------------------------
def _get(url, rng=None, timeout=30):
    import urllib.request
    h = {"User-Agent": "Seranta"}
    if rng:
        h["Range"] = "bytes=%d-%d" % (rng[0], rng[0] + rng[1] - 1)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:   # nosec B310 - alamat tetap (https Overture)
        return r.read()


def _cache(cache_dir, sub, *bag):
    d = os.path.join(cache_dir, sub, *bag[:-1]) if cache_dir else None
    if d:
        os.makedirs(d, exist_ok=True)
    return os.path.join(d, bag[-1]) if d else None


def _baca_rilis(p):
    """Nama rilis yang dicatat di cache, atau None."""
    try:
        with open(p, encoding="utf-8") as fh:
            nama = json.load(fh).get("rilis")
        return nama if isinstance(nama, str) and re.match(r"\d{4}-\d{2}-\d{2}\.\d+$", nama) else None
    except (OSError, ValueError, AttributeError):
        return None


def rilis(cache_dir):
    """Nama rilis Overture terbaru (mis. '2026-11-18.0'); dicatat di cache 7 hari."""
    p = _cache(cache_dir, SUB, "rilis.json")
    if p and os.path.exists(p) and time.time() - os.path.getmtime(p) < RILIS_HARI * 86400:
        lama = _baca_rilis(p)
        if lama:
            return lama
    nama = None
    try:
        x = _get(BUCKET + "?list-type=2&prefix=tiles/&delimiter=/", timeout=15).decode("utf-8", "replace")
        cand = sorted(re.findall(r"<Prefix>tiles/(\d{4}-\d{2}-\d{2}\.\d+)/</Prefix>", x))
        nama = cand[-1] if cand else None
    except Exception:       # noqa: BLE001 - jaringan: pakai catatan lama / cadangan
        nama = None
    if not nama:
        return (_baca_rilis(p) if p and os.path.exists(p) else None) or RILIS_CADANGAN
    if p:
        try:
            with open(p, "w", encoding="utf-8") as fh:
                json.dump({"rilis": nama}, fh)
        except OSError:     # folder cache hanya-baca: nama rilis tetap dipakai, dicek ulang run berikutnya
            nama = str(nama)
    return nama


# ---------------------------------------------------------------- PMTiles v3 -------------------------------------
def _uv(b, i):
    v = s = 0
    while True:
        c = b[i]
        i += 1
        v |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return v, i


def _dec(b, comp):
    return gzip.decompress(b) if comp == 2 else b


def _dir(b):
    i = 0
    n, i = _uv(b, i)
    ids, rl, ln, of = [], [], [], []
    last = 0
    for _ in range(n):
        d, i = _uv(b, i)
        last += d
        ids.append(last)
    for _ in range(n):
        v, i = _uv(b, i)
        rl.append(v)
    for _ in range(n):
        v, i = _uv(b, i)
        ln.append(v)
    for k in range(n):
        v, i = _uv(b, i)
        of.append(of[k - 1] + ln[k - 1] if v == 0 and k > 0 else v - 1)
    return list(zip(ids, rl, ln, of))


def _tile_id(z, x, y):
    acc = (4 ** z - 1) // 3
    n = 1 << z
    d = 0
    s = n // 2
    while s > 0:
        rx = 1 if (x & s) > 0 else 0
        ry = 1 if (y & s) > 0 else 0
        d += s * s * ((3 * rx) ^ ry)
        if ry == 0:
            if rx == 1:
                x, y = s - 1 - x, s - 1 - y
            x, y = y, x
        s //= 2
    return acc + d


def _find(ents, tid):
    lo, hi = 0, len(ents) - 1
    while lo <= hi:
        m = (lo + hi) // 2
        if ents[m][0] < tid:
            lo = m + 1
        elif ents[m][0] > tid:
            hi = m - 1
        else:
            return ents[m]
    if hi >= 0:
        e = ents[hi]
        if e[1] == 0 or tid - e[0] < e[1]:
            return e
    return None


class _Arsip(object):
    def __init__(self, url):
        self.url = url
        h = _get(url, (0, 16384))
        if h[:7] != b"PMTiles" or h[7] != 3:
            raise IOError("bukan PMTiles v3")
        (self.rd_o, self.rd_l, _mo, _ml, self.ld_o, self.ld_l, self.td_o) = struct.unpack("<QQQQQQQ", h[8:64])
        self.icomp, self.tcomp, self.maxz = h[97], h[98], h[101]
        self.root = _dir(_dec(h[self.rd_o:self.rd_o + self.rd_l], self.icomp))
        self.leaf = {}

    def tile(self, z, x, y):
        tid = _tile_id(z, x, y)
        ents = self.root
        for _ in range(4):
            e = _find(ents, tid)
            if e is None:
                return None
            if e[1] > 0:
                return _dec(_get(self.url, (self.td_o + e[3], e[2])), self.tcomp)
            k = e[3]
            if k not in self.leaf:
                self.leaf[k] = _dir(_dec(_get(self.url, (self.ld_o + e[3], e[2])), self.icomp))
            ents = self.leaf[k]
        return None


# ---------------------------------------------------------------- Mapbox Vector Tile ------------------------------
def _fields(b):
    i, n = 0, len(b)
    while i < n:
        key, i = _uv(b, i)
        f, wt = key >> 3, key & 7
        if wt == 2:
            ln, i = _uv(b, i)
            yield f, b[i:i + ln]
            i += ln
        elif wt == 0:
            v, i = _uv(b, i)
            yield f, v
        elif wt == 5:
            i += 4
        elif wt == 1:
            i += 8
        else:
            raise ValueError("protobuf tidak dikenal")


def _packed(b):
    out, i, n = [], 0, len(b)
    while i < n:
        v, i = _uv(b, i)
        out.append(v)
    return out


def _value(b):
    v = None
    for f, w in _fields(b):
        if f == 1:
            v = w.decode("utf-8", "replace")
        elif f in (4, 5):
            v = w
        elif f == 6:
            v = (w >> 1) ^ -(w & 1)
        elif f == 7:
            v = bool(w)
    return v


def _parts(geom, closed):
    """Perintah geometri MVT -> daftar garis/cincin [(x, y)] koordinat ubin."""
    out, cur = [], []
    x = y = 0
    i, n = 0, len(geom)
    while i < n:
        c = geom[i]
        i += 1
        cmd, cnt = c & 7, c >> 3
        if cmd == 7:
            if len(cur) >= 3:
                out.append(cur + [cur[0]])
            cur = []
            continue
        for _ in range(cnt):
            dx, dy = geom[i], geom[i + 1]
            i += 2
            x += (dx >> 1) ^ -(dx & 1)
            y += (dy >> 1) ^ -(dy & 1)
            if cmd == 1:
                if not closed and len(cur) >= 2:
                    out.append(cur)
                cur = [(x, y)]
            else:
                cur.append((x, y))
    if not closed and len(cur) >= 2:
        out.append(cur)
    return out


def _fitur(tile, layer, gtype):
    """-> [(properti, perintah geometri)] fitur layer bertipe gtype (2 garis, 3 poligon)."""
    for f, lay in _fields(tile):
        if f != 3:
            continue
        name, ext, feats, keys, vals = "", 4096, [], [], []
        for f2, v in _fields(lay):
            if f2 == 1:
                name = v.decode("utf-8", "replace")
            elif f2 == 5:
                ext = v
            elif f2 == 2:
                feats.append(v)
            elif f2 == 3:
                keys.append(v.decode("utf-8", "replace"))
            elif f2 == 4:
                vals.append(v)
        if name != layer:
            continue
        vcache = {}
        for ft in feats:
            gt, geom, tags = 0, None, []
            for f3, v in _fields(ft):
                if f3 == 3:
                    gt = v
                elif f3 == 4:
                    geom = _packed(v)
                elif f3 == 2:
                    tags = _packed(v)
            if gt != gtype or not geom:
                continue
            props = {}
            for k in range(0, len(tags) - 1, 2):
                vi = tags[k + 1]
                if vi not in vcache:
                    vcache[vi] = _value(vals[vi])
                props[keys[tags[k]]] = vcache[vi]
            yield props, geom, ext


def _lonlat(px, py, ext, tx, ty, n):
    lon = (tx + px / float(ext)) / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (ty + py / float(ext)) / n))))
    return round(lon, 7), round(lat, 7)


def decode(tile, z, tx, ty, layer="building"):
    """Ubin MVT -> [cincin luar [(lon, lat), ...]] bangunan (lubang dibuang)."""
    out = []
    n = float(1 << z)
    for _p, geom, ext in _fitur(tile, layer, 3):
        for r in _parts(geom, True):
            a = sum(r[k][0] * r[k + 1][1] - r[k + 1][0] * r[k][1] for k in range(len(r) - 1))
            if a <= 0:          # MVT: cincin luar luas positif (sumbu y ke bawah); <= 0 = lubang
                continue
            out.append([_lonlat(px, py, ext, tx, ty, n) for px, py in r])
    return out


def _klip(pts, x0, y0, x1, y1):
    """Potong garis ke kotak [x0, x1] x [y0, y1] (Liang-Barsky per ruas) -> daftar garis di dalam kotak."""
    out, cur = [], []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        dx, dy = bx - ax, by - ay
        t0, t1, ok = 0.0, 1.0, True
        for p_, q_ in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
            if p_ == 0:
                if q_ < 0:
                    ok = False
                    break
                continue
            r = q_ / float(p_)
            if p_ < 0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
            if t0 > t1:
                ok = False
                break
        if not ok:
            if len(cur) >= 2:
                out.append(cur)
            cur = []
            continue
        s = (ax + t0 * dx, ay + t0 * dy) if t0 > 0 else (ax, ay)
        e = (ax + t1 * dx, ay + t1 * dy) if t1 < 1 else (bx, by)
        if not cur or cur[-1] != s:
            if len(cur) >= 2:
                out.append(cur)
            cur = [s]
        cur.append(e)
        if t1 < 1:
            if len(cur) >= 2:
                out.append(cur)
            cur = []
    if len(cur) >= 2:
        out.append(cur)
    return out


def decode_jalan(tile, z, tx, ty):
    """Ubin MVT tema transportation -> [[highway, [gx, gy, ...]]] jalan (subtype road, kelas KELAS_JALAN) dalam koordinat
    piksel GLOBAL (tx * 4096 + px), dipotong tepat di batas ubin: bagian penyangga (buffer) yang juga ada di ubin
    tetangga dibuang, agar jalan tidak ganda; ujung di batas disambung lagi oleh load_jalan."""
    out = []
    for p, geom, ext in _fitur(tile, "segment", 2):
        if p.get("subtype") != "road":
            continue
        hw = KELAS_JALAN.get(str(p.get("class") or ""))
        if not hw:
            continue
        if p.get("subclass") == "link" and hw in ("motorway", "trunk", "primary", "secondary", "tertiary"):
            hw += "_link"
        sk = 4096.0 / ext
        x0, y0 = tx * 4096.0, ty * 4096.0
        for ln in _parts(geom, False):
            g = [(x0 + px * sk, y0 + py * sk) for px, py in ln]
            for c in _klip(g, x0, y0, x0 + 4096.0, y0 + 4096.0):
                out.append([hw, [round(v, 3) for pt in c for v in pt]])
    return out


# ---------------------------------------------------------------- antarmuka ----------------------------------------
def ubin_bbox(bbox, z=ZOOM):
    n = 1 << z

    def xy(lon, lat):
        lat = max(-85.0, min(85.0, lat))
        x = int((lon + 180.0) / 360.0 * n)
        y = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n)
        return min(n - 1, x), min(n - 1, y)
    x0, y1 = xy(bbox[0], bbox[1])
    x1, y0 = xy(bbox[2], bbox[3])
    return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def _simpan(p, isi):
    with gzip.open(p + ".tmp", "wt", encoding="utf-8", compresslevel=1) as fh:
        json.dump(isi, fh, separators=(",", ":"))
    os.replace(p + ".tmp", p)


def _baca(p):
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _cari(dirs, sub, rel, x, y):
    """Ubin di cache / folder bersama: rilis `rel` saja, atau (rel None) rilis tersimpan paling baru."""
    nama = "%d_%d_%d.json.gz" % (ZOOM, x, y)
    for d in dirs:
        dd = os.path.join(d, sub) if d else None
        if not dd or not os.path.isdir(dd):
            continue
        for r_ in ([rel] if rel else sorted((q for q in os.listdir(dd) if re.match(r"\d{4}-", q)), reverse=True)):
            q = os.path.join(dd, r_, nama)
            if os.path.exists(q):
                return q, r_
    return None, None


def _ubin(cache_dir, bbox, limit_s, cari_lain, tema, sub, ubah):
    """Isi ubin (bentuk simpan) untuk bbox -> (daftar isi per ubin, rilis dipakai, n baru, n ubin) atau (None, alasan)."""
    tiles = ubin_bbox(bbox)
    if len(tiles) > 36:
        return None, "area terlalu luas untuk data Overture (%d ubin)" % len(tiles)
    t0 = time.time()
    dirs = [cache_dir] + [d for d in cari_lain if d]
    rel = rilis(cache_dir) if AKTIF else None
    hasil, n_baru, tgl, gagal = [], 0, set(), ""
    for x, y in tiles:
        p, r_ = _cari(dirs, sub, rel, x, y) if rel else (None, None)
        isi = None
        if p is None and AKTIF and not gagal:
            if time.time() - t0 > limit_s:
                gagal = "batas waktu %d detik terlampaui" % limit_s
            else:
                try:
                    key = (tema, rel)
                    if key not in _MEM:
                        try:
                            _MEM[key] = _Arsip(BUCKET + "tiles/%s/%s.pmtiles" % (rel, tema))
                        except Exception:   # noqa: BLE001 - rilis baru belum lengkap diunggah: rilis cadangan
                            if rel == RILIS_CADANGAN:
                                raise
                            _MEM[key] = _Arsip(BUCKET + "tiles/%s/%s.pmtiles" % (RILIS_CADANGAN, tema))
                    arsip_ = _MEM[key]
                    rel_u = re.search(r"tiles/([^/]+)/", arsip_.url).group(1)
                    raw = arsip_.tile(ZOOM, x, y)
                    isi = ubah(raw, ZOOM, x, y) if raw else []
                    n_baru += 1
                    tgl.add(rel_u)
                    try:        # simpan ubin = tambahan; gagal simpan (folder hanya-baca) tidak membuang data
                        q = _cache(cache_dir, sub, rel_u, "%d_%d_%d.json.gz" % (ZOOM, x, y)) if cache_dir else None
                        if q:
                            _simpan(q, isi)
                    except OSError as e_s:
                        _log.note(e_s)
                except Exception as e:      # noqa: BLE001 - jaringan / CORS / data: pakai ubin lama atau sumber lain
                    gagal = str(e)[:120]
        if isi is None:
            if p is None:
                p, r_ = _cari(dirs, sub, None, x, y)
            if p is None:
                return None, ("Overture tidak terjangkau: %s" % gagal) if gagal else "data Overture belum ada di cache"
            isi = _baca(p)
            tgl.add(r_)
        hasil.append(isi)
    return (hasil, "/".join(sorted(tgl)) or "-", n_baru, len(tiles)), ""


def _di_bbox(pts, bbox):
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    return max(xs) >= bbox[0] and min(xs) <= bbox[2] and max(ys) >= bbox[1] and min(ys) <= bbox[3]


def load(cache_dir, bbox, limit_s=60.0, cari_lain=()):
    """Bangunan Overture di bbox -> (daftar {'kind','pts'}, keterangan sumber) atau (None, alasan)."""
    r, why = _ubin(cache_dir, bbox, limit_s, cari_lain, "buildings", SUB,
                   lambda raw, z, x, y: [[c for pt in ring for c in pt] for ring in decode(raw, z, x, y)])
    if r is None:
        return None, "denah " + why
    isi, rel, n_baru, n_ubin = r
    out = []
    for flat_l in isi:
        for flat in flat_l:
            pts = list(zip(flat[0::2], flat[1::2]))
            if _di_bbox(pts, bbox):
                out.append({"kind": "bangunan", "pts": pts})
    return out, "%s, rilis %s, %d ubin (%d baru diambil)" % (SUMBER, rel, n_ubin, n_baru)


def load_jalan(cache_dir, bbox, limit_s=60.0, cari_lain=()):
    """Jalan lokal Overture di bbox (format akses_drop.parse_local) -> (daftar, keterangan) atau (None, alasan)."""
    r, why = _ubin(cache_dir, bbox, limit_s, cari_lain, "transportation", SUB_JALAN, decode_jalan)
    if r is None:
        return None, "jalan " + why
    isi, rel, n_baru, n_ubin = r
    lines = [(hw, list(zip(flat[0::2], flat[1::2]))) for item_l in isi for hw, flat in item_l]
    # sambung ujung di batas ubin: titik pada garis batas yang sama (x atau y kelipatan 4096) dan berjarak <= 2 piksel
    # (+-1,2 m) disamakan ke satu titik (urutan tetap -> hasil sama di semua platform)
    batas = {}
    for _hw, pts in lines:
        for k in (0, -1):
            q = pts[k]
            for ax in (0, 1):
                if q[ax] % 4096.0 == 0:
                    batas.setdefault((ax, q[ax]), []).append(q)
    peta = {}
    for (ax, _v), qs in sorted(batas.items()):
        qs = sorted(set(qs), key=lambda q: q[1 - ax])
        grp = []
        for q in qs:
            if grp and q[1 - ax] - grp[-1][1 - ax] <= 2.0:
                grp.append(q)
            else:
                grp = [q]
            peta[q] = grp[0]
    n = float(1 << ZOOM) * 4096.0
    out = []
    for hw, pts in lines:
        ll = []
        for q in pts:
            gx, gy = peta.get(q, q)
            ll.append((round(gx / n * 360.0 - 180.0, 7),
                       round(math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * gy / n)))), 7)))
        if _di_bbox(ll, bbox):
            out.append({"kind": "lokal", "hw": hw, "pts": ll, "name": ""})
    return out, "%s, rilis %s, %d ubin (%d baru diambil)" % (SUMBER_JALAN, rel, n_ubin, n_baru)
