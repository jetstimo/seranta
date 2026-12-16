# -*- coding: utf-8 -*-
"""
Seranta - FTTH Design Assistant
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later dengan syarat tambahan pasal 7 (lihat LICENSE).

KAWASAN TERLARANG (3.15.56, arahan tim 16 Des 2026)
--------------------------------------------------
"Semua kawasan terlarang yang secara teori tidak boleh dilintasi kabel atau ada tiang di situ atau justru ada HP nyasar."
Sumber:
  * data obstacle tim (poligon Kawasan Hutan Lindung / Industri / Militer) - lihat obstacle.py;
  * poligon OpenStreetMap yang dibundel (assets/kawasan_terlarang_osm.json.gz, ekstrak indonesia-latest.osm.pbf):
    istana kepresidenan, kompleks parlemen, kawasan militer, markas kepolisian, lapas/rutan, kedutaan, bandara,
    pembangkit listrik, gardu induk, kilang/depo migas, lahan perkeretaapian (landuse=railway, aset KAI), kawasan
    konservasi (taman nasional, cagar alam, suaka margasatwa). Kantor pemerintahan biasa, pos polisi kecil, gardu
    distribusi dan keraton TIDAK termasuk (bukan kawasan terlarang; data OSM-nya juga banyak salah tag).
Pemeriksaan: ruas kabel (antar tiang) yang masuk/memotong kawasan, tiang di dalam kawasan, HP di dalam kawasan.
Lubang poligon (enklave) bukan kawasan.
"""
import gzip
import json
import math
import os

try:
    from . import _log
    from . import obstacle as _obst
except ImportError:          # diuji tanpa paket
    import _log
    import obstacle as _obst

BUNDEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "kawasan_terlarang_osm.json.gz")
LABEL = {"istana": "istana kepresidenan", "parlemen": "kompleks parlemen (DPR/MPR)", "militer": "kawasan militer",
         "polisi": "markas kepolisian", "lapas": "lapas/rutan", "kedutaan": "kedutaan/perwakilan asing",
         "bandara": "bandar udara", "pembangkit": "pembangkit listrik", "gardu_induk": "gardu induk listrik",
         "migas": "kilang/depo migas", "lahan_ka": "lahan perkeretaapian (aset KAI)",
         "konservasi": "kawasan konservasi (taman nasional/cagar alam)",
         "hutan_lindung": "kawasan hutan lindung", "kawasan_industri": "kawasan industri",
         "kawasan_militer": "kawasan militer"}
# kawasan yang wajib izin pengelolanya (alasan reject) - semua jenis di atas
TILE = 1.0
_MEMO = {}


def _load():
    if "fitur" not in _MEMO:
        try:
            with gzip.open(BUNDEL, "rt", encoding="utf-8") as fh:
                js = json.load(fh)
        except (OSError, ValueError) as e:
            _log.note(e)
            js = {"fitur": [], "sumber": ""}
        idx = {}
        for f in js.get("fitur", []):
            b = f[4]
            for tx in range(int(math.floor(b[0] / TILE)), int(math.floor(b[2] / TILE)) + 1):
                for ty in range(int(math.floor(b[1] / TILE)), int(math.floor(b[3] / TILE)) + 1):
                    idx.setdefault((tx, ty), []).append(f)
        _MEMO["fitur"], _MEMO["idx"], _MEMO["sumber"] = js.get("fitur", []), idx, js.get("sumber", "")
    return _MEMO


def sumber():
    return _load()["sumber"]


def query(bbox):
    """Poligon bundel OSM yang kotaknya menyentuh bbox -> [(id, jenis, nama, 'P', luar, lubang)] (format obstacle)."""
    m = _load()
    seen, out = set(), []
    for tx in range(int(math.floor(bbox[0] / TILE)), int(math.floor(bbox[2] / TILE)) + 1):
        for ty in range(int(math.floor(bbox[1] / TILE)), int(math.floor(bbox[3] / TILE)) + 1):
            for f in m["idx"].get((tx, ty), []):
                b = f[4]
                if f[0] in seen or b[2] < bbox[0] or b[0] > bbox[2] or b[3] < bbox[1] or b[1] > bbox[3]:
                    continue
                seen.add(f[0])
                out.append((f[0], f[1], f[2], "P", f[3][0], f[3][1:]))
    return out


def inside(points, feats):
    """points: [(nama, lon, lat)]; feats: poligon format obstacle -> [dict(kind, label, name, titik, lon, lat)]
    (satu per titik per kawasan; titik di lubang/enklave tidak dihitung)."""
    out = []
    polys = [f for f in feats if f[3] == "P"]
    if not points or not polys:
        return out
    from osgeo import ogr
    for nm, lon, lat in points:
        pt = None
        for f in polys:
            geo, fb = _obst._geom(f[0], "P", f[4], f[5] if len(f) > 5 else ())
            if geo is None or lon < fb[0] or lon > fb[2] or lat < fb[1] or lat > fb[3]:
                continue
            if pt is None:
                pt = ogr.CreateGeometryFromWkt("POINT (%r %r)" % (lon, lat))
            if geo.Contains(pt):
                out.append({"kind": f[1], "label": LABEL.get(f[1], f[1]), "name": f[2], "titik": nm,
                            "lon": lon, "lat": lat, "_fid": f[0]})
    return out
