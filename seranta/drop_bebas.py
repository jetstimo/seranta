# -*- coding: utf-8 -*-
"""3.15.48: PANJANG DROP YANG REALISTIS - tarikan terpendek dari tiang ke rumah yang tidak melintas bangunan lain.

Kajian TOMOHON KAKASKASEN DUA (12 Des 2026). Ukuran 'lewat jalur' 3.15.47 (akses.py) selalu menghitung jalur SIKU:
menyusuri kabel sampai titik di depan rumah lalu tegak lurus masuk. Itu panjang MAKSIMUM; di lapangan drop ditarik
menyerong langsung dari tiang selama tidak melintas di atas rumah/pekarangan orang lain (H00071: siku 56 m, lurus 39,7 m
di atas jalan). Garis lurus saja juga keliru bila memotong rumah lain (rumah lapis kedua).

Model (semua koordinat meter, proyeksi lokal):
  1. penghalang = denah bangunan OpenStreetMap (way[building]), KECUALI bangunan rumah itu sendiri (memuat titik HP atau
     <= OWN_M dari titik HP: galat GPS ponsel);
  2. sebuah tarikan serong a -> rumah SAH bila panjang bagiannya di dalam bangunan penghalang <= LEWAT_M (sentuhan
     sudut atap / galat gambar OSM 1-3 m bukan melintas rumah);
  3. drop = minimum dari (a) garis lurus tiang -> rumah yang sah, (b) menyusuri jalur kabel dari tiang sampai titik r lalu
     serong r -> rumah yang sah (r dicari tiap STEP_M sepanjang ruas jalur di sekitar rumah). Bila tidak ada tarikan
     sah, ukuran siku lama dipakai (tidak pernah lebih pendek dari kenyataan tanpa bukti).
Data bangunan tidak ada (offline / OSM belum memetakan) -> pemanggil memakai aturan 3.15.47 dan menulis 'tidak dicek'.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later.
"""
import json
import math
import os
import time

OWN_M = 3.0          # bangunan <= 3 m dari titik HP = rumah itu sendiri (galat GPS ponsel 4,9 m terbuka, GPS.gov)
LEWAT_M = 1.0        # potongan di dalam bangunan lain <= 1 m = menyentuh tepi, bukan melintas rumah
STEP_M = 1.0
RMAX_M = 80.0        # tiang / ruas jalur yang dinilai: <= 80 m dari rumah
CELL_M = 40.0


def query(b, timeout_s=25):
    """Kueri Overpass: denah bangunan (way[building]) di kotak b (lon_min, lat_min, lon_max, lat_max)."""
    return ('[out:json][timeout:%d][maxsize:67108864][bbox:%f,%f,%f,%f];way[building];out tags geom qt;'
            % (timeout_s, b[1], b[0], b[3], b[2]))


def keep(tags):
    return bool(tags) and "building" in tags and str(tags.get("building", "")).lower() not in ("no", "")


def parse(js):
    out = []
    for el in (js or {}).get("elements", []):
        if el.get("type") != "way" or not el.get("geometry"):
            continue
        pts = [(g["lon"], g["lat"]) for g in el["geometry"] if g]
        if len(pts) >= 4:
            out.append({"kind": "bangunan", "pts": pts})
    return out


# ---- PAKET BANGUNAN OFFLINE (dari .osm.pbf Geofabrik yang sudah dipakai untuk data jalan offline) --------------------
# Server Overpass publik tidak selalu bisa diandalkan (12 Des 2026: overpass-api.de memblokir Seranta, private.coffee/
# kumi.systems basis datanya mati). Membaca .pbf seluruh Indonesia makan ~4 menit (seluruh berkas dibaca), jadi TIDAK
# pernah dilakukan saat pemeriksaan: wilayah yang belum punya data dicatat di antrean, lalu diekstrak di latar belakang
# QGIS setelah jendela Survey QC ditutup (satu kotak 0,25 derajat = satu kota). Run berikutnya membaca paket lokal (<1 s).
PAKET_PREFIX = "osm_bangunan_paket_"
ANTRE = "osm_bangunan_antre.json"
PAKET_GRID = 0.25


def kotak_paket(bbox, g=PAKET_GRID):
    return tuple(round(v, 6) for v in (math.floor(bbox[0] / g) * g, math.floor(bbox[1] / g) * g,
                                       math.ceil(bbox[2] / g) * g, math.ceil(bbox[3] / g) * g))


def _nama_paket(box):
    return PAKET_PREFIX + "_".join(("%.3f" % v).replace("-", "m") for v in box) + ".gpkg"


def _box_dari_nama(fn):
    try:
        return tuple(float(v.replace("m", "-")) for v in fn[len(PAKET_PREFIX):-5].split("_"))
    except ValueError:
        return None


def paket_untuk(cache_dir, bbox):
    """Berkas paket bangunan yang kotaknya mencakup bbox, atau None."""
    if not cache_dir or not os.path.isdir(cache_dir):
        return None
    for fn in sorted(os.listdir(cache_dir)):
        if fn.startswith(PAKET_PREFIX) and fn.endswith(".gpkg"):
            b = _box_dari_nama(fn)
            if b and len(b) == 4 and b[0] <= bbox[0] and b[1] <= bbox[1] and b[2] >= bbox[2] and b[3] >= bbox[3]:
                return os.path.join(cache_dir, fn)
    return None


def load_paket(cache_dir, bbox):
    """Denah bangunan dari paket lokal -> (daftar {'pts'}, keterangan sumber) atau (None, '')."""
    p = paket_untuk(cache_dir, bbox)
    if not p:
        return None, ""
    out = []
    try:
        from osgeo import ogr
    except ImportError:
        ogr = None
    if ogr is not None:
        ds = ogr.Open(p)
        if ds is None:
            return None, ""
        lyr = ds.GetLayer(0)
        lyr.SetSpatialFilterRect(*bbox)
        for f in lyr:
            g = f.GetGeometryRef()
            if g is None:
                continue
            polys = [g.GetGeometryRef(i) for i in range(g.GetGeometryCount())] \
                if g.GetGeometryName().upper().startswith("MULTI") else [g]
            for pg in polys:
                r = pg.GetGeometryRef(0) if pg is not None and pg.GetGeometryCount() else None
                if r is not None and r.GetPointCount() >= 4:
                    out.append({"kind": "bangunan", "pts": [(r.GetX(i), r.GetY(i)) for i in range(r.GetPointCount())]})
        ds = None
    else:
        import pyogrio
        from shapely import wkb
        meta, _fid, geoms, _f = pyogrio.raw.read(p, bbox=tuple(bbox), read_geometry=True, columns=[])
        for gb in geoms:
            g = wkb.loads(bytes(gb))
            for pg in (getattr(g, "geoms", None) or [g]):
                if hasattr(pg, "exterior") and len(pg.exterior.coords) >= 4:
                    out.append({"kind": "bangunan", "pts": [(c[0], c[1]) for c in pg.exterior.coords]})
    mt = time.strftime("%d-%m-%Y", time.localtime(os.path.getmtime(p)))
    return out, "paket offline OpenStreetMap (%s, dibuat %s; (c) OpenStreetMap contributors, ODbL)" % (
        os.path.basename(p), mt)


def antre(cache_dir, bbox):
    """Catat wilayah yang belum punya data bangunan (diekstrak nanti di latar belakang)."""
    if not cache_dir:
        return
    p = os.path.join(cache_dir, ANTRE)
    try:
        q = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    except Exception:       # noqa: BLE001 - antrean rusak dibuat ulang
        q = []
    box = list(kotak_paket(bbox))
    if box not in q:
        q.append(box)
        os.makedirs(cache_dir, exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(q, fh)


def daftar_antre(cache_dir):
    p = os.path.join(cache_dir or "", ANTRE)
    try:
        q = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    except Exception:       # noqa: BLE001
        q = []
    return [tuple(b) for b in q if not paket_untuk(cache_dir, b)]


def ekstrak(pbf, cache_dir, box):
    """.osm.pbf -> paket bangunan GeoPackage untuk kotak box (lama: seluruh .pbf dibaca). -> path atau None."""
    from osgeo import gdal
    out = os.path.join(cache_dir, _nama_paket(box))
    tmp = out + ".tmp.gpkg"
    if os.path.exists(tmp):
        os.remove(tmp)
    gdal.SetConfigOption("OSM_MAX_TMPFILE_SIZE", "1024")
    gdal.SetConfigOption("OGR_INTERLEAVED_READING", "YES")
    ds = gdal.VectorTranslate(tmp, pbf, format="GPKG", layers=["multipolygons"], where="building IS NOT NULL",
                              spatFilter=list(box), selectFields=["building"], layerName="bangunan",
                              layerCreationOptions=["SPATIAL_INDEX=YES"])
    if ds is None:
        return None
    ds = None
    os.replace(tmp, out)
    return out


def proses_antre(cache_dir, pbfs):
    """Ekstrak semua wilayah antrean dari .pbf pertama yang tersedia (dipanggil di latar belakang). -> jumlah paket."""
    n = 0
    if not pbfs:
        return 0
    for box in daftar_antre(cache_dir):
        if ekstrak(pbfs[0], cache_dir, box):
            n += 1
    p = os.path.join(cache_dir, ANTRE)
    sisa = [list(b) for b in daftar_antre(cache_dir)]
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(sisa, fh)
    return n


def _pip(x, y, ring):
    ins = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            ins = not ins
        j = i
    return ins


def _d_seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 <= 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _t_cross(a, b, c, d):
    """Parameter t pada a->b tempat a->b memotong c->d (atau None)."""
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    qx, qy = c[0] - a[0], c[1] - a[1]
    t = (qx * sy - qy * sx) / den
    u = (qx * ry - qy * rx) / den
    return t if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0 else None


def inside_len(a, b, ring):
    """Panjang bagian ruas a->b yang berada di dalam poligon ring (meter)."""
    ts = [0.0, 1.0]
    for i in range(len(ring) - 1):
        t = _t_cross(a, b, ring[i], ring[i + 1])
        if t is not None:
            ts.append(t)
    ts.sort()
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    tot = 0.0
    for t0, t1 in zip(ts, ts[1:]):
        if t1 - t0 <= 1e-9:
            continue
        tm = (t0 + t1) / 2.0
        if _pip(a[0] + tm * (b[0] - a[0]), a[1] + tm * (b[1] - a[1]), ring):
            tot += (t1 - t0) * L
    return tot


CAKUP_MIN = 0.5     # 3.15.49: denah dianggap lengkap bila >= 50 % HP cluster berada di/dekat bangunan terpetakan


def cakupan(bld, hp_xy):
    """Bagian HP (0..1) yang rumahnya ada di denah bangunan. OSM yang belum memetakan rumah membuat tarikan lurus
    tampak bebas padahal melintas rumah -> denah dengan cakupan rendah tidak dipakai untuk memutuskan."""
    if not hp_xy:
        return 0.0
    return sum(1 for H in hp_xy if bld.punya_rumah(H)) / float(len(hp_xy))


class Bangunan(object):
    """Denah bangunan (cincin luar, meter) dengan indeks grid."""

    def __init__(self, rings):
        self.rings = []
        self.grid = {}
        for r in rings:
            if len(r) < 4:
                continue
            if r[0] != r[-1]:
                r = list(r) + [r[0]]
            xs, ys = [p[0] for p in r], [p[1] for p in r]
            k = len(self.rings)
            self.rings.append((r, (min(xs), min(ys), max(xs), max(ys))))
            for cx in range(int(min(xs) // CELL_M), int(max(xs) // CELL_M) + 1):
                for cy in range(int(min(ys) // CELL_M), int(max(ys) // CELL_M) + 1):
                    self.grid.setdefault((cx, cy), []).append(k)

    def __len__(self):
        return len(self.rings)

    def sekitar(self, p, rad):
        out = set()
        for cx in range(int((p[0] - rad) // CELL_M), int((p[0] + rad) // CELL_M) + 1):
            for cy in range(int((p[1] - rad) // CELL_M), int((p[1] + rad) // CELL_M) + 1):
                out.update(self.grid.get((cx, cy), ()))
        return [self.rings[k] for k in sorted(out)]

    def punya_rumah(self, H):
        """3.15.49: titik rumah H berada di dalam / <= OWN_M dari salah satu denah bangunan (rumahnya terpetakan)."""
        for ring, bb in self.sekitar(H, OWN_M + 1.0):
            if bb[0] - OWN_M <= H[0] <= bb[2] + OWN_M and bb[1] - OWN_M <= H[1] <= bb[3] + OWN_M and (
                    _pip(H[0], H[1], ring) or min(_d_seg(H, ring[i], ring[i + 1]) for i in range(len(ring) - 1)) <= OWN_M):
                return True
        return False

    def penghalang(self, H, rad=RMAX_M + 10.0):
        """Bangunan di sekitar rumah H, tanpa bangunan rumah itu sendiri."""
        out = []
        for ring, bb in self.sekitar(H, rad):
            if _pip(H[0], H[1], ring):
                continue
            if min(_d_seg(H, ring[i], ring[i + 1]) for i in range(len(ring) - 1)) <= OWN_M:
                continue
            out.append((ring, bb))
        return out


def sah(a, H, blk):
    """Tarikan serong a -> H tidak melintas bangunan lain (potongan di dalam bangunan <= LEWAT_M)."""
    x0, x1 = min(a[0], H[0]), max(a[0], H[0])
    y0, y1 = min(a[1], H[1]), max(a[1], H[1])
    for ring, bb in blk:
        if bb[2] < x0 or bb[0] > x1 or bb[3] < y0 or bb[1] > y1:
            continue
        if inside_len(a, H, ring) > LEWAT_M:
            return False
    return True


def ukur(ak, pole_xy, H, bld, batas_atas, rmax=RMAX_M, step=STEP_M):
    """Drop terpendek yang sah dari tiang mana pun ke rumah H.
    ak: akses.Akses (ruas jalur + jarak tiap simpul ke tiang terdekat sepanjang jalur); pole_xy: {kunci_tiang: (x, y)};
    bld: Bangunan; batas_atas: hanya hasil yang lebih pendek dari ini yang dicari (ukuran siku lama).
    -> (panjang, kunci_tiang, cara, titik_belok atau None) atau None bila tidak ada tarikan sah yang lebih pendek."""
    blk = bld.penghalang(H)
    best = None
    lim = batas_atas
    for k, P in pole_xy.items():
        d = math.hypot(P[0] - H[0], P[1] - H[1])
        if d < lim and d <= rmax and sah(P, H, blk):
            best, lim = (d, k, "lurus", None), d
    for a, b, pa, pb, L in ak.segs:
        if L <= 0 or _d_seg(H, pa, pb) > rmax:
            continue
        ta = ak.to_pole.get(a)
        tb = ak.to_pole.get(b)
        if ta is None and tb is None:
            continue
        n = max(1, int(math.ceil(L / step)))
        for i in range(n + 1):
            t = i / float(n)
            opts = []
            if ta is not None:
                opts.append((ta[0] + t * L, ta[1]))
            if tb is not None:
                opts.append((tb[0] + (1.0 - t) * L, tb[1]))
            along, key = min(opts, key=lambda o: (o[0], str(o[1])))
            if along >= lim:
                continue
            r = (pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1]))
            tot = along + math.hypot(r[0] - H[0], r[1] - H[1])
            if tot < lim and sah(r, H, blk):
                best, lim = (tot, key, "susur jalur %.0f m + serong %.0f m" % (along, tot - along), r), tot
    return best
