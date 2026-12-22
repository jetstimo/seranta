# -*- coding: utf-8 -*-
"""
Seranta - FTTH Design Assistant
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later dengan syarat tambahan pasal 7 (lihat LICENSE).

PERSILANGAN JALUR KABEL DENGAN JALAN TOL / REL / JALAN BESAR / SUNGAI (3.14.1, standar 10 sejak 3.15.0)
---------------------------------------------------------------------
Masukan pengguna: "kalau crossing jalan tol apakah bisa dideteksi?". Peta dasar OpenStreetMap di Seranta hanya gambar
(ubin), tidak bisa dihitung. Modul ini memakai DATA jalan OpenStreetMap (vektor):
  1. file lokal di folder data referensi: *OSM*.geojson / .gpkg / .shp (mis. hasil unduhan plugin QuickOSM, kolom
     highway, toll, railway, name, ref) - dipakai lebih dulu, bekerja tanpa internet;
     ATAU ekstrak Geofabrik *.osm.pbf (download.geofabrik.de/asia/indonesia.html, per pulau): diubah SEKALI menjadi
     paket GeoPackage ringkas di cache (hanya jalan tol/besar/kolektor, rel, sungai), lalu dibaca seketika;
  2. bila tidak ada: server Overpass publik (berurutan, sesuai kebijakan pemakaian), disimpan di cache profil QGIS
     30 hari. Offline/server menolak -> cache lama atau standar 10 'tidak dicek', QC lain tetap berjalan.
Penggolongan (dokumentasi tag OpenStreetMap, Indonesian Tagging Guidelines): highway=motorway/motorway_link atau
toll=yes -> JALAN TOL; railway=rail/light_rail -> REL KERETA; highway=construction + construction=motorway dan
railway=construction -> ruas yang SEDANG DIBANGUN (akan beroperasi selama umur desain); highway=trunk/primary ATAU
lanes >= 4 / width >= 14 m -> JALAN BESAR; secondary/tertiary -> jalan kolektor; waterway=river/canal -> sungai.
Tingkat temuan & dasar aturan lengkap: DASAR_ATURAN.md bagian "Standar 10".
Kelengkapan OSM berbeda per daerah: hasil 'tidak ada persilangan' bukan jaminan; ruas tol baru (mis. JTTS
Betung-Tempino-Jambi yang dibuka bertahap 2024-2026) bisa belum tergambar atau belum bertag toll=yes.

DASAR ATURAN (hanya sumber resmi; teks temuan di buat_input_desain.py):
  * jalan tol : PP 23/2024 tentang Jalan Tol Pasal 71 dan 75 (mencabut PP 15/2005 dan perubahannya; JDIH BPK
                peraturan.bpk.go.id/Details/286315); izin pemanfaatan ruang milik jalan tol oleh Dirjen Bina Marga atas
                rekomendasi teknis BPJT/BUJT, SE Dirjen Bina Marga 11/SE/Db/2017 (sip3rumijatol.binamarga.pu.go.id).
                Permen PU 20/PRT/M/2010 Pasal 3 mengecualikan bagian-bagian jalan tol: angka 5 m TIDAK dipakai untuk tol;
                tidak ada angka ruang bebas resmi khusus tol -> metode & ruang bebas ditetapkan BUJT.
  * rel KA    : PM Perhubungan 36/2011 Pasal 7 (di atas rel: ruang tinggi >= 6,20 m dari kepala rel, ruang sisi >= 10 m
                dari as rel terluar), Pasal 8 (di bawah rel: >= 150 cm di bawah subgrade, mulai >= 10 m dari sisi terluar
                jalur), Pasal 11 (izin Dirjen Perkeretaapian; syarat di portal.djka.kemenhub.go.id/crossing termasuk izin
                prinsip penyelenggara prasarana). Salinan resmi: bphn.go.id/data/documents/11pmhub036.pdf.
  * jalan non-tol : Permen PU 20/PRT/M/2010 Pasal 12 ayat (6) (>= 5 m dari permukaan jalan tertinggi) dan Pasal 5
                (pemberi izin sesuai status jalan); tetap berlaku menurut Ketentuan Peralihan Permen PU 6/2025.
"""
import json
import math
import os
import re
import time

try:
    from . import _log
except ImportError:          # diuji tanpa paket
    import _log

# Server Overpass publik, dicoba BERURUTAN (dua operator berbeda; daftar resmi: wiki.openstreetmap.org/wiki/Overpass_API,
# "Public Overpass API instances"). overpass.kumi.systems tidak dipakai: itu nama lama overpass.private.coffee.
# Kepatuhan kebijakan (kajian 10 Nov 2026, sumber resmi):
#   * tidak ada permintaan paralel ("No parallel running of multiple scripts"), satu kueri kecil per wilayah, hasil
#     di-cache 30 hari ("Cache and rate-limit calls, use extracts if you need a lot of data");
#   * User-Agent yang mengidentifikasi aplikasi; jawaban 429/406 -> server diistirahatkan (wiki: jeda >= 30 detik);
#   * API penyuntingan api.openstreetmap.org (/api/0.6/map) TIDAK dipakai: OSMF API Usage Policy menyatakan API itu
#     "not for read-only purposes or projects" (operations.osmfoundation.org/policies/api/);
#   * pemakaian banyak/rutin -> paket data lokal dari ekstrak Geofabrik (lihat PAKET DATA JALAN LOKAL di bawah).
# 3.15.35: maps.mail.ru dikeluarkan - rantai sertifikatnya tidak dipercaya Windows di sebagian laptop, sehingga QGIS
# memunculkan dialog "SSL Errors ... self-signed root" di tengah QC (9 Des 2026). Dua server utama + cache 30 hari tetap.
OVERPASS = ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter")
ATTRIBUTION = "(c) OpenStreetMap contributors, ODbL - openstreetmap.org/copyright"
CACHE_DAYS = 30
MARGIN_DEG = 0.003           # +-300 m di sekitar jalur
LOCAL_RX = re.compile(r"OSM", re.IGNORECASE)
LOCAL_EXT = (".geojson", ".json", ".gpkg", ".shp")
HW_TOLL = {"motorway", "motorway_link"}
HW_MAJOR = {"trunk", "trunk_link", "primary", "primary_link"}
HW_MID = {"secondary", "secondary_link", "tertiary", "tertiary_link"}
WW_RIVER = {"river", "canal"}
# Ambang "jalan besar" dari lebar/lajur (PP 34/2006 Pasal 32 ayat 3: jalan raya = minimal 2 lajur per arah @ 3,5 m
# dengan median -> 4 lajur, badan jalan >= 14 m; rumija jalan raya >= 25 m, Pasal 40 ayat 1).
BIG_LANES = 4
BIG_WIDTH_M = 14.0
# Jarak tiang dari jalan tol/rel (bukan persilangan, rute sejajar):
#   tol: setengah lebar rumija minimal jalan bebas hambatan 30 m (PP 34/2006 Pasal 40 ayat 1) = 15 m dari as;
#        OSM menggambar tiap jalur (carriageway) terpisah, maka diukur dari garis jalur terdekat.
#   rel: ruang sisi >= 10 m dari as rel terluar (PM Perhubungan 36/2011 Pasal 7 huruf b); rute sejajar hanya boleh di
#        luar ruang manfaat jalur KA dan masuk ruang milik jalur KA wajib izin (PP 56/2009 Pasal 59 ayat 1, Pasal 82).
NEAR_TOLL_M = 15.0
NEAR_RAIL_M = 10.0
KINDS = ("tol", "rel", "besar", "sedang", "sungai", "rel_nonaktif")
# 3.15.8: REL NONAKTIF. Paket data jalan Seranta dan ekstrak .pbf biasa hampir tidak memuat rel nonaktif (uji 21 Nov
# 2026: paket Jawa 6 ruas 'abandoned', Overpass di sekitar Tegal saja puluhan). Maka rel nonaktif dilengkapi dari:
#   1. file lokal di folder data referensi bernama *REL*NONAKTIF* / *ASET*KAI* (.kml/.kmz/.gpkg/.geojson/.shp; mis. peta
#      aset KAI dari Daop atau digitasi sendiri): SETIAP garis di dalamnya = rel nonaktif;
#   2. kueri Overpass kecil KHUSUS rel nonaktif per wilayah, di-cache 180 hari (rel nonaktif jarang berubah);
#   gagal keduanya -> dicatat 'rel nonaktif tidak dicek' (bukan diam-diam dianggap tidak ada).
# Rel LORI pabrik gula/perkebunan (Decauville, lebar 600-750 mm, usage=industrial) bukan aset KAI: pemiliknya PG/PTPN.
RAIL_INACTIVE = ("disused", "abandoned", "preserved", "razed")
LIFECYCLE_KEYS = ("disused:railway", "abandoned:railway", "razed:railway")
RELNA_RX = re.compile(r"REL[ _.-]*NON[ _.-]*AKTIF|ASET[ _.-]*KAI|KAI[ _.-]*NON[ _.-]*AKTIF", re.IGNORECASE)
RELNA_EXT = (".kml", ".kmz", ".geojson", ".json", ".gpkg", ".shp")
RELNA_CACHE_DAYS = 180
LORI_RX = re.compile(r"lor(?:i|ry)|decauville|tebu|sugar|pabrik gula|\bP\.?G\.?\b|PTPN|perkebunan|industri", re.IGNORECASE)


def _num(v):
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group(0).replace(",", ".")) if m else None


def lanes_of(t):
    n = _num(t.get("lanes"))
    f = _num(t.get("lanes:forward") or t.get("lanes_forward"))
    b = _num(t.get("lanes:backward") or t.get("lanes_backward"))
    if f is not None and b is not None:
        n = max(n or 0, f + b)
    return n


def classify(tags):
    """'tol' / 'rel' / 'besar' / 'sedang' / 'sungai' / None dari tag OSM.
    besar  = jalan nasional/arteri (trunk/primary) ATAU jalan yang lebarnya terbaca >= 4 lajur / >= 14 m;
    sedang = secondary/tertiary (kolektor/jalan provinsi-kabupaten utama) yang tidak memenuhi ambang besar."""
    t = {str(k).lower(): str(v or "").lower() for k, v in (tags or {}).items()}
    hw, rw, cons = t.get("highway", ""), t.get("railway", ""), t.get("construction", "")
    if hw == "construction" and cons in HW_TOLL:
        return "tol"
    if rw == "construction" and cons in ("rail", "light_rail", ""):
        return "rel"
    if hw in HW_TOLL or (t.get("toll") == "yes" and hw):
        return "tol"
    if rw in ("rail", "light_rail", "subway", "narrow_gauge") and t.get("tunnel", "no") in ("no", ""):
        return "rel"
    # 3.15.8: rel NONAKTIF (OSM railway=disused/abandoned/preserved): jalur KA tidak beroperasi tetapi umumnya tetap aset
    # KAI (ruang milik jalur KA). Persilangan/tiang dekat = WARNING izin pemilik aset, bukan ERROR seperti rel aktif.
    # Tag siklus hidup OSM (wiki 'Lifecycle prefix'): rel nonaktif juga sering ditulis disused:railway=rail /
    # abandoned:railway=rail / razed:railway=rail TANPA kunci railway, atau railway=razed (rel sudah dibongkar, lahan
    # umumnya tetap tercatat aset KAI).
    lc = next((t[k] for k in LIFECYCLE_KEYS if t.get(k)), "")
    if t.get("tunnel", "no") in ("no", "") and (rw in RAIL_INACTIVE or (not rw and not hw and (
            lc in ("rail", "light_rail", "narrow_gauge", "tram", "yes") or t.get("historic") == "railway"))):
        return "rel_nonaktif"
    if hw == "construction" and cons in HW_MAJOR:
        return "besar"
    if hw and hw not in ("footway", "path", "steps", "cycleway", "pedestrian", "track", "bridleway", "proposed"):
        ln, wd = lanes_of(t), _num(t.get("width"))
        if hw in HW_MAJOR or (ln is not None and ln >= BIG_LANES) or (wd is not None and wd >= BIG_WIDTH_M):
            return "besar"
        if hw in HW_MID:
            return "sedang"
        return None
    if t.get("waterway", "") in WW_RIVER and t.get("tunnel", "no") in ("no", ""):
        return "sungai"
    return None


def _label(tags):
    t = tags or {}
    nm = t.get("name") or t.get("ref") or ""
    return nm if not t.get("ref") or t.get("ref") in nm else ("%s (%s)" % (nm, t.get("ref")) if nm else t.get("ref"))


def _flag(tags, k):
    return str((tags or {}).get(k, "no") or "no").lower() not in ("no", "", "none", "0")


def _road(tags, pts):
    k = classify(tags)
    if not k or len(pts) < 2:
        return None
    t = tags or {}
    r = {"kind": k, "name": _label(t), "pts": pts, "bridge": _flag(t, "bridge"), "tunnel": _flag(t, "tunnel"),
            "building": "construction" in (str(t.get("highway", "")).lower(), str(t.get("railway", "")).lower()),
            "hw": str(t.get("highway", "") or t.get("railway", "") or t.get("waterway", "")).lower(),
            "lanes": lanes_of({str(a).lower(): b for a, b in t.items()}), "width": _num(t.get("width"))}
    if k == "rel_nonaktif":
        tl = {str(a).lower(): str(b or "") for a, b in t.items()}
        gauge = _num(tl.get("gauge"))
        r["lori"] = bool(LORI_RX.search(" ".join(tl.get(x, "") for x in ("name", "operator", "owner", "description")))
                         or tl.get("usage") == "industrial" or (gauge is not None and gauge < 1000))
        r["razed"] = tl.get("railway") == "razed" or bool(tl.get("razed:railway"))
        # 3.15.53 (arahan tim 16 Des 2026): rel nonaktif yang RELNYA MASIH TERPASANG (railway=disused/preserved,
        # disused:railway, file aset KAI) tetap alasan reject; BEKAS rel yang relnya SUDAH DIBONGKAR (OSM
        # railway=abandoned/razed, abandoned:/razed:railway, historic=railway - wiki OSM 'Key:abandoned:railway': rel
        # dan bantalan sudah diangkat) = peringatan cek citra/lapangan
        # kunci utama railway menang: railway=disused/preserved (rel masih ada) tetap rel nonaktif walau ada tag
        # abandoned:railway tambahan
        rw_ = tl.get("railway", "")
        r["bongkar"] = rw_ not in ("disused", "preserved") and (
            rw_ in ("abandoned", "razed") or bool(tl.get("abandoned:railway")) or bool(tl.get("razed:railway"))
            or (not rw_ and not tl.get("disused:railway") and tl.get("historic") == "railway"))
        r["milik"], r["pemilik"] = _milik(tl, r)
        if not r["name"]:
            r["name"] = "(tanpa nama)"
    return r


# 3.15.56 (arahan tim 16 Des 2026): kabel melintang jalur KA nonaktif = reject HANYA bila lahannya terbukti masih milik
# penyelenggara perkeretaapian (KAI, KCIC/Whoosh, LRT, MRT, KRL, Railink, DJKA ...). Bukti dari tag OSM:
#   operator/owner penyelenggara KA; usage=main/branch/freight/spur/tourism (jalur KA umum: aset negara yang dikelola
#   KAI, grondkaart); rel masih terpasang (railway=disused/preserved); file aset KAI di folder referensi.
# Bukan milik KA: rel lori PG/PTPN (usage=industrial, lebar sepur < 1000 mm), trem kota lama (di badan jalan kota),
# operator lain (mis. PLTU, pengembang). Tanpa bukti apa pun (bekas rel tanpa operator/usage) = pemilik belum terbukti.
KA_OP_RX = re.compile(r"kereta|\bKAI\b|\bKA\b|KCIC|whoosh|\bLRT\b|\bMRT\b|\bKRL\b|commuter|railink|DJKA|"
                      r"perkeretaapian|\bdaop\b|\bdivre\b|spoorweg|staatsspoor", re.IGNORECASE)
KA_USAGE = ("main", "branch", "freight", "spur", "tourism")


def _milik(tl, r):
    """-> ('ka' | 'lori' | 'trem' | 'lain' | '?', keterangan pemilik)."""
    op = (tl.get("operator") or tl.get("owner") or "").strip()
    if r.get("lori"):
        return "lori", op or "pabrik gula/perkebunan"
    if op and KA_OP_RX.search(op):
        return "ka", "operator %s" % op
    if tl.get("railway") == "tram" or any(tl.get(k) == "tram" for k in LIFECYCLE_KEYS):
        return "trem", op or "trem kota lama (badan jalan kota)"
    if op:
        return "lain", "operator %s" % op
    if tl.get("usage") in KA_USAGE:
        return "ka", "jalur KA umum (OSM usage=%s)" % tl.get("usage")
    if not r.get("bongkar"):
        return "ka", "rel masih terpasang"
    return "?", ""


def parse_overpass(js):
    """JSON Overpass ('out tags geom') -> [dict(kind, name, pts=[(lon, lat)], bridge, tunnel, building, hw, lanes, width)]"""
    out = []
    for el in (js or {}).get("elements", []):
        if el.get("type") != "way" or not el.get("geometry"):
            continue
        r = _road(el.get("tags") or {}, [(g["lon"], g["lat"]) for g in el["geometry"] if g])
        if r:
            out.append(r)
    return out


HW_PBF = ("'motorway','motorway_link','trunk','trunk_link','primary','primary_link','secondary','secondary_link',"
          "'tertiary','tertiary_link','construction'")


def pbf_where(fields):
    """Saringan layer 'lines' driver OSM GDAL. Kunci yang punya kolom sendiri (bergantung osmconf.ini versi GDAL: highway,
    waterway, kadang railway) disaring lewat kolomnya; kunci lain ada di kolom other_tags ('"kunci"=>"nilai"')."""
    f = {x.lower() for x in fields}
    w = []
    if "highway" in f:
        w.append("highway IN (%s)" % HW_PBF)
    if "waterway" in f:
        w.append("waterway IN ('river','canal')")
    for k in ("railway", "toll", "lanes", "width"):
        if k in f:
            w.append("%s IS NOT NULL" % k)
        elif "other_tags" in f:
            w.append("other_tags LIKE '%%\"%s\"=>%%'" % k)
    if "other_tags" in f:      # 3.15.8: rel nonaktif bertag siklus hidup (disused:railway=rail, historic=railway)
        w.extend("other_tags LIKE '%%\"%s\"=>%%'" % k for k in LIFECYCLE_KEYS)
        w.append("other_tags LIKE '%\"historic\"=>\"railway\"%'")
    return " OR ".join(w)


def find_pbf(ref_dir):
    if not ref_dir or not os.path.isdir(ref_dir):
        return []
    return sorted(os.path.join(ref_dir, f) for f in os.listdir(ref_dir) if f.lower().endswith(".osm.pbf"))


def pbf_package(pbf, cache_dir, feedback=None):
    """PAKET DATA JALAN LOKAL: ekstrak OSM .osm.pbf (mis. Geofabrik sulawesi-latest.osm.pbf) -> GeoPackage ringkas di
    cache (sekali; diulang hanya bila berkas .pbf berganti). Driver OSM GDAL tidak cocok dibaca langsung berulang-ulang
    untuk berkas besar (dokumentasi GDAL: impor dulu ke GeoPackage). -> path .gpkg atau None bila gagal."""
    from osgeo import gdal
    st = os.stat(pbf)
    stem = re.sub(r"[^A-Za-z0-9]+", "_", os.path.basename(pbf))[:40]
    out = os.path.join(cache_dir, "osm_paket_%s_%d_%d.gpkg" % (stem, st.st_size, int(st.st_mtime)))
    if os.path.exists(out) and os.path.getsize(out) > 0:
        return out
    os.makedirs(cache_dir, exist_ok=True)
    if feedback is not None:
        feedback.pushInfo("Menyiapkan paket data jalan lokal dari %s (%.0f MB) - sekali saja, bisa beberapa menit ..."
                          % (os.path.basename(pbf), st.st_size / 1e6))
    tmp = out + ".tmp.gpkg"
    try:
        if os.path.exists(tmp):
            os.remove(tmp)
        gdal.SetConfigOption("OSM_MAX_TMPFILE_SIZE", "1024")
        src = gdal.OpenEx(pbf, gdal.OF_VECTOR)
        lyr = src.GetLayerByName("lines") if src is not None else None
        if lyr is None:
            return None
        defn = lyr.GetLayerDefn()
        where = pbf_where([defn.GetFieldDefn(i).GetName() for i in range(defn.GetFieldCount())])
        src = None
        ds = gdal.VectorTranslate(tmp, pbf, format="GPKG", layers=["lines"], where=where, layerName="jalan_osm",
                                  layerCreationOptions=["SPATIAL_INDEX=YES"])
        if ds is None:
            return None
        ds = None
        os.replace(tmp, out)
        return out
    except Exception as e:
        _log.note(e)
        return None


# ---- 3.15.0: PAKET DATA JALAN SERANTA (sumber utama, cepat) ------------------------------------------------------
# Server Overpass publik sering sibuk/menolak (uji lapangan 10 Nov 2026: 2 dari 6 cluster 'tidak dicek'). Paket ini dibuat
# bulanan oleh alur kerja GitHub 'data-jalan' dari ekstrak Geofabrik per pulau (jalan tol, nasional/provinsi/kolektor,
# rel, sungai/kanal saja), diunduh SEKALI per pulau ke cache lalu dibaca seketika tanpa internet. Sesuai anjuran
# kebijakan Overpass ("use extracts if you need a lot of data"). Data (c) OpenStreetMap contributors, ODbL.
PKG_BASE = "https://github.com/jetstimo/seranta/releases/download/data-jalan/"
PKG_INDEX_DAYS = 7          # indeks dicek ulang paling sering seminggu sekali
PKG_REQ_TIMEOUT_MS = 20000  # tanpa byte selama 20 detik -> batal


def _pkg_dir(cache_dir):
    return os.path.join(cache_dir, "paket_jalan")


def _pkg_index(cache_dir, feedback=None):
    """indeks.json paket (dari cache; diperbarui dari GitHub bila lebih tua dari PKG_INDEX_DAYS). -> dict atau None."""
    d = _pkg_dir(cache_dir)
    p = os.path.join(d, "indeks.json")
    old = None
    try:
        with open(p, encoding="utf-8") as fh:
            old = json.load(fh)
        if time.time() - os.path.getmtime(p) < PKG_INDEX_DAYS * 86400:
            return old
    except Exception:
        old = None
    st = _state(cache_dir)
    if time.time() < st["rest"].get("paket", 0):
        return old
    try:
        code, raw = _http(PKG_BASE + "indeks.json", None, feedback, 10000)
        if code == 200 and raw.lstrip().startswith(b"{"):
            js = json.loads(raw.decode("utf-8"))
            if js.get("paket"):
                os.makedirs(d, exist_ok=True)
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps(js))
                return js
    except Exception as e:
        _log.note(e)
    _state(cache_dir, lambda s_: s_["rest"].__setitem__("paket", time.time() + REST_BUSY_S))
    return old


def _pkg_hit(item, bbox):
    b = item.get("bbox") or [0, 0, 0, 0]
    if b[2] < bbox[0] or b[0] > bbox[2] or b[3] < bbox[1] or b[1] > bbox[3]:
        return False
    cells = item.get("sel")
    if not cells:
        return True
    want = {"%d_%d" % (x, y) for x in range(int(math.floor(bbox[0])), int(math.floor(bbox[2])) + 1)
            for y in range(int(math.floor(bbox[1])), int(math.floor(bbox[3])) + 1)}
    return bool(want & set(cells))


def package(bbox, cache_dir, feedback=None):
    """Berkas paket data jalan (GeoPackage per pulau) yang mencakup bbox; diunduh bila belum ada / ada versi baru.
    -> ([path], keterangan) ; daftar kosong bila paket belum bisa dipakai (offline dan belum pernah diunduh)."""
    import hashlib
    if not cache_dir:
        return [], ""
    idx = _pkg_index(cache_dir, feedback)
    if not idx:
        return [], ""
    d = _pkg_dir(cache_dir)
    out = []
    for it in idx.get("paket", []):
        if not _pkg_hit(it, bbox):
            continue
        fn = os.path.basename(str(it.get("file", "")))
        if not fn.endswith((".gpkg", ".gpkg.zip")):
            continue
        p = os.path.join(d, fn[:-4] if fn.endswith(".zip") else fn)
        mark = p + ".sha256"
        have = None
        try:
            with open(mark, encoding="utf-8") as fh:
                have = fh.read().strip()
        except Exception:
            have = None
        if os.path.exists(p) and have == it.get("sha256"):
            out.append(p)
            continue
        if time.time() < _state(cache_dir)["rest"].get("paket", 0):
            if os.path.exists(p):
                out.append(p)       # versi lama masih dipakai
            continue
        if feedback is not None:
            feedback.pushInfo("Mengunduh paket data jalan %s (%.0f MB) - sekali saja, lalu dipakai tanpa internet ..."
                              % (fn, (it.get("bytes") or 0) / 1e6))
        ok = False
        try:
            code, raw = _http(PKG_BASE + fn, None, feedback, PKG_REQ_TIMEOUT_MS)
            if code == 200 and raw and hashlib.sha256(raw).hexdigest() == it.get("sha256"):
                os.makedirs(d, exist_ok=True)
                if fn.endswith(".zip"):
                    import io
                    import zipfile
                    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                        data = zf.read(os.path.basename(p))      # hanya anggota bernama paket itu sendiri
                else:
                    data = raw
                with open(p + ".part", "wb") as fh:
                    fh.write(data)
                os.replace(p + ".part", p)
                with open(mark, "w", encoding="utf-8") as fh:
                    fh.write(it.get("sha256"))
                ok = True
        except Exception as e:
            _log.note(e)
        if ok or os.path.exists(p):
            out.append(p)
        if not ok:
            _state(cache_dir, lambda s_: s_["rest"].__setitem__("paket", time.time() + REST_BUSY_S))
    return out, "paket data jalan Seranta %s (data per %s; %s)" % (
        ", ".join(os.path.basename(x) for x in out), idx.get("dibuat", "?"), ATTRIBUTION)


def _cache_pbf(cache_dir):
    """3.15.10: ekstrak Geofabrik di <cache>\\pbf (lokal, tidak ikut sinkron OneDrive) - dipakai juga oleh akses_drop."""
    return find_pbf(os.path.join(cache_dir, "pbf")) if cache_dir else []


def find_local(ref_dir, cache_dir=None, feedback=None):
    """Data jalan lokal di folder data referensi: *OSM*.geojson/.gpkg/.shp, dan paket dari ekstrak *.osm.pbf."""
    if not ref_dir or not os.path.isdir(ref_dir):
        return []
    out = sorted(os.path.join(ref_dir, f) for f in os.listdir(ref_dir)
                 if LOCAL_RX.search(f) and f.lower().endswith(LOCAL_EXT) and not f.startswith("~$")
                 and not RELNA_RX.search(f))
    if cache_dir:
        for p in find_pbf(ref_dir) + _cache_pbf(cache_dir):
            g = pbf_package(p, cache_dir, feedback)
            if g:
                out.append(g)
    return out


def find_relna(ref_dir):
    """3.15.8: file rel nonaktif / aset KAI di folder data referensi (*REL*NONAKTIF*, *ASET*KAI*)."""
    if not ref_dir or not os.path.isdir(ref_dir):
        return []
    return sorted(os.path.join(ref_dir, f) for f in os.listdir(ref_dir)
                  if RELNA_RX.search(f) and f.lower().endswith(RELNA_EXT) and not f.startswith("~$"))


def load_local(paths, bbox, all_relna=False):
    """File OSM lokal (OGR) -> daftar jalan dalam bbox (xmin, ymin, xmax, ymax). all_relna=True: setiap garis tanpa tag
    rel aktif dianggap rel nonaktif (file aset KAI / digitasi sendiri)."""
    from osgeo import ogr
    out = []
    for p in paths:
        ds = ogr.Open(("/vsizip/" + p) if p.lower().endswith(".kmz") else p)
        if ds is None and p.lower().endswith(".kmz"):
            ds = ogr.Open(p)
        if ds is None:
            continue
        for li in range(ds.GetLayerCount()):
            lyr = ds.GetLayer(li)
            lyr.SetSpatialFilterRect(*bbox)
            names = [lyr.GetLayerDefn().GetFieldDefn(i).GetName() for i in range(lyr.GetLayerDefn().GetFieldCount())]
            for f in lyr:
                tags = {n.lower(): f.GetField(n) for n in names if f.GetField(n) is not None}
                if "other_tags" in tags:      # ekspor GDAL OSM: '"toll"=>"yes","ref"=>"..."'
                    tags.update({a.lower(): b for a, b in re.findall(r'"([^"]+)"=>"([^"]*)"', str(tags["other_tags"]))})
                g = f.GetGeometryRef()
                if g is not None and all_relna and classify(tags) not in ("rel", "rel_nonaktif"):
                    if "LINE" not in g.GetGeometryName().upper():
                        continue
                    tags = {"railway": "disused", "name": tags.get("name") or tags.get("nama") or "",
                            "description": tags.get("description") or ""}
                if all_relna and not (tags.get("operator") or tags.get("owner")):
                    # 3.15.56: garis di file aset KAI = bukti lahan milik KAI
                    tags["operator"] = "aset KAI (file %s)" % os.path.basename(p)
                if g is None or not classify(tags):
                    continue
                gs = [g.GetGeometryRef(i) for i in range(g.GetGeometryCount())] if g.GetGeometryCount() and \
                    ogr.GT_Flatten(g.GetGeometryType()) != ogr.wkbLineString else [g]
                for part in gs:
                    r = _road(tags, [(part.GetX(i), part.GetY(i)) for i in range(part.GetPointCount())])
                    if r:
                        out.append(r)
        ds = None
    return out


# ---- 3.15.0: kecepatan ------------------------------------------------------------------------------------------
# Sebelumnya tiap server ditunggu sampai batas bawaan QGIS (60 detik) pada SETIAP cluster. Sekarang:
#   1. hasil diingat di memori selama sesi QGIS dan di cache disk 30 hari; cache dipakai bila kotaknya MENCAKUP wilayah
#      cluster, dan kotak unduhan dibulatkan ke petak 0,01 derajat (+-1,1 km) sehingga cluster bertetangga dalam satu
#      batch memakai unduhan yang sama;
#   2. server dicoba berurutan mulai dari yang terakhir berhasil; tiap server dibatasi SERVER_LIMIT_S (server Overpass
#      bisa mengantrekan kueri sampai 15 detik sebelum menjalankannya), seluruh percobaan TOTAL_LIMIT_S;
#   3. pemutus sirkuit: server yang menolak (406/429) diistirahatkan REST_BLOCK_S, yang sibuk/diam (504/timeout)
#      REST_BUSY_S, disimpan di cache sehingga cluster & sesi berikutnya langsung melewatinya;
#   4. semua server gagal -> cache kedaluwarsa dipakai (diberi tanggal), dan kegagalan diingat FAIL_MEMO_S (di memori
#      dan di cache, jadi berlaku juga setelah QGIS dibuka ulang) sehingga batch tidak menunggu di setiap cluster.
GRID_DEG = 0.01
REQ_TIMEOUT_MS = 15000
SERVER_LIMIT_S = 20.0      # antrean server Overpass <= 15 detik + waktu kueri kecil
TOTAL_LIMIT_S = 35.0       # batas seluruh percobaan untuk satu cluster
REST_BLOCK_S = 6 * 3600
REST_BUSY_S = 1800
FAIL_MEMO_S = 1800
_MEMO = {}            # kotak -> (waktu, js, sumber)
_FAIL = {"t": 0.0, "why": ""}
_FAIL_ISO = {}      # 3.15.48: memo gagal/istirahat server khusus kueri terpisah (data bangunan), per sesi
_JOBS = []
# 3.15.48: osm_bangunan = denah bangunan untuk panjang drop realistis (drop_bebas.py)
_CACHE_RX = re.compile(r"^(osm_jalan|osm_relna|osm_lokal|osm_bangunan)_(m?[\d.]+)_(m?[\d.]+)_(m?[\d.]+)_(m?[\d.]+)\.json$")


def _cache_path(cache_dir, bbox, prefix="osm_jalan"):
    key = "_".join("%.3f" % v for v in bbox)
    return os.path.join(cache_dir, "%s_%s.json" % (prefix, key.replace("-", "m")))


def _covers(big, small):
    return big[0] <= small[0] + 1e-9 and big[1] <= small[1] + 1e-9 and big[2] >= small[2] - 1e-9 and big[3] >= small[3] - 1e-9


def _cache_find(cache_dir, bbox, stale=False, prefix="osm_jalan", days=CACHE_DAYS):
    """Berkas cache yang kotaknya mencakup bbox -> (js, waktu_berkas, kotak) atau None. stale=True: juga yang sudah
    lewat CACHE_DAYS (dipakai hanya bila semua server gagal)."""
    if not cache_dir or not os.path.isdir(cache_dir):
        return None
    now = time.time()
    for fn in os.listdir(cache_dir):
        m = _CACHE_RX.match(fn)
        if not m or m.group(1) != prefix:
            continue
        try:
            box = tuple(float(g.replace("m", "-")) for g in m.groups()[1:])
        except ValueError:
            continue
        p = os.path.join(cache_dir, fn)
        if not _covers(box, bbox) or (not stale and now - os.path.getmtime(p) >= days * 86400):
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                js = json.load(fh)
            if js.get("seranta_v", 0) >= 2 and not js.get("error"):     # 3.15.48: cache jawaban 'banned' diabaikan
                return js, os.path.getmtime(p), box
        except Exception as e:
            _log.note(e)
    return None


def _clip(roads, bbox):
    """Hanya jalan yang kotaknya menyentuh bbox (cache bisa lebih luas dari wilayah cluster)."""
    out = []
    for r in roads:
        xs = [p[0] for p in r["pts"]]
        ys = [p[1] for p in r["pts"]]
        if max(xs) >= bbox[0] and min(xs) <= bbox[2] and max(ys) >= bbox[1] and min(ys) <= bbox[3]:
            out.append(r)
    return out


def _state(cache_dir, update=None):
    """Keadaan server di cache: {'good': host terakhir berhasil, 'rest': {host: istirahat_sampai}}."""
    st = {"good": None, "rest": {}, "fail_t": 0.0, "fail_why": "", "relna_fail": {}, "iso_fail": {}}
    if not cache_dir:
        return st
    p = os.path.join(cache_dir, "osm_server.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as fh:
                got = json.load(fh)
            st["good"] = got.get("good")
            st["rest"] = {k: float(v) for k, v in (got.get("rest") or {}).items() if float(v) > time.time()}
            st["fail_t"], st["fail_why"] = float(got.get("fail_t") or 0), str(got.get("fail_why") or "")
            st["relna_fail"] = {k: float(v) for k, v in (got.get("relna_fail") or {}).items()
                                if time.time() - float(v) < FAIL_MEMO_S}
            # 3.15.48: kegagalan kueri terpisah (data bangunan): {prefix: [waktu, alasan]}, tidak memengaruhi fail_t
            st["iso_fail"] = {k: [float(v[0]), str(v[1])] for k, v in (got.get("iso_fail") or {}).items()
                              if time.time() - float(v[0]) < FAIL_MEMO_S}
        except Exception as e:      # berkas keadaan rusak -> mulai dari keadaan kosong
            _log.note(e)
    if update:
        update(st)
        try:
            os.makedirs(cache_dir, exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(st, fh)
        except Exception as e:
            _log.note(e)
    return st


def _user_agent():
    try:
        from .buat_input_desain import __version__ as v
    except Exception:
        v = "3"
    return ("Seranta/%s (QGIS plugin, FTTH survey QC; https://github.com/jetstimo/seranta)" % v).encode("ascii", "replace")


def _http(url, post=None, feedback=None, timeout_ms=REQ_TIMEOUT_MS):
    """Permintaan HTTP lewat jaringan QGIS (ikut setelan proxy QGIS). -> (kode_status, bytes) atau (None, pesan galat)."""
    from qgis.core import QgsBlockingNetworkRequest
    from qgis.PyQt.QtCore import QUrl, QByteArray
    from qgis.PyQt.QtNetwork import QNetworkRequest
    req = QNetworkRequest(QUrl(url))
    # QGIS menimpa User-Agent dengan "Mozilla/5.0 QGIS/<versi>" (QgsNetworkAccessManager), jadi aplikasi diidentifikasi
    # juga lewat Referer - kebijakan Overpass menerima "User-Agent or Referer headers that uniquely identify your app".
    req.setRawHeader(b"User-Agent", _user_agent())
    req.setRawHeader(b"Referer", b"https://github.com/jetstimo/seranta")
    req.setRawHeader(b"Accept", b"application/json, */*")
    try:
        req.setTransferTimeout(int(timeout_ms))      # Qt >= 5.15: batalkan bila server diam
    except Exception as e:
        _log.note(e)
    # enum Qt5/Qt6: di Qt6 anggota enum ada di dalam kelas enumnya (KnownHeaders, Attribute, ErrorCode)
    hdr = getattr(QNetworkRequest, "KnownHeaders", QNetworkRequest)
    att = getattr(QNetworkRequest, "Attribute", QNetworkRequest)
    no_err = getattr(getattr(QgsBlockingNetworkRequest, "ErrorCode", QgsBlockingNetworkRequest), "NoError")
    br = QgsBlockingNetworkRequest()
    if post is not None:
        req.setHeader(getattr(hdr, "ContentTypeHeader"), "application/x-www-form-urlencoded")
        err = br.post(req, QByteArray(post), True, feedback)
    else:
        err = br.get(req, True, feedback)
    rep = br.reply()
    try:
        code = rep.attribute(getattr(att, "HttpStatusCodeAttribute"))
    except Exception:
        code = None
    raw = bytes(rep.content()) if rep is not None else b""
    if err != no_err and not raw:
        return None, (br.errorMessage() or "galat jaringan")[:120]
    return (int(code) if code else (200 if err == no_err else 0)), raw


def _ask(url, body, timeout_ms=REQ_TIMEOUT_MS):
    """Satu server Overpass -> (js, None, None) atau (None, alasan, jenis); jenis: 'block' (406/429/403: klien ditolak)
    atau 'busy' (504/timeout/galat lain)."""
    host = url.split("/")[2]
    try:
        code, raw = _http(url, body, None, timeout_ms)
        if code is None or not raw:
            return None, "%s: %s" % (host, raw if code is None else "tidak menjawab"), "busy"
        if code in (403, 406, 429):
            return None, "%s: HTTP %s (permintaan ditolak/terlalu sering)" % (host, code), "block"
        if code != 200 or not raw.lstrip().startswith(b"{"):
            return None, "%s: HTTP %s" % (host, code), "busy"
        js = json.loads(raw.decode("utf-8"))
        # 3.15.48: server bisa menolak klien dengan HTTP 200 + {"error": "... banned ..."} dan elements kosong. Dulu dianggap
        # berhasil -> cache kosong tersimpan, server cadangan tidak dicoba, cek jalan/bangunan diam-diam tanpa data.
        if js.get("error"):
            return None, "%s: %s" % (host, str(js["error"])[:80]), "block"
        # Overpass bisa membatalkan kueri dengan HTTP 200 + 'remark: runtime error ...' (waktu/memori habis)
        if "remark" in js and "error" in str(js.get("remark", "")).lower():
            return None, "%s: %s" % (host, str(js["remark"])[:60]), "busy"
        return js, None, None
    except Exception as e:
        return None, "%s: %s" % (host, str(e)[:60]), "busy"


def _one(url, body, feedback=None, limit_s=SERVER_LIMIT_S, timeout_ms=REQ_TIMEOUT_MS):
    """Jalankan _ask di thread Qt dengan batas SERVER_LIMIT_S (QGIS tetap bisa dibatalkan)."""
    import queue
    from qgis.PyQt.QtCore import QThread
    q = queue.Queue()

    class _Job(QThread):          # QThread (bukan thread Python biasa): pewaktu jaringan Qt butuh thread Qt
        def run(self):
            q.put(_ask(url, body, timeout_ms))
    j = _Job()
    _JOBS[:] = [o for o in _JOBS if o.isRunning()] + [j]     # simpan acuan sampai thread selesai
    j.start()
    t0 = time.time()
    while time.time() - t0 < limit_s:
        if feedback is not None and feedback.isCanceled():
            return None, "dibatalkan", "cancel"
        try:
            return q.get(timeout=0.2)
        except queue.Empty:
            continue
    return None, "%s: tidak menjawab dalam %.0f detik" % (url.split("/")[2], limit_s), "busy"


def overpass_query(b, timeout_s=25):
    """Kueri Overpass ringkas: [bbox] global, [timeout]/[maxsize] kecil (lebih mudah diterima server sibuk), satu regex
    ber-jangkar per kunci, 'out tags geom qt' (koordinat langsung di tiap way, tanpa rekursi node, tanpa pengurutan).
    Jalan tol, nasional/provinsi/kolektor (+ yang bertag lanes/width), rel, sungai/kanal di kotak b."""
    return ('[out:json][timeout:%d][maxsize:67108864][bbox:%f,%f,%f,%f];('
            'way[highway~"^(motorway|trunk|primary|secondary|tertiary)(_link)?$"];way[highway][lanes];way[highway][width];'
            'way[highway=construction];way[railway~"^(rail|light_rail|narrow_gauge|construction|disused|abandoned|preserved|razed)$"];'
            'way["disused:railway"];way["abandoned:railway"];way["razed:railway"];way[historic=railway];'
            'way[waterway~"^(river|canal)$"];);out tags geom qt;' % (timeout_s, b[1], b[0], b[3], b[2]))


def relna_query(b, timeout_s=25):
    """3.15.8: kueri Overpass KHUSUS rel nonaktif (kecil: hanya beberapa puluh ruas per wilayah)."""
    return ('[out:json][timeout:%d][maxsize:16777216][bbox:%f,%f,%f,%f];(way[railway~"^(disused|abandoned|preserved|razed)$"];'
            'way["disused:railway"];way["abandoned:railway"];way["razed:railway"];way[historic=railway];);'
            'out tags geom qt;' % (timeout_s, b[1], b[0], b[3], b[2]))


def _src_label(js, how):
    ts = str(((js or {}).get("osm3s") or {}).get("timestamp_osm_base", ""))[:10]
    return "OpenStreetMap (%s%s; %s)" % (how, (", data per %s" % ts) if ts else "", ATTRIBUTION)


def fetch(bbox, cache_dir, feedback=None, timeout_s=25, prefix="osm_jalan", days=CACHE_DAYS, query=None, parser=None,
          keep=None, limit_s=None, isolate=False):
    """Jalan/rel/sungai di kotak bbox dari OpenStreetMap: memori -> cache disk -> server Overpass (berurutan, dengan
    pemutus sirkuit) -> cache kedaluwarsa. -> (daftar jalan, keterangan sumber) atau (None, alasan).
    prefix/days/query: 3.15.8 dipakai juga untuk kueri khusus rel nonaktif (fetch_relna)."""
    query = query or overpass_query
    parse = parser or parse_overpass      # 3.15.10: jalan lokal (akses_drop) memakai pengurai & penyaring sendiri
    keep = keep or classify
    g = GRID_DEG
    b = (math.floor(bbox[0] / g) * g, math.floor(bbox[1] / g) * g, math.ceil(bbox[2] / g) * g, math.ceil(bbox[3] / g) * g)
    b = tuple(round(v, 6) for v in b)
    now = time.time()
    for (pf_, box), (t_, js_, src_) in list(_MEMO.items()):
        if pf_ == prefix and _covers(box, bbox) and now - t_ < days * 86400:
            return _clip(parse(js_), bbox), src_
    hit = _cache_find(cache_dir, bbox, prefix=prefix, days=days)
    if hit:
        js, mt, box = hit
        src = _src_label(js, "cache %s" % time.strftime("%d-%m-%Y", time.localtime(mt)))
        _MEMO[(prefix, box)] = (mt, js, src)
        return _clip(parse(js), bbox), src

    def stale(why):
        old = _cache_find(cache_dir, bbox, stale=True, prefix=prefix, days=days)
        if old:
            js, mt, _box = old
            return _clip(parse(js), bbox), _src_label(
                js, "cache LAMA %s, server tidak terjangkau" % time.strftime("%d-%m-%Y", time.localtime(mt)))
        return None, why
    st = _state(cache_dir)
    # 3.15.48: isolate=True (data bangunan): hanya MEMBACA keadaan server bersama; kegagalan/istirahat server dicatat di
    # memo sendiri, jadi kegagalan data bangunan tidak pernah membuat cek jalan/rel/gang 'tidak dicek'. Sebaliknya
    # kegagalan jalan/rel/gang tetap dihormati (server yang sama tidak dibebani lagi).
    fm = _FAIL_ISO.setdefault(prefix, {"t": 0.0, "why": "", "rest": {}}) if isolate else _FAIL
    if isolate:
        st["rest"] = dict(st["rest"], **{h_: t_ for h_, t_ in fm["rest"].items() if t_ > now})
        if prefix in st["iso_fail"] and st["iso_fail"][prefix][0] > fm["t"]:
            fm.update(t=st["iso_fail"][prefix][0], why=st["iso_fail"][prefix][1])
    elif st["fail_t"] > _FAIL["t"]:
        _FAIL.update(t=st["fail_t"], why=st["fail_why"])
    for f_ in ((fm, _FAIL) if isolate else (fm,)):
        if 0 <= now - f_["t"] < FAIL_MEMO_S:
            return stale("%s (dicoba %d menit lalu; dicoba lagi otomatis setelah %d menit)" % (
                f_["why"], int((now - f_["t"]) / 60), FAIL_MEMO_S // 60))
    try:
        from qgis.PyQt.QtCore import QUrl
    except Exception as e:
        return None, "modul jaringan QGIS tidak tersedia (%s)" % e
    body = b"data=" + bytes(QUrl.toPercentEncoding(query(b, timeout_s)))
    hosts = sorted(OVERPASS, key=lambda u: 0 if u.split("/")[2] == st["good"] else 1)
    js, name, fails, t0 = None, None, [], time.time()
    # 3.15.48: limit_s = batas tunggu total yang lebih pendek (data bangunan: proses tidak boleh lama saat server sibuk)
    tot_lim = min(TOTAL_LIMIT_S, float(limit_s)) if limit_s else TOTAL_LIMIT_S
    for url in hosts:
        host = url.split("/")[2]
        if time.time() - t0 > tot_lim - 3:
            fails.append("%s: dilewati (batas waktu %d detik)" % (host, tot_lim))
            continue
        if host in st["rest"]:
            fails.append("%s: diistirahatkan %d menit lagi" % (host, max(1, int((st["rest"][host] - now) / 60))))
            continue
        lim_h = min(SERVER_LIMIT_S, max(3.0, tot_lim - (time.time() - t0)))
        if limit_s:     # 3.15.48: batas per permintaan ikut dipendekkan (Seranta Web: permintaan sinkron, tanpa thread)
            js, why, kind = _one(url, body, feedback, lim_h, timeout_ms=int(lim_h * 1000))
        else:
            js, why, kind = _one(url, body, feedback, lim_h)
        if js is not None:
            name = host
            break
        fails.append(why)
        if kind == "cancel":
            return None, "dibatalkan"
        rest = REST_BLOCK_S if kind == "block" else REST_BUSY_S
        if isolate:
            fm["rest"][host] = time.time() + rest
        else:
            _state(cache_dir, lambda s_, h_=host, r_=rest: s_["rest"].__setitem__(h_, time.time() + r_))
    if js is None:
        why = ("OpenStreetMap tidak terjangkau (offline / server publik sibuk atau menolak): %s. Untuk pemakaian rutin, "
               "taruh paket data jalan lokal (*OSM*.gpkg atau ekstrak Geofabrik *.osm.pbf) di folder data referensi"
               % "; ".join(str(t) for t in fails)[:200])
        fm.update(t=time.time(), why=why)
        if not isolate:
            _state(cache_dir, lambda s_: s_.update(fail_t=_FAIL["t"], fail_why=why))
        else:
            _state(cache_dir, lambda s_: s_["iso_fail"].__setitem__(prefix, [fm["t"], why]))
        return stale(why)
    fm["t"] = 0.0
    js["elements"] = [e for e in js.get("elements", []) if keep(e.get("tags") or {})]
    js["seranta_v"] = 2
    src = _src_label(js, "%s, %s" % (name, time.strftime("%d-%m-%Y")))
    _MEMO[(prefix, b)] = (time.time(), js, src)
    if not isolate:
        _state(cache_dir, lambda s_: s_.update(good=name, fail_t=0.0, fail_why=""))
    elif prefix in st["iso_fail"]:
        _state(cache_dir, lambda s_: s_["iso_fail"].pop(prefix, None))
    if cache_dir:
        try:
            os.makedirs(cache_dir, exist_ok=True)
            with open(_cache_path(cache_dir, b, prefix), "w", encoding="utf-8") as fh:
                fh.write(json.dumps(js))
        except Exception as e:
            _log.note(e)
    return _clip(parse(js), bbox), src


def _same_line(a, b):
    def k(r):
        return {(round(p[0], 4), round(p[1], 4)) for p in r["pts"]}
    ka, kb = k(a), k(b)
    return bool(ka) and len(ka & kb) >= 0.8 * min(len(ka), len(kb))


# 3.15.8: rel nonaktif SATU KALI PER PULAU. Server Overpass publik sering sibuk (uji 21 Nov 2026 di QGIS: ketiganya
# 504/tidak menjawab dalam 20 detik per cluster), tetapi satu kueri rel nonaktif seluruh Jawa selesai +-66 detik
# (2.222 ruas, 3 MB). Hasil per pulau disimpan 180 hari lalu dipakai semua cluster tanpa internet: satu permintaan per
# pulau per enam bulan (sesuai kebijakan Overpass: cache, tanpa permintaan berulang). Pulau tanpa jalur KA -> kueri per
# wilayah cluster (kecil). Kotak: (xmin, ymin, xmax, ymax).
RELNA_ISLANDS = (("jawa", (105.0, -9.0, 115.0, -5.8)), ("sumatra", (95.0, -6.0, 106.2, 6.0)),
                 ("sulawesi", (118.7, -6.0, 125.5, 2.0)))
RELNA_ISLAND_WAIT_S = 150.0     # satu server (uji: Jawa 57-66 detik)
RELNA_ISLAND_TOTAL_S = 150.0    # semua server bersama-sama
_RELNA_FAIL = {}
_RELNA_MEMO = {}       # path cache pulau -> (mtime, json, daftar ruas terurai)


def _island_of(bbox):
    for nm, b in RELNA_ISLANDS:
        if _covers(b, bbox):
            return nm, b
    return None, None


def relna_island(bbox, cache_dir, feedback=None):
    """Rel nonaktif satu pulau (cache 180 hari; unduh sekali bila belum ada). -> (daftar, sumber) atau (None, alasan);
    (None, None) bila bbox tidak di pulau berjalur KA."""
    nm, ib = _island_of(bbox)
    if not nm or not cache_dir:
        return None, None
    p = os.path.join(cache_dir, "osm_relna_pulau_%s.json" % nm)
    old = None
    try:
        mt = os.path.getmtime(p)
        memo = _RELNA_MEMO.get(p)
        if memo and memo[0] == mt:          # 3.15.8: dibaca & diurai sekali per sesi, bukan per cluster
            old, roads_all = memo[1], memo[2]
        else:
            with open(p, encoding="utf-8") as fh:
                old = json.load(fh)
            roads_all = parse_overpass(old)
            _RELNA_MEMO[p] = (mt, old, roads_all)
        if time.time() - mt < RELNA_CACHE_DAYS * 86400:
            return _clip(roads_all, bbox), _src_label(old, "rel nonaktif pulau %s, cache %s" % (
                nm, time.strftime("%d-%m-%Y", time.localtime(mt))))
    except Exception:
        old = None
    st0 = _state(cache_dir)
    last_fail = max(_RELNA_FAIL.get(nm, 0), float(st0.get("relna_fail", {}).get(nm, 0) or 0))
    if 0 <= time.time() - last_fail < FAIL_MEMO_S:
        why = "unduhan rel nonaktif pulau %s gagal %d menit lalu (dicoba lagi otomatis setelah %d menit)" % (
            nm, int((time.time() - last_fail) / 60), FAIL_MEMO_S // 60)
    else:
        try:
            from qgis.PyQt.QtCore import QUrl
        except Exception as e:
            return None, "modul jaringan QGIS tidak tersedia (%s)" % e
        if feedback is not None:
            feedback.pushInfo("Mengunduh data rel KA nonaktif pulau %s dari OpenStreetMap (sekali per 180 hari, +-1-3 "
                              "menit) ..." % nm)
        q = relna_query((ib[0], ib[1], ib[2], ib[3]), 180).replace("[maxsize:16777216]", "[maxsize:268435456]")
        body = b"data=" + bytes(QUrl.toPercentEncoding(q))
        st = st0
        fails, t0 = [], time.time()
        for url in sorted(OVERPASS, key=lambda u: 0 if u.split("/")[2] == st["good"] else 1):
            host = url.split("/")[2]
            if host in st["rest"]:
                fails.append("%s: diistirahatkan" % host)
                continue
            left = RELNA_ISLAND_TOTAL_S - (time.time() - t0)
            if left < 20:          # batas waktu seluruh percobaan: proses QC tidak tertahan lama oleh server sibuk
                fails.append("%s: dilewati (batas %d detik)" % (host, RELNA_ISLAND_TOTAL_S))
                continue
            wait = min(RELNA_ISLAND_WAIT_S, left)
            js, why_, kind = _one(url, body, feedback, wait, int(wait * 1000))
            if kind == "cancel":
                return None, "dibatalkan"
            if js is not None:
                js["elements"] = [e for e in js.get("elements", []) if classify(e.get("tags") or {}) == "rel_nonaktif"]
                js["seranta_v"] = 2
                try:
                    os.makedirs(cache_dir, exist_ok=True)
                    with open(p + ".part", "w", encoding="utf-8") as fh:
                        fh.write(json.dumps(js))
                    os.replace(p + ".part", p)
                except Exception as e:
                    _log.note(e)
                _state(cache_dir, lambda s_, h_=host: s_.update(good=h_))
                return _clip(parse_overpass(js), bbox), _src_label(js, "rel nonaktif pulau %s, %s, %s" % (
                    nm, host, time.strftime("%d-%m-%Y")))
            fails.append(why_)
            if kind == "block":
                _state(cache_dir, lambda s_, h_=host: s_["rest"].__setitem__(h_, time.time() + REST_BLOCK_S))
        _RELNA_FAIL[nm] = time.time()
        _state(cache_dir, lambda s_: s_.setdefault("relna_fail", {}).__setitem__(nm, _RELNA_FAIL[nm]))
        why = "; ".join(str(f) for f in fails)[:160]
    if old:
        return _clip(parse_overpass(old), bbox), _src_label(old, "rel nonaktif pulau %s, cache LAMA" % nm)
    return None, why


# 3.15.49: rel nonaktif SELURUH INDONESIA dibundel di mesin (assets/rel_nonaktif_osm.json.gz, +-0,5 MB, ekstrak OSM
# Geofabrik; diperbarui tiap rilis). Sama persis di plugin QGIS, Simpul dan Seranta Web, tanpa server Overpass (uji 14 Des
# 2026: Jawa 2.214 ruas / 3.922 km vs unduhan Overpass 2.231 / 3.934 km; Sulawesi 9 = 9; selisih Sumatra = ruas di
# Malaysia/Singapura yang ikut kotak pulau). Overpass per pulau/wilayah hanya cadangan bila berkas bundel tidak ada.
RELNA_BUNDEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "rel_nonaktif_osm.json.gz")
RELNA_BUNDEL_BBOX = (94.0, -11.5, 141.5, 6.5)       # wilayah Indonesia yang dicakup ekstrak
_RELNA_BUNDEL = []


def relna_bundel(bbox):
    """Rel nonaktif dari data bundel -> (daftar, sumber) atau (None, None) bila tidak ada / di luar Indonesia."""
    if not _covers(RELNA_BUNDEL_BBOX, bbox):
        return None, None
    if not _RELNA_BUNDEL:
        try:
            import gzip
            with gzip.open(RELNA_BUNDEL, "rt", encoding="utf-8") as fh:
                js = json.load(fh)
            _RELNA_BUNDEL.append((parse_overpass(js), str(js.get("sumber") or "ekstrak OSM")))
        except (OSError, ValueError) as e:
            _log.note(e)
            return None, None
    rr, sb = _RELNA_BUNDEL[0]
    return _clip(rr, bbox), "rel nonaktif OpenStreetMap (data bundel Seranta, %s)" % sb


def add_relna(roads, bbox, cache_dir, ref_dir=None, feedback=None):
    """3.15.8: lengkapi daftar jalan dengan REL NONAKTIF dari file aset KAI lokal, data rel nonaktif bundel nasional
    (3.15.49), atau - cadangan - data per pulau (cache 180 hari) / kueri Overpass khusus wilayah cluster.
    -> (daftar jalan, keterangan sumber rel nonaktif, dicek)."""
    roads = list(roads or [])
    have = [r for r in roads if r["kind"] == "rel_nonaktif"]
    got, srcs, ok = [], [], False
    loc = find_relna(ref_dir)
    if loc:
        got += load_local(loc, bbox, all_relna=True)
        srcs.append("file %s" % ", ".join(os.path.basename(x) for x in loc[:2]))
        ok = True
    js_roads, why = relna_bundel(bbox)
    if js_roads is None:
        js_roads, why = relna_island(bbox, cache_dir, feedback)
    if js_roads is None:      # bukan pulau berjalur KA / unduhan pulau gagal: kueri kecil per wilayah cluster
        js_roads, why = fetch(bbox, cache_dir, feedback, prefix="osm_relna", days=RELNA_CACHE_DAYS, query=relna_query)
    if js_roads is not None:
        got += js_roads
        srcs.append(why)
        ok = True
    elif not loc:
        srcs.append("TIDAK dicek: %s" % str(why)[:160])
    for r in got:
        if r["kind"] != "rel_nonaktif":
            continue
        same = [h for h in have if _same_line(r, h)]
        if not same:
            roads.append(r)
            have.append(r)
        elif r.get("milik") == "ka":
            # 3.15.56: garis yang sama dari sumber dengan bukti milik KA (file aset KAI, operator) menguatkan garis yang
            # sudah ada (dulu dibuang sebagai duplikat, sehingga bukti kepemilikannya hilang); lori PG tetap lori
            for h in same:
                if h.get("milik") not in ("ka", "lori"):
                    h2 = dict(h, milik="ka", pemilik=r.get("pemilik", ""))     # salinan: data cache tidak diubah
                    roads[:] = [h2 if x is h else x for x in roads]
                    have[:] = [h2 if x is h else x for x in have]
    return roads, "; ".join(srcs), ok


def _seg_x(a, b, c, d):
    """Titik potong ruas a-b dan c-d (koordinat meter) atau None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return (a[0] + t * r[0], a[1] + t * r[1]), t
    return None


PARALLEL_DEG = 25.0     # jalan biasa/sungai: perpotongan bersudut < 25 deg = jalur menyusuri jalan (melewati garis as
#                         jalan bolak-balik), bukan menyeberang. Jalan tol & rel tetap dihitung pada sudut berapa pun.


def _angle(a, b, c, d):
    v1 = (b[0] - a[0], b[1] - a[1])
    v2 = (d[0] - c[0], d[1] - c[1])
    n1, n2 = math.hypot(*v1), math.hypot(*v2)
    if n1 == 0 or n2 == 0:
        return 90.0
    cs = abs(v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)
    return math.degrees(math.acos(min(1.0, cs)))


def crossings(segs, roads, kx, ky, merge_m=15.0):
    """segs: [(nama_ruas, (lon, lat) a, (lon, lat) b)]; roads: dari fetch/load_local.
    -> [dict(kind, name, lon, lat, seg, bridge, tunnel)] satu per titik persilangan (titik berdekatan <= merge_m digabung,
    mis. jalan tol dua jalur atau ruas jalur yang dipecah di titik yang sama)."""
    def m(p):
        return (p[0] * kx, p[1] * ky)
    rs = []
    for r in roads:
        pm = [m(p) for p in r["pts"]]
        xs, ys = [p[0] for p in pm], [p[1] for p in pm]
        rs.append((r, pm, (min(xs), min(ys), max(xs), max(ys))))
    out = []
    for nm, a, b in segs:
        A, B = m(a), m(b)
        bb = (min(A[0], B[0]), min(A[1], B[1]), max(A[0], B[0]), max(A[1], B[1]))
        for r, pm, rb in rs:
            if rb[2] < bb[0] or rb[0] > bb[2] or rb[3] < bb[1] or rb[1] > bb[3]:
                continue
            for c, d in zip(pm, pm[1:]):
                hit = _seg_x(A, B, c, d)
                if hit and r["kind"] not in ("tol", "rel", "rel_nonaktif") and _angle(A, B, c, d) < PARALLEL_DEG:
                    # 3.15.2: sudut kecil hanya diabaikan bila salah satu ujung rentang masih di badan jalan (jalur
                    # menyusuri as jalan). Bila kedua ujung sudah di luar setengah lebar jalan, kabel benar-benar
                    # menyeberang secara serong dan tetap dihitung (dulu persilangan serong < 25 derajat luput).
                    half = max(3.0, float(r.get("width") or {"besar": 14.0, "sedang": 7.0}.get(r["kind"], 6.0)) / 2.0)
                    if min(_pt_line(A, pm), _pt_line(B, pm)) < half:
                        continue
                if hit:
                    (x, y), _t = hit
                    if any(o["kind"] == r["kind"] and math.hypot(o["_x"] - x, o["_y"] - y) <= merge_m for o in out):
                        continue
                    # jarak kedua ujung ruas (tiang) ke garis jalan/rel: PM 36/2011 Pasal 7 ruang sisi >= 10 m
                    dmin = min(_pt_line(A, pm), _pt_line(B, pm))
                    out.append({"kind": r["kind"], "name": r["name"] or "-", "lon": x / kx, "lat": y / ky, "seg": nm,
                                "bridge": r["bridge"], "tunnel": r["tunnel"], "building": r.get("building", False),
                                "hw": r.get("hw", ""), "lanes": r.get("lanes"), "width": r.get("width"),
                                "d_end": dmin, "_x": x, "_y": y, "lori": r.get("lori", False),
                                "razed": r.get("razed", False), "bongkar": r.get("bongkar", False),
                                "milik": r.get("milik", ""), "pemilik": r.get("pemilik", "")})
    return out


def _pt_line(p, pm):
    best = float("inf")
    for c, d in zip(pm, pm[1:]):
        vx, vy = d[0] - c[0], d[1] - c[1]
        L2 = vx * vx + vy * vy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - c[0]) * vx + (p[1] - c[1]) * vy) / L2))
        best = min(best, math.hypot(p[0] - (c[0] + t * vx), p[1] - (c[1] + t * vy)))
    return best


def near_poles(poles, roads, kx, ky, crossed=()):
    """Tiang yang terlalu dekat jalan tol (< NEAR_TOLL_M) atau rel (< NEAR_RAIL_M) walau rentangnya TIDAK memotong
    (rute sejajar di ruang milik jalan tol / jalur KA). poles: [(nama, (lon, lat))]; crossed: nama tiang yang sudah
    dilaporkan di temuan persilangan (tidak diulang). -> [dict(kind, name, pole, lon, lat, d)]"""
    lim = {"tol": NEAR_TOLL_M, "rel": NEAR_RAIL_M, "rel_nonaktif": NEAR_RAIL_M}
    rs = []
    for r in roads:
        if r["kind"] not in lim or r.get("tunnel") or r.get("lori") or (     # 3.15.8: rel lori PG bukan jalur KA
                r["kind"] == "rel_nonaktif" and r.get("milik", "ka") not in ("ka", "")):   # 3.15.56: bukan lahan KA
            continue
        pm = [(p[0] * kx, p[1] * ky) for p in r["pts"]]
        xs, ys = [p[0] for p in pm], [p[1] for p in pm]
        rs.append((r, pm, (min(xs), min(ys), max(xs), max(ys))))
    out = []
    for nm, p in poles:
        if nm in crossed:
            continue
        P = (p[0] * kx, p[1] * ky)
        best = None
        for r, pm, bb in rs:
            L = lim[r["kind"]]
            if P[0] < bb[0] - L or P[0] > bb[2] + L or P[1] < bb[1] - L or P[1] > bb[3] + L:
                continue
            d = _pt_line(P, pm)
            if d < L and (best is None or d < best[1]):
                best = (r, d)
        if best:
            out.append({"kind": best[0]["kind"], "name": best[0]["name"] or "-", "pole": nm, "lon": p[0], "lat": p[1],
                        "d": best[1]})
    return out

# ----------------------------------------------------------------------------------------------------------------------
# 3.15.51 (kasus TOMOHON KAKASKASEN DUA LINGK. 02 & 08, 15 Des 2026: reject pemeriksa 'tiang & jalur di Jalan Raya
# Tomohon, drop menyeberang jalan raya'). Dua pemeriksaan baru terhadap JALAN BESAR (trunk/primary, >= 4 lajur/14 m):
#   1. TIANG BARU DI BADAN/BAHU JALAN: utilitas di atas tanah harus di luar badan jalan (lajur + bahu) dan > 0,5 m dari
#      tepi perkerasan (Pd T-13-2004-B Penempatan utilitas pada daerah milik jalan; Permen PU 20/PRT/M/2010 Ps. 12 &
#      13: tiang di ruang milik jalan di sisi terluar, dengan izin penyelenggara jalan). Lebar badan jalan dari tag
#      width, atau lanes x 3,5 m (PP 34/2006 Ps. 32), atau 2 lajur (7 m) bila tidak tercatat; bahu arteri 2 m; ditambah
#      galat posisi garis as peta 1 m. Tiang ujung rentang yang MENYEBERANG jalan dikecualikan (memang harus di tepi
#      jalan; persilangannya dinilai sendiri).
#   2. DROP MENYEBERANG: HP yang semua tiang dalam jangkauan drop (batas HP-tiang, garis lurus) ada di SEBERANG jalan
#      besar / tol / rel aktif. Kabel drop (dropcore) ringan dan melendut; satu-satunya penyeberangan yang dapat diizinkan
#      dan memenuhi ruang bebas 5 m adalah rentang kabel distribusi antar tiang (Permen PU 20/2010 Ps. 12 ayat 6).
#      HP di seberang harus dilayani tiang di sisinya sendiri. HP yang titiknya berada di badan jalan tidak dinilai.
LAJUR_M = 3.5
BAHU_M = 2.0
GALAT_AS_M = 1.0
DROP_KINDS = ("besar", "tol", "rel")


def setengah_badan(r):
    """Setengah lebar perkerasan (m) ruas jalan r dari tag width/lanes; tanpa tag = 2 lajur @ 3,5 m."""
    if r.get("width"):
        return float(r["width"]) / 2.0
    if r.get("lanes"):
        return float(r["lanes"]) * LAJUR_M / 2.0
    return LAJUR_M


def dekat_titik(roads, lon, lat, kx, ky, kinds, lim=30.0):
    """3.15.53: ruas data jalan/rel berjenis `kinds` yang garisnya <= lim m dari titik (lon, lat) -> [(jarak m, ruas)]
    (dipakai untuk membuktikan obstacle tim benar-benar ada di lapangan menurut OSM)."""
    p = (lon * kx, lat * ky)
    out = []
    for r in roads or []:
        if r["kind"] not in kinds or len(r.get("pts") or []) < 2:
            continue
        xs, ys = [q[0] for q in r["pts"]], [q[1] for q in r["pts"]]
        if (min(xs) * kx - lim > p[0] or max(xs) * kx + lim < p[0] or min(ys) * ky - lim > p[1]
                or max(ys) * ky + lim < p[1]):
            continue
        d = _pt_line(p, [(q[0] * kx, q[1] * ky) for q in r["pts"]])
        if d <= lim:
            out.append((d, r))
    return sorted(out, key=lambda t: t[0])


def _rs(roads, kinds, kx, ky):
    out = []
    for r in roads:
        if r["kind"] not in kinds or r.get("tunnel") or r.get("lori"):
            continue
        pm = [(p[0] * kx, p[1] * ky) for p in r["pts"]]
        xs, ys = [p[0] for p in pm], [p[1] for p in pm]
        out.append((r, pm, (min(xs), min(ys), max(xs), max(ys))))
    return out


def tiang_di_jalan(poles, roads, kx, ky, exempt=()):
    """poles: [(nama, (lon, lat))] tiang BARU; exempt: nama tiang ujung rentang yang menyeberang jalan besar.
    -> [dict(pole, lon, lat, d (ke as), sb (setengah badan), batas, name)] tiang di badan/bahu jalan besar."""
    rs = _rs(roads, ("besar",), kx, ky)
    out = []
    for nm, p in poles:
        if nm in exempt:
            continue
        P = (p[0] * kx, p[1] * ky)
        best = None
        for r, pm, bb in rs:
            sb = setengah_badan(r)
            lim = sb + BAHU_M + GALAT_AS_M
            if P[0] < bb[0] - lim or P[0] > bb[2] + lim or P[1] < bb[1] - lim or P[1] > bb[3] + lim:
                continue
            d = _pt_line(P, pm)
            if d <= lim and (best is None or d - sb < best[1] - best[2]):
                best = (r, d, sb, lim)
        if best:
            r, d, sb, lim = best
            out.append({"pole": nm, "lon": p[0], "lat": p[1], "d": d, "sb": sb, "batas": lim, "name": r["name"] or "-",
                        "hw": r.get("hw", ""), "lanes": r.get("lanes"), "width": r.get("width")})
    return out


def _x_strict(A, B, c, d):
    def cr(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    return cr(A, B, c) * cr(A, B, d) < 0 and cr(c, d, A) * cr(c, d, B) < 0


def _menyeberang(A, B, rs):
    bb = (min(A[0], B[0]), min(A[1], B[1]), max(A[0], B[0]), max(A[1], B[1]))
    for r, pm, rb in rs:
        if rb[2] < bb[0] or rb[0] > bb[2] or rb[3] < bb[1] or rb[1] > bb[3]:
            continue
        for c, d in zip(pm, pm[1:]):
            if _x_strict(A, B, c, d):
                return r
    return None


def drop_menyeberang(hps, poles, roads, kx, ky, lim):
    """hps: [(id, (lon, lat))]; poles: [(nama, (lon, lat), asal)] semua tiang yang boleh melayani drop (cluster ini +
    saudara 1 PIC); lim: batas HP-tiang (m, garis lurus).
    -> [dict(hp, lon, lat, tiang, asal, d, name, kind, sisi=(nama, d) tiang terdekat di sisi sendiri atau None)]
    untuk HP yang SEMUA tiang <= lim di seberang jalan besar/tol/rel aktif (HP tanpa tiang <= lim dinilai cek lain)."""
    rs = _rs(roads, DROP_KINDS, kx, ky)
    if not rs:
        return []
    pm_ = [(nm, (p[0] * kx, p[1] * ky), asal) for nm, p, asal in poles]
    out = []
    for hid, q in hps:
        Q = (q[0] * kx, q[1] * ky)
        if any(_pt_line(Q, pm) <= (setengah_badan(r) if r["kind"] == "besar" else 2.0) for r, pm, _bb in rs):
            continue                                   # titik HP di badan jalan: sisi tidak dapat ditentukan
        cand = sorted((math.hypot(P[0] - Q[0], P[1] - Q[1]), nm, asal, P) for nm, P, asal in pm_)
        dalam = [c for c in cand if c[0] <= lim]
        if not dalam:
            continue
        lewat = []
        for c in dalam:
            r = _menyeberang(Q, c[3], rs)
            if r is None:
                lewat = None
                break
            lewat.append(r)
        if lewat is None:
            continue
        sisi = next(((c[1], c[0]) for c in cand if c[0] > lim and _menyeberang(Q, c[3], rs) is None), None)
        d0, nm0, asal0, _P = dalam[0]
        out.append({"hp": hid, "lon": q[0], "lat": q[1], "tiang": nm0, "asal": asal0, "d": d0,
                    "name": lewat[0]["name"] or "-", "kind": lewat[0]["kind"], "sisi": sisi})
    return out


# ----------------------------------------------------------------------------------------------------------------------
# 3.15.71 (kasus BANDUNG BARAT MEKARMUKTI RW 010, 22 Des 2026; keputusan pengguna: reject): drop menyeberang JALAN
# SEKUNDER (OSM secondary = jalan kolektor/provinsi) yang nyatanya lebar. Garis as OSM jalan 2 lajur bisa meleset 3-5 m
# (kasus ini: tiang di tepi timur jalan hanya 0,2-3 m dari garis), jadi sisi tiang TIDAK boleh ditentukan dari garis itu saja:
#   1. as jalan dikoreksi ke tengah koridor antar bangunan di kiri-kanan jalan (pita kosong bangunan, denah bangunan);
#   2. jalan harus benar-benar lebar: jarak antar bangunan >= KORIDOR_MIN_M;
#   3. jarak tegak lurus tiang-rumah >= perkerasan 7 m + bahu 2 m + galat 1 m = 10 m;
#   4. tiang harus > SISI_PASTI_M dari as terkoreksi (di tengah = sisi tidak pasti, tidak dituduh).
# Bukti tidak lengkap = bukan temuan. Jalan tertiary/desa tidak dinilai.
HW_SEKUNDER = ("secondary", "secondary_link")
KORIDOR_SISI_M = 20.0      # panjang jalan yang dinilai di kiri-kanan tiang
KORIDOR_JAUH_M = 25.0      # lebar yang diperiksa dari garis as ke tiap sisi
KORIDOR_LANGKAH_M = 0.5
KORIDOR_MELESET_M = 3.0    # garis as boleh masuk ke bangunan paling jauh sekian
KORIDOR_MIN_M = 10.0
SEKUNDER_TIANG_M = 12.0
SISI_PASTI_M = 1.0


def _kaki(p, pm):
    """Titik terdekat di garis pm -> (jarak, titik kaki, arah satuan ruas)."""
    best = None
    for c, d in zip(pm, pm[1:]):
        dx, dy = d[0] - c[0], d[1] - c[1]
        n = math.hypot(dx, dy)
        if n < 1e-6:
            continue
        t = max(0.0, min(1.0, ((p[0] - c[0]) * dx + (p[1] - c[1]) * dy) / (n * n)))
        q = (c[0] + t * dx, c[1] + t * dy)
        e = math.hypot(p[0] - q[0], p[1] - q[1])
        if best is None or e < best[0]:
            best = (e, q, (dx / n, dy / n))
    return best


def koridor(F, u, rings):
    """Koridor jalan di titik F (arah u) = pita kosong bangunan yang memuat / paling dekat garis as. Tiap 2 m sepanjang
    +-KORIDOR_SISI_M dipotong tegak lurus; geseran yang <= 10 % potongannya kena bangunan = kosong. Tidak bergantung pada
    letak garis as (garis yang meleset ke atas rumah tetap menemukan pita jalan yang sama).
    -> (geser as ke tengah pita sepanjang normal kiri, lebar pita) atau None bila pita tidak dibatasi bangunan di 2 sisi."""
    nv = (-u[1], u[0])
    m = int(round(KORIDOR_JAUH_M / KORIDOR_LANGKAH_M))
    n = int(KORIDOR_SISI_M // 2)
    isi = [0] * (2 * m + 1)
    lok = []
    for ring in rings:
        r = [((x - F[0]) * u[0] + (y - F[1]) * u[1], (x - F[0]) * nv[0] + (y - F[1]) * nv[1]) for x, y in ring]
        if r[0] != r[-1]:
            r.append(r[0])
        if min(p[0] for p in r) <= KORIDOR_SISI_M and max(p[0] for p in r) >= -KORIDOR_SISI_M and \
                min(p[1] for p in r) <= KORIDOR_JAUH_M and max(p[1] for p in r) >= -KORIDOR_JAUH_M:
            lok.append(r)
    for k in range(-n, n + 1):
        s = 2.0 * k + 0.01
        kena = set()
        for r in lok:
            v = sorted(a[1] + (b[1] - a[1]) * (s - a[0]) / (b[0] - a[0]) for a, b in zip(r, r[1:])
                       if (a[0] <= s) != (b[0] <= s))
            for lo, hi in zip(v[::2], v[1::2]):
                kena.update(range(max(-m, int(math.ceil(lo / KORIDOR_LANGKAH_M))),
                                  min(m, int(math.floor(hi / KORIDOR_LANGKAH_M))) + 1))
        for q in kena:
            isi[q + m] += 1
    lim = 0.10 * (2 * n + 1)
    pita, a = [], None
    for q in range(2 * m + 2):
        kosong = q <= 2 * m and isi[q] <= lim
        if kosong and a is None:
            a = q
        elif not kosong and a is not None:
            if a > 0 and q <= 2 * m:                       # dibatasi bangunan di kedua sisi
                lo, hi = (a - 1 - m) * KORIDOR_LANGKAH_M, (q - m) * KORIDOR_LANGKAH_M
                pita.append((max(0.0, lo, -hi), lo, hi))
            else:
                pita.append((max(0.0, (a - m) * KORIDOR_LANGKAH_M, -(q - 1 - m) * KORIDOR_LANGKAH_M), None, None))
            a = None
    pita = [t for t in pita if t[1] is None or t[2] - t[1] >= 2 * LAJUR_M]
    if not pita:
        return None
    d, lo, hi = min(pita, key=lambda t: t[0])
    if lo is None or d > KORIDOR_MELESET_M:
        return None
    return (lo + hi) / 2.0, hi - lo


def drop_menyeberang_sekunder(hps, poles, roads, kx, ky, lim, bangunan, sudah=()):
    """Seperti drop_menyeberang untuk jalan sekunder. bangunan: fungsi -> daftar cincin [(lon, lat)] atau None (dipanggil
    hanya bila ada calon). -> (temuan, jumlah HP yang menurut garis as mentah di seberang tetapi tidak terbukti dari denah)."""
    rs = [t for t in _rs(roads, ("sedang",), kx, ky) if t[0].get("hw") in HW_SEKUNDER]
    if not rs:
        return [], 0
    besar = _rs(roads, DROP_KINDS, kx, ky)
    pm_ = [(nm, (p[0] * kx, p[1] * ky), asal) for nm, p, asal in poles]
    calon = []
    for hid, q in hps:
        if hid in sudah:
            continue
        Q = (q[0] * kx, q[1] * ky)
        kj = [(k[0], r, pm, k) for r, pm, bb in rs
              if bb[0] - lim <= Q[0] <= bb[2] + lim and bb[1] - lim <= Q[1] <= bb[3] + lim
              for k in (_kaki(Q, pm),) if k and k[0] <= lim]
        if not kj:
            continue
        cand = sorted((math.hypot(P[0] - Q[0], P[1] - Q[1]), nm, asal, P) for nm, P, asal in pm_)
        dalam = [c for c in cand if c[0] <= lim]
        if dalam:
            calon.append((hid, q, Q, cand, dalam))
    if not calon:
        return [], 0
    rings = memo = None

    def lewat(Q, P):
        """Jalan sekunder yang PASTI dilintasi tarikan Q-P, atau None."""
        for r, pm, bb in rs:
            k = _kaki(P, pm)
            if not k or (k[0] > lim):
                continue
            nv = (-k[2][1], k[2][0])
            g, lebar = memo.get((P, id(pm)), (0, 0))
            if not lebar:
                dekat = [rg for rg in rings if min(abs(x[0] - k[1][0]) + abs(x[1] - k[1][1]) for x in rg) < 90.0]
                g, lebar = koridor(k[1], k[2], dekat) or (0.0, -1.0)
                memo[(P, id(pm))] = (g, lebar)
            if lebar < KORIDOR_MIN_M or (r.get("width") and float(r["width"]) < 2 * LAJUR_M):
                continue
            Q2 = (Q[0] - nv[0] * g, Q[1] - nv[1] * g)
            P2 = (P[0] - nv[0] * g, P[1] - nv[1] * g)
            kq, kp = _kaki(Q2, pm), _kaki(P2, pm)
            if kp[0] <= SISI_PASTI_M or kq[0] <= setengah_badan(r):
                continue
            if kp[0] > SEKUNDER_TIANG_M and k[0] <= SEKUNDER_TIANG_M:
                continue
            if kq[0] + kp[0] < 2 * LAJUR_M + BAHU_M + GALAT_AS_M:
                continue
            if any(_x_strict(Q2, P2, c, d) for c, d in zip(pm, pm[1:])):
                return r, lebar
        return None

    # tanpa denah: hanya hitung HP yang menurut garis as mentah semua tiangnya di seberang (dicatat, tidak dituduh)
    mentah = [c for c in calon if all(_menyeberang(c[2], x[3], rs) or _menyeberang(c[2], x[3], besar) for x in c[4])]
    rings = bangunan()
    if not rings:
        return [], len(mentah)
    rings = [[(x * kx, y * ky) for x, y in rg] for rg in rings]
    memo = {}
    out = []
    for hid, q, Q, cand, dalam in calon:
        kena = []
        for c in dalam:
            w = lewat(Q, c[3])
            if w is None:
                b = _menyeberang(Q, c[3], besar)
                w = (b, 0.0) if b is not None else None
            if w is None:
                kena = None
                break
            kena.append(w)
        if not kena or not any(w[0]["kind"] == "sedang" for w in kena):
            continue
        r, lebar = next(w for w in kena if w[0]["kind"] == "sedang")
        sisi = next(((c[1], c[0]) for c in cand if c[0] > lim and lewat(Q, c[3]) is None
                     and _menyeberang(Q, c[3], besar) is None and _menyeberang(Q, c[3], rs) is None), None)
        d0, nm0, asal0, _P = dalam[0]
        out.append({"hp": hid, "lon": q[0], "lat": q[1], "tiang": nm0, "asal": asal0, "d": d0, "name": r["name"] or "-",
                    "kind": "sedang", "sisi": sisi, "lebar": lebar})
    kena_ = {o["hp"] for o in out}
    return out, sum(1 for c in mentah if c[0] not in kena_)


MENYUSURI_MIN_M = 30.0      # panjang jalur sejajar di pita badan/bahu jalan besar yang menandakan jalur MENYUSURI jalan raya


def panjang_menyusuri(segs, roads, kx, ky, step=2.0):
    """segs: [((lon, lat), (lon, lat))] rentang jalur. -> (panjang m, nama jalan) bagian jalur yang berada di pita badan/bahu
    jalan besar (<= setengah perkerasan + bahu + galat dari as) dan sejajar as (< PARALLEL_DEG). Rentang yang menyeberang
    (tegak lurus) tidak terhitung. Dipakai 3.15.51: satu tiang di bahu + jalur menyusuri >= MENYUSURI_MIN_M = bukan galat
    peta, melainkan jalur yang dibangun di sepanjang jalan raya (kasus TOMOHON KAKASKASEN DUA Lingk. 02)."""
    rs = _rs(roads, ("besar",), kx, ky)
    if not rs:
        return 0.0, ""
    tot, nm_ = 0.0, {}
    for a, b in segs:
        A, B = (a[0] * kx, a[1] * ky), (b[0] * kx, b[1] * ky)
        L = math.hypot(B[0] - A[0], B[1] - A[1])
        if L < 0.5:
            continue
        ang = math.atan2(B[1] - A[1], B[0] - A[0])
        n = max(1, int(L / step))
        for i in range(n):
            f = (i + 0.5) / n
            P = (A[0] + (B[0] - A[0]) * f, A[1] + (B[1] - A[1]) * f)
            best = None
            for r, pm, bb in rs:
                lim = setengah_badan(r) + BAHU_M + GALAT_AS_M
                if P[0] < bb[0] - lim or P[0] > bb[2] + lim or P[1] < bb[1] - lim or P[1] > bb[3] + lim:
                    continue
                for c, d in zip(pm, pm[1:]):
                    dd = _pt_line(P, [c, d])
                    if dd <= lim and (best is None or dd < best[0]):
                        best = (dd, math.atan2(d[1] - c[1], d[0] - c[0]), r)
            if best:
                da = abs((ang - best[1] + math.pi / 2) % math.pi - math.pi / 2)
                if math.degrees(da) < PARALLEL_DEG:
                    tot += L / n
                    k_ = best[2]["name"] or "-"
                    nm_[k_] = nm_.get(k_, 0) + L / n
    return tot, (max(nm_, key=nm_.get) if nm_ else "")
