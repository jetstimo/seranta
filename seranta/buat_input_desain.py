# -*- coding: utf-8 -*-
"""
Seranta - FTTH Design Assistant - tool 1: prepare desain otomatis input + Strand QC
====================================================================
Copyright (C) 2026 Joseph Edward Timothy Siahaan <edwardtimoo@gmail.com>

This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
Public License as published by the Free Software Foundation; either version 3 of the License, or (at your
option) any later version, with the additional terms of section 7 in LICENSE (author attribution, no
misrepresentation of origin, no trademark licence).

QGIS Processing algorithm (QGIS 3.22 LTR .. 4.x, Qt5/Qt6) that automates the manual SOP for building
desain otomatis input and the Strand review standard:

  HPDB (XLSX/CSV)  ->  INPUT_<CODE>/<CODE>_HP.shp     (IDs H00001.., EPSG:4326)
  cluster KMZ       ->  <CODE>_POLE.kmz                 (POLE > NP > T6/T7/T9 and POLE > EP, tidy names)
                    ->  <CODE>_ROADS.shp                (snapped to poles, exploded per segment)
  + <CODE>_RINGKASAN_QC.html (one-page summary), <CODE>_LAPORAN_INPUT.txt, <CODE>_QC_TEMUAN.shp/.kmz,
    <CODE>_FUNNEL_SEKITAR.gpkg, <CODE>_COLO.gpkg
  + checks: HP-pole distance, pole spans, RFS/Funnel boundary, HPDB vs KMZ, kelurahan/kecamatan vs
    FINDIM, design status, colocation to existing FDT, BAKP (permit) reminder
  + batch mode: choose a parent folder containing many clusters.
"""
__version__ = "3.15.76"
# 3.15.36: aturan 'HP menghadap jalan tanpa tiang (drop lewat jalan depan > 50 m)' dicabut (arahan pengguna)
AKSES_DROP_AKTIF = False
# 3.15.17: HP di dalam Funnel sendiri yang juga masuk Funnel aktif cluster lain (Funnel tim tumpang tindih) = WARNING
# WARN_HP_IRISAN_FUNNEL_LAIN, bukan reject (SUMURPECUNG RW 22 H00117). HP hanya di Funnel lain / RFS DONE tetap reject.
# 3.15.16: tampilan saja - layer FUNNEL (existing + new city terbaru, +-1 km, termasuk RFS EXTENSION, dengan sumber file)
# dan isi KMZ cluster (KMZ_CLUSTER.gpkg: titik/garis/poligon) dimuat di grup cluster. Analisis tidak berubah.
# 3.15.13: HP <= 0,5 m di luar garis Funnel = "di garis" (INFO), bukan reject. Garis Funnel & titik HP
# sama-sama digambar tangan di atas citra (geser citra 1-3 m): selisih < 0,5 m tak bisa dibedakan.
# > 0,5 m tetap HP_LUAR_FUNNEL (Griya Andika 4,5 m & 11,4 m tetap reject). Kasus DUKUHWRINGIN H00007 0,18 m.
FUN_ON_LINE_M = 0.5
__author__ = "Joseph Edward Timothy Siahaan"
__product__ = "Seranta - FTTH Design Assistant"
HOMEPAGE = "https://github.com/jetstimo/seranta"

try:
    from . import _log
except ImportError:  # dijalankan sebagai modul lepas (uji unit)
    import _log
import os
import re
from collections import Counter
try:
    from . import xml_toleran as _xt   # 3.15.34: KML dengan awalan namespace tanpa deklarasi
except ImportError:
    import xml_toleran as _xt

from osgeo import gdal, ogr
from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import (
    QgsCoordinateReferenceSystem, QgsDistanceArea, QgsFeature, QgsField,
    QgsFields, QgsGeometry, QgsPointXY, QgsProcessingAlgorithm,
    QgsProcessingException, QgsProcessingParameterBoolean,
    QgsProcessingParameterFile,
    QgsProcessingParameterNumber, QgsProcessingUtils, QgsProject,
    QgsProcessingParameterEnum, QgsProcessingParameterDefinition, QgsProcessingContext,
    QgsProcessingLayerPostProcessorInterface,
    QgsSettings, QgsSpatialIndex, QgsVectorFileWriter, QgsVectorLayer, QgsWkbTypes,
)
import processing
try:
    from . import bakp as _bakp
    from . import qc_core as _qc
    from . import report_html as _report_html
    from . import lintas_cluster as _lintas
    from . import qc_tambahan as _tambah
    from . import remarks as _remarks
    from . import grup as _grup
    from . import geodesi as _geo
    from . import laporan_grup as _lgrup
    from . import tssr as _tssr
    from . import konsistensi as _kons
    from . import jalan_osm as _osm
    from . import integritas_jalur as _integ
    from . import kenali as _kenali
    from . import findim_online as _fonline
    from . import obstacle as _obst
    from . import kawasan as _kws
    from . import arsip as _arsip
    from . import hpdb_template as _tpl
except ImportError:          # dijalankan sebagai skrip tunggal
    import bakp as _bakp
    import qc_core as _qc
    import report_html as _report_html
    import lintas_cluster as _lintas
    import qc_tambahan as _tambah
    import remarks as _remarks
    import grup as _grup
    import geodesi as _geo
    import laporan_grup as _lgrup
    import tssr as _tssr
    import konsistensi as _kons
    import jalan_osm as _osm
    import integritas_jalur as _integ
    import kenali as _kenali
    import findim_online as _fonline
    import obstacle as _obst
    import kawasan as _kws
    import arsip as _arsip
    import hpdb_template as _tpl

# Kompatibilitas: QGIS 3.36+ (termasuk 3.40 Bratislava) memindahkan enum ke kelas Qgis.
try:
    from qgis.core import Qgis
    FILE_BEHAVIOR = Qgis.ProcessingFileParameterBehavior.File
    FOLDER_BEHAVIOR = Qgis.ProcessingFileParameterBehavior.Folder
    NUM_DOUBLE = Qgis.ProcessingNumberParameterType.Double
    NUM_INT = Qgis.ProcessingNumberParameterType.Integer
except AttributeError:  # QGIS 3.22 - 3.34 (enum lama; dibaca lewat getattr agar kode tetap lolos cek Qt6)
    FILE_BEHAVIOR = getattr(QgsProcessingParameterFile, "File")
    FOLDER_BEHAVIOR = getattr(QgsProcessingParameterFile, "Folder")
    NUM_DOUBLE = getattr(QgsProcessingParameterNumber, "Double")
    NUM_INT = getattr(QgsProcessingParameterNumber, "Integer")
try:
    ADVANCED_FLAG = Qgis.ProcessingParameterFlag.Advanced
except AttributeError:  # QGIS < 3.36
    ADVANCED_FLAG = getattr(QgsProcessingParameterDefinition, "Flag" + "Advanced")

# Tipe kolom teks: QGIS 3.38+ dan QGIS 4 (Qt6) memakai QMetaType; versi lama memakai QVariant.
try:
    from qgis.PyQt.QtCore import QMetaType
    FIELD_STRING = QMetaType.Type.QString
    QgsField("x", FIELD_STRING)
except Exception:
    from qgis.PyQt.QtCore import QVariant
    FIELD_STRING = QVariant.String


def _enum(*cands):
    """Ambil enum pertama yang tersedia (nama enum berubah di QGIS 4)."""
    ns = globals()
    for c in cands:
        parts = c.split(".")
        obj = ns.get(parts[0])
        for p_ in parts[1:]:
            obj = getattr(obj, p_, None) if obj is not None else None
        if obj is not None:
            return obj
    return None


WRITER_OK = _enum("QgsVectorFileWriter.WriterError.NoError", "QgsVectorFileWriter.NoError")
GEOM_POLYGON = _enum("Qgis.GeometryType.Polygon", "QgsWkbTypes.PolygonGeometry")
OVERWRITE_LAYER = _enum("QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer",
                        "QgsVectorFileWriter.CreateOrOverwriteLayer")


# ---------- Identitas & integritas (jejak pencipta di setiap laporan) ----------
def integrity_status(en=False):
    """Status keaslian rilis untuk kepala laporan & dialog About: ASLI (rilis resmi bertanda tangan digital pembuat),
    DIMODIFIKASI, TIDAK RESMI, atau salinan pengembangan. Lihat keaslian.py."""
    try:
        from . import keaslian as _k
    except ImportError:
        import keaslian as _k
    try:
        return _k.status(en)
    except Exception as e:
        return ("not verified (%s)" if en else "tidak diverifikasi (%s)") % e


# ---------- Pembaca KMZ/KML tanpa GDAL: membaca struktur folder lengkap ----------
import zipfile
try:  # defusedxml bila terpasang; bila tidak, ElementTree standar (expat >= 2.4.1 menolak entity expansion / billion laughs,
    # entity eksternal tidak pernah diunduh). Data yang dibaca: KMZ/XLSX/.sdproj milik pengguna sendiri.
    import defusedxml.ElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET  # nosec B405

# Nama folder dicocokkan per kata, tidak peka huruf besar/kecil:
#   tiang : POLE, pole, Poles, TIANG, NP, EP, juga menempel angka: NP6M, EP9M, TIANG7 (subfolder ikut, mis. T6, 7M)
#   jalur : ROUTE CABLE, route cable, CABLE, Cable, ROUTE, ROADS, roads, KABEL, JALUR, LINE (3.15.8: KMZ Tegal Pepedan
#           memakai folder 'LINE'; dulu 'No pole or route folder' dan cluster gagal diproses)
POLE_RX = re.compile(r"(?<![a-z])(poles?|tiang|np|ep)(?![a-z])", re.IGNORECASE)   # juga NP6M, EP9M, TIANG7, np_7m
SKIP_RX = re.compile(r"\b(hp|homepass|home ?pass|evid[ae]n[cs]e|b(?:o?u|o)nd[ae]?r(?:y|i|ie)?)\b", re.IGNORECASE)
# folder bukti foto lapangan (juga salah ketik 'EVIDANCE' yang ditemui di KMZ vendor) - bukan homepass
EVID_RX = re.compile(r"evid[ae]n[cs]e|evid[ae]n\b|evident|foto|photo|dokumentasi", re.IGNORECASE)
# folder titik HP yang sudah ditandai surveyor sebagai duplikat/kesalahan (mis. "DUPLIKAT HOMEPASS (ERROR)")
DUPF_RX = re.compile(r"duplikat|duplicate|\berror\b", re.IGNORECASE)
# 3.15.49: folder HP yang dikeluarkan dari cluster karena bermasalah (mis. "TAKE OUT HP", "HP TAKEOUT", "Take-Out")
TAKE_OUT_RX = re.compile(r"\btake[\s_-]*out\b|\btakeout\b", re.IGNORECASE)
ROUTE_RX = re.compile(r"\b(routes?|cables?|kabel|roads?|jalur|lines?)\b", re.IGNORECASE)


_TAG = {}


def _strip(tag):
    """Nama tag tanpa namespace. 3.15.72: diingat per nama (jutaan panggilan per Funnel/Design Lite, puluhan nama)."""
    t = _TAG.get(tag)
    if t is None:
        t = tag.rsplit("}", 1)[-1]
        if len(_TAG) < 5000:
            _TAG[tag] = t
    return t


def kml_root(path):
    """Kembalikan elemen root KML dari file .kml atau .kmz."""
    if path.lower().endswith(".kmz"):
        if not zipfile.is_zipfile(path):
            raise QgsProcessingException("KMZ rusak / bukan KMZ yang sah (tidak bisa dibuka): %s - ekspor ulang KMZ dari "
                                         "aplikasi survei atau Google Earth" % path)
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".kml")]
            if not names:
                raise QgsProcessingException("No .kml file inside %s" % path)
            name = "doc.kml" if "doc.kml" in names else names[0]
            data = z.read(name)
    else:
        with open(path, "rb") as fh:
            data = fh.read()
    return _xt.fromstring(data)


def _coords(text):
    out = []
    for t in (text or "").split():
        v = t.split(",")
        if len(v) >= 2:
            out.append(QgsPointXY(float(v[0]), float(v[1])))
    return out


class _kml_stream(object):
    """Buka KMZ (zip berisi .kml) ATAU file .kml biasa sebagai stream untuk iterparse."""
    def __init__(self, path):
        self.path, self._z, self._f = path, None, None

    def __enter__(self):
        if zipfile.is_zipfile(self.path):
            self._z = zipfile.ZipFile(self.path)
            names = [n for n in self._z.namelist() if n.lower().endswith(".kml")]
            if not names:
                raise ValueError("KMZ tanpa file .kml: %s" % os.path.basename(self.path))
            self._f = self._z.open("doc.kml" if "doc.kml" in names else names[0])
        else:
            self._f = open(self.path, "rb")
        if os.path.abspath(self.path) in _KML_BERSIH:      # 3.15.39: berkas yang gagal 'unbound prefix'
            raw_ = self._f
            self._f = _xt.stream_bersih(raw_)
            raw_.close()
        return self._f

    def __exit__(self, *a):
        for h in (self._f, self._z):
            try:
                if h is not None:
                    h.close()
            except Exception as _e:
                _log.note(_e)
        return False


_KML_BERSIH = set()


def _tahan_awalan(fn):
    """3.15.39 (DESIGN LITE DAILY CURRENT 10-12-2026: '<ns2:link ...>' sisa ekspor Google Earth Pro tanpa xmlns:ns2 ->
    'unbound prefix', cluster gagal di batch): pembaca KML referensi besar (Funnel, Design Lite, kabel, feeder) diulang
    sekali dengan deklarasi awalan pengganti (xml_toleran, sama seperti KML cluster sejak 3.15.34). Hanya bila gagal;
    berkas yang sah dibaca seperti dulu (tanpa pemeriksaan tambahan) dan isi KML tidak berubah."""
    import functools

    @functools.wraps(fn)
    def bungkus(paths, *a, **kw):
        try:
            return fn(paths, *a, **kw)
        except Exception as e:
            if not _xt.is_unbound(e):
                raise
            _KML_BERSIH.update(os.path.abspath(p_) for p_ in paths)
            return fn(paths, *a, **kw)
    return bungkus


# Data referensi: pola nama file per jenis (dicari juga di subfolder, KMZ atau KML)
REF_KINDS = {
    "funnel": (r"FUNNEL", (".kmz", ".kml")),       # + berkas bernama lain menurut isinya (_isi_funnel_kota)
    "designlite": (r"DESIGN[\s_-]*LITE", (".kmz", ".kml")),
    "attributes": (r"attribut|atribut|FINDIM", (".xlsx", ".xlsm")),
    "feeder": (r"feeder", (".kmz", ".kml")),
    "obstacle": (r"OBSTACLE|RINTANGAN|HAMBATAN", (".kmz", ".kml")),     # 3.15.8: data obstacle tim (rel, tol, kawasan)
    "sdproj": (r".", (".sdproj",)),
}


_REF_LAIN_RX = re.compile("|".join(REF_KINDS[k_][0] for k_ in ("designlite", "feeder", "obstacle")), re.IGNORECASE)
REF_LABELS = [("funnel", "Funnel"), ("designlite", "Design Lite"), ("attributes", "FINDIM"),
              ("feeder", "Feeder"), ("obstacle", "Obstacle"), ("sdproj", "desain otomatis .sdproj")]


def ref_summary(ref_dir):
    """Ringkasan data referensi untuk laporan: list (label, [nama file])."""
    return [(lab, [os.path.basename(x) for x in ref_files(ref_dir, k)]) for k, lab in REF_LABELS]


_ID_FUNNEL_RX = re.compile(rb'name="(?:Cluster_?ID|ID_?Cluster|Site_?ID)"[^>]*>\s*(?:<value>)?\D{0,3}(\d{10,11})(?!\d)', re.IGNORECASE)


_FUNNEL_ISI = {}     # (path, ukuran, waktu) -> bool: folder referensi dibaca berkali-kali dalam satu proses


def _isi_funnel_kota(path):
    """3.15.74 / 3.15.75: berkas bernama apa pun (mis. "Lhokseumawe.kmz") = Funnel tim bila ISINYA daftar area cluster:
    minimal 5 ID cluster berbeda (10-11 angka) + jumlah HP, area saja tanpa titik/garis. Batas satu cluster dari vendor bukan."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    k = (path, st.st_size, st.st_mtime)
    if k not in _FUNNEL_ISI:
        _FUNNEL_ISI[k] = _baca_isi_funnel(path)
    return _FUNNEL_ISI[k]


def _baca_isi_funnel(path):
    try:
        if path.lower().endswith(".kmz"):
            with zipfile.ZipFile(path) as z:
                kml = [n for n in z.namelist() if n.lower().endswith(".kml")]
                if not kml:
                    return False
                with z.open("doc.kml" if "doc.kml" in kml else kml[0]) as fh:
                    t = fh.read(4 << 20)
        else:
            with open(path, "rb") as fh:
                t = fh.read(4 << 20)
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return False
    return (t.count(b"<Placemark") >= 5 and b"<Polygon" in t and b"<Point" not in t and b"<LineString" not in t
            and len(set(_ID_FUNNEL_RX.findall(t))) >= 5
            and bool(re.search(rb'name="(HP_?Plan|HP_?at_?Stag\w*|Total_?HP)"', t, re.IGNORECASE)))


def ref_files(ref_dir, kind, depth=2):
    """Semua file referensi `kind` di folder referensi dan subfoldernya (maks `depth` tingkat)."""
    pat, exts = REF_KINDS[kind]
    out = []
    if not ref_dir or not os.path.isdir(ref_dir):
        return out
    if kind == "attributes":
        # 3.15.38: tautan Google Sheets FINDIM di folder referensi -> salinan terbaru (cache laptop) menggantikan
        # file Excel FINDIM; gagal diunduh & belum ada salinan -> file Excel seperti dulu.
        # 3.15.39: di sini TANPA unduhan (Beranda membuka lambat); unduhan di proses QC (_fonline.siapkan + feedback)
        try:
            on_ = _fonline.salinan(ref_dir, _cache_root())
        except Exception as e:
            _log.note(e)
            on_ = None
        if on_ and os.path.exists(on_["path"]):
            return [on_["path"]]
    for root, dirs, files in os.walk(ref_dir):
        rel = os.path.relpath(root, ref_dir)
        d = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = [] if d >= depth else sorted(x for x in dirs if not x.startswith(".")
                                                and not x.upper().startswith(("INPUT", "HASIL_PASCA")))
        for f in sorted(files):
            if not f.startswith("~$") and f.lower().endswith(exts) and (re.search(pat, f, re.IGNORECASE) or (
                    kind == "funnel" and not _REF_LAIN_RX.search(f) and _isi_funnel_kota(os.path.join(root, f)))):
                out.append(os.path.join(root, f))
    if not out and kind in ("designlite", "funnel", "attributes"):
        out = _ref_by_content(ref_dir, kind, exts, depth)
    return out


def _ref_by_content(ref_dir, kind, exts, depth):
    """3.14.0: berkas referensi yang namanya tidak memuat kata kuncinya (diubah/salah ketik) dikenali dari ISI:
    Design Lite = KMZ dengan folder FDT ber-data SPLITTERS; Funnel = KMZ poligon area layanan tanpa titik/garis;
    attributes = workbook dengan sheet FINDIM / OLT CLUSTER. Hanya dipakai bila pencarian nama tidak menemukan apa pun."""
    out = []
    for root, dirs, files in os.walk(ref_dir):
        rel = os.path.relpath(root, ref_dir)
        d = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = [] if d >= depth else sorted(x for x in dirs if not x.startswith(".")
                                                and not x.upper().startswith(("INPUT", "HASIL_PASCA", "_")))
        for f in sorted(files):
            p_ = os.path.join(root, f)
            if f.startswith("~$") or not f.lower().endswith(exts):
                continue
            try:
                if kind in ("designlite", "funnel"):
                    if _kenali.kmz_profile(p_).get("kind") == kind:
                        out.append(p_)
                elif f.lower().endswith((".xlsx", ".xlsm")):
                    with zipfile.ZipFile(p_) as z_:
                        wb_ = z_.read("xl/workbook.xml").decode("utf-8", "replace")
                    if re.search(r'name="(FINDIM|OLT[ _]?CLUSTER)', wb_, re.IGNORECASE):
                        out.append(p_)
            except Exception as e:
                _log.note(e)
    return out


def find_ref_dir(cluster_dir, max_dirs=600):
    """Cari otomatis folder data referensi di sekitar folder cluster (folder itu, induk, kakek; 2 tingkat ke bawah)
    untuk pengguna baru yang belum mengisi isian 2. Folder dengan jenis data referensi terbanyak dipilih."""
    starts, cur = [], os.path.abspath(cluster_dir)
    for _ in range(3):
        starts.append(cur)
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt
    best, seen, n = None, set(), 0
    for base in starts:
        for root, dirs, files in os.walk(base):
            n += 1
            if n > max_dirs:
                break
            rel = os.path.relpath(root, base)
            d = 0 if rel == "." else rel.count(os.sep) + 1
            dirs[:] = [] if d >= 2 else sorted(x for x in dirs if not x.startswith(".")
                                               and not x.upper().startswith(("INPUT", "HASIL_PASCA")))
            if root in seen:
                continue
            seen.add(root)
            kinds = {k for f in files for k, (pat, exts) in REF_KINDS.items()
                     if k != "sdproj" and f.lower().endswith(exts) and re.search(pat, f, re.IGNORECASE)}
            if "funnel" in kinds or "designlite" in kinds:
                score = (len(kinds), "funnel" in kinds)
                if best is None or score > best[0]:
                    best = (score, root)
    return best[1] if best else ""


def find_ref_dir_bersama(max_dirs=4000, roots=None):
    """3.15.61: laptop baru -> folder referensi BERSAMA tim yang tersinkron (OneDrive / Google Drive): folder berisi arsip HP
    atau rencana colo tim + Funnel/Design Lite. Hanya nama berkas yang dicocokkan; tidak ada yang dibaca atau dikirim."""
    if roots is None:
        roots = _akar_bersama()
    best, seen, n = None, set(), 0
    for base in roots:
        if not base or not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            k = os.path.normcase(os.path.abspath(root))
            if k in seen or n > max_dirs:
                dirs[:] = []
                continue
            seen.add(k)
            n += 1
            rel = os.path.relpath(root, base)
            d = 0 if rel == "." else rel.count(os.sep) + 1
            dirs[:] = [] if d >= 4 else sorted(x for x in dirs if not x.startswith((".", "~", "$"))
                                               and not x.upper().startswith(("INPUT", "HASIL")))
            if not any(_lintas.ARSIP_POLA.match(f) or COLO_POLA.match(f) for f in files):
                continue
            kinds = {kk for f in files for kk, (pat, exts) in REF_KINDS.items()
                     if kk != "sdproj" and f.lower().endswith(exts) and re.search(pat, f, re.IGNORECASE)}
            if "funnel" in kinds or "designlite" in kinds:
                score = (len(kinds), "designlite" in kinds)
                if best is None or score > best[0]:
                    best = (score, root)
    return best[1] if best else ""


def _akar_bersama():
    """Folder akar sinkronisasi OneDrive / Google Drive di laptop ini."""
    home = os.path.expanduser("~")
    roots = [os.environ.get(k) or "" for k in ("OneDriveCommercial", "OneDriveConsumer", "OneDrive")]
    try:
        roots += [e.path for e in os.scandir(home) if e.is_dir() and e.name.lower().startswith(("onedrive", "google drive"))]
    except OSError as e:
        _ = e
    roots += ["G:\\My Drive", "G:\\Shared drives", "G:\\Drive Saya", "G:\\Drive bersama"]
    return roots


def _ring_xy(el):
    """Koordinat satu LinearRing -> [(x, y)], ditutup bila belum tertutup."""
    txt = " ".join(x.text or "" for x in el.iter() if _strip(x.tag) == "coordinates")
    try:
        # 3.15.49: jalur cepat (comprehension, tanpa try per titik) - hasil identik dengan loop di bawah untuk data yang
        # rapi; token rusak -> loop lama yang melewati token itu
        # 3.15.72: float & pasangan lewat map/zip (tingkat C), nilai sama persis
        tok_ = [tok.split(",") for tok in txt.split()]
        ring = list(zip(map(float, [v[0] for v in tok_]), map(float, [v[1] for v in tok_])))
    except (ValueError, IndexError):
        ring = None
    if ring is not None:
        if len(ring) >= 3 and ring[0] != ring[-1]:
            ring.append(ring[0])
        return ring
    ring = []
    for tok in txt.split():
        v = tok.split(",")
        if len(v) >= 2:
            try:
                ring.append((float(v[0]), float(v[1])))
            except ValueError:
                continue
    if len(ring) >= 3 and ring[0] != ring[-1]:
        ring.append(ring[0])
    return ring


def _polygon_rings(poly_el):
    """(outer, holes) dari elemen KML Polygon. SETIAP LinearRing dibaca terpisah: aplikasi peta KMZ mengizinkan
    beberapa LinearRing di dalam satu innerBoundaryIs; bila digabung, lubang menjadi garis zig-zag/paku."""
    outer, holes = [], []
    for b in poly_el:
        bt = _strip(b.tag)
        rings = [r for r in b.iter() if _strip(r.tag) == "LinearRing"] or [b]
        for r in rings:
            ring = _ring_xy(r)
            if len(ring) < 4:
                continue
            if bt == "outerBoundaryIs" and not outer:
                outer = ring
            elif bt in ("outerBoundaryIs", "innerBoundaryIs"):
                holes.append(ring) if bt == "innerBoundaryIs" else None
    return outer, holes


def kml_features(path):
    """Daftar (jalur_folder, nama, jenis, koordinat) untuk setiap Point/LineString."""
    feats = []

    def walk(el, folders):
        for ch in el:
            tag = _strip(ch.tag)
            if tag in ("Folder", "Document"):
                nm = ""
                for c in ch:
                    if _strip(c.tag) == "name":
                        nm = (c.text or "").strip()
                        break
                # nama Document (biasanya nama cluster) tidak ikut dicocokkan
                walk(ch, folders + [nm] if tag == "Folder" else folders)
            elif tag == "Placemark":
                pname = ""
                for c in ch:
                    if _strip(c.tag) == "name":
                        pname = (c.text or "").strip()
                for g in ch.iter():
                    gt = _strip(g.tag)
                    if gt == "Polygon":
                        outer, holes = _polygon_rings(g)
                        if len(outer) >= 3:
                            feats.append((folders, pname, "polygon", (outer, holes)))
                    if gt in ("Point", "LineString"):
                        for c in g:
                            if _strip(c.tag) == "coordinates":
                                pts = _coords(c.text)
                                if gt == "Point" and pts:
                                    feats.append((folders, pname, "point", pts[0]))
                                elif gt == "LineString" and len(pts) >= 2:
                                    feats.append((folders, pname, "line", pts))
    walk(kml_root(path), [])
    return feats


def classify(folders):
    """'pole' / 'route' / None berdasarkan nama folder mana pun di jalurnya."""
    for f in reversed(folders):        # folder terdalam diutamakan
        if SKIP_RX.search(f):
            return None
        if ROUTE_RX.search(f):
            return "route"
        if POLE_RX.search(f):
            return "pole"
    return None



# ---------- Mencari file HPDB dan KMZ di folder cluster ----------
_DERIVED = re.compile(r"^(poles?|tiang|cables?|routes?|route ?cable|roads?|jalur|kabel|qc_temuan)$", re.IGNORECASE)


def _choose(folder, cands, keyword, kind):
    if not cands:
        raise QgsProcessingException("No %s file in the cluster folder: %s" % (kind, folder))
    pref = [f for f in cands if keyword and keyword in f.upper()]
    pick = pref if pref else cands
    if len(pick) > 1:
        raise QgsProcessingException(
            "More than one %s file in the cluster folder: %s. Choose one under Advanced (%s)."
            % (kind, ", ".join(sorted(pick)), kind))
    return os.path.join(folder, pick[0])


def _files(folder):
    return sorted(f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f)))


# nama file HPDB dari vendor tidak selalu tepat: HPDB, HPBD (salah ketik), HP_DB, HOMEPASS ...
HPDB_NAME_RX = re.compile(r"HP\s*[-_ ]?\s*(DB|BD)\b|HP\s*[-_ ]?\s*(DB|BD)(?=[-_ ]|$)|HOME\s*PASS", re.IGNORECASE)
# juga hasil Seranta sendiri (REKAP_BATCH, REMARKS_BATCH, QC_TEMUAN.xlsx) dan laporan foto evidence aplikasi survei:
# bila ikut dihitung, folder induk batch berisi REMARKS_BATCH.csv salah dikira satu cluster pada run berikutnya
NOT_HPDB_RX = re.compile(r"TSSR|\bBOM\b|BAKP|ATTRIBUT|ATRIBUT|FINDIM|DAILY|SPLICE|FDT.?FAT.?CODE|TEMPLATE|TAMPLATE"
                         r"|REKAP[_ ]?BATCH|REMARKS|QC_?TEMUAN|COLO_RENCANA|EVID[AE]N[CS]E|EVIDENT", re.IGNORECASE)


def _sheet_files(folder):
    return [f for f in _files(folder) if os.path.splitext(f)[1].lower() in (".xlsx", ".xls", ".csv")
            and not f.startswith("~$")]


def hpdb_candidates(folder):
    """Kandidat HPDB. Urutan (3.14.0: nama lalu ISI berkas):
    1. tepat satu nama memuat HPDB/HPBD/HOMEPASS -> itu (perilaku lama, hasil tidak bergeser);
    2. nama salah ketik (HDPB, HPDP, HOMEPAS, HP DATABASE ...) atau beberapa nama HPDB -> yang isinya punya baris judul
       LATITUDE/LONGITUDE (syarat pembaca HPDB);
    3. tanpa nama HPDB: satu-satunya spreadsheet lain (perilaku lama) kecuali isinya jelas bukan daftar homepass, atau
       spreadsheet yang isinya daftar homepass."""
    c = _sheet_files(folder)
    named = [f for f in c if HPDB_NAME_RX.search(os.path.splitext(f)[0]) and not NOT_HPDB_RX.search(f)]
    if len(named) == 1:
        return named

    def is_hp(f):
        return _kenali.sheet_profile(os.path.join(folder, f)).get("kind") == "hpdb"

    def not_hp(f):
        return _kenali.sheet_profile(os.path.join(folder, f)).get("kind") == "lain"
    if not named:
        named = [f for f in c if _kenali.name_is_hpdb(f) and not NOT_HPDB_RX.search(f)]
    if named:
        if len(named) == 1:
            return named
        byc = _drop_backup([f for f in named if is_hp(f)] or named)
        return byc
    other = [f for f in c if not NOT_HPDB_RX.search(f)]
    if len(other) == 1:
        return [] if not_hp(other[0]) else other
    return [f for f in other if is_hp(f)]


_BACKUP_RX = re.compile(r"(?<![A-Z])(OLD|LAMA|BACKUP|BAK|COPY|SALINAN|ARSIP|ARCHIVE|DRAFT|TEMP)(?![A-Z])|\(\d\)$",
                        re.IGNORECASE)


def _drop_backup(files):
    """Bila ada beberapa kandidat, buang salinan cadangan (OLD, LAMA, BACKUP, COPY, '(1)') selama masih tersisa satu."""
    keep = [f for f in files if not _BACKUP_RX.search(os.path.splitext(f)[0].replace("_", " "))]
    return keep if keep else files


def find_hpdb(folder):
    """File HPDB di folder cluster: .xlsx/.xls/.csv, utamakan yang namanya mengandung HPDB (atau HPBD/HOMEPASS)."""
    c = hpdb_candidates(folder) or _sheet_files(folder)
    return _choose(folder, c, "", "HPDB")


def bakp_sha(folder):
    """SHA-256 file BAKP di folder cluster ('' bila tidak ada) - untuk mengenali BAKP yang sama di beberapa cluster."""
    import hashlib
    try:
        fl = _bakp.find_bakp(folder)
        if not fl:
            return ""
        h = hashlib.sha256()
        with open(max(fl, key=os.path.getmtime), "rb") as fh:
            for blk in iter(lambda: fh.read(1 << 20), b""):
                h.update(blk)
        return h.hexdigest()
    except Exception:
        return ""


def tssr_sha(folder):
    """SHA-256 file TSSR di folder cluster ('' bila tidak ada) - TSSR yang sama dipakai beberapa cluster = TSSR strand."""
    import hashlib
    try:
        fl = _tssr.find_tssr(folder)
        if not fl:
            return ""
        h = hashlib.sha256()
        with open(sorted(fl)[0], "rb") as fh:
            for blk in iter(lambda: fh.read(1 << 20), b""):
                h.update(blk)
        return h.hexdigest()
    except Exception:
        return ""


def cluster_id_of(hpdb, outdir="", kmz=""):
    """ID cluster (9-12 digit): dari nama file HPDB, lalu nama folder cluster (dan induknya bila folder bertingkat),
    lalu nama KMZ. Review Gorontalo 2026: HPDB 'TOMULABUTAO RW 01_HPDB.xlsx' tanpa ID, padahal folder
    'GORONTALO_2170538616_...' memuatnya -> ID tidak boleh kosong (cek FINDIM OLT CLUSTER & BAKP jadi terlewat)."""
    rx = re.compile(r"(?<!\d)(\d{9,12})(?!\d)")
    cands = [os.path.basename(hpdb or "")]
    d = os.path.abspath(outdir) if outdir else ""
    for _ in range(3):
        if not d:
            break
        cands.append(os.path.basename(d))
        d = os.path.dirname(d)
    cands.append(os.path.basename(kmz or ""))
    for t in cands:
        m = rx.search(t or "")
        if m:
            return m.group(1)
    # 3.15.8: nama berkas/folder tanpa ID (mis. 'data rumah final.xlsx' di folder 'P12') -> ID dari ISI TSSR bila
    # TSSR memuat tepat satu ID cluster (dulu ID kosong: cek ID di FINDIM OLT CLUSTER terlewat)
    try:
        for t_ in (_tssr.find_tssr(outdir) or [])[:1] if outdir else []:
            ids_ = _tssr.parse(t_).get("ids_text") or []
            if len(ids_) == 1:
                return ids_[0]
        # nama Document/folder teratas di KMZ survei (vendor sering menulis '<ID>_<nama cluster>' di sana)
        if kmz:
            ids_ = rx.findall(" ".join(_kmz_top_names(kmz)))
            if len(set(ids_)) == 1:
                return ids_[0]
    except Exception as e:
        _log.note(e)
    return ""


def cluster_id_acuan(outdir="", kmz=""):
    """3.15.54 (arahan tim 16 Des 2026: nama file HPDB wajib memuat Cluster ID cluster yang dicek): ID cluster yang
    sedang dicek menurut sumber yang TIDAK bergantung pada nama file HPDB -> (id, sumber) atau ("", "").
    Urutan: nama folder cluster; bila tanpa ID, nama file KMZ + nama dokumen di KMZ + isi TSSR (harus sepakat satu ID);
    folder induk hanya bila sumber itu tidak memuat ID sama sekali (folder induk bisa berisi beberapa cluster)."""
    rx = re.compile(r"(?<!\d)(\d{9,12})(?!\d)")
    d = os.path.abspath(outdir) if outdir else ""
    if d:
        m = rx.search(os.path.basename(d))
        if m:
            return m.group(1), "nama folder cluster '%s'" % os.path.basename(d)
    ids_, src_ = set(), []
    if kmz:
        f_ = rx.findall(os.path.basename(kmz))
        if f_:
            ids_.update(f_)
            src_.append("nama file KMZ")
        try:
            f_ = rx.findall(" ".join(_kmz_top_names(kmz)))
        except Exception as e:
            _log.note(e)
            f_ = []
        if f_:
            ids_.update(f_)
            src_.append("nama dokumen di KMZ")
    if not ids_ and d:
        try:
            for t_ in (_tssr.find_tssr(d) or [])[:1]:
                f_ = _tssr.parse(t_).get("ids_text") or []
                if f_:
                    ids_.update(f_)
                    src_.append("isi TSSR")
        except Exception as e:
            _log.note(e)
    if len(ids_) == 1:
        return next(iter(ids_)), " & ".join(src_)
    if ids_:
        return "", ""                      # sumber tidak sepakat: tidak dipakai sebagai acuan
    for _ in range(2):
        d = os.path.dirname(d) if d else ""
        m = rx.search(os.path.basename(d)) if d else None
        if m:
            return m.group(1), "nama folder '%s'" % os.path.basename(d)
    return "", ""


def _kmz_top_names(kmz, max_names=2):
    """Dua <name> pertama KML (nama Document dan folder teratas), dibaca dari 64 kB awal saja."""
    import zipfile as _zf
    raw = b""
    if kmz.lower().endswith(".kmz"):
        with _zf.ZipFile(kmz) as z:
            n = next((x for x in z.namelist() if x.lower() == "doc.kml"), None) or \
                next((x for x in z.namelist() if x.lower().endswith(".kml")), None)
            if n:
                with z.open(n) as fh:
                    raw = fh.read(65536)
    else:
        with open(kmz, "rb") as fh:
            raw = fh.read(65536)
    return [m.decode("utf-8", "replace") for m in re.findall(rb"<name>([^<]{1,200})</name>", raw)[:max_names]]


LONG_PATH_MIN = 250


def _long_path_dir(outdir, feedback=None):
    """3.15.8: Windows membatasi path 260 karakter; berkas survei di folder bertingkat (zip diekstrak 'X.kmz\\X.kmz\\...')
    dulu tidak terbaca sehingga cluster gagal ('tidak ada HPDB'). Bila ada berkas survei dengan path >= 250 karakter,
    folder dipakai dengan awalan path panjang Windows '\\\\?\\' (Python, zip, openpyxl dan GDAL membacanya; uji Tegal
    Pepedan RW 03: path 285 karakter, semua keluaran lengkap). Keluaran tetap memakai nama pendek (kode cluster)."""
    if os.name != "nt" or outdir.startswith("\\\\?\\") or outdir.startswith("\\\\"):
        return outdir
    try:
        ab = os.path.abspath(outdir)
        lp = "\\\\?\\" + ab
        # ditelusuri DENGAN awalan '\\?\': tanpa itu Windows diam-diam tidak bisa membuka FOLDER yang path-nya sudah
        # > 260 karakter, sehingga berkas di dalamnya tidak pernah terlihat (uji ketahanan 23 Nov 2026)
        for r_, ds_, fs_ in os.walk(lp):
            ds_[:] = [] if r_[len(lp):].count(os.sep) >= 4 else [d_ for d_ in ds_ if not d_.upper().startswith("INPUT")]
            if len(r_) - 4 >= LONG_PATH_MIN - 20 or any(
                    len(os.path.join(r_, f_)) - 4 >= LONG_PATH_MIN and os.path.splitext(f_)[1].lower()
                    in (".xlsx", ".xls", ".csv", ".kmz", ".kml", ".pdf", ".docx") for f_ in fs_):
                if feedback is not None:
                    feedback.pushInfo("Long file paths (Windows 260-character limit) in %s: reading the folder in "
                                      "long-path mode (\\\\?\\) so no file is skipped." % ab)
                return "\\\\?\\" + ab
    except OSError as e:
        _log.note(e)
    return outdir


def find_kmz(folder, hpdb=None):
    """KMZ cluster dari vendor: .kmz/.kml selain hasil turunan (POLE, CABLE, QC_TEMUAN, ...).
    3.14.0: bila masih lebih dari satu, pilih dari ISI (KMZ survei: titik HP / tiang + jalur; KMZ referensi Design Lite/
    Funnel dibuang) lalu dari kemiripan nama dengan HPDB (token nama + ID cluster yang sama)."""
    c = [f for f in _files(folder) if os.path.splitext(f)[1].lower() in (".kmz", ".kml")
         and not _DERIVED.match(os.path.splitext(f)[0].strip())]
    # folder proyek yang sudah sampai tahap pasca-desain juga berisi KMZ APD dan paket feeder (F5_T8_...):
    # itu hasil desain, bukan KMZ survei vendor
    survey = [f for f in c if not APD_KMZ_RX.search(f)]
    if survey:
        c = survey
    pref = [f for f in c if re.match(r"^KMZ[_\s-]", f, re.IGNORECASE)]
    pick = pref or c
    if len(c) > 1 and hpdb:
        # KMZ cluster lain yang ikut tersalin ke folder ini (nama RT/ID beda dengan HPDB) tidak boleh terpilih hanya
        # karena berawalan KMZ_: bila kemiripan nama dengan HPDB jelas menunjuk KMZ lain, pakai yang itu
        bm, _sc = _kenali.best_match(os.path.basename(hpdb), c)
        if bm and (len(pick) != 1 or _kenali.similarity(os.path.basename(hpdb), pick[0]) + 0.15 <= _sc):
            pick = [bm]
    pick = _drop_backup(pick)
    if len(pick) > 1:
        sv = [f for f in pick if _kenali.kmz_profile(os.path.join(folder, f)).get("kind") == "survei"]
        if len(sv) == 1:
            pick = sv
        elif len(sv) > 1 and hpdb:
            bm, _sc = _kenali.best_match(os.path.basename(hpdb), sv)
            if bm:
                pick = [bm]
            else:
                pick = sv
        elif sv:
            pick = sv
        else:
            # 3.15.8: tidak ada KMZ survei -> buang KMZ yang dari ISINYA jelas data referensi (kabel existing, Design
            # Lite, Funnel); dulu peta kabel existing 790 MB ikut dihitung sehingga muncul 'lebih dari satu KMZ'
            rest = [f for f in pick if _kenali.kmz_profile(os.path.join(folder, f)).get("kind")
                    not in ("referensi", "designlite", "funnel")]
            if rest:
                pick = rest
    return _choose(folder, pick, "KMZ", "KMZ cluster")


APD_KMZ_RX = re.compile(r"\bAPD\b|^F\d+_T\d+_|^QC_|FEEDER|DISTRIBUS", re.IGNORECASE)
# KMZ data referensi tim (bukan KMZ survei cluster): tidak boleh dikira cluster pada mode tanpa HPDB
REF_KMZ_RX = re.compile(r"FUNNEL|DESIGN[\s_-]*LITE|ATTRIBUT|FINDIM", re.IGNORECASE)


AREA_DIR = "_KMZ_PER_AREA"     # diawali '_' -> tidak ikut dicari sebagai cluster pada run berikutnya
_HP_FOLDER_RX = re.compile(r"\b(hp|homepass|home ?pass|rumah)\b", re.IGNORECASE)


def kmz_areas(kmz):
    """Area (cluster) di satu KMZ survei: Folder/Document yang langsung berisi folder HP. Satu KMZ '1 PIC' sering memuat
    beberapa lingkungan/cluster, masing-masing dengan folder HP, tiang, jalur dan BOUNDARY sendiri.
    Kembalikan [(nama, elemen)]; area bertingkat (area di dalam area) tidak dihitung dua kali."""
    root = kml_root(kmz)
    found = []

    def name_of(el):
        return next(((c.text or "").strip() for c in el if _strip(c.tag) == "name"), "")

    def walk(el, inside):
        for ch in el:
            if _strip(ch.tag) not in ("Folder", "Document"):
                continue
            kids = [k for k in ch if _strip(k.tag) == "Folder"]
            is_area = (not inside and not _HP_FOLDER_RX.search(name_of(ch))
                       and any(_HP_FOLDER_RX.search(name_of(k)) for k in kids))
            if is_area:
                found.append((name_of(ch) or "AREA %d" % (len(found) + 1), ch))
            walk(ch, inside or is_area)
    walk(root, False)
    return found


def split_kmz_areas(cluster_dir, kmz):
    """Bila KMZ memuat >= 2 area ber-folder HP: tulis satu KML per area ke <cluster>/_KMZ_PER_AREA/<area>/ dan kembalikan
    daftar folder area (diproses sebagai cluster masing-masing). Bila hanya satu area: []."""
    areas = kmz_areas(kmz)
    if len(areas) < 2:
        return []
    base = os.path.join(cluster_dir, AREA_DIR)
    out, used = [], set()
    for nm, el in areas:
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", nm).strip(" .") or "AREA"
        safe = re.sub(r"\s+", " ", safe)[:60]
        k, s0 = 2, safe
        while safe.upper() in used:
            safe, k = "%s (%d)" % (s0, k), k + 1
        used.add(safe.upper())
        d = os.path.join(base, safe)
        os.makedirs(d, exist_ok=True)
        # hanya MENULIS XML (data dari KMZ yang sudah dibaca aman di atas), tidak mem-parse
        from xml.etree import ElementTree as _ETW  # nosec B405
        doc = _ETW.Element("{http://www.opengis.net/kml/2.2}kml")
        dd = _ETW.SubElement(doc, "{http://www.opengis.net/kml/2.2}Document")
        _ETW.SubElement(dd, "{http://www.opengis.net/kml/2.2}name").text = nm
        # Poligon BOUNDARY yang diletakkan langsung di folder area (tanpa folder BOUNDARY) dulu tidak terbaca:
        # 4 dari 7 lingkungan KMZ 1 PIC Tomohon 2026 tercatat 'BOUNDARY tidak ditemukan'. Placemark poligon di akar area
        # dibungkus folder BOUNDARY agar terbaca oleh cek BOUNDARY sendiri dan cek lintas cluster.
        has_bnd = any(_strip(ch.tag) == "Folder" and BOUNDARY_RX.search(
            next(((c.text or "") for c in ch if _strip(c.tag) == "name"), "")) for ch in el)
        loose = [] if has_bnd else [ch for ch in el if _strip(ch.tag) == "Placemark"
                                    and any(_strip(g.tag) == "Polygon" for g in ch.iter())]
        for ch in el:
            if _strip(ch.tag) != "name" and not any(ch is x for x in loose):
                dd.append(ch)
        if loose:
            bf = _ETW.SubElement(dd, "{http://www.opengis.net/kml/2.2}Folder")
            _ETW.SubElement(bf, "{http://www.opengis.net/kml/2.2}name").text = "BOUNDARY"
            for ch in loose:
                bf.append(ch)
        _ETW.ElementTree(doc).write(os.path.join(d, safe + ".kml"), encoding="utf-8", xml_declaration=True)
        out.append(d)
    return out


def kmz_candidates(folder):
    """KMZ survei di folder (untuk mode QC tanpa HPDB): .kmz/.kml selain hasil turunan, KMZ desain dan data referensi."""
    try:
        c = [f for f in _files(folder) if os.path.splitext(f)[1].lower() in (".kmz", ".kml")
             and not _DERIVED.match(os.path.splitext(f)[0].strip())]
    except OSError:
        return []
    c = [f for f in c if not APD_KMZ_RX.search(f) and not REF_KMZ_RX.search(f)]
    # 3.14.0: KMZ referensi yang namanya diubah (Design Lite / Funnel dari isinya) bukan KMZ survei
    return [f for f in c if _kenali.kmz_profile(os.path.join(folder, f)).get("kind") not in ("designlite", "funnel",
                                                                                               "referensi")]


PER_FILE_DIR = "_PER_BERKAS"     # diawali '_' -> tidak ikut dicari sebagai cluster pada run berikutnya


def _safe_dirname(nm):
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", nm).strip(" .") or "CLUSTER"
    return re.sub(r"\s+", " ", safe)[:80]


def split_flat_folder(folder, kmz_only):
    """3.14.0: satu folder berisi BEBERAPA cluster (banyak KMZ survei, atau banyak HPDB + KMZ) tanpa subfolder per
    cluster. Dulu berhenti dengan 'lebih dari satu berkas KMZ/HPDB'. Sekarang tiap cluster disalin ke
    <folder>/_PER_BERKAS/<nama>/ dan diperiksa sendiri-sendiri (cluster lain di folder itu = cluster saudara).
    Pasangan HPDB-KMZ dan dokumen (BAKP/TSSR/foto) dicocokkan dari kemiripan nama + ID cluster; bila ragu tidak
    dipasangkan. -> (daftar folder cluster, catatan) atau ([], '') bila folder ini memang satu cluster."""
    import shutil
    try:
        files = _files(folder)
    except OSError:
        return [], ""
    kmzs = [f for f in kmz_candidates(folder)
            if _kenali.kmz_profile(os.path.join(folder, f)).get("kind") == "survei"]
    groups = {}
    if kmz_only:
        if len(kmzs) < 2:
            return [], ""
        for k in kmzs:
            groups[os.path.splitext(k)[0]] = [k]
    else:
        hps = hpdb_candidates(folder)
        if len(hps) < 2:
            return [], ""
        free = list(kmzs)
        for h in hps:
            groups[os.path.splitext(h)[0]] = [h]
        # pasangkan KMZ: tiap HPDB dengan KMZ paling mirip yang jelas unggul (sekali pakai)
        for h in hps:
            bm, _sc = _kenali.best_match(h, free)
            if bm:
                groups[os.path.splitext(h)[0]].append(bm)
                free.remove(bm)
        used = {f for g in groups.values() for f in g}
        docs = [f for f in files if f not in used and not f.startswith("~$")
                and os.path.splitext(f)[1].lower() in (".pdf", ".docx", ".doc", ".jpg", ".jpeg", ".png")]
        for d in docs:
            bm, _sc = _kenali.best_match(d, hps)
            if bm:
                groups[os.path.splitext(bm)[0]].append(d)
    base = os.path.join(folder, PER_FILE_DIR)
    out, seen = [], set()
    for nm, fl in sorted(groups.items()):
        nm = re.sub(r"^(HPDB|HPBD|HDPB|HP[\s_-]*DB|KMZ)[\s_-]+", "", nm, flags=re.IGNORECASE) or nm
        safe, k = _safe_dirname(nm), 2
        s0 = safe
        while safe.upper() in seen:
            safe, k = "%s (%d)" % (s0, k), k + 1
        seen.add(safe.upper())
        d = os.path.join(base, safe)
        os.makedirs(d, exist_ok=True)
        for f in fl:
            src, dst = os.path.join(folder, f), os.path.join(d, f)
            if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src) \
                    or os.path.getsize(dst) != os.path.getsize(src):
                shutil.copy2(src, dst)
        out.append(d)
    note = ("%d cluster dalam satu folder -> masing-masing disalin ke %s\\<nama> dan diperiksa sendiri-sendiri"
            % (len(out), PER_FILE_DIR))
    return out, note


# ---------- Pembaca .xlsx tanpa GDAL (zip + XML, hanya pustaka standar Python) ----------
import posixpath

def _local(tag):
    return tag.rsplit("}", 1)[-1]

def _col_index(ref):
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return n - 1

def _clean_number(v):
    try:
        f = float(v)
    except ValueError:
        return v
    if f.is_integer() and abs(f) < 1e15:
        return "%d" % f
    return "%.15g" % f

# 3.15.7: salah eja judul kolom koordinat yang lazim di HPDB lapangan (mis. 'HOMEPASS_LONGTITUDE'). Dulu sheet HPDB
# dengan ejaan ini tidak dikenali, sheet tiang yang berkolom LATITUDE/LONGITUDE dipakai sebagai HPDB, dan seluruh HP
# dilaporkan tidak cocok dengan KMZ (review Tegal Dawuhan RW 01 2026: 11 baris tiang dibaca, 89 HP, 100 ERROR palsu).
HDR_TYPO_RX = re.compile(r"(?i)LONG?T+ITUDE|LONGT?ITUTE|LATT+ITUDE|LATT?ITUTE")


def fix_header_typo(s):
    """Ejaan baku LATITUDE/LONGITUDE untuk judul kolom (huruf besar/kecil asal dipertahankan sebagai huruf besar)."""
    def rep(m):
        t = m.group(0).upper()
        if t.startswith("LON"):
            return "LONGITUDE" if t != "LONGITUDE" else m.group(0)
        return "LATITUDE" if t != "LATITUDE" else m.group(0)
    return HDR_TYPO_RX.sub(rep, s)


def read_xlsx(path, max_empty=200, max_scan=20000, want=None):
    """Kembalikan list (nama_sheet, baris) untuk setiap worksheet.
    Berhenti membaca sheet setelah `max_empty` baris kosong berturut-turut
    (termasuk lompatan nomor baris), sehingga sel liar di baris ke-1 juta diabaikan."""
    out = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            for _, el in ET.iterparse(z.open("xl/sharedStrings.xml")):  # nosec B314
                if _local(el.tag) == "si":
                    shared.append("".join(t.text or "" for t in el.iter() if _local(t.tag) == "t"))
                    el.clear()
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for r in ET.parse(z.open("xl/_rels/workbook.xml.rels")).getroot():  # nosec B314
                tgt = r.get("Target", "")
                tgt = tgt.lstrip("/") if tgt.startswith("/") else posixpath.normpath(posixpath.join("xl", tgt))
                rels[r.get("Id")] = (tgt, r.get("Type", ""))
        wb = ET.parse(z.open("xl/workbook.xml")).getroot()  # nosec B314
        for sh in wb.iter():
            if _local(sh.tag) != "sheet":
                continue
            rid = next((v for k, v in sh.attrib.items() if _local(k) == "id"), None)
            tgt, typ = rels.get(rid, ("", ""))
            if not typ.endswith("/worksheet") or tgt not in names:
                continue                      # lewati chartsheet / sheet tanpa file
            if want is not None and not want(sh.get("name") or ""):
                continue
            rows, last, empty, seen = [], 0, 0, False
            for _, el in ET.iterparse(z.open(tgt)):  # nosec B314
                if _local(el.tag) != "row":
                    continue
                rnum = int(el.get("r") or (last + 1))
                gap = rnum - last - 1
                if seen and gap > 0:
                    empty += gap
                    if empty >= max_empty:
                        el.clear(); break
                    rows.extend([[] for _ in range(gap)])
                elif gap > 0:
                    rows.extend([[] for _ in range(gap)])
                cells = {}
                for c in el:
                    if _local(c.tag) != "c":
                        continue
                    t = c.get("t", "n")
                    ref = c.get("r")
                    idx = _col_index(ref) if ref else (max(cells) + 1 if cells else 0)
                    val = ""
                    if t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter() if _local(x.tag) == "t")
                    else:
                        v = next((x.text for x in c if _local(x.tag) == "v"), None)
                        if v is not None:
                            if t == "s":
                                val = shared[int(v)] if int(v) < len(shared) else ""
                            elif t == "b":
                                val = "TRUE" if v == "1" else "FALSE"
                            elif t in ("str", "e"):
                                val = v
                            else:
                                val = _clean_number(v)
                    val = val.strip()
                    if rnum <= 40 and val and HDR_TYPO_RX.search(val):
                        val = fix_header_typo(val)
                    cells[idx] = val
                row = [""] * (max(cells) + 1) if cells else []
                for i, v in cells.items():
                    row[i] = v
                rows.append(row)
                last = rnum
                if any(row):
                    seen, empty = True, 0
                elif seen:
                    empty += 1
                    if empty >= max_empty:
                        el.clear(); break
                el.clear()
                if len(rows) > max_scan and not seen:
                    break
            while rows and not any(rows[-1]):
                rows.pop()
            out.append((sh.get("name"), rows))
    return out


# ---------- Cek boundary terhadap Funnel ----------
# juga salah ketik vendor (3.15.8: + BUNDARY, BOUNDRI; 3.15.29: huruf dobel/hilang - 'Boundarry' LHOKSEUMAWE DUSUN MERIAM,
# BOUNDRY, BOUDARY, BOUNDARIES). Tidak menangkap 'Border', 'Boundless', 'Bond'.
BOUNDARY_RX = re.compile(r"(?<![a-z])(b(?:o?u|o)u?n*d+(?:[ao]?r+(?:y+|i|ie|ies|ys)?|er+(?:y+|i|ie|ies|ys))|batas)(?![a-z])",
                         re.IGNORECASE)
INACTIVE_RX = re.compile(r"reject|drop|ny macro|cancel|batal", re.IGNORECASE)
# 3.9.5: pola area tanpa izin & karakter tak terlihat ada di qc_tambahan (murni Python, diuji otomatis)
EXCL_AREA_RX = _tambah.EXCL_AREA_RX
# 3.15.8: 'NO SPACE' = lahan kosong (bukan tolak izin), lihat bagian area tanpa izin
NOSPACE_RX = re.compile(r"\bno[\s_-]*space\b|lahan\s*kosong", re.IGNORECASE)
NOSPACE_TOL_M = 1.0   # 3.15.59: HP lebih dari 1 m di dalam poligon NO SPACE = REJECT; <= 1 m dari tepi = warning
HIDDEN_CHAR_RX = _tambah.HIDDEN_CHAR_RX


def _pip(x, y, ring):
    """Titik di dalam cincin (aturan bilangan lilitan tidak nol).
    3.15.2: dulu aturan ganjil-genap. Untuk poligon biasa hasilnya sama; bedanya pada garis batas yang digambar
    menimpa dirinya sendiri (Funnel/BOUNDARY gambar tangan yang melingkar): bagian yang tertutup dua kali dulu
    dihitung DI LUAR, sehingga rumah di sana dilaporkan di luar Funnel (review Minahasa 2026, Funnel Lingkungan 1
    Tataaran Patar: +-8.600 m2 tertutup dua kali). Sekarang seluruh area yang dilingkupi garis dihitung di dalam."""
    wn, j = 0, len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if yj <= y:
            if yi > y and (xi - xj) * (y - yj) - (x - xj) * (yi - yj) > 0:
                wn += 1
        elif yi <= y and (xi - xj) * (y - yj) - (x - xj) * (yi - yj) < 0:
            wn -= 1
        j = i
    return wn != 0


def in_poly(x, y, poly):
    outer, holes = poly
    return _pip(x, y, outer) and not any(_pip(x, y, h) for h in holes)


def dist_to_poly_m(x, y, poly):
    """Jarak (meter, pendekatan lokal) dari titik ke tepi poligon (outer + holes)."""
    import math
    kx, ky = _geo.m_per_deg(y)
    best = None
    for r in [poly[0]] + list(poly[1]):
        for i in range(len(r)):
            ax, ay = r[i - 1]
            bx, by = r[i]
            ax, bx, px = ax * kx, bx * kx, x * kx
            ay, by, py = ay * ky, by * ky, y * ky
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ((dx * dx + dy * dy) or 1e-12)))
            d = math.hypot(px - ax - t * dx, py - ay - t * dy)
            if best is None or d < best:
                best = d
    return best if best is not None else 1e9


def _bbox(ring):
    xs = [a for a, b in ring]
    ys = [b for a, b in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _seg_cross(a, b, c, d):
    def o(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0


def polys_overlap(P, Q):
    """True bila dua poligon (outer ring) beririsan. Cepat: hanya titik & ruas di dalam bbox bersama yang diuji."""
    a, b = P[0], Q[0]
    ba, bb = _bbox(a), _bbox(b)
    x0, y0, x1, y1 = max(ba[0], bb[0]), max(ba[1], bb[1]), min(ba[2], bb[2]), min(ba[3], bb[3])
    if x0 > x1 or y0 > y1:
        return False

    def inb(pt):
        return x0 <= pt[0] <= x1 and y0 <= pt[1] <= y1
    if any(_pip(x, y, b) for x, y in a if x0 <= x <= x1 and y0 <= y <= y1) or \
            any(_pip(x, y, a) for x, y in b if x0 <= x <= x1 and y0 <= y <= y1):
        return True

    def segs(r):
        out = []
        for i in range(len(r) - 1):
            p, q = r[i], r[i + 1]
            if max(p[0], q[0]) >= x0 and min(p[0], q[0]) <= x1 and max(p[1], q[1]) >= y0 and min(p[1], q[1]) <= y1:
                out.append((p, q, min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1])))
        return out
    sa, sb = segs(a), segs(b)
    sb.sort(key=lambda t: t[2])
    xs = [t[2] for t in sb]
    import bisect
    for p, q, ax0, ax1, ay0, ay1 in sa:
        for k in range(bisect.bisect_right(xs, ax1)):
            c, d, bx0, bx1, by0, by1 = sb[k]
            if bx1 < ax0 or by1 < ay0 or by0 > ay1:
                continue
            if _seg_cross(p, q, c, d):
                return True
    return False


FUNNEL_GRP_RX = re.compile(r"^\s*(RFS\s*(DONE|EXT)|BOUNDARY\s*FUNNEL)", re.IGNORECASE)


def _atribut(d, *nama):
    """Nilai atribut tanpa membedakan huruf besar/kecil, spasi dan garis bawah ('HP_Plan' = 'HP_PLAN'), urut prioritas."""
    n_ = {}
    for k_, v_ in d.items():
        n_.setdefault(re.sub(r"[^a-z0-9]", "", (k_ or "").lower()), v_)
    return next((n_[x_] for x_ in nama if n_.get(x_)), "")


def _funnel_id(d):
    """3.15.74: ID cluster (10-11 angka) dari atribut Funnel: Cluster_ID / ID_Cluster / Site_ID; "'2357037921" -> 2357037921."""
    for x_ in ("clusterid", "idcluster", "siteid"):
        m_ = re.match(r"\D*(\d{10,11})\D*$", _atribut(d, x_))
        if m_:
            return m_.group(1)
    return ""


def _kunci_funnel(f):
    return (f["grp"], f["name"], f["status"], f["plan"], f.get("id") or "")


def _funnel_unik(near, files):
    """3.15.75: area ber-ID yang sama persis (grup, nama, status, HP plan, ID) di dua berkas Funnel (mis. salinan bernama lain)
    diambil dari berkas terbaru saja; dulu HP di dalamnya terhitung dua kali."""
    urut = {os.path.splitext(os.path.basename(p_))[0]: (file_date(p_), os.path.getmtime(p_), p_) for p_ in files}
    terbaru = {}
    for f in near:
        k_ = _kunci_funnel(f)
        if f.get("id") and (k_ not in terbaru or urut[f["src"]] > urut[terbaru[k_]]):
            terbaru[k_] = f["src"]
    return [f for f in near if not f.get("id") or terbaru[_kunci_funnel(f)] == f["src"]]


def _nama_persis(name):
    return re.sub(r"[^A-Z0-9]", "", (name or "").upper())


def _beda_cluster(nama1, id1, nama2, id2):
    """3.15.74: nama Funnel sama tetapi ID cluster keduanya diketahui dan berbeda = dua cluster (DUSUN I vs DUSUN I)."""
    return bool(id1 and id2 and id1 != id2 and _nama_persis(nama1) == _nama_persis(nama2))


@_tahan_awalan
def read_funnel(paths, extent, feedback=None):
    """Baca poligon Funnel yang bbox-nya bersinggungan dengan `extent` (xmin, ymin, xmax, ymax).
    Grup diambil dari folder level-1: Boundary Funnel, RFS DONE, RFS EXTENSION."""
    out = []
    for path in paths:
        if feedback:
            feedback.pushInfo("Reading service boundaries: %s" % os.path.basename(path))
        with _kml_stream(path) as src:
            stack = []
            for ev, el in ET.iterparse(src, events=("start", "end")):  # nosec B314
                t = _strip(el.tag)
                if ev == "start" and t == "Folder":
                    stack.append(None)
                elif ev == "end" and t == "name" and stack and stack[-1] is None:
                    stack[-1] = (el.text or "").strip()
                elif ev == "end" and t == "Folder":
                    stack.pop()
                    el.clear()
                elif ev == "end" and t == "Placemark":
                    polys = []
                    for g in el.iter():
                        if _strip(g.tag) != "Polygon":
                            continue
                        outer, holes = _polygon_rings(g)
                        if len(outer) >= 3:
                            bb = _bbox(outer)
                            if bb[2] >= extent[0] and bb[0] <= extent[2] and bb[3] >= extent[1] and bb[1] <= extent[3]:
                                polys.append(((outer, holes), bb))
                    if polys:
                        d = {}
                        for x in el.iter():
                            xt = _strip(x.tag)
                            if xt == "SimpleData":
                                d[x.get("name")] = (x.text or "").strip()
                            elif xt == "Data":
                                d[x.get("name")] = "".join(v.text or "" for v in x if _strip(v.tag) == "value").strip()
                        fold = [f for f in stack if f]
                        # grup = folder bernama Boundary Funnel / RFS DONE / RFS EXTENSION di level mana pun
                        # (file yang disimpan ulang di aplikasi peta KMZ sering mendapat folder induk tambahan)
                        known = [f for f in fold if FUNNEL_GRP_RX.search(f)]
                        grp = known[0] if known else (fold[1] if len(fold) > 1 else (fold[0] if fold else ""))
                        status = d.get("StrandAPD") or (fold[-1] if fold else "")
                        nm = ""
                        for c in el:
                            if _strip(c.tag) == "name":
                                nm = (c.text or "").strip()
                        for poly, bb in polys:
                            out.append({"name": nm, "grp": grp, "status": status,
                                        "plan": _atribut(d, "hpplan"), "olt": _atribut(d, "planolt"),
                                        "id": _funnel_id(d),
                                        "poly": poly, "bb": bb})
                    el.clear()
    return out


def _base(name):
    return re.sub(r"[^A-Z0-9]", "", re.sub(r"-?\s*EXTENSION", "", (name or "").upper()))


def _funnel_geom(poly):
    """QgsGeometry MultiPolygon yang valid dari (outer, holes) Funnel, atau None.
    Lubang yang rusak dibuang dulu; hasil makeValid berupa GeometryCollection diambil bagian poligonnya saja."""
    def ring(r):
        r = [(float(x), float(y)) for x, y in r]
        if len(r) >= 3 and r[0] != r[-1]:
            r.append(r[0])
        return [QgsPointXY(x, y) for x, y in r] if len(set(r)) >= 3 else None
    outer = ring(poly[0])
    if outer is None:
        return None
    holes = [h for h in (ring(r) for r in poly[1]) if h]
    g = QgsGeometry.fromPolygonXY([outer] + holes)
    if g.isNull() or g.isEmpty():
        return None
    if not g.isGeosValid():
        # 3.15.2: poligon yang garisnya menimpa dirinya sendiri digambar dengan aturan yang SAMA dengan perhitungan
        # (_pip, bilangan lilitan): semua petak yang dilingkupi garis ikut, bukan dilubangi. Dulu makeValid melubangi
        # bagian yang tertutup dua kali sehingga layer FUNNEL_SEKITAR di peta berbeda dari poligon yang dipakai menghitung.
        v = None
        try:
            noded = QgsGeometry.unaryUnion([QgsGeometry.fromPolylineXY(outer)])
            faces = QgsGeometry.polygonize([noded])
            keep = []
            for fc in (faces.asGeometryCollection() if faces is not None and not faces.isNull() else []):
                c = fc.pointOnSurface()
                if c is None or c.isNull() or fc.area() <= 0:
                    continue
                q = c.asPoint()
                if _pip(q.x(), q.y(), poly[0]):
                    keep.append(fc)
            if keep:
                v = QgsGeometry.unaryUnion(keep)
                for h in holes:
                    hg = QgsGeometry.fromPolygonXY([h])
                    if hg.isGeosValid():
                        v = v.difference(hg)
                if v is None or v.isNull() or v.isEmpty() or not v.isGeosValid():
                    v = None
        except Exception as _e:
            _log.note(_e)
            v = None
        if v is None:
            v = g.makeValid()
        if v is None or v.isNull() or v.isEmpty():
            v = QgsGeometry.fromPolygonXY([outer]).makeValid()   # terakhir: tanpa lubang
        g = v
        if g is None or g.isNull() or g.isEmpty():
            return None
        if QgsWkbTypes.geometryType(g.wkbType()) != GEOM_POLYGON or \
                "COLLECTION" in QgsWkbTypes.displayString(g.wkbType()).upper():
            parts = []
            for part in g.asGeometryCollection():
                if QgsWkbTypes.geometryType(part.wkbType()) == GEOM_POLYGON and not part.isEmpty():
                    parts.extend(part.asMultiPolygon() if part.isMultipart() else [part.asPolygon()])
            if not parts:
                return None
            g = QgsGeometry.fromMultiPolygonXY(parts)
    g.convertToMultiType()
    return g if not g.isEmpty() else None


# ---------- Memilih file harian terbaru (nama berisi tanggal, mis. 20102026 / 20-10-2026) ----------
import datetime as _dt
_DATE_RX = re.compile(r"(?<!\d)(\d{1,2})[-_. ]?(\d{1,2})[-_. ]?(20\d{2})(?!\d)")


_MONTHS = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "MEI": 5, "JUN": 6, "JUL": 7,
           "AUG": 8, "AGU": 8, "AGS": 8, "SEP": 9, "OCT": 10, "OKT": 10, "NOV": 11, "DEC": 12, "DES": 12}
_MDATE_RX = re.compile(r"(?<!\d)(\d{1,2})[-_. ]?([A-Za-z]{3})[A-Za-z]*[-_. ]?(20\d{2})(?!\d)")


def file_date(path):
    """Tanggal dari nama file (ddmmyyyy, dd-mm-yyyy, 9_Nov_2022, 21 Okt 2026);
    jika tidak ada, tanggal ubah file."""
    base = os.path.basename(path)
    for m in _DATE_RX.finditer(base):
        try:
            return _dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
    for m in _MDATE_RX.finditer(base):
        mon = _MONTHS.get(m.group(2).upper())
        if mon:
            try:
                return _dt.date(int(m.group(3)), mon, int(m.group(1)))
            except ValueError:
                continue
    return _dt.date.fromtimestamp(os.path.getmtime(path))


def latest_per_kind(paths):
    """Kelompokkan file berdasarkan nama tanpa tanggal/angka (mis. 'ALL FUNNEL (EXISTING CITY)')
    lalu ambil yang terbaru per kelompok. Mengembalikan list (path, tanggal, jumlah_versi)."""
    groups = {}
    for pth in paths:
        stem = os.path.splitext(os.path.basename(pth))[0]
        stem = re.sub(r"\s*\(\d+\)\s*$", "", stem)          # salinan unduhan: "nama (1)"
        stem = _MDATE_RX.sub(" ", _DATE_RX.sub(" ", stem))
        key = re.sub(r"\s+", " ", re.sub(r"[\d\-_.]+", " ", stem)).strip().upper()
        key = re.sub(r"^BOUNDARY FUNNEL (?=\S)", "BOUNDARY ", key)      # 3.15.74: "Boundary Funnel X" = "Boundary X", satu seri
        groups.setdefault(key, []).append(pth)
    out = []
    for key, items in sorted(groups.items()):
        items.sort(key=lambda q: (file_date(q), os.path.getmtime(q)))
        out.append((items[-1], file_date(items[-1]), len(items)))
    return out


# ---------- Analisis colo dari Design Lite (jaringan existing) ----------
DL_SKIP_RX = re.compile(r"drop|reject", re.IGNORECASE)
DESIGN_RX = re.compile(r"KMZ|APD|^\d{9,}", re.IGNORECASE)
SPL_RX = re.compile(r"^\s*(\d+)\s*x\s*1\s*x\s*(4|8)\s*$", re.IGNORECASE)
DL_HP_RX = re.compile(r"\b(hp|homepass|home ?pass)\b", re.IGNORECASE)
DL_POLE_RX = re.compile(r"\b(tiang|poles?)\b", re.IGNORECASE)


def _dl_code(d, nm):
    """Kode FDT/FAT dari atribut (nama kolom di Design Lite tidak seragam)."""
    for k, v in d.items():
        n = re.sub(r"[^A-Z]", "", (k or "").upper())
        if n.startswith("COLO") or not v or v.strip() in ("-", ""):
            continue
        if ("FDT" in n or "FAT" in n) and "CO" in n:
            return v.strip()
    return (nm or "").strip()


def _int(v):
    try:
        return int(float(str(v).replace(",", ".")))
    except (TypeError, ValueError):
        return None


def _dl_placemark(path):
    """3.15.72: (folder induk, elemen Placemark) satu per satu dari Design Lite; dipakai kedua pembaca di bawah."""
    with _kml_stream(path) as src:
        stack = []
        for ev, el in ET.iterparse(src, events=("start", "end")):  # nosec B314
            t = _strip(el.tag)
            if t != "Folder" and t != "Placemark" and t != "name":
                continue
            if ev == "start":
                if t == "Folder":
                    stack.append(None)
            elif t == "name":
                if stack and stack[-1] is None:
                    stack[-1] = (el.text or "").strip()
            elif t == "Folder":
                stack.pop()
                el.clear()
            else:
                yield [f for f in stack if f], el
                el.clear()


def _dl_kabel(fold, el, extent, out):
    if not any(DL_SKIP_RX.search(f) for f in fold):
        design = next((f for f in fold if DESIGN_RX.search(f)), "")
        for g in el.iter():
            if _strip(g.tag) != "LineString":
                continue
            pts = []
            for tok in " ".join(x.text or "" for x in g.iter() if _strip(x.tag) == "coordinates").split():
                v = tok.split(",")
                if len(v) >= 2:
                    pts.append((float(v[0]), float(v[1])))
            if len(pts) >= 2:
                bb = _bbox(pts)
                if bb[2] >= extent[0] and bb[0] <= extent[2] and bb[3] >= extent[1] and bb[1] <= extent[3]:
                    out.append({"kind": "cable", "design": design, "coords": pts, "bb": bb})


@_tahan_awalan
def read_dl_cables(paths, extent, feedback=None):
    """3.15.8: garis kabel Design Lite per desain (folder DROP/REJECT dilewati). Dipakai untuk mengenali area yang sudah
    didesain walaupun Design Lite tidak memuat titik HP desain itu (review Jambi 20-11-2026: desain 21100223893 hanya
    berisi FDT + kabel 24D). -> [dict(kind='cable', design, coords, bb)]"""
    out = []
    for path in paths:
        for fold, el in _dl_placemark(path):
            _dl_kabel(fold, el, extent, out)
    return out


def route_overlap(segs, cables, tol_m=5.0, step_m=2.0):
    """3.15.8: panjang jalur (segs: [(x1, y1, x2, y2)] WGS84) yang berada <= tol_m dari kabel tiap desain.
    -> (panjang_total_m, {desain: panjang_berimpit_m})"""
    import math
    if not segs:
        return 0.0, {}
    lat0 = sum(s[1] + s[3] for s in segs) / (2.0 * len(segs))
    kx, ky = _geo.m_per_deg(lat0)

    def dseg(px, py, a, b):
        ax, ay, bx, by = a[0] * kx, a[1] * ky, b[0] * kx, b[1] * ky
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ((dx * dx + dy * dy) or 1e-12)))
        return math.hypot(px - ax - t * dx, py - ay - t * dy)
    tol_deg = tol_m / min(kx, ky)
    total, hit = 0.0, {}
    for x1, y1, x2, y2 in segs:
        L = math.hypot((x2 - x1) * kx, (y2 - y1) * ky)
        n = max(1, int(L / step_m))
        for j in range(n):
            f = (j + 0.5) / n
            qx, qy = x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
            total += L / n
            seen = set()
            for c in cables:
                bb = c["bb"]
                if c["design"] in seen or qx < bb[0] - tol_deg or qx > bb[2] + tol_deg or qy < bb[1] - tol_deg \
                        or qy > bb[3] + tol_deg:
                    continue
                p = c["coords"]
                if any(dseg(qx * kx, qy * ky, p[i], p[i + 1]) <= tol_m for i in range(len(p) - 1)):
                    seen.add(c["design"])
                    hit[c["design"]] = hit.get(c["design"], 0.0) + L / n
    return total, hit


def _dl_titik(fold, el, extent, out):
    pt = None
    if not any(DL_SKIP_RX.search(f) for f in fold):
        for g in el.iter():
            if _strip(g.tag) == "Point":
                txt = " ".join(x.text or "" for x in g.iter() if _strip(x.tag) == "coordinates")
                v = txt.split()[0].split(",") if txt.split() else []
                if len(v) >= 2:
                    pt = (float(v[0]), float(v[1]))
                break
    if pt and extent[0] <= pt[0] <= extent[2] and extent[1] <= pt[1] <= extent[3]:
        d = {}
        for x in el.iter():
            xt = _strip(x.tag)
            if xt == "SimpleData":
                d[x.get("name")] = (x.text or "").strip()
            elif xt == "Data":
                d[x.get("name")] = "".join(v.text or "" for v in x if _strip(v.tag) == "value").strip()
        nm = ""
        for c in el:
            if _strip(c.tag) == "name":
                nm = (c.text or "").strip()
        code = _dl_code(d, nm)
        spl = SPL_RX.match(d.get("SPLITTERS", "") or "")
        leaf = " ".join(fold[-2:]).upper()
        is_fdt = not re.search(r"-D\d", code) and (
            re.search(r"-H\d+$", code) or (spl and re.search(r"\bFDT\b", leaf)))
        mfat = re.match(r"^(.+?-H\d+)-D\d+-\d+$", code) if not is_fdt else None
        if mfat:
            out.append({"kind": "fat", "code": code, "fdt": mfat.group(1), "x": pt[0], "y": pt[1],
                        "prem": _int(d.get("PREMISES"))})
        elif not is_fdt and DL_HP_RX.search(" ".join(fold[-1:])):
            out.append({"kind": "hp", "x": pt[0], "y": pt[1], "name": nm})
        elif not is_fdt and DL_POLE_RX.search(" ".join(fold[-1:])):
            out.append({"kind": "pole", "x": pt[0], "y": pt[1], "name": nm, "folder": fold[-1]})
        if is_fdt:
            colo = ""
            for k, v in d.items():
                if re.sub(r"[^A-Z]", "", (k or "").upper()).startswith("COLO") and v not in ("", "-"):
                    colo = v
            design = next((f for f in fold if DESIGN_RX.search(f)),
                          fold[-3] if len(fold) >= 3 else (fold[-1] if fold else ""))
            out.append({"kind": "fdt", "code": code, "x": pt[0], "y": pt[1],
                        "spl": int(spl.group(1)) if spl else None,
                        "ratio": int(spl.group(2)) if spl else None,
                        "prem": _int(d.get("PREMISES")), "colo": colo,
                        "design": design, "city": fold[2] if len(fold) > 2 else "",
                        "grp": fold[1] if len(fold) > 1 else ""})


@_tahan_awalan
def read_design_lite(paths, extent, feedback=None):
    """Titik FDT existing di Design Lite yang berada di dalam `extent`.
    Folder DROP/REJECT dilewati. Satu FDT bisa muncul di beberapa desain
    (desain induk + tiap cluster yang colo); SPLITTERS = pemakaian desain itu."""
    out = []
    for path in paths:
        if feedback:
            feedback.pushInfo("Reading existing network: %s" % os.path.basename(path))
        for fold, el in _dl_placemark(path):
            _dl_titik(fold, el, extent, out)
    return out


@_tahan_awalan
def _baca_dl_dua(paths, extent, feedback=None):
    """3.15.72: isi read_design_lite dan read_dl_cables dari SATU kali baca (dulu berkas harian dibaca dua kali)."""
    titik, kabel = [], []
    if feedback:
        feedback.pushInfo("Reading existing network: %s" % ", ".join(os.path.basename(p) for p in paths))
    for path in paths:
        for fold, el in _dl_placemark(path):
            _dl_titik(fold, el, extent, titik)
            _dl_kabel(fold, el, extent, kabel)
    return titik, kabel


# ---------- Profil proyek: angka diambil dari config desain otomatis (.sdproj) tim ----------
# splitter 1x4 (384) / 1x8 (480) / 1x4 (800): FDT maks terminasi, jarak HP->FAT maks (path length), kapasitas FAT.
PROFILES = [
    {"name": "Splitter 1x4 - FDT 384 HP, FAT 120 m", "key": "P384", "fdt_cap": 384, "fat_dist": 120, "fat_min": 8, "fat_max": 16,
     "fat_target": 15, "ratio": 4, "max_spl": 12, "hp_per_spl": 32},
    {"name": "Splitter 1x8 - FDT 480 HP, FAT 130 m", "key": "P480", "fdt_cap": 480, "fat_dist": 130, "fat_min": 8, "fat_max": 16,
     "fat_target": 15, "ratio": 8, "max_spl": 8, "hp_per_spl": 64},
    {"name": "Splitter 1x4 - FDT 800 HP, FAT 150 m", "key": "P800", "fdt_cap": 800, "fat_dist": 150, "fat_min": 8, "fat_max": 16,
     "fat_target": 15, "ratio": 4, "max_spl": 25, "hp_per_spl": 32},
]


def read_sdproj_rules(path):
    """Ambil aturan dari config desain otomatis (.sdproj = zip berisi config.xml): kapasitas FDT, FAT, jarak FAT."""
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("config.xml"))  # nosec B314
    out = {}
    for sp in root.iter("Specific"):
        sc = sp.get("scope") or ""
        cap = sp.find(".//NodeCapacityRule")
        dist = [d for d in sp.iter("NodeDistanceRule") if (d.findtext("Metric") or "") == "plength"]
        models = [m.text for m in sp.iter("ModelNumber")]
        if "FDT" in models and cap is not None and cap.findtext("Maximum"):
            out["fdt_cap"] = int(float(cap.findtext("Maximum")))
        if sc.startswith("(L:3") and cap is not None and cap.findtext("Maximum"):
            for k, t in (("fat_min", "Minimum"), ("fat_max", "Maximum"), ("fat_target", "Target")):
                if cap.findtext(t):
                    out[k] = int(float(cap.findtext(t)))
            if dist and dist[0].findtext("Maximum"):
                out["fat_dist"] = float(dist[0].findtext("Maximum"))
    return out


def resolve_profile(idx, ref_dir, feedback=None):
    """Profil bawaan, ditimpa angka dari .sdproj yang cocok di folder referensi (bila ada)."""
    prof = dict(PROFILES[max(0, min(idx, len(PROFILES) - 1))])
    prof["src"] = "bawaan plugin (dari config desain otomatis tim, Okt 2026)"
    if ref_dir and os.path.isdir(ref_dir):
        tok = {"P384": r"1\s*X\s*4(?!.*800)", "P480": r"1\s*X\s*8", "P800": r"800"}[prof["key"]]
        cands = [f for f in ref_files(ref_dir, "sdproj") if re.search(tok, os.path.basename(f), re.IGNORECASE)]
        if cands:
            pth = sorted(cands)[-1]
            try:
                prof.update(read_sdproj_rules(pth))
                prof["src"] = os.path.basename(pth)
            except Exception as e:
                if feedback:
                    feedback.reportError("Auto-design config %s not readable: %s" % (os.path.basename(cands[-1]), e), fatalError=False)
    prof["max_spl"] = min(prof["max_spl"], max(1, prof["fdt_cap"] // prof["hp_per_spl"])) if prof["key"] != "P480" else prof["max_spl"]
    return prof


def design_cluster_name(design):
    """'21113127175_APD Distribusi KMZ_RW 004 KALIDONI_20-07-2024' -> 'RW 004 KALIDONI'."""
    m = re.search(r"KMZ[_\s-]+(.+?)(?:[_\s-]+\d{1,2}[-_.]\d{1,2}[-_.]\d{2,4})?\s*$", design or "", re.IGNORECASE)
    return (m.group(1) if m else design or "").strip()


# ---------- Cache data referensi harian (Funnel / Design Lite / Feeder) ----------
# File harian dibaca penuh SEKALI per tanggal-versi, lalu disimpan per tile 0,2 derajat (~22 km).
# Run berikutnya (cluster lain, batch, rekan setim di laptop sama) hanya membuka tile di sekitar cluster.
_CACHE_VER = 9     # 3.15.74: Funnel + ID cluster, HP_PLAN; v8 = 3.15.72: deret titik biner ({"__b__": base64 float64}); v7 = {"__p__": [...]} + gzip level 1
_TILE = 0.2
_WORLD = (-180.0, -90.0, 180.0, 90.0)


def _qgis_profile_dir():
    """Folder profil QGIS. 3.15.8: skrip standalone (python-qgis-ltr.bat / QgsApplication tanpa profil) mendapat
    qgisSettingsDirPath() = '%APPDATA%\\python\\profiles\\default' (bukan profil QGIS), sehingga cache Funnel/Design Lite/
    FINDIM/paket jalan dibangun ulang di folder kedua (+-6 menit). Bila path itu bukan profil QGIS3, pakai profil QGIS
    'default' milik pengguna bila ada."""
    base = ""
    try:
        from qgis.core import QgsApplication
        base = QgsApplication.qgisSettingsDirPath() or ""
    except Exception:
        base = ""
    if base and "qgis3" in os.path.normcase(os.path.abspath(base)).replace("\\", "/").lower().split("/"):
        return base
    import sys as _sys
    if _sys.platform.startswith("win"):
        cands = [os.path.join(os.environ.get("APPDATA", ""), "QGIS", "QGIS3", "profiles", "default")]
    elif _sys.platform == "darwin":
        cands = [os.path.expanduser("~/Library/Application Support/QGIS/QGIS3/profiles/default")]
    else:
        cands = [os.path.expanduser("~/.local/share/QGIS/QGIS3/profiles/default")]
    for c in cands:
        if c and os.path.isdir(c):
            return c
    return base


def _cache_root():
    env = os.environ.get("SERANTA_CACHE_DIR") or ""
    if env:
        return env
    return os.path.join(_qgis_profile_dir() or os.path.expanduser("~"), "seranta_cache")


def _tile_keys(bb):
    import math
    x0, y0 = int(math.floor(bb[0] / _TILE)), int(math.floor(bb[1] / _TILE))
    x1, y1 = int(math.floor(bb[2] / _TILE)), int(math.floor(bb[3] / _TILE))
    if (x1 - x0 + 1) * (y1 - y0 + 1) > 400:          # objek raksasa (mis. batas kota): satu tile khusus
        return ["big"]
    return ["%d_%d" % (i, j) for i in range(x0, x1 + 1) for j in range(y0, y1 + 1)]


def _rec_bb(r):
    return r["bb"] if "bb" in r else (r["x"], r["y"], r["x"], r["y"])


_ANGKA = (float, int)
from itertools import chain as _chain  # noqa: E402
from array import array as _larik  # noqa: E402
import base64 as _b64  # noqa: E402


def _jenc(o):
    """Ubah objek cache ke bentuk JSON tanpa kehilangan tipe (tuple/set) - pengganti pickle (aman untuk data cache).
    3.15.42: jalur cepat untuk titik koordinat (tuple berisi angka saja, jutaan buah di poligon Funnel): hasilnya sama
    persis, tanpa memanggil _jenc per angka (dulu +-37 detik untuk Funnel EXISTING)."""
    t = type(o)
    if t is tuple:
        if all(type(v) in _ANGKA for v in o):
            return {"__t__": list(o)}
        return {"__t__": [_jenc(v) for v in o]}
    if t is list:
        # 3.15.42 (cache v7): deret titik [(x, y), ...] float -> {"__p__": [x0, y0, x1, y1, ...]}. Dulu tiap titik jadi
        # objek {"__t__": [x, y]} (jutaan objek: Funnel EXISTING +-60 detik encode + tulis). _jdec mengembalikannya ke
        # list tuple (x, y) yang sama persis. Pemeriksaan tipe memakai map/set (tingkat C), bukan loop Python.
        if o and set(map(type, o)) == {tuple} and set(map(len, o)) == {2}:
            flat = list(_chain.from_iterable(o))
            if set(map(type, flat)) == {float}:
                if len(flat) >= 16:          # 3.15.72: float64 apa adanya, tanpa ubah ke teks dan kembali
                    return {"__b__": _b64.b64encode(_larik("d", flat).tobytes()).decode("ascii")}
                return {"__p__": flat}
        return [_jenc(v) for v in o]
    if t is float or t is int or t is str or o is None:
        return o
    if isinstance(o, dict):
        return {str(k): _jenc(v) for k, v in o.items()}
    if isinstance(o, tuple):
        return {"__t__": [_jenc(v) for v in o]}
    if isinstance(o, (set, frozenset)):
        return {"__s__": [_jenc(v) for v in sorted(o, key=str)]}
    if isinstance(o, list):
        return [_jenc(v) for v in o]
    return o


def _jdec(d):
    if len(d) != 1:
        return d
    if "__b__" in d:
        v = _larik("d")
        v.frombytes(_b64.b64decode(d["__b__"]))
        it = iter(v)
        return list(zip(it, it))
    if "__p__" in d and len(d) == 1:
        it = iter(d["__p__"])
        return list(zip(it, it))
    if "__t__" in d and len(d) == 1:
        return tuple(d["__t__"])
    if "__s__" in d and len(d) == 1:
        return set(d["__s__"])
    return d


def _jdump(obj, path, gz=False):
    import gzip
    import json
    # dumps = encoder C (dump selalu Python murni, lambat); str = sudah JSON (3.15.72)
    s = obj if isinstance(obj, str) else json.dumps(_jenc(obj), separators=(",", ":"))
    if gz:
        # 3.15.42: kompresi level 1 (dulu bawaan 9: 66 detik untuk cache Funnel EXISTING, kini +-4 detik; berkas +-10%
        # lebih besar). Isi setelah dibuka sama persis, jadi pembacaan cache dan hasil QC tidak berubah.
        with gzip.open(path, "wt", encoding="utf-8", compresslevel=1) as fh:
            fh.write(s)
    else:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(s)


def _jload(path, gz=False):
    import gzip
    import json
    op = gzip.open if gz else open
    with op(path, "rt", encoding="utf-8") as fh:
        return json.load(fh, object_hook=_jdec)


def _sumber_arsip(arsip_u):
    """3.15.65: ' + arsip HP n cluster' (teks lama bila hanya arsip HP) dengan rincian KMZ APD / arsip desain tim."""
    if not arsip_u:
        return ""
    n_apd = sum(1 for a in arsip_u if a[1] == "KMZ APD")
    n_ard = sum(1 for a in arsip_u if a[1] == _lintas.ARSIP_DESAIN_TANDA)
    n_ars = len(arsip_u) - n_apd - n_ard
    return "".join(x for x in (" + arsip HP %d cluster" % n_ars if n_ars else "",
                               " + KMZ desain APD %d desain" % n_apd if n_apd else "",
                               " + arsip desain tim %d desain" % n_ard if n_ard else "") if x)


class _tanpa_gc(object):
    """3.15.72: jeda pengumpul sampah siklik saat jutaan titik dibuat / dibaca (tanpa siklus; memori tetap dilepas lewat
    hitungan rujukan). Hanya kecepatan, isi data tidak berubah."""
    def __enter__(self):
        import gc
        self._aktif = gc.isenabled()
        gc.disable()

    def __exit__(self, *a):
        import gc
        if self._aktif:
            gc.enable()
        return False


def _cache_bangun(d, path, recs):
    """Tulis satu cache tile (folder sementara lalu ganti nama)."""
    import json
    import shutil
    tiles = {}
    for i, r in enumerate(recs):
        r["_id"] = i
        teks = json.dumps(_jenc(r), separators=(",", ":"))
        for t in _tile_keys(_rec_bb(r)):
            tiles.setdefault(t, []).append(teks)
    tmp = d + ".tmp%d" % os.getpid()
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    try:
        for t, lst in tiles.items():
            _jdump("[%s]" % ",".join(lst), os.path.join(tmp, t + ".json.gz"), gz=True)
        _jdump({"tiles": sorted(tiles), "n": len(recs), "src": path}, os.path.join(tmp, "index.json"))
        shutil.rmtree(d, ignore_errors=True)
        os.replace(tmp, d)
    finally:
        # 3.15.8: folder sementara tidak boleh tertinggal bila penulisan gagal (dulu tersisa funnel_*.tmp<pid>)
        shutil.rmtree(tmp, ignore_errors=True)


def cached_read(kind, path, extent, parser, feedback=None):
    with _tanpa_gc():
        return _cached_read(kind, path, extent, parser, feedback)


def _cached_read(kind, path, extent, parser, feedback=None):
    """Baca `path` lewat cache tile. `parser(paths, extent, feedback)` -> list dict (punya bb atau x/y)."""
    import shutil
    try:
        root = _cache_root()
        d = _cache_dir_for(kind, path)
        idx = os.path.join(d, "index.json")
        if not os.path.exists(idx):
            if feedback:
                feedback.pushInfo("Building %s cache (once per file version; later runs are much faster): %s"
                                  % (kind, os.path.basename(path)))
            if kind in ("designlite", "dlcable"):
                # 3.15.72: Design Lite dibaca sekali; cache pasangannya ikut dibuat bila belum ada
                titik_, kabel_ = _baca_dl_dua([path], _WORLD, feedback)
                recs, lain_, kind2_ = (titik_, kabel_, "dlcable") if kind == "designlite" else (kabel_, titik_, "designlite")
                try:
                    d2_ = _cache_dir_for(kind2_, path)
                    if not os.path.exists(os.path.join(d2_, "index.json")):
                        _cache_bangun(d2_, path, lain_)
                except Exception as e_d2:
                    _log.note(e_d2)              # dibuat nanti saat dibutuhkan
            else:
                recs = parser([path], _WORLD, feedback)
            _cache_bangun(d, path, recs)
            # bersihkan cache lama untuk file sejenis (> 10 hari) dan folder sementara yatim (QGIS ditutup saat cache
            # sedang dibangun) yang berumur > 1 jam
            import time
            for old in os.listdir(root):
                op = os.path.join(root, old)
                age_ = time.time() - os.path.getmtime(op)
                if op != d and ((old.startswith(kind + "_") and age_ > 10 * 86400) or
                                (re.search(r"\.tmp\d+$", old) and os.path.isdir(op) and age_ > 3600)):
                    shutil.rmtree(op, ignore_errors=True)
        have = set(_jload(idx)["tiles"])
        out, seen = [], set()
        for t in [k for k in _tile_keys(extent) if k in have] + (["big"] if "big" in have else []):
            for r in _jload(os.path.join(d, t + ".json.gz"), gz=True):
                bb = _rec_bb(r)
                if r["_id"] in seen or bb[2] < extent[0] or bb[0] > extent[2] or bb[3] < extent[1] or bb[1] > extent[3]:
                    continue
                seen.add(r["_id"])
                out.append(r)
        return out
    except Exception as e:
        if feedback:
            feedback.reportError("%s cache not used (%s); reading the file directly." % (kind, e), fatalError=False)
        return parser([path], extent, feedback)


def _cache_dir_for(kind, path):
    import hashlib
    st = os.stat(path)
    key = hashlib.sha256(("%s|%s|%d|%d|%d" % (kind, os.path.abspath(path).lower(), st.st_size,
                                              int(st.st_mtime), _CACHE_VER)).encode("utf-8")).hexdigest()[:16]
    return os.path.join(_cache_root(), "%s_%s" % (kind, key))


def siapkan_cache_referensi(ref_dir, feedback=None, stop=None):
    """3.15.49 (arahan pengguna 14 Des 2026: run awal jangan lama): cache tile Funnel / Design Lite / kabel Design Lite /
    feeder versi terbaru dibangun di LATAR BELAKANG (dipanggil beberapa detik setelah QGIS / aplikasi terbuka), sehingga
    Survey QC pertama tidak lagi menunggu pembacaan KMZ referensi besar (Funnel EXISTING 81 MB +-30 detik). Isi cache
    sama persis dengan yang dibangun saat Run (fungsi yang sama). -> [(kind, berkas, detik)] yang baru dibangun."""
    import time
    if not ref_dir or not os.path.isdir(ref_dir):
        return []
    tugas = [("funnel", "funnel", read_funnel), ("designlite", "designlite", read_design_lite),
             ("designlite", "dlcable", read_dl_cables), ("feeder", "feeder", read_feeder)]
    out = []
    for jenis, kind, parser in tugas:
        for fp, _tg, _nv in latest_per_kind(ref_files(ref_dir, jenis)):
            if stop is not None and stop():
                return out
            try:
                if os.path.exists(os.path.join(_cache_dir_for(kind, fp), "index.json")):
                    continue
                t0 = time.time()
                cached_read(kind, fp, (0.0, 0.0, 0.0, 0.0), parser, feedback)
                out.append((kind, os.path.basename(fp), round(time.time() - t0, 1)))
            except Exception as e:      # noqa: BLE001 - berkas rusak: Run akan melaporkannya sendiri
                _log.note(e)
    return out


@_tahan_awalan
def read_feeder(paths, extent, feedback=None):
    """Semua garis (LineString) di KMZ feeder: jalur feeder/kabel existing."""
    out = []
    for path in paths:
        if feedback:
            feedback.pushInfo("Reading feeder: %s" % os.path.basename(path))
        with _kml_stream(path) as src:
            stack = []
            for ev, el in ET.iterparse(src, events=("start", "end")):  # nosec B314
                t = _strip(el.tag)
                if ev == "start" and t == "Folder":
                    stack.append(None)
                elif ev == "end" and t == "name" and stack and stack[-1] is None:
                    stack[-1] = (el.text or "").strip()
                elif ev == "end" and t == "Folder":
                    stack.pop()
                    el.clear()
                elif ev == "end" and t == "Placemark":
                    fold = [f for f in stack if f]
                    for g in el.iter():
                        if _strip(g.tag) == "LineString":
                            txt = " ".join(x.text or "" for x in g.iter() if _strip(x.tag) == "coordinates")
                            pts = []
                            for tok in txt.split():
                                v = tok.split(",")
                                if len(v) >= 2:
                                    pts.append((float(v[0]), float(v[1])))
                            if len(pts) >= 2:
                                bb = _bbox(pts)
                                if bb[2] >= extent[0] and bb[0] <= extent[2] and bb[3] >= extent[1] and bb[1] <= extent[3]:
                                    out.append({"coords": pts, "bb": bb, "folder": " / ".join(fold[-2:])})
                    el.clear()
    return out


def seg_dist_m(x, y, a, b):
    import math
    kx, ky = _geo.m_per_deg(y)
    ax, ay, bx, by, px, py = a[0] * kx, a[1] * ky, b[0] * kx, b[1] * ky, x * kx, y * ky
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ((dx * dx + dy * dy) or 1e-12)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def group_fdt(entries, dist, same_m=150.0):
    """Gabungkan entri per FDT fisik (kode sama, lokasi < same_m meter; kode FDT unik per perangkat, jadi ikon yang
    bergeser puluhan meter di desain lain tetap FDT yang sama - Handbook KMZ kasus 14 'ikon FDT tidak presisi').
    Pemakaian splitter = jumlah SPLITTERS dari semua desain yang memakai FDT itu."""
    groups = []
    for e in entries:
        for g in groups:
            if g["code"] == e["code"] and dist(g["x"], g["y"], e["x"], e["y"]) < same_m:
                g["items"].append(e)
                break
        else:
            groups.append({"code": e["code"], "x": e["x"], "y": e["y"], "items": [e]})
    for g in groups:
        g["spread_m"] = max((dist(g["x"], g["y"], e["x"], e["y"]) for e in g["items"]), default=0.0)
    codes = {}
    for g in groups:
        codes.setdefault(g["code"], []).append(g)
    for g in groups:
        per = {}
        for e in g["items"]:
            k = re.sub(r"[^A-Z0-9]", "", e["design"].upper())
            if k not in per or (e["spl"] or 0) > (per[k]["spl"] or 0):
                per[k] = e
        g["designs"] = sorted(per.values(), key=lambda e: -(e["spl"] or 0))
        g["used"] = sum(e["spl"] or 0 for e in g["designs"])
        g["prem"] = sum(e["prem"] or 0 for e in g["designs"])
        g["dup_loc"] = len(codes[g["code"]]) > 1
    return groups


def read_reservations(path):
    """COLO_RENCANA.csv: tanggal;cluster;fdt;splitter;hp (rencana colo yang belum masuk Design Lite)."""
    import csv
    rows = []
    if path and os.path.exists(path):
        with open(path, newline="", encoding="utf-8-sig") as fh:
            for r in csv.reader(fh, delimiter=";"):
                if len(r) >= 4 and r[0].strip().lower() != "tanggal":
                    rows.append([c.strip() for c in r[:6]] + [""] * (6 - len(r[:6])))
    return rows


def write_reservations(path, rows):
    import csv
    tmp = path + ".tmp"     # 3.15.61: tulis atomik (folder bersama tersinkron tidak pernah melihat berkas setengah jadi)
    with open(tmp, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["tanggal", "cluster", "fdt", "splitter", "hp", "id_cluster"])
        w.writerows(rows)
    os.replace(tmp, path)


# 3.15.61: folder referensi bersama tim -> tiap laptop menulis COLO_RENCANA_<laptop>.csv, semua COLO_RENCANA*.csv dibaca
COLO_POLA = re.compile(r"^COLO_RENCANA.*\.csv$", re.IGNORECASE)


def colo_berkas(folder):
    """Berkas rencana colo yang DITULIS laptop ini."""
    return os.path.join(folder, "COLO_RENCANA_%s.csv" % _lintas.nama_laptop())


def read_reservations_folder(folder):
    """3.15.61: rencana colo semua laptop (COLO_RENCANA*.csv, juga berkas lama & salinan konflik sinkronisasi). Satu
    cluster tercatat di beberapa berkas -> baris bertanggal terbaru yang dipakai (tanggal sama: berkas yang diubah paling
    akhir); baris tanpa FDT = rencana cluster itu dibatalkan. Satu berkas lama saja = isi berkas itu (sama dengan 3.15.60)."""
    if not folder or not os.path.isdir(folder):
        return []
    semua = []
    for p in _lintas.berkas_bersama(folder, COLO_POLA):
        mt = os.path.getmtime(p)
        for r in read_reservations(p):
            semua.append(((_lintas._tgl_ord(r[0]), mt), r))
    best = {}
    for s, r in semua:
        if r[1] not in best or s > best[r[1]]:
            best[r[1]] = s
    return [r for s, r in semua if s == best[r[1]] and r[2]]


# ---------- Jenis tiang: existing (EP/EXT/TE) atau baru (NP) ----------
EXIST_RX = re.compile(r"\b(ep|ext|exs|exist\w*|eksist\w*|existing|te|tiang ?eksisting)\b|^(ep|te|ext)[\s\-_]?\d",
                      re.IGNORECASE)
NEW_RX = re.compile(r"\b(np|new|baru)\b|^np[\s\-_]?\d", re.IGNORECASE)


# ---------- Dasar teknis aturan tiang (lihat DASAR_ATURAN.md di folder plugin) ----------
# [R1] Lendutan (sag) kabel udara: 2% panjang gawang (spesifikasi teknis FTTH operator nasional PED F-002-2015); nilai dari profil
#      standar (profiles/*.json, kunci sag_pct). Nilai lama 1% (catatan aplikasi pabrikan) hanya untuk kabel tegang tinggi.
# [R2] Ruang bebas vertikal kabel komunikasi: jalan dilalui truk 4,7 m (15,5 ft); jalur pejalan 2,9 m (9,5 ft)
#      (NESC Tabel 232-1). Indonesia: Permen PU 20/PRT/M/2010 Ps.12(6) utilitas di atas jalan >= 5 m -> dipakai 5,0 m.
# [R3] Kedalaman tanam tiang ~10% panjang + 0,6 m (2 ft) (pedoman distribusi utilitas, PRE-CNS-002).
# [R4] Bentang maksimum kabel udara FTTH kecil (mini ADSS/drop): 68 m rekomendasi, 80 m kasus khusus
#      (datasheet kabel drop pabrikan; mini ADSS 80 m).
# [R5] Praktik lapangan Indonesia: jarak tiang 50-60 m, tiang 7 m umum, 9 m untuk jalan lebar/kendaraan tinggi
#      (kajian perguruan tinggi); Perwali Tangsel 47/2019: tiang FO 7-11 m, jarak maks 50 m.
SAG_RATIO = 0.02          # [R1] bawaan bila profil tidak memuat sag_pct
CLEAR_ROAD = 5.0          # Permen PU 20/PRT/M/2010 Ps.12(6): utilitas di atas jalan >= 5 m (NESC 4,7 m) [R2]
CABLE_MAX_SPAN = 80.0     # [R4] meter
POLE_TOP_MARGIN = 0.3     # jarak klem kabel dari puncak tiang (asumsi praktik)
# Tinggi dari nama: '7M', 'Tiang 9 Meter', 'T6', 'T-7', 'NP7', 'NP 9'. BUKAN nomor urut 'NP-11', 'NP-07', 'EP-12'
# (review Jambi 2026: NP-11/NP-12/NP-13 terbaca tinggi 11/12/13 m). Tanda hubung = nomor urut; NP+angka tanpa 'M'
# hanya dibaca tinggi untuk 6/7/9 m (tinggi tiang FTTH umum); 11-13 m wajib bersatuan 'M'/'meter'.
HEIGHT_RX = re.compile(r"(?:^|[^0-9])(6|7|9|11|12|13)(?:[.,]\d)?\s*(?:m\b|meter|M\b)"
                       r"|\bT\s*-?\s*(6|7|9|11|12|13)\b|\b(?:NP|EP|TE|EXT)\s?(6|7|9)\b(?!\s*[-_.]\s*\d)",
                       re.IGNORECASE)


def pole_height(folders, name):
    """Tinggi tiang (m) dari nama/folder, mis. 'NP 7M', 'T6', 'Tiang 9 Meter', folder 'NP 6'."""
    for t in [name or ""] + list(reversed(folders or [])):
        m = HEIGHT_RX.search(" " + t + " ")
        if m:
            return float(m.group(1) or m.group(2) or m.group(3))
    return None


SPAN_REG = 50.0           # batas jarak antar tiang di regulasi daerah (Perwal Yogyakarta/Tangsel/Pekalongan, rancangan Permen Kominfo 2018)

# 3.15.33: kota yang Perwal-nya membatasi jarak tiang 50 m. Rentang 50-60 m di kota ini = PERINGATAN (tidak reject);
# di daerah lain tidak ditulis sama sekali. Batas reject tetap > 60 m (Handbook) untuk semua daerah.
PERWAL_SPAN_50 = (("YOGYAKARTA", "Perwal Kota Yogyakarta 13/2018"),
                  ("TANGERANG SELATAN", "Perwal Kota Tangerang Selatan 47/2019"),
                  ("TANGSEL", "Perwal Kota Tangerang Selatan 47/2019"),
                  ("PEKALONGAN", "Perwal Kota Pekalongan 21/2024"))


def perwal_span_50(kota, kecamatan=""):
    """Nama Perwal 50 m yang berlaku untuk kota HPDB, atau None. KAB. PEKALONGAN tidak termasuk (Perwal hanya Kota);
    'PEKALONGAN' tanpa awalan dianggap Kota hanya bila kecamatannya Pekalongan Barat/Timur/Utara/Selatan."""
    s = " ".join(re.sub(r"[_.]+", " ", str(kota or "")).split()).upper()
    if not s or re.match(r"^(KAB|KABUPATEN)\b", s):
        return None
    is_kota = bool(re.match(r"^(KOTA|KOTAMADYA)\b", s))
    nm = re.sub(r"^(KOTAMADYA|KOTA)\s+(ADM\s+|ADMINISTRASI\s+)?", "", s).strip()
    for k_, lab_ in PERWAL_SPAN_50:
        if nm == k_:
            if k_ == "PEKALONGAN" and not is_kota and \
                    not " ".join(str(kecamatan or "").split()).upper().startswith("PEKALONGAN"):
                return None
            return lab_
    return None


def remarks_data_kosong(msg):
    """Remarks Reject untuk cluster yang KMZ-nya tidak memuat tiang atau garis jalur (alat berhenti sebelum QC).
    Dasar: kabel udara harus ditumpu tiang (USDA RUS 1751F-630: bentang = jarak dua titik tumpu kabel); desain tanpa garis
    jalur tidak bisa dinilai sama sekali. -> dict remarks atau None bila bukan kasus ini."""
    if "No pole points" in (msg or ""):
        t = ("Reject: KMZ tanpa titik tiang (folder POLE kosong/tidak terbaca): jalur kabel tidak ditumpu tiang, "
             "lengkapi titik tiang NP/EP di KMZ lalu ajukan ulang")
    elif "No pole or route folder" in (msg or ""):
        fd = re.search(r"Folders found: ([^.]*)", msg or "")
        t = ("Reject: KMZ tanpa folder tiang/jalur yang terbaca (folder ada: %s): titik tiang dan garis jalur kabel wajib "
             "ada di KMZ, lengkapi lalu ajukan ulang" % ((fd.group(1).strip() or "-") if fd else "-"))[:255]
    elif "No route lines" in (msg or ""):
        t = ("Reject: KMZ tanpa garis jalur kabel (folder CABLE/ROUTE kosong/tidak terbaca): lengkapi garis jalur di KMZ "
             "lalu ajukan ulang")
    else:
        return None
    return {"status": "REJECT", "text": t, "length": len(t), "used": [t], "dropped": [], "notes": []}


def trace_spans(seg_list, loops=False):
    """Gabungkan ruas jalur menjadi rentang tiang-ke-tiang: berjalan dari tiang melewati titik belok tanpa tiang
    (simpul 'X' berderajat 2) sampai bertemu tiang lain, percabangan, atau ujung. -> [(simpul_a, simpul_b, panjang, titik)]"""
    adj = {}
    for idx, (ka, kb, L, a, b) in enumerate(seg_list):
        adj.setdefault(ka, []).append((idx, kb))
        adj.setdefault(kb, []).append((idx, ka))
    used, out = set(), []

    def walk(start, idx0, nxt):
        ka, kb, L, a, b = seg_list[idx0]
        pts = [a, b] if ka == start else [b, a]
        total, cur, prev_idx = L, nxt, idx0
        seen = {idx0}
        while cur[0] == "X" and len(adj.get(cur, [])) == 2:
            nb = [e for e in adj[cur] if e[0] != prev_idx]
            if not nb or nb[0][0] in seen:
                break
            idx, other = nb[0]
            seen.add(idx)
            sa, sb, l2, p1, p2 = seg_list[idx]
            pts.append(p2 if sa == cur else p1)
            total += l2
            prev_idx, cur = idx, other
        return cur, total, pts, seen
    starts = [k for k in adj if k[0] == "P"] + [k for k in adj if k[0] == "X" and len(adj[k]) != 2]
    for st in starts:
        for idx, nxt in adj[st]:
            if idx in used:
                continue
            end, total, pts, seen = walk(st, idx, nxt)
            used |= seen
            out.append((st, end, total, pts))
    if loops:
        # 3.13.0: lingkar jalur yang SEMUA simpulnya titik belok tanpa tiang (tidak ada titik awal di atas) dulu tidak
        # pernah ditelusuri sehingga tidak dinilai sama sekali
        for idx0, (ka, kb, L, a, b) in enumerate(seg_list):
            if idx0 in used:
                continue
            end, total, pts, seen = walk(ka, idx0, kb)
            used |= seen
            out.append((ka, end, total, pts))
    return out


POLE_ON_LINE_M = 3.0      # tiang <= 3 m dari garis jalur dianggap penyangga kabel (akurasi GPS ponsel 3-5 m)


def split_spans_at_poles(spans, poles, pidx, tol_m):
    """Pecah rentang tiang-ke-tiang di tiang lain yang berada <= tol_m dari garis (antara kedua ujung).
    -> (rentang baru, set indeks tiang yang ditemukan di tengah garis)."""
    import math
    out, found = [], set()
    for ka, kb, L, pts in spans:
        if len(pts) < 2:
            out.append((ka, kb, L, pts))
            continue
        lat = pts[0].y()
        kx, ky = _geo.m_per_deg(lat)
        xy = [(p.x() * kx, p.y() * ky) for p in pts]
        cum = [0.0]
        for i in range(1, len(xy)):
            cum.append(cum[-1] + math.hypot(xy[i][0] - xy[i - 1][0], xy[i][1] - xy[i - 1][1]))
        tot = cum[-1] or 1e-9
        xs = [p.x() for p in pts]
        ys = [p.y() for p in pts]
        pad = tol_m / 111320.0 * 2
        try:
            from qgis.core import QgsRectangle
            cand = pidx.intersects(QgsRectangle(min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad))
        except Exception:
            cand = range(len(poles))
        ends = {k[1] for k in (ka, kb) if k[0] == "P"}
        hits = []
        for qi in cand:
            if qi in ends:
                continue
            px, py = poles[qi].x() * kx, poles[qi].y() * ky
            best = None
            for i in range(len(xy) - 1):
                ax, ay = xy[i]
                bx, by = xy[i + 1]
                dx, dy = bx - ax, by - ay
                ll = dx * dx + dy * dy
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ll)) if ll else 0.0
                d = math.hypot(px - ax - t * dx, py - ay - t * dy)
                if best is None or d < best[0]:
                    best = (d, cum[i] + t * math.sqrt(ll), i, t)
            if best and best[0] <= tol_m and 1.0 < best[1] < tot - 1.0:
                hits.append((best[1], qi, best[2], best[3]))
        if not hits:
            out.append((ka, kb, L, pts))
            continue
        hits.sort()
        prev_key, prev_ch, prev_pts = ka, 0.0, [pts[0]]
        vi = 0
        for ch, qi, seg_i, t in hits:
            found.add(qi)
            while vi < seg_i:
                vi += 1
                prev_pts.append(pts[vi])
            piece = prev_pts + [poles[qi]]
            out.append((prev_key, ("P", qi), (ch - prev_ch) * L / tot, piece))
            prev_key, prev_ch, prev_pts = ("P", qi), ch, [poles[qi]]
        prev_pts += pts[vi + 1:]
        out.append((prev_key, kb, (tot - prev_ch) * L / tot, prev_pts))
    return out, found


def line_mid(pts):
    """Titik tengah (berdasarkan panjang) dari polyline QgsPointXY."""
    import math
    if len(pts) == 1:
        return pts[0]
    ls = [math.hypot(pts[i + 1].x() - pts[i].x(), pts[i + 1].y() - pts[i].y()) for i in range(len(pts) - 1)]
    half, acc = sum(ls) / 2.0, 0.0
    for i, seg in enumerate(ls):
        if acc + seg >= half and seg > 0:
            t = (half - acc) / seg
            return QgsPointXY(pts[i].x() + t * (pts[i + 1].x() - pts[i].x()), pts[i].y() + t * (pts[i + 1].y() - pts[i].y()))
        acc += seg
    return pts[-1]


def seg_text(segs, notes=None):
    """Teks satu standar sebagai bagian-bagian berlabel, masing-masing dengan statusnya sendiri:
    'Label [OK]: ...  |  Label [CEK]: ...'. segs = [(label, status, teks)], status True/False/None atau teks
    ('WARNING', 'INFO'). Tujuannya: setiap jenis temuan ditulis di bagiannya sendiri, sehingga pembaca langsung tahu
    bagian mana yang membuat standar [CEK] (revisi 3.14.1). Status standar sendiri dihitung seperti sebelumnya."""
    tag = {True: "OK", False: "CEK", None: "--"}
    out = ["%s [%s]: %s" % (lb, tag.get(st, st) if not isinstance(st, str) else st, tx) for lb, st, tx in segs if lb]
    out += [n for n in (notes or []) if n]
    return " | ".join(out)


def std4_text(s4):
    """Teks standar 4 dibagi per jenis temuan agar tidak tercampur (revisi 3.14.1): 'HP duplikat' HANYA memuat rumah yang
    tercatat dua kali (koordinat/label/ID sama, juga lintas cluster); selisih/pasangan HPDB-KMZ ditulis di bagian
    'Kecocokan HPDB-KMZ'; ID cluster yang dipakai cluster lain ditulis terpisah. Setiap bagian punya status sendiri
    sehingga terlihat bagian mana yang membuat standar 4 [CEK]. Status standar 4 sendiri tidak berubah."""
    tag = {True: "OK", False: "CEK", None: "--"}
    items, warn, scope = s4.get("dup_items") or [], s4.get("dup_warn") or [], s4.get("dup_scope") or []
    if items:
        dup_t = "; ".join(items)
    else:
        dup_t = "tidak ada" + (" (dicek: %s)" % ", ".join(scope) if scope else "")
    if warn:
        dup_t += "; perlu dicek, belum tentu duplikat: " + "; ".join(warn)
    segs = ["HP duplikat [%s]: %s" % (tag[not items], dup_t)]
    if s4.get("idc"):
        segs.append("ID cluster ganda [CEK]: %s" % s4["idc"])
    m_ok, m_t = s4.get("match", (None, "-"))
    segs.append("Kecocokan HPDB-KMZ [%s]: %s" % (tag[m_ok], m_t))
    return " | ".join(segs)


def hull_ring(pts):
    """Garis tepi cembung (convex hull) TERTUTUP dari sekumpulan titik QgsPointXY, atau None bila < 3 titik berbeda /
    segaris. Dipakai untuk temuan yang menyangkut SEKELOMPOK titik (mis. CLUSTER_LAIN_DIGABUNG): titik-titik itu
    tidak berurutan, sehingga bila langsung disambung menjadi polyline hasilnya garis silang-menyilang/paku
    (kasus 9 Nov 2026, 3.14.0: 130 HP disambung urut baris HPDB). Monotone chain (Andrew 1979), tanpa pustaka luar."""
    q = sorted({(round(p.x(), 9), round(p.y(), 9)) for p in pts})
    if len(q) < 3:
        return None

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for c in q:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], c) <= 0:
            lower.pop()
        lower.append(c)
    for c in reversed(q):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], c) <= 0:
            upper.pop()
        upper.append(c)
    ring = lower[:-1] + upper[:-1]
    if len(ring) < 3:
        return None
    ring.append(ring[0])
    return [QgsPointXY(x, y) for x, y in ring]


def attach_height(h, embed_frac=1.0 / 6.0):
    """Tinggi klem kabel di atas tanah: tinggi - tanam - margin puncak [R3].
    Tanam bawaan = 1/6 panjang tiang (standar konstruksi jaringan distribusi PLN, Keputusan Direksi 473.K/DIR/2010
    Buku 3); embed_frac <= 0 memakai aturan lama 10% + 0,6 m."""
    tanam = h * embed_frac if embed_frac and embed_frac > 0 else 0.1 * h + 0.6
    return h - tanam - POLE_TOP_MARGIN


def pole_kind(folders, name):
    """'existing' / 'new' / '' dari nama tiang lalu folder terdalam."""
    for t in [name or ""] + list(reversed(folders or [])):
        if NEW_RX.search(t):
            return "new"
        if EXIST_RX.search(t):
            return "existing"
    # 3.15.8: folder tinggi saja di bawah POLE ('6M', '7 M', 'T6', '9 METER') tanpa NP/EP = tiang baru yang dipesan
    # dengan tinggi tertentu (KMZ Tegal Pengabean RW 01: POLE / 6M, POLE / 7M -> 59 tiang 'tidak dikenali').
    # Tiang eksisting di folder EP/Ext sudah dikenali lebih dulu di atas.
    if any(re.match(r"^\s*(t\s*\d{1,2}|\d{1,2}\s*(m|meter|mtr)?)\s*$", f or "", re.IGNORECASE) for f in (folders or [])):
        return "new"
    return ""


# Ikon KMZ disertakan di dalam file KMZ (folder files/) sehingga tampil tanpa internet dan tanpa layanan pihak ketiga.
KML_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "kml")


def kmz_icon(name):
    return "files/%s.png" % name


def kmz_add_icons(z, kml_text):
    """Tambahkan ke arsip KMZ semua ikon files/<nama>.png yang dirujuk di kml_text."""
    for nm in sorted(set(re.findall(r"files/([A-Za-z0-9_-]+)\.png", kml_text))):
        src = os.path.join(KML_ICON_DIR, nm + ".png")
        if os.path.isfile(src):
            z.write(src, "files/%s.png" % nm)



# ---------- POLE.kmz rapi: POLE / NP / T<tinggi> / NP-01 ... dan POLE / EP / EP-01 ... ----------
_GENERIC_POLE_RX = re.compile(r"^\s*(?:untitled( placemark)?|placemark|tanpa nama|titik|point|pole|tiang|np|ep|te|ext\w*"
                              r"|exs|existing|eksisting|new|baru|t\s*\d+|(?:np|ep|t)?\s*\d+(?:[.,]\d)?\s*m(?:eter)?)"
                              r"(?:\s+(?:[a-z]{2,7}|\d+\s*m))*\s*$", re.IGNORECASE)


def _natkey(t):
    return [int(x) if x.isdigit() else x.upper() for x in re.split(r"(\d+)", t or "")]


def tidy_pole_names(names, kinds):
    """Nama tiang spesifik & unik dipertahankan; nama umum ('NP', '7M', 'EXT XYZ', 'Untitled Placemark', kosong)
    atau ganda diberi nomor lanjut: NP-01, NP-02 / EP-01 ... Mengembalikan (nama_baru, jumlah_diganti)."""
    out, used, todo = list(names), set(), []
    cnt = {}
    for nm in names:
        k = (nm or "").strip().upper()
        cnt[k] = cnt.get(k, 0) + 1
    for i, nm in enumerate(names):
        nm = (nm or "").strip()
        # nama yang dipakai berulang (mis. 'NP7' untuk semua tiang) dianggap nama kelas, bukan nama tiang
        if nm and re.search(r"\d", nm) and not _GENERIC_POLE_RX.match(nm) and cnt[nm.upper()] == 1:
            used.add(nm.upper())
            out[i] = nm
        else:
            todo.append(i)
    nxt = {}
    width = 3 if len(names) > 99 else 2
    for i in todo:
        pre = "EP" if kinds[i] == "existing" else "NP"
        n = nxt.get(pre, 0)
        while True:
            n += 1
            cand = "%s-%0*d" % (pre, width, n)
            if cand.upper() not in used:
                break
        nxt[pre] = n
        used.add(cand.upper())
        out[i] = cand
    return out, len(todo)


def _xe(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def _file_uri(path):
    """file:///C:/... untuk tautan HTML & NetworkLink KML (tanpa awalan path panjang '\\\\?\\')."""
    p_ = str(path)
    if p_.startswith("\\\\?\\"):
        p_ = p_[4:]
    from urllib.parse import quote
    return "file:///" + quote(os.path.abspath(p_).replace("\\", "/"), safe="/:")


GE_FUN_STYLE = (("funnel", "ff94327b", "Boundary Funnel"), ("new", "ffb07105", "Boundary Funnel (new city)"),
                ("done", "ff1c19d7", "RFS DONE (terbangun)"), ("ext", "ff2b8ef2", "RFS EXTENSION"),
                ("reject", "ff9e9e9e", "Funnel reject/drop"))


def write_ge_paket(path, title, center, near, funnel_files, cluster_kmz, sib_kmz, qc_kmz):
    """3.15.16: satu file KML untuk Google Earth (dibuka dari tombol di HTML): (1) Funnel di sekitar cluster (+-1 km) dari
    file Funnel EXISTING CITY & NEW CITY terbaru, tertanam per file sumber; (2) KMZ cluster asli (+ KMZ cluster saudara
    1 PIC) lewat NetworkLink - gaya & folder aslinya utuh; (3) file Funnel lengkap & QC_TEMUAN.kmz sebagai NetworkLink yang
    belum dicentang. Path NetworkLink absolut agar tetap jalan bila browser menyalin KML ke folder Unduhan."""
    def cat_(f):
        g_, s_ = str(f.get("grp") or "").upper(), str(f.get("status") or "").upper()
        if g_.startswith("RFS DONE"):
            return "done"
        if g_.startswith("RFS EXT"):
            return "ext"
        if "REJECT" in s_ or "DROP" in s_:
            return "reject"
        return "new" if "NEW CITY" in str(f.get("src") or "").upper() else "funnel"

    def ring_(pts):
        return " ".join("%.7f,%.7f,0" % (p[0], p[1]) for p in pts)

    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           "<name>%s</name><open>1</open>" % _xe("Seranta - " + title),
           "<description>%s</description>" % _xe(
               "Paket peta dari Seranta: Funnel existing city & new city (versi terbaru) di sekitar cluster, KMZ cluster, "
               "dan (belum dicentang) file Funnel lengkap serta temuan QC.")]
    if center:
        out.append("<LookAt><longitude>%.7f</longitude><latitude>%.7f</latitude><altitude>0</altitude><range>1800</range>"
                   "<tilt>0</tilt><heading>0</heading></LookAt>" % center)
    for key, col, _lab in GE_FUN_STYLE:
        out.append("<Style id='f_%s'><LineStyle><color>%s</color><width>2.5</width></LineStyle><PolyStyle><fill>0</fill>"
                   "</PolyStyle><LabelStyle><scale>0.8</scale></LabelStyle></Style>" % (key, col))

    def link_(name, href, vis, fly=False):
        return ("<NetworkLink><name>%s</name><visibility>%d</visibility><open>%d</open><flyToView>%d</flyToView>"
                "<Link><href>%s</href></Link></NetworkLink>" % (_xe(name), vis, vis, 1 if fly else 0, _xe(_file_uri(href))))

    # 1. KMZ cluster (paling atas) + saudara 1 PIC
    out.append("<Folder><name>KMZ cluster</name><open>1</open>")
    seen_ = set()
    for lab_, k_ in [(title, cluster_kmz)] + list(sib_kmz or []):
        if k_ and os.path.isfile(k_) and os.path.normcase(os.path.abspath(k_)) not in seen_:
            seen_.add(os.path.normcase(os.path.abspath(k_)))
            out.append(link_(("" if k_ == cluster_kmz else "Saudara 1 PIC: ") + os.path.basename(k_), k_, 1))
    out.append("</Folder>")
    # 2. Funnel di sekitar, per file sumber
    by_src = {}
    for f in near or []:
        by_src.setdefault(str(f.get("src") or "Funnel"), []).append(f)
    srcs = [os.path.splitext(os.path.basename(p_))[0] for p_ in (funnel_files or [])]
    for s_ in srcs + [s for s in by_src if s not in srcs]:
        fs_ = by_src.get(s_, [])
        out.append("<Folder><name>%s</name><open>0</open>" % _xe("%s - sekitar cluster (%d poligon)" % (s_, len(fs_))))
        for f in fs_:
            outer, holes = f["poly"]
            out.append("<Placemark><name>%s</name><description>%s</description><styleUrl>#f_%s</styleUrl><Polygon>"
                       "<outerBoundaryIs><LinearRing><coordinates>%s</coordinates></LinearRing></outerBoundaryIs>%s"
                       "</Polygon></Placemark>" % (
                           _xe(f.get("name") or ""), _xe("%s | %s | HP plan %s | %s" % (
                               f.get("grp") or "-", f.get("status") or "-", f.get("plan") or "-", s_)),
                           cat_(f), ring_(outer), "".join("<innerBoundaryIs><LinearRing><coordinates>%s</coordinates>"
                                                          "</LinearRing></innerBoundaryIs>" % ring_(h) for h in holes)))
        out.append("</Folder>")
    # 3. file lengkap & temuan QC (belum dicentang: file Funnel nasional besar)
    out.append("<Folder><name>Tambahan (centang bila perlu)</name><open>0</open>")
    for p_ in funnel_files or []:
        if os.path.isfile(p_):
            out.append(link_("File lengkap: " + os.path.basename(p_), p_, 0))
    if qc_kmz:          # ditulis di akhir Run; NetworkLink dibaca saat dicentang
        out.append(link_("Temuan QC Seranta: " + os.path.basename(qc_kmz), qc_kmz, 0))
    out.append("</Folder></Document></kml>")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out))
    return path


def write_pole_kmz(path, doc_name, recs):
    """KMZ tiang dengan struktur folder standar Strand (seperti di aplikasi peta KMZ tim):
    POLE > NP > T6/T7/T9 > NP-01..  dan  POLE > EP > EP-01..  Ikon NP = paddle angka tinggi, EP = kotak hitam.
    recs: dict(name, kind, height, x, y, orig). desain otomatis membaca semua Placemark di dalam folder bertingkat."""
    import zipfile
    styles, np_groups, ep = [], {}, []
    for r in recs:
        if r["kind"] == "existing":
            ep.append(r)
        else:
            np_groups.setdefault(int(r["height"]) if r["height"] else 0, []).append(r)

    def style(sid, icon, lv, scale, hs="x=\"0.5\" y=\"0\""):
        for st, lab in (("n", 0), ("h", 0.9)):
            styles.append(
                '<Style id="%s_%s"><IconStyle><scale>%s</scale><Icon><href>%s</href></Icon>'
                '<hotSpot %s xunits="fraction" yunits="fraction"/></IconStyle>'
                '<LabelStyle><scale>%s</scale></LabelStyle>%s</Style>' % (
                    sid, st, scale if st == "n" else scale * 1.2, icon, hs, lab,
                    "<ListStyle><ItemIcon><href>%s</href></ItemIcon></ListStyle>" % lv if lv else ""))
        styles.append('<StyleMap id="%s"><Pair><key>normal</key><styleUrl>#%s_n</styleUrl></Pair>'
                      '<Pair><key>highlight</key><styleUrl>#%s_h</styleUrl></Pair></StyleMap>' % (sid, sid, sid))

    def pm(r, sid):
        h = ("%g" % r["height"]) if r["height"] else ""
        return ('<Placemark><name>%s</name><styleUrl>#%s</styleUrl><ExtendedData>'
                '<Data name="jenis"><value>%s</value></Data><Data name="tinggi_m"><value>%s</value></Data>'
                '<Data name="nama_asli"><value>%s</value></Data></ExtendedData>'
                '<Point><coordinates>%.8f,%.8f,0</coordinates></Point></Placemark>' % (
                    _xe(r["name"]), sid, "existing" if r["kind"] == "existing" else ("new" if r["kind"] == "new" else "-"),
                    h, _xe(r.get("orig") or ""), r["x"], r["y"]))

    def srt(lst):
        return sorted(lst, key=lambda r: _natkey(r["name"]))

    body = []
    if np_groups:
        body.append("<Folder><name>NP</name><open>1</open>")
        for h in sorted(np_groups, key=lambda v: (v == 0, v)):
            sid = "np_%d" % h
            if 1 <= h <= 10:
                style(sid, kmz_icon("pin_%d" % h), kmz_icon("pin_%d" % h), 1.0)
            else:
                style(sid, kmz_icon("pin_unknown"), kmz_icon("pin_unknown"), 1.0)
            body.append("<Folder><name>%s</name>" % ("T%d" % h if h else "TINGGI BELUM DIISI"))
            body.extend(pm(r, sid) for r in srt(np_groups[h]))
            body.append("</Folder>")
        body.append("</Folder>")
    if ep:
        style("ep", kmz_icon("square"), None, 0.6, 'x="0.5" y="0.5"')
        body.append("<Folder><name>EP</name><open>1</open>")
        body.extend(pm(r, "ep") for r in srt(ep))
        body.append("</Folder>")
    kml = ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2">'
           '<Document><name>%s</name>%s<Folder><name>POLE</name><open>1</open>%s</Folder></Document></kml>'
           % (_xe(doc_name), "".join(styles), "".join(body)))
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml.encode("utf-8"))
        kmz_add_icons(z, kml)
    os.replace(tmp, path)


# ---------- QC_TEMUAN.kmz ditulis sendiri (tanpa GDAL/LIBKML) ----------
QC_LABELS = [
    # (pola kode, nomor standar, label, nama file kategori, dasar aturan)
    # --- 3.9.5: dari review Jambi Argenta 6, Tegal Karangmangu, Minahasa Tataaran Satu, Cianjur Nyalindung (Nov 2026) ---
    (r"^HP_DI_AREA_NO_SPACE", 5, "HP > 1 m di dalam poligon NO SPACE (lahan kosong) buatan surveyor", "S5_HP_NO_SPACE",
     "review KANDANG LIMUN RW 04 (18 Des 2026): surveyor menandai lahan kosong tanpa rumah, HP di dalamnya = data "
     "bertentangan; toleransi 1 m untuk garis yang menempel atap/pagar"),
    (r"^WARN_HP_DI_AREA_NO_SPACE", 5, "HP di tepi poligon NO SPACE (lahan kosong, <= 1 m)", "W5_HP_NO_SPACE",
     "NO SPACE = lahan kosong; HP <= 1 m dari garis: cek poligon/koordinat"),
    (r"^HP_DI_AREA_TANPA_IZIN", 5, "HP di area tanpa izin / tanpa ruang (poligon di folder BOUNDARY)",
     "S5_HP_AREA_TANPA_IZIN", "Standar Review Strand: izin warga (BAKP); area ditandai vendor di KMZ"),
    (r"^TIANG_DI_AREA_TANPA_IZIN", None, "Tiang di area tanpa izin / tanpa ruang", "T_TIANG_AREA_TANPA_IZIN",
     "Standar Review Strand: izin warga (BAKP); area ditandai vendor di KMZ"),
    (r"^WARN_JALUR_LEWAT_AREA_TANPA_IZIN", None, "Jalur kabel melewati area tanpa izin (alasan reject sejak 3.15.56)",
     "W_JALUR_AREA_TANPA_IZIN", "Standar Review Strand: izin warga (BAKP); area ditandai vendor di KMZ"),
    (r"^WARN_TSSR_ID_BEDA", 4, "TSSR memuat ID cluster lain", "W4_TSSR_ID_BEDA",
     "kelengkapan dokumen survei: TSSR milik cluster ini"),
    (r"^WARN_TSSR_HP_BEDA", 4, "Jumlah HP di TSSR beda dengan HPDB", "W4_TSSR_HP_BEDA",
     "kelengkapan dokumen survei: TSSR = HPDB"),
    # --- 3.10.0: dari review strand Jambi Suka Karya (13 cluster RT, Nov 2026) ---
    (r"^WARN_TSSR_DIPAKAI_BERSAMA", 4, "TSSR yang sama dipakai beberapa cluster (TSSR strand)", "W4_TSSR_STRAND",
     "kelengkapan dokumen survei: TSSR atau lampiran rincian per cluster"),
    (r"^WARN_HPDB_RT_RW_TIDAK_SESUAI", 3, "RT/RW-lingkungan di HPDB tidak sesuai wilayah", "W3_RT_RW_TIDAK_SESUAI",
     "data HPDB = wilayah rumah sebenarnya: nama wilayah cluster (Funnel/folder) dan tetangga terdekat (radius 60 m)"),
    (r"^WARN_NAMA_BERKAS_WILAYAH_BEDA", 3, "Nomor RT/RW di nama berkas beda dari wilayah cluster", "W3_NAMA_BERKAS_WILAYAH",
     "berkas cluster (HPDB, KMZ, BAKP, TSSR) harus untuk wilayah yang sama; BAKP per RT/lingkungan"),
    (r"^WARN_HPDB_CLUSTER_NAME_CAMPUR", 3, "CLUSTER_NAME tidak seragam di satu HPDB", "W3_CLUSTER_NAME_CAMPUR",
     "format HPDB: satu HPDB satu cluster (FINDIM / Funnel); HP pindahan harus diberi label cluster baru"),
    (r"^WARN_BOUNDARY_TIDAK_VALID", 2, "BOUNDARY KMZ memotong dirinya sendiri", "W2_BOUNDARY_TIDAK_VALID",
     "geometri poligon sah (OGC Simple Features): tanpa sisi bersilang"),
    (r"^INFO_NAMA_FILE_HP_BEDA", 4, "Jumlah HP di nama berkas beda dengan isi HPDB", "I4_NAMA_FILE_HP",
     "konsistensi dokumen survei setelah revisi"),
    # --- 3.11.0: revisi pembuat 5 Nov 2026 (1 PIC / berdampingan) ---
    (r"^INFO_HP_DI_BOUNDARY_SAUDARA_1PIC", 2, "HP di BOUNDARY cluster saudara 1 PIC (boundary bertumpuk diterima)",
     "I2_HP_BOUNDARY_SAUDARA_1PIC", "boundary wilayah dalam 1 PIC/berdampingan boleh bertumpuk; yang salah = lintas funnel"),
    (r"^INFO_HP_BENAR_BOUNDARY_SAUDARA_MASUK", 2, "HP benar di funnel sendiri; BOUNDARY cluster saudara yang masuk",
     "I2_HP_BENAR_BOUNDARY_SAUDARA", "funnel = wilayah layanan sah; kesalahan pada cluster yang boundary-nya keluar funnel"),
    (r"^INFO_BOUNDARY_SAUDARA_MASUK_FUNNEL_INI", 2, "BOUNDARY cluster saudara masuk funnel cluster ini (perbaikan di saudara)",
     "I2_BOUNDARY_SAUDARA_MASUK", "funnel = wilayah layanan sah; kesalahan pada cluster yang boundary-nya keluar funnel"),
    (r"^INFO_TIANG_MILIK_CLUSTER_INI_DICATAT_SAUDARA", 2, "Tiang milik cluster ini juga dicatat cluster saudara",
     "I2_TIANG_DICATAT_SAUDARA", "tiang di funnel cluster ini; BOQ ganda diperbaiki di cluster saudara"),
    (r"^INFO_BOUNDARY_BERIRISAN_1PIC", 2, "BOUNDARY bertumpuk dengan cluster saudara 1 PIC (diterima)",
     "I2_BOUNDARY_BERTUMPUK_1PIC", "boundary wilayah dalam 1 PIC/berdampingan boleh bertumpuk; yang salah = lintas funnel"),
    (r"^INFO_JALUR_BERSAMA_DI_SAUDARA", 9, "Bentang jalur bersama di wilayah cluster saudara 1 PIC (dinilai di sana)",
     "I9_JALUR_BERSAMA_DI_SAUDARA", "satu bentang dinilai sekali di cluster pemilik wilayahnya; tiang bersama (UU 36/1999 ps. 34B)"),
    (r"^INFO_RENTANG_DITUMPU_TIANG_SAUDARA", 9, "Rentang ditumpu tiang cluster saudara 1 PIC (<= batas)",
     "I9_RENTANG_TIANG_SAUDARA", "bentang = jarak titik tumpu berurutan (USDA RUS 1751F-630); tiang bersama (UU 36/1999 ps. 34B)"),
    (r"^INFO_TITIK_JALUR_DI_TIANG_SAUDARA", None, "Belokan/ujung/percabangan jalur di tiang cluster saudara 1 PIC",
     "I_TITIK_JALUR_TIANG_SAUDARA", "tiang sudut/ujung bertreklam (USDA RUS 1751F-650); tiang bersama (UU 36/1999 ps. 34B)"),
    (r"^INFO_HP_TERCOVER_TIANG_SAUDARA", 1, "HP > batas ke tiang sendiri, tercover tiang cluster saudara 1 PIC",
     "I1_HP_TERCOVER_TIANG_SAUDARA", "Handbook internal 50 m; drop boleh dari tiang wilayah sebelah dalam 1 PIC/berdampingan"),
    (r"^INFO_TSSR_", 3, "Alamat TSSR tidak memuat kelurahan HPDB", "I3_TSSR_WILAYAH", "konsistensi dokumen survei"),
    (r"^WARN_HP_KOORDINAT_BEDA_FOTO", 4, "Titik HP jauh dari foto evidence berlabel sama", "W4_HP_KOORDINAT_BEDA_FOTO",
     "foto survei = lokasi rumah; > 30 m (2x galat GPS urban 7-13 m, PLOS ONE 2019)"),
    (r"^INFO_FOTO_EVIDENCE_TANPA_HP", 4, "Foto evidence tanpa pasangan HP di HPDB", "I4_FOTO_TANPA_HP",
     "kelengkapan HPDB vs foto survei"),
    (r"^WARN_HPDB_KARAKTER_TERSEMBUNYI", 4, "Karakter tak terlihat di HPDB", "W4_HPDB_KARAKTER_TERSEMBUNYI",
     "format HPDB: teks bersih agar nomor rumah/alamat bisa dicocokkan"),
    # --- 3.6.0: dari review Jambi, Tegal, Minahasa (Oktober 2026) ---
    (r"^BOUNDARY_MEMUAT_CLUSTER_LAIN", 2, "BOUNDARY memuat sebagian besar HP cluster lain (BOUNDARY induk)",
     "S2_BOUNDARY_INDUK", "Standar Review Strand: satu rumah satu cluster; BOUNDARY dipotong per cluster setelah split"),
    (r"^INFO_HP_DI_BOUNDARY_INDUK_CLUSTER_LAIN", 2, "HP di BOUNDARY induk cluster lain (perbaikan di cluster itu)",
     "I2_HP_DI_BOUNDARY_INDUK", "akar masalah di BOUNDARY cluster lain"),
    (r"^CLUSTER_LAIN_DIGABUNG", 2, "Cluster lain digabung ke HPDB/KMZ ini", "S2_CLUSTER_LAIN_DIGABUNG",
     "Standar Review Strand: satu cluster satu ID/Funnel; FINDIM OLT CLUSTER"),
    (r"^INFO_HP_TEPI_FUNNEL_LAIN", 2, "HP di garis batas Funnel lain (dalam toleransi GPS)", "I2_HP_TEPI_FUNNEL_LAIN",
     "toleransi GPS ponsel (GPS.gov 4,9 m; PLOS ONE 2019 7-13 m urban); garis Funnel digambar tangan"),
    (r"^WARN_TIANG_GANDA_LINTAS_CLUSTER", 2, "Tiang tercatat juga di cluster lain (BOQ ganda)", "W2_TIANG_GANDA_LINTAS",
     "satu tiang fisik satu catatan BOQ; jaringan 1 PIC desain"),
    (r"^INFO_SATU_PIC_DESAIN", 2, "Satu PIC desain / jaringan bersama dengan cluster lain", "I2_SATU_PIC_DESAIN",
     "review paket bersama: tiang bersama, BOUNDARY, HP ganda, rencana FDT"),
    (r"^TIANG_DUPLIKAT_KMZ", None, "Tiang ganda di KMZ (koordinat sama / <= 1 m)", "S_TIANG_DUPLIKAT_KMZ",
     "satu tiang fisik satu catatan BOQ; 3.15.59 (arahan pengguna 18 Des 2026): BOQ tiang ganda / tinggi tidak pasti = reject"),
    (r"^WARN_POLE_SHEET_BEDA_KMZ", None, "Sheet tiang HPDB beda dengan KMZ", "W_POLE_SHEET_BEDA_KMZ",
     "konsistensi HPDB-KMZ (BOQ tiang)"),
    (r"^WARN_HP_TANPA_EVIDENCE", 4, "HP tanpa foto evidence", "W4_HP_TANPA_EVIDENCE",
     "Standar Review Strand: tiap HP berfoto survei"),
    (r"^WARN_CLUSTER_NAME_KOSONG", 3, "CLUSTER_NAME kosong di HPDB", "W3_CLUSTER_NAME_KOSONG", "format HPDB / FINDIM"),
    (r"^WARN_ADMIN_KELURAHAN_BELUM_DI_FINDIM", 3, "Kelurahan belum ada di FINDIM (file FINDIM lama)",
     "W3_KELURAHAN_BELUM_DI_FINDIM", "FINDIM (data referensi bisa tertinggal dari wilayah baru)"),
    (r"^WARN_ADMIN_EJAAN_FINDIM_BEDA_RESMI", 3, "Ejaan kelurahan FINDIM beda nama resmi Kemendagri (HPDB benar)",
     "W3_EJAAN_FINDIM_BEDA_RESMI", "data resmi Kemendagri (Kepmendagri 300.2.2-2138/2025) sebagai cadangan FINDIM"),
    (r"^WARN_ADMIN_FINDIM_TIDAK_KONSISTEN", 3, "Wilayah belum terverifikasi: data FINDIM tidak konsisten",
     "W3_FINDIM_TIDAK_KONSISTEN", "FINDIM (baris referensi yang isinya saling bertentangan tidak bisa jadi pembanding)"),
    (r"^BOUNDARY_TIDAK_ADA", 5, "KMZ tanpa poligon BOUNDARY", "S5_BOUNDARY_TIDAK_ADA",
     "Standar Review Strand: KMZ memuat BOUNDARY cluster"),
    (r"^INFO_BOUNDARY_NAMA_FOLDER", 5, "Folder BOUNDARY KMZ bernama tidak baku (poligon dikenali dari isinya)",
     "I5_BOUNDARY_NAMA_FOLDER", "Standar Review Strand: KMZ memuat BOUNDARY cluster (sebaiknya di folder BOUNDARY)"),
    (r"^TIANG_BARU_GANDA_SAUDARA", 2, "Tiang baru yang sama dicatat di dua cluster (BOQ ganda)", "S2_TIANG_BARU_GANDA",
     "satu tiang fisik satu catatan BOQ; jaringan 1 PIC desain"),
    (r"^WARN_TIANG_BARU_DEKAT_SAUDARA", 2, "Tiang baru berdekatan dgn tiang baru cluster saudara di jalur yang sama",
     "W2_TIANG_BARU_DEKAT_SAUDARA", "1 PIC: satu ruas satu deret tiang; tiang bersama dicatat sekali (UU 36/1999 ps. 34B)"),
    (r"^WARN_OBSTACLE_REL_DIBONGKAR", 10, "Obstacle tim rel nonaktif, tetapi OSM mencatat pemilik bukan KA", "W10_OBST_REL_BONGKAR",
     "3.15.56 arahan tim: reject hanya bila lahan masih milik penyelenggara KA; OSM lori PG/PTPN, trem kota, operator lain"),
    (r"^WARN_OBSTACLE_RENCANA_TOL", 10, "Obstacle tim rencana tol, jalan tol belum ada (OSM)", "W10_OBST_RENCANA_TOL",
     "3.15.53 arahan tim: obstacle harus nyata"),
    (r"^WARN_JALUR_MELINTAS_BEKAS_REL", 10, "Jalur melintasi bekas rel, pemilik belum terbukti KA", "W10_BEKAS_REL",
     "3.15.56 arahan tim: OSM tanpa bukti milik KAI/KCIC/LRT/MRT (tanpa operator/usage), trem kota, atau operator lain"),
    (r"^WARN_JALUR_MELINTAS_REL_NONAKTIF", 10, "Jalur memotong jalur KA nonaktif / KAI passive (lahan KAI)", "W10_REL_NONAKTIF",
     "lahan jalur KA nonaktif tetap milik KAI walau rel dibongkar/menjadi jalan/rumah (PP 56/2009 Ps. 59; arahan tim "
     "3.15.56); izin pemanfaatan aset"),
    (r"^WARN_HP_KOORDINAT_BEDA_KMZ", 4, "Koordinat HPDB sedikit beda dari titik KMZ (rumah sama, saling terdekat <= 10 m)",
     "W4_HP_KOORDINAT_BEDA_KMZ", "konsistensi HPDB-KMZ; galat GPS ponsel 4,9 m (GPS.gov), 2x = 10 m"),
    (r"^WARN_JALUR_LINTAS_FUNNEL_1PIC", None, "Jalur tersambung lewat cluster saudara 1 PIC lintas funnel (bangun bersama)",
     "W_JALUR_LINTAS_FUNNEL_1PIC", "satu jaringan 1 PIC; tiang bersama dicatat sekali (UU 36/1999 ps. 34B); funnel berbeda"),
    (r"^CLUSTER_GANDA_DESAIN", 6, "Area sudah didesain (nama sama, ID lain, jalur berimpit dengan kabelnya)",
     "S6_CLUSTER_GANDA_DESAIN", "Handbook: cek Design Lite agar tidak double tagging; satu area satu ID cluster"),
    (r"^INFO_JALUR_BERIMPIT_DESIGN_LITE", 6, "Jalur berimpit dengan kabel Design Lite desain lain",
     "I6_JALUR_BERIMPIT_DL", "jalur bersama di jalan yang sama boleh; pastikan bukan area yang sama"),
    (r"^WARN_CLUSTER_GANDA_DESAIN", 6, "Kemungkinan cluster ganda / survei ulang (nama sama, ID lain sudah didesain)",
     "W6_CLUSTER_GANDA_DESAIN", "Handbook: cek Design Lite agar tidak double tagging; satu area satu ID cluster"),
    (r"^INFO_ADMIN_ID_CLUSTER_TIDAK_TERDAFTAR", 3, "ID cluster baru belum ada di FINDIM", "I3_ID_BELUM_DI_FINDIM",
     "FINDIM OLT CLUSTER (data referensi bisa tertinggal dari pembuatan ID baru)"),
    (r"^HP_JAUH_DARI_TIANG", 1, "HP lebih dari batas jarak ke tiang", "S1_HP_JAUH_TIANG",
     "Handbook internal 50 m; bentang drop udara 15-50 m (Europacable 2023)"),
    # 3.15.47 (arahan pengguna 12 Des 2026, TOMOHON KAKASKASEN DUA): dulu WARN_HP_JAUH_LEWAT_JALUR (peringatan); kini
    # alasan REJECT. Ambang deteksi tidak berubah (lewat jalur > batas + galat GPS 5 m, garis lurus <= batas).
    (r"^HP_JAUH_LEWAT_JALUR", 1, "HP lebih dari batas jarak ke tiang bila diukur lewat jalur/akses",
     "S1_HP_JAUH_LEWAT_JALUR", "Handbook internal 50 m; drop mengikuti jalur akses ke tiang (lead-in path, Biarri FOND)"),
    # 3.15.49 (kajian BANYUMAS PERUMNAS TELUK & CIANJUR MUKA RW 05, 14 Des 2026): tanpa denah bangunan OSM yang lengkap
    # jarak lewat jalur hanya perkiraan kasar (22 dari 30 temuan keliru) -> peringatan cek manual, bukan reject
    (r"^WARN_HP_JAUH_LEWAT_JALUR", 1, "HP perlu cek manual: lewat jalur > batas, denah bangunan tidak tersedia",
     "W1_HP_LEWAT_JALUR_CEK_MANUAL", "Handbook internal 50 m; tanpa denah bangunan jarak lewat jalur hanya perkiraan"),
    (r"^INFO_HP_AKSES_LEWAT_TIANG_SAUDARA", 1, "HP terjangkau lewat jalur dari tiang cluster saudara 1 PIC (<= batas)",
     "I1_HP_AKSES_TIANG_SAUDARA", "1 PIC: drop boleh dari tiang cluster saudara (arahan pengguna 4 Des 2026)"),
    (r"^HP_DROP_LEWAT_JALAN_DEPAN", 1, "HP menghadap jalan tanpa tiang: drop lewat jalan depan > batas",
     "S1_HP_DROP_JALAN_DEPAN", "Handbook internal 50 m; drop tidak boleh melintas rumah/pekarangan lain (izin warga) - "
     "panjang drop diukur lewat ruang jalan (OpenStreetMap)"),
    (r"^WARN_HP_DROP_LEWAT_JALAN_DEPAN", 1, "HP menghadap jalan tanpa tiang: drop lewat jalan depan sedikit di atas batas",
     "W1_HP_DROP_JALAN_DEPAN", "Handbook internal 50 m; selisih <= 5 m = galat GPS/peta: ukur ulang"),
    (r"^GANG_TANPA_TIANG", 1, "Gang/blok >= 5 HP tanpa tiang: drop panjang di atas rumah (usulan titik tiang)",
     "S1_GANG_TANPA_TIANG", "review LHOKSEUMAWE 18 Des 2026: >= 5 HP drop > 30 m tanpa tiang/jalur di gangnya; drop tidak boleh melintas atap/pekarangan rumah lain (izin warga); bentang drop udara lazim 15-50 m (Europacable 2023)"),
    (r"^WARN_GANG_PERLU_TIANG", 1, "PENTING: jalan/gang berisi beberapa HP tanpa tiang (usulan titik tiang)",
     "W1_GANG_PERLU_TIANG", "masukan reviewer 1 Des 2026 (need tiang): >= 3 HP di jalan tanpa tiang dengan drop > 30 m "
     "lewat jalan; bentang drop udara lazim 15-50 m (Europacable 2023)"),
    (r"^INFO_HP_AKSES_DALAM", 1, "HP jauh dari jalur survei (akses masuk perlu dicek)", "I1_HP_AKSES_DALAM",
     "drop tidak boleh melintas pekarangan tanpa izin (Standar Review Strand: izin warga/BAKP); 30 m = parameter desain"),
    (r"^HP_DI_RFS_DONE", 2, "HP di cluster terbangun (RFS DONE)", "S2_HP_RFS_DONE", "Standar Review Strand"),
    (r"^HP_DI_RFS_EXT", 2, "HP di RFS EXTENSION cluster lain", "S2_HP_RFS_EXT", "Standar Review Strand"),
    (r"^HP_DI_FUNNEL_LAIN", 2, "HP di funnel cluster lain", "S2_HP_FUNNEL_LAIN", "Standar Review Strand"),
    (r"^HP_DI_BOUNDARY_CLUSTER_LAIN", 2, "HP masuk BOUNDARY cluster saudara", "S2_HP_BOUNDARY_CLUSTER_LAIN",
     "Standar Review Strand: satu rumah satu cluster; lebih dari toleransi GPS ponsel 10 m (GPS.gov; PLOS ONE 2019)"),
    (r"^INFO_HP_TEPI_BOUNDARY_CLUSTER_LAIN", 2, "HP di tepi BOUNDARY cluster saudara (dalam toleransi GPS)",
     "I2_HP_TEPI_BOUNDARY_CLUSTER_LAIN", "toleransi GPS ponsel 10 m (GPS.gov 4,9 m; PLOS ONE 2019 7-13 m urban)"),
    (r"^WARN_BOUNDARY_BERIRISAN_CLUSTER_LAIN", 2, "BOUNDARY tumpang tindih dengan cluster saudara",
     "W2_BOUNDARY_BERIRISAN", "Standar Review Strand: satu rumah satu cluster"),
    (r"^INFO_BOUNDARY_BERIRISAN_CLUSTER_LAIN", 2, "Irisan tipis BOUNDARY dengan cluster saudara",
     "I2_BOUNDARY_BERIRISAN", "garis BOUNDARY digambar tangan"),
    (r"^HP_DUPLIKAT_LABEL", 4, "HP duplikat: label survei / nomor rumah sama, titik bergeser", "S4_DUPLIKAT_LABEL",
     "pola temuan tim QC (review Jambi 2026): label survei ?NNN unik per rumah; GPS ponsel 7-13 m urban (PLOS ONE 2019)"),
    (r"^WARN_HP_DUPLIKAT_LABEL", 4, "HP label sama, titik bergeser (peringatan penting)",
     "W4_DUPLIKAT_LABEL", "pola temuan tim QC (review Jambi 2026); 3.15.53 arahan tim: koordinat berbeda = bukan reject"),
    (r"^WARN_HP_LABEL_SAMA", 4, "Label survei sama berjauhan (duplikat atau salah label)", "W4_LABEL_SAMA",
     "label survei unik per rumah; > 2x galat GPS urban"),
    (r"^WARN_HP_MUNGKIN_DUPLIKAT_LINTAS_CLUSTER", 4, "Mungkin duplikat lintas cluster (nama mirip / titik berimpit / label umum sama)",
     "W4_MUNGKIN_DUPLIKAT_LINTAS", "pola temuan tim QC; salah ketik nama; satu bangunan dua titik"),
    (r"^HP_DUPLIKAT_LINTAS_CLUSTER", 4, "HP duplikat lintas cluster (rumah sama di cluster saudara)",
     "S4_DUPLIKAT_LINTAS_CLUSTER", "satu rumah satu homepass; GPS ponsel 4,9 m / 7-13 m urban (GPS.gov; PLOS ONE 2019)"),
    (r"^INFO_HP_NOMOR_SAMA_DERET_BEDA", 4, "Nomor rumah sama dengan cluster lain di deret penomoran berbeda (bukan duplikat)",
     "I4_NOMOR_SAMA_DERET_BEDA", "penomoran rumah per RT/RW; masing-masing rumah di BOUNDARY clusternya, deret nomor sendiri"),
    (r"^INFO_HP_MUNGKIN_DUPLIKAT_LINTAS_CLUSTER", 4, "Kemungkinan duplikat lintas cluster (<= 5 m, no rumah kosong)",
     "I4_MUNGKIN_DUPLIKAT_LINTAS", "GPS ponsel 4,9 m terbuka (GPS.gov)"),
    (r"^WARN_ID_CLUSTER_GANDA", 4, "ID cluster dipakai cluster lain", "W4_ID_CLUSTER_GANDA", "ID cluster unik per cluster"),
    (r"^INFO_ID_CLUSTER_SAMA_DI_CLUSTER_LAIN", 4, "ID cluster juga muncul di file cluster lain", "I4_ID_CLUSTER_SAMA",
     "ID cluster unik per cluster"),
    (r"^ADMIN_BEDA_EJAAN_KELURAHAN", 3, "Ejaan kelurahan HPDB beda FINDIM (kota & kecamatan benar)",
     "S3_EJAAN_KELURAHAN", "FINDIM (3.15.41: hanya FINDIM, tanpa Kemendagri; arahan pengguna 11 Des 2026)"),
    (r"^ADMIN_", 3, "Wilayah HPDB beda dengan FINDIM", "S3_WILAYAH_FINDIM", "FINDIM"),
    # --- 3.15.18: arahan pengguna 'UPDATE SERANTA 2 DES 2026' (template HPDB_202505IFT_ sheet HP MANAGEMENT) ---
    (r"^HPDB_HEADER_TIDAK_SESUAI", 3, "Header HPDB beda template HP MANAGEMENT", "S3_HEADER_HPDB",
     "template HP MANAGEMENT terbaru (9 Des 2026): judul kolom A-BK sama persis; isi AK-BK bebas"),
    (r"^HPDB_SHEET_TIDAK_SESUAI", 3, "Nama sheet HPDB bukan HP MANAGEMENT / HPDB", "S3_SHEET_HPDB",
     "arahan atasan pengguna 7 Des 2026: nama sheet data HP 'HP MANAGEMENT' atau 'HPDB'; selain itu reject"),
    (r"^HPDB_ISIAN_WAJIB_SALAH", 3, "Isian wajib HPDB kosong / salah (kolom merah template)", "S3_ISIAN_WAJIB_HPDB",
     "template HP MANAGEMENT: C IFORTE SOLUSI INFOTEK, T JALAN/GANG/LORONG, X, AC-AI terisi, AJ HOME/NON-HOME"),
    (r"^HPDB_KODE_POS_BEDA_FINDIM", 3, "Kode pos HPDB beda dengan FINDIM", "S3_KODE_POS_FINDIM",
     "template HP MANAGEMENT: kolom AC-AG sama dengan FINDIM"),
    (r"^HPDB_WILAYAH_BEDA_FINDIM", 3, "Tulisan wilayah HPDB tidak identik dengan FINDIM", "S3_WILAYAH_TULISAN",
     "arahan pengguna 4 Des 2026: HPDB tiap cluster identik FINDIM (kolom AC-AF, KOTA/KAB ikut dibedakan); beda = REJECT "
     "dengan penjelasan per kolom; acuan hanya FINDIM (3.15.41)"),
    (r"^SALESFORCE_ISIAN_BEDA", 3, "Isian task Salesforce beda dengan data cluster", "S3_SALESFORCE_BEDA",
     "arahan pengguna 14 Des 2026: Cluster ID Temporary, Cluster Name (CLUSTER_COMMERCIAL_NAME), Kota, Kecamatan, "
     "Kelurahan (FINDIM) dan Cluster ID LMS (Plan_OLT Funnel) di Salesforce sama dengan data cluster; beda = REJECT"),
    (r"^WARN_SALESFORCE_HP_TAKE_OUT", 3, "Jumlah Homepass Salesforce belum diperbarui setelah take out",
     "W3_SALESFORCE_HP_TAKE_OUT", "arahan pengguna 14 Des 2026: Jumlah Homepass = HPDB = KMZ, kecuali take out tercatat "
     "(folder TAKE OUT di KMZ / Remark Salesforce)"),
    (r"^WARN_HP_TAKE_OUT_MASIH_DI_HPDB", 4, "HP take out masih ada di HPDB", "W4_HP_TAKE_OUT_DI_HPDB",
     "HP yang dikeluarkan (folder TAKE OUT di KMZ) tidak boleh tetap tercatat di HPDB"),
    (r"^WARN_SALESFORCE_TASK_TIDAK_ADA", 3, "Task cluster tidak ada di berkas Salesforce", "W3_SALESFORCE_TIDAK_ADA",
     "berkas ekspor Report Salesforce memuat task setiap cluster yang diperiksa"),
    (r"^WARN_SALESFORCE_OCR_RAGU", 3, "Isian screenshot Salesforce perlu dicek ulang (mungkin salah baca)",
     "W3_SALESFORCE_OCR_RAGU", "arahan pengguna 14 Des 2026 (3.15.50): screenshot dibaca OCR; beda yang hanya huruf/angka "
     "mirip atau tanda baca = cek ulang, bukan reject"),
    (r"^INFO_HPDB_WILAYAH_FINDIM_FINAL_KOSONG", 3, "FINDIM kolom final kosong: tulisan wilayah belum bisa dipastikan",
     "I3_FINDIM_FINAL_KOSONG", "kolom final FINDIM; daftar wilayah template sebagai catatan"),
    (r"^HPDB_ISI_DI_LUAR_TABEL", 3, "Isian / catatan di luar tabel HPDB (kolom tanpa judul)", "S3_ISI_LUAR_TABEL",
     "arahan pengguna 4 Des 2026: HPDB hanya berisi tabel template; catatan kerja di samping tabel = REJECT"),
    (r"^WARN_HPDB_KOLOM_TAMBAHAN", 3, "Kolom HPDB tambahan di luar template HP MANAGEMENT", "W3_KOLOM_TAMBAHAN",
     "template HP MANAGEMENT berakhir di kolom BK DWELLING_TYPE"),
    (r"^KMZ_FOLDER_POLE_TIDAK_SESUAI", None, "Subfolder POLE KMZ bukan NP 6M / NP 7M / NP 9M / EP", "T_FOLDER_POLE",
     "standar folder KMZ: POLE > NP 6M / NP 7M / NP 9M / EP (nama persis)"),
    (r"^HPDB_KOORDINAT_TERGESER", 4, "Koordinat HPDB tergeser: baris memakai koordinat titik KMZ rumah lain",
     "S4_KOORDINAT_TERGESER", "konsistensi HPDB-KMZ: koordinat tiap HP = titik KMZ berlabel sama (JAYAMEKAR RW 02, 4 Des 2026)"),
    (r"^HPDB_KOORDINAT_SALINAN_CLUSTER_LAIN", 4, "Koordinat HPDB disalin dari HPDB cluster lain (label diganti)",
     "S4_KOORDINAT_SALINAN", "satu rumah satu homepass; koordinat HP = titik survei cluster ini (TEGAL JATIRAWA RW 02, 7 Des 2026)"),
    (r"^HP_DUPLIKAT_KOORDINAT", 4, "HP duplikat: koordinat sama", "S4_DUPLIKAT_KOORDINAT", "satu rumah satu homepass"),
    (r"^HP_DUPLIKAT_ID", 4, "HP duplikat: ID operator sama", "S4_DUPLIKAT_ID", "satu rumah satu homepass"),
    (r"^HP_HPDB_TIDAK_ADA_DI_KMZ", 4, "HP di HPDB tidak ada di KMZ", "S4_HPDB_TANPA_KMZ", "konsistensi HPDB-KMZ"),
    (r"^HP_KMZ_TIDAK_ADA_DI_HPDB", 4, "HP di KMZ tidak ada di HPDB", "S4_KMZ_TANPA_HPDB", "konsistensi HPDB-KMZ"),
    (r"^HP_BERGESER", 4, "HP sama (no. rumah) tetapi koordinat bergeser", "S4_HP_BERGESER", "konsistensi HPDB-KMZ"),
    (r"^LAT_LONG_TERTUKAR", 4, "Latitude/longitude tertukar", "S4_LATLONG_TERTUKAR", "validasi koordinat"),
    (r"^HP_DEKAT_DESAIN_LAMA", 4, "Rumah dekat kabel desain lama (ID lain) yang belum dibandingkan",
     "S4_HP_DEKAT_DESAIN_LAMA", "Handbook: satu rumah satu desain; Design Lite tanpa titik HP, strand lama wajib dibandingkan "
     "(TEGAL PECABEAN RW 06 vs GROBOG WETAN RW 07, 18 Des 2026)"),
    (r"^CLUSTER_LUAR_FUNNEL", 5, "Cluster tidak berada di Boundary Funnel mana pun", "S5_CLUSTER_LUAR_FUNNEL",
     "Standar Review Strand: HP harus di dalam Funnel (wilayah layanan sah) cluster ini (DULOMO UTARA RW 02, 18 Des 2026)"),
    (r"^HP_LUAR_FUNNEL_HPDB", 5,"Koordinat HPDB keluar Funnel (titik KMZ rumah yang sama di dalam)",
     "S5_HPDB_LUAR_FUNNEL", "koordinat HPDB = titik KMZ rumah yang sama (JERUKSARI RW 07, 7 Des 2026)"),
    (r"^HP_LUAR_FUNNEL", 5, "HP di luar boundary Funnel", "S5_HP_LUAR_FUNNEL",
     "toleransi GPS ponsel 4,9 m terbuka / 7-13 m urban (GPS.gov; PLOS ONE 2019)"),
    # 3.15.73 (review TANJUNG RAMAN RW 03, 31 Des 2026): dua bukti (denah bangunan + citra satelit), titik_bangunan.py
    # alasan REJECT (keputusan pengguna 31 Des 2026) bila bukti kuat: > 10 m dari bangunan, lingkaran 10 m tanaman, citra <= 18 bln (3.15.75)
    (r"^HP_DROP_KONFIRMASI_JAUH", 1, "Drop dari tiang yang dikonfirmasi lapangan > batas", "S1_DROP_KONFIRMASI",
     "batas drop 50 m; tiang penarik = jawaban lapangan di KONFIRMASI_DROP (CIANJUR GUNTENG, 31 Des 2026)"),
    (r"^WARN_HP_ARAH_DROP", 1, "PENTING: tanyakan tiang penarik drop (tiang blok sendiri > batas)", "W1_ARAH_DROP",
     "tiang terdekat melayani blok lain dan nomor rumah terputus dari deretnya; bukan alasan reject"),
    (r"^WARN_KONFIRMASI_DROP_TIDAK_COCOK", 1, "Isi KONFIRMASI_DROP tidak cocok dengan HPDB/KMZ", "W1_KONFIRMASI_DROP",
     "jawaban lapangan yang tidak terbaca tidak boleh lolos diam-diam"),
    (r"^HP_BUKAN_BANGUNAN", 4, "Titik HP di kebun/lahan hijau, bukan di rumah/bangunan", "S4_HP_BUKAN_BANGUNAN",
     "koordinat HP = rumah yang dilayani; tidak ada bangunan dalam 10 m (toleransi GPS) menurut denah bangunan Overture "
     "dan citra satelit Esri yang berumur paling lama 18 bulan"),
    (r"^WARN_HP_BUKAN_BANGUNAN", 4, "PENTING: titik HP bukan di bangunan (kebun/lahan hijau atau badan jalan)",
     "W4_HP_BUKAN_BANGUNAN", "koordinat HP = rumah yang dilayani; denah bangunan Overture dan citra satelit Esri sepakat "
     "tidak ada bangunan di titik itu"),
    (r"^HP_LUAR_BOUNDARY", 5, "HP di luar BOUNDARY KMZ", "S5_HP_LUAR_BOUNDARY",
     "Standar Review Strand; lebih dari toleransi GPS ponsel 10 m (GPS.gov 4,9 m; PLOS ONE 2019 7-13 m urban)"),
    (r"^INFO_HP_TEPI_BOUNDARY", 5, "HP di tepi BOUNDARY KMZ (dalam toleransi GPS)", "I5_HP_TEPI_BOUNDARY",
     "toleransi GPS ponsel 10 m (GPS.gov 4,9 m langit terbuka; Merry & Bettinger, PLOS ONE 2019: 7-13 m urban)"),
    (r"^FUNNEL_SENDIRI_REJECT", 6, "Funnel cluster ini berstatus reject/drop", "S6_FUNNEL_REJECT", "status Funnel"),
    (r"^HP_SUDAH_ADA_DI_DESIGN_LITE", 6, "HP sudah ada di Design Lite (double tagging)", "S6_HP_DOUBLE_TAGGING",
     "Handbook: cek Design Lite agar tidak double tagging"),
    (r"^TIANG_BARU_SUDAH_ADA", 6, "Tiang baru sudah ada di jaringan existing", "S6_NP_SUDAH_ADA",
     "Handbook: cek Design Lite agar tidak double tagging"),
    (r"^INFO_HP_MUNGKIN_DI_DESIGN_LITE", 6, "HP dekat HP Design Lite (cek double tagging)", "I6_HP_DEKAT_DESIGN_LITE",
     "GPS ponsel 4,9 m (GPS.gov): 2-5 m = mungkin rumah yang sama"),
    (r"^INFO_TIANG_BARU_DEKAT_EXISTING", 6, "Tiang baru dekat tiang Design Lite", "I6_NP_DEKAT_EXISTING",
     "buffer 10 m pencocokan tiang (Zhang dkk., Sensors 2018; OSM Conflation)"),
    (r"^COLO_TITIK_MASUK_TIDAK_DI_JALUR", 7, "Tiang titik masuk colo tidak dilewati jalur", "S7_COLO_MASUK_JALUR",
     "ITU-T G.984.1 ps. 1 & 3.6: semua bagian jaringan harus tersambung ke FDT/OLT"),
    (r"^COLO_HP_TIDAK_TERJANGKAU_JALUR", 7, "HP di bagian jalur yang tidak tersambung ke titik masuk colo",
     "S7_COLO_HP_TERJANGKAU", "ITU-T G.984.1 ps. 1 & 3.6: semua bagian jaringan harus tersambung ke FDT/OLT"),
    (r"^COLO_", 7, "Colo FDT", "S7_COLO", "Handbook colo <= 1 km (kebijakan internal)"),
    (r"^RENTANG_NP_NP", 9, "Rentang NP-NP > batas", "S9_RENTANG_NP_NP",
     "Handbook internal 60 m; regulasi daerah 50 m (Perwal Yogyakarta/Tangsel/Pekalongan)"),
    (r"^RENTANG_NP_EP", 9, "Rentang NP-EP > batas", "S9_RENTANG_NP_EP",
     "Handbook internal 60 m; posisi NP bisa digeser desainer"),
    (r"^BAKP_", 8, "BAKP perlu dicek", "S8_BAKP", "Standar Review Strand: izin warga"),
    (r"^WARN_BAKP_ID_METADATA_BEDA", 8, "Judul PDF BAKP memuat ID cluster lain", "W8_BAKP_ID_METADATA",
     "Standar Review Strand: BAKP memuat Cluster ID cluster ini"),
    (r"^INFO_BAKP_", 8, "BAKP (info)", "I8_BAKP", "Standar Review Strand: izin warga"),
    (r"^TIANG_NGANGGUR", None, "Tiang NP tidak dilewati jalur", "T_TIANG_NGANGGUR",
     "Handbook: tidak boleh ada tiang nganggur bila NP (EP dan tiang feeder boleh)"),
    # --- 3.13.0: integritas jalur (satu jaringan kabel utuh yang ditumpu tiang; review Suka Karya, Nov 2026) ---
    (r"^JALUR_TANPA_TIANG", None, "Jalur kabel tanpa tiang (sepanjang jalur > batas bentang)", "T_JALUR_TANPA_TIANG",
     "USDA RUS Bulletin 1751F-630: bentang = jarak dua titik tumpu kabel berurutan; Handbook 60 m; RUS 1751F-650: "
     "tambat akhir di tiang ujung jalur"),
    (r"^JALUR_TERPUTUS", None, "Jalur terputus dari jaringan jalur cluster", "T_JALUR_TERPUTUS",
     "ITU-T G.984.1 ps. 1 & 3.6: ODN menghubungkan OLT ke semua ONT; bagian jalur terpisah tidak teraliri serat FDT cluster"),
    (r"^WARN_JALUR_TERPUTUS", None, "Jalur terputus (cluster > 1 FDT: cek sumber serat tiap bagian)", "W_JALUR_TERPUTUS",
     "ITU-T G.984.1 ps. 1 & 3.6: setiap bagian jaringan harus tersambung ke FDT/OLT"),
    (r"^WARN_JALUR_BERSILANG_TANPA_TIANG", None, "Garis jalur bersilang/menempel tanpa simpul/tiang", "W_JALUR_BERSILANG",
     "FOA Aerial Workmanship: splice closure dipasang di tiang, tidak ada kabel tergantung di bentang; Handbook: akses pole"),
    (r"^WARN_JALUR_BERTUMPUK", None, "Garis jalur bertumpuk (panjang kabel BOQ terhitung ganda)", "W_JALUR_BERTUMPUK",
     "satu jalur fisik satu garis: panjang kabel BOQ dari panjang garis jalur"),
    (r"^INFO_JALUR_TERSAMBUNG_LEWAT_SAUDARA", None, "Bagian jalur tersambung lewat jalur cluster saudara 1 PIC",
     "I_JALUR_LEWAT_SAUDARA", "1 PIC/berdampingan satu funnel = satu jaringan (revisi 5 Nov 2026); UU 36/1999 ps. 34B"),
    (r"^WARN_TIANG_LUAR_BOUNDARY", 2, "Tiang NP di luar BOUNDARY cluster", "W2_TIANG_LUAR_BOUNDARY",
     "Standar Review Strand: izin warga (BAKP) per wilayah cluster; toleransi GPS ponsel 10 m"),
    (r"^INFO_TIANG_EP_LUAR_BOUNDARY", 2, "Tiang EP di luar BOUNDARY cluster (tiang eksisting)", "I2_EP_LUAR_BOUNDARY",
     "tiang eksisting: tidak ada pemasangan tiang baru"),
    (r"^JALUR_MELINTAS_TOL", 10, "Jalur kabel memotong jalan tol", "S10_JALUR_MELINTAS_TOL",
     "PP 23/2024 tentang Jalan Tol; Permen PU 6/2025 (izin rumija tol: Dirjen Bina Marga + rekomendasi BPJT/BUJT); data OSM"),
    (r"^JALUR_MELINTAS_OBSTACLE", 10, "Jalur kabel melintasi obstacle tim (rel, tol, kawasan terlarang)",
     "S10_JALUR_MELINTAS_OBSTACLE", "data obstacle tim (KMZ Obstacle Rel KAI, Toll, dll): tidak boleh dilintasi"),
    (r"^JALUR_MELINTAS_KAWASAN_TERLARANG", 10, "Jalur kabel melintasi kawasan terlarang (istana, militer, bandara, ...)",
     "S10_KAWASAN_TERLARANG", "arahan tim 16 Des 2026; poligon OpenStreetMap (ODbL) yang dibundel Seranta"),
    (r"^TIANG_DI_KAWASAN_TERLARANG", 10, "Tiang baru di dalam kawasan terlarang", "S10_TIANG_KAWASAN_TERLARANG",
     "arahan tim 16 Des 2026; OSM + kawasan obstacle tim (hutan lindung, industri, militer)"),
    (r"^HP_DI_KAWASAN_TERLARANG", 10, "HP di dalam kawasan terlarang (HP nyasar)", "S10_HP_KAWASAN_TERLARANG",
     "arahan tim 16 Des 2026; OSM + kawasan obstacle tim (hutan lindung, industri, militer)"),
    (r"^JALUR_MELINTAS_REL", 10, "Jalur kabel memotong rel kereta api", "S10_JALUR_MELINTAS_REL",
     "PM Perhubungan 36/2011 Ps. 7, 8, 11-12; PP 56/2009 Ps. 82; data jalan OpenStreetMap"),
    (r"^WARN_JALUR_MELINTAS_JALAN_BESAR", 10, "Jalur kabel memotong jalan besar (nasional/arteri, >= 4 lajur/14 m)",
     "W10_JALUR_MELINTAS_JALAN_BESAR", "Permen PU 20/PRT/M/2010 Ps. 4, 5, 12; PP 34/2006 Ps. 32, 40; data OSM"),
    (r"^WARN_TIANG_DI_JALAN_BESAR", 10, "Tiang baru di badan/bahu jalan besar (peringatan penting)", "W10_TIANG_DI_JALAN_BESAR",
     "Pd T-13-2004-B (utilitas di luar badan jalan, > 0,5 m dari tepi perkerasan); Permen PU 20/PRT/M/2010 Ps. 12-13; "
     "PP 34/2006 Ps. 32; data jalan OSM/Overture (3.15.51)"),
    (r"^HP_DROP_MENYEBERANG_JALAN_BESAR", 10, "HP hanya terjangkau tiang di seberang jalan besar/tol/rel",
     "S10_DROP_MENYEBERANG", "drop tidak menyeberangi jalan besar; penyeberangan lewat rentang distribusi antar tiang, ruang "
     "bebas >= 5 m (Permen PU 20/PRT/M/2010 Ps. 12 ayat 6) (3.15.51)"),
    (r"^KABEL_RENDAH_DI_ATAS_JALAN_BESAR", 10, "Kabel melintang jalan besar di bawah batas ruang bebas",
     "S10_KABEL_RENDAH_JALAN_BESAR", "Permen PU 20/PRT/M/2010 Ps. 12 ayat 6 (>= 5 m); NESC 232-1 4,7 m (3.15.51)"),
    (r"^WARN_TIANG_DEKAT_JALAN_TOL", 10, "Tiang baru < 15 m dari jalan tol (ruang milik jalan tol)", "W10_TIANG_DEKAT_TOL",
     "PP 34/2006 Ps. 40 ayat 1 (rumija jalan bebas hambatan >= 30 m); PP 23/2024; data OSM"),
    (r"^WARN_TIANG_DEKAT_REL_NONAKTIF", 10, "Tiang baru < 10 m dari rel nonaktif (aset KAI)", "W10_TIANG_DEKAT_REL_NONAKTIF",
     "lahan jalur KA nonaktif umumnya aset KAI (PP 56/2009 Ps. 59 ayat 1); izin pemanfaatan aset; data OSM"),
    (r"^WARN_TIANG_DEKAT_REL", 10, "Tiang baru < 10 m dari as rel", "W10_TIANG_DEKAT_REL",
     "PM Perhubungan 36/2011 Ps. 7 huruf b; PP 56/2009 Ps. 59 & 82; data OSM"),
    (r"^INFO_JALUR_MELINTAS_JALAN_SEDANG", 10, "Jalur kabel melintang jalan kolektor (info)", "I10_MELINTAS_KOLEKTOR",
     "Permen PU 20/PRT/M/2010 Ps. 5 & 12 ayat 6; data OSM"),
    (r"^INFO_JALUR_MELINTAS_REL_LORI", 10, "Jalur kabel melintasi bekas rel lori pabrik gula (info)", "I10_REL_LORI",
     "rel lori PG/PTPN bukan jalur KA umum (bukan aset KAI); izin pemilik lahan bila masih milik PG/PTPN; data OSM"),
    (r"^INFO_JALUR_MELINTAS_SUNGAI", 10, "Jalur kabel melintasi sungai/kanal (info)", "I10_MELINTAS_SUNGAI",
     "Permen PUPR 28/PRT/M/2015 Ps. 22; Permen PUPR 3/2023; data OSM"),
    (r"^WARN_JALUR_LUAR_BOUNDARY", 2, "Jalur kabel di luar BOUNDARY cluster", "W2_JALUR_LUAR_BOUNDARY",
     "Standar Review Strand: izin warga per wilayah cluster; jalur feeder ke FDT boleh, sebutkan di desain"),
    (r"^INFO_TIANG_JALUR_DI_BOUNDARY_SAUDARA", 2, "Tiang/jalur di BOUNDARY cluster saudara 1 PIC", "I2_TIANG_JALUR_SAUDARA",
     "1 PIC/berdampingan satu funnel = satu wilayah (revisi 5 Nov 2026)"),
    (r"^UJUNG_JALUR_TANPA_TIANG", None, "Ujung jalur tanpa tiang", "T_UJUNG_JALUR_TANPA_TIANG",
     "Handbook: jalur harus ada akses pole; praktik operator: tambat akhir di tiang"),
    (r"^WARN_HP_IRISAN_FUNNEL_LAIN", 2, "HP di irisan Funnel sendiri & Funnel cluster lain (Funnel tumpang tindih)",
     "W2_HP_IRISAN_FUNNEL", "HP sah di Funnel sendiri; irisan dua Funnel = data Funnel tim; kasus SUMURPECUNG RW 22, 2 Des 2026"),
    (r"^WARN_UJUNG_JALUR_DI_FUNNEL_SAUDARA", None, "Ujung jalur di batas Funnel cluster tetangga (titik sambung)",
     "W_UJUNG_DI_FUNNEL_SAUDARA", "tiang bersama dicatat sekali (KMZ cluster tetangga); kasus MATANI DUA Ling. 10, 1 Des 2026"),
    (r"^WARN_BELOKAN_TANPA_TIANG", None, "Belokan >= 30 derajat tanpa tiang", "W_BELOKAN_TANPA_TIANG",
     "Handbook kasus 10 pole pada belokan; Buku pedoman konstruksi jaringan distribusi TR (2010): sudut > 30 derajat wajib tiang tambat"),
    (r"^WARN_SIMPANG_TANPA_TIANG", None, "Percabangan jalur tanpa tiang", "W_SIMPANG_TANPA_TIANG",
     "Handbook: jalur harus ada akses pole"),
    (r"^INFO_BELOKAN_KECIL_TANPA_TIANG", None, "Belokan kecil 15-30 derajat tanpa tiang", "I_BELOKAN_KECIL",
     "pedoman konstruksi jaringan distribusi: 15-30 derajat tiang sudut kecil (parameter rekayasa, perlu kalibrasi)"),
    # 3.15.19: catatan (INFO), bukan peringatan - masih <= 60 m Handbook; muncul di 25 dari 26 cluster nyata (audit 3 Des 2026)
    (r"^INFO_RENTANG_REGULASI", 9, "Rentang 50-60 m (di atas regulasi daerah)", "I9_RENTANG_50_60M",
     "Perwal Yogyakarta 13/2018, Tangsel 47/2019, Pekalongan 21/2024; rancangan Permenkominfo 2018; pedoman konstruksi jaringan distribusi TR: maks 50 m"),
    # 3.15.33: hanya kota yang Perwal-nya membatasi 50 m (Kota Yogyakarta/Pekalongan/Tangerang Selatan) - peringatan
    (r"^WARN_RENTANG_REGULASI_DAERAH", 9, "Rentang 50-60 m di kota ber-Perwal 50 m (peringatan)", "W9_RENTANG_PERWAL_50M",
     "Perwal Kota Yogyakarta 13/2018, Kota Tangerang Selatan 47/2019, Kota Pekalongan 21/2024: jarak tiang maks 50 m"),
    (r"^WARN_BAKP_WILAYAH_LAIN_DI_NAMA_FILE", 8, "Nama file BAKP menyebut kelurahan/kecamatan lain",
     "W8_BAKP_WILAYAH_LAIN", "wilayah BAKP wajib sama dengan FINDIM"),
    (r"^UNV_BAKP_NOT_SUPPLIED", 8, "BAKP (izin warga) tidak dilampirkan", "E8_BAKP_TIDAK_ADA",
     "Standar Review Strand 8: izin warga wajib (alasan reject sejak 3.15.8)"),
    (r"^UNV_BAKP", 8, "BAKP belum dapat diverifikasi", "U8_BAKP", "Standar Review Strand: izin warga"),
    (r"^HPDB_NAMA_FILE_TANPA_ID", 3, "Nama file HPDB tanpa Cluster ID", "E3_HPDB_NAMA_TANPA_ID",
     "3.15.54 arahan tim: nama file HPDB wajib memuat Cluster ID"),
    (r"^HPDB_NAMA_FILE_ID_BEDA", 3, "Cluster ID di nama file HPDB beda dari cluster", "E3_HPDB_NAMA_ID_BEDA",
     "3.15.54 arahan tim: ID di nama HPDB = ID cluster yang dicek"),
    (r"^WARN_ID_CLUSTER_TIDAK_DIKETAHUI", 3, "ID cluster tidak ditemukan di nama/isi berkas", "W3_ID_CLUSTER_TIDAK_DIKETAHUI",
     "cek FINDIM OLT CLUSTER, ID BAKP & cluster ganda butuh ID cluster"),
    (r"^INFO_HP_TEPI_FUNNEL", 5, "HP di tepi luar Funnel", "I5_HP_TEPI_FUNNEL", "toleransi GPS ponsel (GPS.gov)"),
    (r"^INFO_HP_ALAMAT_SAMA", 4, "HP dengan alamat lengkap sama", "I4_ALAMAT_SAMA", "konsistensi alamat"),
    (r"^INFO_HP_MUNGKIN_DUPLIKAT", 4, "Kemungkinan duplikat (<= 5 m, no rumah sama/kosong)", "I4_MUNGKIN_DUPLIKAT",
     "GPS ponsel 4,9 m terbuka (GPS.gov); 7-13 m urban (PLOS ONE 2019)"),
    (r"^INFO_KABEL_RENDAH", None, "Kabel rendah di tengah bentang (< batas ruang bebas)", "I_KABEL_RENDAH",
     "Permen PU 20/PRT/M/2010 Ps.12(6): >= 5 m di atas jalan; lendutan 2% (spesifikasi teknis FTTH operator nasional)"),
    (r"^INFO_TIANG_EP_NGANGGUR", None, "Tiang EP tidak dilewati jalur (boleh)", "I_EP_NGANGGUR",
     "Handbook: tiang nganggur tidak boleh bila NP; boleh bila EP atau dilewati kabel feeder"),
    (r"^INFO_TIANG_BISA_DIHAPUS", None, "Tiang NP bisa dihapus (jalan lurus)", "I_NP_BISA_DIHAPUS",
     "Handbook: pole di jalan lurus < 60 m boleh di take out"),
    (r"^INFO_UJUNG_JALUR_TANPA_HP", None, "Ujung jalur tanpa HP", "I_UJUNG_TANPA_HP",
     "Handbook: kabel loop <= 100 m / 2 span (kebijakan internal)"),
]


def _qc_entry(kind):
    for e in QC_LABELS:
        if re.match(e[0], kind):
            return e
    return None


def qc_label(kind):
    """(nomor standar atau None, label Indonesia) untuk kode temuan."""
    e = _qc_entry(kind)
    return (e[1], e[2]) if e else (None, kind.replace("INFO_", "").replace("_", " ").capitalize())


def qc_slug(kind):
    """Nama file kategori (tanpa ekstensi), mis. S9_RENTANG_NP_NP."""
    e = _qc_entry(kind)
    if e:
        return e[3]
    return ("I_" if kind.startswith("INFO_") else "T_") + re.sub(r"[^A-Z0-9]+", "_", kind.replace("INFO_", "").upper())[:30]


def qc_source(kind):
    e = _qc_entry(kind)
    return e[4] if e else ""


QC_DASAR = [  # (pola kode, kategori dasar) untuk kolom dasar_src
    (r"^(RENTANG|WARN_RENTANG|INFO_RENTANG)", "INTERNAL+REGULASI"), (r"^INFO_KABEL_RENDAH", "REGULASI"),
    (r"^(HP_DUPLIKAT_LINTAS|HP_DI_BOUNDARY_CLUSTER)", "INTERNAL+RISET"), (r"^HP_LUAR_FUNNEL_HPDB", "INTERNAL"),
    (r"^(INFO_HP_MUNGKIN|INFO_HP_TEPI|HP_LUAR_FUNNEL|INFO_TIANG_BARU_DEKAT)", "RISET"),
    (r"^HP_LUAR_BOUNDARY", "INTERNAL+RISET"), (r"BELOKAN", "STANDAR"),
    (r"^(JALUR_TANPA_TIANG|JALUR_TERPUTUS|WARN_JALUR_TERPUTUS|WARN_JALUR_BERSILANG)", "STANDAR"),
    (r"^ADMIN_", "DATA RESMI"), (r"^WARN_ADMIN_EJAAN_FINDIM_BEDA_RESMI", "DATA RESMI"), (r"(MELINTAS_|TIANG_DEKAT_(JALAN_TOL|REL))", "REGULASI"), (r".", "INTERNAL")]


# Temuan yang perlu ditinjau tetapi belum tentu salah desain (bukan "wajib diperbaiki"):
# tiang survei yang belum dilewati jalur bisa jadi cadangan rute; keputusan ada di desain.
WARNING_KINDS = {"TIANG_NGANGGUR", "HP_BERGESER"}

# 3.15.58 (LHOKSEUMAWE KAMPUNG JAWA DUSUN GEUCHIK NOERIMAN, 18 Des 2026): blok/gang berisi >= 5 rumah yang drop-nya
# > 30 m dari tiang di jalan lain dan tidak ada tiang/jalur di gangnya = kabel drop berjajar di atas atap rumah lain
# -> REJECT (GANG_TANPA_TIANG). Kelompok 3-4 rumah tetap WARNING PENTING (WARN_GANG_PERLU_TIANG).
GANG_REJECT_MIN_HP = 5


def qc_severity(kind):
    """Kontrak keluaran QC (spesifikasi O.2): ERROR / WARNING / INFO / UNVERIFIED."""
    if kind.startswith("INFO_"):
        return "INFO"
    if kind.startswith("UNV_"):
        return "UNVERIFIED"
    if kind.startswith(("WARN_", "COLO_")) or kind in WARNING_KINDS:
        return "WARNING"
    return "ERROR"


def qc_status(kind):
    """Status lama (kompatibel 3.2.x): CEK untuk ERROR/WARNING, INFO untuk INFO/UNVERIFIED."""
    return "CEK" if qc_severity(kind) in ("ERROR", "WARNING") else "INFO"


def qc_dasar(kind):
    return next(d for rx, d in QC_DASAR if re.search(rx, kind))


# 3.15.2: satuan kolom 'Nilai' di Word/HTML menurut jenis temuan. Dulu semua nilai selain sudut belokan diberi 'm',
# sehingga jumlah rumah/tiang/foto tertulis sebagai meter (mis. '57 m' untuk 57 HP tanpa foto). Jenis yang tidak
# dikenal ditulis tanpa satuan.
QC_UNIT = [
    (r"BELOKAN", "derajat"), (r"BERIRISAN", "m2"),
    (r"TANPA_EVIDENCE|CLUSTER_NAME|RT_RW|SATU_PIC|DIGABUNG", "HP"), (r"FOTO_EVIDENCE", "foto"),
    (r"TIANG_GANDA|TIANG_DUPLIKAT|POLE_SHEET", "tiang"), (r"BOUNDARY_TIDAK_VALID", "titik potong"), (r"SIMPANG", "arah"),
    (r"^HP_JAUH|RENTANG|KABEL_RENDAH|FUNNEL|HP_LUAR_BOUNDARY|TEPI_BOUNDARY|AKSES|LABEL_SAMA|BERTUMPUK|DEKAT|UJUNG_JALUR|"
     r"LUAR_BOUNDARY|MUNGKIN_DUPLIKAT|BERGESER|MELINTAS|JAUH_LEWAT", "m")]


def qc_unit(kind):
    return next((u for rx, u in QC_UNIT if re.search(rx, kind)), "")


def qc_item(it):
    """Normalisasi temuan -> (titik, kode, keterangan, garis atau None, nilai, batas)."""
    p, kind, ket = it[0], it[1], it[2]
    pts = it[3] if len(it) > 3 else None
    val = it[4] if len(it) > 4 else None
    lim = it[5] if len(it) > 5 else None
    return p, kind, ket, (pts if pts and len(pts) >= 2 else None), val, lim


# 3.15.29: temuan tanpa lokasi bermakna (isi tabel / berkas): bukti berupa data, tanpa peta dan tanpa koordinat
_TANPA_PETA = ("HPDB_HEADER", "HPDB_SHEET", "HPDB_ISIAN", "HPDB_KODE_POS", "HPDB_WILAYAH", "HPDB_ISI_DI_LUAR", "ADMIN_",
               "INFO_ADMIN", "WARN_ADMIN", "KMZ_FOLDER", "UNV_", "BAKP", "WARN_BAKP", "TSSR", "WARN_TSSR", "ID_CLUSTER",
               "WARN_ID_CLUSTER", "WARN_HPDB_CLUSTER_NAME", "WARN_CLUSTER_NAME", "SALESFORCE", "WARN_SALESFORCE")


def _ringkas_reject(alasan, recs, imgs, X):
    """Alasan reject (remarks.alasan_reject) -> butir ringkasan 1 halaman: judul, rincian, bukti (ID temuan + isi data +
    koordinat), perbaikan, ID gambar peta. Bukti diambil dari temuan yang SAMA dengan alasan remarks (kode + keterangan)."""
    by_kk = {}
    for r in recs:
        by_kk.setdefault((r["kind"], r["arti"]), r)
    out = []
    for a in alasan or []:
        tm = a.get("temuan") or []
        rs = []
        for f in tm:
            r = by_kk.get((f.get("kind"), f.get("ket")))
            if r is not None and r not in rs:
                rs.append(r)
        sp = [r for r in rs if not r["kind"].startswith(_TANPA_PETA)]
        bukti = []
        for r in (sp or rs)[:2]:
            t = "%s: %s" % (r["fid"], r["arti"])
            if r in sp and r.get("lat") is not None and r.get("lon") is not None and "tikor" not in str(r["arti"]).lower():
                try:
                    t += " [%.6f, %.6f]" % (float(r["lat"]), float(r["lon"]))
                except (TypeError, ValueError):
                    pass
            bukti.append(t)
        if not rs:
            bukti = [str(f.get("ket")) for f in tm[:2] if f.get("ket")]
        try:
            aksi = X.tool1_kind_text(tm[0].get("kind") or "")[1] if tm else ""
        except Exception:
            aksi = ""
        out.append({"key": a.get("key"), "judul": a.get("judul"), "rincian": a.get("rincian"), "bukti": bukti,
                    "aksi": aksi, "fids": [r["fid"] for r in rs], "fid_sp": sp[0]["fid"] if sp else None,
                    "fid_img": next((r["fid"] for r in sp if r["fid"] in (imgs or {})), None),
                    "n_lain": max(0, max(len(rs), len(tm)) - len(bukti))})
    return out


def _short(t, n):
    t = " ".join(str(t).split())
    return t if len(t) <= n else t[:n - 1] + "…"


def _short_b(t, n):
    """Seperti _short, tetapi n = batas BYTE UTF-8 (kolom shapefile string(254) dihitung dalam byte: tanpa ini '…' atau
    huruf non-ASCII terpotong di tengah dan tampil sebagai karakter rusak di QGIS)."""
    t = " ".join(str(t).split())
    if len(t.encode("utf-8")) <= n:
        return t
    while len((t + "…").encode("utf-8")) > n:
        t = t[:-1]
    return t.rstrip() + "…"


def qc_by_std(qc):
    """{nomor standar: [(status, jenis, keterangan)]} untuk ditampilkan di kartu standar (CEK dulu)."""
    out = {}
    for it in qc:
        _p, kind, ket = it[:3]
        no, lab = qc_label(kind)
        no = no or 0                       # 0 = temuan jalur/tiang umum (tanpa nomor standar)
        if True:
            p = it[0]
            out.setdefault(no, []).append((qc_severity(kind), lab, _short(ket, 220),
                                           round(p.y(), 7), round(p.x(), 7), kind))

    def meters(t):
        m = re.search(r"(\d+(?:\.\d+)?) m\b", t[2])
        return -float(m.group(1)) if m else 0.0
    for no, v in out.items():
        v.sort(key=lambda t: (_qc.SEV_RANK.get(t[0], 9), meters(t) if no in (1, 9) else 0))
    return out


def read_dbf(path, encoding="utf-8"):
    """Baca tabel .dbf (dBASE III) tanpa OGR -> daftar dict. Angka dikembalikan sebagai teks/float; NULL -> None."""
    import struct
    out = []
    with open(path, "rb") as fh:
        head = fh.read(32)
        n, hlen, rlen = struct.unpack("<IHH", head[4:12])
        fields = []
        while True:
            d = fh.read(32)
            if not d or d[0] == 0x0D:
                break
            fields.append((d[:11].split(b"\0")[0].decode("ascii", "replace"), chr(d[11]), d[16]))
        fh.seek(hlen)
        for _ in range(n):
            r = fh.read(rlen)
            if not r or r[:1] == b"*":
                continue
            o, rec = 1, {}
            for name, typ, ln in fields:
                raw = r[o:o + ln].decode(encoding, "replace").strip()
                o += ln
                if typ in "NF":
                    try:
                        rec[name] = float(raw) if raw and not raw.startswith("*") else None
                    except ValueError:
                        rec[name] = None
                else:
                    rec[name] = raw or None
            out.append(rec)
    return out


PARAM_LABEL = [(r"^HP_JAUH", "Jarak HP ke tiang terdekat"), (r"RENTANG", "Bentang tiang ke tiang (sepanjang jalur)"),
               (r"BELOKAN", "Sudut belokan jalur"), (r"^INFO_KABEL_RENDAH", "Tinggi kabel di tengah bentang (perkiraan)"),
               (r"MELINTAS_JALAN", "Tinggi kabel di tengah bentang yang melintang jalan (perkiraan)"),
               (r"BOUNDARY|FUNNEL", "Jarak HP dari garis batas"), (r"DUPLIKAT", "Jarak antar HP"), (r"COLO", "Jarak / kapasitas FDT")]


def _qc_evidence(recs, hp_rows, poles, names, kinds, heights, src):
    """Bukti per temuan alat 1: aturan vs nilai, kutipan baris HPDB yang disebut ('baris N'), atribut tiang yang disebut,
    dan jejak (berkas sumber, profil, versi). Semua diambil dari data yang dibaca plugin - tanpa membuka folder."""
    pole_ix = {}
    for k_, (p, nm, kd) in enumerate(zip(poles, names, kinds)):
        if nm:
            pole_ix[str(nm)] = {"Nama": nm, "Jenis": "Tiang existing (EP)" if kd == "existing" else "Tiang baru (NP)",
                                "Tinggi (m)": ("%g" % heights[k_]) if k_ < len(heights) and heights[k_] else "-",
                                "Koordinat (lat, lon)": "%.7f, %.7f" % (p.y(), p.x())}
    hi_keys = ("HOMEPASS_LATITUDE", "HOMEPASS_LONGITUDE", "LATITUDE", "LONGITUDE", "LAT", "LONG", "HOMEPASS_HOUSE_NUMBER")
    out = {}
    for r in recs:
        ev = {}
        kind, val, lim, unit = r["kind"], r.get("value"), r.get("limit"), r.get("unit") or ""
        if val is not None or lim is not None:
            lab = next((t for rx, t in PARAM_LABEL if re.search(rx, kind)), r.get("title") or "Nilai")
            ev["rule"] = [(lab, lim, ("%.2f" % val).rstrip("0").rstrip(".") if isinstance(val, float) else val, unit)]
            if kind.startswith("INFO_KABEL_RENDAH") or "MELINTAS_JALAN" in kind:
                ev["note"] = "Untuk kabel rendah, nilai di bawah syarat berarti kabel lebih rendah dari ruang bebas minimum."
        rows = []
        for n_ in sorted({int(x) for x in re.findall(r"baris (\d+)", r.get("arti") or "")})[:4]:
            d = hp_rows.get(n_)
            if d:
                hi = [k for k in d if str(k).upper() in hi_keys] if "DUPLIKAT" in kind or "KMZ" in kind or "BERGESER" in kind \
                    else [k for k in d if str(k).upper() in ("HOMEPASS_HOUSE_NUMBER",)]
                rows.append({"t": "HPDB baris %d" % n_, "src": src.get("HPDB", ""), "d": d, "hi": hi})
        for nm in sorted({x for x in re.findall(r"[A-Za-z]{1,10}[- ]?\d{1,4}", r.get("arti") or "") if x in pole_ix})[:4]:
            rows.append({"t": "Tiang %s" % nm, "src": src.get("KMZ cluster", ""), "d": pole_ix[nm], "hi": ["Tinggi (m)"]})
        m_ = re.search(r"titik KMZ '([^']+)'", r.get("arti") or "")
        if m_:
            rows.append({"t": "Titik survei KMZ '%s'" % m_.group(1), "src": src.get("KMZ cluster", ""),
                         "d": {"Nama titik": m_.group(1), "Keterangan": "lihat jarak pada kalimat temuan"}, "hi": []})
        if rows:
            ev["rows"] = rows
        ev["audit"] = [("ID temuan", r["fid"]), ("Kode aturan", kind), ("Dasar aturan", r.get("dasar") or "")] + \
            [(k, v) for k, v in src.items() if v]
        out[r["fid"]] = ev
    return out


def qc_order(qc):
    """(items ternormalisasi, urutan) - urutan yang sama dipakai untuk ID temuan F-0001.. di QC_TEMUAN, HTML dan Word."""
    items = [qc_item(it) for it in qc]
    order = sorted(range(len(items)), key=lambda i_: (_qc.SEV_RANK.get(qc_severity(items[i_][1]), 9),
                                                     qc_label(items[i_][1])[0] or 99, qc_slug(items[i_][1])))
    return items, order


def qc_fid_map(qc):
    """{(kode, lon7, lat7, keterangan singkat): 'F-0001'} - kunci sama dengan qc_by_std untuk laporan HTML."""
    items, order = qc_order(qc)
    out = {}
    for n_, i_ in enumerate(order, 1):
        p, kind, ket = items[i_][0], items[i_][1], items[i_][2]
        out[(kind, round(p.x(), 7), round(p.y(), 7), _short(ket, 220))] = "F-%04d" % n_
    return out


def qc_counts(qc):
    """[(status, nomor standar, label, jumlah, contoh keterangan)] urut: CEK dulu, lalu nomor standar."""
    c = {}
    for it in qc:
        _p, kind, ket = it[:3]
        no, lab = qc_label(kind)
        key = (qc_severity(kind), no, lab)
        if key not in c:
            c[key] = [0, ket]
        c[key][0] += 1
    src = {}
    for it in qc:
        no, lab = qc_label(it[1])
        src.setdefault(lab, (qc_source(it[1]), qc_slug(it[1])))
    return sorted([(k[0], k[1], k[2], v[0], _short(v[1], 140), src[k[2]][0], src[k[2]][1]) for k, v in c.items()],
                  key=lambda t: (_qc.SEV_RANK.get(t[0], 9), t[1] or 99, t[2]))


def write_qc_kmz(path, title, qc):
    """QC_TEMUAN.kmz: folder 'PERLU DICEK' dan 'INFO', subfolder per jenis temuan (nomor standar + jumlah),
    ikon merah/kuning, garis merah untuk rentang, keterangan lengkap di balon."""
    import zipfile
    groups = {}
    for it in qc:
        p, kind, ket, pts, val, lim = qc_item(it)
        groups.setdefault(kind, []).append((p, ket, pts))

    def geom(p, pts):
        if pts:
            return "<LineString><tessellate>1</tessellate><coordinates>%s</coordinates></LineString>" % " ".join(
                "%.8f,%.8f,0" % (q.x(), q.y()) for q in pts)
        return "<Point><coordinates>%.8f,%.8f,0</coordinates></Point>" % (p.x(), p.y())

    def fold(info):
        ks = [k for k in groups if (qc_status(k) == "INFO") == info]
        ks.sort(key=lambda k: ((qc_label(k)[0] or 99), qc_label(k)[1]))
        out = []
        for k in ks:
            no, lab = qc_label(k)
            out.append("<Folder><name>%s%s (%d)</name>" % ("%d. " % no if no else "", _xe(lab), len(groups[k])))
            for p, ket, pts in groups[k]:
                sid = ("linfo" if info else "lcek") if pts else ("info" if info else "cek")
                out.append(
                    "<Placemark><name>%s</name><styleUrl>#%s</styleUrl><description><![CDATA[<b>%s</b><br>%s<br>"
                    "<small>tingkat: %s<br>dasar: %s<br>kode: %s</small>]]></description><ExtendedData><Data name=\"kode\"><value>%s</value>"
                    "</Data><Data name=\"severity\"><value>%s</value></Data></ExtendedData>%s</Placemark>" % (
                        _xe(_short(ket, 60)), sid, _xe(lab), _xe(_short(ket, 3000)).replace("]]>", "]] >"),
                        qc_severity(k), _xe(qc_source(k)), k, k, qc_severity(k), geom(p, pts)))
            out.append("</Folder>")
        n = sum(len(groups[k]) for k in ks)
        return ("<Folder><name>%s (%d)</name><open>%d</open>%s</Folder>" % (
            "INFO" if info else "PERLU DICEK", n, 0 if info else 1, "".join(out))) if ks else ""

    def style(sid, ic, sc):
        return ('<Style id="%s"><IconStyle><scale>%s</scale><Icon><href>%s</href></Icon>'
                '<hotSpot x="0.5" y="0" xunits="fraction" yunits="fraction"/></IconStyle>'
                '<LabelStyle><scale>0.7</scale></LabelStyle><ListStyle><ItemIcon><href>%s</href></ItemIcon>'
                '</ListStyle></Style>' % (sid, sc, kmz_icon(ic), kmz_icon(ic)))

    def lstyle(sid, col, w):
        return '<Style id="%s"><LineStyle><color>%s</color><width>%s</width></LineStyle></Style>' % (sid, col, w)
    kml = ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
           '<name>%s</name><open>1</open>%s%s%s%s%s%s</Document></kml>' % (
               _xe(title), style("cek", "pin_red", 0.9), style("info", "pin_yellow", 0.7),
               lstyle("lcek", "ff1c1ae3", 5), lstyle("linfo", "ff00d4ff", 4), fold(False), fold(True)))
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml.encode("utf-8"))
        kmz_add_icons(z, kml)
    os.replace(tmp, path)


# ---------- Kode wilayah untuk penamaan hasil (aman untuk batch) ----------
GENERIC_DIR_RX = re.compile(r"^\s*(tes|test|testing|uji|coba|sample|contoh|new folder|folder( baru)?|data|input|"
                            r"cluster|baru)?[\s_-]*\d*\s*$", re.IGNORECASE)


def cluster_label(cluster_dir, hpdb_path=""):
    """Nama cluster untuk tampilan: nama folder, kecuali folder umum/uji ('TES 2') -> dari nama file HPDB."""
    nm = os.path.basename(cluster_dir.rstrip("\\/"))
    hb = os.path.splitext(os.path.basename(hpdb_path or ""))[0]
    if GENERIC_DIR_RX.match(nm) and hb:
        t = re.sub(r"^HP[ _-]?(?:DB|BD)[_\s-]+", "", hb, flags=re.IGNORECASE)
        t = re.sub(r"^[A-Za-z][A-Za-z ]*?[_\s-]+(?=\d{9,12})", "", t)
        t = re.sub(r"_\d+\s*HP(?![A-Za-z]).*$|_\d+_[A-Za-z.]+$", "", t, flags=re.IGNORECASE)
        t = re.sub(r"^\s*\d{9,12}[\s_-]*", "", t).strip(" _-")
        if re.search(r"[A-Za-z]{3}", t):
            return t
    return nm


def kode_wilayah(cluster_dir, hpdb_path=""):
    """Contoh: folder 'MARTOBA RW 002' + HPDB_SIANTAR_... -> 'SIANTAR_MARTOBA_RW_002'."""
    nm = os.path.basename(cluster_dir.rstrip("\\/"))
    hb = os.path.splitext(os.path.basename(hpdb_path or ""))[0]
    if GENERIC_DIR_RX.match(nm) and hb:
        # folder uji/umum ('TES 2', 'New folder', '01') -> nama cluster dari nama file HPDB:
        # HPDB_<KOTA>_<ID> <NAMA>_<n>HP_<vendor>  atau  HPDB_<ID> <NAMA>_<n>HP_<vendor>
        t = re.sub(r"^HP[ _-]?(?:DB|BD)[_\s-]+", "", hb, flags=re.IGNORECASE)
        t = re.sub(r"^[A-Za-z][A-Za-z ]*?[_\s-]+(?=\d{9,12})", "", t)       # kota (dipasang lagi di bawah)
        t = re.sub(r"_\d+\s*HP(?![A-Za-z]).*$|_\d+_[A-Za-z.]+$", "", t, flags=re.IGNORECASE)
        if re.search(r"[A-Za-z]{3}", t):
            nm = t
    # buang ID cluster (9-12 digit), jumlah HP (101HP) dan nama vendor (PT.xxx) agar kode pendek & stabil
    nm = re.sub(r"(?<!\d)\d{9,12}(?!\d)", " ", nm)
    nm = re.sub(r"(?<![0-9])\d+\s*HP(?![A-Za-z]).*$", " ", nm, flags=re.IGNORECASE)
    nm = re.sub(r"(?<![A-Za-z])PT[.\s_]+\S+.*$", " ", nm, flags=re.IGNORECASE)
    nm = re.sub(r"[_\s-]+\d{1,5}[_\s-]+[A-Za-z.]{2,8}\s*$", " ", nm)          # ..._244_XYZ (jumlah HP + kode vendor)
    nm = re.sub(r"^\s*(KOTA|KABUPATEN|KAB\.?)\s+", "", nm, flags=re.IGNORECASE)
    nm = re.sub(r"(?<![A-Za-z])PERUMAHAN(?![A-Za-z])", "PERUM", nm, flags=re.IGNORECASE)
    code = re.sub(r"[^A-Z0-9]+", "_", nm.upper()).strip("_") or "CLUSTER"
    m = re.match(r"HP[ _-]?(?:DB|BD)[_\s-]+([A-Za-z][A-Za-z ]*?)[_\s-]+\d", os.path.basename(hpdb_path or ""))
    if m:
        city = re.sub(r"[^A-Z0-9]+", "_", m.group(1).upper()).strip("_")
        if city and city not in code:
            code = city + "_" + code
    return _short_code(code, 40)


def _short_code(code, n):
    """Pendekkan kode (maks n karakter) dengan MEMPERTAHANKAN bagian akhir (nama area/RW yang paling spesifik),
    membuang kata depan (kota/kabupaten) lebih dulu, + 4 karakter sidik agar tetap unik."""
    if len(code) <= n:
        return code
    import hashlib
    words = [w for w in code.split("_") if w]
    keep = []
    for w in reversed(words):
        if len("_".join([w] + keep)) > n - 5:
            break
        keep.insert(0, w)
    cut = "_".join(keep) or code[-(n - 5):]
    return "%s_%s" % (cut, hashlib.sha256(code.encode()).hexdigest()[:4].upper())


# ---------- HPDB attributes (FINDIM kelurahan/kecamatan + OLT cluster) ----------
_ATTR_CACHE = {}
_ADM_DROP = re.compile(r"\b(KELURAHAN|KEL|DESA|KECAMATAN|KEC|KOTA|KOTAMADYA|KABUPATEN|KAB|ADM|ADMINISTRASI)\b\.?")
_SYN = (("SUMATRA", "SUMATERA"), ("DKI ", ""), ("DAERAH ISTIMEWA ", "DI "), ("NANGGROE ACEH DARUSSALAM", "ACEH"))


_NUM_W = {"NOL": 0, "SATU": 1, "DUA": 2, "TIGA": 3, "EMPAT": 4, "LIMA": 5, "ENAM": 6, "TUJUH": 7,
          "DELAPAN": 8, "SEMBILAN": 9, "SEPULUH": 10, "SEBELAS": 11}
_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10,
          "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15}


def _num_tokens(toks):
    """'TIGA PULUH LIMA' -> '35', 'DELAPAN BELAS' -> '18', 'II' -> '2' (agar 3 Ilir = TIGA ILIR)."""
    out, i = [], 0
    while i < len(toks):
        t = toks[i]
        if t in _NUM_W:
            n = _NUM_W[t]
            if i + 1 < len(toks) and toks[i + 1] == "BELAS":
                n, i = n + 10, i + 1
            elif i + 1 < len(toks) and toks[i + 1] == "PULUH":
                n, i = n * 10, i + 1
                if i + 1 < len(toks) and toks[i + 1] in _NUM_W and _NUM_W[toks[i + 1]] < 10:
                    n, i = n + _NUM_W[toks[i + 1]], i + 1
            out.append(str(n))
        elif t in _ROMAN and i > 0:
            out.append(str(_ROMAN[t]))
        else:
            out.append(t)
        i += 1
    return out


# singkatan nama wilayah yang lazim di HPDB (KP MELAYU = KAMPUNG MELAYU, TJ PRIOK = TANJUNG PRIOK, ...)
_ABBR = {"KP": "KAMPUNG", "KPG": "KAMPUNG", "KAMP": "KAMPUNG", "TJ": "TANJUNG", "TJG": "TANJUNG", "SEI": "SUNGAI",
         "SG": "SUNGAI", "SGI": "SUNGAI", "PSR": "PASAR", "PD": "PONDOK", "PDK": "PONDOK", "BT": "BATU",
         "BKT": "BUKIT", "LBK": "LUBUK", "LB": "LUBUK", "TLK": "TELUK", "SP": "SIMPANG", "SMPG": "SIMPANG",
         "KRG": "KARANG", "PLG": "PALEMBANG", "JKT": "JAKARTA", "SBY": "SURABAYA", "BDG": "BANDUNG",
         "UTR": "UTARA", "SLT": "SELATAN", "SEL": "SELATAN",
         "BRT": "BARAT", "TMR": "TIMUR", "TENG": "TENGAH", "TGH": "TENGAH", "KB": "KEBUN"}
_FINDIM_VER = 5     # naik bila adm_norm/isi baris berubah (cache FINDIM di disk menyimpan nama yang sudah dinormalkan)


def _adm_beda(a, b):
    """Dua nama wilayah (sudah adm_norm) berbeda nyata: bukan ejaan/spasi yang sedikit lain."""
    import difflib
    return bool(a and b and a != b and difflib.SequenceMatcher(None, a, b).ratio() < 0.85)


def _findim_row_inkons(g, r):
    """3.15.8: baris FINDIM yang tidak konsisten DI DALAM BARISNYA SENDIRI. Kolom deskriptif (Kelurahan/City/District)
    dan kolom akhir operator (*_final_kelurahan/_city/_kecamatan) menunjuk wilayah berbeda: kota/kabupaten beda DAN
    kelurahan atau kecamatan juga beda (review Jambi 20-11-2026: JMB1-BYA01 'Bakung Jaya, Kota Jambi, Kec. Jambi
    Selatan' vs 'BAKUNG, KAB. MUARO JAMBI, MARO SEBO', kode pos 36382). Hanya kecamatan yang beda bukan cacat (pemekaran
    kecamatan lazim). -> '' bila konsisten, atau teks 'deskriptif X / akhir Y' untuk laporan."""
    pairs = (("kel", "kel2"), ("kec", "kec2"), ("city", "city2"))
    v = {a: (g(r, a), g(r, b)) for a, b in pairs}
    beda = {a for a, (x, y) in v.items() if _adm_beda(adm_norm(x), adm_norm(y))}
    if "city" not in beda or not (beda & {"kel", "kec"}):
        return ""
    return "kolom deskriptif %s / %s / Kec. %s, kolom akhir %s / %s / Kec. %s" % (
        v["kel"][1], v["city"][1], v["kec"][1], v["kel"][0], v["city"][0], v["kec"][0])


def adm_norm(v):
    v = " " + str(v or "").upper().replace("_", " ").replace("-", " ").replace(".", " ") + " "
    for a, b in _SYN:
        v = v.replace(a, b)
    v = _ADM_DROP.sub(" ", v)
    toks = [_ABBR.get(t, t) for t in re.findall(r"[A-Z0-9]+", v)]
    return "".join(_num_tokens(toks))


def load_attributes(path, feedback=None):
    """Baca sheet FINDIM (terbaru) dan OLT CLUSTER dari file hpdb_attributes*.xlsx.
    Hasil disimpan di memori selama QGIS terbuka (mode batch tidak membaca ulang)."""
    key = (path, os.path.getmtime(path), os.path.getsize(path))
    if key in _ATTR_CACHE:
        return _ATTR_CACHE[key]
    # cache disk: file FINDIM besar (puluhan detik dibaca), dibaca ulang hanya bila file berubah
    import hashlib
    cpath = None
    try:
        cpath = os.path.join(_cache_root(), "findim_%s.json.gz" % hashlib.sha256(
            ("%s|%d|%d|%d|%d" % (os.path.abspath(path).lower(), int(key[1]), key[2], _CACHE_VER, _FINDIM_VER)
             ).encode("utf-8")).hexdigest()[:16])
        if os.path.exists(cpath):
            att = _jload(cpath, gz=True)
            _ATTR_CACHE[key] = att
            return att
    except Exception:
        cpath = cpath if cpath else None
    csv_rows = None
    if path.lower().endswith(".csv"):
        # 3.15.40: FINDIM dari tautan Google Sheets = SATU sheet (FINDIM 2024) sebagai CSV; baris diproses sama persis
        # dengan sheet FINDIM di Excel. Tidak ada sheet OLT CLUSTER -> cek ID cluster ke OLT CLUSTER dilewati.
        import csv as _csv
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            csv_rows = [r for r in _csv.reader(fh)]
        names = ["FINDIM (Google Sheets)"]
    else:
        import zipfile as _z
        with _z.ZipFile(path) as z:
            wbx = ET.parse(z.open("xl/workbook.xml")).getroot()  # nosec B314
            names = [sh.get("name") or "" for sh in wbx.iter() if _local(sh.tag) == "sheet"]
    fnd = [n for n in names if re.search(r"findim", n, re.IGNORECASE)]

    def yr(n):
        m = re.search(r"(20\d{2})", n)
        return int(m.group(1)) if m else 0
    fnd.sort(key=lambda n: -yr(n))
    pick = set(fnd[:1]) | {n for n in names if re.search(r"olt\s*cluster", n, re.IGNORECASE)}
    if feedback:
        feedback.pushInfo("Reading area register (%s): %s" % (os.path.basename(path), ", ".join(sorted(pick))))
    sheets = ({names[0]: csv_rows} if csv_rows is not None else
              dict(read_xlsx(path, want=lambda n: n in pick, max_empty=500)))
    att = {"findim": [], "olt": {}, "sheets": sorted(pick)}
    for n in fnd[:1]:
        rows = sheets.get(n, [])
        if not rows:
            continue
        h = [str(c).strip().lower() for c in rows[0]]

        def col(*cands):
            """Nama kolom persis, atau pola '<awalan operator>_<nama>' (mis. xxx_final_kelurahan)."""
            for c in cands:
                if c.startswith("*_"):
                    rx = re.compile(r"^[a-z0-9]+_" + re.escape(c[2:]) + r"$")
                    hit = next((i for i, x in enumerate(h) if rx.match(x)), None)
                    if hit is not None:
                        return hit
                elif c in h:
                    return h.index(c)
            return None
        ix = {k: col(*v) for k, v in {
            "id": ("id", "findim id"), "kel": ("*_final_kelurahan",), "kel2": ("kelurahan",),
            "kec": ("*_final_kecamatan",), "kec2": ("district",), "city": ("*_final_city",),
            "city2": ("city", "kabupaten_kotamadya"), "prov": ("*_final_province",), "prov2": ("propinsi",),
            "pos": ("*_kode_pos", "kode_pos"), "reg": ("*_region",), "fid": ("findim_id2", "findim_id")}.items()}

        def g(r, a, b=None):
            for k in (a, b):
                i = ix.get(k) if k else None
                if i is not None and i < len(r) and str(r[i]).strip() not in ("", "-", "None"):
                    return str(r[i]).strip()
            return ""
        for r in rows[1:]:
            kel = g(r, "kel", "kel2")
            if not kel:
                continue
            kv = {adm_norm(x) for x in (g(r, "kel"), g(r, "kel2")) if x}
            cv = {adm_norm(x) for x in (g(r, "kec"), g(r, "kec2")) if x}
            tv = {adm_norm(x) for x in (g(r, "city"), g(r, "city2")) if x}
            att["findim"].append({"id": g(r, "id"), "kel": kel, "kec": g(r, "kec", "kec2"),
                                  "kv": kv, "cv": cv, "tv": tv, "inkons": _findim_row_inkons(g, r),
                                  "city": g(r, "city", "city2"), "prov": g(r, "prov", "prov2"),
                                  "pos": _clean_number(g(r, "pos")) if g(r, "pos") else "",
                                  "reg": g(r, "reg"), "fid": g(r, "fid"),
                                  # 3.15.19: tulisan resmi operator (kolom *_final_*) saja, tanpa cadangan kolom
                                  # deskriptif ('Kelurahan Girian Atas', 'Kabupaten Karawang') - acuan tulisan persis HPDB
                                  "fin": [g(r, "kel"), g(r, "kec"), g(r, "city"), g(r, "prov")],
                                  "n_kel": adm_norm(kel), "n_kec": adm_norm(g(r, "kec", "kec2")),
                                  "n_city": adm_norm(g(r, "city", "city2")), "n_prov": adm_norm(g(r, "prov", "prov2"))})
    for n, rows in sheets.items():
        if re.search(r"olt\s*cluster", n, re.IGNORECASE):
            for r in rows[1:]:
                # 3.15.19: baris cluster baru sering belum berkolom OLT (hanya ID + nama, mis. GIRIAN ATAS- LINGKUNGAN 1,
                # RW 004 SLAWI KULON di FINDIM 3 Des 2026) - dulu dilewati (syarat 3 kolom) lalu dilaporkan 'belum terdaftar'
                if len(r) >= 2 and r[0] and str(r[0]).strip():
                    olt_ = r[2] if len(r) >= 3 and r[2] not in (None, "") else "(OLT belum diisi di FINDIM)"
                    att["olt"][_clean_number(r[0])] = (r[1], olt_)
    _ATTR_CACHE.clear()
    _ATTR_CACHE[key] = att
    if cpath:
        try:
            os.makedirs(os.path.dirname(cpath), exist_ok=True)
            _jdump(att, cpath + ".tmp", gz=True)
            os.replace(cpath + ".tmp", cpath)
        except Exception as _e:
            _log.note(_e)
    return att


def _admin_diff_txt(stt, diff, best, kel, kec, city, prov):
    """Kalimat jelas: kolom mana yang beda, tertulis apa, FINDIM apa."""
    if not best:
        return "kelurahan '%s' tidak ada di FINDIM" % (kel or "-")
    if stt == "KOLOM_BERGESER":
        return "(kolom wilayah bergeser satu tingkat: tertulis %s / %s / %s, seharusnya Kel. %s, Kec. %s, %s)" % (
            kel or "-", kec or "-", city or "-", best["kel"], best["kec"], best["city"])
    if stt == "FINDIM_TIDAK_KONSISTEN":
        return "(data FINDIM tidak konsisten: baris %s %s; wilayah HPDB belum terverifikasi)" % (best["id"], best["inkons"])
    if stt == "BEDA_EJAAN_KELURAHAN":
        return "(KELURAHAN tertulis '%s', FINDIM %s '%s'; kecamatan '%s' dan kota '%s' sudah benar%s)" % (
            kel or "-", best["id"], nama_kel(best["kel"]), kec or "-", city or "-",
            "; Kemendagri: %s" % nama_kel(best["kmd_sama"]["kel"]) if best.get("kmd_sama") else "")
    col = {"kota": ("KOTA", city, best["city"]), "kecamatan": ("KECAMATAN", kec, best["kec"]),
           "provinsi": ("PROVINSI", prov, best["prov"])}
    parts = ["%s tertulis '%s', FINDIM '%s'" % (col[d][0], col[d][1] or "-", col[d][2]) for d in diff if d in col]
    return ("(" + ", ".join(parts) + "; kelurahan '%s' sudah benar)" % kel) if parts else "(%s)" % stt


def city_kind(s):
    """'KOTA' / 'KAB' / '' dari nama kota tertulis ('KOTA BOGOR', 'Kabupaten Bogor', 'KAB. TEGAL', 'KOTA ADM. JAKARTA
    SELATAN'). 'KOTABARU' / 'KOTAMOBAGU' tanpa awalan = ''."""
    s = str(s or "").strip().upper()
    if re.match(r"^(KOTA|KOTAMADYA)\b", s):
        return "KOTA"
    if re.match(r"^(KAB|KABUPATEN)\b", s):
        return "KAB"
    return ""


_FIN_LEARN = {}


def _fin_learn(att):
    """Tulisan final kota/kecamatan/provinsi yang sudah dipakai operator di baris FINDIM lain (kolom *_final_* terisi),
    per nama ternormalisasi - acuan format ('KOTA BITUNG', 'KAB. ACEH BARAT') untuk baris yang kolom final-nya kosong."""
    k = id(att)
    if k in _FIN_LEARN:
        return _FIN_LEARN[k]
    import collections
    city, kec, prov = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter), \
        collections.defaultdict(collections.Counter)
    for f in att.get("findim") or []:
        fin = f.get("fin") or []
        if len(fin) == 4:
            if fin[2]:
                city[(adm_norm(fin[2]), city_kind(fin[2]))][fin[2]] += 1
            if fin[1] and fin[2]:
                kec[(adm_norm(fin[2]), city_kind(fin[2]), adm_norm(fin[1]))][fin[1]] += 1
            if fin[3]:
                prov[adm_norm(fin[3])][fin[3]] += 1
    r = {"city": {a: b.most_common(1)[0][0] for a, b in city.items()},
         "kec": {a: b.most_common(1)[0][0] for a, b in kec.items()},
         "prov": {a: b.most_common(1)[0][0] for a, b in prov.items()}}
    _FIN_LEARN.clear()
    _FIN_LEARN[k] = r
    return r


def _up(s):
    return re.sub(r"\s+", " ", str(s or "").strip().upper())


def jelaskan_beda_tulisan(a, b):
    """Penjelasan singkat, mudah dimengerti, mengapa tulisan HPDB a tidak identik dengan FINDIM b."""
    a, b = str(a or ""), str(b or "")
    if not a:
        return "kosong"
    if a.upper() == b.upper():
        return "beda huruf besar/kecil (tulis huruf besar semua)"
    if re.match(r"^\d+$", a.strip()) and re.match(r"^\d+$", b.strip()):
        return "angka berbeda"
    A, B = re.sub(r"\s+", " ", a.strip().upper()), b.upper()
    for pre, nama in (("KOTA ", "KOTA"), ("KAB. ", "KAB.")):
        if B.startswith(pre) and not A.startswith(pre.strip(". ")):
            if A == B[len(pre):]:
                return "awalan '%s' tidak ditulis" % nama
    if A.startswith("KAB ") and B.startswith("KAB. ") and A[4:] == B[5:]:
        return "titik setelah KAB tidak ditulis (KAB. )"
    if A.startswith("KABUPATEN ") and B.startswith("KAB. ") and A[10:] == B[5:]:
        return "KABUPATEN harus disingkat KAB."
    al, bl = re.sub(r"[^A-Z0-9]", "", A), re.sub(r"[^A-Z0-9]", "", B)
    if al == bl:
        ket = []
        if B.count("-") > A.count("-"):
            ket.append("tanda hubung '-' tidak ditulis")
        elif A.count("-") > B.count("-"):
            ket.append("ada tanda hubung '-' yang tidak ada di FINDIM")
        if B.count(".") != A.count("."):
            ket.append("tanda titik '.' berbeda")
        if B.count(" ") < A.count(" ") and "-" not in A + B:
            ket.append("ada spasi berlebih (FINDIM ditulis sambung)")
        elif B.count(" ") > A.count(" ") and "-" not in A + B:
            ket.append("kurang spasi (FINDIM ditulis terpisah)")
        return ", ".join(ket) or "tanda baca/spasi berbeda"
    return "ejaan berbeda"


def findim_tulisan(att, best):
    """3.15.20 (arahan pengguna 4 Des 2026, kasus MANEMBO NEMBO ATAS vs FINDIM 'Manembo-nembo Atas'): tulisan wilayah
    yang WAJIB identik di HPDB (kolom AC-AF). Kolom final FINDIM bila terisi; bila kosong, diturunkan dari kolom
    deskriptif FINDIM baris yang sama: awalan Kelurahan/Desa/Kecamatan dibuang, huruf besar, tanda hubung & ejaan TETAP;
    kota 'Kota X' -> 'KOTA X', 'Kabupaten X' -> 'KAB. X' (format diambil dari baris FINDIM lain yang final-nya terisi
    bila ada). Hasil: ([kel, kec, city, prov], turunan?)"""
    fin = list((best or {}).get("fin") or ["", "", "", ""])
    if len(fin) != 4:
        fin = ["", "", "", ""]
    if all(fin) or not best:
        return fin, False
    lr = _fin_learn(att)
    kel = re.sub(r"^(KELURAHAN|KEL\.?|DESA|DS\.?)\s+", "", _up(best.get("kel")))
    kec = re.sub(r"^(KECAMATAN|KEC\.?)\s+", "", _up(best.get("kec")))
    c0 = _up(best.get("city"))
    kind = city_kind(c0)
    cn = adm_norm(c0)
    city = lr["city"].get((cn, kind)) or (
        re.sub(r"^(KOTAMADYA|KOTA)\s+", "KOTA ", c0) if kind == "KOTA" else
        re.sub(r"^(KABUPATEN|KAB\.?)\s+", "KAB. ", c0) if kind == "KAB" else c0)
    kec = lr["kec"].get((cn, kind, adm_norm(kec))) or kec
    prov = lr["prov"].get(adm_norm(best.get("prov"))) or _up(best.get("prov"))
    out = [fin[0] or kel, fin[1] or kec, fin[2] or city, fin[3] or prov]
    return out, True


_KMD_CACHE = {}


KEMENDAGRI_AKTIF = False   # 3.15.41 (arahan pengguna 11 Des 2026): "lepas dari Kemendagri, fokus pada FINDIM saja"


def find_kemendagri(ref_dir):
    """Berkas data wilayah resmi Kemendagri di folder referensi (WILAYAH_KEMENDAGRI_*.sql/.csv, format kode,nama
    seperti Kepmendagri No 300.2.2-2138 Tahun 2025). None bila tidak ada.
    3.15.41: SELALU None (KEMENDAGRI_AKTIF=False) - wilayah HPDB hanya dinilai terhadap FINDIM: tidak ada arbitrase
    ejaan (HPDB beda ejaan FINDIM = beda FINDIM) dan tidak ada cadangan bila kelurahan belum ada di FINDIM."""
    if not KEMENDAGRI_AKTIF:
        return None
    c = sorted(f for f in os.listdir(ref_dir) if re.search(r"kemendagri.*\.(sql|csv)$|^wilayah\.sql$", f, re.I)) \
        if ref_dir and os.path.isdir(ref_dir) else []
    if c:
        return os.path.join(ref_dir, c[-1])
    # 3.15.32 (arahan pengguna 8 Des 2026, KARANGPAWITAN Karawang: "meskipun FINDIM salah, ada cadangan resmi dan
    # valid"): data Kemendagri (Kepmendagri 300.2.2-2138/2025, cahyadsn/wilayah MIT) ikut di plugin, jadi rujukan resmi
    # selalu ada (QGIS maupun Simpul) walau folder referensi tidak memuat berkas WILAYAH_KEMENDAGRI_*.sql
    b = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "wilayah_kemendagri.json.gz")
    return b if os.path.isfile(b) else None


def load_kemendagri(path, att=None):
    """3.15.21 (arahan pengguna 4 Des 2026): rujukan resmi cadangan bila kelurahan tidak ada di FINDIM. Hasil berbentuk
    sama dengan att['findim'] (dipakai check_admin), tulisan resmi 'fin' = format HPDB/FINDIM ('MANEMBO-NEMBO ATAS',
    'MATUARI', 'KOTA BITUNG', 'SULAWESI UTARA')."""
    key = (path, os.path.getmtime(path))
    if key in _KMD_CACHE:
        return _KMD_CACHE[key]
    nm = {}
    if path.lower().endswith(".json.gz"):
        # 3.15.32: salinan bawaan plugin, baris [kode, nama, jenis, kecamatan, kab_kota, provinsi]
        import gzip
        import json
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for k, v, _j, kc, kb, p in json.load(fh)["data"]:
                nm[k], nm[k[:8]], nm[k[:5]], nm[k[:2]] = v, kc, kb, p
    else:
        with open(path, encoding="utf-8", errors="replace") as fh:
            txt = fh.read()
        for k, v in re.findall(r"['\"]?(\d{2}(?:\.\d{2}(?:\.\d{2}(?:\.\d{4})?)?)?)['\"]?\s*,\s*['\"]([^'\"\n]+)['\"]", txt):
            nm[k] = v.replace("''", "'").strip()
    rows = []
    for k, v in nm.items():
        if k.count(".") != 3:
            continue
        p, kb, kc = k[:2], k[:5], k[:8]
        if p not in nm or kb not in nm or kc not in nm:
            continue
        r = {"id": "Kemendagri %s" % k, "kel": v, "kec": nm[kc], "city": nm[kb], "prov": nm[p],
             "pos": "", "reg": "", "fid": "", "inkons": "", "fin": ["", "", "", ""],
             "jenis": "Kelurahan" if k[9] == "1" else "Desa", "sumber": "Kemendagri"}
        r["kv"], r["cv"], r["tv"] = {adm_norm(v)}, {adm_norm(nm[kc])}, {adm_norm(nm[kb])}
        r["n_kel"], r["n_kec"], r["n_city"], r["n_prov"] = adm_norm(v), adm_norm(nm[kc]), adm_norm(nm[kb]), adm_norm(nm[p])
        r["fin"] = findim_tulisan(att or {"findim": []}, r)[0]
        rows.append(r)
    out = {"findim": rows, "olt": {}, "sheets": [os.path.basename(path)]}
    _KMD_CACHE.clear()
    _KMD_CACHE[key] = out
    return out


def check_admin(att, kel, kec, city, prov):
    """Cocokkan satu kombinasi kelurahan/kecamatan/kota/provinsi dengan FINDIM.
    Hasil: (status, baris_findim_terbaik, daftar_beda, saran)."""
    import difflib
    nk, nc, nt, np_ = adm_norm(kel), adm_norm(kec), adm_norm(city), adm_norm(prov)
    cands = [f for f in att["findim"] if nk in f["kv"]] if nk else []
    if not cands:
        pool = [f for f in att["findim"] if nt and nt in f["tv"]] or att["findim"]
        # 3.15.4: saran ejaan hanya dari kecamatan yang sama dengan yang tertulis di HPDB. Dulu nama mirip di
        # kecamatan lain ikut disarankan (mis. 'Mantenan' Kec. Mertoyudan -> 'Mantingan' Kec. Salam) dan menyesatkan.
        if nc and any(nc in f["cv"] for f in pool):
            pool = [f for f in pool if nc in f["cv"]]
        elif nc:
            pool = []
        sug = difflib.get_close_matches(nk, list({f["n_kel"]: 1 for f in pool}), n=3, cutoff=0.75)
        names = []
        for sname in sug:
            f = next(f for f in pool if f["n_kel"] == sname)
            names.append("%s (Kec. %s, %s)" % (f["kel"], f["kec"], f["city"]))
        return "KELURAHAN_TIDAK_ADA", None, ["kelurahan"], names

    # 3.15.19: adm_norm membuang KOTA/KABUPATEN, padahal FINDIM membedakan Kota Bogor dan Kabupaten Bogor (9 kelurahan
    # bernama sama di keduanya: Tajur, Sukasari, Cibadak, Batu Tulis, ...). Jenis kota (KOTA/KAB) yang tertulis
    # harus sama dengan baris FINDIM; tanpa jenis + kelurahan ada di keduanya + kecamatan tak membedakan = beda kota.
    kh = city_kind(city)

    def kok(f):
        kf = city_kind(f["city"])
        return not kh or not kf or kh == kf

    def score(f):
        return (nt in f["tv"] and kok(f)) * 4 + (nc in f["cv"]) * 2 + (f["n_prov"] == np_)
    best = max(cands, key=score)
    if nt and (nt not in best["tv"] or not kok(best)):
        # 3.15.32 (KARANGPAWITAN, Kab. Karawang, 8 Des 2026): nama kelurahan persis ada di kota lain (Karangpawitan,
        # Kec. Kawali, Kab. Ciamis), sedangkan di kota & kecamatan yang ditulis HPDB ada kelurahan berejaan mirip
        # (FINDIM KWG1-KAN01 'Karawangpawitan'). Wilayah yang sama didahulukan: ini beda EJAAN kelurahan, bukan beda
        # kota/kecamatan. Siapa yang benar diputuskan pemanggil dengan data resmi Kemendagri.
        sm_ = difflib.SequenceMatcher(None)
        sm_.set_seq2(nk)
        near_ = []
        for f in att["findim"]:
            if nt in f["tv"] and kok(f) and (not nc or nc in f["cv"]) and f["n_kel"] != nk:
                sm_.set_seq1(f["n_kel"])
                if sm_.real_quick_ratio() >= 0.8 and sm_.quick_ratio() >= 0.8 and sm_.ratio() >= 0.8:
                    near_.append((sm_.ratio(), f))
        if near_:
            nb_ = max(near_, key=lambda t: t[0])[1]
            return "BEDA_EJAAN_KELURAHAN", nb_, ["kelurahan"], [
                "%s (Kec. %s, %s)" % (nb_["kel"], nb_["kec"], nb_["city"])]
    sug = []
    ambigu = False
    if nt and not kh:
        top_ = [f for f in cands if score(f) == score(best)]
        if len({city_kind(f["city"]) for f in top_} - {""}) > 1:
            ambigu = True
            sug = ["%s (Kec. %s, %s)" % (f["kel"], f["kec"], f["city"]) for f in top_[:3]]
    if nt and (nt not in best["tv"] or not kok(best)):
        # nama kelurahan sama ada di kota lain; cari yang mirip di kota yang ditulis HPDB
        pool = [f for f in att["findim"] if nt in f["tv"]]
        for sname in difflib.get_close_matches(nk, list({f["n_kel"]: 1 for f in pool}), n=3, cutoff=0.75):
            f = next(f for f in pool if f["n_kel"] == sname)
            sug.append("%s (Kec. %s, %s)" % (f["kel"], f["kec"], f["city"]))
    if nc and nc not in best["cv"] and not sug:
        # 3.15.32: kelurahan ada di kota yang sama tetapi kecamatan lain (MEKARJAYA ditulis Kec. Karawang Barat, padahal
        # Mekarjaya di Kec. Rawamerta): sebut juga ejaan mirip di kecamatan yang ditulis HPDB (Mekarjati) - bisa jadi salah
        # ketik kelurahan, bukan salah kecamatan
        pool = [f for f in att["findim"] if nc in f["cv"] and (not nt or nt in f["tv"])]
        for sname in difflib.get_close_matches(nk, list({f["n_kel"]: 1 for f in pool}), n=2, cutoff=0.75):
            f = next(f for f in pool if f["n_kel"] == sname)
            sug.append("%s (Kec. %s, %s)" % (f["kel"], f["kec"], f["city"]))
    diff = []
    if nt and (nt not in best["tv"] or not kok(best) or ambigu):
        diff.append("kota")
    if nc and nc not in best["cv"]:
        diff.append("kecamatan")
    if np_ and best["n_prov"] != np_:
        diff.append("provinsi")
    if diff and best.get("inkons"):
        # 3.15.8: baris FINDIM pembandingnya sendiri tidak konsisten -> wilayah HPDB belum bisa dinilai (bukan ERROR)
        return "FINDIM_TIDAK_KONSISTEN", best, diff, sug
    return ("OK" if not diff else "BEDA_" + "_".join(d.upper() for d in diff)), best, diff, sug


def nama_kel(s):
    """'Kelurahan Karawangpawitan' -> 'KARAWANGPAWITAN' (tanpa awalan, huruf besar) untuk kalimat laporan."""
    return re.sub(r"^(KELURAHAN|KEL\.?|DESA|DS\.?)\s+", "", _up(s))


def arbitrase_ejaan(att, kmd, kel, kec, city, prov, hasil):
    """3.15.32 (arahan pengguna 8 Des 2026: "meskipun FINDIM salah, ada cadangan yang resmi dan valid"): hasil
    check_admin 'BEDA_EJAAN_KELURAHAN' (kelurahan di kota & kecamatan yang sama, ejaan HPDB beda FINDIM) diputuskan
    dengan data resmi Kemendagri.
    - HPDB = Kemendagri (FINDIM yang salah ketik, mis. FINDIM 'Karawangpawitan', Kemendagri 32.15.01.1010
      'Karangpawitan'): status OK terhadap Kemendagri; tulisan acuan = kelurahan Kemendagri + kecamatan/kota/provinsi
      FINDIM. Jenis 'FINDIM_SALAH'.
    - FINDIM = Kemendagri (HPDB yang salah ketik): tetap BEDA_EJAAN_KELURAHAN, baris FINDIM diberi 'kmd_sama'. Jenis
      'HPDB_SALAH'.
    - Kemendagri tidak memutuskan: hasil tetap, jenis None.
    -> (stt, best, diff, sug, jenis)"""
    stt, best, diff, sug = hasil
    if stt != "BEDA_EJAAN_KELURAHAN" or not kmd or not best:
        return stt, best, diff, sug, None
    s2, b2, _d2, _g2 = check_admin(kmd, kel, kec, city, prov)
    if s2 == "OK" and b2 is not None:
        r = dict(b2)
        r["findim_ejaan"] = best
        r["fin"] = [b2["fin"][0]] + list(findim_tulisan(att, best)[0][1:])
        return "OK", r, [], [], "FINDIM_SALAH"
    kf_ = nama_kel(best["kel"])
    s3, b3, _d3, _g3 = check_admin(kmd, kf_, kec, city, prov)
    if s3 == "OK" and b3 is not None:
        r = dict(best)
        r["kmd_sama"] = b3
        return stt, r, diff, sug, "HPDB_SALAH"
    return stt, best, diff, sug, None


_NAMA_UMUM = {"PERUMAHAN", "PERUM", "RT", "RW", "GANG", "GG", "JL", "JALAN", "KOMPLEK", "KOMPLEKS", "KOMP", "APD",
              "DISTRIBUSI", "KMZ", "COLO", "CLUSTER", "BLOK", "BLOCK", "DESA", "KELURAHAN", "KEL", "DUSUN", "LINGKUNGAN"}


_ARAH = {"UTARA", "SELATAN", "BARAT", "TIMUR", "TENGAH", "HILIR", "HULU", "ILIR", "ULU"}


def _nama_token(s):
    """Kata penting nama cluster: huruf besar, ejaan lama 'OE' = 'U' (Kampoeng = Kampung), tanpa kata umum/angka/tanggal."""
    s = re.sub(r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b", " ", str(s or "").upper())
    s = re.sub(r"\(COLO\)", " ", s).replace("OE", "U")
    # nomor RT/RW/lingkungan/blok/gang adalah pembeda (RT 05 bukan RT 06): digabung jadi satu kata, nol depan dibuang
    s = re.sub(r"\b(RT|RW|LINGKUNGAN|LINGK|LING|LK|BLOK|BLOCK|GANG|GG|DUSUN|DSN|JALUR)\W*0*(\d+)\b",
               lambda m_: " %sN%s " % ({"LINGK": "LINGKUNGAN", "LING": "LINGKUNGAN", "LK": "LINGKUNGAN", "BLOCK": "BLOK",
                                        "GG": "GANG", "DSN": "DUSUN"}.get(m_.group(1), m_.group(1)), m_.group(2)), s)
    return [t for t in re.findall(r"[A-Z0-9]+", s) if t not in _NAMA_UMUM and not t.isdigit() and len(t) > 1]


def _nama_cluster_sama(a, names, subset=True):
    """Nama cluster a sama/mirip salah satu names: semua kata penting a (>= 2 kata) ada di nama itu, atau sebaliknya
    (hanya bila subset=True: nama resmi Funnel/OLT), atau rangkaian kata penting mirip >= 0,9. Nama folder cluster memuat
    nama kelurahan ('... EKA JAYA'), jadi untuk nama folder hanya kemiripan utuh yang dipakai (desain 'RT 005 EKA JAYA'
    bukan kembaran 'PERUMAHAN KAMPOENG SEJATI EKA JAYA')."""
    import difflib
    ta = _nama_token(a)
    if len(ta) < 2:
        return False
    num_a = {t for t in ta if re.match(r"^[A-Z]+N\d+$", t)}

    def _nums(s):
        # 3.15.8: nomor lepas di nama (Perumahan Surabaya Permai 1 vs 3) - tanpa tanggal, ID panjang, dan 'NN HP'
        s = re.sub(r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b", " ", str(s or "").upper())
        s = re.sub(r"\d+\s*HP\b|\d{5,}", " ", s)
        return {int(x) for x in re.findall(r"(?<![0-9A-Z])(\d{1,3})(?![0-9])", s)}
    nn_a = _nums(a)
    for b in names:
        tb = _nama_token(b)
        if len(tb) < 2:
            continue
        nn_b = _nums(b)
        if nn_a != nn_b:
            # nomor perumahan/tahap/RT berbeda (juga 'Permai 1' vs 'Permai' tanpa nomor) = cluster berbeda
            # (uji Bengkulu 21-11-2026: Perumahan Surabaya Permai 1 vs Surabaya Permai / Permai 3, 951 m)
            continue
        # nomor RT/RW/dusun/lingkungan berbeda = wilayah berbeda, walau sisa namanya sama (uji Cianjur 20-11-2026:
        # 'RW 001 DUSUN 1 MEKARSARI' bukan kembaran 'RW 007 DUSUN 3 MEKARSARI')
        num_b = {t for t in tb if re.match(r"^[A-Z]+N\d+$", t)}
        if num_a and num_b and num_a != num_b:
            continue
        # 3.15.8: arah mata angin beda = kelurahan beda (uji Bitung 24 Nov 2026: 'WANGURER UTARA LINGKUNGAN 4' dulu
        # dianggap kembaran desain 'WANGURER BARAT LINGKUNGAN 04', kemiripan huruf 0,9)
        dir_a = {t for t in ta if t in _ARAH}
        dir_b = {t for t in tb if t in _ARAH}
        if (dir_a or dir_b) and dir_a != dir_b:
            continue
        if subset and (set(ta) <= set(tb) or set(tb) <= set(ta)):
            return True
        if set(ta) == set(tb):
            return True
        if difflib.SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio() >= 0.9:
            return True
    return False


def _cluster_kembar(own_names, cl_id, pairs, folder_names=()):
    """3.15.8: [(fdt, desain)] -> [(fdt, desain, id_lain, nama_lain)] desain berID lain yang nama clusternya sama/mirip
    dengan cluster ini (kemungkinan cluster ganda / survei ulang). Satu entri per ID lain (FDT terdekat)."""
    out, seen = [], set()
    if not cl_id:
        return out          # tanpa ID cluster ini, desain bernama sama bisa jadi desain cluster ini sendiri
    for g, e in sorted(pairs, key=lambda ge: ge[0].get("d_entry", 0)):
        d = str(e.get("design") or "")
        m = re.search(r"(?<!\d)(\d{9,12})(?!\d)", d)
        if not m or (cl_id and m.group(1) == str(cl_id)) or m.group(1) in seen or e.get("drop"):
            continue
        nm = re.sub(r"^.*?KMZ[_\s-]+", "", d[m.end():], flags=re.IGNORECASE) or d[m.end():]
        nm = re.sub(r"[_\s-]+\d{1,2}-\d{1,2}-\d{2,4}\s*$", "", nm.strip(" _-")).strip()
        if _nama_cluster_sama(nm, [x for x in own_names if x]) or \
                _nama_cluster_sama(nm, [re.sub(r"[_\s-]+\d+\s*HP\b.*$", "", str(x), flags=re.I) for x in folder_names if x],
                                   subset=False):
            seen.add(m.group(1))
            out.append((g, e, m.group(1), nm))
    return out


def admin_geser(att, kel, kec, city, pos_set, name_txt):
    """3.15.8: kolom wilayah HPDB yang BERGESER satu tingkat (kecamatan ditulis di kolom kelurahan, kota di kolom
    kecamatan). Review Serang 20-11-2026 (Karundang RW 05): HPDB 'CIPOCOK JAYA / KOTA SERANG / SERANG', seharusnya
    Kel. KARUNDANG, Kec. CIPOCOK JAYA, KOTA SERANG. Karena Cipocok Jaya juga nama kelurahan, cek biasa menyimpulkan
    'kelurahan benar, kecamatan beda'. Baris FINDIM pengganti dipilih bila minimal 2 dari 3 bukti cocok: (1) nama
    kelurahannya ada di nama cluster/berkas, (2) kode posnya = kode pos HPDB, (3) pola geser: kelurahan HPDB = kecamatan
    FINDIM itu (atau kecamatan HPDB = kota FINDIM itu). -> (baris_findim, [bukti]) atau (None, [])."""
    nk, nc, nt = adm_norm(kel), adm_norm(kec), adm_norm(city)
    name_n = adm_norm(name_txt)
    pos_set = {str(p_).strip() for p_ in (pos_set or []) if str(p_).strip()}
    best, best_ev = None, []
    for f in att["findim"]:
        if f.get("inkons") or not f["n_kel"] or f["n_kel"] == nk:
            continue
        ev = []
        if len(f["n_kel"]) >= 5 and f["n_kel"] in name_n:
            ev.append("nama cluster memuat '%s'" % f["kel"])
        if f["pos"] and f["pos"] in pos_set:
            ev.append("kode pos %s = kode pos %s" % (f["pos"], f["kel"]))
        geser_ok = bool((nk and nk in f["cv"]) or (nc and nc in f["tv"]))
        if geser_ok:
            ev.append("kelurahan HPDB '%s' adalah nama kecamatannya" % kel if nk and nk in f["cv"] else
                      "kecamatan HPDB '%s' adalah nama kotanya" % kec)
        # pola geser WAJIB ada: nama cluster + kode pos saja bisa menunjuk kelurahan tetangga dengan kode pos sama
        # (uji Aceh Besar 21-11-2026: 'GAMPONG GLA DEYAH JL. GLA MEUNASAH BARO', kode pos sekecamatan 23370 -> dulu
        # salah disebut 'kolom bergeser', padahal hanya ejaan Gla/Gle Deyah)
        if geser_ok and len(ev) >= 2 and len(ev) > len(best_ev):
            best, best_ev = f, ev
    return best, best_ev


WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")
M_PER_DEG = 111320.0  # perkiraan 1 derajat dalam meter (cukup untuk toleransi snap)


class _SkipManifest(Exception):
    """Mode QC tanpa HPDB: manifest input desain sengaja tidak dibuat."""


_KEEP_ALIVE = []   # post-processor harus tetap direferensikan Python sampai QGIS selesai memakainya


def release_old_outputs(root, markers=("INPUT", "HASIL_PASCA_DESAIN")):
    """Lepas layer hasil run sebelumnya (di bawah folder root) dari proyek supaya file tidak terkunci
    Windows saat ditimpa. Wajib dipanggil di thread utama (prepareAlgorithm)."""
    try:
        root_n = os.path.normcase(os.path.abspath(root))
        prj = QgsProject.instance()
        ids = []
        for lid, lyr in prj.mapLayers().items():
            src = (lyr.source() or "").split("|")[0]
            if not src:
                continue
            s = os.path.normcase(os.path.abspath(src))
            if s.startswith(root_n) and any(m.lower() in s.lower() for m in markers):
                ids.append(lid)
        if ids:
            prj.removeMapLayers(ids)
        return len(ids)
    except Exception:
        return 0


class FunnelStyler(QgsProcessingLayerPostProcessorInterface):
    """Boundary Funnel: hanya garis tepi (tanpa isi) agar HP/tiang di bawahnya tetap terlihat; warna per grup."""

    def __init__(self, title=None):
        super().__init__()
        self.title = title          # 3.15.16: nama layer = file Funnel terbaru yang dibaca (existing + new city)

    def postProcessLayer(self, layer, context, feedback):
        try:
            from qgis.core import (QgsCategorizedSymbolRenderer, QgsFillSymbol, QgsRendererCategory,
                                   QgsPalLayerSettings, QgsVectorLayerSimpleLabeling, QgsTextFormat)
            # 3.15.16: + RFS EXTENSION dan Funnel NEW CITY dibedakan; nama layer menyebut file & tanggal sumber
            has_src = layer.fields().indexOf("sumber") >= 0
            expr = ("CASE WHEN upper(\"grup\") LIKE 'RFS DONE%' THEN 'done' "
                    "WHEN upper(\"grup\") LIKE 'RFS EXT%' THEN 'ext' "
                    "WHEN upper(\"status\") LIKE '%REJECT%' OR upper(\"status\") LIKE '%DROP%' THEN 'reject' "
                    + ("WHEN upper(\"sumber\") LIKE '%NEW CITY%' THEN 'new' " if has_src else "")
                    + "ELSE 'funnel' END")
            cats = []
            for val, col, txt in (("funnel", "#7b3294", "Boundary Funnel (existing city)"),
                                  ("new", "#0571b0", "Boundary Funnel (new city)"),
                                  ("done", "#d7191c", "RFS DONE (terbangun)"),
                                  ("ext", "#f28e2b", "RFS EXTENSION"),
                                  ("reject", "#9e9e9e", "Funnel reject/drop (diabaikan)")):
                sym = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": col, "outline_width": "0.7",
                                                  "outline_style": "dash" if val in ("reject", "ext") else "solid"})
                cats.append(QgsRendererCategory(val, sym, txt))
            layer.setRenderer(QgsCategorizedSymbolRenderer(expr, cats))
            if self.title:
                layer.setName(self.title)
            if has_src:
                layer.setMapTipTemplate("<b>[% \"Name\" %]</b><br>[% \"grup\" %] - [% \"status\" %]<br>"
                                        "HP plan: [% \"hp_plan\" %]<br><i>[% \"sumber\" %]</i>")
            pal = QgsPalLayerSettings()
            pal.fieldName = "Name"
            fmt = QgsTextFormat()
            fmt.setSize(7)
            pal.setFormat(fmt)
            layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
            layer.setLabelsEnabled(True)
            layer.triggerRepaint()
        except Exception as e:
            if feedback:
                feedback.reportError("Service boundary style not applied: %s" % e, fatalError=False)


class KmzStyler(QgsProcessingLayerPostProcessorInterface):
    """3.15.16: layer tampilan isi KMZ cluster. Poligon garis tepi hijau tanpa isi, jalur cyan, tiang merah, homepass
    toska; label nama hanya tiang (label HP terlalu padat). Nama layer: 'KMZ <file> (titik/garis/poligon)'."""

    def __init__(self, title):
        super().__init__()
        self.title = title

    def postProcessLayer(self, layer, context, feedback):
        try:
            from qgis.core import (QgsCategorizedSymbolRenderer, QgsMarkerSymbol, QgsLineSymbol, QgsFillSymbol,
                                   QgsRendererCategory, QgsPalLayerSettings, QgsVectorLayerSimpleLabeling, QgsTextFormat)
            layer.setName(self.title)
            gt = layer.geometryType()
            gt = getattr(gt, "value", gt)
            cats = []
            if gt == 0:          # titik
                for val, col, size, shape, txt in (("homepass", "#2EC4B6", "1.8", "circle", "Homepass (KMZ)"),
                                                   ("tiang", "#d7191c", "2.4", "circle", "Tiang (KMZ)"),
                                                   ("lain", "#ffbf00", "2.2", "diamond", "Titik lain (KMZ)")):
                    cats.append(QgsRendererCategory(val, QgsMarkerSymbol.createSimple(
                        {"name": shape, "color": col, "size": size, "outline_color": "#ffffff"}), txt))
            elif gt == 1:        # garis
                for val, col, txt in (("jalur", "#00b7eb", "Jalur kabel (KMZ)"), ("lain", "#ffbf00", "Garis lain (KMZ)")):
                    cats.append(QgsRendererCategory(val, QgsLineSymbol.createSimple(
                        {"line_color": col, "line_width": "0.6"}), txt))
            else:                # poligon
                cats.append(QgsRendererCategory("boundary", QgsFillSymbol.createSimple(
                    {"color": "0,0,0,0", "outline_color": "#33a02c", "outline_width": "0.8"}), "Poligon (BOUNDARY dll.)"))
            layer.setRenderer(QgsCategorizedSymbolRenderer("jenis", cats))
            if gt == 0:
                pal = QgsPalLayerSettings()
                pal.isExpression = True
                pal.fieldName = "CASE WHEN \"jenis\" <> 'homepass' THEN \"Name\" END"
                fmt = QgsTextFormat()
                fmt.setSize(7)
                pal.setFormat(fmt)
                layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
                layer.setLabelsEnabled(True)
            layer.setMapTipTemplate("<b>[% \"Name\" %]</b><br><i>[% \"folder\" %]</i>")
            layer.setDisplayExpression('"Name"')
            layer.triggerRepaint()
        except Exception as e:
            if feedback:
                feedback.reportError("KMZ layer style not applied: %s" % e, fatalError=False)


class FdtStyler(QgsProcessingLayerPostProcessorInterface):
    """Warna FDT: hijau bisa colo, oranye kurang, merah penuh/cek data, biru dipakai cluster ini,
    abu di luar batas; label kode + sisa. Dijalankan QGIS di thread utama setelah layer dimuat."""

    def postProcessLayer(self, layer, context, feedback):
        try:
            from qgis.core import (QgsCategorizedSymbolRenderer, QgsMarkerSymbol, QgsRendererCategory,
                                   QgsPalLayerSettings, QgsVectorLayerSimpleLabeling, QgsTextFormat)
            expr = ("CASE WHEN \"status\" = 'BISA COLO' THEN 'bisa' WHEN \"status\" LIKE 'KURANG%' THEN 'kurang' "
                    "WHEN \"status\" LIKE 'DI LUAR%' THEN 'luar' WHEN \"status\" LIKE 'SUDAH%' THEN 'sendiri' "
                    "ELSE 'penuh' END")
            cats = []
            for val, col, txt in (("bisa", "#1a9641", "Bisa colo"), ("kurang", "#fdae61", "Sisa kurang"),
                                  ("penuh", "#d7191c", "Penuh / cek data"), ("sendiri", "#2b83ba", "Dipakai cluster ini"),
                                  ("luar", "#9e9e9e", "Di luar batas colo")):
                sym = QgsMarkerSymbol.createSimple({"name": "square", "color": col, "size": "4",
                                                   "outline_color": "#000000"})
                cats.append(QgsRendererCategory(val, sym, txt))
            layer.setRenderer(QgsCategorizedSymbolRenderer(expr, cats))
            pal = QgsPalLayerSettings()
            pal.isExpression = True
            # label hanya FDT yang relevan (bisa colo / sisa kurang / dipakai cluster ini) agar peta tidak penuh tulisan
            pal.fieldName = ('CASE WHEN "status" = \'BISA COLO\' OR "status" LIKE \'KURANG%\' OR "status" LIKE \'SUDAH%\' '
                             'THEN "label" ELSE NULL END')
            fmt = QgsTextFormat()
            fmt.setSize(8)
            pal.setFormat(fmt)
            layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
            layer.setLabelsEnabled(True)
            layer.triggerRepaint()
        except Exception as e:
            if feedback:
                feedback.reportError("FDT style not applied: %s" % e, fatalError=False)


def style_qc_layer(layer):
    """Gaya temuan QC: merah = perlu dicek, kuning = info; garis tebal untuk rentang; label = keterangan singkat;
    tooltip = keterangan + dasar aturan. Layer ditandai agar dikenali panel Navigator QC Seranta."""
    from qgis.core import (QgsCategorizedSymbolRenderer, QgsMarkerSymbol, QgsLineSymbol, QgsRendererCategory,
                           QgsPalLayerSettings, QgsVectorLayerSimpleLabeling, QgsTextFormat, QgsTextBufferSettings)
    is_line = QgsWkbTypes.geometryType(layer.wkbType()) == _enum("Qgis.GeometryType.Line", "QgsWkbTypes.LineGeometry")
    cats = []
    key = "severity" if layer.fields().indexOf("severity") >= 0 else "status"
    try:
        kodes = {str(v) for v in layer.uniqueValues(layer.fields().indexOf("kode"))} if layer.fields().indexOf("kode") >= 0 else set()
    except Exception:
        kodes = set()
    low_cable = bool(kodes) and all(k.startswith("INFO_KABEL") for k in kodes)
    try:
        present = {str(v) for v in layer.uniqueValues(layer.fields().indexOf(key))}
    except Exception:
        present = set()
    table = ((("ERROR", "#e31a1c", 3.6, "ERROR - wajib diperbaiki"), ("WARNING", "#ff7f00", 3.2, "WARNING - perlu ditinjau"),
              ("UNVERIFIED", "#8c8c8c", 3.0, "UNVERIFIED - data belum cukup"), ("INFO", "#ffd000", 2.6, "INFO"))
             if key == "severity" else (("CEK", "#e31a1c", 3.6, "Perlu dicek"), ("INFO", "#ffb000", 2.6, "Info")))
    for val, col, size, txt in table:
        if present and val not in present:
            continue
        if is_line:
            props = {"color": col, "width": "1.4" if val in ("CEK", "ERROR", "WARNING") else "1.0", "capstyle": "round"}
            if low_cable:
                props.update({"line_style": "dash", "width": "0.8"})     # catatan tinggi kabel: garis putus tipis
            sym = QgsLineSymbol.createSimple(props)
        else:
            sym = QgsMarkerSymbol.createSimple({"name": "circle", "color": col, "size": str(size),
                                                "outline_color": "#ffffff"})
        cats.append(QgsRendererCategory(val, sym, txt))
    layer.setRenderer(QgsCategorizedSymbolRenderer(key, cats))
    pal = QgsPalLayerSettings()
    pal.isExpression = True
    # label garis dibedakan agar tidak terbaca menyatu: tinggi kabel di BAWAH garis, panjang bentang di ATAS garis
    pal.fieldName = ('CASE WHEN "kode" LIKE \'INFO_KABEL%\' THEN \'kabel ±\' || format_number("nilai", 1) || \' m dari tanah\' '
                     'WHEN "kode" LIKE \'%RENTANG%\' THEN \'bentang \' || format_number("nilai", 1) || \' m\' '
                     'WHEN "kode" = \'CLUSTER_LAIN_DIGABUNG\' THEN format_number("nilai", 0) || \' HP cluster lain\' '
                     'WHEN "nilai" IS NOT NULL THEN format_number("nilai", 1) || \' m\' ELSE "jenis" END') \
        if is_line else '"jenis"'
    fmt = QgsTextFormat()
    fmt.setSize(7.5)
    buf = QgsTextBufferSettings()
    buf.setEnabled(True)
    buf.setSize(0.8)
    fmt.setBuffer(buf)
    pal.setFormat(fmt)
    try:
        pal.placement = _enum("Qgis.LabelPlacement.Line", "QgsPalLayerSettings.Line") if is_line else pal.placement
    except Exception as _e:
        _log.note(_e)
    if is_line:
        try:
            side = _enum("Qgis.LabelLinePlacementFlag.BelowLine", "QgsPalLayerSettings.BelowLine") if low_cable else \
                _enum("Qgis.LabelLinePlacementFlag.AboveLine", "QgsPalLayerSettings.AboveLine")
            flags = side | _enum("Qgis.LabelLinePlacementFlag.MapOrientation", "QgsPalLayerSettings.MapOrientation")
            if hasattr(pal, "lineSettings"):
                pal.lineSettings().setPlacementFlags(flags)
            else:
                pal.placementFlags = int(flags)
            pal.dist = 1.2
            if low_cable:
                from qgis.PyQt.QtGui import QColor
                fmt.setColor(QColor("#7a5c00"))
                pal.setFormat(fmt)
        except Exception as _e:
            _log.note(_e)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)
    try:
        layer.setMapTipTemplate("<b>[% \"jenis\" %]</b> ([% \"severity\" %])<br>[% \"keterangan\" %]<br>"
                                "<i>dasar: [% \"dasar\" %]</i><br>review: [% \"review\" %]")
        layer.setDisplayExpression('"keterangan"')
        layer.setCustomProperty("seranta_qc", "1")
    except Exception as _e:
        _log.note(_e)
    return True


class QcStyler(QgsProcessingLayerPostProcessorInterface):
    """Terapkan gaya temuan QC saat layer dimuat dan kumpulkan semua kategori di sub-grup 'QC TEMUAN'."""
    def __init__(self, group=None, name=None):
        super().__init__()
        self.group = group
        self.name = name

    def postProcessLayer(self, layer, context, feedback):
        try:
            if self.name:
                layer.setName(self.name)      # nama jelas, mis. "S9 Rentang NP-NP > batas (4)"
            style_qc_layer(layer)
            layer.triggerRepaint()
        except Exception as e:
            if feedback:
                feedback.reportError("QC_TEMUAN style not applied: %s" % e, fatalError=False)
        try:
            root = QgsProject.instance().layerTreeRoot()
            node = root.findLayer(layer.id())
            if node is None:
                return
            parent = node.parent()
            # 3.15.2: sub-grup 'QC TEMUAN' dicari HANYA di grup cluster layer ini. Dulu findGroup() mencari ke seluruh
            # pohon layer, sehingga pada batch layer temuan satu cluster bisa masuk ke 'QC TEMUAN' cluster lain
            # (review Minahasa 2026: S9 Tataaran Patar 02 tampil di grup Tuutu 03).
            own = root.findGroup(self.group) if self.group else None
            if parent is not None and parent.name() == "QC TEMUAN" and (
                    own is None or (parent.parent() is not None and parent.parent().name() == own.name())):
                sub = parent
            else:
                base = own if own is not None else parent
                sub = next((c for c in base.children() if hasattr(c, "findGroups") and c.name() == "QC TEMUAN"), None) \
                    or base.insertGroup(0, "QC TEMUAN")
                # urutan: standar (S1..S9) dulu, lalu temuan tiang/jalur, lalu Info.
                # 3.15.5: layer baru langsung disisipkan di posisinya. Dulu seluruh sub-grup disusun ulang (disalin lalu
                # dihapus) setiap kali satu layer dimuat: batch 12 cluster +-1.000 operasi pohon layer, +-10 detik.
                def rank(nm):
                    return (nm.startswith("Info"), not nm.startswith("S"), nm)
                me = rank(node.name())
                idx = next((i for i, k in enumerate(sub.children()) if rank(k.name()) > me), len(sub.children()))
                sub.insertChildNode(idx, node.clone())
                parent.removeChildNode(node)
            sub.setExpanded(True)
        except Exception as _e:
            _log.note(_e)


class PoleStyler(QgsProcessingLayerPostProcessorInterface):
    """Tiang di peta QGIS: NP merah (per tinggi), EP hitam, label nama tiang."""
    def postProcessLayer(self, layer, context, feedback):
        try:
            from qgis.core import (QgsCategorizedSymbolRenderer, QgsMarkerSymbol, QgsRendererCategory,
                                   QgsPalLayerSettings, QgsVectorLayerSimpleLabeling, QgsTextFormat)
            vals = sorted({f["folder"] for f in layer.getFeatures()}, key=lambda v: (v == "EP", _natkey(v)))
            reds = ["#d7191c", "#e8590c", "#a50f15", "#f03b20", "#bd0026"]
            cats = []
            for i, v in enumerate(vals):
                if v == "EP":
                    sym = QgsMarkerSymbol.createSimple({"name": "square", "color": "#000000", "size": "2.6",
                                                       "outline_color": "#ffffff"})
                    lab = "EP (tiang existing)"
                else:
                    sym = QgsMarkerSymbol.createSimple({"name": "circle", "color": reds[i % len(reds)], "size": "2.8",
                                                       "outline_color": "#ffffff"})
                    lab = v.replace("NP/", "NP ")
                cats.append(QgsRendererCategory(v, sym, lab))
            layer.setRenderer(QgsCategorizedSymbolRenderer("folder", cats))
            pal = QgsPalLayerSettings()
            pal.fieldName = "Name"
            fmt = QgsTextFormat()
            fmt.setSize(7)
            pal.setFormat(fmt)
            layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
            layer.setLabelsEnabled(True)
            layer.triggerRepaint()
        except Exception as e:
            if feedback:
                feedback.reportError("POLE style not applied: %s" % e, fatalError=False)


class BuatInputDesain(QgsProcessingAlgorithm):
    HPDB = "HPDB"
    POLE = "POLE"
    ROADS = "ROADS"
    OUTDIR = "OUTDIR"
    ARCHIVE = "ARCHIVE"
    SNAP = "SNAP"
    SPAN = "SPAN"
    HPPOLE = "HPPOLE"
    REFILL = "REFILL"
    WORKDIR = "WORKDIR"
    CLUSTER_KMZ = "CLUSTER_KMZ"
    FUNNEL = "FUNNEL"
    COLO_MAX = "COLO_MAX"
    PROFILE = "PROFILE"
    OPEN_REPORT = "OPEN_REPORT"
    COLO_LOG = "COLO_LOG"
    TEMPLATE_STD = "TEMPLATE_STD"
    REMARK_STYLE = "REMARK_STYLE"
    REMARK_STYLE_OPTS = ["Simple: short plain sentences (e.g. 'there are homepasses more than 50 m from a pole'), "
                         "details stay in REMARKS.txt", "Detailed: rows, distances and values in the remarks"]
    NAMING = "NAMING"
    EXIST_SPAN = "EXIST_SPAN"          # lama (<= 3.1.x), tidak dipakai lagi
    SPAN_SCOPE = "SPAN_SCOPE"
    SPAN_SCOPE_OPTS = ["NP-NP and NP-EP (recommended: the designer can move NP poles)", "NP-NP only"]
    HP_TOL = "HP_TOL"
    BAKP = "BAKP"
    BAKP_FILE = "BAKP_FILE"
    QC_PROF = "QC_PROF"
    # 3.15.33: pilihan ini TIDAK lagi mengubah batas reject (selalu > 60 m). Indeks tetap (0/1) agar setelan lama terbaca.
    QC_PROF_OPTS = ["Span > 60 m = reject; 50-60 m = warning only for cities with a 50 m Perwal "
                    "(Kota Yogyakarta, Kota Pekalongan, Kota Tangerang Selatan) (recommended)",
                    "Span > 60 m = reject; always warn 50-60 m (city has its own 50 m regulation)"]
    COLO_BASIS = "COLO_BASIS"
    COLO_BASIS_OPTS = ["Straight line from the FDT to the nearest cluster pole (entry point)",
                       "Estimated cable length from the FDT to the farthest homepass (entry point + along the route)"]
    FUN_TOL = "FUN_TOL"
    CROSS = "CROSS"
    CROSS_DIR = "CROSS_DIR"
    GROUP = "GROUP"
    NAMING_OPTS = ["Per cluster: INPUT_<CODE>/<CODE>_HP.shp (safe for batches)",
                   "Fixed names: INPUT/HP.shp, POLE.kmz, ROADS.shp"]

    # ---------- metadata ----------
    def tr(self, s):
        return QCoreApplication.translate("BuatInputDesain", s)

    def createInstance(self):
        return BuatInputDesain()

    def name(self):
        return "buat_input_desain_apd"

    def displayName(self):
        return self.tr("Survey QC & Design Input")

    def group(self):
        return self.tr("FTTH Design")

    def groupId(self):
        return "ftth_design"

    def shortDescription(self):
        return self.tr("Survey folder (homepass spreadsheet + KMZ) -> survey QC and auto-design input (HP, poles, roads).")

    def shortHelpString(self):
        return self.tr(
            "<p><b>%s</b> v%s &copy; %s</p>"
            "<p><b>How to use</b>: pick the <b>survey folder</b> (homepass spreadsheet + KMZ) and click <b>Run</b>. "
            "Pick a parent folder to check many clusters at once. Everything else is found automatically.</p>"
            "<p><b>Output</b> (subfolder <code>INPUT_&lt;CODE&gt;</code>): HP.shp, POLE.kmz and ROADS.shp for the "
            "auto-design software, a QC summary (HTML, Word), review remarks (REMARKS.txt) and one finding layer per "
            "category (open them with <b>Vector &rsaquo; Seranta &rsaquo; QC Findings Navigator</b>).</p>"
            "<p><b>Checks</b>: homepass-to-pole distance, pole spans along the route, mid-span cable clearance, "
            "homepass spreadsheet vs KMZ and duplicates (also across neighbouring clusters), service and cluster "
            "boundaries, administrative area, colocation on existing FDTs, pole sheet, survey photos and the community "
            "permit document.</p>"
            "<p><b>No homepass spreadsheet?</b> The tool still runs a <b>KMZ-only QC</b> on the HP points of the KMZ "
            "(with a warning): checks that need the spreadsheet are skipped and no auto-design input (HP.csv) is made.</p>"
            "<p><b>Advanced</b> holds the optional settings (reference data folder, limits, naming); the defaults "
            "follow common practice. Reports and remarks are written in Indonesian.</p>"
            % (__product__, __version__, __author__))

    # ---------- parameters ----------
    def _adv(self, prm):
        """Tandai parameter sebagai 'Advanced' supaya form utama tetap ringkas."""
        prm.setFlags(prm.flags() | ADVANCED_FLAG)
        self.addParameter(prm)

    def initAlgorithm(self, config=None):
        # Form utama hanya 1 isian (folder); sisanya di "Advanced" dengan nilai bawaan yang aman.
        self.addParameter(QgsProcessingParameterFile(
            self.OUTDIR, self.tr("Survey folder (homepass spreadsheet + KMZ), or a parent folder for many clusters"),
            behavior=FOLDER_BEHAVIOR, optional=True))
        # 3.15.10: bahan yang dikirim sebagai arsip dipilih langsung (pemilih folder tidak bisa memilih berkas .zip)
        self.addParameter(QgsProcessingParameterFile(
            self.ARCHIVE, self.tr("OR survey archive (.zip / .rar / .7z) - extracted automatically next to the archive"),
            behavior=FILE_BEHAVIOR, optional=True, fileFilter="Archive (*.zip *.rar *.7z *.ZIP *.RAR *.7Z)"))
        try:                     # isi otomatis dengan folder referensi terakhir (juga dari versi lama)
            st_ = QgsSettings()
            last_ref = (st_.value("seranta/ref_dir", "")
                        or st_.value("seranta/funnel_dir", "") or "")
            last_ref = last_ref if last_ref and os.path.isdir(last_ref) else None
        except Exception:
            last_ref = None
        self._adv(QgsProcessingParameterFile(
            self.FUNNEL, self.tr("Reference data folder: service boundaries, existing network, area register "
                                 "(remembered; empty = search automatically)"),
            behavior=FOLDER_BEHAVIOR, optional=True, defaultValue=last_ref))
        self._adv(QgsProcessingParameterEnum(
            self.PROFILE, self.tr("Design profile (taken from the auto-design .sdproj config when present)"),
            options=[pp["name"] for pp in PROFILES], defaultValue=0))
        self._adv(QgsProcessingParameterEnum(
            self.QC_PROF, self.tr("Pole span rule"), options=self.QC_PROF_OPTS, defaultValue=0))
        self._adv(QgsProcessingParameterEnum(
            self.BAKP, self.tr("Community permit document check"), options=_bakp.MODES, defaultValue=0))
        self._adv(QgsProcessingParameterBoolean(
            self.OPEN_REPORT, self.tr("Open the QC summary when finished"), defaultValue=True))
        self._adv(QgsProcessingParameterEnum(
            self.NAMING, self.tr("Output file names"), options=self.NAMING_OPTS, defaultValue=0))
        self._adv(QgsProcessingParameterFile(
            self.WORKDIR, self.tr("Also copy to the auto-design working folder (one subfolder per cluster)"),
            behavior=FOLDER_BEHAVIOR, optional=True))
        self._adv(QgsProcessingParameterFile(
            self.HPDB, self.tr("Homepass spreadsheet (empty = found automatically)"),
            behavior=FILE_BEHAVIOR, optional=True,
            fileFilter="Spreadsheet (*.xlsx *.xls *.csv)"))
        self._adv(QgsProcessingParameterFile(
            self.CLUSTER_KMZ, self.tr("Cluster KMZ (empty = found automatically)"),
            behavior=FILE_BEHAVIOR, optional=True,
            fileFilter="KMZ/KML (*.kmz *.kml)"))
        self._adv(QgsProcessingParameterFile(
            self.POLE, self.tr("Separate pole KMZ (replaces the cluster KMZ)"),
            behavior=FILE_BEHAVIOR, optional=True,
            fileFilter="KMZ/KML (*.kmz *.kml)"))
        self._adv(QgsProcessingParameterFile(
            self.ROADS, self.tr("Separate route KMZ (replaces the cluster KMZ)"),
            behavior=FILE_BEHAVIOR, optional=True,
            fileFilter="KMZ/KML (*.kmz *.kml)"))
        self._adv(QgsProcessingParameterNumber(
            self.SNAP, self.tr("Route-to-pole snap tolerance (m)"),
            type=NUM_DOUBLE, defaultValue=10.0, minValue=0.1))
        self._adv(QgsProcessingParameterNumber(
            self.SPAN, self.tr("Maximum pole-to-pole span (m)"),
            type=NUM_DOUBLE, defaultValue=60.0, minValue=1))
        self._adv(QgsProcessingParameterNumber(
            self.HPPOLE, self.tr("Maximum homepass-to-nearest-pole distance (m)"),
            type=NUM_DOUBLE, defaultValue=50.0, minValue=1))
        self._adv(QgsProcessingParameterBoolean(
            self.REFILL, self.tr("Renumber the partner homepass ID column as H00001, H00002, ..."),
            defaultValue=True))
        self._adv(QgsProcessingParameterEnum(
            self.SPAN_SCOPE, self.tr("Spans to check (EP-EP spans on third-party poles are never checked)"),
            options=self.SPAN_SCOPE_OPTS, defaultValue=0))
        self._adv(QgsProcessingParameterNumber(
            self.FUN_TOL, self.tr("Homepass outside the service boundary but within this distance = edge note (m; 0 = strict)"),
            type=NUM_DOUBLE, defaultValue=FUN_ON_LINE_M, minValue=0))
        self._adv(QgsProcessingParameterBoolean(
            self.CROSS, self.tr("Cross-cluster check: duplicate homepasses and homepasses inside a neighbouring cluster boundary"),
            defaultValue=True))
        self._adv(QgsProcessingParameterBoolean(
            self.GROUP, self.tr("Group check: also check clusters designed as one network with this one "
                                "(writes REKAP_GRUP_1PIC)"), defaultValue=True))
        self._adv(QgsProcessingParameterFile(
            self.CROSS_DIR, self.tr("Extra folder of neighbouring clusters to compare with"),
            behavior=FOLDER_BEHAVIOR, optional=True))
        self._adv(QgsProcessingParameterFile(
            self.BAKP_FILE, self.tr("Community permit file when its name has no 'BAKP' (empty = found automatically)"),
            behavior=FILE_BEHAVIOR, optional=True, fileFilter="Permit (*.pdf *.jpg *.jpeg *.png)"))
        self._adv(QgsProcessingParameterNumber(
            self.HP_TOL, self.tr("Homepass match tolerance, spreadsheet vs KMZ (m)"),
            type=NUM_DOUBLE, defaultValue=5.0, minValue=0.1))
        self._adv(QgsProcessingParameterNumber(
            self.COLO_MAX, self.tr("Colocation: maximum distance from an existing FDT to the cluster (m)"),
            type=NUM_DOUBLE, defaultValue=1000.0, minValue=50))
        self._adv(QgsProcessingParameterEnum(
            self.COLO_BASIS, self.tr("Colocation: distance compared with the limit"),
            options=self.COLO_BASIS_OPTS, defaultValue=0))
        self._adv(QgsProcessingParameterEnum(
            self.REMARK_STYLE, self.tr("Review remarks wording (255 characters)"), options=self.REMARK_STYLE_OPTS,
            defaultValue=0))
        self._adv(QgsProcessingParameterBoolean(
            self.COLO_LOG, self.tr("Record in the reference folder: this cluster's planned FDT (COLO_RENCANA_<computer>.csv, avoids double booking) and its homepasses (ARSIP_HP_CLUSTER_<computer>.json, finds homes already in an earlier checked cluster). Every computer's files in a shared team folder are read"),
            defaultValue=True))
        self._adv(QgsProcessingParameterBoolean(
            self.TEMPLATE_STD, self.tr("Strict standard: HPDB headers/mandatory cells as template HP MANAGEMENT and KMZ "
                                       "POLE subfolders NP 6M/NP 7M/NP 9M/EP (reject if different)"),
            defaultValue=True))

    # ---------- helpers ----------
    @staticmethod
    def _norm(s):
        s = str(s or "")
        return re.sub(r"[^A-Z0-9]", "", (fix_header_typo(s) if HDR_TYPO_RX.search(s) else s).upper())

    def _pick_sheet(self, sheets):
        """Pilih sheet HPDB dari daftar (nama, baris)."""
        best = None
        for name, rows in sheets:
            hdr = self._find_header(rows)
            if hdr is None:
                continue
            hn = [self._norm(c) for c in rows[hdr]]
            score = 1
            if "HOMEPASSLATITUDE" in hn and "HOMEPASSLONGITUDE" in hn:
                score += 4   # sheet HPDB template operator, bukan sheet Pole
            if re.search(r"HP|HOMEPASS|ROW TO COLUMN", (name or "").upper()):
                score += 2
            score += min(len(rows), 100000) / 1e6
            if best is None or score > best[0]:
                best = (score, name, rows, hdr)
        return best

    def _read_table(self, path, feedback):
        """Baca semua baris HPDB sebagai teks, tanpa menebak header."""
        ext = os.path.splitext(path)[1].lower()
        if ext in (".xlsx", ".xlsm"):
            # Pembaca bawaan skrip: kebal terhadap sel liar di baris ke-1 juta
            # (GDAL menolak file seperti itu: "Too big gap with previous valid row").
            try:
                sheets = read_xlsx(path)
            except Exception as e:
                raise QgsProcessingException("Homepass spreadsheet not readable (%s): %s" % (type(e).__name__, e))
        else:
            sheets = []
            saved = {}
            for k, v in (("OGR_XLS_HEADERS", "DISABLE"), ("OGR_XLS_FIELD_TYPES", "STRING")):
                saved[k] = gdal.GetConfigOption(k)
                gdal.SetConfigOption(k, v)
            try:
                if ext == ".csv":
                    ds = gdal.OpenEx(path, gdal.OF_VECTOR,
                                     open_options=["HEADERS=NO", "AUTODETECT_TYPE=NO"])
                else:
                    ds = gdal.OpenEx(path, gdal.OF_VECTOR)
                if ds is None:
                    raise QgsProcessingException("Homepass spreadsheet cannot be opened: %s" % path)
                for li in range(ds.GetLayerCount()):
                    lyr = ds.GetLayer(li)
                    rows, empty = [], 0
                    for f in lyr:
                        r = ["" if f.GetField(i) is None else str(f.GetField(i)).strip()
                             for i in range(f.GetFieldCount())]
                        rows.append(r)
                        empty = 0 if any(r) else empty + 1
                        if empty >= 200 or feedback.isCanceled():
                            break
                    sheets.append((lyr.GetName(), rows))
                ds = None
            finally:
                for k, v in saved.items():
                    gdal.SetConfigOption(k, v)
        self._sheets = sheets
        best = self._pick_sheet(sheets)
        if best is None:
            raise QgsProcessingException(
                "No header row with LATITUDE and LONGITUDE columns in the homepass spreadsheet.")
        self._hp_sheet = best[1]
        self._hp_ext = ext                 # 3.15.28: nama sheet hanya dinilai untuk berkas Excel (CSV tidak bersheet)
        feedback.pushInfo("Homepass sheet: %s, header on row %d" % (best[1], best[3] + 1))
        return best[2], best[3]

    def _kmz_hp_table(self, kmz, feedback):
        """Mode QC tanpa HPDB: tabel HP dari titik di folder HP KMZ (bukan sub-folder EVIDENCE/foto).
        Kolom: ID (folder lingkungan/nama titik), lat, lon, nama titik, folder."""
        hp_rx = re.compile(r"\b(hp|homepass|home ?pass|rumah)\b", re.IGNORECASE)
        headers = ["Homepass_ID_Partner", "Homepass_Latitude", "Homepass_Longitude", "NAMA_TITIK_KMZ", "FOLDER_KMZ"]
        rows, seen, pts = [headers], {}, []

        # sama dengan kml_features (folder HP, bukan EVIDENCE), tetapi nama Document bertingkat (mis. satu KMZ '1 PIC'
        # berisi beberapa lingkungan sebagai Document) ikut dicatat untuk nama HP
        def walk(el, folders, area):
            for ch in el:
                tag = _strip(ch.tag)
                if tag in ("Folder", "Document"):
                    nm_ = next(((c.text or "").strip() for c in ch if _strip(c.tag) == "name"), "")
                    if tag == "Folder":
                        walk(ch, folders + [nm_], area if any(hp_rx.search(f) for f in folders) or hp_rx.search(nm_)
                             else (nm_ or area))
                    else:
                        walk(ch, folders, (nm_ or area) if el is not root else area)
                elif tag == "Placemark" and any(hp_rx.search(f) for f in folders) \
                        and not any(EVID_RX.search(f) for f in folders):
                    pn_ = next(((c.text or "").strip() for c in ch if _strip(c.tag) == "name"), "")
                    for g in ch.iter():
                        if _strip(g.tag) == "Point":
                            for c in g:
                                if _strip(c.tag) == "coordinates":
                                    q_ = _coords(c.text)
                                    if q_:
                                        pts.append((area, folders, pn_, q_[0]))
        root = kml_root(kmz)
        walk(root, [], "")
        n_area = len({a_ for a_, _f, _n, _g in pts})
        for area, folders, nm, geom in pts:
            hid = ("%s/%s" % (area, nm or "HP") if area and n_area > 1 else (nm or "HP")).strip()
            seen[hid] = seen.get(hid, 0) + 1
            if seen[hid] > 1:
                hid = "%s#%d" % (hid, seen[hid])
            rows.append([hid, "%.8f" % geom.y(), "%.8f" % geom.x(), nm or "", " / ".join(folders)])
        self._sheets, self._hp_sheet = [], None
        feedback.pushInfo("KMZ-only QC: %d HP points read from the HP folder(s) of %s" % (len(rows) - 1, os.path.basename(kmz)))
        if len(rows) == 1:
            raise QgsProcessingException(
                "KMZ-only QC: no HP folder (HP / HOMEPASS) with points in %s, and no HPDB in the folder." % kmz)
        return rows, 0

    def _find_header(self, rows):
        for i, r in enumerate(rows[:20]):
            n = [self._norm(c) for c in r]
            if any("LATITUDE" in c for c in n) and any("LONGITUDE" in c for c in n):
                return i
        return None

    def _pick_rx(self, headers, rx, skip=()):
        """Indeks kolom pertama yang nama ternormalisasinya cocok regex (mis. ID homepass operator apa pun)."""
        for i, h in enumerate(headers):
            if i not in skip and re.match(rx, self._norm(h)):
                return i
        return None

    def _cek_salesforce(self, outdir, funnel_dir, cl_id, data, headers, sf_best, att, mine, near, qc, rep, feedback,
                        hp_n=None, pic=None):
        """3.15.49 (arahan pengguna 14 Des 2026): isian task Salesforce vs data cluster. Berkas Salesforce = ekspor Report
        (CSV/XLSX) atau salinan teks halaman task (.txt) di folder referensi, folder cluster atau folder induknya.
        Tanpa berkas Salesforce -> None (laporan dan status tidak berubah). Semua beda = REJECT."""
        from . import salesforce as _sf
        dirs = [(funnel_dir, 2), (outdir, 1)]
        par_ = os.path.dirname(os.path.abspath(outdir).rstrip("\\/"))
        if par_ and par_.lower() != os.path.abspath(outdir).lower():
            dirs.append((par_, 1))
        try:
            cache_sf_ = _cache_root()
        except Exception as e_:      # noqa: BLE001
            _log.note(e_)
            cache_sf_ = None
        per, semua, files = _sf.muat(dirs, read_xlsx, lambda m_: feedback.reportError(m_, fatalError=False),
                                     cache_dir=cache_sf_)
        tak_ = list(_sf.TERAKHIR.get("tidak_terbaca") or [])
        if not files and not tak_:
            return None
        if not files:
            # 3.15.50: ada screenshot Salesforce tetapi tidak bisa dibaca (OCR belum terpasang/gagal) - jangan diam-diam
            txt = ("%d screenshot Salesforce belum bisa dibaca (%s): isian task tidak dicek. Pakai 'Tempel halaman "
                   "Salesforce' (teks) atau ekspor Report" % (len(tak_), tak_[0][1]))
            rep.append("")
            rep.append("SALESFORCE - isian task APD FTTH Task Management")
            rep.append("  [CEK] " + txt)
            qc.append((data[0][1], "WARN_SALESFORCE_TASK_TIDAK_ADA", txt, None, None, None))
            return {"cl_id": cl_id or "", "files": [os.path.basename(p_) for p_, _a in tak_], "rows": [],
                    "status": "TIDAK TERBACA", "seg": ("Isian Salesforce", "WARNING", "screenshot tidak terbaca")}

        def maj(i):
            if i is None:
                return ""
            c_ = Counter(r_[i].strip() for r_, _p in data if i < len(r_) and r_[i].strip() not in ("", "-"))
            return c_.most_common(1)[0][0] if c_ else ""
        ac = {"id": cl_id or "", "id_src": "ID cluster (nama berkas/folder HPDB)",
              "name": maj(self._pick(headers, ["CLUSTER_COMMERCIAL_NAME"], "\x00")),
              "name_src": "HPDB kolom CLUSTER_COMMERCIAL_NAME"}
        ixk = [self._pick(headers, [a_, b_], "\x00") for a_, b_ in (("SUBDISTRICT", "KELURAHAN"), ("DISTRICT", "KECAMATAN"),
                                                                   ("CITY", "KOTA"), ("PROVINCE", "PROVINSI"))]
        cmb = Counter(tuple((r_[i].strip() if i is not None and i < len(r_) else "") for i in ixk) for r_, _p in data)
        top = cmb.most_common(1)[0][0] if cmb else ("", "", "", "")
        stt, best = (sf_best or {}).get(top, (None, None))
        fin = None
        if best and att and stt != "FINDIM_TIDAK_KONSISTEN":
            fin, _tr = findim_tulisan(att, best)
        if fin and len(fin) == 4 and all(fin[:3]):
            src = "FINDIM %s" % best.get("id", "")
            ac.update(kel=fin[0], kec=fin[1], kota=fin[2])
        else:
            src = "HPDB (belum terverifikasi FINDIM)"
            ac.update(kel=top[0], kec=top[1], kota=top[2])
        for k_ in ("kel", "kec", "kota"):
            ac[k_ + "_src"] = src
        olt = ""
        if mine:
            olt = next((f_.get("olt") for f_ in (near or []) if f_.get("olt")
                        and _kunci_funnel(f_) == mine), "") or ""
        ac["lms"], ac["lms_src"] = olt, ("Funnel %s (Plan_OLT)" % mine[1]) if olt else ""
        task, cara = _sf.pilih_task(per, semua, cl_id, ac)
        rep.append("")
        rep.append("SALESFORCE - isian task APD FTTH Task Management (berkas: %s%s)" % (
            ", ".join(os.path.basename(f_) for f_ in files[:3]), " +%d" % (len(files) - 3) if len(files) > 3 else ""))
        res = {"cl_id": cl_id or "", "files": [os.path.basename(f_) for f_ in files], "rows": []}
        if task is None:
            txt = ("Task Salesforce untuk ID cluster %s tidak ada di berkas Salesforce (%d task dibaca): tempel halaman/"
                   "screenshot task cluster ini (Tempel halaman Salesforce), atau pastikan task ini ikut diekspor (filter "
                   "Report) dan Cluster ID Temporary-nya benar" % (cl_id or "-", len(semua)))
            if tak_:
                txt += "; %d screenshot belum bisa dibaca (%s)" % (len(tak_), tak_[0][1])
            rep.append("  [CEK] " + txt)
            qc.append((data[0][1], "WARN_SALESFORCE_TASK_TIDAK_ADA", txt, None, None, None))
            res.update(status="TASK TIDAK ADA", seg=("Isian Salesforce", "WARNING", "task cluster ini tidak ada di berkas"))
            return res
        ragu = []
        beda, lewat = _sf.bandingkan(task, ac, ragu)
        rep.append("  Task %s, stage %s, dari %s%s%s" % (
            task.get("task") or "-", task.get("stage") or "-", task.get("_src"),
            " (screenshot, dibaca OCR)" if task.get("_ocr") else "",
            " (dicocokkan dari Cluster Name + kelurahan; ID tidak ditemukan)" if cara == "nama" else ""))
        bset = {b_[0] for b_ in beda}
        rset = {b_[0] for b_ in ragu}
        for k_, lab_ in _sf.KOLOM:
            sfv_ = (task.get("id") or task.get("tmp") or "") if k_ == "id" else task.get(k_, "")
            hs_ = "BEDA (reject)" if lab_ in bset else ("CEK ULANG (mungkin salah baca screenshot)" if lab_ in rset else
                                                         ("tidak dicek: acuan tidak ada" if lab_ in lewat else "sama"))
            rep.append("  %-21s Salesforce '%s' | acuan '%s' (%s) -> %s" % (
                lab_, sfv_ or "-", ac.get(k_) or "-", ac.get(k_ + "_src") or "-", hs_))
            res["rows"].append((lab_, sfv_ or "", ac.get(k_) or "", ac.get(k_ + "_src") or "", hs_))
        for b_ in beda:
            if b_[0] == "Task Temporary Cluster":
                rep.append("  %-21s Salesforce '%s' | acuan '%s' -> BEDA (reject)" % b_[:3])
                res["rows"].append(b_ + ("BEDA (reject)",))
        if hp_n:
            # Jumlah Homepass = jumlah HP di HPDB cluster ini (dan KMZ); take out tercatat -> bukan reject
            n_h_, n_k_, n_t_, n_m_ = hp_n
            hh_, acu_, n_to_, src_to_ = _sf.cek_homepass(task, n_h_, n_k_, n_t_)
            sfh_ = task.get("hp") or ""
            if hh_ == "sama" and n_m_:
                hs_ = ("sama dengan HPDB, tetapi HPDB masih memuat %d HP take out: setelah dihapus dari HPDB, Jumlah "
                       "Homepass Salesforce juga harus %d" % (n_m_, n_h_ - n_m_))
            elif hh_ == "sama":
                hs_ = "sama" + ((" (take out %d HP tercatat: %s; Salesforce sudah diperbarui)" % (
                    n_to_, "; ".join(src_to_))) if n_to_ else "")
            elif hh_ == "ragu":
                hs_ = "CEK ULANG (mungkin salah baca screenshot)"
                ragu.append(("Jumlah Homepass", str(sfh_).strip(), str(n_h_), acu_))
            elif hh_ == "take_out":
                hs_ = "BELUM DIPERBARUI setelah take out (bukan reject)"
                txt_ = ("Jumlah Homepass Salesforce %s = HPDB %d + %d HP take out (%s): bukan reject; perbarui Jumlah "
                        "Homepass di Salesforce menjadi %d setelah take out disetujui" % (
                            sfh_, n_h_, n_to_, "; ".join(src_to_), n_h_))
                qc.append((data[0][1], "WARN_SALESFORCE_HP_TAKE_OUT", txt_, None, n_to_, 0))
            else:
                hs_ = "BEDA (reject)"
                beda.append(("Jumlah Homepass", str(sfh_).strip(), str(n_h_),
                             acu_ + ((" + take out %d HP (%s) tidak cocok" % (n_to_, "; ".join(src_to_))) if n_to_ else "")))
            if n_k_ is not None and n_k_ != n_h_:
                hs_ += "; HPDB %d dan KMZ %d belum sama (lihat standar 4)" % (n_h_, n_k_)
            rep.append("  %-21s Salesforce '%s' | acuan '%d' (%s) -> %s" % (
                "Jumlah Homepass", sfh_ or "-", n_h_, acu_, hs_))
            res["rows"].append(("Jumlah Homepass", str(sfh_), str(n_h_), acu_, hs_))
        res["task"] = task.get("task") or ""
        res["ocr"] = bool(task.get("_ocr"))
        # 3.15.50: 1 PIC - isian tertukar dengan cluster saudara, dan kelengkapan task Salesforce cluster saudara
        sib_ = []
        for g_ in pic or []:
            m_ = re.search(r"(?<!\d)(\d{9,12})(?!\d)", "%s %s %s" % (g_.get("kode") or "", g_.get("label") or "", os.path.basename(
                str(g_.get("dir") or "").rstrip("\\/"))))
            sib_.append((m_.group(1) if m_ else "", g_.get("label") or "", g_.get("n_hp")))
        if sib_:
            ada_ = [lb_ for i_, lb_, _n in sib_ if i_ and (per.get(_sf.id_norm(i_)) or per.get(_sf.id_ocr(i_)))]
            blm_ = [lb_ for i_, lb_, _n in sib_ if not (i_ and (per.get(_sf.id_norm(i_)) or per.get(_sf.id_ocr(i_))))]
            rep.append("  1 PIC: task Salesforce cluster saudara ada %d dari %d%s" % (
                len(ada_), len(sib_), ("; belum ada: %s (ambil halaman/screenshot task-nya)" % ", ".join(blm_))
                if blm_ else ""))
            res["pic_sf"] = {"ada": ada_, "belum": blm_}
            for j_, b_ in enumerate(beda):
                cocok_ = []
                for i_, lb_, n_ in sib_:
                    tk_ = (per.get(_sf.id_norm(i_)) or per.get(_sf.id_ocr(i_)) or [None])[0] if i_ else None
                    if b_[0] == "Jumlah Homepass" and n_ is not None and _sf.angka(b_[1]) == n_:
                        cocok_.append("sama dengan jumlah HP cluster saudara %s (%d)" % (lb_, n_))
                    elif b_[0] == "Cluster Name" and b_[1] and _sf.norm(b_[1]) and re.sub(
                            r"[^0-9A-Z]", "", _sf.norm(b_[1])) in re.sub(r"[^0-9A-Z]", "", _sf.norm(lb_)):
                        cocok_.append("nama cluster saudara %s" % lb_)
                    if tk_ is not None and b_[0] == "Cluster Name" and _sf.norm(tk_.get("name")) == _sf.norm(b_[2]):
                        cocok_.append("nama cluster ini tertulis di task cluster saudara %s" % lb_)
                if cocok_:
                    beda[j_] = (b_[0], b_[1], b_[2], "%s; kemungkinan isian TERTUKAR antar cluster 1 PIC: %s" % (
                        b_[3], "; ".join(cocok_)))
                    rep.append("  ! %s: kemungkinan tertukar dengan cluster saudara (%s)" % (b_[0], "; ".join(cocok_)))
        if ragu:
            isi_ = ["%s tidak terbaca (data cluster '%s')" % (r_[0], r_[2]) if not str(r_[1] or "").strip() else
                    "%s terbaca '%s', data cluster '%s'" % (r_[0], r_[1], r_[2]) for r_ in ragu]
            txt_ = ("Isian dari screenshot %s: %s. Bedanya hanya huruf/angka yang mirip (O/0, I/1, S/5, B/8), tanda "
                    "baca/spasi, atau isian tidak tertangkap dari screenshot, jadi bisa salah baca OCR: pastikan di "
                    "Salesforce (Tempel halaman teks untuk kepastian, atau screenshot yang lebih besar/tajam)" % (
                        task.get("_src") or "", "; ".join(isi_)))
            rep.append("  [CEK] " + txt_)
            qc.append((data[0][1], "WARN_SALESFORCE_OCR_RAGU", txt_, None, len(ragu), 0))
        if beda:
            qc.append((data[0][1], "SALESFORCE_ISIAN_BEDA",
                       "Task %s: %s. Perbaiki isian task di Salesforce" % (
                           task.get("task") or "Salesforce", "; ".join("%s tertulis '%s', seharusnya '%s'" % (
                               b_[0], b_[1] or "-", b_[2]) for b_ in beda)), None, len(beda), 0))
            res.update(status="REJECT", seg=("Isian Salesforce", False, "%d kolom beda: %s" % (
                len(beda), "; ".join("%s '%s' seharusnya '%s'" % (b_[0], b_[1] or "-", b_[2]) for b_ in beda[:3]))))
        elif ragu:
            res.update(status="CEK ULANG", seg=("Isian Salesforce", "WARNING", "%d isian screenshot perlu dicek ulang" %
                                                len(ragu)))
        else:
            res.update(status="SESUAI", seg=("Isian Salesforce", True, "sama dengan data cluster%s" % (
                (" (tidak dicek: %s)" % ", ".join(lewat)) if lewat else "")))
        return res

    def _pick(self, headers, exact, contains):
        n = [self._norm(h) for h in headers]
        for e in exact:
            if self._norm(e) in n:
                return n.index(self._norm(e))
        for i, h in enumerate(n):
            if contains in h:
                return i
        return None

    @staticmethod
    def _num(s):
        try:
            return float(str(s).replace(",", ".").strip())
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _walk(g, pts, lines):
        t = ogr.GT_Flatten(g.GetGeometryType())
        if t == ogr.wkbPoint:
            pts.append(QgsPointXY(g.GetX(), g.GetY()))
        elif t == ogr.wkbLineString:
            line = [QgsPointXY(g.GetX(i), g.GetY(i)) for i in range(g.GetPointCount())]
            if len(line) >= 2:
                lines.append(line)
        elif t in (ogr.wkbMultiPoint, ogr.wkbMultiLineString, ogr.wkbGeometryCollection):
            for i in range(g.GetGeometryCount()):
                BuatInputDesain._walk(g.GetGeometryRef(i), pts, lines)

    def _read_kml(self, path):
        ds = ogr.Open(path)
        if ds is None:
            raise QgsProcessingException("KMZ/KML cannot be opened: %s" % path)
        pts, lines, names, nlayers = [], [], [], ds.GetLayerCount()
        for li in range(nlayers):
            lyr = ds.GetLayer(li)
            for f in lyr:
                g = f.GetGeometryRef()
                if g is None:
                    continue
                before = len(pts)
                self._walk(g, pts, lines)
                nm = f.GetField("Name") if f.GetFieldIndex("Name") >= 0 else ""
                names.extend([nm or ""] * (len(pts) - before))
        ds = None
        return pts, lines, names, nlayers

    @staticmethod
    def _file_terkunci(path):
        """3.15.8: shapefile lama yang masih dibuka aplikasi lain (QGIS kedua, skrip, Explorer pratinjau). QGIS menghapus
        set shapefile lama SEBELUM menulis; file yang tidak dipegang (.shx/.prj/.cpg) ikut terhapus walaupun .shp/.dbf
        terkunci dan penulisan lalu gagal -> HP.shp rusak (uji 20-11-2026: QGIS GUI membuka hasil, skrip menulis ulang).
        Dicek dengan mengganti nama sementara: Windows menolak bila file sedang dibuka tanpa izin hapus. -> daftar file."""
        base_ = os.path.splitext(path)[0]
        locked = []
        for e in (".shp", ".shx", ".dbf"):
            p = base_ + e
            if not os.path.exists(p):
                continue
            tmp = p + ".cekkunci"
            try:
                os.rename(p, tmp)
            except OSError:
                locked.append(os.path.basename(p))
                continue
            os.rename(tmp, p)
        return locked

    @staticmethod
    def _write(layer, path, driver, context):
        if driver == "ESRI Shapefile":
            lk_ = BuatInputDesain._file_terkunci(path)
            if lk_:
                raise QgsProcessingException(
                    "Cannot write %s: %s is open in another application (another QGIS window or script). Close that QGIS "
                    "window or remove the layer there, then run again. Nothing was deleted." % (path, ", ".join(lk_)))
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = driver
        opts.fileEncoding = "UTF-8"
        err = QgsVectorFileWriter.writeAsVectorFormatV3(
            layer, path, context.transformContext(), opts)
        if err[0] != WRITER_OK:
            msg = str(err[1])
            if os.path.exists(path) or re.search(r"not a directory|permission|denied|being used|locked|sharing", msg, re.I):
                # GDAL di Windows melapor 'is not a directory' / 'Permission denied' bila file lama masih dipegang
                # aplikasi lain (layer masih terbuka di QGIS lain, Explorer pratinjau, OneDrive sinkron)
                msg += (" -> the old file is probably LOCKED: close the other QGIS/application that has it open (or remove "
                        "the layer from the project), wait for cloud sync to finish, then run again")
            raise QgsProcessingException("Cannot write %s: %s" % (path, msg))
        if driver == "ESRI Shapefile":
            # Windows: file lama yang masih dipegang koneksi OGR bisa 'terhapus tertunda' sehingga GDAL melapor sukses
            # tetapi .shx/.dbf tidak terbentuk -> layer rusak. Diperiksa agar tidak pernah lolos diam-diam.
            base_ = os.path.splitext(path)[0]
            miss_ = [e for e in (".shp", ".shx", ".dbf") if not os.path.exists(base_ + e)]
            if miss_:
                raise QgsProcessingException(
                    "Cannot write %s: %s was not created -> the old file is probably LOCKED (layer still open in another "
                    "QGIS/script, Explorer preview, cloud sync). Close that application and run again"
                    % (path, ", ".join(miss_)))

    @classmethod
    def _pulihkan_shp(cls, layer, path, context, feedback=None):
        """3.15.8: tulis ulang shapefile bila .shp/.shx/.dbf/.prj/.cpg-nya tidak lengkap. -> teks laporan atau ''."""
        base_ = os.path.splitext(path)[0]
        miss_ = [e for e in (".shp", ".shx", ".dbf", ".prj", ".cpg") if not os.path.exists(base_ + e)]
        if not miss_ or layer is None:
            return ""
        try:
            cls._write(layer, path, "ESRI Shapefile", context)
            still_ = [e for e in (".shp", ".shx", ".dbf", ".prj", ".cpg") if not os.path.exists(base_ + e)]
        except Exception as e:
            still_ = ["(%s)" % str(e)[:160]]
        txt = ("%s: %s hilang setelah ditulis; %s" % (
            os.path.basename(path), ", ".join(miss_),
            "ditulis ulang dari data HP di memori, sekarang lengkap" if not still_ else
            "penulisan ulang GAGAL (%s) - jalankan ulang" % ", ".join(still_)))
        if feedback:
            (feedback.pushWarning if not still_ else feedback.reportError)(txt)
        return txt

    # ---------- main ----------
    def prepareAlgorithm(self, parameters, context, feedback):
        root = self.parameterAsFile(parameters, self.OUTDIR, context)
        if root and os.path.isdir(root):
            n = release_old_outputs(root)
            # 3.15.8: grup 1 PIC menulis ulang hasil cluster saudara di folder induk yang sama. Layer saudara yang masih
            # dimuat dari run sebelumnya mengunci shapefile-nya ('GROUP: ... could not be checked', uji Gorontalo
            # 20-11-2026) -> lepas juga layer hasil Seranta (INPUT*) milik folder saudara.
            par_ = os.path.dirname(os.path.abspath(root))
            if par_ and par_ != os.path.abspath(root):
                n += release_old_outputs(par_)
            if n:
                feedback.pushInfo(f"{n} layers from the previous run were removed from the project so the files can be overwritten.")
        return True

    @staticmethod
    def _qc_word(qc, outp, inp, kode, cluster, std, judul, poles, names, kinds, hp_xy, segs, own_bnd, funnel_polys, feedback,
                 max_img=80, hp_attrs=None, heights=None, hp_rows=None, src=None, others=None, remarks=None):
        """Gambar peta per temuan (folder QC_GAMBAR) dan laporan Word <KODE>_LAPORAN_QC.docx.
        Kembali (nama file Word, {F-0001: data URI})."""
        import math
        from . import snapshot as _snap
        from . import docx_writer as _docx
        from . import penjelasan as X
        if not qc:
            return None, {}, None
        sc = _snap.Scene()
        for f in segs:
            try:
                g = f.geometry()
                parts = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
            except Exception:
                parts = []
            for part in parts:
                pts_ = [(q.x(), q.y()) for q in part]
                L_ = sum(math.hypot((b[0] - a[0]) * _geo.m_per_deg(a[1])[0], (b[1] - a[1]) * _geo.m_per_deg(a[1])[1])
                         for a, b in zip(pts_, pts_[1:]))
                sc.add_line(pts_, "route", {"Jenis": "Ruas jalur (ROADS)", "Panjang ruas (m)": "%.1f" % L_})
        for ring in own_bnd or []:
            sc.add_poly(ring[0], "boundary", {"Jenis": "BOUNDARY cluster (KMZ)"})
        for poly in funnel_polys or []:
            sc.add_poly(poly[0], "funnel", {"Jenis": "Funnel"})
        # cluster saudara (QC lintas cluster): BOUNDARY dan HP-nya ikut tergambar sebagai bukti
        for poly, lbl in (others or {}).get("bnd", []):
            sc.add_poly(poly[0], "boundary_other", {"Jenis": "BOUNDARY cluster saudara", "Cluster": lbl})
        for x, y, hn, lbl in (others or {}).get("hp", []):
            sc.add_point(x, y, "hp_other", "", {"Jenis": "HP cluster saudara", "Cluster": lbl, "No. rumah": hn or "-"})
        hp_attrs = hp_attrs or []
        for k_, (x, y, hid) in enumerate(hp_xy):
            sc.add_point(x, y, "hp", str(hid), hp_attrs[k_] if k_ < len(hp_attrs) else {"ID": hid})
        heights = heights or []
        for k_, (p, nm, kd) in enumerate(zip(poles, names, kinds)):
            a_ = {"Nama": nm or "", "Jenis": "Tiang existing (EP)" if kd == "existing" else "Tiang baru (NP)"}
            if k_ < len(heights) and heights[k_]:
                a_["Tinggi (m)"] = "%g" % heights[k_]
            sc.add_point(p.x(), p.y(), "pole_ext" if kd == "existing" else "pole_new", nm or "", a_)
        items, order = qc_order(qc)
        noisy = ("INFO_HP_ALAMAT_SAMA",)
        pxy = [(p.x(), p.y(), nm or "") for p, nm in zip(poles, names)]
        recs = []
        for n_, i_ in enumerate(order, 1):
            p, kind, ket, pts, val, lim = items[i_]
            if not pts and kind.startswith("HP_JAUH") and pxy:
                # tampilkan juga tiang terdekat di gambar: garis bantu HP -> tiang
                kx, ky_ = _geo.m_per_deg(p.y())
                q = min(pxy, key=lambda t: ((t[0] - p.x()) * kx) ** 2 + ((t[1] - p.y()) * ky_) ** 2)
                pts = [QgsPointXY(p.x(), p.y()), QgsPointXY(q[0], q[1])]
            obj = ket.split(":")[0].split(" (")[0].strip() if ":" in ket[:60] else ""
            sev = qc_severity(kind)
            lab = qc_label(kind)[1]
            # 3.15.3: temuan 'perlu ditinjau' yang menurut aturan review menjadi alasan reject diberi tanda yang sama
            # di Word dan HTML, supaya tingkat temuan tidak tampak bertentangan dengan keputusan Reject
            if sev != "ERROR" and any(kind == b_ or (b_.endswith("_") and kind.startswith(b_))
                                      for b_ in ((remarks or {}).get("blocking") or [])):
                lab += " (alasan reject)"
            arti, aksi = X.tool1_kind_text(kind)
            recs.append({"fid": "F-%04d" % n_, "sev": sev, "kind": kind, "title": lab, "obj": obj, "arti": ket,
                         "fix": aksi, "value": val, "limit": lim, "unit": qc_unit(kind) if val is not None else "",
                         "lat": p.y(), "lon": p.x(), "dasar": qc_source(kind), "source": "",
                         "line": [(q.x(), q.y()) for q in pts] if pts else None, "label": arti})
        # 3.15.29: temuan pertama tiap ALASAN REJECT selalu digambar dulu (peta bukti ringkasan 1 halaman), walau temuannya
        # banyak (JATIRAWA: 87 HP jauh + 87 HP luar boundary -> dulu peta 'luar boundary' tidak sempat dibuat)
        want_ = {r_["fid_sp"] for r_ in _ringkas_reject((remarks or {}).get("alasan") or [], recs, {}, X) if r_.get("fid_sp")}
        pick = [r for r in recs if r["fid"] in want_]
        pick += [r for r in recs if r["sev"] in ("ERROR", "WARNING") and r["fid"] not in want_]
        pick += [r for r in recs if r["sev"] not in ("ERROR", "WARNING") and r["kind"] not in noisy and r["fid"] not in want_]
        shots = []
        for r in pick[:max_img]:
            shots.append(dict(r, title="%s: %s" % (r["title"], r["arti"])))
        imgs = _snap.render_many(sc, shots, out_dir=os.path.join(inp, "QC_GAMBAR"), max_n=max_img)
        feedback.pushInfo("Finding map pictures: %d (folder QC_GAMBAR)" % len(imgs))
        # ringkasan per standar
        sev_rank = dict(zip(("ERROR", "WARNING", "UNVERIFIED", "INFO", "PASS"), range(5)))
        by_no = {}
        for r in recs:
            by_no.setdefault(qc_label(r["kind"])[0] or 0, []).append(r)
        rows = []
        for k in sorted(judul):
            ok = std.get(k, (None, ""))[0]
            lst = by_no.get(k, [])
            sev = "PASS" if ok is True else ("UNVERIFIED" if ok is None else
                                             (min((r["sev"] for r in lst), key=lambda v: sev_rank.get(v, 9)) if lst
                                              else ("WARNING" if k in _report_html.SOFT_STD else "ERROR")))
            rows.append(("%d. %s" % (k, judul[k]), sev, len(lst), str(std.get(k, (None, "-"))[1])[:180]))
        if by_no.get(0):
            lst = by_no[0]
            rows.append(("Jalur kabel dan tiang", min((r["sev"] for r in lst), key=lambda v: sev_rank.get(v, 9)), len(lst),
                         "pemeriksaan tambahan jalur & tiang"))
        # 3.15.29 (arahan pengguna 7 Des 2026): Word = SATU HALAMAN untuk desainer/vendor, hanya ALASAN REJECT yang sama
        # persis dengan keputusan remarks (tidak ada penilaian baru), tiap alasan spesifik + bukti (ID temuan, isi data,
        # koordinat, peta kecil). Rincian semua temuan tetap di HTML (bagian detail), QC_TEMUAN.shp/.kmz dan Navigator QC.
        ringkas = _ringkas_reject((remarks or {}).get("alasan") or [], recs, imgs, X)
        if not ringkas and (remarks or {}).get("status") == "REJECT":
            # pengaman: status REJECT tanpa butir alasan (mis. penyusunan alasan gagal) -> jangan tertulis 'tidak ada reject'
            ringkas = [{"key": "", "judul": "Alasan reject", "rincian": remarks.get("rinci") or remarks.get("text") or "-",
                        "bukti": [], "aksi": "", "fids": [], "fid_sp": None, "fid_img": None, "n_lain": 0}]
        by_fid_ = {r_["fid"]: r_ for r_ in recs}
        for r_ in ringkas:      # 3.15.30: koordinat temuan bukti tiap alasan (Word hal. 1 + ringkasan HTML)
            s_ = by_fid_.get(r_.get("fid_img") or r_.get("fid_sp") or "")
            if s_ and s_.get("lat") is not None:
                r_["lat"], r_["lon"] = s_["lat"], s_["lon"]
        if remarks is not None:
            remarks["ringkas"] = ringkas
        path = outp("LAPORAN_QC.docx")
        # 3.15.33 (arahan pengguna 9 Des 2026): Word yang diunduh/diteruskan = SATU HALAMAN temuan reject, bahasa umum
        # (tanpa nama alat, versi, berkas kerja). Rincian semua temuan (lampiran 3.15.30: lokasi, Google Maps, peta tiap
        # temuan) tetap dibuat, tetapi sebagai berkas TERPISAH <KODE>_RINCIAN_TEMUAN.docx untuk reviewer.
        _docx.ringkasan_reject(
            path, cluster.replace("_", " "), (remarks or {}).get("status") or "", (remarks or {}).get("text") or "",
            "ID cluster %s  ·  direview %s" % (kode, _dt.datetime.now().strftime("%d-%m-%Y")),
            [dict(r_, img=(imgs.get(r_["fid_img"]) or (None,))[0] if r_.get("fid_img") else None) for r_ in ringkas],
            lampiran={"meta_rows": [("Cluster", cluster), ("ID cluster", kode),
                                    ("Tanggal", _dt.datetime.now().strftime("%d-%m-%Y %H:%M")),
                                    ("Jumlah temuan", "%d (gambar peta: %d)" % (len(recs), len(imgs)))],
                      "summary_rows": rows, "findings": recs, "images": {k: v[0] for k, v in imgs.items()}},
            rincian_path=outp("RINCIAN_TEMUAN.docx"))
        feedback.pushInfo("Word report (1 page, reject findings only): %s; all findings: %s"
                          % (path, outp("RINCIAN_TEMUAN.docx")))
        from . import mapview as _mv
        map_data = _mv.data_from_scene(sc, recs)
        map_data["EV"] = _qc_evidence(recs, hp_rows or {}, poles, names, kinds, heights or [], src or {})
        return os.path.basename(path), {k: _snap.data_uri(v[0]) for k, v in imgs.items()}, map_data

    def processAlgorithm(self, parameters, context, feedback):
        outdir = self.parameterAsFile(parameters, self.OUTDIR, context)
        arc_ = self.parameterAsFile(parameters, self.ARCHIVE, context) if self.ARCHIVE in parameters else ""
        if not arc_ and outdir and os.path.isfile(outdir) and outdir.lower().endswith(_arsip.ARC_EXT):
            arc_ = outdir        # path arsip ditempel / diseret ke isian folder
        if arc_:
            if outdir and os.path.isdir(outdir):
                feedback.pushInfo("Both a folder and an archive were given: the archive is used.")
            try:
                outdir = _arsip.open_archive(arc_, lambda d_: bool(hpdb_candidates(d_)), HPDB_NAME_RX, feedback)
            except _arsip.ArsipError as e:
                raise QgsProcessingException("ARCHIVE NOT OPENED: %s. Extract it manually, then pick the extracted "
                                             "folder." % e)
            if outdir.startswith("\\\\?\\") and len(outdir) < 250:
                outdir = outdir[4:]
            feedback.pushInfo("Survey archive %s -> checking folder %s" % (os.path.basename(arc_), outdir))
        if not outdir or not os.path.isdir(outdir):
            raise QgsProcessingException("Pick an existing survey folder (or parent folder), or a survey archive "
                                         "(.zip / .rar / .7z).")
        outdir = _long_path_dir(outdir, feedback)
        # 3.15.10: bahan dalam arsip .zip/.rar/.7z diekstrak dulu (dulu dilewati diam-diam)
        try:
            if _arsip.prepare(outdir, lambda d_: bool(hpdb_candidates(d_)), HPDB_NAME_RX, feedback):
                outdir = _long_path_dir(outdir.replace("\\\\?\\", "", 1) if outdir.startswith("\\\\?\\") else outdir, feedback)
        except Exception as e:
            _log.note(e)
            feedback.reportError("Archives in the folder could not be checked: %s" % e, fatalError=False)
        o = {
            "hpdb": self.parameterAsFile(parameters, self.HPDB, context),
            "cluster_kmz": self.parameterAsFile(parameters, self.CLUSTER_KMZ, context),
            "pole_path": self.parameterAsFile(parameters, self.POLE, context),
            "road_path": self.parameterAsFile(parameters, self.ROADS, context),
            "snap_m": self.parameterAsDouble(parameters, self.SNAP, context),
            "span_max": self.parameterAsDouble(parameters, self.SPAN, context),
            "hp_max": self.parameterAsDouble(parameters, self.HPPOLE, context),
            "refill": self.parameterAsBool(parameters, self.REFILL, context),
            "workdir": self.parameterAsString(parameters, self.WORKDIR, context),
            "colo_max": self.parameterAsDouble(parameters, self.COLO_MAX, context),
            "profile": self.parameterAsEnum(parameters, self.PROFILE, context),
            "colo_log": self.parameterAsBool(parameters, self.COLO_LOG, context),
            "remark_style": ("rinci" if (self.REMARK_STYLE in parameters and
                                         self.parameterAsEnum(parameters, self.REMARK_STYLE, context) == 1) else "sederhana"),
            "naming": self.parameterAsEnum(parameters, self.NAMING, context),
            "exist_span": 0.0,
            "span_scope": self.parameterAsEnum(parameters, self.SPAN_SCOPE, context) if self.SPAN_SCOPE in parameters else 0,
            "hp_tol": self.parameterAsDouble(parameters, self.HP_TOL, context),
            "fun_tol": self.parameterAsDouble(parameters, self.FUN_TOL, context),
            "bakp_file": self.parameterAsFile(parameters, self.BAKP_FILE, context) if self.BAKP_FILE in parameters else "",
            # 3.15.33: deteksi selalu memakai profil bawaan (span > 60 m reject); regulasi daerah 50 m hanya peringatan
            "qc_profile": _qc.get_profile("APD_1X4")[0],
            "span_reg_mode": self.parameterAsEnum(parameters, self.QC_PROF, context) if self.QC_PROF in parameters else 0,
            "bakp": self.parameterAsEnum(parameters, self.BAKP, context) if self.BAKP in parameters else 0,
            "colo_basis": self.parameterAsEnum(parameters, self.COLO_BASIS, context) if self.COLO_BASIS in parameters else 0,
            "cross": self.parameterAsBool(parameters, self.CROSS, context) if self.CROSS in parameters else True,
            "template_std": (self.parameterAsBool(parameters, self.TEMPLATE_STD, context)
                             if self.TEMPLATE_STD in parameters else True),
            "group": self.parameterAsBool(parameters, self.GROUP, context) if self.GROUP in parameters else True,
            "cross_dir": self.parameterAsFile(parameters, self.CROSS_DIR, context) if self.CROSS_DIR in parameters else "",
        }
        self._sib_cache = {}
        ref_dir = self.parameterAsFile(parameters, self.FUNNEL, context)
        st = QgsSettings()
        if ref_dir and os.path.isdir(ref_dir):
            st.setValue("seranta/ref_dir", ref_dir)
        else:   # diingat dari run sebelumnya (juga membaca pengaturan versi lama)
            ref_dir = (st.value("seranta/ref_dir", "")
                       or st.value("seranta/funnel_dir", "") or "")
        if ref_dir and not os.path.isdir(ref_dir):
            feedback.reportError("The remembered reference data folder does not exist on this computer: %s" % ref_dir, fatalError=False)
            ref_dir = ""
        if not ref_dir:
            # Pengguna baru (mis. pasang dari ZIP) belum pernah mengisi isian 2: cari otomatis di sekitar folder cluster.
            auto = find_ref_dir(outdir) or find_ref_dir_bersama()
            if auto:
                ref_dir = auto
                st.setValue("seranta/ref_dir", auto)
                getattr(feedback, "pushWarning", feedback.pushInfo)("Reference data folder found automatically: %s (set it under Advanced if wrong)" % auto)
            else:
                getattr(feedback, "pushWarning", feedback.pushInfo)(
                    "NO REFERENCE DATA: the reference data folder is empty and was not found automatically. "
                    "Service boundary (checks 2 and 5), existing network/colocation (6 and 7) and area register (3) "
                    "checks are SKIPPED. Copy your team's reference folder (*FUNNEL*.kmz, DESIGN LITE*.kmz, "
                    "*attributes*.xlsx) and pick it under Advanced.")
        o["funnel_dir"] = ref_dir if ref_dir and os.path.isdir(ref_dir) else ""
        if o["funnel_dir"]:
            feedback.pushInfo("Reference data folder: %s" % o["funnel_dir"])
            for k, lab in REF_LABELS:
                fl = ref_files(o["funnel_dir"], k)
                feedback.pushInfo("  %s %-12s: %s" % ("OK " if fl else "-- ", lab,
                                  ", ".join(os.path.basename(x) for x in fl[:3]) + (" ..." if len(fl) > 3 else "")
                                  if fl else "none"))
        prof = resolve_profile(o["profile"], o["funnel_dir"], feedback)
        o.update(prof=prof, hp_per_spl=prof["hp_per_spl"], max_spl=prof["max_spl"])
        feedback.pushInfo("Profile: %s | FDT max %d HP, %d splitters 1x%d | FAT %d-%d HP, max distance %.0f m | source: %s" % (
            prof["name"], prof["fdt_cap"], prof["max_spl"], prof["ratio"], prof["fat_min"], prof["fat_max"],
            prof["fat_dist"], prof["src"]))
        self._to_load = []
        self._open_path = None
        open_rep = self.parameterAsBool(parameters, self.OPEN_REPORT, context) if self.OPEN_REPORT in parameters else True

        # Batch: folder induk yang tidak berisi HPDB tetapi subfoldernya berisi HPDB
        def has_hpdb(d):
            return bool(hpdb_candidates(d))

        def subdirs(d):
            return [os.path.join(d, x) for x in sorted(os.listdir(d))
                    if os.path.isdir(os.path.join(d, x)) and not x.upper().startswith(("INPUT", "_"))]
        def expand(d_, kmz_only_):
            """3.14.0: folder yang memuat beberapa cluster tanpa subfolder -> satu folder per cluster (_PER_BERKAS)."""
            if o["hpdb"] or o["cluster_kmz"]:
                return [d_]
            try:
                r_, note_ = split_flat_folder(d_, kmz_only_)
            except Exception as e_:
                _log.note(e_)
                r_, note_ = [], ""
            if r_:
                feedback.pushInfo("%s: %s" % (os.path.basename(d_.rstrip("\\/")) or d_, note_))
                return r_
            return [d_]
        clusters = [outdir]
        if not o["hpdb"] and has_hpdb(outdir):
            clusters = expand(outdir, False)
        if not o["hpdb"] and not has_hpdb(outdir):
            # tiap subfolder: berisi HPDB, atau (hasil ekstrak ZIP / folder bertingkat) HPDB-nya satu tingkat lebih dalam.
            # Dulu tingkat dalam hanya dicari bila TIDAK ada satu pun subfolder ber-HPDB, sehingga cluster bertingkat
            # di antara cluster biasa terlewat (review Minahasa 2026: 2547640210).
            clusters = []

            # 3.15.8: dicari sampai 3 tingkat (berhenti di folder yang ber-HPDB). Dulu 2 tingkat, sehingga bila batch
            # dijalankan dari folder di atas folder wilayah, cluster yang berkasnya satu tingkat lebih dalam (hasil
            # ekstrak ZIP 'X\X - ...\HPDB.xlsx') terlewat diam-diam (uji 22 Nov 2026: Minahasa 2547640210).
            def _scan(d_, depth_):
                for d2_ in subdirs(d_):
                    if has_hpdb(d2_):
                        clusters.extend(expand(d2_, False))
                    elif depth_ < 3:
                        _scan(d2_, depth_ + 1)
            _scan(outdir, 1)
            if not clusters:
                # Tidak ada HPDB sama sekali: QC tetap jalan dari KMZ saja (cek berbasis HPDB dilewati, dengan peringatan).
                # Hanya dipakai bila TIDAK ADA satu pun HPDB, sehingga run dengan HPDB tidak berubah.
                if kmz_candidates(outdir):
                    clusters = expand(outdir, True)
                else:
                    for d in subdirs(outdir):
                        if kmz_candidates(d):
                            clusters.extend(expand(d, True))
                        else:
                            for d2 in subdirs(d):
                                if kmz_candidates(d2):
                                    clusters.extend(expand(d2, True))
                if not clusters:
                    sheets = [os.path.relpath(os.path.join(r, f), outdir) for r, _ds, fs in os.walk(outdir)
                              for f in fs if os.path.splitext(f)[1].lower() in (".xlsx", ".xls", ".csv")][:6]
                    long_ = [os.path.join(r, f) for r, _ds, fs in os.walk(outdir) for f in fs
                             if len(os.path.join(r, f)) >= 250 and os.path.splitext(f)[1].lower()
                             in (".xlsx", ".xls", ".csv", ".kmz", ".kml")]
                    if long_:
                        # 3.15.8: dulu pesannya 'nama HPDB harus memuat HPDB' padahal namanya benar - penyebabnya jalur
                        # berkas > batas Windows 260 karakter (mis. zip diekstrak bertingkat 'X.kmz\X.kmz\...')
                        raise QgsProcessingException(
                            "PATH TOO LONG: %d survey file(s) in %s have a full path of 250+ characters (Windows limit 260) "
                            "and cannot be read, e.g. %s (%d characters). Move the cluster folder closer to the drive root "
                            "(e.g. C:\\QC\\...) or remove the extra nested folder left by extracting the zip, then run again."
                            % (len(long_), outdir, long_[0], len(long_[0])))
                    raise QgsProcessingException(
                        "No homepass spreadsheet (HPDB) and no survey KMZ in this folder or its subfolders: %s. "
                        "Spreadsheets found: %s. The HPDB file name must contain HPDB (or choose the file under Advanced)."
                        % (outdir, ", ".join(sheets) or "none"))
                # satu KMZ berisi beberapa area (KMZ '1 PIC': tiap lingkungan punya folder HP/tiang/jalur/BOUNDARY sendiri)
                # -> dipecah per area, masing-masing diperiksa sebagai satu cluster
                expanded = []
                for c_ in clusters:
                    try:
                        ar_ = split_kmz_areas(c_, _choose(c_, kmz_candidates(c_), "KMZ", "KMZ cluster"))
                    except Exception as e:
                        _log.note(e)
                        ar_ = []
                    if ar_:
                        feedback.pushInfo("%s: the KMZ holds %d areas with their own HP folder -> checked one by one (%s\\%s)"
                                          % (os.path.basename(c_.rstrip("\\/")), len(ar_), os.path.basename(c_.rstrip("\\/")),
                                             AREA_DIR))
                        expanded.extend(ar_)
                    else:
                        expanded.append(c_)
                clusters = expanded
                getattr(feedback, "pushWarning", feedback.pushInfo)(
                    "WARNING - NO HPDB: no homepass spreadsheet in %s. Running KMZ-ONLY QC on %d folder(s): poles, routes, "
                    "spans, HP points of the KMZ (distance to pole, access, duplicates, boundary). HPDB checks (HPDB vs KMZ, "
                    "IDs/addresses, FINDIM admin, BAKP, auto-design HP.csv/manifest) are SKIPPED. Do not submit this as a "
                    "full review." % (outdir, len(clusters)))
            if len(clusters) > 1 or clusters[0] != outdir:
                feedback.pushInfo("BATCH MODE: %d cluster folders found in %s" % (len(clusters), outdir))
            # 3.15.2: berkas survei dengan jalur > batas Windows (260 karakter) tidak terbaca, sehingga cluster-nya
            # terlewat TANPA pesan dan hasil cluster tetangganya ikut berubah. Sekarang diperingatkan dengan jelas.
            try:
                long_ = []
                for r_, ds_, fs_ in os.walk(outdir):
                    ds_[:] = [] if r_[len(outdir):].count(os.sep) >= 3 else [
                        d_ for d_ in ds_ if not d_.upper().startswith(("INPUT", "_"))]
                    long_ += [os.path.join(r_, f_) for f_ in fs_ if len(os.path.join(r_, f_)) >= 250
                              and os.path.splitext(f_)[1].lower() in (".xlsx", ".xls", ".csv", ".kmz", ".kml")]
                if long_ and not outdir.startswith("\\\\?\\"):      # 3.15.8: mode path panjang -> tidak terlewat
                    getattr(feedback, "pushWarning", feedback.pushInfo)(
                        "WARNING - PATH TOO LONG: %d survey file(s) have a full path of 250+ characters (Windows limit 260) "
                        "and may be SKIPPED, which also changes the cross-cluster result of their neighbours. Move the "
                        "folder closer to the drive root (e.g. C:\\QC\\...) or shorten folder names, then run again. "
                        "First: %s" % (len(long_), long_[0]))
            except OSError as _e:
                _log.note(_e)
        if len(clusters) == 1:
            res = self._run_cluster(clusters[0], o, context, feedback)
            if open_rep:
                self._open_path = res.get("laporan")
            if o.get("group", True) and o.get("cross", True) and res.get("pic_info"):
                self._run_group(res, o, context, feedback)
            return {self.OUTDIR: res.get("inp", outdir)}

        # mode batch: satu cluster gagal tidak menghentikan cluster lain
        rekap, seen = [], {}
        for i, cdir in enumerate(clusters, 1):
            if feedback.isCanceled():
                break
            feedback.pushInfo("")
            feedback.pushInfo("=" * 70)
            feedback.pushInfo("[%d/%d] %s" % (i, len(clusters), cdir))
            oo = dict(o, hpdb="", cluster_kmz="", pole_path="", road_path="")
            try:
                res = self._run_cluster(cdir, oo, context, feedback)
                k = res.get("kode", "")
                if k in seen:
                    feedback.reportError("WARNING: code %s is the same as cluster %s" % (k, seen[k]), fatalError=False)
                seen[k] = cdir
                rekap.append((os.path.basename(cdir), "OK", res))
            except Exception as e:
                feedback.reportError("FAILED %s: %s" % (os.path.basename(cdir), e), fatalError=False)
                # 3.13.0: KMZ tanpa tiang / tanpa garis jalur = data desain tidak lengkap -> remarks Reject (dulu hanya
                # 'GAGAL' tanpa remarks sehingga terlewat di rekap)
                rm_f_ = remarks_data_kosong(str(e))
                rekap.append((os.path.basename(cdir), "GAGAL: %s" % str(e)[:200],
                              {"remarks": rm_f_, "label": os.path.basename(cdir), "gagal": True} if rm_f_ else {}))
        lines = ["REKAP BATCH INPUT AUTODESIGN - %s" % _dt.datetime.now().strftime("%d-%m-%Y %H:%M"),
                 "Folder induk: %s" % outdir, "",
                 "Temuan = perlu dicek + info (i). Detail di <KODE>_QC_TEMUAN.shp (QGIS) / .kmz (aplikasi peta KMZ) dan <KODE>_LAPORAN_INPUT.txt", "",
                 # 'Proses' = alat berhasil dijalankan (OK/GAGAL); keputusan review ada di kolom 'Remarks'. Dulu satu kolom
                 # 'Status' berisi OK untuk cluster yang remarks-nya REJECT (review Tomohon 2026).
                 "%-34s %-6s %-8s %5s %5s %8s %-5s %-16s  %s" % ("Cluster", "Proses", "Remarks", "HP", "Tiang", "Temuan",
                                                               "BAKP", "Colo", "Folder hasil")]
        for nm, stt, r in rekap:
            lines.append("%-34s %-6s %-8s %5s %5s %8s %-5s %-16s  %s" % (
                nm[:34], stt[:6], ((r.get("remarks") or {}).get("status") or "-").replace("APPROVE DENGAN CATATAN", "APP+CTT")[:8],
                r.get("hp", "-"), r.get("poles", "-"), r.get("qc", "-"), r.get("bakp", "-"),
                (r.get("colo") or "-")[:16], r.get("inp", "")))
            if not stt.startswith("OK"):
                lines.append("    " + stt)
        lines.append("")
        lines.append("REMARKS (maks 255 karakter; detail & catatan di INPUT*/REMARKS.txt tiap cluster)")
        for nm, stt, r in rekap:
            rm_ = r.get("remarks") or {}
            if rm_:
                lines.append("  %s [%s, %d kar.]: %s" % (r.get("cl_id") or _remarks.short_label(r.get("label") or nm),
                                                         rm_.get("status"), rm_.get("length", 0),
                                                         rm_.get("text")))
                if r.get("pic"):
                    lines.append("      1 PIC/jaringan bersama dengan: %s" % ", ".join(r["pic"]))
        try:
            import csv as _csv
            rcsv = os.path.join(outdir, "REMARKS_BATCH_%s.csv" % _dt.datetime.now().strftime("%Y%m%d_%H%M"))
            with open(rcsv, "w", newline="", encoding="utf-8-sig") as fh_:
                w_ = _csv.writer(fh_, delimiter=";")
                w_.writerow(["cluster_id", "cluster", "status", "remarks", "panjang", "satu_pic_dengan", "catatan",
                             "remarks_rinci", "jenis_data"])
                for nm, stt, r in rekap:
                    rm_ = r.get("remarks") or {}
                    w_.writerow([r.get("cl_id", ""), r.get("label", nm), rm_.get("status", stt), rm_.get("text", ""),
                                 rm_.get("length", ""), ", ".join(r.get("pic") or []), " | ".join(rm_.get("notes") or []),
                                 rm_.get("rinci", rm_.get("text", "")), rm_.get("jenis", "")])
            lines.append("Remarks CSV: %s" % rcsv)
        except Exception as e:
            feedback.reportError("REMARKS_BATCH.csv not written: %s" % e, fatalError=False)
        # 3.15.49: rekap isian Salesforce semua cluster (1 PIC multi-cluster cukup dilihat di satu tabel)
        sf_all_ = [(r.get("label", nm), r["salesforce"]) for nm, _s, r in rekap if r and r.get("salesforce")]
        if sf_all_:
            lines.append("")
            lines.append("ISIAN SALESFORCE (dibanding data cluster; semua beda = REJECT)")
            for lb_, s_ in sf_all_:
                bd_ = [x_ for x_ in s_.get("rows") or [] if x_[4].startswith("BEDA")]
                lines.append("  %-12s %-34s %-14s %s" % (s_.get("cl_id") or "-", lb_[:34], s_.get("status", "-"), "; ".join(
                    "%s '%s' -> '%s'" % (x_[0], x_[1] or "-", x_[2]) for x_ in bd_[:3]) or ""))
            try:
                import csv as _csv
                scsv = os.path.join(outdir, "CEK_SALESFORCE_%s.csv" % _dt.datetime.now().strftime("%Y%m%d_%H%M"))
                with open(scsv, "w", newline="", encoding="utf-8-sig") as fh_:
                    w_ = _csv.writer(fh_, delimiter=";")
                    w_.writerow(["cluster_id", "cluster", "task_id", "kolom", "isian_salesforce", "seharusnya", "acuan", "hasil"])
                    for lb_, s_ in sf_all_:
                        for x_ in s_.get("rows") or [("-", "", "", "", s_.get("status", ""))]:
                            w_.writerow([s_.get("cl_id", ""), lb_, s_.get("task", "")] + list(x_))
                lines.append("Salesforce CSV: %s" % scsv)
            except Exception as e:
                feedback.reportError("CEK_SALESFORCE.csv not written: %s" % e, fatalError=False)
        try:
            grp_lines = self._group_reports([r for _n, _s, r in rekap if r and not r.get("gagal")], outdir, o, feedback)
            if grp_lines:
                lines.append("")
                lines.extend(grp_lines)
        except Exception as e:
            feedback.reportError("One-PIC group summary not written: %s" % e, fatalError=False)
        rk = os.path.join(outdir, "REKAP_BATCH_%s.txt" % _dt.datetime.now().strftime("%Y%m%d_%H%M"))
        with open(rk, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        feedback.pushInfo("")
        for ln in lines:
            feedback.pushInfo(ln)
        feedback.pushInfo("Batch summary: %s" % rk)
        if open_rep:
            self._open_path = rk
        # satu HTML untuk seluruh batch: semua cluster + remarks tambahan + unduh Word semua cluster sekaligus
        try:
            res_ = [r for _n, _s, r in rekap if r and not r.get("gagal")]
            if res_:
                lk_, seen_l = [], set()
                for g_ in _grup.groups(res_):
                    for a_, b_, p_ in g_["links"]:
                        ra_, rb_ = g_["by"][a_], g_["by"][b_]
                        key_ = (a_, b_)
                        if key_ in seen_l:
                            continue
                        seen_l.add(key_)
                        lk_.append((_grup.short_id(ra_.get("label"), ra_.get("cl_id")),
                                    _grup.short_id(rb_.get("label"), rb_.get("cl_id")), "; ".join(p_.get("signals") or []) or "-"))
                ginfo_ = []
                for g_ in _grup.groups(res_):
                    sm_ = _grup.summarize(g_, hp_per_spl=o.get("hp_per_spl", 32), fdt_cap=(o.get("prof") or {}).get("fdt_cap", 384),
                                          ratio=(o.get("prof") or {}).get("ratio", 4))
                    kt_ = {"jaringan": "Satu jaringan (1 PIC desain)", "paket": "Paket survei 1 PIC",
                           "berdampingan": "Cluster berdampingan"}[sm_["kind"]]
                    ginfo_.append({"ids": sm_["ids"], "status": sm_["status"],
                                   "title": "%s: %s" % (kt_, sm_["wilayah"] or " + ".join(sm_["ids"])),
                                   "meta": ([("Wilayah induk", sm_["wilayah"])] if sm_["wilayah"] else [])
                                   + [("Cluster", ", ".join(sm_["ids"])), ("Total HP", sm_["n_hp"]), ("Splitter", sm_["spl"]),
                                      ("FDT", sm_["fdt"]), ("Tiang di dua cluster", sm_["shared"])]
                                   + ([("BOUNDARY identik", "%d cluster" % sm_["bnd_same"])] if sm_["bnd_same"] else [])
                                   + ([("BAKP identik", "%d cluster" % sm_["bakp_same"])] if sm_["bakp_same"] else [])
                                   + ([("TSSR identik", "%d cluster" % sm_["tssr_same"])] if sm_.get("tssr_same") else [])
                                   + ([("BOUNDARY tumpang tindih", "%d pasang, %d HP di irisan" % (
                                       sm_["overlap_pairs"], sm_["overlap_hp"]))] if sm_.get("overlap_pairs") else [])
                                   + ([("Rencana FDT grup", "tidak terpadu (%d rencana)" % sm_["plan"]["n_target"])]
                                      if sm_["plan"]["terpadu"] is False else [])
                                   + [("Remarks grup", sm_["remarks"])]})
                st_ = [((r_.get("remarks") or {}).get("status") or "-") for r_ in res_]
                n_hp_ = sum(int(r_.get("hp") or 0) for r_ in res_)
                when_ = _dt.datetime.now().strftime("%d-%m-%Y %H:%M")
                rk_html = os.path.splitext(rk)[0] + ".html"
                _lgrup.build(
                    rk_html, "Batch %s (%d cluster)" % (os.path.basename(outdir.rstrip("\\/")), len(res_)),
                    "%d reject, %d approve dgn catatan, %d approve%s" % (
                        st_.count("REJECT"), st_.count("APPROVE DENGAN CATATAN"), st_.count("APPROVE"),
                        (", %d gagal diproses" % (len(rekap) - len(res_))) if len(rekap) > len(res_) else ""),
                    [("Folder", outdir), ("Cluster", len(res_)), ("Total HP", n_hp_),
                     ("Grup 1 PIC / berdampingan", len(_grup.groups(res_))), ("Dibuat", when_)]
                    # 3.15.34: cluster yang gagal diproses disebut namanya dan alasannya (dulu hanya angka di subjudul,
                    # cluster itu seolah hilang dari laporan - BANCARKEMBAR RW 08, 9 Des 2026)
                    + [("Gagal diproses (cek ulang)", "%s - %s" % (nm_g, st_g[7:].strip() or "tidak diketahui"))
                       for nm_g, st_g, _r in rekap if str(st_g).startswith("GAGAL")],
                    lk_, sorted(res_, key=lambda r_: _grup.short_id(r_.get("label"), r_.get("cl_id"))),
                    "%s v%s" % (__product__, __version__), when_, kind="batch", groups=ginfo_)
                feedback.pushInfo("Batch HTML (all clusters, extra remarks, one Word download): %s" % rk_html)
                if open_rep:
                    self._open_path = rk_html
        except Exception as e:
            feedback.reportError("Batch HTML not written: %s" % e, fatalError=False)
        return {self.OUTDIR: outdir}

    def _run_group(self, res0, o, context, feedback, max_members=12):
        """Mode grup 1 PIC (satu cluster dipilih): cluster yang satu jaringan / 1 PIC dengan cluster ini (dan rantai
        hubungannya) ikut dijalankan lengkap, lalu dibuat REKAP_GRUP_1PIC di folder INPUT setiap anggota."""
        done = {_grup.norm_dir(res0.get("dir")): res0}
        queue = [p_.get("dir") for p_ in res0.get("pic_info") or [] if p_.get("dir")]
        while queue and len(done) < max_members and not feedback.isCanceled():
            d_ = queue.pop(0)
            k_ = _grup.norm_dir(d_)
            if k_ in done or not os.path.isdir(d_):
                continue
            feedback.pushInfo("")
            feedback.pushInfo("=" * 70)
            feedback.pushInfo("ONE-PIC GROUP: cluster %s checked as well (one network / one designer with %s)"
                              % (os.path.basename(d_), os.path.basename(res0.get("dir") or "")))
            try:
                r_ = self._run_cluster(d_, dict(o, hpdb="", cluster_kmz="", pole_path="", road_path=""), context, feedback)
                done[k_] = r_
                queue.extend(p_.get("dir") for p_ in r_.get("pic_info") or [] if p_.get("dir"))
            except Exception as e:
                feedback.reportError("GROUP: %s could not be checked: %s" % (os.path.basename(d_), e), fatalError=False)
        self._group_reports(list(done.values()), None, o, feedback, primary=res0.get("inp"))

    def _group_reports(self, results, outdir, o, feedback, primary=None):
        """Tulis REKAP_GRUP_1PIC_<ID...>.txt/.csv untuk setiap grup (folder INPUT tiap anggota; juga folder induk batch).
        Kembali baris ringkasan untuk REKAP_BATCH."""
        prof = o.get("prof") or {}
        out = []
        for g in _grup.groups(results):
            sm = _grup.summarize(g, hp_per_spl=o.get("hp_per_spl", 32), fdt_cap=prof.get("fdt_cap", 384),
                                 ratio=prof.get("ratio", 4))
            name = "REKAP_GRUP_1PIC_%s.txt" % "_".join(sm["ids"])[:120]
            when = _dt.datetime.now().strftime("%d-%m-%Y %H:%M")
            targets = [r_.get("inp") for r_ in g["members"] if r_.get("inp")] + ([outdir] if outdir else [])
            for t_ in targets:
                try:
                    # 3.15.3: nama dipendekkan bila jalur lengkap melewati batas Windows (dulu rekap grup gagal ditulis
                    # di folder cluster bernama panjang, mis. hasil ekstrak ZIP Google Drive)
                    nm_ = next((c_ for c_ in (name, "REKAP_GRUP_1PIC_%s_+%d.txt" % (sm["ids"][0], len(sm["ids"]) - 1),
                                              "REKAP_GRUP.txt") if len(os.path.join(t_, c_)) <= 250), "REKAP_GRUP.txt")
                    _grup.write_report(os.path.join(t_, nm_), g, sm, "%s v%s" % (__product__, __version__), when)
                except Exception as e:
                    feedback.reportError("Group summary not written in %s: %s" % (t_, e), fatalError=False)

            for ln_ in sm["lines"]:
                feedback.pushInfo(ln_)
            if targets:
                feedback.pushInfo("Group summary: %s (in every member's INPUT folder%s)" % (
                    name, " and the parent folder" if outdir else ""))
            # Satu HTML gabungan grup (laporan lengkap tiap anggota tertanam + remarks tambahan + unduh Word semua cluster).
            # Mode batch: sudah tercakup REKAP_BATCH_*.html, tidak ditulis lagi. Mode 1 cluster: di folder INPUT cluster yang
            # dijalankan (satu salinan; berkas ini memuat laporan semua anggota sehingga ukurannya besar).
            if not outdir:
                home_ = primary if primary and os.path.isdir(primary) else (targets[0] if targets else None)
                if home_:
                    hp_ = os.path.join(home_, os.path.splitext(name)[0] + ".html")
                    try:
                        _lgrup.from_group(hp_, g, sm, "%s v%s" % (__product__, __version__), when,
                                          ratio=prof.get("ratio", 4), hp_per_spl=o.get("hp_per_spl", 32))
                        feedback.pushInfo("Group HTML (all members, extra remarks, one Word download): %s" % hp_)
                        self._open_path = hp_
                    except Exception as e:
                        feedback.reportError("Group HTML not written: %s" % e, fatalError=False)
            out.extend(sm["lines"])
        # 3.10.0: strand / wilayah induk (funnel sama, BAKP/TSSR identik) di atas grup 1 PIC
        try:
            gsum_ = [(g_, _grup.summarize(g_, hp_per_spl=o.get("hp_per_spl", 32), fdt_cap=prof.get("fdt_cap", 384),
                                          ratio=prof.get("ratio", 4))) for g_ in _grup.groups(results)]
            for st_ in _grup.strands(results):
                ss_ = _grup.summarize_strand(st_, gsum_, hp_per_spl=o.get("hp_per_spl", 32), fdt_cap=prof.get("fdt_cap", 384))
                if ss_["groups"] + ss_["alone"] < 2 and not any(k_ in st_["basis"] for k_ in ("bakp", "tssr")):
                    continue                     # strand = satu grup saja tanpa dokumen bersama: sudah di rekap grup
                name_ = "REKAP_STRAND_%s.txt" % re.sub(r"[^A-Za-z0-9 _-]+", "_", ss_["name"])[:80].strip()
                when_ = _dt.datetime.now().strftime("%d-%m-%Y %H:%M")
                tg_ = [r_.get("inp") for r_ in st_["members"] if r_.get("inp")] + ([outdir] if outdir else [])
                for t_ in tg_:
                    try:
                        _grup.write_strand(os.path.join(t_, name_), ss_, "%s v%s" % (__product__, __version__), when_)
                    except Exception as e:
                        feedback.reportError("Strand summary not written in %s: %s" % (t_, e), fatalError=False)
                for ln_ in ss_["lines"]:
                    feedback.pushInfo(ln_)
                out.append("")
                out.extend(ss_["lines"])
        except Exception as e:
            feedback.reportError("Strand summary not written: %s" % e, fatalError=False)
        return out

    @staticmethod
    def _write_manifest(path, kode, cl_id, hpdb, headers, idx, data, hp_path, hp_csv, roads_path, pole_path, qprof, opt):
        """manifest_input.json (spesifikasi 11): file, tipe, jumlah fitur, CRS, SHA-256, pemetaan kolom, status siap impor
        dan petunjuk setelan desain otomatis. Plugin TIDAK mengendalikan GUI desain otomatis."""
        import hashlib
        import json as _json

        def sha(p):
            if not p or not os.path.exists(p):
                return None
            h_ = hashlib.sha256()
            with open(p, "rb") as fh_:
                for blk in iter(lambda: fh_.read(1 << 20), b""):
                    h_.update(blk)
            return h_.hexdigest()

        def nfeat(p):
            try:
                lyr = QgsVectorLayer(p, "m", "ogr")
                return lyr.featureCount() if lyr.isValid() else None
            except Exception:
                return None
        ilon, ilat, iid = idx
        ids = [str(r[iid]).strip() for r, _p in data] if iid is not None else []
        checks = []

        def chk(code, ok, txt):
            checks.append({"kode": code, "status": "UNVERIFIED" if ok is None else ("PASS" if ok else "ERROR"),
                           "keterangan": txt})
        n_shp = nfeat(hp_path)
        n_csv = None
        if hp_csv and os.path.exists(hp_csv):
            with open(hp_csv, encoding="utf-8-sig") as fh_:
                n_csv = sum(1 for _ in fh_) - 1
        chk("INPUT_HP_COUNT", None if n_shp is None else (n_shp == len(data) and (n_csv is None or n_csv == n_shp)),
            "HP.shp %s fitur, HP.csv %s baris, HPDB valid %d" % (n_shp, n_csv, len(data)))
        chk("INPUT_HP_ID_DUPLICATE", len(ids) == len(set(ids)) if ids else False,
            "ID unik %d dari %d" % (len(set(ids)), len(ids)) if ids else "kolom Homepass_ID_Partner tidak ada")
        badf = [i for i in ids if not re.match(r"^H\d{5,}$", i)]
        chk("INPUT_HP_ID_FORMAT", not badf, "format H00001..: %d tidak sesuai%s" % (len(badf), (" (mis. %s)" % badf[0]) if badf else ""))
        badc = [1 for _r, p in data if not (-11.5 <= p.y() <= 6.5 and 94.5 <= p.x() <= 141.5)]
        chk("INPUT_HP_COORD_INVALID", not badc, "koordinat di luar wilayah Indonesia: %d" % len(badc))
        chk("INPUT_SCHEMA_INVALID", ilon is not None and ilat is not None,
            "kolom Homepass_Longitude/Latitude %s" % ("ditemukan" if ilon is not None and ilat is not None else "TIDAK ADA"))
        n_road = nfeat(roads_path)
        chk("INPUT_ROADS_EMPTY", None if n_road is None else bool(n_road), "ROADS.shp %s ruas" % n_road)
        files = []
        for lab, p, typ in (("HP", hp_path, "ESRI Shapefile"), ("HP_CSV", hp_csv, "CSV (Comma Delimited)"),
                            ("ROADS", roads_path, "ESRI Shapefile"), ("POLE", pole_path, "KMZ (cutting points)")):
            if p and os.path.exists(p):
                files.append({"peran": lab, "file": os.path.basename(p), "tipe": typ, "crs": "EPSG:4326 (WGS 84)",
                              "fitur": nfeat(p) if typ == "ESRI Shapefile" else (n_csv if lab == "HP_CSV" else None),
                              "sha256": sha(p), "ukuran_byte": os.path.getsize(p)})
        sts = {c["status"] for c in checks}
        ready = "SIAP" if sts == {"PASS"} else ("PERLU PERBAIKAN" if "ERROR" in sts else "BELUM TERVERIFIKASI")
        out = {"produk": "%s v%s" % (__product__, __version__), "dibuat": _dt.datetime.now().isoformat(timespec="seconds"),
               "kode": kode, "cluster_id": cl_id, "hpdb": os.path.basename(hpdb or ""),
               "profil_qc": qprof.get("profile_id"), "versi_aturan": qprof.get("rule_version"),
               "pemetaan_kolom": {"Homepass_Longitude": headers[ilon] if ilon is not None else None,
                                  "Homepass_Latitude": headers[ilat] if ilat is not None else None,
                                  "Homepass_ID_Partner": headers[iid] if iid is not None else None},
               "parameter_pemrosesan": {"snap_m": opt.get("snap_m"), "snap_behavior": "prefer aligning nodes, don't insert new vertices",
                                        "explode_lines": True, "span_max_m": opt.get("span_max"), "hp_pole_max_m": opt.get("hp_max")},
               "file": files, "pemeriksaan": checks, "status_siap_impor": ready,
               "petunjuk_autodesign": ["Import Homepass dari HP.shp (atau HP.csv: X=Homepass_Longitude, Y=Homepass_Latitude, EPSG:4326)",
                                   "Import Roads dari ROADS.shp",
                                   "Split line by points memakai POLE.kmz (context layer) lalu split into equal parts maks 50 m",
                                   "Seranta tidak mengoperasikan GUI desain otomatis; langkah di atas dilakukan desainer"]}
        with open(path, "w", encoding="utf-8") as fh_:
            _json.dump(out, fh_, ensure_ascii=False, indent=1)
        return path, out["status_siap_impor"], ["%s %s: %s" % (c["status"], c["kode"], c["keterangan"]) for c in checks]

    def _write_qc(self, qc, inp, outp, kode, context, feedback):
        """Tulis temuan QC:
        - QC/<kategori>.shp  satu file per jenis temuan (titik, atau GARIS mengikuti jalur untuk rentang tiang),
          masing-masing dengan gaya .qml (merah = perlu dicek, kuning = info) -> analisa per kategori.
        - <KODE>_QC_TEMUAN.shp gabungan semua temuan (titik) dan <KODE>_QC_TEMUAN.kmz untuk aplikasi peta KMZ.
        Mengembalikan (path gabungan atau None, [(path kategori, nama tampilan, jumlah)])."""
        qdir = os.path.join(inp, "QC")
        qc_map = outp("QC_TEMUAN.shp")
        qbase = os.path.splitext(qc_map)[0]
        # status review (Navigator) dari run sebelumnya dipertahankan: kunci = kode + lokasi (~1 m)
        old_rev = {}
        if os.path.exists(qc_map):
            # dibaca langsung dari .dbf (bukan lewat layer OGR): kumpulan koneksi OGR QGIS bisa menahan file sehingga
            # QC_TEMUAN lama tidak bisa dihapus/ditulis ulang saat alat dijalankan dua kali dalam satu sesi
            try:
                for f in read_dbf(os.path.splitext(qc_map)[0] + ".dbf"):
                    rv = f.get("review")
                    if rv and str(rv) not in ("OPEN", "NULL"):
                        old_rev["%s|%.5f,%.5f" % (f.get("kode"), float(f.get("lon") or 0), float(f.get("lat") or 0))] = (
                            str(rv), str(f.get("catatan") or ""))
            except Exception:
                old_rev = {}
        for old_ in [outp("QC_TEMUAN.kmz"), outp("QC_TEMUAN_PETA.gpkg")] + [
                qbase + e for e in (".shp", ".shx", ".dbf", ".prj", ".cpg", ".qml", ".qpj")]:
            if os.path.exists(old_):
                try:
                    os.remove(old_)       # jangan tinggalkan temuan lama bila sekarang bersih
                except OSError as _e:
                    _log.note(_e)
        if os.path.isdir(qdir):
            for fn in os.listdir(qdir):
                try:
                    os.remove(os.path.join(qdir, fn))
                except OSError as _e:
                    _log.note(_e)
        if not qc:
            return None, []
        items, order = qc_order(qc)
        FIELDS = ("&field=no:integer&field=status:string(10)&field=severity:string(10)&field=standar:string(4)"
                  "&field=jenis:string(80)&field=keterangan:string(254)&field=nilai:double(12,2)&field=batas:double(12,2)"
                  "&field=dasar:string(160)&field=dasar_src:string(20)&field=kode:string(60)&field=finding_id:string(24)"
                  "&field=profil:string(20)&field=versi:string(14)&field=review:string(20)&field=catatan:string(200)"
                  "&field=lon:double(12,7)&field=lat:double(12,7)")
        pid = (getattr(self, "_qprof", None) or {}).get("profile_id", "APD_1X4")
        n_rev = [0]

        def feat(lyr, n_, it, as_line):
            p, kind, ket, pts, val, lim = it
            no, lab = qc_label(kind)
            f = QgsFeature(lyr.fields())
            rv = old_rev.get("%s|%.5f,%.5f" % (kind, round(p.x(), 7), round(p.y(), 7)))
            if rv and not as_line:
                n_rev[0] += 1
            f.setAttributes([n_, qc_status(kind), qc_severity(kind), str(no) if no else "", lab,
                             _short_b(ket, 254), float(val) if val is not None else None,
                             float(lim) if lim is not None else None, _short(qc_source(kind), 160), qc_dasar(kind), kind,
                             "F-%04d" % n_, pid, _qc.RULE_VERSION,
                             rv[0] if rv else "OPEN", rv[1][:200] if rv else "",
                             round(p.x(), 7), round(p.y(), 7)])
            f.setGeometry(QgsGeometry.fromPolylineXY(list(pts)) if as_line else QgsGeometry.fromPointXY(p))
            return f

        def save(lyr, path, name):
            self._write(lyr, path, "ESRI Shapefile", context)
            try:      # gaya ikut file: dibuka manual di QGIS pun langsung berwarna & berlabel
                # 3.15.3: gaya diambil dari layer memori yang baru ditulis (kolom & geometri sama), tanpa membuka ulang
                # tiap shapefile lewat OGR (dulu +-40 ms per kategori temuan, +-0,5 detik per cluster).
                if style_qc_layer(lyr):
                    lyr.saveNamedStyle(os.path.splitext(path)[0] + ".qml")
            except Exception as _e:
                _log.note(_e)
        # gabungan (titik)
        allq = QgsVectorLayer("Point?crs=EPSG:4326" + FIELDS, "QC_TEMUAN", "memory")
        allq.dataProvider().addFeatures([feat(allq, n_, items[i_], False) for n_, i_ in enumerate(order, 1)])
        try:
            write_qc_kmz(outp("QC_TEMUAN.kmz"), "QC TEMUAN %s" % kode, qc)
        except Exception as e:
            feedback.reportError("QC_TEMUAN.kmz cannot be written: %s" % e, fatalError=False)
        try:
            save(allq, qc_map, "QC_TEMUAN")
        except Exception as e:
            feedback.reportError("QC_TEMUAN.shp not written: %s" % e, fatalError=False)
            qc_map = None
        # per kategori
        cats = {}
        for n_, i_ in enumerate(order, 1):
            cats.setdefault(qc_slug(items[i_][1]), []).append((n_, items[i_]))
        os.makedirs(qdir, exist_ok=True)
        out = []
        for slug, lst in cats.items():
            as_line = all(it[3] for _n, it in lst)
            lyr = QgsVectorLayer(("LineString" if as_line else "Point") + "?crs=EPSG:4326" + FIELDS, slug, "memory")
            lyr.dataProvider().addFeatures([feat(lyr, n_, it, as_line) for n_, it in lst])
            path = os.path.join(qdir, slug + ".shp")
            no, lab = qc_label(lst[0][1][1])
            sev_ = qc_severity(lst[0][1][1])
            info_ = sev_ in ("INFO", "UNVERIFIED")
            pre_ = {"WARNING": "W", "UNVERIFIED": "Unverified"}.get(sev_, "")
            name = "%s%s (%d)" % (("Info %d: " % no if info_ else "%s%d " % (pre_ or "S", no)) if no
                                  else ("Info: " if info_ else ("Warning: " if pre_ == "W" else "")), lab, len(lst))
            try:
                save(lyr, path, name)
                out.append((path, name, len(lst)))
            except Exception as e:
                feedback.reportError("QC/%s.shp not written: %s" % (slug, e), fatalError=False)
        feedback.pushInfo("QC findings: %d points/lines in %d categories -> %s (one shapefile per category), QC_TEMUAN.shp, "
                          "QC_TEMUAN.kmz%s" % (len(qc), len(out), qdir,
                                               "; %d review statuses kept from the previous run" % n_rev[0] if n_rev[0] else ""))
        return qc_map, out

    def _write_funnel(self, polys, fun_path, context, feedback, rep):
        """Tulis poligon Funnel di sekitar cluster sebagai layer tampilan. Tahan banting: tiap poligon diperbaiki
        sendiri (makeValid, ambil bagian poligon saja dari GeometryCollection), poligon yang tetap rusak dilewati
        satu per satu, dan bila GeoPackage gagal ditulis (versi GDAL/izin folder) dicoba Shapefile.
        Mengembalikan (daftar_poligon_tertulis, path) atau ([], path) bila gagal total."""
        fl = QgsVectorLayer("MultiPolygon?crs=EPSG:4326&field=Name:string(120)&field=grup:string(40)"
                            "&field=status:string(80)&field=hp_plan:string(20)&field=sumber:string(80)",
                            "FUNNEL_SEKITAR", "memory")
        ff, kept, bad = [], [], 0
        for f in polys:
            try:
                g = _funnel_geom(f["poly"])
            except Exception:
                g = None
            if g is None:
                bad += 1
                continue
            ft = QgsFeature(fl.fields())
            ft.setAttributes([str(f["name"])[:120], str(f["grp"])[:40], str(f["status"] or "")[:80],
                              str(f["plan"] or "")[:20], str(f.get("src") or "")[:80]])
            ft.setGeometry(g)
            ff.append(ft)
            kept.append(f)
        if not ff:
            rep.append("  Layer FUNNEL_SEKITAR         : tidak dibuat (%d poligon rusak)" % bad)
            return [], fun_path
        fl.dataProvider().addFeatures(ff)
        errs = []
        for path, drv in ((fun_path, "GPKG"), (os.path.splitext(fun_path)[0] + ".shp", "ESRI Shapefile")):
            try:
                base = os.path.splitext(path)[0]
                for ext in ((".gpkg", ".gpkg-wal", ".gpkg-shm") if drv == "GPKG"
                            else (".shp", ".shx", ".dbf", ".prj", ".cpg", ".qpj")):
                    if os.path.exists(base + ext):
                        os.remove(base + ext)
                self._write(fl, path, drv, context)
                if not os.path.exists(path):
                    raise IOError("file was not created")
                rep.append("  Layer FUNNEL_SEKITAR         : %d poligon -> %s%s" % (
                    len(ff), os.path.basename(path), ", %d poligon rusak dilewati" % bad if bad else ""))
                return kept, path
            except Exception as e:
                errs.append("%s: %s" % (drv, str(e)[:200]))
        # Layer ini hanya tampilan; kegagalannya tidak boleh menghentikan Run.
        feedback.reportError("Layer FUNNEL_SEKITAR cannot be written (the boundary check still ran): %s"
                             % " | ".join(errs), fatalError=False)
        rep.append("  ! Layer FUNNEL_SEKITAR gagal ditulis: %s" % " | ".join(errs))
        return [], fun_path

    def _write_kmz_view(self, kmz_path, gpkg_path, context):
        """3.15.16: isi KMZ cluster (titik, garis, poligon dengan nama & folder asalnya) sebagai layer tampilan di QGIS,
        agar KMZ tidak perlu dibuka terpisah. Hanya tampilan: tidak dipakai perhitungan apa pun.
        Mengembalikan [(uri_layer, nama_layer)]."""
        feats = kml_features(kmz_path)
        hp_rx = re.compile(r"\b(HP|HOME ?PASS\w*)\b", re.I)
        defs = (("point", "Point", "KMZ_TITIK"), ("line", "LineString", "KMZ_GARIS"), ("polygon", "Polygon", "KMZ_POLIGON"))
        lyrs = []
        for kind, gtype, lname in defs:
            lyr = QgsVectorLayer("%s?crs=EPSG:4326&field=Name:string(120)&field=folder:string(200)&field=jenis:string(20)"
                                 % gtype, lname, "memory")
            ff = []
            for folders, pname, k, geo in feats:
                if k != kind:
                    continue
                cls = classify(folders)
                if kind == "point":
                    jn = "tiang" if cls == "pole" else ("homepass" if any(hp_rx.search(f or "") for f in folders) else "lain")
                    g = QgsGeometry.fromPointXY(QgsPointXY(geo[0], geo[1]))
                elif kind == "line":
                    jn = "jalur" if cls == "route" else "lain"
                    g = QgsGeometry.fromPolylineXY([QgsPointXY(p[0], p[1]) for p in geo])
                else:
                    jn = "boundary"
                    outer, holes = geo
                    g = QgsGeometry.fromPolygonXY([[QgsPointXY(p[0], p[1]) for p in outer]]
                                                  + [[QgsPointXY(p[0], p[1]) for p in h] for h in holes])
                if g is None or g.isEmpty():
                    continue
                ft = QgsFeature(lyr.fields())
                ft.setAttributes([str(pname)[:120], " / ".join(f for f in folders if f)[:200], jn])
                ft.setGeometry(g)
                ff.append(ft)
            if ff:
                lyr.dataProvider().addFeatures(ff)
                lyrs.append(lyr)
        if not lyrs:
            return []
        for ext in (".gpkg", ".gpkg-wal", ".gpkg-shm"):
            if os.path.exists(os.path.splitext(gpkg_path)[0] + ext):
                os.remove(os.path.splitext(gpkg_path)[0] + ext)
        out = []
        for i, lyr in enumerate(lyrs):
            opts = QgsVectorFileWriter.SaveVectorOptions()
            opts.driverName = "GPKG"
            opts.layerName = lyr.name()
            opts.fileEncoding = "UTF-8"
            if i:
                opts.actionOnExistingFile = OVERWRITE_LAYER
            err = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, gpkg_path, context.transformContext(), opts)
            if err[0] != WRITER_OK:
                raise QgsProcessingException(err[1])
            out.append(("%s|layername=%s" % (gpkg_path, lyr.name()), lyr.name()))
        return out

    def _run_cluster(self, outdir, opt, context, feedback):
        o = opt
        hpdb, cluster_kmz = o["hpdb"], o["cluster_kmz"]
        pole_path, road_path = o["pole_path"], o["road_path"]
        separate = bool(pole_path and road_path)
        # Mode QC KMZ saja: folder tanpa HPDB sama sekali (tidak ada kandidat HPDB, tidak dipilih di Advanced).
        # Titik HP diambil dari folder HP di KMZ; cek yang memakai HPDB dilewati.
        kmz_only = not hpdb and not hpdb_candidates(outdir)
        if not hpdb and not kmz_only:
            hpdb = find_hpdb(outdir)
        if separate:
            cluster_kmz = ""
        elif not cluster_kmz:
            cluster_kmz = (_choose(outdir, kmz_candidates(outdir), "KMZ", "KMZ cluster") if kmz_only
                           else find_kmz(outdir, hpdb))
        if kmz_only:
            hpdb = ""
            if not cluster_kmz:
                raise QgsProcessingException(
                    "No homepass spreadsheet (HPDB) in %s and no cluster KMZ with an HP folder: KMZ-only QC needs the "
                    "cluster KMZ (separate pole/route files have no HP points)." % outdir)
            getattr(feedback, "pushWarning", feedback.pushInfo)(
                "WARNING - KMZ-ONLY QC (no HPDB in %s): HP points are taken from the HP folder of the KMZ. HPDB checks "
                "are skipped; HP.csv and manifest_input.json are NOT made (not an auto-design input)." % outdir)
        feedback.pushInfo("Homepass sheet: %s" % (hpdb or "NONE - KMZ-only QC"))
        feedback.pushInfo("Cluster KMZ   : %s" % (cluster_kmz or (pole_path + " + " + road_path)))
        snap_m, span_max, hp_max = o["snap_m"], o["span_max"], o["hp_max"]
        refill, workdir, funnel_dir = o["refill"], o["workdir"], o["funnel_dir"]
        colo_max, hp_per_spl, max_spl, colo_log = o["colo_max"], o["hp_per_spl"], o["max_spl"], o["colo_log"]
        exist_span, hp_tol, fun_tol = o["exist_span"], o["hp_tol"], o.get("fun_tol", FUN_ON_LINE_M)
        # profil standar QC (profiles/*.json): angka berbasis regulasi/standar/riset + status pengesahan
        qprof = o.get("qc_profile") or _qc.get_profile("APD_1X4")[0]

        def qcp(key, default=None):
            return _qc.pv(qprof, key, default)
        self._qprof = qprof
        if float(qcp("span_max_m", span_max)) < span_max:
            feedback.pushInfo("Profile %s: span limit %.0f m used (stricter than the %.0f m setting)"
                              % (qprof["profile_id"], qcp("span_max_m"), span_max))
            span_max = float(qcp("span_max_m"))
        sag_ratio = float(qcp("sag_pct", 2.0)) / 100.0
        clear_road = float(qcp("clear_road_m", CLEAR_ROAD))
        clear_fail = min(clear_road, float(qcp("clear_road_fail_m", 4.7)))
        embed_frac = float(qcp("pole_embed_frac", 1.0 / 6.0))
        span_reg = float(qcp("span_reg_m", SPAN_REG))

        # Penamaan: per wilayah (default) -> INPUT_<KODE>/<KODE>_HP.shp ; SOP -> INPUT/HP.shp
        kode = kode_wilayah(outdir, hpdb)
        # Windows: path penuh maksimal 260 karakter -> pendekkan kode bila folder cluster sudah panjang
        base_len = len(os.path.abspath(outdir)) + len("\\INPUT_\\_FUNNEL_SEKITAR.gpkg") + 10
        short_dir = False
        if base_len + 2 * len(kode) > 240:
            short_dir = True                     # folder cluster sudah unik -> cukup "INPUT", kode hanya di nama file
            room = max(14, 240 - base_len)
            if len(kode) > room:
                kode = _short_code(kode, room)
            feedback.pushInfo("Long folder path (Windows 260-character limit): output written to INPUT\\%s_*" % kode)
        if o["naming"] == 0:
            inp = os.path.join(outdir, "INPUT" if short_dir else "INPUT_" + kode)
            pre = kode + "_"
        else:
            inp = os.path.join(outdir, "INPUT")
            pre = ""

        def outp(name):
            return os.path.join(inp, pre + name)
        os.makedirs(inp, exist_ok=True)
        feedback.pushInfo("Area code    : %s -> %s" % (kode, inp))
        da = QgsDistanceArea()
        da.setSourceCrs(WGS84, context.transformContext())
        da.setEllipsoid("WGS84")
        rep, qc = [], []   # laporan teks, titik temuan (point, jenis, ket)
        cl_id0 = cluster_id_of(hpdb, outdir, cluster_kmz)   # ID cluster: nama HPDB, folder cluster, atau KMZ
        kmz_sub = {}       # ID cluster lain yang tersisip sebagai sub-folder di KMZ cluster ini
        ignored = {}       # temuan yang sengaja diabaikan sesuai aturan (untuk laporan)

        # ===== 1. HPDB -> HP.shp =====
        feedback.setProgressText("1/3 Reading the homepass spreadsheet")
        if kmz_only:
            rows, h = self._kmz_hp_table(cluster_kmz, feedback)
        else:
            rows, h = self._read_table(hpdb, feedback)
        headers = []
        for i, c in enumerate(rows[h]):
            c = c or "KOLOM_%d" % (i + 1)
            while c in headers:
                c += "_"
            headers.append(c)
        while headers and headers[-1].startswith("KOLOM_"):
            headers.pop()
        ilat = self._pick(headers, ["Homepass_Latitude"], "LATITUDE")
        ilon = self._pick(headers, ["Homepass_Longitude"], "LONGITUDE")
        iid = self._pick(headers, ["Homepass_ID_Partner"], "IDPARTNER")

        data, skipped = [], 0
        meta = []          # per HP: (nomor baris spreadsheet, ID asli sebelum diisi ulang)
        korsaja_ = []      # 3.15.23: baris yang hanya berisi koordinat (sisa tempelan kolom lat/long di bawah tabel)
        for j, r in enumerate(rows[h + 1:], start=h + 2):
            r = (r + [""] * len(headers))[:len(headers)]
            if not any(r):
                continue
            # 3.15.23 (JAYAMEKAR RW 02, 4 Des 2026): kolom koordinat ditempel ganda dan berlanjut ke baris 145-282 tanpa
            # data HP lain. Baris seperti itu bukan HP (dulu terhitung: 'HPDB 277 baris valid') -> dilaporkan di luar tabel.
            if not kmz_only and ilat is not None and ilon is not None and not any(
                    str(c_ or "").strip() not in ("", "-") for k_, c_ in enumerate(r) if k_ not in (ilat, ilon)):
                if str(r[ilat] or "").strip() or str(r[ilon] or "").strip():
                    korsaja_.append((j, str(r[ilat] or "").strip(), str(r[ilon] or "").strip()))
                continue
            lat, lon = self._num(r[ilat]), self._num(r[ilon])
            if lat is None or lon is None:
                skipped += 1
                continue
            if -11.5 <= lon <= 6.5 and 94 <= lat <= 141.5:   # lat/long tertukar
                lat, lon = lon, lat
                r[ilat], r[ilon] = str(lat), str(lon)
                qc.append((QgsPointXY(lon, lat), "LAT_LONG_TERTUKAR", "Kolom lat/long tertukar, sudah dibalik"))
            if not (-11.5 <= lat <= 6.5 and 94 <= lon <= 141.5):
                skipped += 1
                rep.append("  ! Koordinat di luar Indonesia dilewati: %s, %s" % (lat, lon))
                continue
            data.append((r, QgsPointXY(lon, lat)))
            meta.append((j, (r[iid] if iid is not None else "").strip()))
        if not data:
            raise QgsProcessingException("No homepass rows with valid coordinates." if not kmz_only else
                                         "KMZ-only QC: no HP points with valid coordinates in the HP folder of the KMZ.")
        if kmz_only:
            # nomor = urutan titik HP di KMZ (bukan baris HPDB)
            meta = [(k_ + 1, m_[1]) for k_, m_ in enumerate(meta)]

        if iid is not None and refill and not kmz_only:
            for n, (r, _) in enumerate(data, 1):
                r[iid] = "H%05d" % n
        elif iid is None:
            rep.append("  ! Kolom Homepass_ID_Partner tidak ditemukan; ID tidak diisi.")

        fields = QgsFields()
        for name in headers:
            fields.append(QgsField(name, FIELD_STRING, len=254))
        hp = QgsVectorLayer("Point?crs=EPSG:4326", "HP", "memory")
        hp.dataProvider().addAttributes(fields.toList())
        hp.updateFields()
        feats = []
        for r, p in data:
            f = QgsFeature(hp.fields())
            f.setAttributes(r)
            f.setGeometry(QgsGeometry.fromPointXY(p))
            feats.append(f)
        hp.dataProvider().addFeatures(feats)
        # ---- 3.15.23 (arahan pengguna 4 Des 2026, HPDB DUSUN DARUSSALAM): catatan kerja di kolom tanpa judul di samping
        # tabel HPDB ('ok' / 'Nooook', label rumah) = REJECT. Selalu aktif (tidak bergantung TEMPLATE_STD). ----
        if not kmz_only:
            try:
                luar_ = _tpl.isi_tanpa_judul(rows[h], rows[h + 1:], h + 2)
            except Exception as e:
                _log.note(e)
                luar_ = []
            if luar_ or korsaja_:
                lpt_ = QgsPointXY(sum(p_.x() for _r, p_ in data) / len(data), sum(p_.y() for _r, p_ in data) / len(data))
                bag_ = []
                nsel_ = sum(len(c_) for _l, c_ in luar_)
                if luar_:
                    bag_.append("%d sel berisi di kolom tanpa judul %s: %s%s" % (
                        nsel_, ", ".join(l_ for l_, _c in luar_), "; ".join(
                            "kolom %s %d sel (baris %s; isi %s)" % (
                                l_, len(c_), _tambah.rows_compact([b_[0] for b_ in c_], 4),
                                ", ".join("'%s'" % s_ for s_ in list(dict.fromkeys(b_[1][:30] for b_ in c_))[:3]))
                            for l_, c_ in luar_[:4]), " dst" if len(luar_) > 4 else ""))
                if korsaja_:
                    bag_.append("%d baris hanya berisi koordinat tanpa data HP (baris %s, mis. %s): sisa tempelan kolom "
                                "%s/%s, tidak dihitung sebagai HP" % (
                                    len(korsaja_), _tambah.rows_compact([k_[0] for k_ in korsaja_], 4),
                                    "; ".join("%s, %s" % (a_, b_) for _j, a_, b_ in korsaja_[:2]),
                                    headers[ilat], headers[ilon]))
                rep.append("")
                rep.append("  ! Isian di luar tabel HPDB: %s" % " | ".join(bag_))
                qc.append((lpt_, "HPDB_ISI_DI_LUAR_TABEL",
                           "%d sel berisi di luar tabel HPDB (kolom tanpa judul %s): %s. Hapus catatan/coretan kerja; "
                           "HPDB hanya boleh berisi tabel template" % (
                               nsel_ + 2 * len(korsaja_), ", ".join(l_ for l_, _c in luar_) or
                               "-; baris koordinat saja di bawah tabel", " | ".join(bag_)),
                           None, nsel_ + 2 * len(korsaja_), 0))
        # ---- 3.15.18: template HPDB HP MANAGEMENT & folder POLE KMZ (arahan pengguna 2 Des 2026, keputusan reject) ----
        tpl_on_ = bool(o.get("template_std", True))
        if tpl_on_:
            cpt_ = QgsPointXY(sum(p_.x() for _r, p_ in data) / len(data), sum(p_.y() for _r, p_ in data) / len(data))
            rep.append("")
            rep.append("STANDAR TEMPLATE HPDB (HP MANAGEMENT) & FOLDER POLE KMZ")
            if not kmz_only:
                try:
                    hdiff_, hext_ = _tpl.check_header(rows[h])
                    if hdiff_:
                        txt_ = "; ".join("kolom %s tertulis '%s', seharusnya '%s'" % (l_, g_ or "(kosong)", w_)
                                         for l_, g_, w_ in hdiff_[:6])
                        rep.append("  ! Header HPDB beda template di %d kolom: %s%s" % (
                            len(hdiff_), txt_, " dst" if len(hdiff_) > 6 else ""))
                        qc.append((cpt_, "HPDB_HEADER_TIDAK_SESUAI",
                                   "Header HPDB tidak sama persis dengan template HP MANAGEMENT di %d kolom: %s%s" % (
                                       len(hdiff_), txt_, " dst" if len(hdiff_) > 6 else ""), None, len(hdiff_), 0))
                    else:
                        rep.append("  Header HPDB kolom A-BK: sama persis dengan template (isi AK-BK bebas)")
                    # 3.15.28 (arahan atasan pengguna 7 Des 2026): nama sheet wajib HP MANAGEMENT / HPDB, selain itu reject
                    shn_ = getattr(self, "_hp_sheet", None)
                    if shn_ is not None and getattr(self, "_hp_ext", "") in (".xlsx", ".xlsm", ".xls"):
                        if _tpl.sheet_ok(shn_):
                            rep.append("  Nama sheet HPDB '%s': sesuai template" % shn_)
                        else:
                            rep.append("  ! Nama sheet HPDB '%s' (template: 'HP MANAGEMENT / HPDB')" % shn_)
                            qc.append((cpt_, "HPDB_SHEET_TIDAK_SESUAI",
                                       "Nama sheet HPDB '%s' (template: 'HP MANAGEMENT / HPDB')" % shn_, None, 1, 0))
                    if hext_:
                        rep.append("  ! Kolom tambahan setelah BK: %s" % ", ".join("%s %s" % e_ for e_ in hext_[:6]))
                        qc.append((cpt_, "WARN_HPDB_KOLOM_TAMBAHAN",
                                   "%d kolom tambahan setelah DWELLING_TYPE (%s): tidak ada di template HP MANAGEMENT" % (
                                       len(hext_), ", ".join(n_ for _l, n_ in hext_[:4])), None, len(hext_), 0))
                    for l_, n_, ru_, bad_ in _tpl.check_rows(rows[h], rows[h + 1:], h + 2):
                        rr_ = _tambah.rows_compact([b_[0] for b_ in bad_], 8)
                        isi_ = sorted({b_[1] or "(kosong)" for b_ in bad_}, key=lambda s_: s_)[:3]
                        rep.append("  ! Kolom %s %s %s: %d baris salah (baris %s; tertulis %s)" % (
                            l_, n_, _tpl.rule_text(ru_), len(bad_), rr_, ", ".join("'%s'" % s_ for s_ in isi_)))
                        qc.append((cpt_, "HPDB_ISIAN_WAJIB_SALAH",
                                   "Kolom %s %s %s: %d baris salah (baris %s; tertulis %s)" % (
                                       l_, n_, _tpl.rule_text(ru_), len(bad_), rr_,
                                       ", ".join("'%s'" % s_ for s_ in isi_)), None, len(bad_), 0))
                except Exception as e:
                    _log.note(e)
                    rep.append("  ! Cek template HPDB gagal: %s" % str(e)[:120])
            if cluster_kmz:
                try:
                    has_pole_, pis_ = _tpl.check_pole_folders(kml_root(cluster_kmz))
                    if not has_pole_:
                        rep.append("  ! KMZ tidak punya folder POLE")
                        qc.append((cpt_, "KMZ_FOLDER_POLE_TIDAK_SESUAI",
                                   "KMZ tidak punya folder POLE (harus POLE > NP 6M / NP 7M / NP 9M / EP)", None, 1, 0))
                    for t_, ps_ in pis_:
                        pt_ = (QgsPointXY(sum(x_ for x_, _y in ps_) / len(ps_), sum(y_ for _x, y_ in ps_) / len(ps_))
                               if ps_ else cpt_)
                        rep.append("  ! Folder POLE: %s (%d titik) - nama subfolder harus NP 6M / NP 7M / NP 9M / EP" % (
                            t_, len(ps_)))
                        qc.append((pt_, "KMZ_FOLDER_POLE_TIDAK_SESUAI",
                                   "Folder POLE KMZ: %s (%d titik); subfolder harus NP 6M / NP 7M / NP 9M / EP" % (
                                       t_, len(ps_)), None, len(ps_), 0))
                    if has_pole_ and not pis_:
                        rep.append("  Folder POLE KMZ: subfolder sesuai standar")
                except Exception as e:
                    _log.note(e)
                    rep.append("  ! Cek folder POLE KMZ gagal: %s" % str(e)[:120])
        # ---- HP duplikat: koordinat sama (<= 0,5 m), ID operator sama, atau alamat lengkap sama ----
        def _col(*names):
            return self._pick(headers, list(names), "\x00")
        i_opid = self._pick_rx(headers, r"^HOMEPASSID(?!PARTNER)[A-Z]+$", skip=(iid,))   # ID homepass operator
        i_adr = [_col("HOMEPASS_ADDRESS"), _col("HOMEPASS_HOUSE_NUMBER", "HOMEPASS_ADDRESS_NUMBER"), _col("HOMEPASS_ADDRESS_BLOCK"),
                 _col("NEIGHBORHOOD_NO_RT"), _col("HAMLET_NO_RW"), _col("HOMEPASS_UNIT_NUMBER")]

        def _hpname(k):
            # mode KMZ saja: 'baris n' = urutan titik HP di KMZ, ditulis ulang menjadi 'titik n' setelah remarks dibuat
            return "baris %d (%s)" % (meta[k][0], data[k][0][iid] if iid is not None else "HP %d" % (k + 1))

        def _addr(r):
            # hanya alamat setingkat rumah: wajib ada nomor rumah (HOMEPASS_HOUSE_NUMBER)
            hn = i_adr[1]
            if hn is None or hn >= len(r) or r[hn].strip() in ("", "-", "0"):
                return ""
            v = [r[i].strip() for i in i_adr if i is not None and i < len(r)]
            v = [x for x in v if x and x != "-"]
            return " ".join(v).upper() if len(v) >= 2 else ""
        dup_groups = []          # (jenis, [indeks HP])
        adr_generic = []         # (alamat, jumlah HP) alamat dipakai > 3 HP
        grid = {}
        for k, (r, p) in enumerate(data):
            grid.setdefault((round(p.x() / 5e-6), round(p.y() / 5e-6)), []).append(k)
        used_k = set()
        for k, (r, p) in enumerate(data):
            if k in used_k:
                continue
            gx, gy = round(p.x() / 5e-6), round(p.y() / 5e-6)
            grp = [k]
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for k2 in grid.get((gx + dx, gy + dy), []):
                        if k2 != k and k2 not in used_k and k2 not in grp and da.measureLine(p, data[k2][1]) <= 0.5:
                            grp.append(k2)
            if len(grp) > 1:
                used_k.update(grp)
                dup_groups.append(("koordinat sama", sorted(grp)))
        # kemungkinan duplikat: 0,5-3 m (akurasi GPS ponsel 3-5 m), nomor rumah sama atau tidak diisi -> info
        near_dup = []
        hn_i = i_adr[1]

        def _hn(r):
            return r[hn_i].strip().upper() if hn_i is not None and hn_i < len(r) else ""
        # label titik untuk cek label survei sama (di dalam cluster & lintas cluster): kolom nomor rumah HPDB, atau pada
        # mode KMZ saja nama titik KMZ ('? -37'). Dulu mode KMZ saja tidak punya kolom ini sehingga label ganda
        # (Tomohon 2026: '? -37' Lingk. 3 berjarak 48,7 m, '? -6' Lingk. 5 berjarak 40,6 m) tidak pernah dicek.
        lbl_i = hn_i if hn_i is not None else (headers.index("NAMA_TITIK_KMZ") if kmz_only and "NAMA_TITIK_KMZ" in headers
                                               else None)

        def _lbl(r):
            return r[lbl_i].strip() if lbl_i is not None and lbl_i < len(r) else ""
        dup_near = float(qcp("dup_near_m", 5.0))
        cell = _geo.cell_deg(dup_near, [p.y() for _r, p in data])
        grid3 = {}
        for k, (r, p) in enumerate(data):
            grid3.setdefault(_geo.cell_of(p.x(), p.y(), cell), []).append(k)
        for k, (r, p) in enumerate(data):
            if k in used_k:
                continue
            cx_, cy_ = _geo.cell_of(p.x(), p.y(), cell)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for k2 in grid3.get((cx_ + dx, cy_ + dy), []):
                        if k2 <= k or k2 in used_k:
                            continue
                        d = da.measureLine(p, data[k2][1])
                        if 0.5 < d <= dup_near:
                            h1, h2 = _hn(r), _hn(data[k2][0])
                            if not h1 or not h2 or h1 == h2:
                                near_dup.append((k, k2, d))
        # label survei sama di dalam cluster ini (pola temuan tim QC): '?327' atau nama usaha muncul dua kali dengan
        # koordinat bergeser = satu rumah dicatat dua kali. Nomor rumah biasa hanya <= 15 m (<= 30 m di jalan yang sama).
        lbl_pairs = _lintas.same_label_pairs(
            [{"x": p_.x(), "y": p_.y(), "hn": _lbl(r_).upper(),
              "adr": _lintas.norm_street(r_[i_adr[0]] if i_adr[0] is not None and i_adr[0] < len(r_) else ""),
              "blk": _lintas.norm_block(r_[i_adr[2]] if i_adr[2] is not None and i_adr[2] < len(r_) else "")}
             for r_, p_ in data],
            label_m=float(qcp("cross_label_match_m", 25.0)), name_m=float(qcp("cross_name_match_m", 15.0)),
            street_m=float(qcp("same_street_match_m", 30.0)), label_warn_m=float(qcp("label_review_m", 50.0)),
            gen_m=float(qcp("generic_label_match_m", 5.0)))
        lbl_pairs = [t for t in lbl_pairs if not (t[0] in used_k and t[1] in used_k)]
        lbl_set = {(min(t[0], t[1]), max(t[0], t[1])) for t in lbl_pairs}
        near_dup = [t for t in near_dup if (min(t[0], t[1]), max(t[0], t[1])) not in lbl_set]
        for i_, j_, d_, n_, sure_ in lbl_pairs[:300]:
            gen_ = _lintas.label_kind(n_) == "gen"
            if sure_ and gen_:
                qc.append((data[j_][1], "WARN_HP_DUPLIKAT_LABEL",   # 3.15.53: arahan tim, bukan reject
                           "%s dan %s memakai label umum yang sama '%s' dan hanya berjarak %.1f m: unit yang sama tercatat dua "
                           "kali. Hapus salah satu, atau perbaiki label bila memang unit berbeda"
                           % (_hpname(i_), _hpname(j_), _lbl(data[i_][0]).upper(), d_), [data[i_][1], data[j_][1]], round(d_, 1),
                           float(qcp("generic_label_match_m", 5.0))))
            elif gen_:
                qc.append((data[j_][1], "WARN_HP_LABEL_SAMA",
                           "%s dan %s memakai label umum yang sama '%s' dan berjarak %.1f m: nomor unit seperti ini bisa dipakai "
                           "ulang di deret lain. Cek citra; bila bangunan yang sama hapus salah satu, bila berbeda beri label unik"
                           % (_hpname(i_), _hpname(j_), _lbl(data[i_][0]).upper(), d_), [data[i_][1], data[j_][1]], round(d_, 1),
                           float(qcp("cross_label_match_m", 25.0))))
            elif sure_ and _lintas.label_kind(n_) == "num" and d_ > float(qcp("cross_name_match_m", 15.0)):
                # 3.15.52 (arahan tim 15 Des 2026: nomor rumah '118' sama berjarak 28,8 m 'tidak usah reject'): nomor rumah
                # biasa yang sama hanya karena perluasan 'jalan yang sama' (> 15 m s.d. 30 m) = peringatan cek citra, sebab
                # nomor rumah bisa dipakai ulang di RT/deret lain. Label survei ('?-71') dan nomor rumah <= 15 m tetap reject.
                qc.append((data[j_][1], "WARN_HP_LABEL_SAMA",
                           "%s dan %s memakai nomor rumah yang sama '%s' dan berjarak %.1f m: rumah yang sama (titik bergeser) "
                           "atau nomor rumah dipakai ulang di RT/deret lain. Cek citra; bila rumah yang sama hapus salah satu, "
                           "bila berbeda beri label unik"
                           % (_hpname(i_), _hpname(j_), _lbl(data[i_][0]).upper(), d_), [data[i_][1], data[j_][1]], round(d_, 1),
                           float(qcp("same_street_match_m", 30.0))))
            elif sure_:
                qc.append((data[j_][1], "WARN_HP_DUPLIKAT_LABEL",   # 3.15.53: arahan tim, bukan reject
                           "%s dan %s memakai label/nomor rumah yang sama '%s' tetapi berjarak %.1f m: satu rumah tercatat dua "
                           "kali (titik bergeser). Hapus salah satu, atau perbaiki label bila memang rumah berbeda"
                           % (_hpname(i_), _hpname(j_), _lbl(data[i_][0]).upper(), d_), [data[i_][1], data[j_][1]], round(d_, 1),
                           float(qcp("cross_label_match_m", 25.0))))
            else:
                qc.append((data[j_][1], "WARN_HP_LABEL_SAMA",
                           "%s dan %s memakai label survei yang sama '%s' dan berjarak %.1f m: rumah yang sama (titik bergeser "
                           "jauh) atau salah ketik label. Cek citra; hapus salah satu atau beri label unik"
                           % (_hpname(i_), _hpname(j_), _lbl(data[i_][0]).upper(), d_), [data[i_][1], data[j_][1]], round(d_, 1),
                           float(qcp("label_review_m", 50.0))))
        dup_lbl = sum(1 for t in lbl_pairs if t[4])
        for k, k2, d in near_dup[:300]:
            qc.append((data[k2][1], "INFO_HP_MUNGKIN_DUPLIKAT",
                       "%s dan %s berjarak %.1f m (nomor rumah sama/kosong): cek apakah rumah yang sama"
                       % (_hpname(k), _hpname(k2), d), None, round(d, 1), dup_near))
        for jenis, getter in (("ID operator sama", lambda r: r[i_opid].strip() if i_opid is not None else ""),
                              ("alamat sama", _addr)):
            byv = {}
            for k, (r, p) in enumerate(data):
                v = getter(r)
                if v and v not in ("-", "0"):
                    byv.setdefault(v, []).append(k)
            for v, ks in byv.items():
                if jenis == "alamat sama" and len(ks) > 3:
                    adr_generic.append((v, len(ks)))    # satu alamat untuk banyak HP: alamat tidak spesifik
                    continue
                # 3.15.4: pasangan yang sudah dilaporkan sebagai duplikat/label sama tidak diulang sebagai 'alamat sama'
                # (dulu satu pasang rumah muncul dua kali: ERROR duplikat label + INFO alamat sama)
                if jenis == "alamat sama" and len(ks) == 2 and (min(ks), max(ks)) in lbl_set:
                    continue
                if len(ks) > 1 and not any(set(ks) <= set(g) for _j, g in dup_groups):
                    dup_groups.append((jenis, ks))
        dup = sum(len(g) - 1 for j, g in dup_groups if j == "koordinat sama")
        dup_id = sum(len(g) - 1 for j, g in dup_groups if j == "ID operator sama")
        dup_adr = sum(len(g) - 1 for j, g in dup_groups if j == "alamat sama")
        for jenis, ks in dup_groups:
            names_ = ", ".join(_hpname(k) for k in ks[:10]) + (" dan %d lainnya" % (len(ks) - 10) if len(ks) > 10 else "")
            kind_ = {"koordinat sama": "HP_DUPLIKAT_KOORDINAT", "ID operator sama": "HP_DUPLIKAT_ID",
                     "alamat sama": "INFO_HP_ALAMAT_SAMA"}[jenis]
            qc.append((data[ks[1]][1], kind_, "HP duplikat (%s): %s" % (jenis, names_)))
        # mode KMZ saja: HP_KMZ.shp hanya untuk peta/QC, sengaja beda nama agar tidak terpakai sebagai input desain
        hp_path = outp("HP_KMZ.shp" if kmz_only else "HP.shp")
        self._write(hp, hp_path, "ESRI Shapefile", context)
        # HP.csv (Comma Delimited, nama kolom utuh - Langkah Pembuatan Input Desain Otomatis APD hlm. 10-18)
        hp_csv = None if kmz_only else outp("HP.csv")
        if hp_csv:
            try:
                import csv as _csv
                with open(hp_csv, "w", newline="", encoding="utf-8-sig") as fh_:
                    w_ = _csv.writer(fh_)
                    w_.writerow(headers)
                    for r_, _p in data:
                        w_.writerow((list(r_) + [""] * len(headers))[:len(headers)])
            except Exception as e:
                hp_csv = None
                feedback.reportError("HP.csv not written: %s" % e, fatalError=False)

        # nama kolom setelah dipotong shapefile (maks 10 karakter)
        written = QgsVectorLayer(hp_path, "HP", "ogr")
        trunc = [f.name() for f in written.fields()]
        if kmz_only:
            rep.append("HOMEPASS (TANPA HPDB - titik HP dari folder HP di KMZ %s)" % os.path.basename(cluster_kmz))
            rep.append("  ! PERINGATAN: tidak ada HPDB di folder cluster. Hanya QC berbasis KMZ yang dijalankan; cek HPDB vs KMZ,")
            rep.append("    ID/alamat, administrasi FINDIM dan BAKP DILEWATI. HP.csv dan manifest TIDAK dibuat; %s hanya untuk"
                       % os.path.basename(hp_path))
            rep.append("    peta/QC, bukan input desain otomatis. Nomor 'titik KMZ n' = urutan titik di folder HP KMZ.")
        else:
            rep.append("HOMEPASS")
        rep.append("  %s        : %d" % ("Titik HP KMZ" if kmz_only else "Baris valid", len(data)))
        rep.append("  Baris dilewati     : %d (tanpa koordinat/di luar Indonesia)" % skipped)
        rep.append("  HP duplikat        : %d koordinat sama, %d label/no. rumah sama (bergeser), %d label sama berjauhan "
                   "(WARNING), %d ID operator sama, %d alamat sama (info), %d pasang kemungkinan duplikat <= %.0f m (info)"
                   % (dup, dup_lbl, len(lbl_pairs) - dup_lbl, dup_id, dup_adr, len(near_dup), dup_near))
        for i_, j_, d_, n_, sure_ in lbl_pairs[:30]:
            rep.append("    - label '%s': %s & %s berjarak %.1f m (%s)" % (
                _lbl(data[i_][0]).upper(), _hpname(i_), _hpname(j_), d_, "duplikat" if sure_ else "duplikat atau salah label"))
        if adr_generic:
            rep.append("    info: %d alamat dipakai lebih dari 3 HP (mis. '%s' untuk %d HP); alamat tidak setingkat rumah, "
                       "tidak dihitung duplikat" % (len(adr_generic), max(adr_generic, key=lambda a: a[1])[0],
                                                     max(a[1] for a in adr_generic)))
        for jenis, ks in dup_groups[:30]:
            r0 = data[ks[0]][0]
            rep.append("    - %s: %s%s" % (jenis, ", ".join(_hpname(k) for k in ks[:10]) + (
                " dan %d lainnya" % (len(ks) - 10) if len(ks) > 10 else ""),
                                         ("; alamat: %s" % _addr(r0)) if _addr(r0) else ""))
        if len(dup_groups) > 30:
            rep.append("    ... %d grup lain di QC_TEMUAN.kmz" % (len(dup_groups) - 30))
        if iid is not None and not kmz_only:
            rep.append("  ID dibuat          : %s s/d %s" % (data[0][0][iid], data[-1][0][iid]))
        if not kmz_only:
            rep.append("  Nama kolom di HP.shp (untuk pemetaan Name/External ID di desain otomatis):")
            for o, t in zip(headers, trunc):
                rep.append("    %-12s <- %s" % (t, o))
        feedback.setProgress(33)

        # ===== 2. Tiang -> POLE.kmz =====
        feedback.setProgressText("2/3 Merging poles")
        if cluster_kmz:
            feats = kml_features(cluster_kmz)
            ppts, pnames, pkinds, pheights, rlines, pdirs = [], [], [], [], [], []
            pfold, rfold, other = set(), set(), set()
            HP_RX = re.compile(r"\b(hp|homepass|home ?pass|rumah)\b", re.IGNORECASE)
            def _is_hp_pt(folders):
                # 3.15.8: folder induk bernama '..._316 HP' (nama cluster) tidak menjadikan TIANG/JALUR di dalamnya homepass.
                # Uji Tegal Pepedan RW 05: 21 Ext Pole + 27 New Pole di bawah '2292637102_RW 005 PEPEDAN_316 HP' terhitung
                # HP -> 'KMZ 347 vs HPDB 299, 48 HP KMZ tidak ada di HPDB'. Peran folder terdalam (POLE/LINE) diutamakan.
                return any(HP_RX.search(f) for f in folders) and classify(folders) not in ("pole", "route")
            # titik di sub-folder EVIDANCE/EVIDENCE di dalam folder HP = HP bertanda foto bukti (aplikasi Map Marker
            # menamai '?-79'); dipakai untuk memasangkan baris HPDB, tetapi titik foto yang tidak berpasangan tidak dianggap HP
            # 3.15.49 (arahan pengguna 14 Des 2026): titik di folder TAKE OUT = HP yang dikeluarkan karena bermasalah;
            # bukan HP cluster (tidak dihitung, tidak dipasangkan ke HPDB), dicatat terpisah untuk cek jumlah homepass
            kmz_to_ = [(geom, nm) for folders, nm, kind, geom in feats
                       if kind == "point" and any(TAKE_OUT_RX.search(f) for f in folders)
                       and classify(folders) not in ("pole", "route")]
            kmz_hp = [(geom, nm) for folders, nm, kind, geom in feats
                      if kind == "point" and _is_hp_pt(folders)
                      and not any(EVID_RX.search(f) or TAKE_OUT_RX.search(f) for f in folders)]
            # titik di folder 'DUPLIKAT ... (ERROR)' sudah ditandai surveyor sebagai duplikat: tetap dihitung sebagai
            # HP duplikat KMZ, tetapi tidak dilaporkan lagi sebagai 'HP KMZ tidak ada di HPDB' (hindari hitung ganda)
            kmz_dupf = {j for j, (folders, nm, kind, geom) in enumerate(
                [x for x in feats if x[2] == "point" and _is_hp_pt(x[0])
                 and not any(EVID_RX.search(f) or TAKE_OUT_RX.search(f) for f in x[0])])
                if any(DUPF_RX.search(f) for f in folders)}
            n_main = len(kmz_hp)
            kmz_hp += [(geom, nm) for folders, nm, kind, geom in feats
                       if kind == "point" and _is_hp_pt(folders)
                       and any(EVID_RX.search(f) for f in folders) and not any(TAKE_OUT_RX.search(f) for f in folders)]
            kmz_ev0 = n_main
            # folder foto/dokumentasi di LUAR folder HP (mis. 'EVIDEN', 'Dokumentasi', 'Evidence' sejajar folder HP):
            # foto umum lokasi, bukan foto per rumah -> hanya dilaporkan, tidak dipakai untuk cek 'HP tanpa foto'.
            ev_misc = {}
            for folders, nm, kind, geom in feats:
                if kind == "point" and not any(HP_RX.search(f) for f in folders) and any(EVID_RX.search(f) for f in folders):
                    f_ = next(f for f in reversed(folders) if EVID_RX.search(f))
                    ev_misc[f_] = ev_misc.get(f_, 0) + 1
            # ID cluster lain yang tersisip sebagai sub-folder KMZ (review Minahasa 2026: KMZ 2547640211 memuat folder
            # '2547640212 LINGKUNGAN 1-TUUTU_Final' berisi 36 HP, 11 tiang, jalur dan BOUNDARY cluster lain)
            for folders, nm, kind, geom in feats:
                if kind != "point":
                    continue
                ids_ = [m_.group(1) for f_ in folders for m_ in re.finditer(r"(?<!\d)(\d{9,12})(?!\d)", f_)]
                if ids_ and cl_id0 and ids_[-1] != cl_id0:
                    e_ = kmz_sub.setdefault(ids_[-1], {"hp": 0, "pole": 0, "folder": next(
                        f_ for f_ in reversed(folders) if ids_[-1] in f_)})
                    if _is_hp_pt(folders) and not any(EVID_RX.search(f) for f in folders):
                        e_["hp"] += 1
                    elif classify(folders) == "pole":
                        e_["pole"] += 1
            def _excl(folders, nm):
                # nama poligon atau subfolder DI BAWAH folder BOUNDARY menandai area tanpa izin / tanpa ruang
                ib_ = next((i_ for i_, f_ in enumerate(folders) if BOUNDARY_RX.search(f_)), len(folders))
                return any(EXCL_AREA_RX.search(t_ or "") for t_ in list(folders[ib_ + 1:]) + [nm])
            bnd_all = [(geom, nm, _excl(folders, nm)) for folders, nm, kind, geom in feats
                       if kind == "polygon" and any(BOUNDARY_RX.search(f) for f in folders)]
            # 3.15.29 (LHOKSEUMAWE DUSUN MERIAM, 7 Des 2026): folder BOUNDARY bernama lain/salah ketik yang tidak dikenali
            # -> dulu 'KMZ tanpa poligon BOUNDARY' (reject) padahal poligonnya ada. Jaring pengaman: bila TIDAK ada folder
            # BOUNDARY yang dikenali, poligon dipilih MENURUT ISI (bukan nama): poligon (bukan Funnel/RFS, bukan area
            # larangan, bukan di folder tiang/jalur) yang melingkupi titik homepass KMZ (atau titik tiang bila tanpa HP).
            # Syarat: memuat >= 60% titik acuan dan >= 3 titik, dan jelas paling banyak (poligon kedua < separuhnya).
            # Satu-satunya poligon tanpa titik acuan juga diterima. Selalu dicatat (folder, nama, isi) untuk reviewer.
            bnd_tebak = None
            if not bnd_all:
                cand_ = [(folders, nm, geom) for folders, nm, kind, geom in feats if kind == "polygon"
                         and not any(FUNNEL_GRP_RX.search(f) for f in folders) and classify(folders) is None
                         and not any(EXCL_AREA_RX.search(t_ or "") for t_ in list(folders) + [nm])]
                ref_ = [g_ for g_, _n in kmz_hp] or [geom for folders, nm, kind, geom in feats
                                                     if kind == "point" and classify(folders) == "pole"]
                pilih_ = None
                if cand_ and ref_:
                    isi_ = sorted(((sum(1 for p_ in ref_ if in_poly(p_[0], p_[1], c_[2])), k_)
                                   for k_, c_ in enumerate(cand_)), reverse=True)
                    n1, k1 = isi_[0]
                    n2 = isi_[1][0] if len(isi_) > 1 else 0
                    if n1 >= 3 and n1 >= 0.6 * len(ref_) and n2 < 0.5 * n1:
                        pilih_ = (cand_[k1], "memuat %d dari %d titik %s KMZ" % (
                            n1, len(ref_), "homepass" if kmz_hp else "tiang"))
                elif len(cand_) == 1 and not ref_:
                    pilih_ = (cand_[0], "satu-satunya poligon di KMZ")
                if pilih_:
                    (f_, n_, g_), why_ = pilih_
                    bnd_all = [(g_, n_, False)]
                    bnd_tebak = (" / ".join(f_) or "(akar KMZ)", n_ or "-", why_)
                    feedback.pushInfo("BOUNDARY folder not recognised; polygon '%s' in '%s' used (%s)"
                                      % (bnd_tebak[1], bnd_tebak[0], why_))
            excl_bnd = [(g_, n_) for g_, n_, x_ in bnd_all if x_]
            own_bnd = [g_ for g_, n_, x_ in bnd_all if not x_]
            if not own_bnd and excl_bnd:
                own_bnd, excl_bnd = [g_ for g_, _n in excl_bnd], []      # hanya ada poligon 'larangan': perlakukan seperti dulu
            own_bnd_name = next((n_ for g_, n_, x_ in bnd_all if not x_ and n_), "") or \
                next((n_ for g_, n_, x_ in bnd_all if n_), "")
            for folders, nm, kind, geom in feats:
                cls = classify(folders)
                label = " / ".join(folders) or "(akar)"
                if cls == "pole" and kind == "point":
                    ppts.append(geom); pnames.append(nm); pfold.add(label); pdirs.append(label)
                    pkinds.append(pole_kind(folders, nm))
                    pheights.append(pole_height(folders, nm))
                elif cls == "route" and kind == "line":
                    rlines.append(geom); rfold.add(label)
                else:
                    other.add(label)
            pl, rl = len(pfold), len(rfold)
            feedback.pushInfo("Pole folders found  : %s" % (", ".join(sorted(pfold)) or "-"))
            feedback.pushInfo("Route folders found : %s" % (", ".join(sorted(rfold)) or "-"))
            feedback.pushInfo("Other folders (ignored): %s" % (", ".join(sorted(other)) or "-"))
            if not ppts or not rlines:
                raise QgsProcessingException(
                    "No pole or route folder in the cluster KMZ. Folders found: %s. "
                    "Rename the folders (e.g. POLE / ROUTE CABLE) or give separate KMZ files under Advanced."
                    % ", ".join(sorted(pfold | rfold | other)))
            pole_path = road_path = cluster_kmz
        else:
            own_bnd, kmz_hp = [], []
            kmz_to_ = []
            excl_bnd = []
            bnd_tebak = None
            own_bnd_name = ""
            kmz_ev0 = 0
            ev_misc = {}
            kmz_dupf = set()
            ppts, _, pnames, pl = self._read_kml(pole_path)
            pdirs = [""] * len(ppts)
            pkinds = [pole_kind([], nm) for nm in pnames]
            pheights = [pole_height([], nm) for nm in pnames]
        uniq, names, kinds, heights = {}, [], [], []
        pole_dups = []      # (titik, folder_dipakai, folder_ganda, tinggi_dipakai, tinggi_ganda, jarak)
        first_ = {}
        for p, nm, kd, hh, fd in zip(ppts, pnames, pkinds, pheights, pdirs):
            k = (round(p.x(), 7), round(p.y(), 7))
            if k not in uniq:
                uniq[k] = p
                first_[k] = (fd, hh)
                names.append(nm)
                kinds.append(kd)
                heights.append(hh)
            else:
                pole_dups.append((p, first_[k][0], fd, first_[k][1], hh, 0.0))
        poles = list(uniq.values())
        # titik tiang berimpit <= 1 m dengan koordinat tidak persis sama (digambar ulang di folder lain): tidak dibuang,
        # tetapi dilaporkan bersama duplikat persis (BOQ tiang ganda)
        _cell = _geo.cell_deg(1.0, [p_.y() for p_ in poles])
        _g = {}
        for i_, p_ in enumerate(poles):
            _g.setdefault(_geo.cell_of(p_.x(), p_.y(), _cell), []).append(i_)
        for i_, p_ in enumerate(poles):
            cx_, cy_ = _geo.cell_of(p_.x(), p_.y(), _cell)
            for dx_ in (-1, 0, 1):
                for dy_ in (-1, 0, 1):
                    for j_ in _g.get((cx_ + dx_, cy_ + dy_), ()):
                        if j_ > i_:
                            d_ = da.measureLine(p_, poles[j_])
                            if 0 < d_ <= 1.0:
                                pole_dups.append((poles[j_], first_[(round(p_.x(), 7), round(p_.y(), 7))][0],
                                                  first_[(round(poles[j_].x(), 7), round(poles[j_].y(), 7))][0],
                                                  heights[i_], heights[j_], d_))
        if not poles:
            raise QgsProcessingException("No pole points in the pole file.")
        orig_names = list(names)
        names, n_renamed = tidy_pole_names(names, kinds)
        n_unk = sum(1 for kd in kinds if kd not in ("new", "existing"))
        pole_out = outp("POLE.kmz")
        if os.path.exists(pole_out):
            os.remove(pole_out)
        write_pole_kmz(pole_out, os.path.splitext(os.path.basename(pole_out))[0],
                       [{"name": nm, "kind": kd, "height": hh, "x": p.x(), "y": p.y(), "orig": on}
                        for p, nm, kd, hh, on in zip(poles, names, kinds, heights, orig_names)])
        # salinan GeoPackage hanya untuk tampilan peta QGIS (KMZ bertingkat dibaca QGIS sebagai beberapa sublayer)
        pole = QgsVectorLayer("Point?crs=EPSG:4326&field=Name:string(80)&field=jenis:string(10)&field=tinggi_m:double"
                              "&field=folder:string(40)", "POLE", "memory")
        pf = []
        for p, nm, kd, hh in zip(poles, names, kinds, heights):
            f = QgsFeature(pole.fields())
            f.setAttributes([nm, kd or "-", float(hh) if hh else None,
                             "EP" if kd == "existing" else ("NP/T%d" % int(hh) if hh else "NP/TINGGI BELUM DIISI")])
            f.setGeometry(QgsGeometry.fromPointXY(p))
            pf.append(f)
        pole.dataProvider().addFeatures(pf)
        pole_map = outp("POLE_PETA.gpkg")
        try:
            gpkg_locked_ = False
            if os.path.exists(pole_map):
                try:
                    os.remove(pole_map)
                except OSError:
                    gpkg_locked_ = True      # 3.15.8: jalan ulang di jendela QGIS yang sama: GeoPackage masih dipegang
            if gpkg_locked_:
                # tulis ulang LAYER di dalam GeoPackage yang sama (SQLite boleh ditulis walau masih dibuka QGIS).
                # Dulu: WinError 32 -> peta tiang tidak dibuat dan QGIS memuat POLE.kmz kosong (uji GUI 20-11-2026)
                opts_ = QgsVectorFileWriter.SaveVectorOptions()
                opts_.driverName = "GPKG"
                opts_.layerName = os.path.splitext(os.path.basename(pole_map))[0]
                opts_.fileEncoding = "UTF-8"
                opts_.actionOnExistingFile = OVERWRITE_LAYER
                err_ = QgsVectorFileWriter.writeAsVectorFormatV3(pole, pole_map, context.transformContext(), opts_)
                if err_[0] != WRITER_OK:
                    raise QgsProcessingException(err_[1])
            else:
                self._write(pole, pole_map, "GPKG", context)
        except Exception as e:
            feedback.reportError("POLE map layer not written (POLE.kmz for the auto-design is still there): %s" % e, fatalError=False)
            pole_map = None
        pidx = QgsSpatialIndex()
        for i, p in enumerate(poles):
            g = QgsFeature(i)
            g.setGeometry(QgsGeometry.fromPointXY(p))
            pidx.addFeature(g)
        rep.append("")
        rep.append("TIANG")
        rep.append("  Folder dibaca      : %d%s" % (pl, (" (" + ", ".join(sorted(pfold)) + ")") if cluster_kmz else ""))
        rep.append("  Tiang unik         : %d (duplikat dibuang: %d)" % (len(poles), len(ppts) - len(poles)))
        if pole_dups:
            n_hdiff = sum(1 for t in pole_dups if t[3] and t[4] and t[3] != t[4])
            dirs_ = sorted({t[2] for t in pole_dups if t[2]} | {t[1] for t in pole_dups if t[1]})
            rep.append("  ! Tiang ganda di KMZ: %d titik tiang tercatat dua kali (koordinat sama / <= 1 m)%s; folder: %s"
                       % (len(pole_dups), ", %d beda tinggi" % n_hdiff if n_hdiff else "", "; ".join(dirs_[:4])))
            qc.append((pole_dups[0][0], "TIANG_DUPLIKAT_KMZ",
                       "%d titik tiang tercatat dua kali di KMZ (koordinat sama atau <= 1 m)%s, mis. %s. Satu tiang fisik "
                       "hanya dihitung sekali di BOQ; hapus salinannya dan samakan tingginya. Folder: %s" % (
                           len(pole_dups), " - %d di antaranya beda tinggi" % n_hdiff if n_hdiff else "",
                           "; ".join("%.6f, %.6f%s" % (t[0].y(), t[0].x(), (" (%gm vs %gm)" % (t[3], t[4]))
                                                       if t[3] and t[4] and t[3] != t[4] else "") for t in pole_dups[:3]),
                           "; ".join(dirs_[:3])), None, len(pole_dups), 0))
        rep.append("  Jenis tiang        : existing %d, baru %d, tidak dikenali %d"
                   % (kinds.count("existing"), kinds.count("new"), kinds.count("")))
        hc = {}
        for hh in heights:
            hc[hh] = hc.get(hh, 0) + 1
        rep.append("  POLE.kmz           : POLE > NP > T<tinggi> (%d) dan POLE > EP (%d), urut nama"
                   % (len(kinds) - kinds.count("existing"), kinds.count("existing")))
        if n_renamed:
            rep.append("  Nama tiang dirapikan: %d tiang bernama umum/ganda (mis. 'NP', '7M', 'Untitled Placemark') "
                       "diberi nomor NP-xx / EP-xx; nama asli di atribut nama_asli" % n_renamed)
        if n_unk:
            rep.append("  ! %d tiang tanpa tanda NP/EP di nama/folder: dimasukkan ke folder NP. Cek dengan tim Strand." % n_unk)
        rep.append("  Tinggi tiang       : %s" % ", ".join(("%g m: %d" % (k, v)) if k else ("tak tertulis di nama: %d" % v)
                                                          for k, v in sorted(hc.items(), key=lambda kv: kv[0] or 0)))

        def nearest_pole(p):
            ids = pidx.nearestNeighbor(p, 1)
            q = poles[ids[0]]
            return q, da.measureLine(p, q)

        def nearest_idx(p):
            i = pidx.nearestNeighbor(p, 1)[0]
            return i, da.measureLine(p, poles[i])

        # ===== 3. Jalur -> ROADS.shp =====
        feedback.setProgressText("3/3 Snapping and splitting the route")
        if not cluster_kmz:
            _, rlines, _, rl = self._read_kml(road_path)
        if not rlines:
            raise QgsProcessingException("No route lines in the route file.")
        road = QgsVectorLayer("LineString?crs=EPSG:4326", "ROADS_raw", "memory")
        rf = []
        for line in rlines:
            f = QgsFeature()
            f.setGeometry(QgsGeometry.fromPolylineXY(line))
            rf.append(f)
        road.dataProvider().addFeatures(rf)
        # toleransi snap dalam derajat dari skala WGS84 di lintang cluster (rata-rata geometrik bujur/lintang),
        # agar snap_m bermakna sama di Aceh, Jawa, maupun NTT/Papua
        try:
            _lat_c = sum(p_.y() for p_ in poles) / float(len(poles))
        except Exception:
            _lat_c = 0.0
        _kx_s, _ky_s = _geo.m_per_deg(_lat_c)
        _snap_k = (_kx_s * _ky_s) ** 0.5
        snapped = processing.run("native:snapgeometries", {
            "INPUT": road, "REFERENCE_LAYER": pole,
            "TOLERANCE": snap_m / _snap_k,
            "BEHAVIOR": 2,  # Prefer aligning nodes, don't insert new vertices (sama dengan SOP)
            "OUTPUT": "TEMPORARY_OUTPUT"}, context=context, feedback=feedback,
            is_child_algorithm=True)["OUTPUT"]
        exploded = processing.run("native:explodelines", {
            "INPUT": snapped, "OUTPUT": "TEMPORARY_OUTPUT"},
            context=context, feedback=feedback, is_child_algorithm=True)["OUTPUT"]
        ex = QgsProcessingUtils.mapLayerFromString(exploded, context)

        out = QgsVectorLayer("LineString?crs=EPSG:4326&field=Name:string(40)&field=LEN_M:double(10,2)",
                             "ROADS", "memory")
        segs, total, long_n, free_n, zero = [], 0.0, 0, 0, 0
        long_list = []    # (panjang, nama tiang, jenis) rentang tiang ke tiang yang melebihi batas
        touched = set()
        edges = []        # (simpul_a, simpul_b, panjang) untuk analisa efisiensi tiang & ujung jalur
        seg_list = []     # (simpul_a, simpul_b, panjang, titik_a, titik_b) untuk rentang tiang ke tiang
        clear_n = clear_rev = 0
        for n, f in enumerate(ex.getFeatures(), 1):
            g = f.geometry()
            if g.isEmpty():
                continue
            ln = g.constGet()
            a = QgsPointXY(ln.startPoint().x(), ln.startPoint().y())
            b = QgsPointXY(ln.endPoint().x(), ln.endPoint().y())
            L = da.measureLine(a, b)
            if L < 0.01:
                zero += 1
                continue
            total += L
            ends, keys = [], []
            for end in (a, b):
                qi, d = nearest_idx(end)
                q = poles[qi]
                keys.append(("P", qi) if d <= 0.5 else ("X", round(end.x(), 7), round(end.y(), 7)))
                if d <= 0.5:
                    touched.add((round(q.x(), 7), round(q.y(), 7)))
                    ends.append(kinds[qi])
                else:
                    ends.append(None)
            if keys[0] != keys[1]:
                edges.append((keys[0], keys[1], L))
                seg_list.append((keys[0], keys[1], L, a, b))
            nf = QgsFeature(out.fields())
            nf.setAttributes(["R%04d" % n, round(L, 2)])
            nf.setGeometry(g)
            segs.append(nf)
        out.dataProvider().addFeatures(segs)
        roads_path = outp("ROADS.shp")
        self._write(out, roads_path, "ESRI Shapefile", context)

        # ----- Titik jalur tanpa tiang (spesifikasi X-02 / UAT-04): nilai per SIMPUL, bukan per ujung ruas -----
        # derajat 1 = ujung jalur sebenarnya; derajat 2 = sambungan dua ruas (lurus -> bukan temuan; belok dinilai
        # dari sudutnya); derajat >= 3 = percabangan. Ambang sudut dari profil (pedoman konstruksi jaringan distribusi TR: 15/30 derajat).
        import math as _m
        b_info, b_warn = float(qcp("bend_info_deg", 15)), float(qcp("bend_warn_deg", 30))
        xadj = {}
        for ka, kb, _L in edges:
            xadj.setdefault(ka, []).append(kb)
            xadj.setdefault(kb, []).append(ka)

        def _kpt(k):
            return poles[k[1]] if k[0] == "P" else QgsPointXY(k[1], k[2])
        n_bend = n_end_free = n_junc = 0
        route_int = bool(qcp("route_integrity", True))     # 3.13.0: integritas jalur (saklar profil)
        for k, nb in xadj.items():
            if k[0] != "X":
                continue
            if route_int:
                # 3.13.0: tetangga BERBEDA. Garis rangkap yang berakhir di titik sudut garis lain bukan percabangan, dan
                # ujung 'bolak-balik' (pergi lalu kembali ke titik yang sama) adalah ujung jalur, bukan belokan 180 derajat
                nb = list(dict.fromkeys(nb))
            c = _kpt(k)
            qi_, d_ = nearest_idx(c)
            if len(nb) == 1:
                n_end_free += 1
                qc.append((c, "UJUNG_JALUR_TANPA_TIANG", "Ujung jalur %.1f m dari tiang terdekat %s: kabel harus "
                           "berakhir di tiang (tambat akhir)" % (d_, names[qi_] or ""), None, round(d_, 1), 0.5))
            elif len(nb) == 2:
                p1, p2 = _kpt(nb[0]), _kpt(nb[1])
                kx = _m.cos(_m.radians(c.y()))
                v1 = ((c.x() - p1.x()) * kx, c.y() - p1.y())
                v2 = ((p2.x() - c.x()) * kx, p2.y() - c.y())
                n1, n2 = _m.hypot(*v1), _m.hypot(*v2)
                if not n1 or not n2:
                    continue
                ang = _m.degrees(_m.acos(max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))))
                if ang >= b_warn:
                    n_bend += 1
                    qc.append((c, "WARN_BELOKAN_TANPA_TIANG", "Belokan %.0f derajat tanpa tiang (tiang terdekat %s %.1f m): "
                               "pasang tiang tambat/sudut di belokan" % (ang, names[qi_] or "", d_), None, round(ang, 1), b_warn))
                elif ang >= b_info:
                    qc.append((c, "INFO_BELOKAN_KECIL_TANPA_TIANG", "Belokan kecil %.0f derajat tanpa tiang (%.1f m dari %s)"
                               % (ang, d_, names[qi_] or ""), None, round(ang, 1), b_info))
            else:
                n_junc += 1
                qc.append((c, "WARN_SIMPANG_TANPA_TIANG", "Percabangan %d arah tanpa tiang (tiang terdekat %.1f m)"
                           % (len(nb), d_), None, len(nb), 2))
        free_n = n_end_free + n_bend + n_junc

        # ----- Rentang tiang ke tiang SEPANJANG JALUR (melewati titik belok tanpa tiang) -----
        spans = trace_spans(seg_list, loops=route_int)
        # Tiang yang berdiri TEPAT di garis jalur (<= 3 m) tetapi tidak menjadi titik sudut garis: vendor menggambar
        # kabel lurus melewati tiang. desain otomatis memotong jalur di cutting point seperti ini, jadi rentangnya dipecah di
        # tiang tersebut (dan tiangnya tidak dianggap nganggur).
        spans, on_line = split_spans_at_poles(spans, poles, pidx, POLE_ON_LINE_M)
        for qi in on_line:
            touched.add((round(poles[qi].x(), 7), round(poles[qi].y(), 7)))
        if on_line:
            rep.append("  Tiang di tengah garis jalur (<= %.0f m, tanpa titik sudut): %d -> rentang dipecah di tiang itu"
                       % (POLE_ON_LINE_M, len(on_line)))
        span_scope = opt.get("span_scope", 0)
        n_epep = n_reg = n_low6 = 0
        span_layer_rows = []      # untuk QC per kategori
        # Dua garis jalur yang saling menumpang (mis. jalur utama + garis 'Penanda' di folder yang sama) menghasilkan
        # rentang tiang yang sama dua kali (A-B dan B-A). Satu rentang fisik = satu penilaian.
        seen_span, n_dup_span = set(), 0
        # 3.15.2: tiang yang tercatat dua kali di KMZ (koordinat sama / <= 1 m, mis. NP-10 dan NP-28 di titik yang sama)
        # dianggap SATU tiang saat mengenali rentang ganda. Dulu garis jalur yang digambar dua kali lewat tiang dobel
        # menghasilkan dua temuan untuk satu rentang fisik (review Minahasa 2026: NP-28 - NP-04 dan NP-10 - NP-04).
        canon_pole = {}
        used_p = sorted({k_[1] for s_ in spans for k_ in (s_[0], s_[1]) if k_[0] == "P"})
        for n_i, i_ in enumerate(used_p):
            canon_pole[i_] = i_
            kx_, ky_ = _geo.m_per_deg(poles[i_].y())
            for j_ in used_p[:n_i]:
                if (abs(poles[i_].y() - poles[j_].y()) * ky_ <= 1.0 and abs(poles[i_].x() - poles[j_].x()) * kx_ <= 1.0
                        and _m.hypot((poles[i_].x() - poles[j_].x()) * kx_, (poles[i_].y() - poles[j_].y()) * ky_) <= 1.0):
                    canon_pole[i_] = canon_pole[j_]
                    break
        for ka, kb, L, pts in spans:
            if ka[0] != "P" or kb[0] != "P":
                continue          # ujung jalur tanpa tiang: dicek di analisa ujung jalur
            key_ = (frozenset((canon_pole.get(ka[1], ka[1]), canon_pole.get(kb[1], kb[1]))), int(round(L / 2.0)))
            if key_ in seen_span:
                n_dup_span += 1
                continue
            seen_span.add(key_)
            ta, tb = kinds[ka[1]], kinds[kb[1]]
            na, nb = names[ka[1]] or "tiang", names[kb[1]] or "tiang"
            pn = "%s - %s" % (na, nb)
            mid = line_mid(pts)
            ex_a, ex_b = ta == "existing", tb == "existing"
            if ex_a and ex_b:
                n_epep += 1      # EP-EP / EXT-EXT: tiang milik pihak lain, jaraknya tidak dinilai
                continue
            jenis = "NP-NP" if not ex_a and not ex_b else "NP-EP"
            if jenis == "NP-EP" and span_scope == 1:
                continue
            if L > span_max:
                long_n += 1
                long_list.append((L, pn, jenis))
                qc.append((mid, "RENTANG_%s" % jenis.replace("-", "_"),
                           "%s: rentang %s %.1f m > %.0f m (sepanjang jalur); sisipkan tiang di tengah%s" % (
                               pn, jenis, L, span_max,
                               (" - lebih %.2f m dari batas: tetap pelanggaran (alasan reject)" % (L - span_max))
                               if L - span_max < hp_tol else ""), pts, round(L, 1), span_max))
            elif L > span_reg:
                n_reg += 1
                qc.append((mid, "INFO_RENTANG_REGULASI",
                           "%s: rentang %s %.1f m, di atas batas regulasi daerah %.0f m (Perwal/rancangan Permen Kominfo)"
                           " tetapi <= %.0f m Handbook: perlu justifikasi/izin pemda" % (pn, jenis, L, span_reg, span_max),
                           pts, round(L, 1), span_reg))
            # tinggi kabel di tengah bentang = tinggi klem terendah - lendutan (profil: 2%) x bentang [R1][R2][R3]
            hs = [heights[ka[1]], heights[kb[1]]]
            if all(hs) and max(hs) <= 6.0:
                n_low6 += 1      # tiang 6 m memang untuk gang (kabel < 5 m): diringkas, tidak ditandai per rentang
            elif all(hs):
                # pita: >= ruang bebas jalan = lolos; antara batas gagal (NESC 232-1: 4,7 m) dan ruang bebas = tinjau
                # (hanya diringkas); < batas gagal = INFO per rentang. Data jalan tidak tersedia -> tidak diketahui
                # apakah bentang melintang jalan, sehingga tingkatnya INFO (catatan), bukan pelanggaran.
                clr = min(attach_height(h, embed_frac) for h in hs) - sag_ratio * L
                if clear_fail <= clr < clear_road:
                    clear_rev += 1
                elif clr < clear_fail:
                    clear_n += 1
                    qc.append((mid, "INFO_KABEL_RENDAH",
                               "%s: bentang %.0f m (tiang %s m, lendutan %.1f%%): kabel di tengah bentang +-%.1f m dari tanah "
                               "(< %.1f m). Aman di sepanjang tepi jalan/gang; bila melintang jalan pakai tiang 9 m "
                               "atau perpendek bentang" % (
                                   pn, L, "/".join("%g" % h for h in hs), sag_ratio * 100, clr, clear_fail),
                               pts, round(clr, 2), clear_fail))
        rep.append("")
        rep.append("RENTANG TIANG KE TIANG (sepanjang jalur, termasuk belokan tanpa tiang)")
        rep.append("  Rentang dinilai    : NP-NP%s; EP-EP tidak dinilai (%d rentang, tiang pihak lain)"
                   % (" dan NP-EP" if span_scope == 0 else " saja", n_epep))
        if n_dup_span:
            rep.append("  Rentang ganda (garis jalur bertumpuk) diabaikan: %d" % n_dup_span)
        rep.append("  > %.0f m (CEK)       : %d" % (span_max, long_n))
        # 3.15.33: regulasi daerah 50 m hanya untuk kota yang Perwal-nya membatasi 50 m (peringatan, bukan reject)
        def _maj_kol(*names_):
            i_ = self._pick(headers, list(names_), "\x00") if headers else None
            cnt_ = Counter()
            for r_, _p in data:
                v_ = str(r_[i_] or "").strip() if i_ is not None and i_ < len(r_) else ""
                if v_ and v_ != "-":
                    cnt_[v_] += 1
            return cnt_.most_common(1)[0][0] if cnt_ else ""
        try:
            kota_reg = _maj_kol("CITY", "KOTA")
            perwal_reg = ("regulasi daerah pilihan reviewer" if opt.get("span_reg_mode", 0) == 1 else
                          perwal_span_50(kota_reg, _maj_kol("DISTRICT", "KECAMATAN")))
        except Exception as e:
            _log.note(e)
            kota_reg, perwal_reg = "", None
        if perwal_reg:
            rep.append("  %.0f-%.0f m (PERINGATAN %s, bukan alasan reject): %d" % (span_reg, span_max, perwal_reg, n_reg))
        if n_low6:
            rep.append("  Info: %d rentang antar tiang 6 m -> kabel tengah bentang < %.1f m (tinggi klem +-%.1f m): hanya untuk "
                       "gang/jalan kecil; crossing jalan raya pakai tiang 9 m (Permen PU 20/2010; Perwal Pekalongan 34/2025). "
                       "Tiang 6 m di luar daftar tinggi tiang 7/8/9 m pedoman infrastruktur bersama Kominfo: pastikan disetujui pemda"
                       % (n_low6, clear_road, attach_height(6.0, embed_frac)))

        # ===== 3.13.0: INTEGRITAS JALUR - satu jaringan kabel utuh yang ditumpu tiang =====
        # Rentang di atas hanya menilai bagian yang KEDUA ujungnya tiang. Bagian jalur yang berujung di titik tanpa tiang
        # (ujung jalur, percabangan) atau tidak punya tiang sama sekali dulu tidak pernah diukur sepanjang jalurnya
        # (review Suka Karya 2026: RT 18 ujung jalur 72 m garis lurus dari tiang = 280 m kabel sepanjang jalur), dan jalur
        # yang terputus dari jaringan tidak terdeteksi. Dasar & batas: integritas_jalur.py, DASAR_ATURAN.md bagian 3.13.0.
        integ_n = {"tanpa": 0, "putus": 0, "silang": 0, "tumpuk": 0, "tumpuk_m": 0.0}
        integ_geo = {}          # nomor komponen terputus -> titik-titik jalurnya (dinilai ulang dengan jalur cluster saudara)
        integ_comp_of = {}      # indeks tiang -> nomor komponen jalur (1 = terpanjang) untuk cek jangkauan colo
        integ_sib_ok = set()    # nomor komponen yang tersambung lewat jalur cluster saudara 1 PIC
        if route_int:
            qc_before_int_, n_reg_before_ = list(qc), n_reg
            try:
                _kxi, _kyi = _geo.m_per_deg(_lat_c)

                def _mi(q):
                    return (q.x() * _kxi, q.y() * _kyi)

                def _qi(xy):
                    return QgsPointXY(xy[0] / _kxi, xy[1] / _kyi)
                spans_m = [(ka, kb, L, [_mi(q) for q in pts]) for ka, kb, L, pts in spans]
                deg_ = {k: len(set(v)) for k, v in xadj.items()}       # tetangga berbeda (lihat analisa simpul)
                pk_ = {i_: kinds[i_] for i_ in range(len(poles))}

                def _nm(k):
                    if k is None:
                        return "ujung jalur"
                    if k[0] == "P":
                        return names[k[1]] or "tiang"
                    return "ujung jalur" if deg_.get(k, 0) == 1 else "percabangan"
                # --- a. bagian jalur tanpa tiang, diukur sepanjang jalur ---
                for pc_ in _integ.pieces(spans_m, deg_):
                    for ev_ in _integ.evaluate_piece(pc_, spans_m, pk_):
                        Lp_ = ev_["panjang"]
                        line_ = [_qi(p_) for p_ in ev_["xy"]] or None
                        mid_ = line_mid(line_) if line_ else _kpt(next(iter(pc_["leaves"] or pc_["junctions"])))
                        if ev_["tipe"] == "tanpa_tiang":
                            if Lp_ < 1.0:
                                continue
                            integ_n["tanpa"] += 1
                            qc.append((mid_, "JALUR_TANPA_TIANG",
                                       "Jalur tanpa tiang: %.1f m kabel tanpa satu pun tiang (%d ujung, %d percabangan; "
                                       "tidak tersambung ke tiang mana pun). Kabel harus ditumpu tiang <= %.0f m: tambahkan "
                                       "tiang di jalur ini atau hapus garis jalurnya" % (
                                           Lp_, len(pc_["leaves"]), len(pc_["junctions"]), span_max),
                                       line_, round(Lp_, 1), span_max))
                        elif Lp_ > span_max:
                            integ_n["tanpa"] += 1
                            if ev_["tipe"] == "ujung":
                                desc_ = ("%s - ujung jalur: %.1f m kabel sepanjang jalur dari tiang terakhir sampai ujung "
                                         "jalur tanpa tiang (> %.0f m)" % (_nm(ev_["ujung_a"]), Lp_, span_max))
                            else:
                                desc_ = ("%s - %s: rentang %.1f m sepanjang jalur lewat percabangan tanpa tiang (> %.0f m)"
                                         % (_nm(ev_["ujung_a"]), _nm(ev_["ujung_b"]), Lp_, span_max))
                            qc.append((mid_, "JALUR_TANPA_TIANG",
                                       "%s; sisipkan tiang tiap <= %.0f m%s" % (
                                           desc_, span_max,
                                           " dan tiang tambat akhir di ujung" if ev_["tipe"] == "ujung" else
                                           " dan tiang di percabangan"), line_, round(Lp_, 1), span_max))
                        elif ev_["tipe"] == "antartiang" and Lp_ > span_reg:
                            n_reg += 1
                            qc.append((mid_, "INFO_RENTANG_REGULASI",
                                       "%s - %s: rentang %.1f m sepanjang jalur lewat percabangan tanpa tiang, di atas batas "
                                       "regulasi daerah %.0f m tetapi <= %.0f m Handbook: perlu justifikasi/izin pemda" % (
                                           _nm(ev_["ujung_a"]), _nm(ev_["ujung_b"]), Lp_, span_reg, span_max),
                                       line_, round(Lp_, 1), span_reg))
                        if ev_["tipe"] == "ujung":
                            # ujung jalur: tambahkan panjang SEPANJANG JALUR ke keterangan temuan ujung jalur (nilai tetap)
                            lf_ = _kpt(ev_["ujung_b"])
                            for i_q, it_ in enumerate(qc):
                                if it_[1] == "UJUNG_JALUR_TANPA_TIANG" and abs(it_[0].x() - lf_.x()) < 1e-9 \
                                        and abs(it_[0].y() - lf_.y()) < 1e-9 and "sepanjang jalur" not in it_[2]:
                                    qc[i_q] = (it_[0], it_[1], it_[2] + "; %.1f m sepanjang jalur dari tiang %s" % (
                                        Lp_, _nm(ev_["ujung_a"]))) + tuple(it_[3:])
                # --- b. jalur terputus dari jaringan cluster ---
                comps_ = _integ.components(spans_m)
                for ci0_, cp0_ in enumerate(comps_, 1):
                    for k0_ in cp0_["poles"]:
                        integ_comp_of.setdefault(k0_[1], ci0_)
                if len(comps_) > 1:
                    n_fdt_ = int(opt.get("prof", {}).get("fdt_cap") or 0)
                    multi_ = bool(n_fdt_) and len(data) > n_fdt_
                    for ci_, cp_ in enumerate(comps_[1:], 2):
                        others_ = [c_ for c_ in comps_ if c_ is not cp_]
                        gap_, at_ = min((_integ.comp_gap(spans_m, cp_, c_) for c_ in others_), key=lambda t: t[0])
                        if gap_ <= snap_m:
                            continue     # celah gambar <= snap: ujungnya sudah dinilai sebagai ujung jalur/percabangan
                        if not cp_["poles"]:
                            continue     # tanpa tiang sama sekali: sudah JALUR_TANPA_TIANG
                        xy_ = [p_ for i_ in cp_["spans"] for p_ in spans_m[i_][3]]
                        integ_geo[ci_] = xy_
                        integ_n["putus"] += 1
                        ln_best_ = max(cp_["spans"], key=lambda i_: spans_m[i_][2])
                        qc.append((_qi(at_) if at_ else _qi(xy_[0]),
                                   "WARN_JALUR_TERPUTUS" if multi_ else "JALUR_TERPUTUS",
                                   "Jalur terputus #%d: %.1f m jalur (%d tiang) tidak tersambung ke jaringan jalur cluster ini "
                                   "(celah terdekat %.1f m > snap %.0f m)%s. Sambungkan garis jalur di tiang, atau jelaskan "
                                   "sumber serat bagian ini" % (
                                       ci_, cp_["length"], len(cp_["poles"]), gap_, snap_m,
                                       "; cluster > 1 FDT (%d HP > %d): pastikan tiap bagian jalur punya FDT" % (
                                           len(data), n_fdt_) if multi_ else ""),
                                   [_qi(p_) for p_ in spans_m[ln_best_][3]], round(gap_, 1), snap_m))
                # --- c. garis jalur bersilang / menempel tanpa simpul ---
                segs_m = [(ka, kb, _mi(a_), _mi(b_)) for ka, kb, _L, a_, b_ in seg_list]
                pxy_ = [_mi(q) for q in poles]
                leaf_ = {k for k, v in deg_.items() if k[0] == "X" and v == 1}
                tjun_ = {}          # ujung jalur yang menempel di garis lain = percabangan tanpa simpul -> (jarak, sudut)
                for x_ in _integ.crossings(segs_m):
                    dpole_ = min((_m.hypot(x_["x"] - p_[0], x_["y"] - p_[1]) for p_ in pxy_), default=1e9)
                    if dpole_ <= snap_m:
                        continue          # bersilang di tiang (<= snap): kabel bertemu di tiang
                    lk_ = [(dd_, k_) for dd_, k_ in x_["ujung"] if k_ in leaf_ and dd_ <= POLE_ON_LINE_M]
                    if lk_:
                        dd_, k_ = min(lk_)
                        tjun_[k_] = (dd_, x_["sudut"], "melewati")
                        continue
                    integ_n["silang"] += 1
                    c_ = _qi((x_["x"], x_["y"]))
                    qi_, d_ = nearest_idx(c_)
                    if x_["singgung"]:
                        # titik sudut satu garis diletakkan tepat (<= 0,5 m) di garis lain = sambungan yang dimaksudkan
                        # tetapi tidak disatukan di simpul: percabangan tanpa tiang
                        qc.append((c_, "WARN_SIMPANG_TANPA_TIANG",
                                   "Percabangan tanpa simpul: titik sudut garis jalur menempel di garis jalur lain (sudut %.0f "
                                   "derajat) tanpa tiang (tiang terdekat %s %.1f m); pasang tiang di titik sambung dan "
                                   "sambungkan garisnya di tiang" % (x_["sudut"], names[qi_] or "", d_), None, 3, 2))
                        continue
                    qc.append((c_, "WARN_JALUR_BERSILANG_TANPA_TIANG",
                               "Garis jalur menyilang garis jalur lain tanpa simpul/tiang (sudut %.0f derajat, tiang terdekat %s "
                               "%.1f m): bila percabangan, pasang tiang di titik ini dan sambungkan garisnya; bila dua kabel "
                               "terpisah, pastikan keduanya ditumpu tiang" % (x_["sudut"], names[qi_] or "", d_),
                               None, round(d_, 1), snap_m))
                # ujung jalur <= 3 m dari garis jalur lain tanpa menyentuh (tidak disambung di simpul)
                for k_, dd_ in _integ.leaf_near_lines(segs_m, leaf_, POLE_ON_LINE_M).items():
                    if k_ not in tjun_:
                        tjun_[k_] = (dd_, None, "berjarak")
                for k_, (dd_, ang_, how_) in sorted(tjun_.items()):
                    lf_ = _kpt(k_)
                    qi_, d_ = nearest_idx(lf_)
                    if d_ <= snap_m:
                        continue
                    integ_n["silang"] += 1
                    txt_ = ("Percabangan tanpa simpul: ujung garis jalur %s %.1f m %s garis jalur lain (tidak disambung di "
                            "simpul) tanpa tiang (tiang terdekat %s %.1f m); pasang tiang di titik sambung dan sambungkan "
                            "garisnya di tiang" % ("melewati" if how_ == "melewati" else "berhenti", dd_,
                                                   "dari titik potong dengan" if how_ == "melewati" else "dari",
                                                   names[qi_] or "", d_))
                    for i_q, it_ in enumerate(qc):
                        if it_[1] == "UJUNG_JALUR_TANPA_TIANG" and abs(it_[0].x() - lf_.x()) < 1e-9 \
                                and abs(it_[0].y() - lf_.y()) < 1e-9:
                            qc[i_q] = (it_[0], "WARN_SIMPANG_TANPA_TIANG", txt_, None, 3, 2)
                            break
                    else:
                        qc.append((lf_, "WARN_SIMPANG_TANPA_TIANG", txt_, None, 3, 2))
                # --- d. garis jalur bertumpuk (digambar dua kali / bolak-balik di jalur yang sama) ---
                tum_ = [o_ for o_ in _integ.merge_overlaps(_integ.overlaps(segs_m)) if o_["panjang"] >= hp_tol]
                for o_ in tum_:
                    integ_n["tumpuk"] += 1
                    integ_n["tumpuk_m"] += o_["panjang"]
                    ln_o_ = [_qi(p_) for p_ in o_["xy"]]
                    qc.append((line_mid(ln_o_), "WARN_JALUR_BERTUMPUK",
                               "Garis jalur bertumpuk %.1f m (digambar dua kali / bolak-balik di jalur yang sama): panjang "
                               "kabel BOQ terhitung ganda. Satu jalur fisik = satu garis; bila memang dua kabel, sebutkan "
                               "di desain" % o_["panjang"], ln_o_, round(o_["panjang"], 1), hp_tol))
                rep.append("")
                rep.append("INTEGRITAS JALUR (3.13.0: satu jaringan kabel utuh yang ditumpu tiang)")
                rep.append("  Komponen jalur tersambung : %d%s" % (len(comps_), "" if len(comps_) == 1 else
                                                                  " (%d terputus > snap %.0f m)" % (integ_n["putus"], snap_m)))
                rep.append("  Bagian jalur tanpa tiang > %.0f m (sepanjang jalur, termasuk ujung/percabangan): %d"
                           % (span_max, integ_n["tanpa"]))
                rep.append("  Garis bersilang/menempel tanpa simpul/tiang: %d" % integ_n["silang"])
                if integ_n["tumpuk"]:
                    rep.append("  Garis bertumpuk: %d bentangan, %.0f m (panjang jalur tanpa tumpukan +-%.0f m)"
                               % (integ_n["tumpuk"], integ_n["tumpuk_m"], total - integ_n["tumpuk_m"]))
            except Exception as e_int:
                qc[:] = qc_before_int_
                n_reg = n_reg_before_
                _log.note(e_int)
                rep.append("  ! Cek integritas jalur dilewati (galat: %s)" % str(e_int)[:120])

        # Tiang nganggur: NP tidak boleh (tinjau/hapus); EP boleh (tiang pihak lain/cadangan rute) -> hanya info.
        # Koordinat (tikor) ditulis di keterangan agar tim lapangan langsung bisa menuju titiknya.
        idle = [(i_, p, nm_) for i_, (p, nm_) in enumerate(zip(poles, names))
                if (round(p.x(), 7), round(p.y(), 7)) not in touched]
        for i_, p, nm_ in idle:
            if kinds[i_] == "existing":
                qc.append((p, "INFO_TIANG_EP_NGANGGUR", "%s (EP) tidak dilewati jalur - boleh (tiang existing); tikor %.6f, %.6f"
                           % (nm_, p.y(), p.x())))
            else:
                qc.append((p, "TIANG_NGANGGUR", "%s tidak dilewati jalur (pole nganggur); tikor %.6f, %.6f"
                           % (nm_, p.y(), p.x())))
        far, far_list = 0, []
        serve = {}          # tiang -> daftar HP yang tiang terdekatnya tiang ini
        # Akses rumah lewat jalur survei (akses.py): rumah jauh dari jalur mana pun = akses masuk perlu dicek; jarak
        # tiang -> rumah lewat jalur > batas walau garis lurusnya di bawah batas = drop sebenarnya lebih panjang.
        access_max = float(qcp("hp_access_max_m", 40.0))
        via_margin = 5.0          # galat GPS ponsel di langit terbuka 4,9 m (GPS.gov): selisih kecil bukan temuan
        _ak = None
        try:
            from . import akses as _akses_mod
        except ImportError:
            import akses as _akses_mod
        try:
            _kx_a, _ky_a = _geo.m_per_deg(_lat_c)

            def _m(q):
                return (q.x() * _kx_a, q.y() * _ky_a)
            # 3.15.55 (kajian TEGAL PECABEAN RW 03, 16 Des 2026): tiang yang berdiri di tengah garis jalur (on_line, sama
            # dengan pemecahan rentang tiang di atas) juga menjadi simpul graf akses. Dulu ruasnya tidak dipecah, jadi drop
            # diukur dari tiang di ujung ruas (H00060: 90.8 m dari NP-03) padahal NP-02 berdiri di jalur itu.
            seg_ak_ = []
            for ka, kb, _L, a_, b_ in seg_list:
                pa_, pb_ = _m(a_), _m(b_)
                dx_, dy_ = pb_[0] - pa_[0], pb_[1] - pa_[1]
                ll_ = dx_ * dx_ + dy_ * dy_
                cut_ = []
                if ll_ > 0:
                    L_s = ll_ ** 0.5
                    for qi_ in on_line:
                        if ("P", qi_) in (ka, kb):
                            continue
                        q_ = _m(poles[qi_])
                        t_ = ((q_[0] - pa_[0]) * dx_ + (q_[1] - pa_[1]) * dy_) / ll_
                        if not (1.0 / L_s < t_ < 1.0 - 1.0 / L_s):
                            continue
                        f_ = (pa_[0] + t_ * dx_, pa_[1] + t_ * dy_)     # simpul di garis: bentuk jalur tidak berubah
                        if ((q_[0] - f_[0]) ** 2 + (q_[1] - f_[1]) ** 2) ** 0.5 <= POLE_ON_LINE_M:
                            cut_.append((t_, qi_, f_))
                prev_k, prev_p = ka, pa_
                for t_, qi_, q_ in sorted(cut_):
                    seg_ak_.append((prev_k, ("P", qi_), prev_p, q_))
                    prev_k, prev_p = ("P", qi_), q_
                seg_ak_.append((prev_k, kb, prev_p, pb_))
            _ak = _akses_mod.Akses(seg_ak_, [("P", i_) for i_ in range(len(poles))])
        except Exception as _e:
            _log.note(_e)
            _ak = None
        # 3.15.48 (kajian TOMOHON KAKASKASEN DUA, 12 Des 2026): panjang drop = tarikan terpendek dari tiang yang tidak
        # melintas bangunan lain (denah bangunan OpenStreetMap, drop_bebas.py), bukan jalur siku. Data bangunan diambil
        # sekali per cluster, hanya bila ada HP yang lewat jalur > batas.
        try:
            from . import drop_bebas as _dbb
        except ImportError:
            import drop_bebas as _dbb
        _bld_st = {}

        try:
            from . import overture as _bov
        except ImportError:
            import overture as _bov

        def _bld_cek_(bl_):
            bo_ = _dbb.Bangunan([[(x_ * _kx_a, y_ * _ky_a) for x_, y_ in b_["pts"]] for b_ in bl_])
            return bo_, _dbb.cakupan(bo_, [_m(p_) for _r_, p_ in data])

        def _bld_set_(bl_, src_b, cdir_b, bb_b):
            # cadangan OSM (Overture tidak terjangkau / belum lengkap): dipakai hanya bila >= 50 % rumah HP terpetakan
            bl_ = list(bl_ or [])
            bo_, ck_ = _bld_cek_(bl_) if bl_ else (None, 0.0)
            ov_ck_, ov_src_ = _bld_st.get("ov", (0.0, ""))
            if ck_ < _dbb.CAKUP_MIN:
                _bld_st["src"] = ("denah bangunan belum lengkap di wilayah ini (rumah HP terpetakan: Overture %.0f %%, "
                                  "OSM %.0f %%; %s; %s)" % (100 * ov_ck_, 100 * ck_, ov_src_ or "Overture tidak dicoba",
                                                           src_b or "OSM tidak tersedia"))
                return None
            _bld_st["v"] = bo_
            _bld_st["src"] = ("%d bangunan, %.0f %% rumah HP terpetakan, %s (cadangan: %s)"
                              % (len(bl_), 100 * ck_, src_b, ov_src_ or "Overture tidak dicoba"))
            return bo_

        def _bld_get_():
            # 3.15.49 (kajian BANYUMAS PERUMNAS TELUK & CIANJUR MUKA RW 05, 14 Des 2026). Sumber UTAMA = denah Overture Maps
            # (bangunan OSM + Microsoft + Google Open Buildings, konflasi tanpa poligon ganda; ubin +-0,7 MB, Python murni):
            # data dan hasil IDENTIK di plugin QGIS, Simpul dan Seranta Web, dan lebih lengkap dari OSM saja (Banyumas 90 %
            # vs 79 % rumah HP terpetakan). Cadangan bila Overture tidak terjangkau: paket OSM lokal -> server Overpass.
            # Denah hanya dipakai bila >= 50 % rumah HP cluster terpetakan; selain itu peringatan cek manual (bukan reject).
            if "v" in _bld_st:
                return _bld_st["v"]
            _bld_st["v"], _bld_st["src"] = None, "tidak dicek"
            try:
                xs_b = [p_.x() for _r_, p_ in data] + [q_.x() for q_ in poles]
                ys_b = [p_.y() for _r_, p_ in data] + [q_.y() for q_ in poles]
                bb_b = (min(xs_b) - 0.002, min(ys_b) - 0.002, max(xs_b) + 0.002, max(ys_b) + 0.002)
                try:
                    cdir_b = _cache_root()
                except Exception as e_cr:
                    _log.note(e_cr)
                    cdir_b = None
                feedback.setProgressText("Denah bangunan Overture Maps (panjang drop yang tidak melintas rumah lain; "
                                         "sekali per wilayah, +-3 detik per 2,4 km)")
                ov_, src_v = None, ""
                try:
                    ov_, src_v = _bov.load(cdir_b, bb_b, cari_lain=[funnel_dir] if funnel_dir else [])
                except Exception as e_ov:
                    _log.note(e_ov)
                    src_v = "denah Overture: %s" % str(e_ov)[:100]
                if ov_:
                    bo_v, ck_v = _bld_cek_(ov_)
                    _bld_st["ov"] = (ck_v, src_v)
                    if ck_v >= _dbb.CAKUP_MIN:
                        _bld_st["v"] = bo_v
                        _bld_st["src"] = "%d bangunan, %.0f %% rumah HP terpetakan, %s" % (len(ov_), 100 * ck_v, src_v)
                        return bo_v
                else:
                    _bld_st["ov"] = (0.0, src_v or "denah Overture kosong di wilayah ini")
                feedback.setProgressText("Denah bangunan OpenStreetMap (cadangan)")
                # cadangan: paket offline lokal (dari .osm.pbf, < 1 s) -> cache/server Overpass -> antrean ekstrak
                bl_ = None
                try:
                    bl_, src_b = _dbb.load_paket(cdir_b, bb_b)
                except Exception as e_pk:
                    _log.note(e_pk)
                    bl_ = None
                if bl_:
                    return _bld_set_(bl_, src_b, cdir_b, bb_b)
                # tunggu server paling lama 10 detik (sekali per wilayah; berikutnya dari cache 30 hari; gagal = tidak
                # dicoba lagi 30 menit) dan terpisah dari pemutus sirkuit jalan/rel/gang: data bangunan tidak boleh
                # memperlambat atau mengubah cek lain
                bl_, src_b = _osm.fetch(bb_b, cdir_b, feedback, prefix="osm_bangunan", query=_dbb.query,
                                        parser=_dbb.parse, keep=_dbb.keep, limit_s=10.0, isolate=True)
                if not bl_:
                    src_o_ = str(src_b)[:160] if bl_ is None else "OpenStreetMap belum memetakan bangunan di wilayah ini"
                _bld_set_(bl_, src_b if bl_ else src_o_, cdir_b, bb_b)
                if not bl_:
                    if bl_ is None:
                        # server gagal: wilayah dicatat; bila ada .osm.pbf, paket bangunan diekstrak di latar belakang
                        # QGIS setelah jendela Survey QC ditutup -> run berikutnya akurat tanpa server
                        try:
                            _dbb.antre(cdir_b, bb_b)
                        except Exception as e_an:
                            _log.note(e_an)
            except Exception as e_bl:
                _log.note(e_bl)
                _bld_st["src"] = "galat: %s" % str(e_bl)[:100]
            return _bld_st["v"]
        own_pole_m_ = {("P", i_): _m(q_) for i_, q_ in enumerate(poles)} if _ak is not None else {}
        n_deep = n_via = n_via_ok = n_via_cek_ = 0
        via_ok_l_ = []
        for k_, (r, p) in enumerate(data):
            qi, d = nearest_idx(p)
            serve.setdefault(qi, []).append(p)
            hid_ = r[iid] if iid is not None else "HP %d" % (k_ + 1)
            if d > hp_max:
                far += 1
                far_list.append((d, hid_, names[qi]))
                qc.append((p, "HP_JAUH_DARI_TIANG",
                           "%s (baris %d HPDB): %.1f m ke tiang terdekat %s (batas %.0f m); tikor %.6f, %.6f"
                           % (hid_, meta[k_][0], d, names[qi], hp_max, p.y(), p.x()), None, round(d, 1), hp_max))
            if _ak is None:
                continue
            acc = _ak.access(_m(p))
            if acc is None:
                continue
            h_, via_, pk_ = acc
            if h_ > access_max:
                n_deep += 1
                qc.append((p, "INFO_HP_AKSES_DALAM",
                           "%s (baris %d HPDB): %.0f m dari jalur survei terdekat (> %.0f m) - rumah di belakang rumah lain? "
                           "Cek akses masuk drop (gang / izin melintas pekarangan) di lapangan atau street view; "
                           "tikor %.6f, %.6f" % (hid_, meta[k_][0], h_, access_max, p.y(), p.x()),
                           None, round(h_, 1), access_max))
            if d <= hp_max and via_ is not None and via_ > hp_max:
                # 3.15.47: alasan reject (dulu WARN_). 3.15.48: panjang = drop terpendek yang tidak melintas bangunan
                # lain; batas tegas 50 m (sama dengan garis lurus). Tanpa data bangunan: aturan 3.15.47 (> batas + 5 m).
                bld_ = _bld_get_()
                L_, pk2_, how_, rb_ = via_, pk_, "jalur siku", None
                if bld_ is not None:
                    try:
                        res_ = _dbb.ukur(_ak, own_pole_m_, _m(p), bld_, via_)
                    except Exception as e_db:
                        _log.note(e_db)
                        res_ = None
                    if res_ is not None:
                        L_, pk2_, how_, rb_ = res_[0], res_[1], ("garis lurus" if res_[2] == "lurus" else res_[2]), res_[3]
                    else:
                        how_ = "jalur siku; tarikan serong melintas rumah lain"
                    thr_ = hp_max
                else:
                    # 3.15.49 (kajian 14 Des 2026: tanpa denah, 22 dari 30 temuan jalur siku di 2 cluster nyata keliru -
                    # drop sebenarnya 15-48 m): jalur siku hanya menyusuri satu ruas jalur terdekat, jadi bukan ukuran
                    # pasti -> peringatan 'cek manual', bukan alasan reject
                    how_ = "jalur siku; denah bangunan tidak tersedia, cek manual"
                    thr_ = hp_max + via_margin
                if L_ <= thr_:
                    n_via_ok += 1
                    via_ok_l_.append("%s %.1f m (%s)" % (hid_, L_, how_))
                    continue
                n_via += 1
                pn_ = names[pk2_[1]] if pk2_ and pk2_[0] == "P" else "tiang"
                ln_ = None
                if pk2_ and pk2_[0] == "P":
                    pq_ = poles[pk2_[1]]
                    ln_ = [p] + ([QgsPointXY(rb_[0] / _kx_a, rb_[1] / _ky_a)] if rb_ else []) + [pq_]
                if bld_ is None:
                    n_via -= 1          # dihitung di atas; ini bukan temuan reject
                    n_via_cek_ += 1
                    qc.append((p, "WARN_HP_JAUH_LEWAT_JALUR",
                               "%s (baris %d HPDB): lurus %.0f m ke %s; menyusuri jalur %.1f m dari %s (perkiraan kasar, "
                               "%s). Bukan alasan reject: cek manual di citra apakah tarikan dari %s melintas rumah lain; "
                               "tikor %.6f, %.6f" % (hid_, meta[k_][0], d, names[qi], L_, pn_, _bld_st.get("src", "-")[:90],
                                                     names[qi], p.y(), p.x()), ln_, round(L_, 1), hp_max))
                    continue
                qc.append((p, "HP_JAUH_LEWAT_JALUR",
                           "%s (baris %d HPDB): lurus %.0f m ke %s, drop tanpa melintas rumah lain %.1f m dari %s "
                           "(%s; batas %.0f m); tikor %.6f, %.6f"
                           % (hid_, meta[k_][0], d, names[qi], L_, pn_, how_, hp_max, p.y(), p.x()),
                           ln_, round(L_, 1), hp_max))
        if n_via or n_via_ok or n_via_cek_:
            rep.append("  Drop lewat jalur (3.15.48, tarikan terpendek bebas bangunan): %d HP > batas, %d HP jalur siku > %.0f m "
                       "tetapi drop sebenarnya dalam batas%s; denah bangunan: %s" % (
                           n_via, n_via_ok, hp_max,
                           ("; %d HP perlu cek manual (jalur siku > %.0f m, tanpa denah bangunan tidak bisa dipastikan; "
                            "bukan alasan reject)" % (n_via_cek_, hp_max + via_margin)) if n_via_cek_ else "",
                           _bld_st.get("src", "tidak diperlukan")))
            if via_ok_l_:
                rep.append("    tidak dijadikan temuan: " + "; ".join(via_ok_l_))

        # ===== 3.15.10: akses drop lewat JALAN DEPAN rumah (akses_drop.py; jalan lokal OpenStreetMap) =====
        # Masukan reviewer 25 Nov 2026 (Procot RW 02, ?-47 & APOTIK ANANDA): rumah menghadap jalan tanpa jalur/tiang, tiang
        # terdekat di jalan lain < 50 m garis lurus tetapi melintas rumah/pekarangan lain -> drop sebenarnya lewat jalan
        # depan > 50 m. Berlaku sama di semua wilayah (jaringan jalan OSM semua kelas).
        gang_osm_keys_ = set()
        # 3.15.36 (arahan pengguna 'UPDATE SERANTA' 9 Des 2026): temuan HP_DROP_LEWAT_JALAN_DEPAN / WARN_ TIDAK DIPAKAI
        # LAGI (AKSES_DROP_AKTIF). Analisis jalan lokal tetap jalan karena aturan lain memakainya (WARN_GANG_PERLU_TIANG,
        # INFO_HP_AKSES_DALAM, WARN_HP_JAUH_LEWAT_JALUR, tiang saudara 1 PIC) - hasil aturan lain itu tidak berubah.
        if data and poles and bool(qcp("osm_akses_drop", True)):
            qc_before_ad_ = list(qc)
            try:
                try:
                    from . import akses_drop as _adrop
                except ImportError:
                    import akses_drop as _adrop
                xs_a = [p_.x() for _r_, p_ in data] + [q_.x() for q_ in poles]
                ys_a = [p_.y() for _r_, p_ in data] + [q_.y() for q_ in poles]
                bb_a = (min(xs_a) - 0.002, min(ys_a) - 0.002, max(xs_a) + 0.002, max(ys_a) + 0.002)
                try:
                    cdir_a = _cache_root()
                except Exception:
                    cdir_a = None
                feedback.setProgressText("Jalan lokal (akses drop rumah lewat jalan depan)")
                # 3.15.49: sumber UTAMA = jalan Overture Maps (turunan OpenStreetMap, semua kelas sampai gang/setapak; ubin
                # +-1 MB, Python murni) -> data & hasil SAMA di plugin QGIS, Simpul dan Seranta Web, tidak bergantung
                # server Overpass yang sering menolak. Cadangan: paket offline (.osm.pbf) -> cache -> server -> cache lama
                rl_, pk_name_, src_a = None, "", ""
                try:
                    try:
                        from . import overture as _ovj
                    except ImportError:
                        import overture as _ovj
                    rl_, src_ov_ = _ovj.load_jalan(cdir_a, bb_a, cari_lain=[funnel_dir] if funnel_dir else [])
                    if rl_:
                        src_a = src_ov_
                    else:
                        rl_ = None
                except Exception as e_ovj:
                    _log.note(e_ovj)
                    rl_ = None
                if rl_ is None:
                    try:
                        rl_, pk_name_ = _adrop.load_paket(_adrop.find_paket(funnel_dir, cdir_a, feedback), bb_a)
                    except Exception as e_pk:
                        _log.note(e_pk)
                        rl_ = None
                if not src_a and rl_ is not None:
                    m_pk = re.search(r"_(\d{9,11})\.gpkg$", pk_name_)
                    src_a = "paket offline OpenStreetMap%s" % (
                        (" (berkas .pbf %s)" % _dt.datetime.fromtimestamp(int(m_pk.group(1))).strftime("%d-%m-%Y"))
                        if m_pk else "")
                elif not src_a:
                    rl_, src_a = _osm.fetch(bb_a, cdir_a, feedback, prefix="osm_lokal", query=_adrop.local_query,
                                            parser=_adrop.parse_local, keep=_adrop.keep_local)
                if rl_ is None or not rl_:
                    rep.append("  ! Jalan lokal OpenStreetMap (gang perlu tiang, akses dalam): TIDAK DICEK - %s. Unduh data jalan offline sekali: menu Vector > "
                               "Seranta > Offline road data..." % (
                        str(src_a)[:200] if rl_ is None else "OpenStreetMap belum memuat jalan di wilayah ini"))
                else:
                    ak2_ = _adrop.Akses([r_["pts"] for r_ in rl_],
                                        [[(a_.x(), a_.y()), (b_.x(), b_.y())] for _ka, _kb, _L, a_, b_ in seg_list],
                                        [(names[i_], (q_.x(), q_.y())) for i_, q_ in enumerate(poles)],
                                        (bb_a[1] + bb_a[3]) / 2.0, (bb_a[0] + bb_a[2]) / 2.0)
                    n_err_ad = n_warn_ad = n_unk_ad = 0
                    gang_c_ = []
                    for k_, (r, p) in enumerate(data):
                        qi, d = nearest_idx(p)
                        if d > hp_max:
                            continue            # sudah HP_JAUH_DARI_TIANG
                        res_ = ak2_.drop((p.x(), p.y()))
                        if res_ is None:
                            n_unk_ad += 1
                            continue
                        if not res_["front_route"] and res_["L"] is not None and res_["L"] > _adrop.GANG_DROP_M:
                            gang_c_.append((k_, (p.x(), p.y()), res_))
                        if res_["front_route"] or res_["L"] is None or res_["L"] <= hp_max:
                            continue
                        hid_ = r[iid] if iid is not None else "HP %d" % (k_ + 1)
                        L_ = res_["L"]
                        err_ = L_ > hp_max + _adrop.GPS_MARGIN_M
                        code_ = "HP_DROP_LEWAT_JALAN_DEPAN" if err_ else "WARN_HP_DROP_LEWAT_JALAN_DEPAN"
                        if err_:
                            n_err_ad += 1
                            # temuan akses yang lebih lemah untuk rumah yang sama digantikan temuan ini - HANYA bila
                            # aturan ini aktif. 3.15.49: sejak aturan dicabut (3.15.36) penghapusan ini menghilangkan
                            # reject 'lewat jalur' yang sah tanpa pengganti, dan hasil QC jadi bergantung pada data jalan
                            # lokal (TOMOHON KAKASKASEN 2, HP 57: 61,6 m lewat jalur hilang dengan cache OSM lama)
                            if AKSES_DROP_AKTIF:
                                qc[:] = [q_ for q_ in qc if not (q_[0] == p and q_[1] in ("HP_JAUH_LEWAT_JALUR",
                                                                                           "INFO_HP_AKSES_DALAM"))]
                        else:
                            n_warn_ad += 1
                        if AKSES_DROP_AKTIF:
                          qc.append((p, code_,
                                   "%s (baris %d HPDB): rumah menghadap jalan TANPA jalur kabel/tiang. Tiang terdekat %s "
                                   "%.0f m garis lurus, tetapi garis itu melintas rumah/pekarangan lain; drop lewat jalan "
                                   "depan ke %s +-%.0f m (%s) > %.0f m. Tambah tiang/jalur di jalan depan rumah atau "
                                   "keluarkan HP%s; tikor %.6f, %.6f"
                                   % (hid_, meta[k_][0], names[qi], d, res_["pole"], L_, res_["how"], hp_max,
                                      "" if err_ else " (selisih <= %.0f m: ukur ulang / cek lapangan)" % _adrop.GPS_MARGIN_M,
                                      p.y(), p.x()), None, round(L_, 1), hp_max))
                    if AKSES_DROP_AKTIF:
                      rep.append("  Akses drop lewat jalan depan (jalan lokal %s): %d HP drop > %.0f m (reject), %d HP "
                               "%.0f-%.0f m (cek)%s" % (src_a.split(";")[0][:60], n_err_ad, hp_max + _adrop.GPS_MARGIN_M,
                                                        n_warn_ad, hp_max, hp_max + _adrop.GPS_MARGIN_M,
                                                        ("; %d HP jalan depannya belum ada di OSM (tidak dinilai)" % n_unk_ad)
                                                        if n_unk_ad else ""))
                    # 3.15.14: JALAN/GANG TANPA TIANG berisi >= 3 rumah yang drop-nya > 30 m (CIBURUY RW 02, 1 Des 2026)
                    # -> WARNING PENTING dengan usulan titik tiang (bukan reject: semua drop masih <= batas 50 m)
                    if bool(qcp("gang_perlu_tiang", True)):
                        n_gang = 0
                        for g_ in ak2_.gang_groups(gang_c_):
                            n_gang += 1
                            gang_osm_keys_.update(g_["keys"])
                            ks_ = sorted(g_["keys"], key=lambda k2_: meta[k2_][0])
                            hp_txt_ = ", ".join("%s (baris %d, %.0f m)" % (
                                data[k2_][0][iid] if iid is not None else "HP %d" % (k2_ + 1), meta[k2_][0],
                                dict(zip(g_["keys"], g_["L"]))[k2_]) for k2_ in ks_)
                            sx_, sy_ = g_["sug"]
                            big_ = len(ks_) >= GANG_REJECT_MIN_HP
                            qc.append((QgsPointXY(sx_, sy_), "GANG_TANPA_TIANG" if big_ else "WARN_GANG_PERLU_TIANG",
                                       ("" if big_ else "PENTING: ") +
                                       "%d HP menghadap jalan/gang yang TIDAK punya tiang/jalur: %s; drop dari tiang "
                                       "di jalan lain %.0f-%.0f m (> %.0f m, berjajar di atas jalan). Tambah tiang di jalan "
                                       "itu: usulan titik %.6f, %.6f (drop terjauh menjadi +-%.0f m; %.0f m dari tiang "
                                       "terdekat %s); tikor %.6f, %.6f"
                                       % (len(ks_), hp_txt_, min(g_["L"]), max(g_["L"]), _adrop.GANG_DROP_M, sy_, sx_,
                                          g_["sug_max"], g_["pole_d"] or 0, g_["pole"] or "-", sy_, sx_),
                                       None, round(max(g_["L"]), 1), _adrop.GANG_DROP_M))
                            rep.append("    gang %d: %d HP drop %s m -> usulan %.6f, %.6f drop terjauh %.0f m, %.0f m dari %s; "
                                       "cara %s" % (n_gang, len(ks_), "/".join("%.0f" % v for v in sorted(g_["L"])), sy_, sx_,
                                                    g_["sug_max"], g_["pole_d"] or 0, g_["pole"] or "-",
                                                    "/".join(sorted({r_["how"] for _k, _p, r_ in gang_c_
                                                                     if _k in g_["keys"]}))))
                        if n_gang:
                            rep.append("  ! Jalan/gang tanpa tiang (>= %d HP drop > %.0f m): %d lokasi - usulan titik tiang di "
                                       "QC_TEMUAN (GANG_TANPA_TIANG bila >= %d HP, selain itu WARN_GANG_PERLU_TIANG)" % (_adrop.GANG_MIN_HP, _adrop.GANG_DROP_M, n_gang, GANG_REJECT_MIN_HP))
            except Exception as e_ad:
                qc[:] = qc_before_ad_
                gang_osm_keys_.clear()
                _log.note(e_ad)
                rep.append("  ! Akses drop lewat jalan depan dilewati (galat: %s)" % str(e_ad)[:120])

        # ===== 3.15.19: GANG PANJANG TANPA TIANG (beberapa usulan tiang; tidak bergantung data jalan OSM) (KARAWANG PERUM GRIYA SINAR MAS, 3 Des 2026) =====
        # Perumahan baru: gang belum ada di OpenStreetMap, jalur kabel hanya di jalan keliling, tiang hanya di mulut gang ->
        # cek OSM di atas hanya mencatat gang yang selesai dengan SATU tiang (gang panjang dilewati). Pola dikenali dari geometri saja: rumah yang
        # > 30 m dari tiang terdekat (masih <= batas) DAN > 20 m dari jalur kabel mana pun (tidak menghadap jalur), saling
        # berdekatan <= 30 m, minimal 8 rumah dan >= 2 rumah > 35 m. Kalibrasi audit 26 cluster nyata + uji ketahanan:
        # hanya Griya Sinar Mas (5 kelompok 13-54 HP) dan satu kelompok 10 HP di Girian Atas L04 yang terkena; kelompok
        # kecil 3-5 rumah belakang (Slawi Kulon, Lambaro) tidak. Hasil = WARN_GANG_PERLU_TIANG (catatan penting di remarks)
        # dengan usulan titik tiang tengah gang sampai semua drop kelompok <= 30 m.
        if data and poles and seg_list and bool(qcp("gang_perlu_tiang", True)):
            try:
                import math as _mg
                lat0_g = sum(p_.y() for _r_, p_ in data) / len(data)
                kx_g = 111320.0 * _mg.cos(_mg.radians(lat0_g))
                ky_g = 110574.0

                def _gm(q):
                    return (q[0] * kx_g, q[1] * ky_g)

                P_g = [_gm((q_.x(), q_.y())) for q_ in poles]
                S_g = [(_gm((a_.x(), a_.y())), _gm((b_.x(), b_.y()))) for _ka, _kb, _L, a_, b_ in seg_list]

                def _sd(p, a, b):
                    vx, vy = b[0] - a[0], b[1] - a[1]
                    L2 = vx * vx + vy * vy
                    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / L2))
                    return _mg.hypot(p[0] - a[0] - t * vx, p[1] - a[1] - t * vy)

                def _np(p, extra):
                    return min(_mg.hypot(p[0] - q[0], p[1] - q[1]) for q in P_g + extra)
                # 3.15.58 (LHOKSEUMAWE): minimal 5 rumah (dulu 8); blok 5 rumah ?-291..?-295 drop 31-37 m terlewat
                G_DROP, G_ROUTE, G_LINK, G_MIN, G_FAR, G_MINFAR = 30.0, 20.0, 30.0, GANG_REJECT_MIN_HP, 35.0, 2
                cand_g = []
                for k_, (r, p) in enumerate(data):
                    if k_ in gang_osm_keys_:
                        continue
                    h_ = _gm((p.x(), p.y()))
                    dp_ = _np(h_, [])
                    if dp_ <= G_DROP or dp_ > hp_max:
                        continue
                    if min(_sd(h_, a, b) for a, b in S_g) > G_ROUTE:
                        cand_g.append((k_, h_, dp_))
                par_g = list(range(len(cand_g)))

                def _rt(i):
                    while par_g[i] != i:
                        par_g[i] = par_g[par_g[i]]
                        i = par_g[i]
                    return i
                for i in range(len(cand_g)):
                    for j in range(i + 1, len(cand_g)):
                        if _mg.hypot(cand_g[i][1][0] - cand_g[j][1][0], cand_g[i][1][1] - cand_g[j][1][1]) <= G_LINK:
                            par_g[_rt(i)] = _rt(j)
                grp_g = {}
                for i in range(len(cand_g)):
                    grp_g.setdefault(_rt(i), []).append(cand_g[i])
                new_g = []
                for g_ in grp_g.values():
                    if len(g_) < G_MIN or sum(1 for t in g_ if t[2] > G_FAR) < G_MINFAR:
                        continue
                    for _it in range(40):
                        far_ = sorted(((_np(t[1], [n_[0] for n_ in new_g]), t) for t in g_), key=lambda z: -z[0])
                        if far_[0][0] <= G_DROP:
                            break
                        seed_ = far_[0][1][1]
                        sub_ = [t for dd_, t in far_ if dd_ > G_DROP and _mg.hypot(t[1][0] - seed_[0], t[1][1] - seed_[1]) <= G_LINK]
                        cx_ = sum(t[1][0] for t in sub_) / len(sub_)
                        cy_ = sum(t[1][1] for t in sub_) / len(sub_)
                        new_g.append(((cx_, cy_), g_))
                n_gang2 = 0
                for (cx_, cy_), g_ in new_g:
                    others_ = [n_[0] for n_ in new_g if n_[0] != (cx_, cy_)]
                    serv_ = sorted((t for t in g_ if _mg.hypot(t[1][0] - cx_, t[1][1] - cy_) <= _np(t[1], others_) + 0.01),
                                   key=lambda t: meta[t[0]][0])
                    if not serv_:
                        continue
                    if len(g_) < 8 and len(serv_) < GANG_REJECT_MIN_HP:
                        # 3.15.58: kelompok 5-7 rumah (baru dinilai sejak ambang 8 -> 5) hanya dicatat bila satu usulan tiang
                        # melayani >= 5 rumah; potongan 1-4 rumah tidak dicatat (kelompok >= 8 rumah tetap seperti 3.15.57)
                        continue
                    n_gang2 += 1
                    pd_ = sorted((_mg.hypot(cx_ - q[0], cy_ - q[1]), names[i_]) for i_, q in enumerate(P_g))[0]
                    lon_, lat_ = cx_ / kx_g, cy_ / ky_g
                    hp_txt_ = ", ".join("%s (baris %d, %.0f m)" % (
                        data[t[0]][0][iid] if iid is not None else "HP %d" % (t[0] + 1), meta[t[0]][0], t[2]) for t in serv_[:8])
                    mx_ = max(t[2] for t in serv_)
                    sx_ = max(_mg.hypot(t[1][0] - cx_, t[1][1] - cy_) for t in serv_)
                    big_ = len(serv_) >= GANG_REJECT_MIN_HP
                    qc.append((QgsPointXY(lon_, lat_), "GANG_TANPA_TIANG" if big_ else "WARN_GANG_PERLU_TIANG",
                               ("" if big_ else "PENTING: ") + "%d HP di gang tanpa tiang/jalur (tiang hanya di mulut gang; drop panjang berjajar, satu "
                               "tiang tidak cukup): %s%s; drop dari tiang mulut gang %.0f-%.0f m (> %.0f m, berjajar di atas gang). Tambah "
                               "tiang di gang: usulan titik %.6f, %.6f (drop terjauh menjadi +-%.0f m; %.0f m dari tiang "
                               "terdekat %s; geser ke as gang di citra); tikor %.6f, %.6f"
                               % (len(serv_), hp_txt_, " dst." if len(serv_) > 8 else "", min(t[2] for t in serv_), mx_,
                                  G_DROP, lat_, lon_, sx_, pd_[0], pd_[1], lat_, lon_),
                               None, round(mx_, 1), G_DROP))
                    rep.append("    gang %d (pola mulut gang): %d HP drop %.0f-%.0f m -> usulan %.6f, %.6f drop terjauh %.0f m, "
                               "%.0f m dari %s" % (n_gang2, len(serv_), min(t[2] for t in serv_), mx_, lat_, lon_, sx_,
                                                   pd_[0], pd_[1]))
                if n_gang2:
                    rep.append("  ! Gang tanpa tiang (pola tiang hanya di mulut gang, >= %d HP drop > %.0f m, tidak menghadap "
                               "jalur): %d usulan tiang tengah gang - QC_TEMUAN (GANG_TANPA_TIANG = reject)" % (G_MIN, G_DROP, n_gang2))
            except Exception as e_g2:
                _log.note(e_g2)
                rep.append("  ! Cek gang tanpa tiang (tanpa data jalan) dilewati (galat: %s)" % str(e_g2)[:120])

        # ===== 3.15.73: TITIK HP YANG BUKAN BANGUNAN (kebun, lahan hijau, badan jalan) - titik_bangunan.py =====
        # Tidak mengubah temuan lain: data dan hasilnya berdiri sendiri.
        if data and bool(qcp("hp_bukan_bangunan", True)):
            try:
                try:
                    from . import titik_bangunan as _tbg
                except ImportError:
                    import titik_bangunan as _tbg
                feedback.setProgressText("Titik HP yang bukan bangunan (denah bangunan + citra satelit)")
                try:
                    cdir_t_ = _cache_root()
                except Exception as e_ct:
                    _log.note(e_ct)
                    cdir_t_ = None
                tb_, ket_t_ = _tbg.periksa([(p_.x(), p_.y()) for _r_, p_ in data], cdir_t_,
                                           [funnel_dir] if funnel_dir else [])
                for k_, jenis_, jb_, tgl_, tolak_ in tb_ or []:
                    r_, p_ = data[k_]
                    qc.append((p_, "HP_BUKAN_BANGUNAN" if tolak_ else "WARN_HP_BUKAN_BANGUNAN",
                               "%s%s (baris %d HPDB): titik di %s, bukan di bangunan (bangunan terdekat %s; citra satelit %s). "
                               "Geser ke rumah yang benar, atau hapus bila rumahnya tidak ada; tikor %.6f, %.6f"
                               % ("" if tolak_ else "PENTING: ", r_[iid] if iid is not None else "HP %d" % (k_ + 1), meta[k_][0],
                                  "kebun/lahan hijau" if jenis_ == "hijau" else "badan jalan",
                                  "%.0f m" % jb_ if jb_ < 50 else "> 50 m",
                                  "%s-%s-%s" % (tgl_[6:], tgl_[4:6], tgl_[:4]) if tgl_ else "tanpa tanggal", p_.y(), p_.x()),
                               None, round(jb_, 1), 10.0 if tolak_ else None))
                if tb_ is None:
                    rep.append("  Titik HP bukan bangunan: tidak dicek (%s)" % ket_t_)
                else:
                    n_h_ = sum(1 for x_ in tb_ if x_[1] == "hijau")
                    rep.append("  %sTitik HP bukan bangunan: %d dari %d HP (%d di kebun/lahan hijau, %d di badan jalan); %d alasan reject "
                               "(> 10 m dari bangunan, sekelilingnya tanaman, citra <= 18 bulan), sisanya catatan; %s"
                               % ("! " if tb_ else "", len(tb_), len(data), n_h_, len(tb_) - n_h_, sum(1 for x_ in tb_ if x_[4]), ket_t_))
            except Exception as e_tb:
                _log.note(e_tb)
                rep.append("  ! Cek titik HP bukan bangunan dilewati (galat: %s)" % str(e_tb)[:120])

        # ===== 3.15.75: ARAH DROP - pertanyaan 'ditarik dari tiang mana?' dan jawaban lapangan (arah_drop.py) =====
        # Berdiri sendiri, tidak mengubah temuan lain.
        if data and poles and bool(qcp("arah_drop", True)):
            qc_n_ad_ = len(qc)
            pesan_mitra_ = None
            try:
                try:
                    from . import arah_drop as _ard
                except ImportError:
                    import arah_drop as _ard
                i_no_ = _col("HOMEPASS_HOUSE_NUMBER", "HOMEPASS_ADDRESS_NUMBER", "HOMEPASS_ADDRES_NUMBER")
                i_bl_ = _col("HOMEPASS_ADDRESS_BLOCK")

                def _sel_(r_, i_):
                    return str(r_[i_] or "").strip() if i_ is not None and i_ < len(r_) else ""
                hp_d_ = [(p_.x(), p_.y(), _sel_(r_, i_no_) or (_sel_(r_, iid) if kmz_only else ""), _sel_(r_, i_bl_))
                         for r_, p_ in data]
                pl_d_ = [(q_.x(), q_.y()) for q_ in poles]
                brs_d_ = [meta[k_][0] for k_ in range(len(data))]
                sdk_d_, id_d_ = _ard.sidik(hp_d_, pl_d_), cluster_id_of(hpdb, outdir, cluster_kmz) or ""
                bk_d_ = _ard.berkas(outdir) or _ard.dari_unduhan(id_d_, sdk_d_)
                jw_d_, sl_d_ = _ard.baca_konfirmasi(bk_d_, hp_d_, brs_d_, pl_d_, [
                    (names[j_], orig_names[j_] if j_ < len(orig_names) else "") for j_ in range(len(poles))])
                for k_, j_, x_ in jw_d_:
                    if x_ > hp_max:
                        qc.append((data[k_][1], "HP_DROP_KONFIRMASI_JAUH",
                                   "%s rumah %s: menurut konfirmasi lapangan drop ditarik dari %s, jarak lurus %.1f m (> %.0f m). "
                                   "Tambah tiang di gang/jalan rumah itu atau tarik dari tiang yang <= %.0f m; tikor %.6f, %.6f"
                                   % (_hpname(k_), hp_d_[k_][2] or "-", names[j_], x_, hp_max, hp_max, hp_d_[k_][1], hp_d_[k_][0]),
                                   [data[k_][1], poles[j_]], round(x_, 1), hp_max))
                if sl_d_:
                    qc.append((data[0][1], "WARN_KONFIRMASI_DROP_TIDAK_COCOK",
                               "%d jawaban KONFIRMASI_DROP tidak bisa dipakai: %s" % (len(sl_d_), "; ".join(sl_d_[:5])),
                               None, None, None))
                sdh_ = {q_[0] for q_ in jw_d_}
                kd_d_ = [q_ for q_ in _ard.kandidat(hp_d_, pl_d_, hp_max) if q_[0] not in sdh_]
                for k_, j_, x_, t_, y_ in kd_d_:
                    qc.append((data[k_][1], "WARN_HP_ARAH_DROP",
                               "PENTING: %s rumah %s: tiang terdekat %s (%.1f m) melayani blok lain, sedangkan tiang blok rumah "
                               "ini, %s, berjarak %.1f m (> %.0f m). Tanyakan ke lapangan drop ditarik dari tiang mana; "
                               "tikor %.6f, %.6f" % (_hpname(k_), hp_d_[k_][2], names[j_], x_, names[t_], y_, hp_max,
                                                     hp_d_[k_][1], hp_d_[k_][0]), None, round(y_, 1), hp_max))
                if kd_d_:
                    isi_d_ = [(brs_d_[k_], hp_d_[k_][2], hp_d_[k_][1], hp_d_[k_][0], names[j_], x_, names[t_], y_)
                              for k_, j_, x_, t_, y_ in kd_d_]
                    with open(outp("KONFIRMASI_DROP.txt"), "w", encoding="utf-8-sig", newline="") as fh_d_:
                        fh_d_.write(_ard.pertanyaan(cluster_label(outdir, hpdb), isi_d_, hp_max))
                    pesan_mitra_ = {
                        "teks": _ard.pesan(cluster_label(outdir, hpdb), isi_d_, hp_max), "batas": hp_max, "id": id_d_, "sidik": sdk_d_,
                        "lama": ["baris %d (%s) = %s" % (brs_d_[q_[0]], hp_d_[q_[0]][2] or "-", names[q_[1]]) for q_ in jw_d_],
                        "rumah": [{"baris": brs_d_[q_[0]], "no": hp_d_[q_[0]][2], "tiang": _ard.pilihan(hp_d_, pl_d_, names, q_[0])}
                                  for q_ in kd_d_]}
                rep.append("  %sArah drop: %d rumah perlu konfirmasi tiang penarik%s; jawaban lapangan terbaca %d (%d > %.0f m)%s" % (
                    "! " if kd_d_ or sl_d_ else "", len(kd_d_), " (pesan siap kirim: *_KONFIRMASI_DROP.txt)" if kd_d_ else "",
                    len(jw_d_), sum(1 for q_ in jw_d_ if q_[2] > hp_max), hp_max,
                    (", %d jawaban tidak cocok" % len(sl_d_) if sl_d_ else "") +
                    ("; sumber: %s" % ", ".join(os.path.basename(f_) for f_ in bk_d_) if bk_d_ else "")))
            except Exception as e_ard:
                del qc[qc_n_ad_:]
                _log.note(e_ard)
                rep.append("  ! Cek arah drop dilewati (galat: %s)" % str(e_ard)[:120])

        # ===== 3a. Efisiensi tiang & ujung jalur (Handbook QC: "minimalisir tiang", "kabel loop <= 100 m / 2 span") =====
        import math
        adj = {}
        for ka, kb, L in edges:
            adj.setdefault(ka, []).append((kb, L))
            adj.setdefault(kb, []).append((ka, L))

        def node_pt(k):
            return poles[k[1]] if k[0] == "P" else QgsPointXY(k[1], k[2])
        removable, rm_cand = [], []
        for k, nb in adj.items():
            if k[0] != "P" or len(nb) != 2 or kinds[k[1]] != "new":
                continue
            (k1, l1), (k2, l2) = nb
            if l1 + l2 > span_max:
                continue
            c, p1, p2 = node_pt(k), node_pt(k1), node_pt(k2)
            v1 = ((p1.x() - c.x()) * math.cos(math.radians(c.y())), p1.y() - c.y())
            v2 = ((p2.x() - c.x()) * math.cos(math.radians(c.y())), p2.y() - c.y())
            n1, n2 = math.hypot(*v1), math.hypot(*v2)
            if not n1 or not n2:
                continue
            ang = math.degrees(math.acos(max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))))
            if ang < 170:
                continue                      # di belokan tiang wajib ada
            ok = True
            for hp_pt in serve.get(k[1], []):
                ids = pidx.nearestNeighbor(hp_pt, 2)
                alt = [j for j in ids if j != k[1]]
                if not alt or da.measureLine(hp_pt, poles[alt[0]]) > hp_max:
                    ok = False
                    break
            if ok:
                removable.append(k[1])
                rm_cand.append((k, c, (k1, l1), (k2, l2)))
        # 3.9.5 (review Cianjur 2026): dua NP 'bisa dihapus' yang bersebelahan tidak boleh dihapus BERSAMAAN bila rentang
        # gabungannya > batas. Jumlah & posisi temuan tetap; hanya keterangannya diberi peringatan.
        rm_set = {k_[1] for k_, *_r in rm_cand}
        for k, c, (k1, l1), (k2, l2) in rm_cand:
            txt_ = "NP di jalan lurus, rentang gabungan %.0f m <= %.0f m" % (l1 + l2, span_max)
            conf_ = []
            for kn, ln, ko, lo in ((k1, l1, k2, l2), (k2, l2, k1, l1)):
                if kn[0] == "P" and kn[1] in rm_set:
                    far_ = next((L_ for kk_, L_ in adj.get(kn, []) if kk_ != k), None)
                    if far_ is not None and lo + ln + far_ > span_max:
                        conf_.append("%s (gabungan %.0f m)" % (names[kn[1]] or "NP tetangga", lo + ln + far_))
            if conf_:
                txt_ += "; jangan dihapus bersamaan dengan %s > %.0f m" % (" / ".join(conf_), span_max)
            qc.append((c, "INFO_TIANG_BISA_DIHAPUS", txt_))
        loops = 0
        for k, nb in adj.items():
            if len(nb) != 1:
                continue
            # telusuri dari ujung sampai simpang; catat ekor tanpa HP (calon kabel loop)
            prev, cur, tail_len, tail_span, seen_k = None, k, 0.0, 0, {k}
            while True:
                if cur[0] == "P" and serve.get(cur[1]):
                    break
                nxt = [(kk, L) for kk, L in adj.get(cur, []) if kk != prev and kk not in seen_k]
                if len(adj.get(cur, [])) > 2 or not nxt:
                    break
                prev, (cur, L) = cur, nxt[0]
                seen_k.add(cur)
                tail_len += L
                tail_span += 1
            if tail_len > 100 or tail_span > 2:
                loops += 1
                qc.append((node_pt(k), "INFO_UJUNG_JALUR_TANPA_HP",
                           "Ujung jalur %.0f m / %d span tanpa HP (kabel loop maks 100 m atau 2 span)" % (tail_len, tail_span)))

        rep.append("")
        rep.append("JALUR")
        rep.append("  Folder dibaca      : %d%s, garis asli: %d" % (rl, (" (" + ", ".join(sorted(rfold)) + ")") if cluster_kmz else "", len(rlines)))
        rep.append("  Ruas hasil explode : %d (ruas nol dibuang: %d)" % (len(segs), zero))
        rep.append("  Total panjang      : %.0f m" % total)
        rep.append("")
        rep.append("CEK QC OTOMATIS")
        rep.append("  Rentang tiang ke tiang > %.0f m : %d (NP-NP%s, sepanjang jalur; EP-EP tidak dinilai)" % (
            span_max, long_n, " & NP-EP" if opt.get("span_scope", 0) == 0 else ""))
        for L_, pn_, jn_ in sorted(long_list, reverse=True)[:30]:
            rep.append("    - %6.1f m  %s  [%s]" % (L_, pn_, jn_))
        rep.append("  Titik jalur tanpa tiang     : %d (ujung %d, belokan >= %.0f derajat %d, simpang %d; sambungan lurus "
                   "tidak dihitung)" % (free_n, n_end_free, b_warn, n_bend, n_junc))
        rep.append("  Tiang nganggur              : %d" % len(idle))
        rep.append("  Info: NP bisa dihapus (lurus): %d   ujung jalur tanpa HP > 100 m/2 span: %d" % (len(removable), loops))
        rep.append("  Info: kabel tengah bentang < %.1f m (tanam 1/%.0f tinggi tiang, lendutan %.1f%%): %d; %.1f-%.1f m (tinjau bila "
                   "melintang jalan): %d" % (clear_fail, 1.0 / embed_frac if embed_frac else 0, sag_ratio * 100, clear_n,
                                             clear_fail, clear_road, clear_rev))
        rep.append("  Dasar aturan: [R1]-[R5] di DASAR_ATURAN.md (folder plugin)")
        rep.append("  HP > %.0f m dari tiang      : %d" % (hp_max, far))
        rep.append("  HP duplikat (koordinat/ID)  : %d / %d" % (dup, dup_id))
        rep.append("  Detail lokasi: %sQC_TEMUAN.shp (QGIS) dan %sQC_TEMUAN.kmz (aplikasi peta KMZ)" % (pre, pre))
        far_list.sort(reverse=True)
        std = {1: (far == 0, ("%d HP lebih dari %.0f m ke tiang terdekat (garis lurus); terjauh: %s%s" % (
            far, hp_max, "; ".join("%s %.1f m ke %s" % (h, d, t) for d, h, t in far_list[:3]),
            " ..." if far > 3 else "")) if far else "semua %d HP <= %.0f m ke tiang terdekat" % (len(data), hp_max))}
        cl_id = cluster_id_of(hpdb, outdir, cluster_kmz)
        if not cl_id and data and hpdb:
            # 3.15.8: dulu diam saja - cek ID di FINDIM OLT CLUSTER, ID BAKP dan cluster ganda terlewat tanpa tanda
            qc.append((data[0][1], "WARN_ID_CLUSTER_TIDAK_DIKETAHUI",
                       "ID cluster tidak ditemukan di nama berkas/folder maupun isi berkas (TSSR, nama dokumen KMZ): cek ID di "
                       "FINDIM OLT CLUSTER, ID di BAKP dan kemungkinan cluster ganda tidak bisa dilakukan otomatis. Beri nama "
                       "berkas sesuai pola <ID>_<nama cluster> lalu jalankan ulang"))
        # 3.15.54 (arahan tim 16 Des 2026): nama file HPDB WAJIB memuat Cluster ID cluster yang sedang dicek, contoh
        # 'HPDB_2292634153_SLAWI WETAN RW 01_225HP.xlsx'. Tanpa ID = reject; ID lain = reject (HPDB cluster lain/tertukar).
        if hpdb and data and not kmz_only:
            nm_h_ = os.path.basename(hpdb)
            id_h_ = re.findall(r"(?<!\d)(\d{9,12})(?!\d)", os.path.splitext(nm_h_)[0])
            id_a_, src_a_ = cluster_id_acuan(outdir, cluster_kmz)
            if not id_h_:
                txt_ = ("Nama file HPDB '%s' tidak memuat Cluster ID. Nama file HPDB wajib memuat Cluster ID cluster yang "
                        "dicek, contoh HPDB_%s_<nama cluster>_<jumlah HP>HP.xlsx" % (nm_h_, id_a_ or "<ID cluster>"))
                if id_a_:
                    txt_ += " (ID cluster ini %s menurut %s)" % (id_a_, src_a_)
                rep.append("  [CEK] " + txt_)
                qc.append((data[0][1], "HPDB_NAMA_FILE_TANPA_ID", txt_ + ". Ganti nama file HPDB lalu kirim ulang."))
            elif id_a_ and id_a_ not in id_h_:
                txt_ = ("Nama file HPDB '%s' memuat Cluster ID %s, sedangkan cluster yang dicek %s (menurut %s): HPDB "
                        "kemungkinan milik cluster lain atau tertukar" % (nm_h_, ", ".join(id_h_), id_a_, src_a_))
                rep.append("  [CEK] " + txt_)
                qc.append((data[0][1], "HPDB_NAMA_FILE_ID_BEDA", txt_ + ". Pastikan isi HPDB milik cluster %s dan "
                           "namai HPDB_%s_<nama cluster>_<jumlah HP>HP.xlsx." % (id_a_, id_a_), None, id_h_[0], id_a_))

        # ===== 3b. HP di HPDB vs HP di KMZ (standar no. 4) =====
        s4 = None          # rincian standar 4 per jenis temuan (std4_text)
        rep.append("")
        rep.append("HPDB vs KMZ (HOMEPASS)")
        n_kmz = len(kmz_hp)
        kmz_pair_ = {}      # 3.15.31: indeks baris HPDB -> (titik, nama) titik KMZ rumah yang sama (untuk cek Funnel)
        to_masih_n_ = 0     # 3.15.49: HP take out yang masih tercatat di HPDB
        if kmz_to_:
            # 3.15.49: HP TAKE OUT (dikeluarkan karena bermasalah) harus sudah dihapus dari HPDB
            rep.append("  HP TAKE OUT (KMZ)  : %d titik di folder TAKE OUT (tidak dihitung sebagai HP cluster)" % len(kmz_to_))
            if not kmz_only and data:
                da_to_ = QgsDistanceArea()
                da_to_.setEllipsoid("WGS84")
                masih_ = []
                for g_, nm_ in kmz_to_:
                    for k_, (r_, p_) in enumerate(data):
                        if abs(p_.x() - g_.x()) < 3e-5 and abs(p_.y() - g_.y()) < 3e-5 and da_to_.measureLine(p_, g_) <= 1.5:
                            masih_.append((meta[k_][0], nm_ or "-", p_))
                            break
                to_masih_n_ = len(masih_)
                if masih_:
                    txt_ = ("%d HP TAKE OUT masih ada di HPDB (baris %s; titik KMZ %s): hapus dari HPDB karena sudah "
                            "dikeluarkan dari cluster" % (len(masih_), _tambah.rows_compact([a_ for a_, _b, _p in masih_], 8),
                                                         ", ".join(b_ for _a, b_, _p in masih_[:5])))
                    rep.append("  [CEK] " + txt_)
                    qc.append((masih_[0][2], "WARN_HP_TAKE_OUT_MASIH_DI_HPDB", txt_, None, len(masih_), 0))
        if kmz_only:
            n_kmz = len(data)
            rep.append("  DILEWATI: tidak ada HPDB (mode QC KMZ saja). HP duplikat di KMZ: %d koordinat sama, "
                       "%d label sama bergeser" % (dup, dup_lbl))
            s4 = {"dup_items": [x for x in (
                      ("%d titik KMZ koordinat sama" % dup) if dup else "",
                      ("%d label/no. rumah sama (titik bergeser)" % dup_lbl) if dup_lbl else "") if x],
                  "dup_warn": ["%d pasang label sama berjauhan" % (len(lbl_pairs) - dup_lbl)] if len(lbl_pairs) > dup_lbl else [],
                  "dup_scope": ["koordinat dan label titik HP di KMZ"],
                  "match": (None, "tidak dicek, HPDB tidak ada (QC dari KMZ saja); KMZ %d HP" % len(data))}
            std[4] = (False if (dup or dup_lbl) else None, std4_text(s4))
        elif kmz_hp:
            kidx = QgsSpatialIndex()
            for i, (g, nm) in enumerate(kmz_hp):
                ft = QgsFeature(i)
                ft.setGeometry(QgsGeometry.fromPointXY(g))
                kidx.addFeature(ft)
            hidx = QgsSpatialIndex()
            for i, (r, p) in enumerate(data):
                ft = QgsFeature(i)
                ft.setGeometry(QgsGeometry.fromPointXY(p))
                hidx.addFeature(ft)
            # pasangan satu-satu: setiap titik KMZ hanya boleh dipakai satu baris HPDB (agar HP duplikat terhitung)
            cand = []
            for i, (r, p) in enumerate(data):
                for j in kidx.nearestNeighbor(p, 4):
                    d = da.measureLine(p, kmz_hp[j][0])
                    if d <= hp_tol:
                        cand.append((d, i, j))
            cand.sort()
            pair_h, pair_k = {}, {}
            for d, i, j in cand:
                if i not in pair_h and j not in pair_k:
                    pair_h[i], pair_k[j] = j, i
            no_kmz = no_hpdb = n_geser = n_dupabs = 0
            dup_idx = {k for j_, ks in dup_groups if j_ == "koordinat sama" for k in ks}
            # Tahap 2 - pasangan berdasarkan identitas: nomor rumah HPDB = nama titik KMZ (aplikasi survei menamai titik
            # dengan nomor rumah) dan jarak <= hp_shift_max. Rumah yang sama dengan koordinat bergeser (galat GPS ponsel
            # 7-13 m di permukiman, Merry & Bettinger 2019) dilaporkan sekali sebagai HP_BERGESER, bukan dua temuan
            # 'tidak ada'.
            shift_max = float(opt.get("hp_shift_max", 30.0) or 30.0)
            hn_i = i_adr[1]

            def _norm_no(v):
                v = re.sub(r"\s+", "", str(v or "")).upper().lstrip("?-").lstrip("0")
                return v

            # 3.15.23 (JAYAMEKAR RW 02, 4 Des 2026): kolom koordinat HPDB tergeser / ditempel ganda - baris 7 'HOUSE'
            # memakai koordinat titik KMZ 'COUNTER', padahal titik KMZ 'HOUSE' ada di tempat lain. Dulu hanya terbaca
            # sebagai 'HP duplikat koordinat sama' sehingga di Google Earth (KMZ) tampak tidak ada duplikat.
            # Syarat ketat: titik KMZ berlabel sama jauh (> hp_shift_max) DAN koordinat HPDB tepat di titik KMZ berlabel lain.
            geser_ = []
            blk_i_ = i_adr[2]

            def _blkno(v):
                # 'A-18' / 'A 18' / 'a18' -> 'A18'; 'B-05' -> 'B5' (nol di depan angka diabaikan)
                s_ = re.sub(r"[^0-9A-Z]", "", str(v or "").upper())
                return re.sub(r"(?<![0-9])0+(?=[0-9])", "", s_)
            if hn_i is not None:
                kall_ = {}
                kblk_ = {}
                for j, (g, nm) in enumerate(kmz_hp[:kmz_ev0]):
                    if j not in kmz_dupf and _norm_no(nm):
                        kall_.setdefault(_norm_no(nm), []).append(j)
                        kblk_.setdefault(_blkno(nm), []).append(j)
                for i, (r, p) in enumerate(data):
                    key = _norm_no(r[hn_i]) if hn_i < len(r) else ""
                    if not key or key not in kall_:
                        continue
                    dl_, jl_ = min((da.measureLine(p, kmz_hp[j][0]), j) for j in kall_[key])
                    if dl_ <= shift_max:
                        continue
                    # 3.15.27 (BITUNG MANEMBO NEMBO ATAS Ling. 02, 7 Des 2026): nomor rumah berblok. HPDB baris 52 blok 'A'
                    # no. '18' tepat di titik KMZ 'A-18', tetapi dulu dibandingkan dengan titik survei '?-18' (210 m) dan
                    # dilaporkan tergeser (19 baris blok A/B, false positive). Blok + nomor = label KMZ -> rumah yang sama.
                    blk_ = str(r[blk_i_]).strip() if blk_i_ is not None and blk_i_ < len(r) and r[blk_i_] is not None else ""
                    if blk_ and blk_ not in ("-", "0") and not re.match(r"^-+$", blk_):
                        bk_ = _blkno(blk_ + str(r[hn_i]))
                        if any(da.measureLine(p, kmz_hp[j][0]) <= shift_max for j in kblk_.get(bk_, [])):
                            continue
                    jn_ = kidx.nearestNeighbor(p, 1)[0]
                    if da.measureLine(p, kmz_hp[jn_][0]) <= hp_tol and _norm_no(kmz_hp[jn_][1]) not in ("", key):
                        geser_.append((i, jn_, jl_, dl_))
            if geser_:
                ex_ = "; ".join("%s '%s' memakai koordinat titik KMZ '%s' (titik KMZ '%s' sendiri di %.6f, %.6f, %.0f m)" % (
                    _hpname(i), str(data[i][0][hn_i]).strip(), kmz_hp[jn_][1], kmz_hp[jl_][1], kmz_hp[jl_][0].y(),
                    kmz_hp[jl_][0].x(), dl_) for i, jn_, jl_, dl_ in geser_[:3])
                ganda_ = sum(1 for i in range(1, len(data)) if data[i][1] == data[i - 1][1])
                pola_ = []
                if ganda_ >= 3:
                    pola_.append("%d pasang baris berurutan berkoordinat sama (kolom koordinat ditempel ganda)" % ganda_)
                if korsaja_:
                    pola_.append("kolom koordinat berlanjut di bawah tabel sampai baris %d" % korsaja_[-1][0])
                txt_g_ = ("%d baris HPDB memakai koordinat titik KMZ rumah lain - kolom %s/%s tergeser%s: %s%s. Isi ulang "
                          "koordinat HPDB dari KMZ, satu koordinat per HP sesuai label" % (
                              len(geser_), headers[ilat], headers[ilon],
                              (" (" + "; ".join(pola_) + ")") if pola_ else "", ex_, " dst" if len(geser_) > 3 else ""))
                rep.append("  ! Koordinat HPDB tergeser: " + txt_g_)
                qc.append((data[geser_[0][0]][1], "HPDB_KOORDINAT_TERGESER", txt_g_,
                           [data[geser_[0][0]][1], kmz_hp[geser_[0][2]][0]], len(geser_), 0))
            kname = {}
            for j, (g, nm) in enumerate(kmz_hp):
                if j not in pair_k and j < kmz_ev0 and j not in kmz_dupf and _norm_no(nm):
                    kname.setdefault(_norm_no(nm), []).append(j)
            for i, (r, p) in enumerate(data):
                if i in pair_h or hn_i is None or hn_i >= len(r):
                    continue
                key = _norm_no(r[hn_i])
                if not key or key in ("-", ""):
                    continue
                best = min(((da.measureLine(p, kmz_hp[j][0]), j) for j in kname.get(key, []) if j not in pair_k),
                           default=None)
                if best and best[0] <= shift_max:
                    pair_h[i], pair_k[best[1]] = best[1], i
                    n_geser += 1
                    qc.append((p, "HP_BERGESER", "%s: no. rumah %s sama dengan titik KMZ '%s' tetapi koordinat bergeser %.1f m"
                               " (> %.0f m); samakan koordinat HPDB dengan KMZ" % (
                                   _hpname(i), r[hn_i].strip(), kmz_hp[best[1]][1], best[0], hp_tol)))
            # 3.15.8 Tahap 3 - pasangan TANPA identitas: baris HPDB dan titik KMZ yang sama-sama tidak berpasangan dan
            # saling terdekat dalam hp_pair_nolabel_m (bawaan 10 m = 2x galat GPS ponsel 4,9 m) adalah rumah yang sama
            # dengan koordinat sedikit bergeser. Dulu satu rumah menjadi TIGA temuan (review Serang 20-11-2026, Karundang
            # RW 05: H00165 'tidak ada di KMZ' + titik KMZ '39' 'tidak ada di HPDB' 6,9 m + 'HP 55,2 m ke tiang', padahal
            # dengan koordinat KMZ 49,2 m). Sekarang satu WARNING; jarak ke tiang dinilai ulang dengan titik KMZ.
            pair_nl_ = float(qcp("hp_pair_nolabel_m", 10.0))
            un_k_ = [j for j in range(min(kmz_ev0, len(kmz_hp))) if j not in pair_k and j not in kmz_dupf]
            nl_pairs_ = []
            if un_k_ and pair_nl_ > hp_tol:
                for i, (r, p) in enumerate(data):
                    if i in pair_h or i in dup_idx:
                        continue
                    dj_, j_ = min(((da.measureLine(p, kmz_hp[j][0]), j) for j in un_k_ if j not in pair_k),
                                  default=(None, None))
                    if dj_ is None or dj_ > pair_nl_:
                        continue
                    # saling terdekat: tidak ada baris HPDB tak berpasangan lain yang lebih dekat ke titik KMZ itu
                    if any(da.measureLine(data[i2][1], kmz_hp[j_][0]) < dj_ for i2 in range(len(data))
                           if i2 != i and i2 not in pair_h and i2 not in dup_idx):
                        continue
                    pair_h[i], pair_k[j_] = j_, i
                    nl_pairs_.append((i, j_, dj_))
            for i, j_, dj_ in nl_pairs_:
                r, p = data[i]
                gk_ = kmz_hp[j_][0]
                tag_ = _hpname(i)
                qi_h_, d_h_ = nearest_idx(p)
                qi_k_, d_k_ = nearest_idx(gk_)
                txt_ = ("%s: koordinat HPDB bergeser %.1f m dari titik KMZ '%s' (nama/no. rumah tidak sama, tetapi saling "
                        "terdekat <= %.0f m): kemungkinan rumah yang sama - samakan koordinat HPDB dengan KMZ"
                        % (tag_, dj_, kmz_hp[j_][1] or "-", pair_nl_))
                if d_h_ > hp_max:
                    # temuan 'HP > batas ke tiang' baris ini dinilai ulang dengan titik KMZ (satu akar masalah)
                    txt_ += "; jarak ke tiang: koordinat HPDB %.1f m ke %s, koordinat KMZ %.1f m ke %s" % (
                        d_h_, names[qi_h_], d_k_, names[qi_k_])
                    if d_k_ <= hp_max:
                        txt_ += " (<= %.0f m: bukan HP jauh bila koordinat KMZ yang benar)" % hp_max
                        hid_t_ = r[iid] if iid is not None else None
                        qc[:] = [q_ for q_ in qc if not (q_[1] == "HP_JAUH_DARI_TIANG" and q_[0] == p)]
                        far_list[:] = [f_ for f_ in far_list if not (hid_t_ is not None and f_[1] == hid_t_
                                                                       and abs(f_[0] - d_h_) < 0.05)]
                        far = max(0, far - 1)
                # peringatan akses (jarak ke jalur survei) baris ini juga dinilai ulang dengan titik KMZ
                acc_k_ = None
                try:
                    acc_k_ = _ak.access(_m(gk_)) if _ak is not None else None
                except Exception as e_ak:
                    _log.note(e_ak)
                if acc_k_ is not None and acc_k_[0] <= access_max and any(
                        q_[1] == "INFO_HP_AKSES_DALAM" and q_[0] == p for q_ in qc):
                    qc[:] = [q_ for q_ in qc if not (q_[1] == "INFO_HP_AKSES_DALAM" and q_[0] == p)]
                    n_deep = max(0, n_deep - 1)
                    txt_ += "; jarak ke jalur survei dengan koordinat KMZ %.0f m (<= %.0f m)" % (acc_k_[0], access_max)
                qc.append((p, "WARN_HP_KOORDINAT_BEDA_KMZ", txt_, [p, gk_], round(dj_, 1), hp_tol))
            if nl_pairs_:
                far_list.sort(reverse=True)
                for k_r_, ln_r_ in enumerate(rep):
                    if ln_r_.startswith("  HP > %.0f m dari tiang      :" % hp_max):
                        rep[k_r_] = "  HP > %.0f m dari tiang      : %d" % (hp_max, far)
                std[1] = (far == 0, ("%d HP lebih dari %.0f m ke tiang terdekat (garis lurus); terjauh: %s%s" % (
                    far, hp_max, "; ".join("%s %.1f m ke %s" % (h, d, t) for d, h, t in far_list[:3]),
                    " ..." if far > 3 else "")) if far else "semua %d HP <= %.0f m ke tiang terdekat%s" % (
                    len(data), hp_max, " (%d dinilai dengan titik KMZ-nya)" % sum(1 for x in nl_pairs_)))
            for i, (r, p) in enumerate(data):
                if i in pair_h:
                    continue
                no_kmz += 1
                j = kidx.nearestNeighbor(p, 1)[0]
                d = da.measureLine(p, kmz_hp[j][0])
                if i in dup_idx and d <= hp_tol:
                    n_dupabs += 1
                    # Akibat langsung dari HP duplikat (satu titik KMZ untuk dua baris HPDB): satu akar masalah = satu
                    # temuan. Keterangan ditambahkan ke temuan HP_DUPLIKAT_KOORDINAT, bukan temuan terpisah.
                    tag = _hpname(i)
                    for q_, it_ in enumerate(qc):
                        if it_[1] == "HP_DUPLIKAT_KOORDINAT" and tag in it_[2]:
                            qc[q_] = (it_[0], it_[1], it_[2] + " | KMZ hanya punya 1 titik di lokasi ini, sehingga %s tidak punya "
                                      "pasangan KMZ (dihitung di sini, tidak dilaporkan terpisah)" % tag) + tuple(it_[3:])
                            break
                    else:
                        qc.append((p, "HP_HPDB_TIDAK_ADA_DI_KMZ", "%s: duplikat koordinat; titik KMZ-nya sudah dipakai baris lain"
                                   % tag))
                    continue
                qc.append((p, "HP_HPDB_TIDAK_ADA_DI_KMZ", "%s: HP KMZ terdekat %.1f m, tidak ada titik KMZ dengan no. rumah sama"
                           % (_hpname(i), d)))
            kmz_pair_ = {i_: kmz_hp[j_] for i_, j_ in pair_h.items() if j_ < kmz_ev0}
            n_ev = len(kmz_hp) - kmz_ev0
            ev_used = sum(1 for j in pair_k if j >= kmz_ev0)
            n_kmz = kmz_ev0 + ev_used          # HP KMZ efektif: folder HP + titik evidence yang berpasangan HPDB
            for j, (g, nm) in enumerate(kmz_hp):
                if j in pair_k or j >= kmz_ev0 or j in kmz_dupf:
                    continue
                # 3.15.8: titik KMZ yang digambar DUA KALI di koordinat yang sama dengan titik KMZ lain yang sudah
                # berpasangan dengan HPDB = HP duplikat di KMZ, bukan 'HP KMZ tidak ada di HPDB' (uji Tegal Kepandean
                # RW 06, 24 Nov 2026: '?-83' dua kali, HPDB baris 122 sudah mencatatnya - remarks dulu menyesatkan)
                twin_ = next((j2 for j2, (g2, _n2) in enumerate(kmz_hp[:kmz_ev0])
                              if j2 != j and j2 in pair_k and da.measureLine(g, g2) <= 0.5), None)
                if twin_ is not None:
                    i2_ = hidx.nearestNeighbor(kmz_hp[twin_][0], 1)[0]
                    qc.append((g, "HP_DUPLIKAT_KOORDINAT",
                               "KMZ: titik HP '%s' (urutan ke-%d di folder HP) digambar dua kali di koordinat yang sama dengan "
                               "titik ke-%d '%s'; rumah ini sudah tercatat di %s. Hapus satu titik di KMZ (bukan HP yang "
                               "hilang dari HPDB)" % (nm or "-", j + 1, twin_ + 1, kmz_hp[twin_][1] or "-", _hpname(i2_))))
                    continue
                no_hpdb += 1
                i = hidx.nearestNeighbor(g, 1)[0]
                d = da.measureLine(g, data[i][1])
                qc.append((g, "HP_KMZ_TIDAK_ADA_DI_HPDB", "%s: HP HPDB terdekat %.1f m" % (nm or "HP KMZ", d)))
            if geser_:
                # 3.15.23: satu akar masalah = satu temuan. Duplikat koordinat HPDB dan HP tanpa pasangan HPDB-KMZ adalah
                # akibat langsung kolom koordinat yang tergeser; dicatat di HPDB_KOORDINAT_TERGESER, tidak terpisah.
                aki_ = {id(q_) for q_ in qc if q_[1] in ("HP_KMZ_TIDAK_ADA_DI_HPDB", "HP_HPDB_TIDAK_ADA_DI_KMZ") or (
                    q_[1] == "HP_DUPLIKAT_KOORDINAT" and not str(q_[2]).startswith("KMZ:"))}
                if aki_:
                    cnt_ = Counter(q_[1] for q_ in qc if id(q_) in aki_)
                    qc[:] = [q_ for q_ in qc if id(q_) not in aki_]
                    for q_, it_ in enumerate(qc):
                        if it_[1] == "HPDB_KOORDINAT_TERGESER":
                            qc[q_] = (it_[0], it_[1], it_[2] + " | akibatnya (tidak dilaporkan terpisah): %d temuan HP "
                                      "duplikat koordinat di HPDB, %d titik KMZ tanpa pasangan HPDB, %d baris HPDB tanpa "
                                      "pasangan KMZ" % (cnt_["HP_DUPLIKAT_KOORDINAT"], cnt_["HP_KMZ_TIDAK_ADA_DI_HPDB"],
                                                        cnt_["HP_HPDB_TIDAK_ADA_DI_KMZ"])) + tuple(it_[3:])
                            break
            kmz_dup = kmz_ev0 - len({(round(g.x(), 6), round(g.y(), 6)) for g, _n in kmz_hp[:kmz_ev0]})
            rep.append("  Jumlah HP          : HPDB %d, KMZ %d (selisih %+d)%s" % (
                len(data), n_kmz, n_kmz - len(data),
                (" - termasuk %d dari %d titik sub-folder EVIDENCE (foto bukti) yang berpasangan dengan HPDB" % (ev_used, n_ev))
                if n_ev else ""))
            rep.append("  HP duplikat        : HPDB %d (koordinat) / %d (ID operator), KMZ %d (koordinat)" % (dup, dup_id, kmz_dup))
            rep.append("  HPDB tanpa pasangan di KMZ (> %.0f m atau duplikat) : %d" % (hp_tol, no_kmz))
            rep.append("  KMZ tanpa pasangan di HPDB (> %.0f m)              : %d%s" % (
                hp_tol, no_hpdb, (" (titik folder DUPLIKAT %d tidak dihitung ulang)" % len(kmz_dupf)) if kmz_dupf else ""))
            rep.append("  HP sama (no. rumah) tapi bergeser %.0f-%.0f m     : %d" % (hp_tol, shift_max, n_geser))
            rep.append("  HP saling terdekat bergeser %.0f-%.0f m (tanpa label sama, WARNING): %d" % (
                hp_tol, pair_nl_, len(nl_pairs_)))
            # Cakupan: HPDB jauh lebih sedikit dari KMZ -> kemungkinan HPDB hanya sebagian dari survei
            if n_kmz >= 1.5 * max(1, len(data)) and no_hpdb >= 10:
                rep.append("  Info cakupan: KMZ memuat %d HP, HPDB %d baris - HPDB kemungkinan hanya sebagian wilayah survei;"
                           " pastikan cakupan pengajuan sebelum memperbaiki satu per satu" % (n_kmz, len(data)))
                parts_scope = "cakupan: KMZ %d vs HPDB %d (HPDB kemungkinan sebagian survei)" % (n_kmz, len(data))
            else:
                parts_scope = ""
            ci = _col("CLUSTER_NAME")
            if ci is not None:
                cn = Counter(r[ci].strip() for r, _p in data if ci < len(r) and r[ci].strip() not in ("", "-"))
                if len(cn) > 1:
                    rep.append("  Info: CLUSTER_NAME HPDB bercampur: %s" % ", ".join("%s %d" % kv for kv in cn.most_common()))
                    parts_scope = (parts_scope + "; " if parts_scope else "") + "CLUSTER_NAME bercampur (%s)" % ", ".join(
                        "%s %d" % kv for kv in cn.most_common())
            # --- bagian 'HP duplikat': hanya rumah yang tercatat dua kali ---
            def _ex(jenis_):
                g_ = [g for j_, g in dup_groups if j_ == jenis_][:2]
                return (" (%s)" % "; ".join(" & ".join(_hpname(k) for k in g) for g in g_)) if g_ else ""
            sure_p = [t for t in lbl_pairs if t[4]]
            dup_items = [x for x in (
                ("%d koordinat sama di HPDB%s" % (dup, _ex("koordinat sama"))) if dup else "",
                ("%d label/no. rumah sama, titik bergeser (%s)" % (dup_lbl, "; ".join(
                    "'%s': %s & %s %.0f m" % (_lbl(data[t[0]][0]).upper(), _hpname(t[0]), _hpname(t[1]), t[2])
                    for t in sure_p[:2]))) if dup_lbl else "",
                ("%d ID operator sama%s" % (dup_id, _ex("ID operator sama"))) if dup_id else "",
                ("%d koordinat sama di KMZ" % kmz_dup) if kmz_dup else "") if x]
            s4 = {"dup_items": dup_items,
                  "dup_warn": ["%d pasang label sama berjauhan" % (len(lbl_pairs) - dup_lbl)] if len(lbl_pairs) > dup_lbl else [],
                  "dup_scope": ["koordinat, label/no. rumah dan ID operator di HPDB", "koordinat di KMZ"]}
            # --- bagian 'Kecocokan HPDB-KMZ': jumlah dan pasangan titik (bukan duplikat) ---
            no_kmz_real = no_kmz - n_dupabs
            parts = ["HPDB %d vs KMZ %d%s%s" % (
                len(data), n_kmz, (" (%d dari folder EVIDENCE)" % ev_used) if ev_used else "",
                (", selisih %+d" % (n_kmz - len(data))) if n_kmz != len(data) else "")]
            if no_kmz_real or no_hpdb or n_dupabs:
                parts.append("ada di HPDB tetapi tidak di KMZ %d, ada di KMZ tetapi tidak di HPDB %d%s" % (
                    no_kmz_real, no_hpdb, (" (ditambah %d baris HPDB tanpa titik KMZ karena HP duplikat koordinat, "
                                           "sudah dihitung di HP duplikat)" % n_dupabs) if n_dupabs else ""))
            else:
                parts.append("semua HP berpasangan")
            if n_geser:
                parts.append("%d HP no. rumah sama tetapi koordinat HPDB dan KMZ bergeser" % n_geser)
            if parts_scope:
                parts.append(parts_scope)
            m_nhp = re.search(r"(?<![0-9])(\d{1,5})\s*HP(?![A-Za-z])", os.path.basename(hpdb), re.IGNORECASE)
            if m_nhp and int(m_nhp.group(1)) != len(data):
                parts.append("info: nama file HPDB menyebut %s HP, isi HPDB %d baris valid" % (m_nhp.group(1), len(data)))
                rep.append("  Info: nama file HPDB menyebut %s HP, isi HPDB %d baris valid (cek versi HPDB/TSSR)"
                           % (m_nhp.group(1), len(data)))
            s4["match"] = (no_kmz_real == 0 and no_hpdb == 0 and n_geser == 0 and n_kmz + n_dupabs == len(data), "; ".join(parts))
            std[4] = (no_kmz == 0 and no_hpdb == 0 and n_geser == 0 and n_kmz == len(data) and not dup and not dup_id and not kmz_dup and not dup_lbl,
                      std4_text(s4))
        else:
            rep.append("  Folder HP tidak ditemukan di KMZ cluster (cek dilewati)")
            s4 = {"dup_items": [x for x in (("%d koordinat sama di HPDB" % dup) if dup else "",
                                            ("%d label/no. rumah sama (titik bergeser)" % dup_lbl) if dup_lbl else "",
                                            ("%d ID operator sama" % dup_id) if dup_id else "") if x],
                  "dup_scope": ["koordinat, label/no. rumah dan ID operator di HPDB"],
                  "match": (None, "tidak dicek, folder HP tidak ada di KMZ")}
            std[4] = (False if (dup or dup_id or dup_lbl) else None, std4_text(s4))

        # ===== 3b2. Kelengkapan data survei: foto evidence, CLUSTER_NAME, sheet tiang HPDB vs KMZ (review 2026) =====
        rep.append("")
        rep.append("KELENGKAPAN DATA SURVEI")
        hp_pts_ = [{"x": p_.x(), "y": p_.y(), "row": meta[k_][0],
                    "hn": (r_[hn_i].strip() if hn_i is not None and hn_i < len(r_) else "")}
                   for k_, (r_, p_) in enumerate(data)]
        # -- foto evidence: laporan *Evidence*.xlsx aplikasi survei dan/atau sub-folder EVIDENCE di KMZ
        try:
            ev_pts, ev_src, ev_seen = [], [], set()
            for root_, dirs_, files_ in os.walk(outdir):
                dirs_[:] = sorted(d_ for d_ in dirs_ if not d_.upper().startswith(("INPUT", "HASIL", "QC"))) \
                    if root_ == outdir else []
                for fn_ in sorted(files_):
                    if EVID_RX.search(fn_) and fn_.lower().endswith((".xlsx", ".xlsm")) and not fn_.startswith("~$"):
                        try:
                            sig_ = (fn_.lower(), os.path.getsize(os.path.join(root_, fn_)))
                        except OSError:
                            sig_ = (fn_.lower(), 0)
                        if sig_ in ev_seen:
                            continue      # salinan file evidence yang sama di subfolder (folder bertingkat): baca sekali
                        ev_seen.add(sig_)
                        try:
                            e_ = _tambah.evidence_from_sheets(read_xlsx(os.path.join(root_, fn_)))
                        except Exception as e:
                            rep.append("  ! %s tidak terbaca: %s" % (fn_, str(e)[:80]))
                            continue
                        if e_:
                            ev_pts.extend(e_)
                            ev_src.append("%s (%d foto)" % (fn_, len(e_)))
            k_ev = [(g_.x(), g_.y(), nm_) for g_, nm_ in kmz_hp[kmz_ev0:]] if kmz_hp else []
            if k_ev:
                ev_src.append("KMZ folder EVIDENCE (%d titik)" % len(k_ev))
            if ev_pts or k_ev:
                miss_ = _tambah.evidence_missing(hp_pts_, ev_pts + k_ev,
                                                 norm=lambda v: _lintas.norm_name(v).lstrip("?"))
                rep.append("  Foto evidence      : %s; HP tanpa foto %d dari %d" % ("; ".join(ev_src), len(miss_), len(data)))
                if miss_:
                    rr_ = _tambah.rows_compact([m_["row"] for m_ in miss_], 12)
                    rep.append("    baris HPDB tanpa foto: %s" % rr_)
                    qc.append((QgsPointXY(miss_[0]["x"], miss_[0]["y"]), "WARN_HP_TANPA_EVIDENCE",
                               "%d HP tanpa foto evidence (baris %s): tidak ada foto survei <= 5 m atau berlabel sama. "
                               "Lengkapi foto rumah sebelum review" % (len(miss_), rr_),
                               [QgsPointXY(m_["x"], m_["y"]) for m_ in miss_] if len(miss_) > 1 else None,
                               len(miss_), 0))
                # 3.9.5 (review Minahasa 2026): foto berlabel sama jauh dari titik HP = koordinat HP kemungkinan salah;
                # foto tanpa pasangan HP = rumah difoto tetapi tidak masuk HPDB
                far_, orph_ = _tambah.evidence_extra(hp_pts_, ev_pts + k_ev,
                                                     norm=lambda v: _lintas.norm_name(v).lstrip("?"))
                for h_, e_, d_ in far_:
                    qc.append((QgsPointXY(h_["x"], h_["y"]), "WARN_HP_KOORDINAT_BEDA_FOTO",
                               "baris %s HPDB: titik HP '%s' berjarak %.0f m dari foto evidence berlabel sama (foto di "
                               "%.6f, %.6f): koordinat HP kemungkinan salah - samakan dengan lokasi rumah di foto"
                               % (h_["row"], h_["hn"], d_, e_[1], e_[0]),
                               [QgsPointXY(h_["x"], h_["y"]), QgsPointXY(e_[0], e_[1])], round(d_, 1), 30.0))
                if far_:
                    rep.append("    HP berlabel sama dengan foto tetapi berjauhan (> 30 m): %d (baris %s)" % (
                        len(far_), _tambah.rows_compact([h_["row"] for h_, _e, _d in far_], 12)))
                if orph_:
                    labs_ = [str(o_[2]).strip() for o_ in orph_ if str(o_[2] or "").strip()]
                    rep.append("    Foto evidence tanpa HP di HPDB (> 15 m dari HP, label tidak ada di HPDB): %d%s" % (
                        len(orph_), (" (label %s)" % ", ".join(labs_[:8])) if labs_ else ""))
                    qc.append((QgsPointXY(orph_[0][0], orph_[0][1]), "INFO_FOTO_EVIDENCE_TANPA_HP",
                               "%d foto evidence tanpa pasangan HP di HPDB%s (> 15 m dari HP mana pun): rumah terlewat "
                               "di HPDB atau label foto salah - cek" % (
                                   len(orph_), (" (label %s)" % ", ".join(labs_[:8])) if labs_ else ""),
                               [QgsPointXY(o_[0], o_[1]) for o_ in orph_] if len(orph_) > 1 else None, len(orph_), 0))
            elif ev_misc:
                rep.append("  Foto evidence      : tidak ada foto per HP (laporan *Evidence*.xlsx / folder EVIDENCE di dalam "
                           "folder HP); folder foto umum di KMZ: %s - bukan foto per rumah, cek manual"
                           % ", ".join("%s (%d titik)" % kv for kv in sorted(ev_misc.items())))
            else:
                rep.append("  Foto evidence      : tidak ada laporan *Evidence*.xlsx / folder EVIDENCE di KMZ (cek dilewati)")
        except Exception as e:
            rep.append("  ! Cek foto evidence gagal: %s" % str(e)[:120])
        # -- CLUSTER_NAME wajib terisi (review Minahasa: 61 baris '-')
        ci_ = _col("CLUSTER_NAME")
        if ci_ is not None:
            n_empty_ = sum(1 for r_, _p in data if ci_ >= len(r_) or r_[ci_].strip() in ("", "-", "0"))
            if n_empty_:
                rep.append("  ! CLUSTER_NAME kosong di %d dari %d baris" % (n_empty_, len(data)))
                qc.append((data[0][1], "WARN_CLUSTER_NAME_KOSONG",
                           "CLUSTER_NAME kosong/'-' di %d baris HPDB: isi nama cluster sesuai FINDIM/Funnel" % n_empty_,
                           None, n_empty_, 0))
        # -- 3.9.5 (review Tegal 2026): karakter tak terlihat (zero-width space, BOM, karakter pengganti U+FFFD, kontrol)
        #    di HPDB; tidak tampak di Excel, tetapi membuat nomor rumah/alamat tidak cocok saat dicari atau dibandingkan
        try:
            bad_rows_, bad_cols_ = [], set()
            for k_, (r_, _p) in enumerate(data):
                hit_ = [headers[c_] if c_ < len(headers) else str(c_) for c_, v_ in enumerate(r_)
                        if isinstance(v_, str) and HIDDEN_CHAR_RX.search(v_)]
                if hit_:
                    bad_rows_.append(meta[k_][0])
                    bad_cols_.update(hit_)
            if bad_rows_:
                rr_ = _tambah.rows_compact(bad_rows_, 12)
                rep.append("  ! Karakter tak terlihat di HPDB: %d baris (baris %s; kolom %s)" % (
                    len(bad_rows_), rr_, ", ".join(sorted(bad_cols_)[:4])))
                qc.append((data[0][1], "WARN_HPDB_KARAKTER_TERSEMBUNYI",
                           "%d baris HPDB (baris %s) memuat karakter tak terlihat (zero-width space/karakter rusak) di kolom "
                           "%s: hapus karakter itu agar nomor rumah/alamat terbaca benar" % (
                               len(bad_rows_), rr_, ", ".join(sorted(bad_cols_)[:4])), None, len(bad_rows_), 0))
        except Exception as e:
            rep.append("  ! Cek karakter HPDB gagal: %s" % str(e)[:120])
        # -- sheet daftar tiang di HPDB vs tiang KMZ
        try:
            ps_name, ps_rows = _tambah.pole_sheet(getattr(self, "_sheets", []), getattr(self, "_hp_sheet", None))
            if ps_rows:
                cmp_ = _tambah.pole_sheet_compare(ps_rows, [(p_.x(), p_.y(), h_) for p_, h_ in zip(poles, heights)],
                                                  lambda t_: pole_height([], t_))
                parts_ = []
                # 3.15.8: sheet yang hanya mendaftar TIANG BARU (jumlah = tiang NP di KMZ) bukan selisih (uji Tegal Pepedan
                # RW 02: 44 baris = 43 T6 + 1 T7 tiang baru, KMZ 57 termasuk 13 EP)
                n_new_ = sum(1 for k_ in kinds if k_ == "new")
                if cmp_["n_sheet"] != len(ppts) and cmp_["n_sheet"] != cmp_["n_kmz"] and cmp_["n_sheet"] != n_new_:
                    parts_.append("%d baris vs %d tiang KMZ" % (cmp_["n_sheet"], cmp_["n_kmz"]))
                elif cmp_["n_sheet"] == n_new_ and n_new_ != cmp_["n_kmz"]:
                    rep.append("  Sheet tiang HPDB hanya mendaftar %d tiang baru (KMZ %d tiang termasuk eksisting) - sesuai"
                               % (n_new_, cmp_["n_kmz"]))
                if cmp_["hdiff"]:
                    parts_.append("tinggi beda di NO %s" % ", ".join("%s (%g/%g m)" % t for t in cmp_["hdiff"][:8]))
                if cmp_["moved"]:
                    parts_.append("lokasi beda >5 m di NO %s" % ", ".join("%s (%.0f m)" % t for t in cmp_["moved"][:6]))
                if cmp_["dup"]:
                    parts_.append("koordinat ganda NO %s" % ", ".join("%s/%s" % t for t in cmp_["dup"][:6]))
                rep.append("  Sheet tiang HPDB   : '%s' %d baris, KMZ %d tiang%s" % (
                    ps_name.strip(), cmp_["n_sheet"], cmp_["n_kmz"], ("; " + "; ".join(parts_)) if parts_ else " - sesuai"))
                if cmp_["hdiff"] or cmp_["moved"] or cmp_["dup"]:
                    qc.append((poles[0], "WARN_POLE_SHEET_BEDA_KMZ",
                               "sheet '%s' HPDB beda dengan tiang KMZ: %s. Samakan sheet tiang dengan KMZ (BOQ tiang diambil "
                               "dari keduanya)" % (ps_name.strip(), "; ".join(parts_)), None,
                               len(cmp_["hdiff"]) + len(cmp_["moved"]) + len(cmp_["dup"]), 0))
        except Exception as e:
            rep.append("  ! Cek sheet tiang gagal: %s" % str(e)[:120])
        if kmz_sub:
            for sid_, e_ in sorted(kmz_sub.items(), key=lambda kv: -kv[1]["hp"]):
                rep.append("  ! KMZ memuat folder cluster lain %s ('%s'): %d HP, %d tiang" % (
                    sid_, e_["folder"][:60], e_["hp"], e_["pole"]))

        # ===== 3c. HPDB vs HPDB attributes / FINDIM (standar no. 3) =====
        rep.append("")
        rep.append("ADMINISTRASI HPDB vs FINDIM (hpdb attributes)")
        att, findim_ids, olt_reg = None, set(), None
        sf_best_ = {}       # 3.15.49: (kel, kec, kota, prov) HPDB -> (status, baris FINDIM) untuk acuan cek Salesforce
        findim_stale_ = False       # FINDIM > 90 hari: 'ID tidak ada di OLT CLUSTER' jadi catatan, bukan alasan reject
        if kmz_only:
            rep.append("  DILEWATI: tidak ada HPDB (mode QC KMZ saja)")
        if funnel_dir and not kmz_only:
            try:
                _fonline.siapkan(funnel_dir, _cache_root(), feedback)     # pesan unduhan tampil di log proses
            except Exception as e:
                _log.note(e)
            ac = ref_files(funnel_dir, "attributes")
            for pth, tgl, nver in latest_per_kind(ac)[:1]:
                on_ = _fonline.keterangan(pth)
                if on_:
                    # 3.15.38: FINDIM dari tautan Google Sheets; umur = sejak salinan terakhir berhasil diperiksa
                    umur = int((_dt.datetime.now().timestamp() - on_["cek"]) // 86400)
                    rep.append("  File attributes    : FINDIM Google Sheets, salinan %s%s" % (
                        _dt.datetime.fromtimestamp(on_["cek"]).strftime("%d-%m-%Y %H:%M"),
                        " (unduhan terbaru gagal, salinan terakhir dipakai)" if on_.get("status") == "gagal" else ""))
                else:
                    umur = (_dt.date.today() - tgl).days
                    rep.append("  File attributes    : %s (tanggal %s%s)" % (
                        os.path.basename(pth), tgl.strftime("%d-%m-%Y"),
                        ", %d versi lama diabaikan" % (nver - 1) if nver > 1 else ""))
                if umur > 90:
                    findim_stale_ = True
                    rep.append("  ! Nama file bertanggal %d hari lalu; pastikan ini versi FINDIM terbaru." % umur)
                try:
                    att = load_attributes(pth, feedback)
                except Exception as e:
                    feedback.reportError("Area register not readable: %s" % e, fatalError=False)
        if att and att["findim"]:
            def ci(*names):
                return self._pick(headers, list(names), "\x00")

            def combos(rows_, ix):
                cnt = {}
                for r_ in rows_:
                    k = tuple((r_[i].strip() if i is not None and i < len(r_) else "") for i in ix)
                    if any(k):
                        cnt[k] = cnt.get(k, 0) + 1
                return cnt
            ixk = [ci("SUBDISTRICT", "KELURAHAN"), ci("DISTRICT", "KECAMATAN"), ci("CITY", "KOTA"),
                   ci("PROVINCE", "PROVINSI")]
            ipos, ireg = ci("POSTAL_CODE", "KODE_POS"), self._pick_rx(headers, r"^[A-Z]*BUSINESSAREA$")
            bad_admin = 0
            ok_admin = 0
            unv_admin = 0     # 3.15.8: baris yang pembanding FINDIM-nya tidak konsisten (belum terverifikasi)
            tulis_beda_, tulis_txt_ = 0, []   # 3.15.20: wilayah sama, tulisan tidak identik FINDIM (3.15.21: reject)
            kmd_ = None
            kp_ = find_kemendagri(funnel_dir)   # dimuat hanya bila ada kelurahan yang tidak ada di FINDIM
            if kp_:
                rep.append("  Rujukan cadangan  : %s%s (data resmi Kemendagri; dipakai bila kelurahan tidak ada di FINDIM "
                           "atau ejaannya beda dengan FINDIM)" % (
                               os.path.basename(kp_), " bawaan plugin" if kp_.lower().endswith(".json.gz") else ""))

            def _kmd():
                nonlocal kmd_
                if kmd_ is None and kp_:
                    try:
                        kmd_ = load_kemendagri(kp_, att)
                    except Exception as e_k:
                        _log.note(e_k)
                        kmd_ = {}
                return kmd_
            ok_cmb_ = set()     # 3.15.32: kombinasi wilayah sheet homepass yang akhirnya OK (FINDIM atau Kemendagri)
            hp_diffs = []     # ringkasan isian HP yang beda: "kota (tertulis X, FINDIM Y)"
            other_bad = []    # (nama sheet, jumlah baris, beda kolom apa)
            for (kel, kec, city, prov), n in sorted(combos([r for r, _ in data], ixk).items(), key=lambda kv: -kv[1]):
                stt, best, diff, sug = check_admin(att, kel, kec, city, prov)
                geser_ = None
                if stt not in ("OK", "FINDIM_TIDAK_KONSISTEN"):
                    pos_c_ = {r_[ipos].strip() for r_, _p in data if ipos is not None and ipos < len(r_)
                              and tuple((r_[i].strip() if i is not None and i < len(r_) else "") for i in ixk)
                              == (kel, kec, city, prov)}
                    g_f_, g_ev_ = admin_geser(att, kel, kec, city, pos_c_,
                                              "%s %s" % (cluster_label(outdir, hpdb), os.path.basename(hpdb or "")))
                    if g_f_:
                        geser_ = (g_f_, g_ev_)
                        stt, best, diff, sug = "KOLOM_BERGESER", g_f_, ["kelurahan"], []
                kmd_hit_ = None
                ejaan_ = None
                if stt == "BEDA_EJAAN_KELURAHAN":
                    stt, best, diff, sug, ejaan_ = arbitrase_ejaan(att, _kmd(), kel, kec, city, prov, (stt, best, diff, sug))
                if stt == "KELURAHAN_TIDAK_ADA":
                    _kmd()
                if stt == "KELURAHAN_TIDAK_ADA" and kmd_:
                    # 3.15.21: kelurahan tidak ada di FINDIM -> rujukan resmi cadangan Kemendagri (patokan tetap FINDIM)
                    s2_, b2_, d2_, g2_ = check_admin(kmd_, kel, kec, city, prov)
                    if b2_ is not None:
                        stt, best, diff, sug, kmd_hit_ = s2_, b2_, d2_, g2_, b2_
                    elif g2_ and not sug:
                        sug = ["%s [Kemendagri]" % x for x in g2_]
                rep.append("  HP  %3d baris: %s / %s / %s / %s -> %s%s" % (
                    n, kel or "-", kec or "-", city or "-", prov or "-", stt,
                    " (kelurahan tidak ada di FINDIM; dibandingkan dengan data resmi Kemendagri)" if kmd_hit_ else
                    " (ejaan kelurahan HPDB sesuai data resmi Kemendagri; FINDIM menulis beda)" if ejaan_ == "FINDIM_SALAH"
                    else " (ejaan kelurahan HPDB beda; FINDIM dan Kemendagri sama-sama menulis '%s')" % nama_kel(best["kmd_sama"]["kel"])
                    if ejaan_ == "HPDB_SALAH" else ""))
                sf_best_[(kel, kec, city, prov)] = (stt, best)
                if stt == "OK":
                    ok_cmb_.add((kel, kec, city, prov))
                if ejaan_ == "FINDIM_SALAH":
                    fe_ = best["findim_ejaan"]
                    findim_ids.add(fe_["id"])
                    rep.append("      FINDIM: %s %s, Kec. %s, %s, %s -> ejaan kelurahan FINDIM '%s' beda dengan nama resmi "
                               "Kemendagri '%s' (kemungkinan salah ketik di FINDIM; laporkan ke pengelola FINDIM)" % (
                                   fe_["id"], fe_["kel"], fe_["kec"], fe_["city"], fe_["prov"], nama_kel(fe_["kel"]),
                                   nama_kel(best["kel"])))
                    pts_e_ = [p for r, p in data if tuple((r[i].strip() if i is not None and i < len(r) else "")
                                                          for i in ixk) == (kel, kec, city, prov)]
                    qc.append((QgsPointXY(sum(q.x() for q in pts_e_) / len(pts_e_), sum(q.y() for q in pts_e_) / len(pts_e_)),
                               "WARN_ADMIN_EJAAN_FINDIM_BEDA_RESMI",
                               "%d HP: kelurahan '%s' sesuai data resmi Kemendagri (%s: %s %s, Kec. %s, %s); FINDIM %s "
                               "menulis '%s' di kecamatan & kota yang sama (kemungkinan salah ketik di FINDIM). Wilayah HPDB "
                               "benar, bukan alasan reject; laporkan ejaan FINDIM ke pengelolanya" % (
                                   n, kel, best["id"], best["jenis"], best["kel"], best["kec"], best["city"],
                                   fe_["id"], nama_kel(fe_["kel"]))))
                if kmd_hit_ is not None:
                    pts_k_ = [p for r, p in data if tuple((r[i].strip() if i is not None and i < len(r) else "")
                                                          for i in ixk) == (kel, kec, city, prov)]
                    qc.append((QgsPointXY(sum(q.x() for q in pts_k_) / len(pts_k_), sum(q.y() for q in pts_k_) / len(pts_k_)),
                               "WARN_ADMIN_KELURAHAN_BELUM_DI_FINDIM",
                               "%d HP: %s %s belum ada di FINDIM; terdaftar di data resmi Kemendagri (%s: %s %s, Kec. %s, "
                               "%s). Minta FINDIM terbaru; sementara dinilai terhadap Kemendagri" % (
                                   n, kmd_hit_["jenis"].lower(), kel, kmd_hit_["id"], kmd_hit_["jenis"], kmd_hit_["kel"],
                                   kmd_hit_["kec"], kmd_hit_["city"])))
                if geser_:
                    rep.append("      ! kolom wilayah HPDB bergeser satu tingkat: seharusnya Kel. %s, Kec. %s, %s (%s)" % (
                        geser_[0]["kel"], geser_[0]["kec"], geser_[0]["city"], "; ".join(geser_[1])))
                if best and best.get("sumber") == "Kemendagri":
                    rep.append("      KEMENDAGRI: %s %s %s, Kec. %s, %s, %s" % (
                        best["id"], best["jenis"], best["kel"], best["kec"], best["city"], best["prov"]))
                elif best:
                    findim_ids.add(best["id"])
                    rep.append("      FINDIM: %s %s, Kec. %s, %s, %s (kode pos %s, region %s)" % (
                        best["id"], best["kel"], best["kec"], best["city"], best["prov"], best["pos"] or "-", best["reg"] or "-"))
                for sg in sug:
                    rep.append("      saran: %s" % sg)
                if stt == "OK":
                    ok_admin += n
                elif stt == "FINDIM_TIDAK_KONSISTEN":
                    # 3.15.8: pembandingnya cacat -> WARNING 'belum terverifikasi', bukan alasan reject
                    unv_admin += n
                    rep.append("      ! data FINDIM tidak konsisten (baris %s: %s) - wilayah HPDB BELUM TERVERIFIKASI, "
                               "bukan alasan reject; cek manual ke BAKP/peta dan minta FINDIM terbaru" % (best["id"], best["inkons"]))
                    hp_diffs.append("%d baris %s" % (n, _admin_diff_txt(stt, diff, best, kel, kec, city, prov)))
                    pts = [p for r, p in data if tuple((r[i].strip() if i is not None and i < len(r) else "") for i in ixk) == (kel, kec, city, prov)]
                    qc.append((QgsPointXY(sum(q.x() for q in pts) / len(pts), sum(q.y() for q in pts) / len(pts)),
                               "WARN_ADMIN_FINDIM_TIDAK_KONSISTEN",
                               "%d HP: %s/%s/%s; data FINDIM tidak konsisten - baris %s: %s. Wilayah HPDB belum terverifikasi, "
                               "bukan alasan reject; cek BAKP/peta dan minta FINDIM terbaru" % (
                                   n, kel, kec, city, best["id"], best["inkons"])))
                else:
                    bad_admin += n
                    hp_diffs.append("%d baris %s%s" % (n, _admin_diff_txt(stt, diff, best, kel, kec, city, prov),
                                                       ("; kemungkinan salah ketik, ejaan FINDIM: %s" % sug[0]) if sug else ""))
                    pts = [p for r, p in data if tuple((r[i].strip() if i is not None and i < len(r) else "") for i in ixk) == (kel, kec, city, prov)]
                    cx_ = sum(q.x() for q in pts) / len(pts)
                    cy_ = sum(q.y() for q in pts) / len(pts)
                    # 3.15.4: kelurahan yang tidak ditemukan di FINDIM LAMA (> 90 hari) dan tanpa ejaan mirip di kecamatan
                    # yang sama belum tentu salah (wilayah baru belum masuk FINDIM) -> WARNING 'minta FINDIM terbaru',
                    # selaras dengan perlakuan ID cluster yang belum terdaftar. Salah ketik (ada ejaan mirip) tetap ERROR.
                    # 3.15.8 (masukan pengguna 23 Nov 2026: kelurahan & kecamatan merujuk FINDIM, harus lebih sensitif):
                    # kelurahan yang tidak ada di FINDIM selalu ERROR, juga bila FINDIM sudah lama
                    lama_ = False
                    if stt == "BEDA_EJAAN_KELURAHAN":
                        # 3.15.32: kota & kecamatan benar, hanya ejaan kelurahan HPDB yang beda dari FINDIM
                        ks_ = best.get("kmd_sama")
                        qc.append((QgsPointXY(cx_, cy_), "ADMIN_BEDA_EJAAN_KELURAHAN",
                                   "%d HP: kelurahan tertulis '%s', FINDIM %s menulis '%s' (Kec. %s, %s)%s. Kecamatan dan "
                                   "kota sudah benar; tulis kelurahan persis seperti FINDIM" % (
                                       n, kel, best["id"], nama_kel(best["kel"]), best["kec"], best["city"],
                                       ("; data resmi %s juga '%s' (ejaan HPDB salah)" % (ks_["id"], nama_kel(ks_["kel"])))
                                       if ks_ else "")))
                    else:
                        qc.append((QgsPointXY(cx_, cy_), "WARN_ADMIN_KELURAHAN_BELUM_DI_FINDIM" if lama_ else "ADMIN_" + stt,
                               "%d HP: %s/%s/%s -> FINDIM %s%s" % (n, kel, kec, city,
                                                                   (("Kel. %s, Kec. %s, %s (kolom wilayah HPDB bergeser satu "
                                                                     "tingkat: %s)" % (best["kel"], best["kec"], best["city"],
                                                                                       "; ".join(geser_[1]))) if geser_ else
                                                                    "Kec. %s, %s" % (best["kec"], best["city"])) if best
                                                                   else "tidak ada",
                                                                   (". Mungkin maksudnya %s" % sug[0]) if sug else (
                                                                       "; file FINDIM yang dipakai sudah lama - belum tentu salah, "
                                                                       "minta FINDIM terbaru sebelum menolak" if lama_ else ""))))
                if best and ipos is not None:
                    pos = {r[ipos] for r, _ in data if ipos < len(r) and r[ipos] not in ("", "-")}
                    if best["pos"] and pos and pos != {best["pos"]}:
                        rep.append("      info: kode pos HPDB %s, FINDIM %s" % (", ".join(sorted(pos)), best["pos"]))
                        if tpl_on_ and stt == "OK":
                            # 3.15.18: kolom AG POSTAL_CODE wajib sama dengan FINDIM (arahan pengguna 2 Des 2026)
                            pb_ = [(meta[k_][0], r_[ipos].strip(), p_) for k_, (r_, p_) in enumerate(data)
                                   if ipos < len(r_) and r_[ipos].strip() not in ("", "-", best["pos"])
                                   and tuple((r_[i].strip() if i is not None and i < len(r_) else "") for i in ixk)
                                   == (kel, kec, city, prov)]
                            if pb_:
                                qc.append((QgsPointXY(sum(q_.x() for _a, _b, q_ in pb_) / len(pb_),
                                                      sum(q_.y() for _a, _b, q_ in pb_) / len(pb_)),
                                           "HPDB_KODE_POS_BEDA_FINDIM",
                                           "%d HP (baris %s): kode pos tertulis %s, FINDIM Kel. %s = %s" % (
                                               len(pb_), _tambah.rows_compact([a_ for a_, _b, _q in pb_], 8),
                                               ", ".join(sorted({b_ for _a, b_, _q in pb_})), best["kel"], best["pos"]),
                                           None, len(pb_), 0))
                if best and stt == "OK":
                    # 3.15.20 (arahan pengguna 4 Des 2026: "cek HPDB dan FINDIM jadi satu, sekali jalan"): cek tulisan
                    # ini bagian dari standar 3 Wilayah HPDB vs FINDIM, selalu aktif (tidak lagi menunggu TEMPLATE_STD),
                    # dan baris yang tulisannya beda dihitung 'beda dengan FINDIM' di status standar 3.
                    # 3.15.19 (keputusan pengguna 3 Des 2026: "utamanya harus identik dengan FINDIM"): tulisan
                    # AC-AF harus IDENTIK dengan kolom final FINDIM (bukan hanya wilayah yang sama: 'BITUNG' vs
                    # 'KOTA BITUNG', 'ACEH BESAR' vs 'KAB. ACEH BESAR' = reject). Kolom final kosong (ID baru) ->
                    # bukan reject; daftar wilayah template hanya sebagai catatan.
                    # 3.15.20: kolom final kosong -> acuan diturunkan dari kolom deskriptif FINDIM (cek ketat
                    # kelurahan s/d kota: 'MANEMBO NEMBO ATAS' vs FINDIM 'Manembo-nembo Atas' = reject)
                    fin_, turunan_ = findim_tulisan(att, best)
                    tulis_ = (kel, kec, city, prov)
                    rows_k_ = [(meta[k_][0], p_) for k_, (r_, p_) in enumerate(data)
                               if tuple((r_[i].strip() if i is not None and i < len(r_) else "") for i in ixk) == tulis_]
                    cpk_ = QgsPointXY(sum(q_.x() for _a, q_ in rows_k_) / max(1, len(rows_k_)),
                                      sum(q_.y() for _a, q_ in rows_k_) / max(1, len(rows_k_)))
                    lab4_ = ("SUBDISTRICT (AC)", "DISTRICT (AD)", "CITY (AE)", "PROVINCE (AF)")
                    lab4i_ = ("Kelurahan (kolom AC)", "Kecamatan (kolom AD)", "Kota/Kabupaten (kolom AE)",
                              "Provinsi (kolom AF)")
                    if len(fin_) == 4 and all(fin_):
                        # 3.15.20: penjelasan per kolom yang mudah dimengerti (arahan pengguna 4 Des 2026)
                        acu_ = "Kemendagri" if best.get("sumber") == "Kemendagri" else "FINDIM"
                        beda_ = ["%s tertulis '%s', %s '%s' -> %s" % (l_, a_ or "-", acu_, b_, jelaskan_beda_tulisan(a_, b_))
                                 for l_, a_, b_ in zip(lab4i_, tulis_, fin_) if a_ != b_]
                        if best.get("findim_ejaan"):
                            src_ = "data resmi %s untuk kelurahan (FINDIM %s mengeja '%s') dan FINDIM untuk kecamatan/kota/" \
                                   "provinsi" % (best["id"], best["findim_ejaan"]["id"], nama_kel(best["findim_ejaan"]["kel"]))
                        elif best.get("sumber") == "Kemendagri":
                            src_ = "data resmi %s (kelurahan belum ada di FINDIM)" % best["id"]
                        else:
                            src_ = "FINDIM %s%s" % (best["id"], " kolom deskriptif '%s / %s / %s', kolom final kosong" % (
                                best["kel"], best["kec"], best["city"]) if turunan_ else "")
                        if beda_ and rows_k_:
                            ok_admin -= n
                            tulis_beda_ += n
                            tulis_txt_.append("%d baris: %s" % (n, "; ".join(beda_)))
                            rep.append("      ! REJECT tulisan wilayah HPDB tidak identik dengan %s:" % src_)
                            for b_ in beda_:
                                rep.append("          - %s" % b_)
                            rep.append("          seharusnya ditulis: %s / %s / %s / %s" % tuple(fin_))
                            qc.append((cpk_, "HPDB_WILAYAH_BEDA_FINDIM",
                                       "%d HP (baris %s): %s. Seharusnya ditulis persis %s: %s (%s)" % (
                                           len(rows_k_), _tambah.rows_compact([a_ for a_, _q in rows_k_], 8),
                                           "; ".join(beda_), acu_, " / ".join(fin_), src_), None, len(rows_k_), 0))
                        elif rows_k_:
                            rep.append("      tulisan wilayah identik dengan %s: %s" % (src_, " / ".join(fin_)))
                    else:
                        try:
                            from . import hpdb_alat as _hal
                            w_ = _hal.wilayah_fn(att, _hal.load_master(_hal.find_template(funnel_dir)))(*tulis_)
                        except Exception as e:
                            _log.note(e)
                            w_ = {}
                        tx_ = "FINDIM %s: kolom final (ioh_final_*) kosong, tulisan wilayah belum bisa dipastikan identik" % (
                            best["id"])
                        if w_.get("kel") and w_.get("lemah"):
                            bt_ = ["%s '%s' -> '%s'" % (l_, a_ or "-", b_) for l_, a_, b_ in zip(
                                lab4_ + ("POSTAL_CODE (AG)",), tulis_ + (
                                    ", ".join(sorted({r_[ipos].strip() for r_, _p in data if ipos is not None
                                                      and ipos < len(r_)})) if ipos is not None else "",),
                                (w_["kel"], w_["kec"], w_["city"], w_["prov"], w_.get("pos", ""))) if b_ and a_ != b_]
                            tx_ += ("; menurut daftar wilayah template: " + "; ".join(bt_)) if bt_ else \
                                "; sama dengan daftar wilayah template"
                        rep.append("      catatan: " + tx_)
                        if rows_k_:
                            qc.append((cpk_, "INFO_HPDB_WILAYAH_FINDIM_FINAL_KOSONG", "%d HP: %s" % (len(rows_k_), tx_)))
                if best and ireg is not None:
                    reg = {r[ireg] for r, _ in data if ireg < len(r) and r[ireg] not in ("", "-")}
                    if best["reg"] and reg and reg != {best["reg"]}:
                        rep.append("      info: BUSINESS_AREA HPDB %s, region FINDIM %s" % (", ".join(sorted(reg)), best["reg"]))
            # sheet tiang di HPDB (kolom PROVINSI/KOTA/KECAMATAN/KELURAHAN)
            hp_cmb_ = sorted(combos([r for r, _ in data], ixk).items(), key=lambda kv: -kv[1])
            # hanya bila wilayah mayoritas sheet homepass sendiri sesuai FINDIM (bila tidak, sheet lain tetap dicek ke FINDIM)
            hp_admin_ = hp_cmb_[0][0][:3] if hp_cmb_ and hp_cmb_[0][1] >= 0.5 * len(data) and \
                hp_cmb_[0][0] in ok_cmb_ else None
            for sname, srows in getattr(self, "_sheets", []):
                if sname == getattr(self, "_hp_sheet", None):
                    continue          # sheet homepass sudah dicek di atas
                hi = None
                for i, r in enumerate(srows[:10]):
                    nr = [self._norm(c) for c in r]
                    if "KELURAHAN" in nr and "KECAMATAN" in nr:
                        hi = i
                        break
                if hi is None:
                    continue
                nr = [self._norm(c) for c in srows[hi]]
                ix = [nr.index(k) if k in nr else None for k in ("KELURAHAN", "KECAMATAN", "KOTA", "PROVINSI")]
                for (kel, kec, city, prov), n in combos(srows[hi + 1:], ix).items():
                    if self._norm(kel) in ("KELURAHAN", "SUBDISTRICT"):
                        continue
                    # 3.10.0: bandingkan dulu dengan wilayah sheet homepass (sudah dicek ke FINDIM). Kolom yang tertukar
                    # (KECAMATAN berisi nama kelurahan) dulu dicocokkan ke FINDIM dan menghasilkan wilayah jauh (review
                    # Suka Karya 2026: sheet tiang RT 16 -> 'Kabupaten Kerinci, Air Hangat Barat').
                    st_hp_, tx_hp_ = _kons.admin_vs_hp_sheet((kel, kec, city), hp_admin_) if hp_admin_ else ("", "")
                    if st_hp_ == "SAMA":
                        continue
                    if st_hp_ == "TERTUKAR":
                        other_bad.append((sname.strip(), n, "(%s)" % tx_hp_))
                        rep.append("  Sheet %s, %d baris: %s / %s / %s / %s -> %s" % (
                            sname.strip(), n, kel, kec, city, prov, tx_hp_))
                        continue
                    stt, best, diff, sug = check_admin(att, kel, kec, city, prov)
                    if stt == "BEDA_EJAAN_KELURAHAN":
                        stt, best, diff, sug, _ej = arbitrase_ejaan(att, _kmd(), kel, kec, city, prov, (stt, best, diff, sug))
                    if stt != "OK":
                        other_bad.append((sname.strip(), n, _admin_diff_txt(stt, diff, best, kel, kec, city, prov)))
                        rep.append("  Sheet %s, %d baris: %s / %s / %s / %s -> %s%s" % (
                            sname.strip(), n, kel, kec, city, prov, stt,
                            (" (FINDIM: Kec. %s, %s, %s)" % (best["kec"], best["city"], best["prov"])) if best else ""))
            # cluster terdaftar di OLT CLUSTER?
            # 3.15.40: hanya bila sheet OLT CLUSTER memang dibaca (FINDIM dari tautan = sheet FINDIM 2024 saja; tanpa
            # sheet OLT semua cluster akan keliru dianggap 'tidak terdaftar')
            if cl_id and not any(re.search(r"olt\s*cluster", s_, re.IGNORECASE) for s_ in att.get("sheets") or []):
                rep.append("  ID cluster %s tidak dicek ke OLT CLUSTER (FINDIM hanya sheet %s)" % (
                    cl_id, ", ".join(att.get("sheets") or []) or "-"))
            elif cl_id:
                olt_reg = att["olt"].get(cl_id)
                if olt_reg:
                    rep.append("  ID cluster %s terdaftar: %s -> %s" % (cl_id, olt_reg[0], olt_reg[1]))
                else:
                    # ID lebih baru dari semua ID berawalan sama di FINDIM = cluster baru (mis. hasil pecah cluster) yang
                    # belum masuk FINDIM -> WARNING minta FINDIM terbaru; ID di tengah rentang yang tidak ada = curiga
                    # salah ketik -> ERROR + saran ID bernama mirip (review Jambi 2026: 21100241130/31 pecahan 21100234657)
                    same_ = [int(k_) for k_ in att["olt"] if str(k_).isdigit() and len(str(k_)) == len(cl_id)
                             and str(k_)[:7] == cl_id[:7]]
                    newer_ = bool(same_) and int(cl_id) > max(same_)
                    import difflib as _dl
                    lab_ = re.sub(r"[^A-Z0-9 ]", " ", cluster_label(outdir, hpdb).upper())
                    # 3.15.3: batas atas murah (real_quick_ratio/quick_ratio) dulu; ratio() penuh hanya untuk nama yang masih
                    # mungkin >= 0,6. Hasil sama, tetapi tidak lagi +-5 detik per cluster yang ID-nya belum ada di FINDIM.
                    sm_ = _dl.SequenceMatcher(None)
                    sm_.set_seq1(lab_)
                    sug_ = []
                    for k_, v_ in att["olt"].items():
                        nm_ = re.sub(r"[^A-Z0-9 ]", " ", str(v_[0]).upper())
                        if 2.0 * min(len(lab_), len(nm_)) < 0.6 * (len(lab_) + len(nm_)):
                            continue          # batas atas dari panjang saja (= real_quick_ratio) sebelum menyiapkan pembanding
                        sm_.set_seq2(nm_)
                        if sm_.real_quick_ratio() >= 0.6 and sm_.quick_ratio() >= 0.6:
                            sug_.append((sm_.ratio(), k_, v_[0]))
                    sug_ = sorted(sug_, reverse=True)[:1]
                    sug_txt = ("; nama mirip di FINDIM: %s %s" % (sug_[0][1], sug_[0][2])) if sug_ and sug_[0][0] >= 0.6 else ""
                    if not newer_ and findim_stale_:
                        # 3.15.4: FINDIM lama -> WARNING (dulu ERROR di daftar temuan padahal remarks hanya mencatatnya)
                        rep.append("  ! ID cluster %s belum ada di OLT CLUSTER - file FINDIM sudah lama, minta FINDIM terbaru%s"
                                   % (cl_id, sug_txt))
                        qc.append((data[0][1], "INFO_ADMIN_ID_CLUSTER_TIDAK_TERDAFTAR",
                                   "ID %s belum ada di OLT CLUSTER; file FINDIM yang dipakai sudah lama (lebih dari 90 hari) - "
                                   "minta FINDIM terbaru sebelum menolak%s" % (cl_id, sug_txt)))
                    elif newer_:
                        rep.append("  ! ID cluster %s belum ada di OLT CLUSTER - ID ini lebih baru dari ID terbesar di FINDIM "
                                   "(%d): kemungkinan cluster baru belum terdaftar, minta FINDIM terbaru%s" % (cl_id, max(same_), sug_txt))
                        qc.append((data[0][1], "INFO_ADMIN_ID_CLUSTER_TIDAK_TERDAFTAR",
                                   "ID %s belum ada di OLT CLUSTER; lebih baru dari ID terbesar FINDIM %d (cluster baru/pecahan?) - "
                                   "minta FINDIM terbaru sebelum menolak%s" % (cl_id, max(same_), sug_txt)))
                    else:
                        rep.append("  ! ID cluster %s TIDAK ada di sheet OLT CLUSTER%s" % (cl_id, sug_txt))
                        qc.append((data[0][1], "ADMIN_ID_CLUSTER_TIDAK_TERDAFTAR",
                                   "ID %s tidak ada di OLT CLUSTER%s" % (cl_id, sug_txt)))
            # Status dari sheet HOMEPASS (data yang masuk sistem). Sheet lain (mis. daftar tiang) = info.
            if bad_admin:
                t3 = "sheet HP: %d baris beda dengan FINDIM (%s)" % (bad_admin, "; ".join(hp_diffs[:2]))
            elif unv_admin:
                t3 = ("sheet HP: %d baris BELUM TERVERIFIKASI - data FINDIM tidak konsisten (%s)%s"
                      % (unv_admin, "; ".join(hp_diffs[:2]), ("; %d baris sesuai FINDIM" % ok_admin) if ok_admin else ""))
            elif not tulis_beda_:
                t3 = "sheet HP: %d baris sesuai FINDIM" % ok_admin
            else:
                t3 = "sheet HP: %d baris wilayah sesuai FINDIM" % ok_admin if ok_admin else "sheet HP:"
            if tulis_beda_:
                # 3.15.20: satu cek HPDB = FINDIM; tulisan tidak identik = WARNING (bukan reject)
                t3 += ("%s%d baris tulisan TIDAK IDENTIK FINDIM (reject): %s" % (
                    " " if t3.endswith(":") else "; ", tulis_beda_, " | ".join(tulis_txt_[:2])))
            if other_bad:
                t3 += "; info sheet %s" % "; sheet ".join("'%s' %d baris %s" % x for x in other_bad[:2])
                rep.append("  Catatan: status standar 3 dihitung dari sheet homepass. Sheet lain hanya info, tetap rapikan.")
            std[3] = (bad_admin == 0 and unv_admin == 0 and tulis_beda_ == 0, t3)   # tidak konsisten/tulisan beda -> [CEK]
        elif kmz_only:
            std[3] = (None, "tidak dicek: HPDB tidak ada")
        else:
            rep.append("  hpdb_attributes*.xlsx tidak ada di folder referensi (cek dilewati)")
            std[3] = (None, "tidak dicek: file FINDIM (hpdb attributes*.xlsx) tidak ada di folder data referensi")

        # ===== 4. Cek boundary: BOUNDARY cluster + Funnel =====
        hp_xy = [(p.x(), p.y(), (r[iid] if iid is not None else "HP")) for r, p in data]
        hid_row = {(r[iid] if iid is not None else "HP"): meta[k][0] for k, (r, p) in enumerate(data)}   # ID -> baris HPDB
        ci_cn = _col("CLUSTER_NAME")
        hid_cn = {(r[iid] if iid is not None else "HP"): (r[ci_cn].strip() if ci_cn is not None and ci_cn < len(r) else "")
                  for r, p in data}
        # 3.15.64 (TEGAL KEJAMBON RW 03, 21 Des 2026): koordinat HPDB bukan lokasi cluster ini (kolom lat/lon disalin dari
        # cluster lain, 8 km dari titik HP KMZ; 201 baris satu koordinat). Dulu Funnel, status desain, colo FDT dan desain
        # lama ikut dinilai di lokasi salah itu ('Funnel cluster ini RW 006 PECABEAN [OK]'). Bila hampir semua baris HPDB
        # tanpa pasangan di KMZ DAN median jarak HPDB ke titik HP KMZ terdekat > 500 m, cek berbasis LOKASI memakai titik
        # HP KMZ (titik survei). Cek HPDB sendiri (jarak ke tiang, BOUNDARY, duplikat, salinan) tetap dari koordinat HPDB.
        hp_xy_lok_, lok_kmz_ = hp_xy, None
        try:
            kh_ = [g_ for g_, _n in kmz_hp[:kmz_ev0]] if (kmz_hp and not kmz_only) else []
            if len(data) >= 10 and len(kh_) >= 0.5 * len(data) and len(kmz_pair_) <= 0.1 * len(data):
                import math as _mt_

                def _m_(ax, ay, bx, by):
                    return _mt_.hypot((ax - bx) * 111320.0 * _mt_.cos(_mt_.radians(ay)), (ay - by) * 110574.0)
                st_ = max(1, len(hp_xy) // 300)
                dd_ = sorted(min(_m_(x_, y_, g_.x(), g_.y()) for g_ in kh_) for x_, y_, _h in hp_xy[::st_])
                med_ = dd_[len(dd_) // 2]
                if med_ > 500.0:
                    lok_kmz_ = med_
                    hp_xy_lok_ = [(g_.x(), g_.y(), "titik KMZ %s" % (n_ or "-")) for g_, n_ in kmz_hp[:kmz_ev0]]
        except Exception as e_lok:
            _log.note(e_lok)
        rem_hints = {}     # kode temuan -> [(frasa panjang, frasa pendek)] untuk remarks otomatis
        funnel_files, funnel_info = [], []
        if funnel_dir and os.path.isdir(funnel_dir):
            cands = ref_files(funnel_dir, "funnel")
            for pth, tgl, nver in latest_per_kind(cands):
                funnel_files.append(pth)
                umur = (_dt.date.today() - tgl).days
                funnel_info.append("%s (tanggal %s, %d hari lalu%s)" % (
                    os.path.basename(pth), tgl.strftime("%d-%m-%Y"), umur,
                    ", %d versi lama diabaikan" % (nver - 1) if nver > 1 else ""))
                if umur > 2:
                    qc_warn = "PERINGATAN: data Funnel %s sudah %d hari; minta versi terbaru." % (os.path.basename(pth), umur)
                    feedback.reportError(qc_warn, fatalError=False)
                    rep.append("  " + qc_warn)
        rep.append("")
        rep.append("BOUNDARY")
        if lok_kmz_:
            rep.append("  ! LOKASI HPDB SALAH: koordinat HPDB rata-rata +-%.0f m dari titik HP KMZ (%d dari %d baris tanpa "
                       "pasangan): Funnel, status desain, colo dan desain lama dinilai dari %d titik HP KMZ (lokasi survei)"
                       % (lok_kmz_, len(data) - len(kmz_pair_), len(data), len(hp_xy_lok_)))
        cname = cluster_label(outdir, hpdb)
        # Pita ragu (pass / review / fail): titik HP berasal dari GPS ponsel (rata-rata 4,9 m langit terbuka, 7-13 m
        # urban) dan garis BOUNDARY digambar tangan -> HP yang hanya beberapa meter di luar garis = INFO "di tepi".
        bnd_tol = float(qcp("boundary_edge_tol_m", 10.0))
        edge_own = []
        if own_bnd:
            out_own = []
            for x, y, hid in hp_xy:
                if any(in_poly(x, y, g) for g in own_bnd):
                    continue
                d = min(dist_to_poly_m(x, y, g) for g in own_bnd)
                if d <= bnd_tol:
                    edge_own.append((x, y, hid))
                    qc.append((QgsPointXY(x, y), "INFO_HP_TEPI_BOUNDARY",
                               "%s %.1f m di luar garis BOUNDARY (dalam toleransi GPS %.0f m)" % (hid, d, bnd_tol),
                               None, round(d, 1), bnd_tol))
                else:
                    out_own.append((x, y, hid))
                    qc.append((QgsPointXY(x, y), "HP_LUAR_BOUNDARY",
                               "%s %.1f m di luar BOUNDARY cluster (> %.0f m)" % (hid, d, bnd_tol), None, round(d, 1), bnd_tol))
            rep.append("  BOUNDARY di KMZ cluster      : %d poligon" % len(own_bnd))
            if bnd_tebak and hp_xy:
                rep.append("  ! folder BOUNDARY tidak dikenali: poligon '%s' (folder '%s', %s) dipakai sebagai BOUNDARY"
                           % (bnd_tebak[1], bnd_tebak[0], bnd_tebak[2]))
                qc.append((QgsPointXY(hp_xy[0][0], hp_xy[0][1]), "INFO_BOUNDARY_NAMA_FOLDER",
                           "Folder BOUNDARY KMZ bernama '%s' (tidak baku); poligon '%s' (%s) dikenali dari isinya dan dipakai "
                           "sebagai BOUNDARY cluster. Sebaiknya ganti nama folder menjadi BOUNDARY" % bnd_tebak))
            rep.append("  HP di luar BOUNDARY sendiri  : %d (> %.0f m dari garis)" % (len(out_own), bnd_tol))
            rep.append("  HP di tepi BOUNDARY (info)   : %d (<= %.0f m dari garis; galat GPS ponsel)" % (len(edge_own), bnd_tol))
        else:
            out_own = []
            rep.append("  BOUNDARY di KMZ cluster      : tidak ditemukan (cek dilewati)")
            # 3.15.8: KMZ tanpa BOUNDARY = berkas tidak lengkap; cakupan izin & HP di luar cluster tidak bisa dicek
            # (uji Tegal Pedagangan RW 04 21-11-2026: dulu hanya '[--] tidak dicek')
            if hp_xy:
                qc.append((QgsPointXY(hp_xy[0][0], hp_xy[0][1]), "BOUNDARY_TIDAK_ADA",
                           "KMZ cluster tidak memuat poligon BOUNDARY: batas wilayah cluster (cakupan izin, HP/tiang di luar "
                           "cluster, irisan dengan cluster lain) tidak bisa diperiksa. Lengkapi BOUNDARY di KMZ"))
        # 3.13.0: tiang & jalur di luar BOUNDARY cluster ini. Izin warga (BAKP) dan survei berlaku untuk wilayah cluster;
        # tiang baru di luar wilayah itu belum tentu tercakup izinnya. Toleransi sama dengan HP (bnd_tol, galat GPS ponsel +
        # garis digambar tangan). Di BOUNDARY cluster saudara 1 PIC -> catatan (dinilai ulang di bagian 1 PIC).
        if own_bnd and route_int:
            try:
                def _out_d(x_, y_):
                    if any(in_poly(x_, y_, g_) for g_ in own_bnd):
                        return 0.0
                    return min(dist_to_poly_m(x_, y_, g_) for g_ in own_bnd)
                n_tl_ = 0
                for i_, p_ in enumerate(poles):
                    d_ = _out_d(p_.x(), p_.y())
                    if d_ <= bnd_tol:
                        continue
                    n_tl_ += 1
                    ex_ = kinds[i_] == "existing"
                    qc.append((p_, "INFO_TIANG_EP_LUAR_BOUNDARY" if ex_ else "WARN_TIANG_LUAR_BOUNDARY",
                               "%s (%s) %.1f m di luar BOUNDARY cluster (> %.0f m)%s; tikor %.6f, %.6f" % (
                                   names[i_] or "tiang", "EP" if ex_ else "NP", d_, bnd_tol,
                                   ": tiang eksisting, cukup dicatat" if ex_ else
                                   ": pastikan izin (BAKP) mencakup lokasi tiang ini atau masukkan ke boundary/cluster yang "
                                   "benar", p_.y(), p_.x()), None, round(d_, 1), bnd_tol))
                # jalur: sampel tiap +-2 m di setiap ruas; bentangan berurutan di luar boundary digabung
                runs_, cur_, prev_b_ = [], None, None
                for ka_, kb_, L_, a_, b_ in seg_list:
                    # bentangan hanya diteruskan ke ruas berikutnya bila ruas itu BERSAMBUNG (titik awal = titik akhir
                    # ruas sebelumnya); tanpa ini ujung satu jalur disambung ke jalur lain = garis lompatan di peta
                    if cur_ is not None and (prev_b_ is None or abs(a_.x() - prev_b_.x()) > 1e-7
                                             or abs(a_.y() - prev_b_.y()) > 1e-7):
                        runs_.append(cur_)
                        cur_ = None
                    prev_b_ = b_
                    n_s_ = max(1, int(L_ / 2.0))
                    for j_ in range(n_s_):
                        t_ = (j_ + 0.5) / n_s_
                        x_, y_ = a_.x() + t_ * (b_.x() - a_.x()), a_.y() + t_ * (b_.y() - a_.y())
                        if _out_d(x_, y_) > bnd_tol:
                            if cur_ is None:
                                cur_ = [0.0, []]
                            cur_[0] += L_ / n_s_
                            cur_[1].append(QgsPointXY(x_, y_))
                        elif cur_ is not None:
                            runs_.append(cur_)
                            cur_ = None
                if cur_ is not None:
                    runs_.append(cur_)
                runs_ = [r_ for r_ in runs_ if r_[0] >= bnd_tol and len(r_[1]) >= 2]
                for L_r_, pts_r_ in runs_:
                    qc.append((line_mid(pts_r_), "WARN_JALUR_LUAR_BOUNDARY",
                               "Jalur kabel %.0f m di luar BOUNDARY cluster (> %.0f m dari garis): bila jalur feeder ke FDT/"
                               "cluster lain, sebutkan di desain; bila jalur distribusi, perluas boundary atau pindahkan "
                               "jalurnya" % (L_r_, bnd_tol), pts_r_, round(L_r_, 1), bnd_tol))
                rep.append("  Tiang di luar BOUNDARY       : %d; jalur di luar BOUNDARY: %d bentangan, %.0f m (> %.0f m)"
                           % (n_tl_, len(runs_), sum(r_[0] for r_ in runs_), bnd_tol))
            except Exception as e_bt:
                _log.note(e_bt)
        # 3.9.5: area tanpa izin / tanpa ruang yang digambar vendor di folder BOUNDARY (mis. 'TIDAK DAPAT IZIN', 'NO SPACE')
        # 3.15.8 (keputusan pengguna 24 Nov 2026): 'NO SPACE' = LAHAN KOSONG (ruang tanpa rumah), BUKAN tolak izin. Uji
        # Wangurer Utara 1-5 & Kertajaya RW 07: puluhan poligon NO SPACE (serpihan 0-100 m2 sampai seluas RW) membuat
        # 4-38 tiang 'di area tanpa izin' -> semua reject. Tiang & jalur yang lewat lahan kosong boleh; HP di dalamnya =
        # catatan cek poligon. Yang tetap alasan reject: area bertuliskan tidak dapat izin / tanpa izin / ditolak / DROP.
        hp_excl = []
        if excl_bnd:
            kosong_ = [(g_, n_) for g_, n_ in excl_bnd if NOSPACE_RX.search(n_ or "")]
            tolak_ = [(g_, n_) for g_, n_ in excl_bnd if not NOSPACE_RX.search(n_ or "")]
            names_x_ = sorted({n_ or "(tanpa nama)" for _g, n_ in tolak_})
            hp_kosong_ = []
            for x, y, hid in hp_xy:
                hit_ = next((n_ for g_, n_ in tolak_ if in_poly(x, y, g_)), None)
                if hit_ is not None:
                    hp_excl.append(hid)
                    qc.append((QgsPointXY(x, y), "HP_DI_AREA_TANPA_IZIN",
                               "%s di dalam area '%s' (ditandai vendor di folder BOUNDARY): rumah di area tanpa izin "
                               "tidak boleh masuk HPDB - keluarkan HP atau perbarui izin" % (hid, hit_ or "-")))
                elif any(in_poly(x, y, g_) for g_, _n in kosong_):
                    hp_kosong_.append((x, y, hid))
            # 3.15.59 (KANDANG LIMUN RW 04, 18 Des 2026): HP > NOSPACE_TOL_M di dalam poligon NO SPACE = data saling
            # bertentangan (surveyor sendiri menandai lahan itu tanpa rumah) -> REJECT HP_DI_AREA_NO_SPACE. HP <= toleransi
            # dari tepi (garis NO SPACE digambar menempel atap/pagar) tetap WARN_HP_DI_AREA_NO_SPACE
            dalam_ns_, tepi_ns_ = [], []
            for x_, y_, h_ in hp_kosong_:
                d_ns_ = min(dist_to_poly_m(x_, y_, g_) for g_, _n in kosong_ if in_poly(x_, y_, g_))
                (dalam_ns_ if d_ns_ > NOSPACE_TOL_M else tepi_ns_).append((x_, y_, h_, d_ns_))
            if dalam_ns_:
                qc.append((QgsPointXY(dalam_ns_[0][0], dalam_ns_[0][1]), "HP_DI_AREA_NO_SPACE",
                           "%d HP di dalam poligon 'NO SPACE' (lahan kosong) yang digambar surveyor di folder BOUNDARY: %s. "
                           "Surveyor menandai lahan itu tanpa rumah, tetapi HP ditaruh di dalamnya (data bertentangan): "
                           "cek di citra, lalu perbaiki koordinat HP atau poligon NO SPACE" % (
                               len(dalam_ns_), ", ".join("%s (baris %s, %.1f m dari tepi; %.6f, %.6f)" % (
                                   h_, hid_row.get(h_, "-"), d_, y_, x_) for x_, y_, h_, d_ in dalam_ns_[:4])
                               + (" dst" if len(dalam_ns_) > 4 else "")),
                           [QgsPointXY(x_, y_) for x_, y_, _h, _d in dalam_ns_[:50]], len(dalam_ns_), 0))
            if tepi_ns_:
                qc.append((QgsPointXY(tepi_ns_[0][0], tepi_ns_[0][1]), "WARN_HP_DI_AREA_NO_SPACE",
                           "%d HP berada di tepi dalam poligon 'NO SPACE' (lahan kosong, <= %.0f m dari garis) di folder "
                           "BOUNDARY: %s. Cek di citra; rapikan garis NO SPACE atau koordinat HP" % (
                               len(tepi_ns_), NOSPACE_TOL_M, ", ".join("%s (%.1f m)" % (h_, d_) for _x, _y, h_, d_ in tepi_ns_[:6])
                               + (" dst" if len(tepi_ns_) > 6 else "")),
                           [QgsPointXY(x_, y_) for x_, y_, _h, _d in tepi_ns_[:50]], len(tepi_ns_), 0))
            pole_excl_ = []
            for k_, pp_ in enumerate(poles):
                hit_ = next((n_ for g_, n_ in tolak_ if in_poly(pp_.x(), pp_.y(), g_)), None)
                if hit_ is not None:
                    pole_excl_.append(names[k_] or "tiang")
                    qc.append((pp_, "TIANG_DI_AREA_TANPA_IZIN",
                               "%s di dalam area '%s' (ditandai vendor di folder BOUNDARY): pindahkan tiang keluar area "
                               "tanpa izin" % (names[k_] or "tiang", hit_ or "-")))
            n_pole_kosong_ = sum(1 for pp_ in poles if any(in_poly(pp_.x(), pp_.y(), g_) for g_, _n in kosong_))
            len_x_ = 0.0
            first_x_ = None
            for _ka, _kb, L_, a_, b_ in seg_list if tolak_ else []:
                n_s = max(1, int(L_ // 2.0))
                for i_ in range(n_s):
                    t_ = (i_ + 0.5) / n_s
                    mx_, my_ = a_.x() + (b_.x() - a_.x()) * t_, a_.y() + (b_.y() - a_.y()) * t_
                    if any(in_poly(mx_, my_, g_) for g_, _n in tolak_):
                        len_x_ += L_ / n_s
                        first_x_ = first_x_ or QgsPointXY(mx_, my_)
            if len_x_ >= 5.0:
                qc.append((first_x_, "WARN_JALUR_LEWAT_AREA_TANPA_IZIN",
                           "jalur kabel +-%.0f m melewati area tanpa izin (%s): pastikan izin lintasan atau "
                           "geser jalur" % (len_x_, ", ".join(names_x_[:3])), None, round(len_x_, 1), 0))
            rep.append("  Area tanpa izin di BOUNDARY  : %d poligon (%s): HP di dalam %d, tiang %d, jalur +-%.0f m" % (
                len(tolak_), ", ".join(names_x_[:4]) or "-", len(hp_excl), len(pole_excl_), len_x_))
            if kosong_:
                rep.append("  Lahan kosong (NO SPACE)      : %d poligon: HP di dalam %d (> %.0f m dari tepi, reject: %d; di tepi, "
                           "dicek: %d), tiang %d (boleh, bukan alasan reject)" % (
                               len(kosong_), len(hp_kosong_), NOSPACE_TOL_M, len(dalam_ns_), len(tepi_ns_), n_pole_kosong_))
        near, mine, out_fun, edge_fun, mine_status = [], None, [], [], ""
        fkembar_ = {}       # 3.15.74: nama Funnel di sekitar yang dipakai > 1 ID cluster -> {ID}

        def _nmf(nm_, id_):
            """Nama Funnel; ditambah ID bila nama itu dipakai lebih dari satu cluster di sekitar."""
            return "%s (ID %s)" % (nm_, id_) if id_ and _nama_persis(nm_) in fkembar_ else nm_

        def _kunci_nama(nm_, id_):
            return _base(nm_) + ("#" + id_ if nm_ and id_ and _nama_persis(nm_) in fkembar_ else "")
        luar_funnel_ = []   # 3.15.58: HP di luar SEMUA poligon Funnel (Funnel cluster ini tidak ada)
        out_fun_h = []      # 3.15.31: koordinat HPDB di luar Funnel, titik KMZ rumah yang sama di dalam
        # standar 2 dan 5 ditulis per bagian (seg_text): Funnel/RFS terpisah dari BOUNDARY KMZ dan dari cek lintas cluster
        s2 = {"funnel": (None, "tidak dicek, data Funnel belum diisi"), "lintas": [], "notes": []}
        seg5_kmz = (("HP di luar BOUNDARY KMZ", (len(out_own) == 0 and not hp_excl),
                     "%d HP lebih dari %.0f m di luar garis%s%s" % (
                         len(out_own), bnd_tol,
                         ("; %d di tepi (<= %.0f m, dalam galat GPS, info)" % (len(edge_own), bnd_tol)) if edge_own else "",
                         ("; %d HP di area tanpa izin" % len(hp_excl)) if hp_excl else ""))
                    if own_bnd else ("HP di luar BOUNDARY KMZ", None, "tidak dicek, BOUNDARY tidak ada di KMZ"))
        std[2] = (None, seg_text([("Funnel/RFS",) + s2["funnel"]]))
        std[5] = (len(out_own) == 0 and not hp_excl if own_bnd else None,
                  seg_text([("HP di luar Funnel", None, "tidak dicek, data Funnel belum diisi"), seg5_kmz]))
        hp_xy_f_ = hp_xy_lok_     # 3.15.64: lokasi Funnel = titik HP KMZ bila koordinat HPDB salah lokasi
        if funnel_files:
            feedback.setProgressText("4/4 Checking service boundaries")
            xs = [h[0] for h in hp_xy_f_]
            ys = [h[1] for h in hp_xy_f_]
            m = 0.01  # +- 1 km
            fext = (min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m)
            near, fun_err = [], []
            for fp in funnel_files:
                try:
                    # 3.15.16: sumber (nama file Funnel tanpa ekstensi, mis. 'ALL FUNNEL IOH (NEW CITY) 27112026')
                    # hanya untuk layer tampilan FUNNEL_SEKITAR; salinan dict agar cache bersama tidak berubah
                    src_ = os.path.splitext(os.path.basename(fp))[0]
                    near.extend(dict(f_, src=src_) for f_ in cached_read("funnel", fp, fext, read_funnel, feedback))
                except Exception as e:      # file rusak / unduhan terpotong: jangan hentikan Run
                    fun_err.append("%s (%s)" % (os.path.basename(fp), str(e)[:120]))
                    feedback.reportError("Service boundary file not readable, possibly damaged or incompletely downloaded: %s"
                                         % fun_err[-1], fatalError=False)
            near = _funnel_unik(near, funnel_files)
            hits, kpoly = {}, {}
            for x, y, hid in hp_xy_f_:
                for f in near:
                    bb = f["bb"]
                    if bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3] and in_poly(x, y, f["poly"]):
                        k_ = _kunci_funnel(f)
                        hits.setdefault(k_, []).append((x, y, hid))
                        kpoly.setdefault(k_, []).append(f["poly"])
            # funnel milik cluster ini = Boundary Funnel / RFS EXTENSION yang memuat HP terbanyak
            cand = [(len(v), k) for k, v in hits.items() if not k[0].upper().startswith("RFS DONE")]
            for f in near:
                if f.get("id") and not f["grp"].upper().startswith("RFS DONE"):
                    fkembar_.setdefault(_nama_persis(f["name"]), set()).add(f["id"])
            for k_ in [k_ for k_, v_ in fkembar_.items() if len(v_) < 2]:
                del fkembar_[k_]
            if cand:
                mine = max(cand)[1]
                # 3.15.14 (WAILAN Ling. 04, 1 Des 2026): Funnel yang terdaftar di FINDIM dengan ID cluster ini menang atas
                # 'paling banyak HP'. HPDB 2547840590 memuat 31 HP Ling. 4 + 33 HP Ling. 5 -> dulu Ling. 5 dianggap milik
                # sendiri dan Ling. 4 (cluster ini!) dilaporkan sebagai 'cluster lain digabung'.
                try:
                    id_own_ = str(cl_id0 or "")
                    reg_own_ = next((v_[0] for i_, v_ in ((att or {}).get("olt") or {}).items()
                                     if id_own_ and str(i_) == id_own_), None)
                except Exception:
                    reg_own_ = None
                # 3.15.74: ID cluster di Funnel sendiri yang pertama; nama hanya bila ID tidak ada di berkas Funnel
                by_cid_ = [c_ for c_ in cand if id_own_ and c_[1][4] == id_own_ and c_[0] >= 0.2 * len(hp_xy_f_)]
                if by_cid_:
                    mine = max(by_cid_)[1]
                elif reg_own_:
                    by_id_ = [c_ for c_ in cand if _base(c_[1][1]) == _base(str(reg_own_)) and c_[0] >= 0.2 * len(hp_xy_f_)]
                    if by_id_:
                        mine = max(by_id_)[1]
            # Cluster lain DIGABUNG ke HPDB/KMZ ini (review Minahasa 2026: 36 HP Lingkungan 1-Tuutu, ID 2547640212, di
            # dalam HPDB 2547640211): sekelompok besar HP di satu Funnel aktif milik cluster lain = satu akar masalah,
            # dilaporkan SEKALI (bukan 36 'HP di funnel lain' + 31 'HP di luar funnel').
            merged_hp, merged_desc = set(), []
            if mine:
                for k_, pts_ in sorted(hits.items(), key=lambda kv: (-len(kv[1]), str(kv[0]))):
                    g_ = k_[0].upper()
                    if k_ == mine or g_.startswith(("RFS DONE", "RFS EXT")) or INACTIVE_RX.search(k_[2] or "") \
                            or (_base(k_[1]) == _base(mine[1]) and not _beda_cluster(k_[1], k_[4], mine[1], mine[4])):
                        continue
                    if len(pts_) < max(5, 0.10 * len(hp_xy_f_)):
                        continue
                    hs_ = [h_ for _x, _y, h_ in pts_]
                    rows_ = [hid_row.get(h_) for h_ in hs_ if hid_row.get(h_)]
                    cn_ = Counter(hid_cn.get(h_, "") for h_ in hs_ if hid_cn.get(h_, "") not in ("", "-"))
                    reg_ = sorted(str(i_) for i_, v_ in ((att or {}).get("olt") or {}).items()
                                  if _base(str(v_[0])) == _base(k_[1]))
                    if _nama_persis(k_[1]) in fkembar_ and k_[4]:
                        reg_ = [i_ for i_ in reg_ if i_ == k_[4]]       # nama kembar: hanya ID Funnel itu sendiri
                    sub_ = sorted(i_ for i_, e_ in kmz_sub.items() if e_["hp"] >= 0.5 * len(pts_))
                    ids_ = sorted(set(reg_) | set(sub_) | ({k_[4]} if _nama_persis(k_[1]) in fkembar_ and k_[4] else set()))
                    merged_hp.update(hs_)
                    merged_desc.append("%d HP cluster %s" % (len(pts_), "/".join(ids_) or k_[1]))
                    cx_ = sum(x_ for x_, _y, _h in pts_) / len(pts_)
                    cy_ = sum(y_ for _x, y_, _h in pts_) / len(pts_)
                    why_ = []
                    if sub_:
                        why_.append("KMZ memuat sub-folder cluster %s" % ", ".join(sub_))
                    if cn_:
                        why_.append("CLUSTER_NAME '%s'" % "', '".join(n_ for n_, _c in cn_.most_common(2)))
                    if reg_:
                        why_.append("Funnel ini terdaftar di FINDIM sebagai ID %s" % ", ".join(reg_))
                    qc.append((QgsPointXY(cx_, cy_), "CLUSTER_LAIN_DIGABUNG",
                               "%d HP (baris HPDB %s) berada di Funnel %s [status %s] milik cluster lain%s: cluster lain "
                               "digabung ke HPDB/KMZ ini. Pisahkan ke cluster %s (HPDB, KMZ, evidence, BAKP sendiri) atau "
                               "lampirkan persetujuan penggabungan (garis di peta = tepi sebaran HP tersebut)" % (
                                   len(pts_), _tambah.rows_compact(rows_), k_[1], k_[2] or "-",
                                   (" (" + "; ".join(why_) + ")") if why_ else "", "/".join(ids_) or k_[1]),
                               hull_ring([QgsPointXY(x_, y_) for x_, y_, _h in pts_]), len(pts_), None))
                    rem_hints.setdefault("CLUSTER_LAIN_DIGABUNG", []).append((
                        "HPDB/KMZ memuat %d HP cluster %s (baris %s, funnel %s)" % (
                            len(pts_), "/".join(ids_) or k_[1], _remarks.rows_compact(rows_, 3), k_[1][:28]),
                        "memuat %d HP cluster %s" % (len(pts_), "/".join(ids_) or k_[1])))
                    rep.append("  ! CLUSTER LAIN DIGABUNG     : %d HP (baris %s) di Funnel %s [%s]%s" % (
                        len(pts_), _tambah.rows_compact(rows_), k_[1], k_[2] or "-", (" - " + "; ".join(why_)) if why_ else ""))
            for info in funnel_info:
                rep.append("  File Funnel dipakai          : %s" % info)
            rep.append("  Poligon Funnel di sekitar    : %d (radius +- 1 km dari HP)" % len(near))
            for e in fun_err:
                rep.append("  ! File Funnel GAGAL dibaca   : %s -> unduh ulang file ini" % e)
            if not near:
                rep.append("  ! Tidak ada poligon Funnel di sekitar cluster: file Funnel yang ada tidak mencakup")
                rep.append("    kota/lokasi cluster ini, atau koordinat HP salah. Tambahkan file Funnel kota ini ke folder referensi.")
            if mine:
                n_in = len(hits[mine])
                rep.append("  Funnel cluster ini           : %s [%s, status %s]" % (_nmf(mine[1], mine[4]), mine[0], mine[2] or "-"))
                if _nama_persis(mine[1]) in fkembar_ and mine[4]:
                    rep.append("  Nama Funnel kembar           : '%s' dipakai %d cluster berbeda di sekitar (ID %s); dibedakan "
                               "lewat ID cluster" % (mine[1], len(fkembar_[_nama_persis(mine[1])]),
                                                     ", ".join(sorted(fkembar_[_nama_persis(mine[1])]))))
                    if cl_id0 and str(cl_id0) != mine[4] and str(cl_id0) in fkembar_[_nama_persis(mine[1])]:
                        rep.append("  ! ID cluster %s, tetapi HP-nya berada di Funnel ID %s yang bernama sama: cek ID atau "
                                   "lokasi HP" % (cl_id0, mine[4]))
                rep.append("  HP_Plan Funnel vs HP aktual  : %s vs %d" % (mine[3] or "-", len(hp_xy_f_)))
                rep.append("  HP di dalam funnel sendiri   : %d dari %d" % (n_in, len(hp_xy_f_)))
                mine_status = mine[2] or ""
                # Standar no. 5: HP di luar boundary Funnel milik cluster ini.
                # Area sendiri = semua poligon (Boundary Funnel / RFS EXTENSION) dengan nama dasar yang sama.
                mb = _base(mine[1])
                own_f = [f for f in near if _base(f["name"]) == mb and not f["grp"].upper().startswith("RFS DONE")
                         and not _beda_cluster(f["name"], f.get("id"), mine[1], mine[4])]
                n_merged_out = 0

                def _in_own(px_, py_):
                    return any(f["bb"][0] <= px_ <= f["bb"][2] and f["bb"][1] <= py_ <= f["bb"][3]
                               and in_poly(px_, py_, f["poly"]) for f in own_f)
                for k_h_, (x, y, hid) in enumerate(hp_xy_f_):
                    if not any(f["bb"][0] <= x <= f["bb"][2] and f["bb"][1] <= y <= f["bb"][3]
                               and in_poly(x, y, f["poly"]) for f in own_f):
                        if hid in merged_hp:
                            n_merged_out += 1      # sudah dilaporkan sekali sebagai CLUSTER_LAIN_DIGABUNG
                            continue
                        d = min(dist_to_poly_m(x, y, f["poly"]) for f in own_f)
                        # di dalam garis luar Funnel tetapi di lubangnya (area yang dikecualikan pembuat Funnel)
                        hole_ = any(_pip(x, y, f["poly"][0]) for f in own_f)
                        where_ = "di dalam lubang (area dikecualikan) Funnel" if hole_ else "di luar tepi Funnel"
                        if d <= fun_tol:
                            edge_fun.append((x, y, hid))
                            qc.append((QgsPointXY(x, y), "INFO_HP_TEPI_FUNNEL",
                                       "%s (baris %s) %.1f m %s %s" % (hid, hid_row.get(hid, "-"), d, where_, mine[1]),
                                       None, round(d, 1), fun_tol))
                        elif not lok_kmz_ and kmz_pair_.get(k_h_) and _in_own(kmz_pair_[k_h_][0].x(), kmz_pair_[k_h_][0].y()):
                            # 3.15.31 (PEKALONGAN JERUKSARI RW 07, 7 Des 2026): 8 'HP di luar funnel' 0,5-3 m, padahal
                            # titik KMZ rumah yang sama di dalam Funnel; yang keluar hanya koordinat HPDB (bergeser 5-6 m
                            # dari KMZ). Satu akar masalah: koordinat HPDB, bukan rumah yang harus dikeluarkan.
                            kp_, kn_ = kmz_pair_[k_h_]
                            out_fun_h.append((x, y, hid))
                            qc.append((QgsPointXY(x, y), "HP_LUAR_FUNNEL_HPDB",
                                       "%s (baris %s): koordinat HPDB %.1f m %s %s, padahal titik KMZ '%s' rumah yang sama "
                                       "di dalam Funnel (koordinat HPDB bergeser %.1f m dari titik KMZ); samakan koordinat "
                                       "HPDB dengan titik KMZ" % (
                                           hid, hid_row.get(hid, "-"), d, where_.replace("di luar tepi", "di luar"), mine[1],
                                           kn_, da.measureLine(QgsPointXY(x, y), kp_)),
                                       [QgsPointXY(x, y), kp_], round(d, 1), fun_tol))
                        else:
                            out_fun.append((x, y, hid))
                            qc.append((QgsPointXY(x, y), "HP_LUAR_FUNNEL",
                                       "%s (baris %s) %.1f m %s %s" % (hid, hid_row.get(hid, "-"), d,
                                                                      where_.replace("di luar tepi", "di luar boundary"), mine[1]),
                                       None, round(d, 1), fun_tol))
                rep.append("  HP di luar Funnel sendiri    : %d (> %g m dari tepi)%s" % (
                    len(out_fun), fun_tol, (", tidak termasuk %d HP cluster lain yang digabung" % n_merged_out)
                    if n_merged_out else ""))
                rep.append("  HP di tepi luar Funnel (info): %d (<= %g m dari tepi)" % (len(edge_fun), fun_tol))
                if out_fun_h:
                    rep.append("  Koordinat HPDB keluar Funnel : %d HP (titik KMZ rumah yang sama di dalam Funnel; samakan "
                               "koordinat HPDB dengan KMZ)" % len(out_fun_h))
                    # temuan 'HP bergeser' untuk baris yang sama sudah tercakup di temuan ini (satu akar masalah)
                    pts_h_ = {(round(x_, 7), round(y_, 7)) for x_, y_, _h in out_fun_h}
                    qc[:] = [it_ for it_ in qc if not (it_[1] == "HP_BERGESER" and
                                                       (round(it_[0].x(), 7), round(it_[0].y(), 7)) in pts_h_)]
                if INACTIVE_RX.search(mine_status):
                    rep.append("  ! STATUS FUNNEL CLUSTER INI: %s -> konfirmasi sebelum desain" % mine_status)
                    qc.append((QgsPointXY(hp_xy_f_[0][0], hp_xy_f_[0][1]), "FUNNEL_SENDIRI_REJECT",
                               "Funnel %s berstatus %s" % (mine[1], mine_status)))
            else:
                rep.append("  Funnel cluster ini           : tidak ditemukan (tidak ada HP di dalam Boundary Funnel)")
                # 3.15.58 (GORONTALO DULOMO UTARA RW 02, 18 Des 2026): file Funnel mencakup lokasi (ada poligon <= 1 km)
                # tetapi HP tidak berada di Funnel mana pun -> dulu hanya standar 5 [CEK] tanpa temuan, sehingga remarks
                # bisa 'Approve'. Kini satu temuan reject untuk HP yang di luar SEMUA poligon Funnel (lebih dari toleransi
                # tepi). HP yang masuk Funnel/RFS lain tetap dilaporkan oleh aturannya sendiri (tidak dihitung dua kali).
                if near:
                    none_ = [(x, y, hid) for x, y, hid in hp_xy_f_
                             if not any(f["bb"][0] <= x <= f["bb"][2] and f["bb"][1] <= y <= f["bb"][3]
                                        and in_poly(x, y, f["poly"]) for f in near)
                             and min(dist_to_poly_m(x, y, f["poly"]) for f in near) > fun_tol]
                    if none_:
                        luar_funnel_ = none_
                        cx_ = sum(x_ for x_, _y, _h in none_) / len(none_)
                        cy_ = sum(y_ for _x, y_, _h in none_) / len(none_)
                        dmin_, fmin_ = min((dist_to_poly_m(cx_, cy_, f["poly"]), f["name"]) for f in near)
                        rows_ = [hid_row.get(h_) for _x, _y, h_ in none_ if hid_row.get(h_)]
                        qc.append((QgsPointXY(cx_, cy_), "CLUSTER_LUAR_FUNNEL",
                                   "%d dari %d HP (baris %s HPDB) tidak berada di Boundary Funnel mana pun: cluster ini tidak "
                                   "punya Funnel (wilayah layanan) di file Funnel %s; Funnel terdekat %s +-%.0f m dari pusat "
                                   "HP tersebut. Ajukan hanya rumah di dalam Funnel cluster ini, atau minta tim Funnel "
                                   "menambahkan Funnel cluster ini dulu (garis di peta = tepi sebaran HP tersebut)" % (
                                       len(none_), len(hp_xy_f_), _tambah.rows_compact(rows_),
                                       ", ".join(os.path.splitext(os.path.basename(p_))[0] for p_ in funnel_files[:2]),
                                       fmin_, dmin_),
                                   hull_ring([QgsPointXY(x_, y_) for x_, y_, _h in none_]), len(none_), None))
                        rep.append("  ! CLUSTER DI LUAR FUNNEL     : %d dari %d HP tidak di Funnel mana pun (Funnel terdekat %s "
                                   "+-%.0f m)" % (len(none_), len(hp_xy_f_), fmin_, dmin_))
            if mine:
                std[5] = (not out_own and not out_fun and not out_fun_h and not merged_hp and not hp_excl,
                          seg_text([("HP di luar Funnel", not out_fun and not out_fun_h and not merged_hp,
                                     "%s%s%s%s" % (
                                         ("%d HP lebih dari %g m di luar Funnel cluster ini" % (len(out_fun), fun_tol))
                                         if out_fun or not out_fun_h else "titik KMZ semua HP di dalam Funnel",
                                         ("; %d HP koordinat HPDB-nya keluar Funnel (titik KMZ rumah yang sama di dalam; "
                                          "samakan dengan KMZ)" % len(out_fun_h)) if out_fun_h else "",
                                         ("; %d di tepi (<= %g m, info)" % (len(edge_fun), fun_tol)) if edge_fun else "",
                                         ("; %d HP milik cluster lain yang digabung (rincian di standar 2)" % len(merged_hp))
                                         if merged_hp else "")), seg5_kmz]))
            elif not near:
                std[5] = (False, seg_text([("HP di luar Funnel", False,
                                            "file Funnel tidak mencakup lokasi cluster (0 poligon dalam 1 km)%s; tambahkan "
                                            "Funnel kota ini" % ("; file rusak: " + fun_err[0] if fun_err else "")), seg5_kmz]))
            else:
                std[5] = (False, seg_text([("HP di luar Funnel", False,
                                            "Funnel cluster ini tidak ditemukan (%d poligon di sekitar, tidak ada yang memuat HP)%s"
                                            % (len(near), ("; %d HP tidak di Funnel mana pun (reject)" % len(luar_funnel_))
                                               if luar_funnel_ else "")), seg5_kmz]))
            mine_base = _base(mine[1]) if mine else _base(cname)
            n_done = n_ext = n_act = n_rej = 0
            irs_ = []           # 3.15.17: HP di irisan Funnel sendiri & Funnel aktif lain (warning)
            for k, pts in sorted(hits.items(), key=lambda kv: -len(kv[1])):
                grp, nm, status, plan, fid_ = k
                if k == mine:
                    continue
                nm = _nmf(nm, fid_)
                g = grp.upper()
                if g.startswith("RFS DONE"):
                    kind, n_done = "HP_DI_RFS_DONE", n_done + len(pts)
                    ket = "masuk cluster TERBANGUN %s (risiko double tagging)" % nm
                elif INACTIVE_RX.search(status or ""):
                    # Funnel cluster lain berstatus reject/drop: tidak akan dibangun -> diabaikan.
                    n_rej += len(pts)
                    ignored["HP di funnel lain berstatus reject"] = ignored.get("HP di funnel lain berstatus reject", 0) + len(pts)
                    rep.append("    %-26s %3d HP : %s [%s] (diabaikan)" % ("abaikan: funnel reject", len(pts), nm, status))
                    continue
                elif g.startswith("RFS EXT"):
                    if _base(k[1]) == mine_base:
                        continue
                    kind, n_ext = "HP_DI_RFS_EXTENSION", n_ext + len(pts)
                    ket = "rumah sudah tercatat di %s" % nm
                else:
                    kind = "HP_DI_FUNNEL_LAIN"
                    ket = "masuk funnel cluster lain %s (status %s)" % (nm, status)
                    pts_m = [t for t in pts if t[2] in merged_hp]
                    pts = [t for t in pts if t[2] not in merged_hp]
                    if pts_m:
                        rep.append("    %-26s %3d HP : %s (dilaporkan sebagai CLUSTER_LAIN_DIGABUNG)" % (kind, len(pts_m), ket))
                    # HP di garis batas dua Funnel (<= toleransi di dalam funnel lain dan di dalam/tepi funnel sendiri):
                    # galat GPS / garis Funnel digambar tangan -> INFO, bukan ERROR (review Minahasa & Jambi 2026)
                    keep_ = []
                    for x, y, hid in pts:
                        dep_ = min((dist_to_poly_m(x, y, pg) for pg in kpoly.get(k, []) if in_poly(x, y, pg)), default=1e9)
                        own_d = 0.0 if (mine and any(in_poly(x, y, f["poly"]) for f in own_f)) else (
                            min((dist_to_poly_m(x, y, f["poly"]) for f in own_f), default=1e9) if mine else 1e9)
                        if dep_ <= fun_tol and own_d <= fun_tol:
                            qc.append((QgsPointXY(x, y), "INFO_HP_TEPI_FUNNEL_LAIN",
                                       "%s (baris %s) %.1f m di dalam tepi Funnel %s [%s], di garis batas dengan Funnel "
                                       "cluster ini (dalam toleransi %g m)" % (hid, hid_row.get(hid, "-"), dep_, nm,
                                                                                 status or "-", fun_tol),
                                       None, round(dep_, 1), fun_tol))
                        elif own_d == 0.0 and bool(qcp("irisan_funnel_warning", True)):
                            # 3.15.17 (SUMURPECUNG RW 22 H00117, 2 Des 2026): HP DI DALAM Funnel sendiri yang juga masuk
                            # Funnel aktif cluster lain = dua Funnel tim tumpang tindih (persil 199 m2 digambar di RW 022 dan
                            # RW 009). Kesalahan data Funnel, bukan vendor -> WARNING (risiko double tagging), bukan reject.
                            # HP yang HANYA di Funnel lain dan HP di RFS DONE tetap reject.
                            irs_.append((x, y, hid))
                            qc.append((QgsPointXY(x, y), "WARN_HP_IRISAN_FUNNEL_LAIN",
                                       "%s (baris %s) di dalam Funnel cluster ini %s dan juga %.1f m di dalam Funnel %s [%s]: "
                                       "data Funnel tumpang tindih; pastikan rumah ini tidak diajukan juga di %s dan minta "
                                       "tim Funnel merapikan irisannya" % (hid, hid_row.get(hid, "-"), mine[1], dep_, nm,
                                                                            status or "-", nm),
                                       None, round(dep_, 1), fun_tol))
                        else:
                            keep_.append((x, y, hid))
                    if len(keep_) < len(pts):
                        n_irs_ = sum(1 for t_ in irs_ if t_ in pts)
                        if len(pts) - len(keep_) - n_irs_:
                            rep.append("    %-26s %3d HP : di garis batas Funnel %s (<= %g m, info)" % (
                                "tepi funnel lain", len(pts) - len(keep_) - n_irs_, nm, fun_tol))
                        if n_irs_:
                            rep.append("    %-26s %3d HP : di Funnel cluster ini DAN Funnel %s [%s] (Funnel tumpang tindih, "
                                       "warning)" % ("irisan funnel", n_irs_, nm, status or "-"))
                    pts = keep_
                    n_act += len(pts)
                    if not pts:
                        continue
                rep.append("    %-26s %3d HP : %s" % (kind, len(pts), ket))
                for x, y, hid in pts:
                    qc.append((QgsPointXY(x, y), kind, "%s (baris %s) %s" % (hid, hid_row.get(hid, "-"), ket)))
            # 3.15.8: tiang/jalur di luar BOUNDARY sendiri yang berada di dalam Funnel cluster/desa LAIN (status apa pun):
            # izin warga cluster ini tidak berlaku di sana (review Tegal 21-11-2026: NP7-02 Pepedan RW 04 11,4 m di dalam
            # Funnel RW 001 GROGOL, desa lain). Dulu hanya tertulis 'di luar boundary'.
            try:
                own_ids_ = {id(f_) for f_ in own_f} if mine else set()
                n_tf_ = 0
                for i_q, it_ in enumerate(list(qc)):
                    if it_[1] not in ("WARN_TIANG_LUAR_BOUNDARY", "WARN_JALUR_LUAR_BOUNDARY"):
                        continue
                    pts_q_ = list(it_[3]) if it_[3] else [it_[0]]
                    hit_f_ = None
                    for q_ in pts_q_:
                        for f_ in near:
                            if id(f_) in own_ids_ or (mine and f_.get("name") == mine[1] and not _beda_cluster(
                                    f_["name"], f_.get("id"), mine[1], mine[4])):
                                continue
                            if in_poly(q_.x(), q_.y(), f_["poly"]):
                                dd_ = dist_to_poly_m(q_.x(), q_.y(), f_["poly"])
                                if hit_f_ is None or dd_ > hit_f_[0]:
                                    hit_f_ = (dd_, _nmf(f_.get("name"), f_.get("id")) or "-", f_.get("status") or "-")
                    if hit_f_ and hit_f_[0] > 2.0:
                        n_tf_ += 1
                        qc[i_q] = (it_[0], it_[1], it_[2] + "; MASUK Funnel %s [%s] %.1f m (wilayah cluster/desa lain): "
                                   "izin cluster ini tidak berlaku di sana - lampirkan izin wilayah itu atau geser" % (
                                       hit_f_[1], hit_f_[2], hit_f_[0])) + tuple(it_[3:])
                if n_tf_:
                    rep.append("  Tiang/jalur di Funnel lain   : %d (di luar BOUNDARY sendiri dan di dalam Funnel cluster/desa lain)"
                               % n_tf_)
            except Exception as e_tf:
                _log.note(e_tf)
            rep.append("  HP di cluster terbangun (RFS DONE)      : %d" % n_done)
            rep.append("  HP di rumah RFS EXTENSION cluster lain  : %d" % n_ext)
            rep.append("  HP di funnel cluster lain yang aktif    : %d" % n_act)
            rep.append("  HP di funnel lain berstatus reject      : %d (diabaikan)" % n_rej)
            s2["funnel"] = (n_done + n_ext + n_act == 0 and not merged_desc,
                            "; ".join(x for x in (
                                ("%d HP di area yang sudah terbangun (RFS DONE)" % n_done) if n_done else "",
                                ("%d HP di rumah RFS EXTENSION cluster lain" % n_ext) if n_ext else "",
                                ("%d HP di Funnel aktif cluster lain" % n_act) if n_act else "",
                                ("%d HP di irisan Funnel cluster ini dengan Funnel lain (data Funnel tumpang tindih, "
                                 "warning)" % len(irs_)) if irs_ else "",
                                ("cluster lain ikut digabung ke data ini: " + ", ".join(merged_desc)) if merged_desc else "",
                                ("tidak ada HP di area terbangun atau Funnel cluster lain"
                                 if not (n_done + n_ext + n_act or merged_desc) else ""),
                                ("info: %d HP di Funnel berstatus reject (diabaikan)" % n_rej) if n_rej else "") if x)
                            if (n_done + n_ext + n_act or merged_desc or n_rej) else
                            "tidak ada HP di area terbangun (RFS DONE), RFS EXTENSION atau Funnel cluster lain")
            if not near:
                s2["funnel"] = (None, "tidak bisa dicek: file Funnel tidak mencakup lokasi cluster (0 poligon dalam 1 km)")
            std[2] = (s2["funnel"][0], seg_text([("Funnel/RFS",) + s2["funnel"]]))
            if own_bnd:
                ov = set()
                for gpoly in own_bnd:
                    gb = _bbox(gpoly[0])
                    for f in near:
                        if f["grp"].upper().startswith("RFS EXT") or (mine and f["name"] == mine[1] and not _beda_cluster(
                                f["name"], f.get("id"), mine[1], mine[4])) \
                                or (not f["grp"].upper().startswith("RFS DONE") and INACTIVE_RX.search(f["status"] or "")):
                            continue
                        bb = f["bb"]
                        if bb[2] < gb[0] or bb[0] > gb[2] or bb[3] < gb[1] or bb[1] > gb[3]:
                            continue
                        if polys_overlap(gpoly, f["poly"]):
                            ov.add((f["grp"], _nmf(f["name"], f.get("id")), f["status"]))
                for grp, nm, status in sorted(ov):
                    note = " (wajar: cluster induk dari extension)" if _base(nm) == mine_base else ""
                    rep.append("  BOUNDARY beririsan dengan    : %s %s [%s]%s" % (grp, nm, status or "-", note))
        else:
            if not funnel_dir:
                why = "folder referensi kosong (isian 2)"
                why_en = "reference data folder is empty"
            else:
                why = "tidak ada file *FUNNEL*.kmz/.kml di %s" % funnel_dir
                why_en = "no *FUNNEL*.kmz/.kml file in %s" % funnel_dir
            rep.append("  Funnel/boundary layanan      : %s -> cek Funnel DILEWATI" % why)
            s2["funnel"] = (None, "tidak dicek (%s)" % why)
            std[2] = (None, seg_text([("Funnel/RFS",) + s2["funnel"]]))
            if own_bnd:
                std[5] = (False if out_own or hp_excl else None,
                          seg_text([("HP di luar Funnel", None, "tidak dicek (%s)" % why), seg5_kmz]))
            else:
                std[5] = (None, seg_text([("HP di luar Funnel", None, "tidak dicek (%s)" % why), seg5_kmz]))
            getattr(feedback, "pushWarning", feedback.pushInfo)("SERVICE BOUNDARY NOT CHECKED: %s" % why_en)

        # ===== 4b. QC lintas cluster (cluster saudara di folder induk / folder pembanding) =====
        # Sub-cluster satu wilayah (mis. RT 05 / RT 22 / RT 23 di dalam SATU Funnel induk) tidak bisa dibedakan oleh cek
        # Funnel. Pembandingnya adalah HPDB + KMZ cluster saudara: rumah yang sama di dua cluster, HP yang masuk BOUNDARY
        # cluster lain, BOUNDARY yang tumpang tindih dan ID cluster yang terpakai dua kali.
        cross_scene = None
        pic_group, bakp_shared = [], []
        tssr_shared, sib_labels_ = [], []
        hp_cover_sib = (0, [])
        node_span_sib = (0, 0)
        # ===== 3.10.0: BOUNDARY KMZ memotong dirinya sendiri (luas irisan & uji 'di dalam BOUNDARY' jadi tidak andal) =====
        try:
            for bx_, by_, bk_, bxs_ in _kons.boundary_problems(own_bnd or []):
                txt_ = ("BOUNDARY KMZ%s memotong dirinya sendiri di %d titik (%s): bagian poligon terlipat sehingga luas, "
                        "irisan dengan cluster lain dan uji 'HP di dalam BOUNDARY' tidak andal. Perbaiki poligon (titik "
                        "sudut berurutan mengikuti batas, tanpa garis bersilang)." % (
                            (" '%s'" % own_bnd_name) if own_bnd_name and bk_ == 0 else (" #%d" % (bk_ + 1) if bk_ else ""),
                            len(bxs_), "; ".join("%.6f, %.6f" % (q_[1], q_[0]) for q_ in bxs_[:3]) +
                            (" ..." if len(bxs_) > 3 else "")))
                rep.append("  ! " + txt_)
                qc.append((QgsPointXY(bx_, by_), "WARN_BOUNDARY_TIDAK_VALID", txt_, None, len(bxs_), 0))
        except Exception as e:
            _log.note(e)
        rep.append("")
        banding_ids_ = None     # 3.15.60: ID cluster yang HP-nya ikut dibandingkan (None = cek lintas cluster tidak jalan)
        banding_nama_ = []      # 3.15.60: nama cluster pembanding (saudara tanpa ID, mis. KMZ 1 PIC yang dipecah per area)
        endo_info_ = {}         # 3.15.72: {ID desain lama: hasil pencarian Link Endorsment}
        banding_n_ = None       # 3.15.61: (cluster saudara dibandingkan, entri arsip HP) - None = cek lintas cluster tidak jalan
        if opt.get("cross", True):
            feedback.setProgressText("Cross-cluster check")
            try:
                # Mode KMZ saja (tanpa HPDB) dan KMZ 1 PIC yang dipecah per area: cluster saudara juga hanya punya KMZ.
                # Dulu saudara wajib ber-HPDB, sehingga 7 lingkungan KMZ 1 PIC Tomohon 2026 masing-masing tercatat
                # 'Cluster saudara dibandingkan: 0' dan 15 tiang yang sama di Lingk. 4 & 6 lolos. Mode ber-HPDB tidak berubah.
                def _sib_hpdb(d_):
                    return find_hpdb(d_) if hpdb_candidates(d_) else None
                helpers_ = {"find_hpdb": _sib_hpdb if kmz_only else find_hpdb, "find_kmz": find_kmz,
                            "read_xlsx": read_xlsx, "kode_wilayah": kode_wilayah, "cluster_label": cluster_label,
                            "bakp_sha": bakp_sha, "tssr_sha": tssr_sha}
                own_bb = (min(p_.x() for _r, p_ in data), min(p_.y() for _r, p_ in data),
                          max(p_.x() for _r, p_ in data), max(p_.y() for _r, p_ in data))
                sib_dirs = _lintas.sibling_dirs(
                    outdir, (lambda d_: bool(hpdb_candidates(d_)) or bool(kmz_candidates(d_))) if kmz_only
                    else (lambda d_: bool(hpdb_candidates(d_))), extra=[opt.get("cross_dir") or ""])
                # 3.15.72: pencarian Link Endorsment desain lama dimulai di sini (jaringan, latar belakang)
                endo_siap_, endo_awal_ = False, None
                try:
                    from . import endorsement as _endo
                    ref_en_ = funnel_dir if funnel_dir and os.path.isdir(funnel_dir) else ""
                    if _endo.setelan(ref_en_)[0]:
                        dl_en_ = [t_[0] for t_ in latest_per_kind(ref_files(ref_en_, "designlite"))]

                        def _kabel_en(did_, bb_):
                            c_ = []
                            for fp_ in dl_en_:
                                c_.extend(cached_read("dlcable", fp_, (bb_[0] - 0.002, bb_[1] - 0.002, bb_[2] + 0.002,
                                                                       bb_[3] + 0.002), read_dl_cables, feedback))
                            if not did_:
                                return c_
                            return [k_ for k_ in c_ if did_ in _lintas.ID_RX.findall(k_.get("design") or "")]
                        bb_en_ = (min(h_[0] for h_ in hp_xy_lok_), min(h_[1] for h_ in hp_xy_lok_),
                                  max(h_[0] for h_ in hp_xy_lok_), max(h_[1] for h_ in hp_xy_lok_))
                        cab_en_ = _kabel_en("", bb_en_)
                        endo_siap_ = True
                        endo_awal_ = _endo.tanya_awal(ref_en_, _lintas.desain_lama(
                            hp_xy_lok_, cab_en_, {str(cl_id0)} if cl_id0 else set()))
                except Exception as e_ea:
                    _log.note(e_ea)
                cache_ = getattr(self, "_sib_cache", None)
                if cache_ is None:
                    cache_ = self._sib_cache = {}
                sibs_ = []
                for d_ in sib_dirs:
                    if feedback.isCanceled():
                        break
                    try:
                        key_ = (os.path.normcase(os.path.abspath(d_)),
                                tuple(sorted((f_, int(os.path.getmtime(os.path.join(d_, f_)))) for f_ in _files(d_))))
                    except OSError:
                        key_ = (d_, ())
                    hit_ = cache_.get(key_)
                    # hasil 'jauh' hanya berlaku untuk cluster yang memintanya: muat ulang bila dekat cluster ini
                    if hit_ is None or (hit_.get("far") and _lintas._bbox_gap_m(own_bb, hit_.get("bbox")) <= 2000.0):
                        hit_ = cache_[key_] = _lintas.load_cluster(d_, helpers_, near_bbox=own_bb)
                    sibs_.append(hit_)
                kmz_doc_ = ""
                if cluster_kmz:
                    try:
                        kmz_doc_ = _lintas.read_kmz(cluster_kmz).get("doc", "")
                    except Exception:
                        kmz_doc_ = ""
                ids_h_ = _lintas.ids_in(hpdb) or ({cl_id0} if cl_id0 else set())
                own_c = {"label": cluster_label(outdir, hpdb), "kode": kode, "bbox": own_bb, "bnd": own_bnd or [],
                         "bnd_name": own_bnd_name,
                         "poles": [(p_.x(), p_.y(), nm_) for p_, nm_ in zip(poles, names)],
                         "lines": [[(q_.x(), q_.y()) for q_ in ln_] for ln_ in (rlines or [])],
                         "folder_ids": dict(kmz_sub), "bakp_sha": bakp_sha(outdir), "tssr_sha": tssr_sha(outdir),
                         "pole_kinds": list(kinds),
                         "ids_hpdb": ids_h_, "ids_other": _lintas.ids_in(cluster_kmz, kmz_doc_, outdir) - ids_h_,
                         "hp": [{"x": p_.x(), "y": p_.y(), "hid": _hpname(k_), "row": meta[k_][0],
                                 "adr": _lintas.norm_street(r_[i_adr[0]] if i_adr[0] is not None and i_adr[0] < len(r_) else ""),
                                 "blk": _lintas.norm_block(r_[i_adr[2]] if i_adr[2] is not None and i_adr[2] < len(r_) else ""),
                                 "hn": _lbl(r_)}
                                for k_, (r_, p_) in enumerate(data)]}
                # 3.11.0: funnel tiap cluster saudara dari data referensi (poligon funnel di sekitar, sama dengan cara memilih
                # funnel cluster ini: funnel aktif/RFS EXT yang memuat HP terbanyak). Kosong bila data referensi tidak ada.
                own_c["funnel"] = _nmf(mine[1], mine[4]) if mine else ""
                own_c["funnel_key"] = _kunci_nama(mine[1], mine[4]) if mine else ""
                # 3.15.8: poligon funnel ikut dikirim agar kesalahan lintas cluster (tiang/boundary yang keluar dari funnel
                # sendiri) dibebankan ke cluster penyebabnya, bukan ke kedua cluster (uji Tomohon Matani Satu 23 Nov 2026)
                own_c["funnel_poly"] = next((f_["poly"] for f_ in near if f_["name"] == mine[1] and not _beda_cluster(
                    f_["name"], f_.get("id"), mine[1], mine[4])), None) \
                    if own_c["funnel"] else None
                for s_ in sibs_:
                    if not s_ or s_.get("far"):
                        continue
                    cnt_f = {}
                    pts_f = s_.get("hp") or []
                    for q_ in pts_f[::max(1, len(pts_f) // 150)]:
                        for f_ in near:
                            if f_["grp"].upper().startswith("RFS DONE"):
                                continue
                            bb_ = f_["bb"]
                            if bb_[0] <= q_["x"] <= bb_[2] and bb_[1] <= q_["y"] <= bb_[3] and in_poly(q_["x"], q_["y"], f_["poly"]):
                                kf_ = (f_["name"], (f_.get("id") or "") if _nama_persis(f_["name"]) in fkembar_ else "")
                                cnt_f[kf_] = cnt_f.get(kf_, 0) + 1
                    fn_, fi_ = max(cnt_f, key=lambda k_: (cnt_f[k_], k_)) if cnt_f else ("", "")
                    s_["funnel"], s_["funnel_key"] = _nmf(fn_, fi_), _kunci_nama(fn_, fi_) if fn_ else ""
                    s_["funnel_poly"] = next((f_["poly"] for f_ in near if f_["name"] == fn_ and (not fi_ or f_.get("id") == fi_)),
                                             None) if fn_ else None
                tol_1pic_ = bool(qcp("cross_1pic_overlap_ok", True))
                # 3.15.60: cluster yang sudah dicek sebelumnya (arsip HP di folder referensi) dan tidak ada sebagai folder
                # saudara ikut dibandingkan untuk HP duplikat (review TEGAL PECABEAN RW 06 vs GROBOG WETAN RW 07)
                # 3.15.61: folder referensi bersama -> semua berkas arsip (tiap laptop) dibaca, laptop ini menulis berkasnya sendiri
                arsip_path_ = _lintas.arsip_berkas(funnel_dir) if funnel_dir and os.path.isdir(funnel_dir) else ""
                arsip_sib_, arsip_isi_ = [], {}
                if arsip_path_:
                    try:
                        arsip_isi_ = _lintas.arsip_baca_folder(funnel_dir)
                        arsip_sib_ = _lintas.arsip_saudara(arsip_isi_, own_c, sibs_)
                    except Exception as e_ar:
                        _log.note(e_ar)
                # 3.15.64 (TEGAL PEKAUMAN RW 01, 21 Des 2026): KMZ desain APD (folder HP desain lama) di folder referensi
                # (atau subfolder APD/DESAIN), di folder induk cluster ini, atau di folder pembanding = pembanding HP
                apd_sib_ = []
                try:
                    own_ids_ = {str(i_) for i_ in (own_c.get("ids_hpdb") or ())} | ({str(cl_id0)} if cl_id0 else set())
                    apd_sib_ = _lintas.apd_saudara(
                        _lintas.apd_berkas([funnel_dir, os.path.dirname(os.path.abspath(outdir)),
                                            opt.get("cross_dir") or ""], own_ids_),
                        own_c, sibs_ + arsip_sib_)
                except Exception as e_apd:
                    _log.note(e_apd)
                # 3.15.65: arsip desain tim (folder Drive 'FTTH IOH' / ARSIP_DESAIN.txt): folder desain lama (APD KMZ + HPDB)
                # di kota yang sama, <= 2 km dari cluster ini, dibaca seperti cluster saudara (hanya HP duplikat)
                # 3.15.66: + link folder Drive di ARSIP_DESAIN.txt (diunduh sendiri, tanpa login) / zip unduhan Drive
                arsipd_sib_ = []
                try:
                    ref_ad_ = funnel_dir if funnel_dir and os.path.isdir(funnel_dir) else ""
                    nama_ad_ = [own_c["label"], kode or "", os.path.basename(hpdb or ""),
                                os.path.basename(os.path.abspath(outdir))]
                    try:                       # 3.15.68: nama folder/HPDB tanpa kota -> kota dari kolom CITY HPDB
                        kota_ad_ = _maj_kol("CITY", "KOTA")
                    except Exception as e_ka:
                        kota_ad_ = ""
                        _log.note(e_ka)
                    if kota_ad_:
                        nama_ad_.append(kota_ad_)
                    akar_d_ = _lintas.arsip_desain_akar(ref_ad_)
                    label_d_, catat_d_ = {}, []
                    try:
                        sal_d_, label_d_, catat_d_ = _lintas.arsip_desain_salin(
                            ref_ad_, nama_ad_, own_c.get("bbox"), os.path.join(_cache_root(), "arsip_desain_salinan"),
                            kota_lokal=_lintas.arsip_desain_kota_lokal(akar_d_, nama_ad_), log=feedback.pushInfo)
                        akar_d_ = akar_d_ + [a_ for a_ in sal_d_ if a_ not in akar_d_]
                    except Exception as e_sd:
                        _log.note(e_sd)
                    if akar_d_:
                        arsipd_sib_, info_d_ = _lintas.arsip_desain_saudara(
                            akar_d_, nama_ad_, helpers_, own_c, sibs_ + arsip_sib_ + apd_sib_,
                            os.path.join(_cache_root(), "arsip_desain_indeks.json"), log=feedback.pushInfo,
                            label_akar=label_d_)
                        info_d_["salin"] = catat_d_
                        own_c["arsip_desain_info"] = info_d_
                    elif catat_d_:
                        own_c["arsip_desain_info"] = {"akar": ["link Drive / zip"], "cakup": "-", "n_folder": 0,
                                                      "n_baca": 0, "n_dekat": 0, "gagal": [], "salin": catat_d_}
                except Exception as e_ad:
                    _log.note(e_ad)
                arsip_sib_ = arsip_sib_ + apd_sib_ + arsipd_sib_
                # 3.15.72: desain lama di Design Lite yang HP-nya belum ada -> KMZ as-built dari Link Endorsment tim (hanya
                # bila URL_ENDORSEMENT + KUNCI_ENDORSEMENT ada di ARSIP_DESAIN.txt), dibandingkan dengan aturan yang sama
                endo_sib_ = []
                try:
                    if endo_siap_:
                        sudah_ = {str(i_) for i_ in ids_h_} | ({str(cl_id0)} if cl_id0 else set())
                        for s_ in sibs_ + arsip_sib_:
                            if s_:
                                sudah_ |= _lintas.ids_cluster(s_)
                        lama_en_ = _lintas.desain_lama(hp_xy_lok_, cab_en_, sudah_)
                        endo_sib_, endo_info_ = _endo.saudara(lama_en_, hp_xy_lok_, _kabel_en, ref_en_,
                                                              os.path.join(_cache_root(), "endorsement"),
                                                              log=feedback.pushInfo, awal=endo_awal_)
                except Exception as e_en:
                    endo_sib_ = []
                    _log.note(e_en)
                cres = _lintas.compare(own_c, sibs_ + arsip_sib_ + endo_sib_, dup_near=dup_near, bnd_tol=bnd_tol, tol_1pic=tol_1pic_,
                                       name_m=float(qcp("cross_name_match_m", 15.0)),
                                       label_m=float(qcp("cross_label_match_m", 25.0)),
                                       label_warn_m=float(qcp("label_review_m", 50.0)),
                                       street_m=float(qcp("same_street_match_m", 30.0)),
                                       fuzzy_m=float(qcp("cross_fuzzy_match_m", 30.0)),
                                       bldg_m=float(qcp("same_building_m", 2.0)),
                                       pole_same_m=float(qcp("cross_pole_same_m", 1.0)),
                                       route_dup_m=float(qcp("cross_route_dup_m", 30.0)),
                                       gen_m=float(qcp("generic_label_match_m", 5.0)),
                                       hp_per_spl=hp_per_spl, fdt_cap=opt["prof"]["fdt_cap"], ratio=opt["prof"]["ratio"])
                banding_ids_ = {str(i_) for i_ in ids_h_} | {str(cl_id0)} if cl_id0 else {str(i_) for i_ in ids_h_}
                # 3.15.72: as-built endorsement yang tidak jadi dibandingkan (mis. dianggap cluster yang sama) tidak dihitung
                pakai_en_ = {a_[0] for a_ in (cres.get("arsip_used") or [])}
                for e_ in endo_sib_:
                    if e_["label"] not in pakai_en_:
                        endo_info_[e_["ids_arsip"][0]].update(ok=False, teks="rumah as-built sama dengan cluster ini: pastikan "
                                                              "ini bukan desain ulang dari ID itu")
                endo_sib_ = [e_ for e_ in endo_sib_ if e_["label"] in pakai_en_]
                for s_ in sibs_ + arsip_sib_ + endo_sib_:
                    if s_:
                        banding_ids_ |= _lintas.ids_cluster(s_)
                        if s_.get("label") and not s_.get("far"):
                            banding_nama_.append(re.sub(r"(?<!\d)\d{9,12}(?!\d)", " ", s_["label"]))
                banding_n_ = (len(cres.get("used") or []), len(arsip_isi_) + len(apd_sib_) + len(arsipd_sib_) +
                              len(endo_sib_))
                if arsip_path_ and colo_log:
                    try:
                        _lintas.arsip_simpan(arsip_path_, own_c, _dt.date.today().strftime("%d-%m-%Y"))
                    except Exception as e_aw:
                        feedback.reportError("%s cannot be written: %s" % (_lintas.ARSIP_NAMA, e_aw), fatalError=False)
                pic_group = cres.get("pic") or []
                bakp_shared = [s_["label"] for s_ in cres["used"]
                               if s_.get("bakp_sha") and s_["bakp_sha"] == own_c.get("bakp_sha")]
                # 3.10.0: TSSR yang sama persis di cluster lain (juga yang jauh) = TSSR strand/wilayah induk
                tssr_shared = sorted({os.path.basename(str(s_.get("dir") or "").rstrip("\\/")) for s_ in sibs_
                                      if s_ and s_.get("tssr_sha") and s_["tssr_sha"] == own_c.get("tssr_sha")})
                sib_labels_ = [s_.get("label") or "" for s_ in sibs_ if s_ and not s_.get("far")]
                # ===== 3.11.0: HP > batas ke tiang cluster ini, tetapi terlayani tiang cluster saudara 1 PIC/berdampingan =====
                # (revisi pembuat 5 Nov 2026) Dalam satu PIC / wilayah berdampingan drop boleh ditarik dari tiang wilayah
                # sebelah: HP > 50 m ke tiang sendiri yang punya tiang cluster saudara (satu funnel/wilayah induk) <= 50 m
                # bukan alasan reject. Jarak garis lurus, aturan sama dengan cek HP-tiang cluster sendiri.
                pole_cover_ = bool(qcp("cross_1pic_pole_cover", True))
                route_sup_ = bool(qcp("cross_1pic_route_support", True))
                qc_before_1pic_ = list(qc)
                std1_before_ = std.get(1)
                ll_before_ = (list(long_list), long_n)
                try:
                    if pole_cover_ or route_sup_:
                        cov_sib = [g_ for g_ in pic_group if g_.get("tolerated") and g_.get("poles")]
                        # 3.15.12 (kajian Pinokalan 27 Nov 2026): tiang cluster saudara 1 PIC BEDA funnel juga melayani drop
                        # bila KABEL CLUSTER INI SENDIRI melintas tiang itu (<= POLE_ON_LINE_M dari jalur cluster ini): itu
                        # tiang bersama yang hanya dicatat di KMZ saudara (tiang bersama dicatat sekali), FAT cluster ini bisa
                        # dipasang di sana. Tiang saudara yang hanya dilewati kabel saudara tetap TIDAK dihitung (keputusan
                        # 3.14.0, Kakaskasen Ling. 7). Pinokalan: 20 dari 21 HP > 50 m tercover tiang di jalur sendiri (0,3-2,1 m).
                        own_segs_ = [((a_.x(), a_.y()), (b_.x(), b_.y())) for _ka, _kb, _L, a_, b_ in seg_list]

                        def _on_own_(x_, y_):
                            return any(_lintas._pt_seg_m(x_, y_, a_, b_) <= POLE_ON_LINE_M for a_, b_ in own_segs_)
                        cov_hp = cov_sib + [g_ for g_ in pic_group if not g_.get("tolerated") and g_.get("poles")]
                        merged_set_ = set(locals().get("merged_hp") or ())
                        if cov_hp:
                            cover_n, cover_rows, still_ = 0, [], 0
                            ak_pic_ = []        # 3.15.47: graf akses jaringan 1 PIC gabungan, dibuat sekali bila perlu

                            def _akses_pic_():
                                # jalur cluster ini + jalur cluster saudara; tiang cluster ini + tiang saudara yang dilewati
                                # jalurnya. Tiang menyambung jalur yang berbeda (tiang bersama), jadi drop bisa dihitung
                                # lewat gang/jalan yang hanya digambar di KMZ saudara.
                                kx_p_, ky_p_ = _geo.m_per_deg(_lat_c)

                                def mm_(x_, y_):
                                    return (x_ * kx_p_, y_ * ky_p_)
                                lines_p_ = [[mm_(a_.x(), a_.y()), mm_(b_.x(), b_.y())] for _ka, _kb, _L, a_, b_ in seg_list]
                                poles_p_ = [(("P", i_), mm_(q_.x(), q_.y())) for i_, q_ in enumerate(poles)]
                                nm_p_ = {("P", i_): (names[i_], "cluster ini") for i_ in range(len(poles))}
                                for gi_, g_ in enumerate(cov_hp):
                                    lines_p_ += [[mm_(x_, y_) for x_, y_ in ln_] for ln_ in (g_.get("lines") or [])]
                                    onr_ = g_.get("pole_on_route") or []
                                    for j_, (x_, y_, n_) in enumerate(g_["poles"]):
                                        if j_ < len(onr_) and not onr_[j_]:
                                            continue
                                        poles_p_.append((("S", gi_, j_), mm_(x_, y_)))
                                        nm_p_[("S", gi_, j_)] = (n_ or "-", "cluster %s" % g_["label"])
                                # tiang <= 5 m dari jalur = bagian jalur itu (sama dengan pole_on_route lintas_cluster)
                                segs_p_, keys_p_ = _akses_mod.graf_jaringan(lines_p_, poles_p_, _lintas.POLE_ROUTE_M)
                                return _akses_mod.Akses(segs_p_, keys_p_), mm_, nm_p_, dict(poles_p_)
                            for i_q, it_ in enumerate(list(qc) if pole_cover_ else []):
                                if it_[1] not in ("HP_JAUH_DARI_TIANG", "HP_JAUH_LEWAT_JALUR", "WARN_HP_JAUH_LEWAT_JALUR"):
                                    continue
                                px_, py_ = it_[0].x(), it_[0].y()
                                if it_[1] in ("HP_JAUH_LEWAT_JALUR", "WARN_HP_JAUH_LEWAT_JALUR"):
                                    # 3.15.47 (arahan pengguna 12 Des 2026: lewat jalur > batas = reject): 1 PIC boleh drop
                                    # dari tiang saudara, jadi jarak lewat jalur dinilai ulang pada jaringan gabungan. <= batas
                                    # + galat GPS (ambang yang sama dengan deteksi) -> catatan; selebihnya tetap reject.
                                    try:
                                        if not ak_pic_:
                                            ak_pic_.append(_akses_pic_())
                                        akp_, mm_f_, nmp_, pxy_p_ = ak_pic_[0]
                                        acc_p_ = akp_.access(mm_f_(px_, py_))
                                    except Exception as e_akp:
                                        _log.note(e_akp)
                                        acc_p_ = None
                                    via_p_ = acc_p_[1] if acc_p_ else None
                                    key_p_, how_p_ = (acc_p_[2] if acc_p_ else None), "jalur siku"
                                    # 3.15.48: tarikan terpendek bebas bangunan juga ke tiang cluster saudara; batas tegas
                                    # 50 m bila denah bangunan tersedia, tanpa denah tetap aturan 3.15.47 (+ galat GPS)
                                    bld_p_ = _bld_get_() if via_p_ is not None else None
                                    if bld_p_ is not None:
                                        try:
                                            res_p_ = _dbb.ukur(akp_, pxy_p_, mm_f_(px_, py_), bld_p_, via_p_)
                                        except Exception as e_dbp:
                                            _log.note(e_dbp)
                                            res_p_ = None
                                        if res_p_ is not None:
                                            via_p_, key_p_ = res_p_[0], res_p_[1]
                                            how_p_ = "garis lurus" if res_p_[2] == "lurus" else res_p_[2]
                                        thr_p_ = hp_max
                                    else:
                                        how_p_ = "jalur siku, denah bangunan tidak tersedia"
                                        thr_p_ = hp_max + via_margin
                                    if via_p_ is not None and via_p_ <= thr_p_:
                                        pn_p_, pc_p_ = nmp_.get(key_p_, ("tiang", ""))
                                        # teks ringkas: kolom keterangan DBF dibatasi 254 karakter
                                        qc[i_q] = (it_[0], "INFO_HP_AKSES_LEWAT_TIANG_SAUDARA",
                                                   "%s -> 1 PIC: %.1f m dari %s (%s; %s; <= %.0f m), bukan alasan reject; "
                                                   "drop dari tiang itu (tiang bersama). %s"
                                                   % (it_[2].split(" (baris")[0], via_p_, pn_p_, pc_p_, how_p_, hp_max,
                                                      it_[2][len(it_[2].split(" (baris")[0]) + 1:]),
                                                   it_[3], round(via_p_, 1), hp_max)
                                    elif via_p_ is not None:
                                        # nilai temuan = drop terpendek yang mungkin (jaringan 1 PIC bila lebih pendek)
                                        v_p_ = round(via_p_, 1) if it_[4] is None or via_p_ < it_[4] else it_[4]
                                        # 3.15.49: tanpa denah bangunan yang lengkap tetap peringatan cek manual
                                        k_p_ = "WARN_HP_JAUH_LEWAT_JALUR" if bld_p_ is None else it_[1]
                                        qc[i_q] = (it_[0], k_p_, it_[2].replace(
                                            " HPDB):", " HPDB): 1 PIC tetap %.1f m;" % via_p_, 1), it_[3], v_p_) + \
                                            tuple(it_[5:])
                                    continue
                                best_ = None
                                # 3.15.14 (WAILAN 1 PIC, 1 Des 2026): HP yang berada di Funnel cluster LAIN (data cluster lain
                                # digabung ke HPDB/KMZ ini) bukan rumah cluster ini; layanannya dinilai terhadap seluruh jaringan
                                # 1 PIC (tiang saudara yang dilewati jalur saudara itu). 34 HP 'jauh' WAILAN 8-35 m dari tiang
                                # Ling. 11/08/04. Aturan Kakaskasen (HP di funnel SENDIRI) tidak berubah.
                                mrg_ = (re.match(r"\s*(\S+)", it_[2] or "") or [None, ""])[1] in (merged_set_ or ())
                                for g_ in cov_hp:
                                    kd_ = g_.get("pole_kinds_sib") or []
                                    onr_ = g_.get("pole_on_route") or []
                                    lintas_ = not g_.get("tolerated")
                                    for j_, (x_, y_, n_) in enumerate(g_["poles"]):
                                        if j_ < len(onr_) and not onr_[j_]:
                                            continue        # tiang saudara yang tidak dilewati jalur kabel tidak bisa melayani drop
                                        d_ = _lintas.dist_m(px_, py_, x_, y_)
                                        # 3.15.20 (arahan pengguna 4 Des 2026: "HP > 50 m yang bisa dibackup cluster lain
                                        # bukan reject"): tiang cluster lain BEDA funnel yang dilewati jalur kabel cluster itu
                                        # sendiri dan <= hp_max dari HP juga melayani drop (menggantikan keputusan 3.14.0
                                        # Kakaskasen yang mensyaratkan tiang itu dilintasi kabel cluster ini).
                                        if lintas_ and d_ > hp_max:
                                            continue
                                        if best_ is None or d_ < best_[0]:
                                            best_ = (d_, n_, g_["label"], kd_[j_] if j_ < len(kd_) else "", x_, y_, lintas_)
                                if best_ is None:
                                    continue
                                ket_ = it_[2]
                                if best_[0] <= hp_max:
                                    cover_n += 1
                                    rr_ = re.search(r"baris (\d+)", ket_)
                                    if rr_:
                                        cover_rows.append(int(rr_.group(1)))
                                    jn_ = {"new": "tiang baru", "existing": "tiang eksisting"}.get(best_[3], "tiang")
                                    qc[i_q] = (it_[0], "INFO_HP_TERCOVER_TIANG_SAUDARA",
                                               "%s -> TERCOVER %s %s cluster %s %.1f m (<= %.0f m; %s): bukan alasan reject. "
                                               "Desain drop dari tiang itu (FAT/kabel cluster %s, catat sebagai tiang bersama) "
                                               "atau pindahkan HP ke cluster %s." % (
                                                   ket_, jn_, best_[1] or "-", best_[2], best_[0], hp_max,
                                                   "HP milik funnel cluster lain yang digabung ke data ini; dilayani "
                                                   "jaringan 1 PIC" if mrg_ and best_[6] and not _on_own_(best_[4], best_[5])
                                                   else "tiang bersama 1 PIC: kabel cluster ini melintas tiang itu"
                                                   if best_[6] and _on_own_(best_[4], best_[5])
                                                   else "DIBACKUP cluster lain (beda funnel): tiang di jalur kabel cluster "
                                                        "itu; koordinasikan FAT/drop dengan cluster tersebut" if best_[6]
                                                   else "1 PIC/berdampingan, satu funnel/wilayah induk",
                                                   "ini" if best_[6] and _on_own_(best_[4], best_[5]) else best_[2], best_[2]),
                                               [it_[0], QgsPointXY(best_[4], best_[5])],
                                               round(best_[0], 1), hp_max)
                                elif it_[1] == "HP_JAUH_DARI_TIANG" and it_[4] is not None and best_[0] < it_[4]:
                                    still_ += 1
                                    qc[i_q] = (it_[0], it_[1], ket_ + "; tiang terdekat cluster saudara %s: %s %.1f m (juga > %.0f m)"
                                               % (best_[2], best_[1] or "-", best_[0], hp_max)) + tuple(it_[3:])
                            # 3.15.12: drop lewat jalan depan dihitung ulang dengan tiang bersama 1 PIC yang dilintasi kabel
                            # cluster ini (atau tiang saudara satu funnel yang dilewati jalur saudara) - logika sama dengan di atas
                            try:
                                drop_i_ = [i_ for i_, it_ in enumerate(qc) if it_[1] in ("HP_DROP_LEWAT_JALAN_DEPAN",
                                                                                          "WARN_HP_DROP_LEWAT_JALAN_DEPAN",
                                                                                          "WARN_GANG_PERLU_TIANG",
                                                                                          "GANG_TANPA_TIANG")]
                                rl_d_ = locals().get("rl_")
                                if drop_i_ and rl_d_:
                                    extra_ = []
                                    for g_ in cov_hp:
                                        onr_ = g_.get("pole_on_route") or []
                                        for j_, (x_, y_, n_) in enumerate(g_["poles"]):
                                            if j_ < len(onr_) and not onr_[j_]:
                                                continue
                                            # 3.15.20: tiang cluster lain beda funnel di jalur kabelnya sendiri juga
                                            # boleh melayani drop (backup cluster lain, arahan pengguna 4 Des 2026)
                                            extra_.append(("%s (%s)" % (n_ or "-", g_["label"]), (x_, y_)))
                                    if extra_:
                                        try:
                                            from . import akses_drop as _adrop2
                                        except ImportError:
                                            import akses_drop as _adrop2
                                        xs2_ = [q_.x() for q_ in poles] + [e_[1][0] for e_ in extra_]
                                        ys2_ = [q_.y() for q_ in poles] + [e_[1][1] for e_ in extra_]
                                        ak3m_ = _adrop2.Akses([r_["pts"] for r_ in rl_d_],
                                                              [[a_, b_] for a_, b_ in own_segs_],
                                                              [(names[i_], (q_.x(), q_.y())) for i_, q_ in enumerate(poles)] + extra_,
                                                              (min(ys2_) + max(ys2_)) / 2.0, (min(xs2_) + max(xs2_)) / 2.0)
                                        # 3.15.14: HP funnel sendiri hanya dinilai dengan tiang yang sah untuknya (tanpa tiang [m])
                                        ex_own_ = [e_ for e_ in extra_ if "[m]" not in e_[0]]
                                        ak3_ = ak3m_ if len(ex_own_) == len(extra_) else _adrop2.Akses(
                                            [r_["pts"] for r_ in rl_d_], [[a_, b_] for a_, b_ in own_segs_],
                                            [(names[i_], (q_.x(), q_.y())) for i_, q_ in enumerate(poles)] + ex_own_,
                                            (min(ys2_) + max(ys2_)) / 2.0, (min(xs2_) + max(xs2_)) / 2.0)
                                        gang_rm_ = []
                                        for i_q in drop_i_:
                                            it_ = qc[i_q]
                                            if it_[1] in ("WARN_GANG_PERLU_TIANG", "GANG_TANPA_TIANG"):
                                                # 3.15.14: gang yang rumahnya ternyata dekat tiang bersama 1 PIC -> dinilai ulang
                                                pos_ = {meta[k_][0]: p_ for k_, (_r, p_) in enumerate(data)}
                                                mem_ = [pos_[int(b_)] for b_ in re.findall(r"baris (\d+)", it_[2])
                                                        if int(b_) in pos_]
                                                r4_ = [ak3_.drop((p_.x(), p_.y())) for p_ in mem_]
                                                Ls_ = [r_["L"] for r_ in r4_ if r_ and r_["L"] is not None
                                                       and r_["L"] > _adrop2.GANG_DROP_M]
                                                if len(Ls_) < _adrop2.GANG_MIN_HP or sum(
                                                        1 for v_ in Ls_ if v_ > _adrop2.GANG_FAR_M) < _adrop2.GANG_MIN_FAR:
                                                    gang_rm_.append(i_q)
                                                elif it_[1] == "GANG_TANPA_TIANG" and len(Ls_) < GANG_REJECT_MIN_HP:
                                                    # 3.15.58: sisa rumah tanpa tiang < 5 setelah tiang bersama 1 PIC -> warning
                                                    qc[i_q] = (it_[0], "WARN_GANG_PERLU_TIANG", "PENTING: " + it_[2]) + tuple(it_[3:])
                                                continue
                                            mrg3_ = (re.match(r"\s*(\S+)", it_[2] or "") or [None, ""])[1] in merged_set_
                                            r3_ = (ak3m_ if mrg3_ else ak3_).drop((it_[0].x(), it_[0].y()))
                                            if r3_ and r3_["L"] is not None and r3_["L"] <= hp_max and "(" in str(r3_["pole"]) \
                                                    and (mrg3_ or "[m]" not in str(r3_["pole"])):
                                                rr_ = re.search(r"baris (\d+)", it_[2])
                                                if rr_:
                                                    cover_rows.append(int(rr_.group(1)))
                                                cover_n += 1
                                                qc[i_q] = (it_[0], "INFO_HP_TERCOVER_TIANG_SAUDARA",
                                                           "%s -> TERCOVER tiang bersama 1 PIC %s: drop +-%.0f m (%s, <= %.0f m): "
                                                           "bukan alasan reject. Desain drop dari tiang itu (catat sebagai tiang "
                                                           "bersama)." % (it_[2].split(": rumah")[0], r3_["pole"], r3_["L"],
                                                                          r3_["how"], hp_max),
                                                           None, round(r3_["L"], 1), hp_max)
                                        if gang_rm_:
                                            qc[:] = [q_ for i_, q_ in enumerate(qc) if i_ not in set(gang_rm_)]
                                            rep.append("  Jalan/gang tanpa tiang yang ternyata terjangkau tiang bersama 1 PIC: %d "
                                                       "lokasi (tidak dicatat)" % len(gang_rm_))
                            except Exception as e_d3:
                                _log.note(e_d3)
                            if cover_n:
                                hp_cover_sib = (cover_n, sorted(cover_rows))
                                rep.append("  HP > %.0f m ke tiang sendiri tetapi TERCOVER tiang cluster saudara 1 PIC: %d (baris %s) - "
                                           "catatan, bukan alasan reject" % (hp_max, cover_n, _tambah.rows_compact(sorted(cover_rows))))
                            # ===== 3.12.0: jalur cluster ini ditumpu tiang cluster saudara 1 PIC (satu funnel/wilayah induk) =====
                            # Dasar: bentang = jarak dua TITIK TUMPU kabel berurutan ("Span Length: the horizontal distance between
                            # two adjacent supporting points of a cable", USDA RUS Bulletin 1751F-630; Corning AEN 14 "between
                            # consecutive poles"); tiang boleh dipakai bersama (UU 36/1999 ps. 34B sisipan UU Cipta Kerja; SE Kepala
                            # OIKN 011/2023). Toleransi sama dengan tiang cluster sendiri: tiang <= POLE_ON_LINE_M dari garis jalur
                            # menumpu kabel; simpul jalur <= snap_m dari tiang = titik tiang. Tiang saudara harus dilewati jalur
                            # cluster saudara itu (<= 2 m), agar benar-benar bagian jaringan 1 PIC. Review Suka Karya 2026: bentang
                            # KOTA RT 04 NP-08 - NP-06 240 m melewati 5 tiang RT 05 (celah terpanjang 53 m).
                            sib_on = [(x_, y_, n_ or "-", g_["label"], (g_.get("pole_kinds_sib") or [""] * (j_ + 1))[j_]
                                       if j_ < len(g_.get("pole_kinds_sib") or []) else "")
                                      for g_ in cov_sib for j_, (x_, y_, n_) in enumerate(g_["poles"])
                                      if j_ < len(g_.get("pole_on_route") or []) and g_["pole_on_route"][j_]]
                            # 3.15.14 (WAILAN, 1 Des 2026): tiang cluster saudara 1 PIC BEDA funnel yang berdiri DI ATAS jalur
                            # cluster ini (<= POLE_ON_LINE_M, sama dengan toleransi tiang sendiri) dan dilewati jalur saudara itu
                            # = tiang bersama yang menumpu kabel ini (dicatat sekali di KMZ saudara). L11 NP6-02 - NP6-01 98,8 m
                            # ditumpu NP-12 (1,3 m) & NP-13 (0,6 m) Ling. 08. Sama dengan logika 3.15.12 untuk drop HP.
                            sib_on += [(x_, y_, n_ or "-", g_["label"], (g_.get("pole_kinds_sib") or [""] * (j_ + 1))[j_]
                                        if j_ < len(g_.get("pole_kinds_sib") or []) else "")
                                       for g_ in pic_group if not g_.get("tolerated") and g_.get("poles")
                                       for j_, (x_, y_, n_) in enumerate(g_["poles"])
                                       if j_ < len(g_.get("pole_on_route") or []) and g_["pole_on_route"][j_]
                                       and _on_own_(x_, y_)]
                            n_node_sib = n_span_sib = 0
                            _kxs_, _kys_ = _geo.m_per_deg(_lat_c)
                            if sib_on and route_sup_:
                                node_kinds_ = {"WARN_BELOKAN_TANPA_TIANG": "belokan", "INFO_BELOKAN_KECIL_TANPA_TIANG": "belokan kecil",
                                               "UJUNG_JALUR_TANPA_TIANG": "ujung jalur", "WARN_SIMPANG_TANPA_TIANG": "percabangan",
                                               "WARN_JALUR_BERSILANG_TANPA_TIANG": "persilangan garis jalur"}
                                for i_q, it_ in enumerate(list(qc)):
                                    k_ = it_[1]
                                    if k_ in node_kinds_:
                                        px_, py_ = it_[0].x(), it_[0].y()
                                        d_, t_ = min(((_lintas.dist_m(px_, py_, t[0], t[1]), t) for t in sib_on), key=lambda z: z[0])
                                        if d_ <= snap_m:
                                            n_node_sib += 1
                                            qc[i_q] = (it_[0], "INFO_TITIK_JALUR_DI_TIANG_SAUDARA",
                                                       "%s -> %s ini %.1f m dari tiang %s cluster %s (dilewati jalur cluster itu, "
                                                       "<= snap %.0f m): ditumpu tiang saudara 1 PIC, bukan alasan reject. Pastikan "
                                                       "tiang itu dipasang %s." % (
                                                           it_[2], node_kinds_[k_], d_, t_[2], t_[3], snap_m,
                                                           "tambat akhir (dead-end) + treklam" if k_ == "UJUNG_JALUR_TANPA_TIANG"
                                                           else "treklam/tambat sudut sesuai sudut belok" if "belokan" in node_kinds_[k_]
                                                           else "tambat di percabangan"),
                                                       [it_[0], QgsPointXY(t_[0], t_[1])], round(d_, 1), snap_m)
                                    elif k_ == "JALUR_TANPA_TIANG" and it_[3]:
                                        # 3.13.0: bagian jalur tanpa tiang cluster ini yang ditumpu tiang cluster saudara
                                        xy_l_ = [(q_.x() * _kxs_, q_.y() * _kys_) for q_ in it_[3]]
                                        sup_ = [(t[0] * _kxs_, t[1] * _kys_) for t in sib_on]
                                        Lmax_, n_cut_, cuts_j_ = _integ.cut_gaps(xy_l_, sup_, POLE_ON_LINE_M)
                                        # ujung jalur yang berada <= snap_m dari tiang saudara = titik tiang (aturan simpul 3.12)
                                        end_sib_ = None
                                        if "ujung jalur:" in it_[2]:
                                            pe_ = it_[3][-1]
                                            de_, te_ = min(((_lintas.dist_m(pe_.x(), pe_.y(), t[0], t[1]), t) for t in sib_on),
                                                           key=lambda z: z[0])
                                            if de_ <= snap_m:
                                                end_sib_ = (de_, te_)
                                        if not n_cut_ and not end_sib_:
                                            continue
                                        pos_j_ = sorted([0.0, _integ._plen(xy_l_)] + list(cuts_j_))
                                        over_ = sorted((b_ - a_ for a_, b_ in zip(pos_j_, pos_j_[1:]) if b_ - a_ > span_max),
                                                       reverse=True)
                                        used_ = sorted({t[3] for t in sib_on if min(
                                            (_lintas._pt_seg_m(t[0], t[1], (a_.x(), a_.y()), (b_.x(), b_.y()))
                                             for a_, b_ in zip(it_[3], it_[3][1:])), default=1e9) <= POLE_ON_LINE_M})
                                        n_span_sib += 1
                                        tail_ = ("%d tiang cluster saudara %s menumpu jalur ini (<= %.0f m dari garis); tanpa "
                                                 "tiang saudara %.1f m" % (n_cut_, ", ".join(used_), POLE_ON_LINE_M,
                                                                          it_[4] or 0))
                                        if end_sib_:
                                            tail_ += ("; ujung jalur %.1f m dari tiang %s cluster %s (<= snap %.0f m) = ujung di "
                                                      "tiang saudara" % (end_sib_[0], end_sib_[1][2], end_sib_[1][3], snap_m))
                                        if len(over_) > 1:
                                            tail_ += "; %d bagian > %.0f m (%s m)" % (
                                                len(over_), span_max, ", ".join("%.1f" % v_ for v_ in over_))
                                        pn_ = it_[2].split(":")[0]
                                        if Lmax_ <= span_reg:
                                            qc[i_q] = (it_[0], "INFO_RENTANG_DITUMPU_TIANG_SAUDARA",
                                                       "%s: bagian tanpa tiang terpanjang %.1f m <= %.0f m setelah %s - bukan "
                                                       "alasan reject" % (pn_, Lmax_, span_reg, tail_), it_[3],
                                                       round(Lmax_, 1), span_reg)
                                        elif Lmax_ <= span_max:
                                            qc[i_q] = (it_[0], "INFO_RENTANG_REGULASI",
                                                       "%s: bagian tanpa tiang terpanjang %.1f m, di atas batas regulasi daerah "
                                                       "%.0f m tetapi <= %.0f m Handbook (%s): perlu justifikasi/izin pemda" % (
                                                           pn_, Lmax_, span_reg, span_max, tail_), it_[3], round(Lmax_, 1),
                                                       span_reg)
                                        else:
                                            qc[i_q] = (it_[0], k_, "%s; terpanjang tanpa tumpuan %.1f m > %.0f m setelah %s"
                                                       % (it_[2], Lmax_, span_max, tail_), it_[3], round(Lmax_, 1),
                                                       span_max)
                                    elif k_ == "JALUR_TERPUTUS" and integ_geo:
                                        # 3.13.0: bagian jalur yang tersambung ke jalur cluster saudara 1 PIC (satu jaringan)
                                        mm_ = re.search(r"#(\d+)", it_[2])
                                        xy_c_ = integ_geo.get(int(mm_.group(1))) if mm_ else None
                                        if not xy_c_:
                                            continue
                                        hit_ = None
                                        for g_ in cov_sib:
                                            for ln_s_ in (g_.get("lines") or []):
                                                for a_, b_ in zip(ln_s_, ln_s_[1:]):
                                                    for p_ in xy_c_:
                                                        dd_ = _lintas._pt_seg_m(p_[0] / _kxs_, p_[1] / _kys_, a_, b_)
                                                        if dd_ <= snap_m and (hit_ is None or dd_ < hit_[0]):
                                                            hit_ = (dd_, g_["label"])
                                        if hit_:
                                            n_node_sib += 1
                                            integ_sib_ok.add(int(mm_.group(1)))
                                            qc[i_q] = (it_[0], "INFO_JALUR_TERSAMBUNG_LEWAT_SAUDARA",
                                                       "%s -> tersambung ke jalur cluster saudara %s (%.1f m <= snap %.0f m): "
                                                       "satu jaringan 1 PIC, bukan alasan reject. Pastikan sambungan kabelnya "
                                                       "di tiang." % (it_[2].split(". Sambungkan")[0], hit_[1], hit_[0], snap_m),
                                                       it_[3], round(hit_[0], 1), snap_m)
                                    elif k_ in ("RENTANG_NP_NP", "RENTANG_NP_EP", "INFO_RENTANG_REGULASI") and it_[3]:
                                        line_ = list(it_[3])
                                        cum_, acc_ = [0.0], 0.0
                                        for a_, b_ in zip(line_, line_[1:]):
                                            acc_ += _lintas.dist_m(a_.x(), a_.y(), b_.x(), b_.y())
                                            cum_.append(acc_)
                                        L0_ = acc_
                                        if L0_ <= 0:
                                            continue
                                        cuts_, used_, n_tp_ = [], set(), 0
                                        # 3.15.46 (BITUNG 1 PIC, 11 Des 2026): tiang saudara memotong SETIAP lintasan garis
                                        # (_cut_pos, sama dengan cut_gaps 3.15.44). Dulu hanya segmen terdekat: jalur yang
                                        # digambar bolak-balik melewati NP 6M 2547740356 di sudut dua kali, lintasan kedua
                                        # tampak tanpa tiang -> bentang palsu 72,3 m (sebenarnya 37,2 + 35,1 m).
                                        xy_m_ = [(q_.x() * _kxs_, q_.y() * _kys_) for q_ in line_]
                                        cum_m_ = [0.0]
                                        for a_, b_ in zip(xy_m_, xy_m_[1:]):
                                            cum_m_.append(cum_m_[-1] + ((b_[0] - a_[0]) ** 2 + (b_[1] - a_[1]) ** 2) ** 0.5)
                                        sc_ = L0_ / cum_m_[-1] if cum_m_[-1] > 0 else 1.0
                                        for t in sib_on:
                                            hit_t_ = False
                                            for s_ in _integ._cut_pos(xy_m_, cum_m_, (t[0] * _kxs_, t[1] * _kys_),
                                                                      POLE_ON_LINE_M):
                                                s_ *= sc_
                                                if 1.0 < s_ < L0_ - 1.0:
                                                    cuts_.append(s_)
                                                    hit_t_ = True
                                            if hit_t_:
                                                n_tp_ += 1
                                                used_.add(t[3])
                                        if not cuts_:
                                            continue
                                        pos_ = sorted([0.0, L0_] + cuts_)
                                        Lmax_ = max(b_ - a_ for a_, b_ in zip(pos_, pos_[1:]))
                                        pn_ = it_[2].split(":")[0]
                                        jenis_ = "NP-EP" if k_ == "RENTANG_NP_EP" else ("NP-NP" if k_ == "RENTANG_NP_NP" else
                                                                                        (it_[2].split("rentang ")[1].split(" ")[0]
                                                                                         if "rentang " in it_[2] else "NP-NP"))
                                        tail_ = ("%d tiang cluster saudara %s menumpu jalur ini (<= %.0f m dari garis); tanpa tiang "
                                                 "saudara %.1f m" % (n_tp_, ", ".join(sorted(used_)), POLE_ON_LINE_M, L0_))
                                        if route_int:
                                            # 3.13.0: semua bagian > batas disebut (dulu hanya yang terpanjang; review Suka
                                            # Karya RT 16: bagian 65,6 m di rentang yang sama tidak terlihat)
                                            over_ = sorted((b_ - a_ for a_, b_ in zip(pos_, pos_[1:]) if b_ - a_ > span_max),
                                                           reverse=True)
                                            if len(over_) > 1:
                                                tail_ += "; %d bagian > %.0f m (%s m)" % (
                                                    len(over_), span_max, ", ".join("%.1f" % v_ for v_ in over_))
                                        n_span_sib += 1
                                        if k_ != "INFO_RENTANG_REGULASI":
                                            for e_ in list(long_list):
                                                if e_[1] == pn_ and abs(e_[0] - round(L0_, 1)) < 1.0 + 0.02 * L0_:
                                                    long_list.remove(e_)
                                                    long_n -= 1
                                                    break
                                        if Lmax_ <= span_reg:
                                            qc[i_q] = (it_[0], "INFO_RENTANG_DITUMPU_TIANG_SAUDARA",
                                                       "%s: rentang terpanjang %.1f m <= %.0f m setelah %s - bukan alasan reject"
                                                       % (pn_, Lmax_, span_reg, tail_), it_[3], round(Lmax_, 1), span_reg)
                                        elif Lmax_ <= span_max:
                                            qc[i_q] = (it_[0], "INFO_RENTANG_REGULASI",
                                                       "%s: rentang %s %.1f m, di atas batas regulasi daerah %.0f m tetapi <= %.0f m "
                                                       "Handbook (%s): perlu justifikasi/izin pemda" % (
                                                           pn_, jenis_, Lmax_, span_reg, span_max, tail_), it_[3],
                                                       round(Lmax_, 1), span_reg)
                                        else:
                                            long_list.append((round(Lmax_, 1), pn_, jenis_))
                                            long_n += 1
                                            qc[i_q] = (it_[0], k_ if k_ != "INFO_RENTANG_REGULASI" else "RENTANG_NP_NP",
                                                       "%s: rentang %s %.1f m > %.0f m (sepanjang jalur; %s); sisipkan tiang di "
                                                       "tengah%s" % (pn_, jenis_, Lmax_, span_max, tail_,
                                                                     (" - lebih %.2f m dari batas: tetap pelanggaran "
                                                                      "(alasan reject)" % (Lmax_ - span_max))
                                                                     if Lmax_ - span_max < hp_tol else ""),
                                                       it_[3], round(Lmax_, 1), span_max)
                                if n_node_sib or n_span_sib:
                                    rep.append("  Jalur ditumpu tiang cluster saudara 1 PIC: %d titik belok/ujung/simpang, %d rentang "
                                               "dihitung ulang dengan tiang saudara" % (n_node_sib, n_span_sib))
                            node_span_sib = (n_node_sib, n_span_sib)
                            # ===== 3.15.44: BAGIAN JALUR BERSAMA dinilai SEKALI, di cluster pemilik wilayahnya =====
                            # Kajian BITUNG Girian Weru Dua (11 Des 2026, 4 cluster 1 PIC): KMZ tiap cluster memuat jalur
                            # kabel bersama yang sama (+-7,4 km), sehingga satu bentang > 60 m di wilayah cluster saudara
                            # tercatat 'jalur tanpa tiang' di 3-4 cluster sekaligus (29 temuan = +-21 lokasi; 2547740358
                            # reject hanya karena bentang milik saudara). Setelah tiang saudara dihitung (di atas), bagian
                            # > batas yang KEDUA ujungnya tiang saudara (bukan tiang cluster ini, bukan ujung jalur lepas),
                            # titik tengahnya di BOUNDARY cluster saudara X (bukan BOUNDARY sendiri), X memiliki salah satu
                            # tiang ujungnya, dan garis jalur KMZ X sendiri melewati seluruh bagian itu (tiang ujung X juga
                            # <= POLE_ON_LINE_M dari garis X) adalah bentang jaringan X: X pasti menilainya (ujung = tiang
                            # sendiri), di cluster ini INFO. Selain itu tetap alasan reject di sini. Diperiksa silang di
                            # BITUNG: 9 bagian dialihkan, 9 dilaporkan pemiliknya, 0 hilang. Batas & toleransi tidak berubah
                            # (span_max, POLE_ON_LINE_M, boundary_edge_tol_m).
                            bnd_own_ = list(own_bnd or [])
                            bnd_net_ = [(g_["label"], b_) for g_ in pic_group
                                        for b_ in (g_.get("bnd_net") or g_.get("bnd") or [])]
                            n_bagi_ = 0
                            if sib_on and route_sup_ and bnd_net_ and bool(qcp("cross_1pic_shared_route_owner", True)):
                                # Tumpuan = tiang saudara di jalur + TIANG SENDIRI (<= POLE_ON_LINE_M dari garis; gap_parts
                                # menyaring jaraknya). Tanpa tiang sendiri, bentang di antara tiang cluster ini terpotong di
                                # tiang saudara lalu dioper ke saudara, dan saudara mengopernya balik (BITUNG 2547740358:
                                # bentang 80,5/83,7 m di antara tiang 2547740358 sendiri hilang dari keempat cluster).
                                n_sib_ = len(sib_on)
                                own_p_ = list(own_c.get("poles") or [])
                                sup_b_ = [(t[0] * _kxs_, t[1] * _kys_) for t in sib_on] + \
                                         [(t[0] * _kxs_, t[1] * _kys_) for t in own_p_]

                                def _sup_nm_(j_):
                                    if j_ < n_sib_:
                                        return "%s %s" % (sib_on[j_][2], (re.search(r"\d{9,}", str(sib_on[j_][3])) or
                                                                           [str(sib_on[j_][3])])[0])
                                    return "%s (cluster ini)" % (own_p_[j_ - n_sib_][2] or "tiang")

                                lines_by_ = {g_["label"]: (g_.get("lines") or []) for g_ in pic_group}

                                def _on_lines_(x_, y_, ln_):
                                    return any(_lintas._pt_seg_m(x_, y_, a_, b_) <= POLE_ON_LINE_M
                                               for l_ in ln_ for a_, b_ in zip(l_, l_[1:]))

                                def _milik_(pt_, lab_):
                                    """Bagian pt_ (kedua ujungnya tiang cluster saudara lab_) dinilai di cluster lab_ hanya
                                    bila: (1) titik tengahnya bukan di BOUNDARY sendiri, (2) di BOUNDARY lab_, dan (3) garis
                                    jalur KMZ lab_ sendiri melewati seluruh bagian itu (<= POLE_ON_LINE_M) - jadi cluster lab_
                                    benar-benar menilai bentang tiang-tiangnya sendiri. Uji Tomohon Kakaskasen: kabel Lingk. 1
                                    yang hanya digambar di KMZ Lingk. 1 lewat tiang Lingk. 2 TIDAK dialihkan (Lingk. 2 tidak
                                    punya garis itu, bentangnya tidak pernah dinilai di sana)."""
                                    x_, y_ = pt_["mid"][0] / _kxs_, pt_["mid"][1] / _kys_
                                    if any(in_poly(x_, y_, b_) for b_ in bnd_own_):
                                        return False
                                    bl_ = [b_ for lb_, b_ in bnd_net_ if lb_ == lab_]
                                    if not any(in_poly(x_, y_, b_) or dist_to_poly_m(x_, y_, b_) <= bnd_tol for b_ in bl_):
                                        return False
                                    ln_ = lines_by_.get(lab_) or []
                                    if not ln_:
                                        return False
                                    for q_ in pt_["pts"] + [pt_["mid"]]:
                                        if not _on_lines_(q_[0] / _kxs_, q_[1] / _kys_, ln_):
                                            return False
                                    # (4) tiang ujung milik lab_ juga <= POLE_ON_LINE_M dari garis KMZ lab_ sendiri, jadi di
                                    # cluster lab_ tiang itu pasti menjadi ujung bentang (tiang sendiri) dan bentangnya dinilai
                                    mine_ = [j_ for j_ in (pt_["ia"], pt_["ib"]) if sib_on[j_][3] == lab_]
                                    return bool(mine_) and all(_on_lines_(sib_on[j_][0], sib_on[j_][1], ln_) for j_ in mine_)
                                for i_q, it_ in enumerate(list(qc)):
                                    if it_[1] != "JALUR_TANPA_TIANG" or not it_[3] or len(it_[3]) < 2:
                                        continue
                                    head_ = str(it_[2])
                                    own_a_ = " - ujung jalur:" in head_.split(";")[0] or ": rentang" in head_.split(";")[0]
                                    own_b_ = ": rentang" in head_.split(";")[0] and " - ujung jalur:" not in head_.split(";")[0]
                                    xy_b_ = [(q_.x() * _kxs_, q_.y() * _kys_) for q_ in it_[3]]
                                    parts_ = _integ.gap_parts(xy_b_, sup_b_, POLE_ON_LINE_M, span_max)
                                    if not parts_:
                                        # potongan 'jalur tanpa tiang' yang KEDUA ujungnya di tiang saudara dan semua
                                        # bentangnya <= batas: ditumpu tiang saudara (cut_gaps hanya menghitung tiang di
                                        # TENGAH garis). BITUNG: potongan 29,3 m di antara 2 tiang saudara tercatat di 3 cluster.
                                        all_ = _integ.gap_parts(xy_b_, sup_b_, POLE_ON_LINE_M, -1.0)
                                        if head_.startswith("Jalur tanpa tiang") and all_ and all_[0]["ia"] is not None \
                                                and all_[-1]["ib"] is not None:
                                            Lm_ = max(p_["panjang"] for p_ in all_)
                                            tl_ = "kedua ujung ditumpu tiang di jalur: %s" % ", ".join(
                                                _sup_nm_(j_) for j_ in (all_[0]["ia"], all_[-1]["ib"]))
                                            n_bagi_ += 1
                                            if Lm_ <= span_reg:
                                                qc[i_q] = (it_[0], "INFO_RENTANG_DITUMPU_TIANG_SAUDARA",
                                                           "%s: bagian tanpa tiang terpanjang %.1f m <= %.0f m (%s) - bukan "
                                                           "alasan reject" % (head_.split(":")[0], Lm_, span_reg, tl_),
                                                           it_[3], round(Lm_, 1), span_reg)
                                            else:
                                                qc[i_q] = (it_[0], "INFO_RENTANG_REGULASI",
                                                           "%s: bagian tanpa tiang terpanjang %.1f m, di atas batas regulasi daerah "
                                                           "%.0f m tetapi <= %.0f m Handbook (%s): perlu justifikasi/izin pemda" % (
                                                               head_.split(":")[0], Lm_, span_reg, span_max, tl_),
                                                           it_[3], round(Lm_, 1), span_reg)
                                        continue
                                    sisa_, bagi_ = [], []
                                    for pt_ in parts_:
                                        ea_ = "own" if ((pt_["ia"] is None and own_a_) or
                                                        (pt_["ia"] is not None and pt_["ia"] >= n_sib_)) else (
                                            "sib" if pt_["ia"] is not None else "ujung")
                                        eb_ = "own" if ((pt_["ib"] is None and own_b_) or
                                                        (pt_["ib"] is not None and pt_["ib"] >= n_sib_)) else (
                                            "sib" if pt_["ib"] is not None else "ujung")
                                        lb_ = None
                                        # kedua ujung tiang cluster saudara, dan cluster pemilik wilayah bagian itu memiliki
                                        # salah satu tiang ujungnya (bentang tiang-tiangnya sendiri, mis. lintas cluster
                                        # NP-57 2547740355 - NP-26 2547740356 di BOUNDARY 2547740356 dinilai di 2547740356).
                                        # Ujung jalur lepas tetap tanggungan cluster ini.
                                        if ea_ == "sib" and eb_ == "sib":
                                            for lab_ in dict.fromkeys((sib_on[pt_["ia"]][3], sib_on[pt_["ib"]][3])):
                                                if _milik_(pt_, lab_):
                                                    lb_ = lab_
                                                    break
                                        nm_ = [_sup_nm_(j_) if j_ is not None else
                                               ("tiang cluster ini" if e_ == "own" else "ujung jalur")
                                               for j_, e_ in ((pt_["ia"], ea_), (pt_["ib"], eb_))]
                                        (bagi_ if lb_ else sisa_).append((pt_, lb_, nm_))
                                    if not bagi_:
                                        continue
                                    n_bagi_ += 1
                                    txt_b_ = "; ".join("%.1f m (%s) di BOUNDARY %s" % (
                                        p_["panjang"], " - ".join(n_) or "ujung jalur",
                                        (re.search(r"\d{9,}", l_) or [l_])[0])
                                        for p_, l_, n_ in bagi_)
                                    if not sisa_:
                                        Lb_ = max(p_["panjang"] for p_, _l, _n in bagi_)
                                        qc[i_q] = (it_[0], "INFO_JALUR_BERSAMA_DI_SAUDARA",
                                                   "%s -> semua bagian > %.0f m ada di jaringan cluster saudara 1 PIC (%s): "
                                                   "bentang itu dinilai di cluster pemilik wilayahnya (rentang tiang-tiangnya "
                                                   "sendiri), bukan alasan reject di cluster ini. Jalur bersama: pastikan "
                                                   "tiang sisipannya dipasang oleh cluster tersebut." % (
                                                       head_.split(";")[0], span_max, txt_b_),
                                                   it_[3], round(Lb_, 1), span_max)
                                    else:
                                        Ls_ = max(p_["panjang"] for p_, _l, _n in sisa_)
                                        txt_s_ = "; ".join("%.1f m (%s) tengah %.6f, %.6f" % (
                                            p_["panjang"], " - ".join(n_),
                                            p_["mid"][1] / _kys_, p_["mid"][0] / _kxs_) for p_, _l, n_ in sisa_)
                                        qc[i_q] = (it_[0], it_[1], "%s; bagian di jaringan cluster saudara dinilai di sana (%s); "
                                                   "yang menjadi tanggungan cluster ini %.1f m > %.0f m: %s" % (
                                                       head_, txt_b_, Ls_, span_max, txt_s_), it_[3], round(Ls_, 1), span_max)
                                if n_bagi_:
                                    rep.append("  Jalur bersama 1 PIC: %d bagian jalur tanpa tiang yang bentangnya > %.0f m berada di "
                                               "BOUNDARY cluster saudara -> dinilai di cluster itu, bukan alasan reject di sini"
                                               % (n_bagi_, span_max))
                            # 3.13.0: tiang/jalur di luar BOUNDARY cluster ini tetapi di BOUNDARY cluster saudara 1 PIC
                            bnd_sib_ = [(g_["label"], b_) for g_ in cov_sib for b_ in (g_.get("bnd") or [])]
                            if route_int and bnd_sib_:
                                n_bs_ = 0
                                for i_q, it_ in enumerate(list(qc)):
                                    if it_[1] not in ("WARN_TIANG_LUAR_BOUNDARY", "WARN_JALUR_LUAR_BOUNDARY"):
                                        continue
                                    pts_c_ = list(it_[3]) if it_[3] else [it_[0]]
                                    labs_ = set()
                                    ok_c_ = True
                                    for q_ in pts_c_:
                                        hit_b_ = [lb_ for lb_, b_ in bnd_sib_ if in_poly(q_.x(), q_.y(), b_) or
                                                  dist_to_poly_m(q_.x(), q_.y(), b_) <= bnd_tol]
                                        if not hit_b_:
                                            ok_c_ = False
                                            break
                                        labs_.add(hit_b_[0])
                                    if ok_c_:
                                        n_bs_ += 1
                                        qc[i_q] = (it_[0], "INFO_TIANG_JALUR_DI_BOUNDARY_SAUDARA",
                                                   "%s -> di BOUNDARY cluster saudara %s (1 PIC/berdampingan satu funnel): "
                                                   "bukan alasan reject; catat sebagai tiang/jalur bersama" % (
                                                       it_[2].split(": pastikan")[0].split(": bila")[0],
                                                       ", ".join(sorted(labs_))), it_[3], it_[4], it_[5])
                                if n_bs_:
                                    rep.append("  Tiang/jalur di luar BOUNDARY sendiri tetapi di BOUNDARY cluster saudara 1 PIC: %d" % n_bs_)
                            # standar 1 dihitung ulang dari HP yang masih > batas setelah tiang saudara diperhitungkan
                            far_left = [it_ for it_ in qc if it_[1] == "HP_JAUH_DARI_TIANG"]
                            if cover_n:
                                std[1] = (not far_left, ("%d HP lebih dari %.0f m ke tiang (%d lain tercover tiang cluster saudara)"
                                                         % (len(far_left), hp_max, cover_n)) if far_left else
                                          "semua HP <= %.0f m ke tiang cluster ini atau tiang cluster saudara 1 PIC (%d HP lewat "
                                          "tiang saudara)" % (hp_max, cover_n))
                    # ===== 3.15.8: SATU JARINGAN 1 PIC LINTAS FUNNEL - topologi jalur dinilai pada jaringan gabungan =====
                    # Cluster saudara yang jalurnya tersambung/tiangnya dipakai bersama (one_net) tetapi funnel-nya berbeda
                    # (mis. Dembe Jaya RW 01/RW 02 Gorontalo, satu funnel per RW) tidak mendapat toleransi tiang/HP (aturan
                    # 3.14.0, kasus Kakaskasen: tiang lintas funnel tidak boleh menutupi HP > 50 m / rentang). Namun TOPOLOGI
                    # jaringannya satu: bagian jalur yang tersambung lewat jalur saudara bukan 'jalur terputus', dan ujung
                    # jalur yang berakhir TEPAT di tiang saudara (<= cross_1pic_net_join_m, bawaan 2 m = galat gambar)
                    # bukan 'ujung tanpa tiang'. Keduanya jadi WARNING (bangun bersama, tiang dicatat sekali di BOQ), bukan
                    # alasan reject. HP > 50 m dan rentang tetap dinilai dengan tiang cluster sendiri.
                    net_sib_ = [g_ for g_ in pic_group if g_.get("one_net") and not g_.get("tolerated") and g_.get("lines")]
                    if net_sib_ and route_sup_ and bool(qcp("cross_1pic_net_topology", True)):
                        tol_n_ = float(qcp("cross_1pic_net_join_m", 2.0))
                        sib_pts_ = [(x_, y_, n_ or "-", g_["label"]) for g_ in net_sib_ for (x_, y_, n_) in (g_.get("poles") or [])]
                        kx_n_, ky_n_ = _geo.m_per_deg(_lat_c)
                        n_x_ = 0
                        for i_q, it_ in enumerate(list(qc)):
                            k_ = it_[1]
                            if k_ in ("UJUNG_JALUR_TANPA_TIANG", "WARN_SIMPANG_TANPA_TIANG") and sib_pts_:
                                px_, py_ = it_[0].x(), it_[0].y()
                                d_, t_ = min(((_lintas.dist_m(px_, py_, t[0], t[1]), t) for t in sib_pts_), key=lambda z: z[0])
                                if d_ <= tol_n_:
                                    n_x_ += 1
                                    qc[i_q] = (it_[0], "WARN_JALUR_LINTAS_FUNNEL_1PIC",
                                               "%s -> %s ini %.1f m dari tiang %s cluster %s (satu jaringan 1 PIC, funnel "
                                               "berbeda): bukan ujung lepas. Tiang itu milik cluster lain: bangun bersama, "
                                               "catat tiang sekali di BOQ, dan rapikan garis agar tepat di tiang" % (
                                                   it_[2].split(":")[0], "ujung jalur" if k_ == "UJUNG_JALUR_TANPA_TIANG"
                                                   else "percabangan", d_, t_[2], t_[3]),
                                               [it_[0], QgsPointXY(t_[0], t_[1])], round(d_, 1), tol_n_)
                            elif k_ == "JALUR_TERPUTUS" and integ_geo:
                                mm_ = re.search(r"#(\d+)", it_[2])
                                xy_c_ = integ_geo.get(int(mm_.group(1))) if mm_ else None
                                if not xy_c_:
                                    continue
                                hit_ = None
                                for g_ in net_sib_:
                                    for ln_s_ in g_["lines"]:
                                        for a_, b_ in zip(ln_s_, ln_s_[1:]):
                                            for p_ in xy_c_:
                                                dd_ = _lintas._pt_seg_m(p_[0] / kx_n_, p_[1] / ky_n_, a_, b_)
                                                if dd_ <= tol_n_ and (hit_ is None or dd_ < hit_[0]):
                                                    hit_ = (dd_, g_["label"])
                                if hit_:
                                    n_x_ += 1
                                    integ_sib_ok.add(int(mm_.group(1)))
                                    qc[i_q] = (it_[0], "WARN_JALUR_LINTAS_FUNNEL_1PIC",
                                               "%s -> tersambung ke jalur cluster %s (%.1f m; satu jaringan 1 PIC, funnel "
                                               "berbeda): bukan jalur terputus, tetapi serat bagian ini lewat jaringan cluster "
                                               "lain - bangun bersama dan sambungkan di tiang" % (
                                                   it_[2].split(". Sambungkan")[0], hit_[1], hit_[0]),
                                               it_[3], round(hit_[0], 1), tol_n_)
                        if n_x_:
                            node_span_sib = (node_span_sib[0] + n_x_, node_span_sib[1]) if node_span_sib else (n_x_, 0)
                            rep.append("  SATU JARINGAN 1 PIC LINTAS FUNNEL (%s): %d ujung/percabangan/bagian jalur tersambung lewat "
                                       "jaringan cluster saudara -> WARNING (bangun bersama), bukan alasan reject. HP > %.0f m dan "
                                       "rentang tetap dinilai dengan tiang cluster sendiri (funnel berbeda)." % (
                                           ", ".join(g_["label"] for g_ in net_sib_), n_x_, hp_max))
                    # ===== 3.15.8: tiang BARU dua cluster satu jaringan yang berdekatan di JALUR YANG SAMA =====
                    # Tiang ganda lintas cluster dulu hanya dikenali bila koordinatnya sama (<= 1 m). Uji Tegal 21-11-2026:
                    # NP7-02 Pepedan RW 04 berdiri +-19-21 m di antara NP7-03 dan NP7-04 RW 03 di ruas jalan yang sama
                    # (jalur kedua cluster berimpit) = dua deret tiang baru di satu ruas -> BOQ boros; kabel kedua cluster
                    # cukup memakai tiang yang sama. WARNING (tidak mengubah status), berlaku untuk saudara satu jaringan
                    # baik satu funnel maupun lintas funnel.
                    par_m_ = float(qcp("cross_1pic_pole_pair_m", 25.0))
                    # koridor jalan yang sama: deret tiang di sisi jalan yang berseberangan berjarak +-4-8 m (uji Tegal)
                    on_m_ = float(qcp("cross_1pic_pole_on_route_m", 8.0))
                    same_m_ = float(qcp("cross_1pic_pole_same_m", 2.0))
                    net_all_ = [g_ for g_ in pic_group if g_.get("one_net") and g_.get("poles") and g_.get("lines")]
                    if net_all_ and par_m_ > 0:
                        own_segs_ = [((a_.x(), a_.y()), (b_.x(), b_.y())) for _ka, _kb, _L, a_, b_ in seg_list]
                        seen_pp_ = set()
                        n_pp_ = 0
                        for i_p_, p_ in enumerate(poles):
                            if kinds[i_p_] != "new":
                                continue
                            for g_ in net_all_:
                                kd_s_ = g_.get("pole_kinds_sib") or []
                                for j_, (x_, y_, n_) in enumerate(g_["poles"]):
                                    if j_ < len(kd_s_) and kd_s_[j_] != "new":
                                        continue
                                    d_pp_ = _lintas.dist_m(p_.x(), p_.y(), x_, y_)
                                    if not (1.0 < d_pp_ <= par_m_):
                                        continue
                                    # keduanya harus di jalur bersama: tiang ini di garis jalur saudara, tiang saudara di
                                    # garis jalur cluster ini
                                    if min((_lintas._pt_seg_m(p_.x(), p_.y(), a_, b_) for ln_ in g_["lines"]
                                            for a_, b_ in zip(ln_, ln_[1:])), default=1e9) > on_m_:
                                        continue
                                    if min((_lintas._pt_seg_m(x_, y_, a_, b_) for a_, b_ in own_segs_), default=1e9) > on_m_:
                                        continue
                                    key_pp_ = (names[i_p_], g_["label"], n_)
                                    if key_pp_ in seen_pp_:
                                        continue
                                    seen_pp_.add(key_pp_)
                                    n_pp_ += 1
                                    if d_pp_ <= same_m_:
                                        # 1-2 m = tiang fisik yang sama (galat gambar), lolos dari cek 'koordinat sama
                                        # <= 1 m' lintas cluster (uji Tegal: NP7-08 RW 04 & NP7-08 RW 03, 1,4 m)
                                        qc.append((p_, "TIANG_BARU_GANDA_SAUDARA",
                                                   "%s (tiang baru) hanya %.1f m dari tiang baru %s cluster %s: tiang yang "
                                                   "SAMA dicatat di dua cluster (BOQ tiang ganda). Catat di satu cluster saja, "
                                                   "di cluster lain jadikan tiang bersama/eksisting" % (
                                                       names[i_p_] or "tiang", d_pp_, n_ or "-", g_["label"]),
                                                   [p_, QgsPointXY(x_, y_)], round(d_pp_, 1), same_m_))
                                        continue
                                    qc.append((p_, "WARN_TIANG_BARU_DEKAT_SAUDARA",
                                               "%s (tiang baru) hanya %.1f m dari tiang baru %s cluster %s di jalur yang sama "
                                               "(satu jaringan 1 PIC): dua deret tiang di satu ruas = BOQ boros. Pakai tiang "
                                               "bersama untuk kabel kedua cluster dan catat sekali" % (
                                                   names[i_p_] or "tiang", d_pp_, n_ or "-", g_["label"]),
                                               [p_, QgsPointXY(x_, y_)], round(d_pp_, 1), par_m_))
                        if n_pp_:
                            rep.append("  Tiang baru berdekatan dgn tiang baru cluster saudara di jalur yang sama (<= %.0f m): %d "
                                       "pasang - pakai tiang bersama" % (par_m_, n_pp_))
                except Exception as e_1pic:
                    # bagian 1 PIC gagal: kembalikan temuan & standar seperti sebelum bagian ini (cek inti tetap utuh)
                    qc[:] = qc_before_1pic_
                    if std1_before_ is not None:
                        std[1] = std1_before_
                    long_list[:] = ll_before_[0]
                    long_n = ll_before_[1]
                    hp_cover_sib, node_span_sib = (0, []), (0, 0)
                    rep.append("  ! Cek tiang cluster saudara 1 PIC dilewati (galat: %s) - temuan per cluster tidak diubah"
                               % str(e_1pic)[:120])
                    _log.note(e_1pic)
                rep.extend(cres["report"])
                for f_ in cres["findings"]:
                    ln_ = [QgsPointXY(a_, b_) for a_, b_ in f_["line"]] if f_.get("line") else None
                    qc.append((QgsPointXY(f_["x"], f_["y"]), f_["kind"], f_["ket"], ln_, f_.get("val"), f_.get("lim")))
                # 3.15.26 (TEGAL JATIRAWA RW 02): koordinat HPDB disalin dari cluster lain. Temuan per HP yang lahir dari
                # koordinat salinan itu (di luar boundary, jauh dari tiang, di luar/di funnel lain, tanpa pasangan KMZ) tetap
                # ditampilkan, tetapi diberi akar masalahnya agar tidak dibaca sebagai 87 masalah terpisah.
                salinan_ = cres.get("copied") or []
                if salinan_:
                    akibat_kinds_ = ("HP_JAUH_DARI_TIANG", "HP_LUAR_BOUNDARY", "HP_LUAR_FUNNEL", "HP_LUAR_FUNNEL_HPDB",
                                     "HP_DI_FUNNEL_LAIN",
                                     "HP_HPDB_TIDAK_ADA_DI_KMZ", "HP_BERGESER", "WARN_HP_KOORDINAT_BEDA_KMZ",
                                     "HP_JAUH_LEWAT_JALUR", "HP_DROP_LEWAT_JALAN_DEPAN", "WARN_HP_DROP_LEWAT_JALAN_DEPAN",
                                     "INFO_HP_AKSES_DALAM")
                    for c_ in salinan_:
                        pts_c_ = {(round(x_, 7), round(y_, 7)) for x_, y_ in c_.get("pts") or []}
                        tag_c_ = " | akar masalah: koordinat HPDB disalin dari cluster %s (perbaiki koordinatnya dulu)" % c_["sib"]
                        for i_q_, it_ in enumerate(qc):
                            if it_[1] in akibat_kinds_ and tag_c_ not in (it_[2] or "") and \
                                    (round(it_[0].x(), 7), round(it_[0].y(), 7)) in pts_c_:
                                qc[i_q_] = (it_[0], it_[1], (it_[2] or "") + tag_c_) + tuple(it_[3:])
                cross_scene = cres["scene"]
                cn = cres["counts"]
                n_err4 = cn["dup"] + sum(1 for f_ in cres["findings"] if f_["kind"] == "WARN_ID_CLUSTER_GANDA")
                n_err2 = cn["in_bnd"] + sum(1 for f_ in cres["findings"] if f_["kind"] in (
                    "WARN_BOUNDARY_BERIRISAN_CLUSTER_LAIN", "WARN_TIANG_GANDA_LINTAS_CLUSTER", "BOUNDARY_MEMUAT_CLUSTER_LAIN"))
                arsip_u_ = cres.get("arsip_used") or []
                if arsip_u_ and not cres["used"]:
                    # 3.15.60: hanya cluster arsip yang dibandingkan: standar 4 saja (BOUNDARY/tiang tidak diarsipkan)
                    ok4, t4 = std.get(4, (None, ""))
                    if s4 is not None:
                        n_apd_ = sum(1 for a_ in arsip_u_ if a_[1] == "KMZ APD")     # 3.15.64
                        n_ard_ = sum(1 for a_ in arsip_u_ if a_[1] == _lintas.ARSIP_DESAIN_TANDA)    # 3.15.65
                        n_ars_ = len(arsip_u_) - n_apd_ - n_ard_
                        sumber_ = ("arsip HP, %d cluster" % len(arsip_u_)) if not (n_apd_ or n_ard_) else " + ".join(
                            x_ for x_ in ("arsip HP %d cluster" % n_ars_ if n_ars_ else "",
                                          "KMZ desain APD %d desain" % n_apd_ if n_apd_ else "",
                                          "arsip desain tim %d desain" % n_ard_ if n_ard_ else "") if x_)
                        n_apd_ = n_apd_ + n_ard_
                        if cn["dup"]:
                            s4.setdefault("dup_items", []).append(
                                "%d HP sama dengan cluster yang sudah dicek sebelumnya (%s)" % (cn["dup"], sumber_))
                        elif not n_apd_:
                            s4.setdefault("dup_scope", []).append("arsip HP %d cluster yang sudah dicek" % len(arsip_u_))
                        else:
                            s4.setdefault("dup_scope", []).append(sumber_)
                        t4 = std4_text(s4)
                    else:
                        t4 = (t4 + "; " if t4 else "") + "arsip HP: %d HP duplikat dengan %d cluster yang sudah dicek" % (
                            cn["dup"], len(arsip_u_))
                    std[4] = (False if n_err4 else ok4, t4)
                if cres["used"]:
                    ok4, t4 = std.get(4, (None, ""))
                    if s4 is not None:
                        if cn["dup"]:
                            s4.setdefault("dup_items", []).append(
                                "%d HP sama dengan cluster saudara (lintas cluster, dibandingkan dengan %d cluster%s)"
                                % (cn["dup"], len(cres["used"]), _sumber_arsip(arsip_u_)))
                        else:
                            s4.setdefault("dup_scope", []).append("lintas %d cluster saudara%s" % (
                                len(cres["used"]), _sumber_arsip(arsip_u_)))
                        if cn["id"]:
                            s4["idc"] = "%d ID cluster dipakai juga oleh cluster lain" % cn["id"]
                        t4 = std4_text(s4)
                    else:
                        t4 = (t4 + "; " if t4 else "") + "lintas cluster: %d HP duplikat dengan %d cluster saudara%s" % (
                            cn["dup"], len(cres["used"]), ", %d ID cluster dipakai cluster lain" % cn["id"] if cn["id"] else "")
                    std[4] = (False if n_err4 else ok4, t4)
                    ok2, t2 = std.get(2, (None, ""))
                    kk_ = Counter(f_["kind"] for f_ in cres["findings"])
                    n_ovl_bad_ = kk_["WARN_BOUNDARY_BERIRISAN_CLUSTER_LAIN"] + kk_["BOUNDARY_MEMUAT_CLUSTER_LAIN"]
                    # satu temuan tiang ganda per pasangan cluster; nilainya = jumlah tiang
                    n_pole_bad_ = int(sum((f_.get("val") or 0) for f_ in cres["findings"]
                                          if f_["kind"] == "WARN_TIANG_GANDA_LINTAS_CLUSTER"))
                    n_ovl_ok_ = max(0, cn["overlap"] - kk_["WARN_BOUNDARY_BERIRISAN_CLUSTER_LAIN"])
                    n_pole_ok_ = max(0, cn.get("pole_shared", 0) - n_pole_bad_)
                    s2["lintas"] = [
                        ("HP masuk BOUNDARY cluster lain", not cn["in_bnd"], "%d HP" % cn["in_bnd"]),
                        ("BOUNDARY tumpang tindih", not n_ovl_bad_, "%s%s" % (
                            ("%d pasang perlu diperbaiki" % n_ovl_bad_) if n_ovl_bad_ else "tidak ada yang bermasalah",
                            ("; %d irisan diterima (cluster 1 PIC/berdampingan)" % n_ovl_ok_) if n_ovl_ok_ else "")),
                        ("Tiang ganda dengan cluster lain", not n_pole_bad_, "%s%s" % (
                            ("%d tiang sama koordinat (BOQ ganda)" % n_pole_bad_) if n_pole_bad_ else "tidak ada",
                            ("; %d tiang bersama diterima" % n_pole_ok_) if n_pole_ok_ else ""))]
                    if pic_group:
                        s2["notes"] = ["Catatan: satu jaringan (1 PIC) dengan " + ", ".join(g_["label"] for g_ in pic_group)]
                    std[2] = (False if n_err2 else ok2,
                              seg_text([("Funnel/RFS",) + s2["funnel"]] + s2["lintas"], s2["notes"]))
                    feedback.pushInfo("Cross-cluster: %d neighbouring clusters compared; %d duplicate homepasses, %d homepasses "
                                      "inside another cluster boundary, %d overlapping boundaries"
                                      % (len(cres["used"]), cn["dup"], cn["in_bnd"], cn["overlap"]))
                    if cn["dup"] or cn["in_bnd"]:
                        getattr(feedback, "pushWarning", feedback.pushInfo)(
                            "ATTENTION: some houses are also recorded in / inside the boundary of a neighbouring cluster. See LINTAS CLUSTER in the report.")
                else:
                    feedback.pushInfo("Cross-cluster: no neighbouring cluster folders near this cluster")
                if salinan_:
                    # standar 4 (kecocokan HPDB-KMZ): koordinat HPDB salinan cluster lain = ERROR (dinilai setelah blok
                    # cluster saudara di atas, yang menyusun ulang teks standar 4)
                    ok4_s_, t4_s_ = std.get(4, (None, ""))
                    std[4] = (False, (t4_s_ + "; " if t4_s_ else "") + "; ".join(
                        "koordinat %d HP HPDB disalin dari HPDB cluster %s (label diganti)" % (c_["n"], c_["sib"])
                        for c_ in salinan_))
                    getattr(feedback, "pushWarning", feedback.pushInfo)(
                        "ATTENTION: the HPDB coordinates were copied from another cluster's HPDB (labels changed). "
                        "See HPDB_KOORDINAT_SALINAN_CLUSTER_LAIN in the report.")
            except Exception as e:
                rep.append("LINTAS CLUSTER")
                rep.append("  ! Cek lintas cluster gagal: %s" % str(e)[:200])
                feedback.reportError("Cross-cluster check failed (other checks still ran): %s" % e, fatalError=False)
        else:
            rep.append("LINTAS CLUSTER")
            rep.append("  Cek lintas cluster dimatikan (Advanced)")

        # poligon funnel di sekitar untuk ditampilkan di peta
        # GeoPackage: menerima poligon apa pun (KMZ/LIBKML menolak sebagian poligon Funnel yang rumit)
        fun_path = outp("FUNNEL_SEKITAR.gpkg")
        # 3.15.16: semua poligon Funnel existing city + new city (versi terbaru) dalam +-1 km ditampilkan, termasuk
        # RFS EXTENSION (garis putus oranye); hanya tampilan - perhitungan memakai `near` seperti sebelumnya
        show = list(near) if funnel_files else []
        if show:
            show, fun_path = self._write_funnel(show, fun_path, context, feedback, rep)

        # ===== 3.15.14: UJUNG JALUR DI BATAS FUNNEL CLUSTER SAUDARA (MATANI DUA Ling. 10, 1 Des 2026) =====
        # Kabel Ling. 10 keluar boundary-nya dan berhenti 1,2 m dari batas Funnel Ling. 9 (kelurahan sama, aktif): titik
        # sambung ke jaringan cluster tetangga, tiangnya tercatat di KMZ cluster itu (tiang bersama dicatat sekali). Bila data
        # cluster itu TIDAK ikut dijalankan, ujung ini tidak bisa dinilai -> WARNING 'pastikan', bukan reject. Bila data
        # tetangga ikut dijalankan (ada tiangnya <= 150 m dari ujung), keputusan 1 PIC di atas yang berlaku: ujung di tiang
        # saudara = INFO, tanpa tiang di sana = tetap reject.
        if mine and near and bool(qcp("ujung_di_funnel_saudara", True)):
            def _area_(nm_):
                s_ = re.sub(r"\b(LINGKUNGAN|LINGK|LING|RT|RW|DUSUN|BLOK|JORONG|BANJAR)\b\.?\s*\d*", " ", (nm_ or "").upper())
                return re.sub(r"[^A-Z]", "", s_)
            a_mine_ = _area_(mine[1])
            sibp15_ = [(x_, y_) for g_ in (pic_group or []) for (x_, y_, _n) in (g_.get("poles") or [])]
            for i_q, it_ in enumerate(qc):
                if it_[1] != "UJUNG_JALUR_TANPA_TIANG" or not a_mine_:
                    continue
                ex_, ey_ = it_[0].x(), it_[0].y()
                if any(_lintas.dist_m(ex_, ey_, px_, py_) <= 150 for px_, py_ in sibp15_):
                    continue                    # data tetangga ada di batch: keputusan 1 PIC yang berlaku
                best_ = None
                for f_ in near:
                    if (f_["name"] == mine[1] and not _beda_cluster(f_["name"], f_.get("id"), mine[1], mine[4])) \
                            or f_["grp"].upper().startswith("RFS") or INACTIVE_RX.search(f_["status"] or "") \
                            or _area_(f_["name"]) != a_mine_:
                        continue
                    d_ = dist_to_poly_m(ex_, ey_, f_["poly"])
                    if d_ <= snap_m and (best_ is None or d_ < best_[0]):
                        best_ = (d_, f_)
                if best_:
                    qc[i_q] = (it_[0], "WARN_UJUNG_JALUR_DI_FUNNEL_SAUDARA",
                               "%s -> ujung ini %.1f m dari batas Funnel cluster tetangga %s [%s] (kelurahan sama, <= snap "
                               "%.0f m): titik sambung ke jaringan cluster itu, bukan alasan reject. Pastikan di KMZ cluster "
                               "tersebut ada tiang tambat di titik ini dan jalurnya bersambung (jalankan Seranta bersama "
                               "cluster itu untuk memastikannya)." % (it_[2], best_[0], best_[1]["name"],
                                                                       best_[1]["status"] or "-", snap_m),
                               it_[3], round(best_[0], 1), snap_m)
                    rep.append("  Ujung jalur di batas Funnel tetangga %s (%.1f m): sambungan ke cluster itu - WARNING, "
                               "bukan reject" % (best_[1]["name"], best_[0]))

        # ===== 5. Analisis colo: FDT existing di Design Lite =====
        colo_path, colo_layers, colo_rows = outp("COLO.gpkg"), [], []
        rec, own_dl = None, []
        rep.append("")
        rep.append("COLO (FDT EXISTING DARI DESIGN LITE)")
        dl_files = []
        if funnel_dir and os.path.isdir(funnel_dir):
            dl_c = ref_files(funnel_dir, "designlite")
            for pth, tgl, nver in latest_per_kind(dl_c):
                dl_files.append(pth)
                umur = (_dt.date.today() - tgl).days
                rep.append("  File Design Lite dipakai     : %s (tanggal %s, %d hari lalu%s)" % (
                    os.path.basename(pth), tgl.strftime("%d-%m-%Y"), umur,
                    ", %d versi lama diabaikan" % (nver - 1) if nver > 1 else ""))
                if umur > 2:
                    w = "PERINGATAN: Design Lite %s sudah %d hari; minta versi terbaru." % (os.path.basename(pth), umur)
                    feedback.reportError(w, fatalError=False)
                    rep.append("  " + w)
        if not dl_files:
            rep.append("  Design Lite                  : tidak ada di folder Funnel (analisis colo dilewati)")
            # 3.15.61: tanpa cluster saudara, arsip HP, dan Design Lite, HP yang sama dengan cluster lain TIDAK bisa dinilai
            # (laptop baru / folder referensi kosong) -> standar 4 [--], bukan [OK]
            if banding_n_ is not None and banding_n_ == (0, 0):
                ok4_n_, t4_n_ = std.get(4, (None, ""))
                std[4] = (None if ok4_n_ is True else ok4_n_,
                          (t4_n_ + " | " if t4_n_ else "") + "Pembanding lintas cluster [--]: tidak ada data pembanding "
                          "(tidak ada folder cluster lain, arsip HP, maupun Design Lite di folder referensi), HP yang sama "
                          "dengan cluster lain belum bisa dinilai; pilih folder referensi bersama tim lalu jalankan ulang")
                rep.append("  ! Tidak ada data pembanding lintas cluster (arsip HP & Design Lite tidak ada): HP duplikat dengan "
                           "cluster lain belum dinilai. Pilih folder referensi bersama tim.")
        else:
            feedback.setProgressText("5/5 Colocation analysis on the existing network")
            import math
            xs = [h[0] for h in hp_xy_lok_]     # 3.15.64: lokasi survei bila koordinat HPDB salah lokasi
            ys = [h[1] for h in hp_xy_lok_]
            mdeg = colo_max / M_PER_DEG * 1.3 + 0.002
            dext = (min(xs) - mdeg, min(ys) - mdeg, max(xs) + mdeg, max(ys) + mdeg)
            allent = []
            for fp in dl_files:
                allent.extend(cached_read("designlite", fp, dext, read_design_lite, feedback))
            ent = [e for e in allent if e.get("kind", "fdt") == "fdt"]
            dl_points = [e for e in allent if e.get("kind") in ("hp", "pole")]

            def dxy(x1, y1, x2, y2):
                return da.measureLine(QgsPointXY(x1, y1), QgsPointXY(x2, y2))
            fdts = group_fdt(ent, dxy)
            # Handbook: tidak boleh colo ke cluster berstatus DROP -> cek status Funnel tiap desain
            fstat = {}
            for fp in funnel_files:
                for f in cached_read("funnel", fp, dext, read_funnel, feedback):
                    if not f["grp"].upper().startswith("RFS"):
                        fstat.setdefault(_base(f["name"]), f["status"] or "")
            for g in fdts:
                for e in g["designs"]:
                    e["fstatus"] = fstat.get(_base(design_cluster_name(e["design"])), "")
                    e["drop"] = bool(INACTIVE_RX.search(e["fstatus"]))
                g["used"] = sum(e["spl"] or 0 for e in g["designs"] if not e["drop"])
                parent = [e for e in g["designs"] if not e["colo"]]
                g["induk_drop"] = bool(parent) and all(e["drop"] for e in parent)
            cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
            n_hp = len(hp_xy)
            need = int(math.ceil(n_hp / hp_per_spl))
            prof = opt["prof"]
            n_fdt = int(math.ceil(n_hp / float(prof["fdt_cap"])))
            cl_id = cluster_id_of(hpdb, outdir, cluster_kmz)
            induk = _base(mine[1]) if mine else ""

            res_path = colo_berkas(funnel_dir)
            try:
                res_rows = read_reservations_folder(funnel_dir)
            except Exception as e:
                res_rows = []
                feedback.reportError("COLO_RENCANA.csv not readable: %s" % e, fatalError=False)
            reserved = {}
            for r in res_rows:
                if r[1] not in (cname, kode):
                    reserved.setdefault(r[2], []).append((r[1], _int(r[3]) or 0, r[0], r[5], _int(r[4]) or 0))

            # jaringan jalur cluster (dari ROADS) untuk jarak sepanjang kabel
            import heapq
            adj = {}
            for ka, kb, L in edges:
                adj.setdefault(ka, []).append((kb, L))
                adj.setdefault(kb, []).append((ka, L))
            hp_pole = [nearest_idx(p) for _r, p in data]          # (indeks tiang, jarak HP->tiang)

            def net_far(start):
                dist = {start: 0.0}
                pq = [(0.0, start)]
                while pq:
                    d0, u = heapq.heappop(pq)
                    if d0 > dist.get(u, 1e18):
                        continue
                    for v, L in adj.get(u, []):
                        nd = d0 + L
                        if nd < dist.get(v, 1e18):
                            dist[v] = nd
                            heapq.heappush(pq, (nd, v))
                far, miss = 0.0, 0
                for qi, dq in hp_pole:
                    dd = dist.get(("P", qi))
                    if dd is None:
                        miss += 1
                        continue
                    far = max(far, dd + dq)
                return far, miss
            basis = opt.get("colo_basis", 0)
            fdt_cap = prof["fdt_cap"]
            rows = []
            for g in fdts:
                qi_e, d_entry = nearest_idx(QgsPointXY(g["x"], g["y"]))
                pe = poles[qi_e]
                far, miss = net_far(("P", qi_e))
                g["d_entry"], g["d_cable"], g["net_miss"] = d_entry, d_entry + far, miss
                g["d_hp"] = g["d_entry"] if basis == 0 else g["d_cable"]
                g["p_hp"] = (pe.x(), pe.y(), names[qi_e] or "tiang")
                g["d_c"] = dxy(g["x"], g["y"], cx, cy)
                g["hp_used"] = sum((e["prem"] or 0) for e in g["designs"] if not e.get("drop"))
                g["hp_unknown"] = any(e["prem"] is None for e in g["designs"] if not e.get("drop"))
                # pesanan gugur jika desain cluster pemesan sudah masuk Design Lite (sudah terhitung di "pakai")
                res = [r for r in reserved.get(g["code"], [])
                       if not (r[3] and any(r[3] in e["design"] for e in g["designs"]))]
                g["res"] = sum(r[1] for r in res)
                g["hp_res"] = sum(r[4] for r in res)
                g["hp_total"] = g["hp_used"] + g["hp_res"] + n_hp
                g["res_by"] = ", ".join("%s (%d)" % (r[0], r[1]) for r in res)
                dn = [re.sub(r"[^A-Z0-9]", "", e["design"].upper()) for e in g["designs"]]
                g["own"] = bool(cl_id) and any(cl_id in e["design"] for e in g["designs"])
                if g["own"]:
                    # desain cluster ini sendiri sudah ada di Design Lite: jangan dihitung dua kali
                    ownd = [e for e in g["designs"] if cl_id in e["design"] and not e.get("drop")]
                    g["own_spl"] = sum(e["spl"] or 0 for e in ownd)
                    g["used"] = max(0, g["used"] - g["own_spl"])
                    g["hp_used"] = max(0, g["hp_used"] - sum(e["prem"] or 0 for e in ownd))
                    g["hp_total"] = g["hp_used"] + g["hp_res"] + n_hp
                g["spare"] = max(0, max_spl - g["used"] - g["res"])
                g["induk"] = bool(induk) and len(induk) >= 6 and any(induk in k for k in dn)
                if g["d_hp"] > colo_max:
                    g["status"] = "DI LUAR %d M" % colo_max
                elif g["induk_drop"]:
                    g["status"] = "INDUK DROP/REJECT di Funnel (cek sheet Macro)"
                elif g["used"] > max_spl:
                    # Design Lite kota tertentu mencatat TOTAL splitter FDT di setiap desain yang colo (bukan pemakaian
                    # desain itu), sehingga jumlahnya > kapasitas (review Minahasa 2026: 7+7, 12x5). Perkiraan terpakai
                    # = nilai terbesar satu desain; tetap CEK DATA, tidak dipakai sebagai rekomendasi otomatis.
                    act_ = [e for e in g["designs"] if not e.get("drop")]
                    est_ = max([e["spl"] or 0 for e in act_] or [0])
                    g["status"] = "CEK DATA (tercatat %d > %d splitter dari %d desain%s)" % (
                        g["used"], max_spl, len(act_),
                        "; bila tiap desain mencatat total FDT: terpakai +-%d, sisa +-%d" % (est_, max(0, max_spl - est_))
                        if len(act_) > 1 and est_ <= max_spl else "")
                elif g["hp_total"] > fdt_cap:
                    g["status"] = "KAPASITAS HP PENUH (%d+%d+%d=%d > %d HP)" % (
                        g["hp_used"], g["hp_res"], n_hp, g["hp_total"], fdt_cap)
                elif g["spare"] >= need:
                    g["status"] = "BISA COLO"
                elif g["spare"] > 0:
                    g["status"] = "KURANG (sisa %d, butuh %d)" % (g["spare"], need)
                else:
                    g["status"] = "PENUH"
                if g["own"] and g["d_hp"] <= colo_max:
                    g["status"] = ("SUDAH DICOLO CLUSTER INI (kapasitas cukup)" if g["status"] == "BISA COLO" else
                                   "SUDAH DICOLO CLUSTER INI tetapi %s (tanpa desain ini %d splitter terpakai + %d = %d > %d)"
                                   % (g["status"], g["used"], need, g["used"] + need, max_spl)
                                   if g["used"] + g["res"] + need > max_spl else
                                   "SUDAH DICOLO CLUSTER INI tetapi " + g["status"])
                if g.get("spread_m", 0) > 30:
                    g["status"] += "; ikon FDT tercatat di %d lokasi berbeda (sebaran %.0f m, Handbook kasus 14)" % (
                        len({(round(e["x"], 5), round(e["y"], 5)) for e in g["items"]}), g["spread_m"])
                rows.append(g)

            ok = [g for g in rows if g["status"].startswith("BISA COLO") or g["status"].startswith(
                "SUDAH DICOLO CLUSTER INI (kapasitas cukup)")]
            ok.sort(key=lambda g: (not g["own"], not g["induk"], g["d_hp"]))
            rows.sort(key=lambda g: (g not in ok, g["d_hp"]))
            rec = ok[0] if ok else None
            colo_rows = sorted(rows, key=lambda g: g["d_hp"])

            rep.append("  HP cluster ini               : %d -> butuh %d splitter 1x4 (%d HP/splitter)%s"
                       % (n_hp, need, hp_per_spl, ", ID cluster %s" % cl_id if cl_id else ""))
            rep.append("  FDT existing <= %.0f m        : %d (dari %d FDT di sekitar)"
                       % (colo_max, sum(1 for g in rows if g["d_hp"] <= colo_max), len(rows)))
            basis_txt = ("garis lurus FDT ke tiang cluster terdekat" if basis == 0 else
                         "estimasi kabel FDT ke HP terjauh: garis lurus ke titik masuk + sepanjang jalur cluster")
            rep.append("  Dasar jarak colo             : %s, batas %.0f m" % (basis_txt, colo_max))
            if rec:
                rep.append("  >> REKOMENDASI COLO          : %s, %.0f m ke titik masuk (%s), estimasi kabel ke HP terjauh %.0f m"
                           % (rec["code"], rec["d_entry"], rec["p_hp"][2], rec["d_cable"]))
                rep.append("     Splitter                  : terpakai %d + dipesan %d + cluster ini %d = %d dari %d"
                           % (rec["used"], rec["res"], need, rec["used"] + rec["res"] + need, max_spl))
                rep.append("     Total homepass di FDT     : existing %d%s + dipesan %d + cluster ini %d = %d dari %d HP%s"
                           % (rec["hp_used"], "?" if rec["hp_unknown"] else "", rec["hp_res"], n_hp, rec["hp_total"],
                              fdt_cap, ", FDT INDUK cluster ini" if rec["induk"] else ""))
                # 3.13.0: serat dari FDT masuk lewat tiang titik masuk -> bagian jalur yang tidak tersambung ke tiang itu
                # tidak teraliri (ITU-T G.984.1 ps. 1 & 3.6). Bagian yang tersambung lewat jalur cluster saudara dikecualikan.
                if route_int and integ_comp_of:
                    try:
                        qi_r_ = nearest_idx(QgsPointXY(rec["x"], rec["y"]))[0]
                        ce_ = integ_comp_of.get(qi_r_)
                        if ce_ is None:
                            qc.append((poles[qi_r_], "COLO_TITIK_MASUK_TIDAK_DI_JALUR",
                                       "Tiang titik masuk colo %s (terdekat ke FDT %s) tidak dilewati jalur cluster: kabel dari FDT "
                                       "tidak tersambung ke jaringan; tarik jalur ke tiang ini atau tentukan titik masuk lain"
                                       % (names[qi_r_] or "tiang", rec["code"]), None, None, None))
                        else:
                            un_ = {}
                            for _r, p_ in data:
                                qh_, _d = nearest_idx(p_)
                                ch_ = integ_comp_of.get(qh_)
                                if ch_ is not None and ch_ != ce_ and ch_ not in integ_sib_ok and ce_ not in integ_sib_ok:
                                    un_[ch_] = un_.get(ch_, 0) + 1
                            for ch_, nh_ in sorted(un_.items()):
                                qc.append((poles[qi_r_], "COLO_HP_TIDAK_TERJANGKAU_JALUR",
                                           "%d HP dilayani bagian jalur #%d yang tidak tersambung ke tiang titik masuk colo %s "
                                           "(FDT %s): serat tidak sampai ke HP itu; sambungkan jalurnya atau rencanakan FDT/"
                                           "feeder lain" % (nh_, ch_, names[qi_r_] or "tiang", rec["code"]), None, nh_, 0))
                    except Exception as e_cr:
                        _log.note(e_cr)
            else:
                rep.append("  >> TIDAK ADA FDT existing <= %.0f m dengan sisa >= %d splitter -> rencanakan FDT baru"
                           % (colo_max, need))
            own_bad = [g for g in rows if g["own"] and g not in ok]
            for o in own_bad:
                rep.append("  !! Cluster ini sudah tercatat di Design Lite memakai %s: %s" % (o["code"], o["status"]))
            if n_fdt > 1:
                rep.append("  ! HP %d > kapasitas 1 FDT (%d HP, profil %s): butuh minimal %d FDT; penuhi satu FDT dulu (Handbook)"
                           % (n_hp, prof["fdt_cap"], prof["key"], n_fdt))
            rep.append("  Catatan: titik masuk = tiang cluster terdekat dari FDT. Panjang kabel final tetap dicek di desain otomatis.")
            # jalur feeder/existing terdekat (Handbook: FDT harus menjemput feeder)
            fd_files = ref_files(funnel_dir, "feeder")
            best_f = None
            for fp, _tg, _nv in latest_per_kind(fd_files):
                fext = (cx - 0.03, cy - 0.03, cx + 0.03, cy + 0.03)
                for ln in cached_read("feeder", fp, fext, read_feeder, feedback):
                    for i in range(len(ln["coords"]) - 1):
                        d = seg_dist_m(cx, cy, ln["coords"][i], ln["coords"][i + 1])
                        if best_f is None or d < best_f[0]:
                            best_f = (d, ln["folder"], os.path.basename(fp))
            if fd_files:
                rep.append("  Feeder/jalur existing terdekat: %s" % (
                    "%.0f m dari pusat cluster (%s, %s)" % best_f if best_f else "tidak ada dalam radius 3 km"))
            # double tagging terhadap Design Lite (HP & tiang yang sudah dipakai cluster lain)
            dup_hp = dup_pole = 0
            dl_hp_rev = float(qcp("dl_dup_hp_review_m", 5.0))
            dl_pole_rev = float(qcp("dl_dup_pole_review_m", 10.0))
            for e in dl_points:
                ex_ = QgsPointXY(e["x"], e["y"])
                if e["kind"] == "hp":
                    for r_, p_ in data:
                        if abs(p_.x() - e["x"]) < 6e-5 and abs(p_.y() - e["y"]) < 6e-5:
                            dd = da.measureLine(p_, ex_)
                            if dd <= 2.0:
                                dup_hp += 1
                                qc.append((p_, "HP_SUDAH_ADA_DI_DESIGN_LITE", "%s sudah tercatat di Design Lite (double tagging, %.1f m)"
                                           % (r_[iid] if iid is not None else "HP", dd), None, round(dd, 1), 2.0))
                                break
                            if dd <= dl_hp_rev:
                                qc.append((p_, "INFO_HP_MUNGKIN_DI_DESIGN_LITE", "%s %.1f m dari HP Design Lite: cek apakah rumah yang sama"
                                           % (r_[iid] if iid is not None else "HP", dd), None, round(dd, 1), dl_hp_rev))
                                break
                elif e["kind"] == "pole":
                    for pi, pp in enumerate(poles):
                        if kinds[pi] != "new" or abs(pp.x() - e["x"]) > 1e-4 or abs(pp.y() - e["y"]) > 1e-4:
                            continue
                        dd = da.measureLine(pp, ex_)
                        if dd <= 1.5:
                            dup_pole += 1
                            qc.append((pp, "TIANG_BARU_SUDAH_ADA", "%s sudah ada di Design Lite (%s, %.1f m): jadikan existing"
                                       % (names[pi], e.get("folder", ""), dd), None, round(dd, 1), 1.5))
                            break
                        if dd <= dl_pole_rev:
                            qc.append((pp, "INFO_TIANG_BARU_DEKAT_EXISTING", "%s %.1f m dari tiang Design Lite (%s): cek apakah tiang yang sama"
                                       % (names[pi], dd, e.get("folder", "")), None, round(dd, 1), dl_pole_rev))
                            break
            if dl_points or dup_hp or dup_pole:
                rep.append("  Double tagging vs Design Lite: HP %d, tiang baru yg sudah ada %d" % (dup_hp, dup_pole))
            std_dt = (dup_hp, dup_pole)
            rep.append("")
            rep.append("  %-17s %7s %8s %6s %5s %5s %14s  %s" % (
                "FDT", "masuk", "kabel est", "pakai", "pesan", "sisa", "HP total/kap", "status"))
            for g in rows[:12]:
                rep.append("  %-17s %6.0fm %8.0fm %3d/%-2d %5d %5d %9d/%-4d  %s%s%s" % (
                    g["code"][:17], g["d_entry"], g["d_cable"], g["used"], max_spl, g["res"], g["spare"],
                    g["hp_total"], fdt_cap, g["status"],
                    " [INDUK]" if g["induk"] else "", " [KODE DOBEL DI LOKASI LAIN]" if g["dup_loc"] else ""))
                for e in g["designs"]:
                    rep.append("      - %2s splitter, %4s HP : %s%s%s" % (
                        e["spl"] if e["spl"] is not None else "?", e["prem"] if e["prem"] is not None else "?",
                        e["design"][:70], " (COLO)" if e["colo"] else "",
                        " [Funnel %s: tidak dihitung, cek sheet Macro]" % e["fstatus"] if e.get("drop") else ""))
                if g["res_by"]:
                    rep.append("      - dipesan rencana        : %s" % g["res_by"])

            # 3.15.8: kemungkinan cluster ganda / survei ulang. Desain di FDT sekitar yang nama clusternya sama/mirip dengan
            # cluster ini tetapi ID-nya lain (review Jambi 20-11-2026: 21100232493 'Perumahan Kampoeng Sejati Eka Jaya' vs
            # desain 21100223893 'Perumahan Kampung Sejati' 53 HP di JMB1-EYA01-H03, 80 m; keduanya terdaftar dengan nama
            # sama di OLT CLUSTER). Tanpa peringatan ini colo menjumlahkan 53+53 HP rumah yang sama.
            twins_ = []
            try:
                own_names_ = ([str(mine[1])] if mine else []) + ([str(olt_reg[0])] if olt_reg else [])
                twins_ = _cluster_kembar(own_names_, cl_id, [(g, e) for g in rows if g["d_entry"] <= 1.5 * colo_max
                                                              for e in g["designs"]],
                                         folder_names=[cluster_label(outdir, hpdb)])
                for g, e, oid_, onm_ in twins_:
                    same_olt_ = [k for k, v in (att or {}).get("olt", {}).items()
                                 if olt_reg and k != cl_id and _nama_cluster_sama(str(v[0]), [str(olt_reg[0])])]
                    txt_ = ("Kemungkinan cluster ganda/survei ulang: ID %s '%s' (%s splitter, %s HP) sudah didesain di FDT %s, "
                            "%.0f m dari cluster ini, dengan nama cluster sama/mirip%s. Konfirmasi apakah ID %s menggantikan "
                            "ID %s; bila ya, HP di FDT ini terhitung dua kali di rekomendasi colo"
                            % (oid_, onm_, e["spl"] if e["spl"] is not None else "?",
                               e["prem"] if e["prem"] is not None else "?", g["code"], g["d_entry"],
                               ("; OLT CLUSTER juga mendaftarkan ID %s dengan nama yang sama" % ", ".join(sorted(same_olt_)))
                               if oid_ in same_olt_ else "", cl_id or "cluster ini", oid_))
                    qc.append((QgsPointXY(g["x"], g["y"]), "WARN_CLUSTER_GANDA_DESAIN", txt_))
                    rep.append("  !! KEMUNGKINAN CLUSTER GANDA / SURVEI ULANG: ID %s '%s' sudah didesain di %s (%s HP, %.0f m)%s"
                               % (oid_, onm_, g["code"], e["prem"] if e["prem"] is not None else "?", g["d_entry"],
                                  "; ID ini juga terdaftar di OLT CLUSTER dengan nama sama" if oid_ in same_olt_ else ""))
                    if rec is g:
                        rep.append("     -> rekomendasi colo %s menghitung HP desain itu (%s) + cluster ini (%d): bila cluster "
                                   "ini pengganti, HP yang sama terhitung dua kali" % (g["code"], e["prem"], n_hp))
            except Exception as e_tw:
                _log.note(e_tw)
            # 3.15.8: jalur cluster ini dibandingkan dengan KABEL Design Lite. Desain bernama sama yang kabelnya menumpuk
            # >= 50% jalur = area sudah didesain (ERROR, alasan reject). Desain lain yang menumpuk hanya info (jalur
            # bersama di jalan yang sama boleh). Review Jambi 20-11-2026: 75% jalur 21100232493 <= 5 m dari kabel
            # 21100223893, padahal Design Lite tidak memuat HP desain itu sehingga cek double tagging HP = 0.
            dl_overlap_ = None
            try:
                cab_ = []
                for fp in dl_files:
                    cab_.extend(cached_read("dlcable", fp, dext, read_dl_cables, feedback))
                if cab_ and seg_list:
                    tot_ov_, hit_ = route_overlap([(a_.x(), a_.y(), b_.x(), b_.y()) for _ka, _kb, _L, a_, b_ in seg_list],
                                                  cab_)
                    tw_ids_ = {t_[2]: t_ for t_ in twins_}
                    rep.append("  Jalur cluster vs kabel Design Lite: %.0f m jalur; berimpit <= 5 m: %s" % (
                        tot_ov_, "; ".join("%s %.0f m (%.0f%%)" % (d_[:60], h_, 100 * h_ / tot_ov_)
                                           for d_, h_ in sorted(hit_.items(), key=lambda kv: -kv[1])[:3]) or "tidak ada"))
                    for d_, h_ in sorted(hit_.items(), key=lambda kv: -kv[1]):
                        m_ = re.search(r"(?<!\d)(\d{9,12})(?!\d)", d_)
                        oid_ = m_.group(1) if m_ else ""
                        if not tot_ov_ or h_ < 0.5 * tot_ov_ or (cl_id and oid_ == str(cl_id)):
                            continue
                        pct_ = 100 * h_ / tot_ov_
                        if oid_ in tw_ids_ and not cl_id:
                            # ID cluster ini tidak diketahui (mis. KMZ saja): desain itu bisa desain cluster ini sendiri
                            rep.append("  ! %.0f%% jalur berimpit dengan kabel ID %s yang bernama sama; ID cluster ini tidak "
                                       "diketahui - pastikan itu bukan desain cluster ini sendiri" % (pct_, oid_))
                        elif oid_ in tw_ids_:
                            g_, e_, _o, onm_ = tw_ids_[oid_]
                            dl_overlap_ = (oid_, pct_)
                            qc[:] = [q_ for q_ in qc if not (q_[1] == "WARN_CLUSTER_GANDA_DESAIN" and "ID %s " % oid_ in q_[2])]
                            qc.append((QgsPointXY(g_["x"], g_["y"]), "CLUSTER_GANDA_DESAIN",
                                       "Area sudah didesain: ID %s '%s' di FDT %s, nama cluster sama dan %.0f m (%.0f%%) jalur "
                                       "cluster ini berimpit <= 5 m dengan kabel desain itu. Konfirmasi apakah ID %s menggantikan "
                                       "ID %s; bila ya, batalkan desain lama dulu" % (
                                           oid_, onm_, g_["code"], h_, pct_, cl_id or "cluster ini", oid_), None,
                                       round(pct_, 1), 50.0))
                            rep.append("  !! AREA SUDAH DIDESAIN: %.0f%% jalur berimpit dengan kabel ID %s (nama sama) -> alasan "
                                       "reject sampai dikonfirmasi" % (pct_, oid_))
                        else:
                            qc.append((data[0][1], "INFO_JALUR_BERIMPIT_DESIGN_LITE",
                                       "%.0f m (%.0f%%) jalur berimpit <= 5 m dengan kabel Design Lite %s: pastikan bukan area "
                                       "yang sama (jalur bersama di jalan yang sama boleh)" % (h_, pct_, d_[:80])))
            except Exception as e_ov:
                _log.note(e_ov)
            # 3.15.60 (kasus TEGAL PECABEAN RW 06 vs GROBOG WETAN RW 07): desain lama di Design Lite (ID lain) yang kabelnya
            # <= 15 m dari >= 3 HP cluster ini, tetapi HP-nya tidak ikut dibandingkan (bukan folder saudara, tidak di arsip HP).
            # Design Lite tidak memuat titik HP desain, jadi HP duplikat dengan desain itu belum bisa dinilai: standar 4 tidak
            # boleh tertulis [OK]. Bukan temuan / alasan reject: daftar ID untuk dibandingkan (strand lama diunduh pengguna).
            try:
                if endo_info_:
                    rep.append("  DESAIN LAMA LEWAT LINK ENDORSMENT: %d dari %d ID dibandingkan" % (
                        sum(1 for v_ in endo_info_.values() if v_["ok"]), len(endo_info_)))
                    for k_, v_ in sorted(endo_info_.items()):
                        rep.append("   - ID %s: %s%s%s" % (k_, "" if v_["ok"] else "BELUM dibandingkan, ", v_["teks"],
                                                           ("; " + v_["link"]) if v_["link"] else ""))
                if banding_ids_ is not None and cab_:
                    lama_ = _lintas.desain_lama(hp_xy_lok_, cab_, banding_ids_ | ({str(cl_id)} if cl_id else set()))
                    # desain bernama sama dengan cluster pembanding = HP-nya sudah dibandingkan (saudara tanpa ID); bila ID
                    # cluster ini tidak diketahui (mis. KMZ 1 PIC), desain bernama sama = desain cluster ini sendiri
                    nama_l_ = list(banding_nama_)
                    if not cl_id:
                        nama_l_.append(re.sub(r"(?<!\d)\d{9,12}(?!\d)", " ", cluster_label(outdir, hpdb or "")))
                    lama_ = {k_: v_ for k_, v_ in lama_.items() if not any(_lintas.nama_sama(
                        re.sub(r"_?\d{2}-\d{2}-\d{4}\s*$", "", re.sub(r"^\d{9,12}_?(APD[^_]*_)?", "", v_["design"])), n_)
                        for n_ in nama_l_)}
                    # 3.15.64 (TOMOHON LANSOT LKG 06 vs TUMATANGTANG, 21 Des 2026): KMZ desain TANPA ID di subfolder APD/DESAIN yang
                    # terbukti desain ID itu (lintas_cluster.apd_milik_desain) = rumahnya sudah ikut dibandingkan
                    try:
                        dipakai_ = {a_[0] for a_ in (cres.get("arsip_used") or []) if a_[1] == "KMZ APD"}
                        tanpa_id_ = [s_ for s_ in apd_sib_ if not s_.get("ids_arsip") and s_["label"] in dipakai_]
                        for did_k_ in (sorted(lama_) if tanpa_id_ else []):
                            cab_k_ = []
                            for c_ in cab_:
                                m_k_ = _lintas.ID_RX.search(c_.get("design") or "")
                                if m_k_ and m_k_.group(1) == did_k_:
                                    cab_k_.append(c_)
                            dekat_k_ = [(hp_xy_lok_[i_][0], hp_xy_lok_[i_][1]) for i_ in lama_[did_k_].get("idx") or []]
                            for s_ in tanpa_id_:
                                ok_k_, frak_k_ = _lintas.apd_milik_desain([(q_["x"], q_["y"]) for q_ in s_["hp"]], cab_k_,
                                                                          dekat_k_)
                                if ok_k_:
                                    rep.append("  Desain lama ID %s dibandingkan lewat KMZ desain '%s' (nama tanpa ID: %.0f%% HP KMZ "
                                               "<= %.0f m dari kabel ID itu dan HP cluster ini yang dekat kabelnya tertutup KMZ)"
                                               % (did_k_, s_["apd"], 100.0 * frak_k_, _lintas.APD_MILIK_M))
                                    lama_.pop(did_k_)
                                    break
                    except Exception as e_km:
                        _log.note(e_km)
                    if lama_:
                        from . import salesforce as _sf
                        par_l_ = os.path.dirname(os.path.abspath(outdir).rstrip("\\/"))
                        link_ = _sf.link_strand([(funnel_dir, 2), (outdir, 1)] + ([(par_l_, 1)] if par_l_ else []))
                        fdt_of_ = {}
                        for g_ in fdts:
                            for e_ in g_["designs"]:
                                m_ = _lintas.ID_RX.search(e_.get("design") or "")
                                if m_:
                                    fdt_of_.setdefault(m_.group(1), g_["code"])
                        urut_ = sorted(lama_.items(), key=lambda kv: (-kv[1]["n_hp"], kv[0]))
                        semua_ganda_ = all(any(q_[1] == "CLUSTER_GANDA_DESAIN" and "ID %s " % d_ in q_[2] for q_ in qc)
                                           for d_ in lama_)
                        rep.append("  HP DESAIN LAMA BELUM DIBANDINGKAN: %d desain lama (Design Lite, ID lain) kabelnya <= %.0f m "
                                   "dari >= %d HP cluster ini, tetapi HP-nya tidak ada untuk dibandingkan (Design Lite tidak memuat "
                                   "titik HP desain; bukan folder saudara, tidak ada di arsip HP). Rumah yang sama belum bisa "
                                   "dinilai - %s%s:" % (
                                       len(lama_), _lintas.DESAIN_LAMA_M, _lintas.DESAIN_LAMA_MIN,
                                       "sudah alasan reject 'area sudah didesain'" if semua_ganda_ else
                                       "alasan REJECT sampai strand desain itu dibandingkan",
                                       "" if cl_id else "; ID cluster ini tidak diketahui, pastikan bukan desain cluster ini sendiri"))
                        dekat_n_, ganda_n_ = 0, 0
                        for did_, v_ in urut_:
                            tg_ = re.search(r"(\d{2}-\d{2}-\d{4})\s*$", v_["design"])
                            nm_ = re.sub(r"^\d{9,12}_?(APD[^_]*_)?", "", v_["design"])
                            nm_ = re.sub(r"_?\d{2}-\d{2}-\d{4}\s*$", "", nm_).strip(" _")
                            lk_ = link_.get(did_)
                            # 3.15.62: satu temuan REJECT per desain lama (titik = HP terdekat ke kabelnya); desain yang sudah
                            # menjadi alasan reject 'area sudah didesain' (CLUSTER_GANDA_DESAIN, ID sama) tidak dicatat dua kali
                            ganda_ = any(q_[1] == "CLUSTER_GANDA_DESAIN" and "ID %s " % did_ in q_[2] for q_ in qc)
                            try:
                                if ganda_:
                                    ganda_n_ += 1
                                    continue
                                im_ = v_.get("i_min")
                                im_ = im_ if im_ is not None and 0 <= im_ < len(hp_xy_lok_) else 0
                                rows_l_ = [hid_row.get(hp_xy_lok_[k_][2]) for k_ in (v_.get("idx") or ())
                                           if 0 <= k_ < len(hp_xy_lok_) and hid_row.get(hp_xy_lok_[k_][2])]
                                qc.append((QgsPointXY(hp_xy_lok_[im_][0], hp_xy_lok_[im_][1]), "HP_DEKAT_DESAIN_LAMA",
                                           "Desain lama ID %s '%s'%s%s: kabelnya <= %.0f m dari %d HP cluster ini (baris %s HPDB, "
                                           "terdekat %.0f m), tetapi rumah desain itu belum dibandingkan (Design Lite tidak memuat "
                                           "titik HP%s). Rumah bisa tercatat dua kali. Unduh strand ID %s (HPDB + KMZ), taruh di "
                                           "samping folder cluster ini, lalu jalankan ulang; bila tidak ada rumah dobel, temuan ini "
                                           "hilang" % (
                                               did_, nm_[:60], (", desain %s" % tg_.group(1)) if tg_ else "",
                                               (", FDT %s" % fdt_of_[did_]) if did_ in fdt_of_ else "",
                                               _lintas.DESAIN_LAMA_M, v_["n_hp"],
                                               _tambah.rows_compact(rows_l_) if rows_l_ else "-", v_["d_min"],
                                               ("; " + endo_info_[did_]["teks"]) if did_ in endo_info_ else "", did_),
                                           None, v_["n_hp"], None))
                                dekat_n_ += 1
                            except Exception as e_q:
                                _log.note(e_q)
                            finally:
                                rep.append("   - ID %s '%s'%s%s: %d HP cluster ini <= %.0f m dari kabelnya (terdekat %.0f m); %s" % (
                                did_, nm_[:60], (", desain %s" % tg_.group(1)) if tg_ else "",
                                (", FDT %s" % fdt_of_[did_]) if did_ in fdt_of_ else "", v_["n_hp"], _lintas.DESAIN_LAMA_M,
                                v_["d_min"], ("strand lama: %s (dari %s)" % lk_) if lk_ else
                                "link strand belum ada: cari ID %s di Salesforce (isian Link Strand / Site File)" % did_))
                        rep.append("     -> unduh strand desain itu (HPDB + KMZ), taruh foldernya di samping folder cluster ini "
                                   "atau di folder pembanding (Extra folder of neighbouring clusters), lalu jalankan ulang: "
                                   "HP duplikat dihitung pasti per ID")
                        ids_t_ = ", ".join(d_ for d_, _v in urut_[:4]) + (" +%d lagi" % (len(urut_) - 4) if len(urut_) > 4 else "")
                        ok4_l_, t4_l_ = std.get(4, (None, ""))
                        t4_l_ = (t4_l_ or "").replace("HP duplikat [OK]: ", "HP duplikat [--]: sebatas data yang dibandingkan, ", 1)
                        if dekat_n_:
                            std[4] = (False,
                                      "%s | Desain lama belum dibandingkan [CEK]: %d desain (ID %s) kabelnya <= %.0f m dari >= %d "
                                      "HP cluster ini, HP-nya belum ada = REJECT; unduh strand-nya lalu jalankan ulang" % (
                                          t4_l_, len(lama_), ids_t_, _lintas.DESAIN_LAMA_M, _lintas.DESAIN_LAMA_MIN))
                        else:
                            # semua desain lama itu sudah alasan reject 'area sudah didesain' (standar 6): tanda 3.15.61
                            std[4] = (None if ok4_l_ is True else ok4_l_,
                                      "%s | Desain lama belum dibandingkan [--]: %d desain (ID %s) kabelnya <= %.0f m dari >= %d "
                                      "HP cluster ini, HP-nya belum ada; unduh strand-nya lalu jalankan ulang" % (
                                          t4_l_, len(lama_), ids_t_, _lintas.DESAIN_LAMA_M, _lintas.DESAIN_LAMA_MIN))
            except Exception as e_dl:
                _log.note(e_dl)

            # konflik: rekomendasi kita juga dipesan cluster lain
            for g in rows:
                if g["res"] and g["d_hp"] <= colo_max and g["used"] + g["res"] + need > max_spl >= g["used"] + need:
                    qc.append((QgsPointXY(g["x"], g["y"]), "COLO_KONFLIK",
                               "%s cukup untuk cluster ini, tapi sudah dipesan %s" % (g["code"], g["res_by"])))
                    rep.append("  ! KONFLIK: %s cukup jika tidak dipesan %s" % (g["code"], g["res_by"]))

            own_dl = [g for g in rows if g["own"]]
            if colo_log and (rec or any(r[1] in (cname, kode) for r in res_rows)):
                try:
                    # 3.15.61: hanya berkas laptop ini yang ditulis; rencana cluster ini di berkas laptop lain / berkas lama
                    # diganti oleh baris bertanggal hari ini (baris tanpa FDT = rencana dibatalkan)
                    hari_ = _dt.date.today().strftime("%d-%m-%Y")
                    keep = [r for r in read_reservations(res_path) if r[1] not in (cname, kode)]
                    for k_ in sorted({r[1] for r in res_rows if r[1] in (cname, kode)} - ({kode} if rec else set())):
                        keep.append([hari_, k_, "", "0", "0", cl_id])
                    if rec:
                        keep.append([hari_, kode, rec["code"], str(need), str(n_hp), cl_id])
                    write_reservations(res_path, keep)
                    rep.append("  Rencana dicatat di           : %s" % res_path)
                except Exception as e:
                    feedback.reportError("COLO_RENCANA.csv cannot be written: %s" % e, fatalError=False)

            # layer peta: FDT sekitar + garis colo
            try:
                fl = QgsVectorLayer(
                    "Point?crs=EPSG:4326&field=fdt:string(40)&field=status:string(60)&field=jarak_m:double(10,1)"
                    "&field=pakai:integer&field=pesan:integer&field=sisa:integer&field=label:string(80)"
                    "&field=desain:string(254)&field=masuk_m:double(10,1)&field=kabel_m:double(10,1)"
                    "&field=hp_total:integer&field=hp_kap:integer", "FDT_SEKITAR", "memory")
                ff = []
                for g in rows:
                    ft = QgsFeature(fl.fields())
                    ft.setAttributes([g["code"], g["status"][:60], round(g["d_hp"], 1), g["used"], g["res"], g["spare"],
                                      "%s | sisa %d/%d | HP %d/%d | %.0f m" % (g["code"], g["spare"], max_spl,
                                                                         g["hp_total"], fdt_cap, g["d_hp"]),
                                      " ; ".join(e["design"] for e in g["designs"])[:254],
                                      round(g["d_entry"], 1), round(g["d_cable"], 1), g["hp_total"], fdt_cap])
                    ft.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(g["x"], g["y"])))
                    ff.append(ft)
                fl.dataProvider().addFeatures(ff)
                gl = QgsVectorLayer("LineString?crs=EPSG:4326&field=fdt:string(40)&field=jarak_m:double(10,1)",
                                    "GARIS_COLO", "memory")
                if rec:
                    ft = QgsFeature(gl.fields())
                    ft.setAttributes([rec["code"], round(rec["d_hp"], 1)])
                    ft.setGeometry(QgsGeometry.fromPolylineXY(
                        [QgsPointXY(rec["x"], rec["y"]), QgsPointXY(rec["p_hp"][0], rec["p_hp"][1])]))
                    gl.dataProvider().addFeatures([ft])
                if os.path.exists(colo_path):
                    os.remove(colo_path)
                for i, lyr in enumerate((fl, gl)):
                    opts = QgsVectorFileWriter.SaveVectorOptions()
                    opts.driverName = "GPKG"
                    opts.layerName = lyr.name()
                    opts.fileEncoding = "UTF-8"
                    if i:
                        opts.actionOnExistingFile = OVERWRITE_LAYER
                    err = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, colo_path, context.transformContext(), opts)
                    if err[0] != WRITER_OK:
                        raise QgsProcessingException(err[1])
                    colo_layers.append(("%s|layername=%s" % (colo_path, lyr.name()), lyr.name()))
            except Exception as e:
                feedback.reportError("COLO layer cannot be written (the colocation report is still there): %s" % str(e)[:300],
                                     fatalError=False)
                colo_layers = []

        # ===== Standar no. 6 (status desain) dan no. 7 (colo) =====
        sd = []
        if own_dl:
            sd.append("sudah tercatat di Design Lite (%s)" % ", ".join(g["code"] for g in own_dl))
        if mine:
            sd.append("%s '%s' status %s" % (mine[0], mine[1], mine_status or "-"))
        if olt_reg:
            sd.append("terdaftar %s" % olt_reg[1])
        # 3.15.58: file Funnel ada dan mencakup lokasi, tetapi cluster ini tidak punya Funnel -> bukan 'data tidak tersedia'
        luar_f_ = locals().get("luar_funnel_") or []
        if luar_f_ and not mine:
            sd.append("TIDAK ADA Boundary Funnel untuk cluster ini (%d HP di luar semua Funnel)" % len(luar_f_))
        twins_ = locals().get("twins_") or []
        if twins_:
            sd.append("KEMUNGKINAN CLUSTER GANDA/SURVEI ULANG: %s" % "; ".join(
                "ID %s '%s' sudah didesain di %s" % (t_[2], t_[3], t_[0]["code"]) for t_ in twins_[:2]))
        dl_ov_ = locals().get("dl_overlap_")
        if dl_ov_:
            sd.append("AREA SUDAH DIDESAIN: %.0f%% jalur berimpit dengan kabel ID %s" % (dl_ov_[1], dl_ov_[0]))
        std[6] = (False if (own_dl or twins_ or (luar_f_ and not mine)) else (None if not sd else True),
                  "; ".join(sd) if sd else "tidak dicek: data referensi (Funnel, Design Lite, FINDIM) tidak tersedia")
        if rec:
            std[7] = (True, "%s: %.0f m ke tiang cluster terdekat (kabel ke HP terjauh +-%.0f m); sisa %d splitter; "
                      "HP di FDT %d+%d+%d=%d dari %d" % (rec["code"], rec["d_entry"], rec["d_cable"], rec["spare"],
                                                       rec["hp_used"], rec["hp_res"], n_hp, rec["hp_total"], opt["prof"]["fdt_cap"]))
            tw_rec_ = [t_ for t_ in twins_ if t_[0] is rec]
            if tw_rec_:
                std[7] = (False, std[7][1] + "; PERHATIAN: HP existing termasuk desain ID %s bernama sama (kemungkinan cluster "
                          "ganda/survei ulang) - bila cluster ini pengganti, HP terhitung dua kali" % tw_rec_[0][2])
            if findim_ids and not any(rec["code"].startswith(fi) for fi in findim_ids):
                rep.append("  info: FDT colo %s berada di kelurahan lain (FINDIM cluster: %s)"
                           % (rec["code"], ", ".join(sorted(findim_ids))))
        elif dl_files:
            std[7] = (False, "belum bisa colo: tidak ada satu FDT existing <= %.0f m (%s) yang sisa splitter dan kapasitas HP-nya "
                             "cukup. Pilihan: FDT baru, atau bagi ke beberapa FDT (menu 2. Alokasi FDT & FAT)%s"
                      % (colo_max, "ke tiang cluster terdekat" if opt.get("colo_basis", 0) == 0 else "estimasi kabel",
                         ("; terdekat: " + "; ".join("%s %.0f m (%s)" % (g["code"], g["d_hp"], g["status"])
                                                    for g in colo_rows[:3])) if colo_rows else
                         "; tidak ada FDT existing di sekitar"))
        else:
            std[7] = (None, "tidak dicek: file Design Lite tidak ada di folder data referensi")
        if locals().get("own_bad"):
            std[7] = (False, "desain cluster ini sudah tercatat colo ke %s di Design Lite, tetapi %s%s" % (
                own_bad[0]["code"], own_bad[0]["status"].replace("SUDAH DICOLO CLUSTER INI tetapi ", ""),
                ("; alternatif: " + std[7][1]) if std[7][0] else ""))
        if len(data) > opt["prof"]["fdt_cap"]:
            import math as _m
            n_hp_all = len(data)
            std[7] = (False if std[7][0] is not None else None,
                      "CLUSTER %d HP > kapasitas 1 FDT (%d HP): perlu minimal %d FDT / pecah cluster. %s" % (
                          n_hp_all, opt["prof"]["fdt_cap"], _m.ceil(n_hp_all / float(opt["prof"]["fdt_cap"])), std[7][1]))
        if "std_dt" in locals() and (std_dt[0] or std_dt[1]):
            ok2, t2 = std.get(2, (None, ""))
            std[2] = (False, seg_text([("Funnel/RFS",) + s2["funnel"]] + s2["lintas"] + [
                ("Sudah terdaftar di desain lain (Design Lite)", False, "%d HP, %d tiang" % std_dt)], s2["notes"]))
        # ===== 3.9.5: TSSR (Site Profile Survey Report) vs HPDB: ID cluster, jumlah HP, kelurahan =====
        tssr_hp_ = None
        if not kmz_only:
            try:
                ts_files = _tssr.find_tssr(outdir)
                if ts_files:
                    ci_kel = _col("SUBDISTRICT") if _col("SUBDISTRICT") is not None else _col("KELURAHAN")
                    kc_ = Counter(r_[ci_kel].strip() for r_, _p in data
                                  if ci_kel is not None and ci_kel < len(r_) and r_[ci_kel].strip() not in ("", "-"))
                    kel_ = kc_.most_common(1)[0][0] if kc_ else ""
                    rep.append("")
                    rep.append("TSSR (SITE PROFILE SURVEY REPORT) vs HPDB")
                    for tp_ in ts_files[:3]:
                        t_ = _tssr.parse(tp_)
                        if not t_["readable"]:
                            rep.append("  %s: tidak terbaca (bukan .docx yang sah) - cek manual" % t_["file"])
                            continue
                        rep.append("  %s: nama '%s', %s HP, ID %s" % (
                            t_["file"], t_["name"] or "-", t_["hp"] if t_["hp"] is not None else "-",
                            ", ".join(t_["ids_name"] or t_["ids_text"]) or "-"))
                        tssr_hp_ = t_["hp"] if tssr_hp_ is None else tssr_hp_
                        for k_, txt_, v_, l_ in _tssr.compare(t_, cl_id, len(data), kel_):
                            if k_ == "WARN_TSSR_HP_BEDA" and tssr_shared:
                                # 3.10.0: TSSR identik dipakai beberapa cluster = TSSR strand; akar masalahnya TSSR belum
                                # dirinci per cluster, bukan jumlah HP cluster ini (review Suka Karya 2026: 13 cluster
                                # memakai satu TSSR 1.242 HP dan semuanya tertulis 'TSSR 1242 HP vs HPDB n HP')
                                k_ = "WARN_TSSR_DIPAKAI_BERSAMA"
                                txt_ = ("TSSR %s identik dengan TSSR %d cluster lain (%s): TSSR mencatat %s HP untuk wilayah "
                                        "induk/strand, HPDB cluster ini %d HP. Minta TSSR per cluster atau lampiran rincian ID "
                                        "& HP setiap cluster." % (
                                            t_["file"], len(tssr_shared), ", ".join(tssr_shared[:4]) +
                                            (" ..." if len(tssr_shared) > 4 else ""), t_["hp"], len(data)))
                            rep.append("  %s %s" % ("[i]  " if k_.startswith("INFO_") else "[CEK]", txt_))
                            qc.append((data[0][1], k_, txt_, None, v_, l_))
            except Exception as e:
                rep.append("  ! Cek TSSR gagal: %s" % str(e)[:120])
        # ===== 3.10.0: keseragaman CLUSTER_NAME di HPDB & jumlah HP di nama berkas =====
        label_mix_n = 0
        if not kmz_only:
            try:
                ci_ = _col("CLUSTER_NAME")
                if ci_ is not None:
                    ri_ = _col("NEIGHBORHOOD_NO_RT")
                    sib_short_ = sorted({_remarks.short_label(x_) for x_ in sib_labels_ if x_})
                    mix_ = _kons.label_mix([r_[ci_] if ci_ < len(r_) else "" for r_, _p in data],
                                           [meta[k_][0] for k_ in range(len(data))],
                                           [r_[ri_] if ri_ is not None and ri_ < len(r_) else "" for r_, _p in data],
                                           cluster_label(outdir, hpdb), sib_short_)
                    texts_ = _kons.label_mix_text(mix_)
                    if texts_ or mix_["format_only"]:
                        rep.append("")
                        rep.append("KESERAGAMAN CLUSTER_NAME HPDB")
                    for txt_, n_, rows_ in texts_:
                        label_mix_n += n_
                        rep.append("  [CEK] " + txt_)
                        k0_ = next((k_ for k_ in range(len(data)) if meta[k_][0] == rows_[0]), 0)
                        qc.append((data[k0_][1], "WARN_HPDB_CLUSTER_NAME_CAMPUR", txt_, None, n_, 0))
                    for var_ in mix_["format_only"]:
                        rep.append("  [i]   penulisan CLUSTER_NAME tidak seragam (isi sama): %s" % " / ".join(
                            "'%s'" % v_ for v_ in var_))
            except Exception as e:
                rep.append("  ! Cek CLUSTER_NAME gagal: %s" % str(e)[:120])
            try:
                fl_hp_ = [("KMZ", cluster_kmz or "")]
                fl_hp_ += [("TSSR", f_) for f_ in (_tssr.find_tssr(outdir) or [])[:2]]
                fl_hp_ += [("BAKP", f_) for f_ in (_bakp.find_bakp(outdir) or [])[:2]]
                mm_ = _kons.filename_hp_mismatch(fl_hp_, len(data))
                if mm_:
                    txt_ = ("jumlah HP di nama berkas tidak sesuai isi HPDB (%d HP): %s - perbarui nama berkas setelah revisi"
                            % (len(data), "; ".join("%s '%s' = %d HP" % m_ for m_ in mm_)))
                    rep.append("  [i]   " + txt_)
                    qc.append((data[0][1], "INFO_NAMA_FILE_HP_BEDA", txt_, None, len(mm_), 0))
            except Exception as e:
                _log.note(e)
        # ===== 3.14.1 -> 3.15.0: persilangan jalur kabel dengan jalan tol / rel / jalan besar / sungai (data OSM) =====
        # Standar 10 (tambahan Seranta, di luar 9 standar Review Strand). Tingkat temuan (kajian regulasi 10 Nov 2026, lihat
        # jalan_osm.py & DASAR_ATURAN.md):
        #   ERROR   memotong jalan tol (PP 23/2024; izin Dirjen Bina Marga + rekomendasi BPJT/BUJT) atau rel KA (PM 36/2011
        #           Ps. 7, 8, 11; izin Dirjen Perkeretaapian + izin prinsip KAI): rute tidak boleh lewat sebelum ada izin ->
        #           pindahkan rute, atau lampirkan izin/metode yang disetujui pemilik ruas;
        #   WARNING memotong jalan besar (nasional/arteri, >= 4 lajur atau >= 14 m; Permen PU 20/PRT/M/2010 Ps. 4 & 12) dan
        #           tiang NP baru < 15 m dari jalur tol / < 10 m dari as rel (rute sejajar di ruang milik jalan/jalur KA);
        #   INFO    memotong jalan kolektor (secondary/tertiary) dan sungai/kanal (Permen PUPR 28/2015 Ps. 22).
        osm_line, std10 = None, (None, "tidak dicek (pemeriksaan persilangan dimatikan di profil)")
        if seg_list and bool(qcp("osm_crossing", True)):
            try:
                xs_ = [q_.x() for _a, _b, _L, a_, b_ in seg_list for q_ in (a_, b_)]
                ys_ = [q_.y() for _a, _b, _L, a_, b_ in seg_list for q_ in (a_, b_)]
                bb_ = (min(xs_) - _osm.MARGIN_DEG, min(ys_) - _osm.MARGIN_DEG, max(xs_) + _osm.MARGIN_DEG,
                       max(ys_) + _osm.MARGIN_DEG)
                try:
                    cdir_ = _cache_root()      # 3.15.8: sama dengan cache lain (profil QGIS juga untuk skrip standalone)
                except Exception:
                    cdir_ = None
                loc_ = _osm.find_local(funnel_dir, cdir_, feedback)
                if loc_:
                    roads_ = _osm.load_local(loc_, bb_)
                    src_ = "data jalan lokal %s; %s" % (", ".join(os.path.basename(x_) for x_ in loc_[:2]), _osm.ATTRIBUTION)
                else:
                    feedback.setProgressText("Data jalan OpenStreetMap (persilangan tol/rel/jalan besar)")
                    pk_, pk_src_ = _osm.package(bb_, cdir_, feedback) if bool(qcp("osm_package", True)) else ([], "")
                    if pk_:
                        roads_, src_ = _osm.load_local(pk_, bb_), pk_src_
                    else:
                        roads_, src_ = _osm.fetch(bb_, cdir_, feedback)
                if roads_ is None:
                    osm_line = ("  Persilangan jalan tol/rel/jalan besar (OpenStreetMap): tidak dicek - %s. Unduh data jalan offline sekali: "
                                "menu Vector > Seranta > Offline road data..." % src_)
                    std10 = (None, "tidak dicek - %s. Cek manual di citra: jalur tidak boleh memotong jalan tol/rel tanpa "
                                   "izin" % src_)
                else:
                    kx_o, ky_o = _geo.m_per_deg((bb_[1] + bb_[3]) / 2.0)
                    # 3.15.8: rel NONAKTIF dilengkapi dari file aset KAI lokal + kueri Overpass khusus (paket data jalan
                    # hampir tidak memuatnya); gagal -> dicatat 'rel nonaktif tidak dicek' di sumber standar 10.
                    relna_ok_ = True
                    if bool(qcp("osm_rel_nonaktif", True)):
                        roads_, rn_src_, relna_ok_ = _osm.add_relna(roads_, bb_, cdir_, funnel_dir, feedback)
                        src_ = "%s; rel nonaktif: %s" % (src_, rn_src_)

                    def _pn(k_):
                        return names[k_[1]] if k_[0] == "P" else "titik jalur"
                    xr_ = _osm.crossings([("%s - %s" % (_pn(ka_), _pn(kb_)), (a_.x(), a_.y()), (b_.x(), b_.y()))
                                          for ka_, kb_, _L, a_, b_ in seg_list], roads_, kx_o, ky_o)
                    # 3.15.2: tiap persilangan dikaitkan dengan RENTANG TIANG yang benar-benar melintang (setelah rentang
                    # dipecah di tiang yang berdiri di garis), lalu tinggi kabel di tengah rentang itu dibandingkan dengan
                    # ruang bebas jalan. Dulu nama rentang diambil dari ruas garis (bisa melewati tiang di tengahnya) dan
                    # tinggi kabel hanya dicatat sebagai info umum karena tidak diketahui rentang mana yang melintang jalan.
                    def _span_at(lon_, lat_):
                        best_ = None
                        px_, py_ = lon_ * kx_o, lat_ * ky_o
                        for ka_, kb_, L_, pts_ in spans:
                            for a_, b_ in zip(pts_, pts_[1:]):
                                ax_, ay_ = a_.x() * kx_o, a_.y() * ky_o
                                dx_, dy_ = b_.x() * kx_o - ax_, b_.y() * ky_o - ay_
                                t_ = max(0.0, min(1.0, ((px_ - ax_) * dx_ + (py_ - ay_) * dy_) / ((dx_ * dx_ + dy_ * dy_) or 1e-12)))
                                d_ = ((px_ - ax_ - t_ * dx_) ** 2 + (py_ - ay_ - t_ * dy_) ** 2) ** 0.5
                                if best_ is None or d_ < best_[0]:
                                    best_ = (d_, ka_, kb_, L_)
                        return best_ if best_ and best_[0] <= 3.0 else None
                    for x_ in xr_:
                        x_["clr"] = None
                        sp0_ = _span_at(x_["lon"], x_["lat"])
                        if not sp0_:
                            continue
                        _d0, ka_, kb_, L_ = sp0_
                        x_["ka"], x_["kb"] = ka_, kb_            # 3.15.51: tiang ujung rentang yang menyeberang
                        x_["seg"] = "%s - %s" % (_pn(ka_), _pn(kb_))
                        x_["span_m"] = L_
                        if ka_[0] == "P" and kb_[0] == "P" and heights[ka_[1]] and heights[kb_[1]]:
                            x_["hs"] = "/".join("%g" % heights[k_[1]] for k_ in (ka_, kb_))
                            x_["clr"] = min(attach_height(heights[k_[1]], embed_frac) for k_ in (ka_, kb_)) - sag_ratio * L_

                    def _clr(x_):
                        if x_.get("clr") is None:
                            return ""
                        return (" Rentang yang melintang %.0f m (tiang %s m): perkiraan kabel di tengah bentang +-%.1f m, %s"
                                % (x_["span_m"], x_["hs"], x_["clr"],
                                   ("memenuhi ruang bebas %.1f m." % clear_road) if x_["clr"] >= clear_road else
                                   ("KURANG dari ruang bebas %.1f m di atas jalan: pakai tiang lebih tinggi (9 m) di kedua "
                                    "sisi atau perpendek bentang." % clear_road)))

                    def _cv(x_):
                        return (None, round(x_["clr"], 2), clear_road) if x_.get("clr") is not None else ()
                    used_ = sorted({k_[1] for ka_, kb_, _L, _a, _b in seg_list for k_ in (ka_, kb_) if k_[0] == "P"})
                    cross_poles_ = {nm_ for x_ in xr_ if x_["kind"] in ("tol", "rel") for nm_ in x_["seg"].split(" - ")}
                    near_ = _osm.near_poles([(names[i_], (poles[i_].x(), poles[i_].y())) for i_ in used_
                                             if kinds[i_] != "existing"], roads_, kx_o, ky_o, cross_poles_)
                    n_k_ = dict((k_, 0) for k_ in _osm.KINDS)
                    # ===== 3.15.51 (kasus TOMOHON KAKASKASEN DUA LINGK. 02 & 08, 15 Des 2026): tiang baru di badan/bahu
                    # jalan besar dan HP yang drop-nya terpaksa menyeberang jalan besar/tol/rel aktif = alasan reject.
                    # Tiang ujung rentang yang menyeberang jalan besar dikecualikan (persilangannya dinilai sendiri).
                    lewat_big_ = set()
                    for x_ in xr_:
                        if x_["kind"] != "besar":
                            continue
                        for kk_ in ("ka", "kb"):
                            if x_.get(kk_) and x_[kk_][0] == "P":
                                lewat_big_.add(x_[kk_][1])
                        if not x_.get("ka"):
                            # rentang tidak ditemukan: tiang bernama sama terdekat ke titik silang di kedua ujung
                            for nm_ in x_["seg"].split(" - "):
                                ii_ = [i_ for i_ in range(len(poles)) if names[i_] == nm_]
                                if ii_:
                                    lewat_big_.add(min(ii_, key=lambda i_: (poles[i_].x() - x_["lon"]) ** 2 +
                                                       (poles[i_].y() - x_["lat"]) ** 2))
                    dijalan_, seberang_, sek_na_ = [], [], 0
                    if bool(qcp("tiang_di_jalan_besar", True)):
                        dijalan_ = _osm.tiang_di_jalan([(i_, (poles[i_].x(), poles[i_].y())) for i_ in range(len(poles))
                                                        if kinds[i_] != "existing"], roads_, kx_o, ky_o, lewat_big_)
                    if bool(qcp("drop_menyeberang_jalan_besar", True)) and data:
                        tl_ = [(names[i_] or "-", (poles[i_].x(), poles[i_].y()), "cluster ini") for i_ in range(len(poles))]
                        for g_ in (locals().get("pic_group") or []):
                            for x0_, y0_, n0_ in (g_.get("poles") or []):
                                tl_.append((n0_ or "-", (x0_, y0_), "cluster %s" % g_.get("label", "saudara")))
                        hp_l_ = []
                        for k_, (r_, p_) in enumerate(data):
                            hid_ = r_[iid] if iid is not None and r_[iid] else "HP %d" % (k_ + 1)
                            hp_l_.append(("%s (baris %d HPDB)" % (hid_, meta[k_][0]), (p_.x(), p_.y())))
                        seberang_ = _osm.drop_menyeberang(hp_l_, tl_, roads_, kx_o, ky_o, hp_max)
                        if bool(qcp("drop_menyeberang_jalan_sekunder", True)):
                            # 3.15.71: jalan sekunder (OSM secondary) yang nyatanya lebar, sisi tiang dibuktikan dari denah
                            lo_ = locals()
                            bg_, kxa_, kya_ = lo_.get("_bld_get_"), lo_.get("_kx_a"), lo_.get("_ky_a")

                            def _cincin_():
                                bo_ = bg_() if bg_ else None
                                return [[(x_ / kxa_, y_ / kya_) for x_, y_ in rg_] for rg_, _bb in bo_.rings] if bo_ else None
                            sek_, sek_na_ = _osm.drop_menyeberang_sekunder(
                                hp_l_, tl_, roads_, kx_o, ky_o, hp_max, _cincin_, {s_["hp"] for s_ in seberang_})
                            seberang_ = seberang_ + sek_

                    def _wd(x_):
                        d_ = []
                        if x_.get("lanes"):
                            d_.append("%d lajur" % x_["lanes"])
                        if x_.get("width"):
                            d_.append("lebar %.0f m" % x_["width"])
                        return (", " + ", ".join(d_)) if d_ else ""
                    for x_ in xr_:
                        # 3.15.56 (arahan tim 16 Des 2026, KAI passive): bekas rel yang sudah dibongkar dihitung sebagai
                        # rel nonaktif (alasan reject); jumlahnya tetap dicatat terpisah di laporan
                        # 3.15.56: hanya jalur KA nonaktif yang lahannya terbukti milik penyelenggara KA (milik='ka')
                        # dihitung rel nonaktif (reject); pemilik belum terbukti / bukan KA dihitung 'rel_cek'
                        kk_ = "rel_lori" if x_.get("lori") else (
                            "rel_cek" if x_["kind"] == "rel_nonaktif" and x_.get("milik", "ka") not in ("ka", "")
                            else x_["kind"])
                        n_k_[kk_] = n_k_.get(kk_, 0) + 1
                        if kk_ == "rel_nonaktif" and x_.get("bongkar"):
                            n_k_["rel_bekas"] = n_k_.get("rel_bekas", 0) + 1
                        lok_ = "rentang %s, tikor %.6f, %.6f" % (x_["seg"], x_["lat"], x_["lon"])
                        sp_ = (" Ruas jalan/rel di titik ini tercatat sebagai jembatan/layang: kabel tetap berada di ruang "
                               "milik ruas tersebut, izin tetap diperlukan." if (x_["bridge"] or x_["tunnel"]) else "") + \
                              (" Ruas ini tercatat SEDANG DIBANGUN di OSM: akan beroperasi selama umur jaringan, perlakukan "
                               "sama dengan ruas yang sudah beroperasi." if x_.get("building") else "")
                        pt_ = QgsPointXY(x_["lon"], x_["lat"])
                        if x_["kind"] == "tol":
                            qc.append((pt_, "JALUR_MELINTAS_TOL",
                                       "Jalur kabel memotong JALAN TOL %s (%s; data %s). Tidak boleh dilewati tanpa izin "
                                       "pemanfaatan ruang milik jalan tol dari Direktur Jenderal Bina Marga atas rekomendasi "
                                       "teknis BPJT dan BUJT (PP 23/2024 tentang Jalan Tol; Permen PU 6/2025). Kabel udara "
                                       "melintang di atas tol praktis tidak disetujui; metode yang lazim: boring/HDD di bawah "
                                       "tol dengan pit di luar ruang milik jalan tol (>= 15 m dari as, rumija tol >= 30 m, "
                                       "PP 34/2006 Pasal 40) atau menumpang jembatan/overpass atas persetujuan BUJT. "
                                       "Pindahkan rute ke jalan yang tidak memotong tol, atau lampirkan izin dan metodenya.%s"
                                       % (x_["name"], lok_, src_, sp_)))
                        elif x_["kind"] == "rel":
                            nr_ = (" Tiang ujung rentang ini hanya +-%.0f m dari rel (< 10 m): geser tiang." % x_["d_end"]) \
                                if x_.get("d_end", 99) < 10.0 else ""
                            qc.append((pt_, "JALUR_MELINTAS_REL",
                                       "Jalur kabel memotong REL KERETA API %s (%s; data %s). Tidak boleh dilewati tanpa "
                                       "izin Direktur Jenderal Perkeretaapian dengan izin prinsip penyelenggara prasarana "
                                       "(KAI) (PM Perhubungan 36/2011 Pasal 11-12; PP 56/2009 Pasal 82). Syarat teknis bila "
                                       "diizinkan: di atas rel ruang tinggi >= 6,20 m dari kepala rel dan tiang >= 10 m dari "
                                       "as rel terluar (Pasal 7; disarankan desain >= 7 m); di bawah rel kabel dalam pipa "
                                       ">= 150 cm di bawah subgrade, mulai >= 10 m dari sisi terluar jalur (Pasal 8). "
                                       "Pindahkan rute, atau lampirkan izin dan metodenya.%s%s" % (x_["name"], lok_, src_, nr_, sp_)))
                        elif x_["kind"] == "rel_nonaktif" and x_.get("lori"):
                            # 3.15.8: bekas rel lori pabrik gula/perkebunan: bukan aset KAI, pemiliknya PG/PTPN
                            qc.append((pt_, "INFO_JALUR_MELINTAS_REL_LORI",
                                       "Jalur kabel melintasi bekas REL LORI pabrik gula/perkebunan %s (%s; data %s): bukan "
                                       "jalur KA umum dan bukan aset KAI; lahan umumnya milik PG/PTPN atau sudah menjadi "
                                       "jalan. Cek di lapangan; bila masih lahan PG/PTPN, minta izin pemiliknya.%s"
                                       % (x_["name"], lok_, src_, sp_)))
                        elif x_["kind"] == "rel_nonaktif" and x_.get("milik", "ka") not in ("ka", ""):
                            # 3.15.56 (arahan tim 16 Des 2026): lahan bekas rel yang TIDAK terbukti milik penyelenggara
                            # KA (KAI/KCIC/LRT/MRT ...) -> bukan alasan reject; cek kepemilikan
                            why_ = {"trem": "bekas TREM kota lama (%s), bukan jalur KA umum" % x_.get("pemilik"),
                                    "lain": "OSM mencatat pemilik/pengelola bukan penyelenggara KA (%s)" % x_.get("pemilik")
                                    }.get(x_.get("milik"), "OSM tidak mencatat pemilik/penggunaan jalur ini (tanpa "
                                                           "operator/usage), jadi belum terbukti masih aset KAI")
                            qc.append((pt_, "WARN_JALUR_MELINTAS_BEKAS_REL",
                                       "Jalur kabel melintasi BEKAS REL %s%s (%s; data %s): %s. Bukan alasan reject; "
                                       "pastikan status lahannya (grondkaart KAI / Daop-Divre setempat). Bila ternyata masih "
                                       "aset KAI, minta izin pemanfaatan atau pindahkan rute.%s"
                                       % (x_["name"], " yang relnya sudah dibongkar" if x_.get("bongkar") else "", lok_,
                                          src_, why_, sp_)))
                        elif x_["kind"] == "rel_nonaktif" and x_.get("bongkar"):
                            # 3.15.56 (arahan tim 16 Des 2026, KAI passive): bekas rel yang relnya sudah dibongkar /
                            # menjadi jalan / rumah dan TERBUKTI milik penyelenggara KA -> kabel melintang = alasan reject
                            qc.append((pt_, "WARN_JALUR_MELINTAS_REL_NONAKTIF",
                                       "Jalur kabel memotong JALUR KA NONAKTIF (KAI passive) %s yang relnya sudah dibongkar "
                                       "(%s; data %s, OSM railway=abandoned/razed; bukti milik KA: %s). %s Kabel tidak boleh "
                                       "melintang tanpa izin pemanfaatan aset KAI (Daop/Divre setempat): pindahkan rute, atau "
                                       "lampirkan izin KAI.%s"
                                       % (x_["name"], lok_, src_, x_.get("pemilik") or "-", "Lahan jalur KA nonaktif (KAI passive) tetap milik KAI walau relnya sudah dibongkar, menjadi jalan, atau ditempati rumah (grondkaart KAI; ruang milik jalur KA, PP 56/2009 Pasal 59 ayat 1).", sp_)))
                        elif x_["kind"] == "rel_nonaktif":
                            # 3.15.8: rel nonaktif = tidak ada kereta, tetapi ruang milik jalur KA umumnya tetap aset KAI
                            qc.append((pt_, "WARN_JALUR_MELINTAS_REL_NONAKTIF",
                                       "Jalur kabel memotong REL KERETA NONAKTIF (KAI passive) %s (%s; data %s): jalur KA tidak beroperasi%s, "
                                       "tetapi lahannya umumnya tetap aset KAI (ruang milik jalur KA; "
                                       "PP 56/2009 Pasal 59 ayat 1: bangunan di ruang milik jalur KA wajib izin pemilik prasarana). "
                                       "Pastikan status lahan dan minta izin pemanfaatan aset KAI (Daop/Divre setempat) sebelum "
                                       "desain final; cek di lapangan apakah rel akan diaktifkan kembali.%s"
                                       % (x_["name"], lok_, src_, " (rel sudah dibongkar)" if x_.get("razed") else "", sp_)))
                        elif x_["kind"] == "besar":
                            if x_.get("clr") is not None and x_["clr"] < clear_fail:
                                # 3.15.51: kabel melintang jalan besar di bawah batas gagal ruang bebas = alasan reject
                                qc.append((pt_, "KABEL_RENDAH_DI_ATAS_JALAN_BESAR",
                                           "Kabel melintang JALAN BESAR %s terlalu rendah (%s): perkiraan tinggi kabel di "
                                           "tengah bentang +-%.1f m < %.1f m (ruang bebas jalan %.1f m, Permen PU "
                                           "20/PRT/M/2010 Pasal 12 ayat 6; kendaraan tinggi/truk). Pakai tiang 9 m di kedua "
                                           "sisi penyeberangan atau perpendek bentang.%s"
                                           % (x_["name"], lok_, x_["clr"], clear_fail, clear_road, _clr(x_)),
                                           None, round(x_["clr"], 2), clear_fail))
                            qc.append((pt_, "WARN_JALUR_MELINTAS_JALAN_BESAR",
                                       "Jalur kabel memotong JALAN BESAR %s (%s%s; %s; data %s). Wajib izin penyelenggara "
                                       "jalan sesuai status (nasional: BBPJN/BPJN; provinsi: gubernur; kabupaten/kota: "
                                       "bupati/wali kota) (Permen PU 20/PRT/M/2010 Pasal 4 dan 5; perizinan via OSS menurut "
                                       "Permen PU 6/2025). Kabel udara >= %.1f m dari permukaan jalan tertinggi, kabel tanah "
                                       ">= 1,5 m, tiang >= 1 m dari tepi bahu/trotoar (Pasal 12). Jalan raya: rumija >= 25 m, "
                                       "bentang melintang panjang - pastikan tiang di kedua sisi dan izin sebelum desain final.%s%s"
                                       % (x_["name"], x_.get("hw", ""), _wd(x_), lok_, src_, clear_road, _clr(x_), sp_))
                                      + _cv(x_))
                        elif x_["kind"] == "sedang":
                            qc.append((pt_, "INFO_JALUR_MELINTAS_JALAN_SEDANG",
                                       "Jalur kabel melintang jalan kolektor/penghubung %s (%s%s; %s; data %s): kabel udara "
                                       ">= %.1f m dari permukaan jalan tertinggi (Permen PU 20/PRT/M/2010 Pasal 12 ayat 6) dan "
                                       "izin penyelenggara jalan sesuai status jalan.%s%s"
                                       % (x_["name"], x_.get("hw", ""), _wd(x_), lok_, src_, clear_road, _clr(x_), sp_))
                                      + _cv(x_))
                        else:
                            qc.append((pt_, "INFO_JALUR_MELINTAS_SUNGAI",
                                       "Jalur kabel melintasi sungai/kanal %s (%s; data %s): rentangan kabel di sempadan "
                                       "sungai wajib izin dengan rekomendasi teknis pengelola sumber daya air (BBWS/BWS/dinas) "
                                       "(Permen PUPR 28/2015 Pasal 22). Pastikan tiang di kedua tepi dan bentang tidak "
                                       "melebihi batas.%s" % (x_["name"], lok_, src_, sp_)))
                    for n_ in near_:
                        if n_["kind"] == "tol":
                            qc.append((QgsPointXY(n_["lon"], n_["lat"]), "WARN_TIANG_DEKAT_JALAN_TOL",
                                       "Tiang baru %s hanya +-%.0f m dari jalur jalan tol %s (data %s): kemungkinan berada "
                                       "di ruang milik jalan tol (lebar minimal 30 m = 15 m dari as, PP 34/2006 Pasal 40). "
                                       "Penempatan utilitas sejajar di rumija tol wajib izin Dirjen Bina Marga + rekomendasi "
                                       "BPJT/BUJT. Geser tiang menjauhi tol atau pastikan batas pagar rumija di lapangan."
                                       % (n_["pole"], n_["d"], n_["name"], src_)))
                        elif n_["kind"] == "rel_nonaktif":
                            qc.append((QgsPointXY(n_["lon"], n_["lat"]), "WARN_TIANG_DEKAT_REL_NONAKTIF",
                                       "Tiang baru %s hanya +-%.0f m dari as rel NONAKTIF %s (data %s): jalur KA tidak beroperasi "
                                       "tetapi lahannya umumnya aset KAI; pastikan tiang di luar lahan KAI atau ada izin."
                                       % (n_["pole"], n_["d"], n_["name"], src_)))
                        else:
                            qc.append((QgsPointXY(n_["lon"], n_["lat"]), "WARN_TIANG_DEKAT_REL",
                                       "Tiang baru %s hanya +-%.0f m dari as rel %s (data %s): < 10 m (PM Perhubungan 36/2011 "
                                       "Pasal 7 huruf b). Bangunan/utilitas sejajar rel hanya boleh di luar ruang manfaat "
                                       "jalur KA; masuk ruang milik jalur KA wajib izin pemilik prasarana (PP 56/2009 Pasal 59 "
                                       "ayat 1 dan Pasal 82). Geser tiang >= 10 m dari as rel." % (n_["pole"], n_["d"], n_["name"], src_)))
                    # Tingkat (kalibrasi 42 KMZ lokal, 15 Des 2026): tiang di dalam perkerasan (<= setengah badan + galat
                    # peta 1 m) atau >= 2 tiang di bahu = pola jalur menyusuri jalan besar -> ERROR (reject). Satu tiang saja
                    # di pita bahu (bisa galat garis as OSM) -> WARNING agar pemeriksa melihat citra.
                    # + jalur yang MENYUSURI pita badan/bahu jalan besar >= 30 m (sejajar as; rentang penyeberangan tidak
                    # dihitung) -> satu tiang di bahu pun bukan galat peta (kasus Lingk. 02: NP9-NP7-Jl. Mahawu +-100 m)
                    susur_m_, susur_nm_ = _osm.panjang_menyusuri([((a_.x(), a_.y()), (b_.x(), b_.y()))
                                                                  for _ka, _kb, _L, a_, b_ in seg_list], roads_, kx_o, ky_o)
                    keras_ = len(dijalan_) >= 2 or any(t_["d"] <= t_["sb"] + _osm.GALAT_AS_M for t_ in dijalan_) or \
                        (bool(dijalan_) and susur_m_ >= _osm.MENYUSURI_MIN_M)
                    for t_ in dijalan_:
                        i_ = t_["pole"]
                        # 3.15.52 (arahan tim 15 Des 2026: "tidak usah reject"): peringatan penting, bukan alasan reject;
                        # tetap disebut di remarks (Catatan penting) dengan tikor & dasar aturan
                        qc.append((QgsPointXY(t_["lon"], t_["lat"]), "WARN_TIANG_DI_JALAN_BESAR",
                                   "Tiang baru %s (%s) berdiri di badan/bahu JALAN BESAR %s (%s%s): +-%.1f m dari as jalan, "
                                   "batas %.1f m (setengah perkerasan %.1f m + bahu %.0f m + galat peta %.0f m); tikor %.6f, "
                                   "%.6f; data %s. Utilitas di atas tanah harus di luar badan jalan dan > 0,5 m dari tepi "
                                   "perkerasan dan >= 1 m dari tepi bahu/trotoar, di sisi terluar ruang milik jalan, "
                                   "dengan izin penyelenggara jalan (Pd T-13-2004-B; Permen PU 20/PRT/M/2010 Pasal "
                                   "12-13). Pindahkan jalur & tiang ke "
                                   "jalan/gang lingkungan atau ke tepi luar ruang milik jalan, layani rumah tepi jalan raya "
                                   "dari sisinya sendiri.%s" % (
                                       names[i_] or "-", ("NP %gM" % heights[i_]) if heights and heights[i_] else "NP",
                                       t_["name"], t_["hw"], _wd(t_), t_["d"], t_["batas"], t_["sb"], _osm.BAHU_M,
                                       _osm.GALAT_AS_M, t_["lat"], t_["lon"], src_,
                                       (" Jalur menyusuri badan/bahu jalan %s +-%.0f m." % (susur_nm_, susur_m_))
                                       if susur_m_ >= 1 else ""), None, round(t_["d"], 1),
                                   round(t_["batas"], 1)))
                    for s_ in seberang_:
                        alt_ = (" Tiang terdekat di sisi rumah ini: %s %.0f m (> %.0f m) - perlu tiang di sisi ini."
                                % (s_["sisi"][0], s_["sisi"][1], hp_max)) if s_.get("sisi") else \
                            " Tidak ada tiang di sisi rumah ini - perlu tiang/jalur di sisi ini."
                        jn_ = {"besar": "JALAN BESAR", "tol": "JALAN TOL", "rel": "REL KERETA", "sedang": "JALAN BESAR"}[s_["kind"]]
                        if s_.get("lebar"):
                            alt_ += (" Jalan sekunder, jarak antar bangunan di kiri-kanan jalan +-%.0f m (denah bangunan)."
                                     % s_["lebar"])
                        qc.append((QgsPointXY(s_["lon"], s_["lat"]), "HP_DROP_MENYEBERANG_JALAN_BESAR",
                                   "%s: semua tiang dalam jangkauan drop %.0f m ada di SEBERANG %s %s (terdekat %s, %s, "
                                   "%.0f m); tikor %.6f, %.6f; data %s. Kabel drop tidak boleh menyeberangi %s: "
                                   "penyeberangan hanya lewat rentang kabel distribusi antar tiang dengan ruang bebas "
                                   ">= 5 m dan izin penyelenggara (Permen PU 20/PRT/M/2010 Pasal 12 ayat 6).%s" % (
                                       s_["hp"], hp_max, jn_, s_["name"], s_["tiang"], s_["asal"], s_["d"], s_["lat"],
                                       s_["lon"], src_, jn_.lower(), alt_), None, round(s_["d"], 1), hp_max))
                    # 3.15.8: OBSTACLE TIM (KMZ 'Obstacle (Rel KAI, Toll, dll)' di folder referensi) - jalur yang melintas
                    # = ERROR (masukan pengguna 23 Nov 2026). Persilangan tol/rel aktif yang sudah dilaporkan dari OSM di
                    # titik yang sama (<= 30 m) tidak diulang.
                    obs_hits_, obs_src_, obs_poly_ = [], "", []
                    try:
                        ofs_ = ref_files(funnel_dir, "obstacle")
                        if ofs_ and cdir_:
                            idx_o_ = _obst.ensure_index(ofs_[0], cdir_, feedback)
                            obs_src_ = os.path.basename(ofs_[0])
                            feats_o_ = _obst.query(idx_o_, bb_)
                            obs_hits_ = _obst.crossings([("%s - %s" % (_pn(ka_), _pn(kb_)), (a_.x(), a_.y()), (b_.x(), b_.y()))
                                                         for ka_, kb_, _L, a_, b_ in seg_list], feats_o_, kx_o, ky_o)
                            obs_poly_ = [f_ for f_ in feats_o_ if f_[3] == "P"]   # 3.15.56: tiang/HP di kawasan tim
                            import math as _math
                            osm_same_ = {"tol": "tol", "tol_rencana": "tol", "rel_aktif": "rel", "rel_nonaktif": "rel_nonaktif"}
                            # 3.15.56: persilangan OSM rel nonaktif yang tidak terbukti milik KA (peringatan saja) tidak
                            # menggugurkan obstacle tim di titik yang sama
                            obs_hits_ = [h_ for h_ in obs_hits_ if not any(
                                x_["kind"] == osm_same_.get(h_["kind"]) and
                                (x_["kind"] != "rel_nonaktif" or (not x_.get("lori")
                                                                  and x_.get("milik", "ka") in ("ka", ""))) and
                                _math.hypot((x_["lon"] - h_["lon"]) * kx_o, (x_["lat"] - h_["lat"]) * ky_o) <= 30.0
                                for x_ in xr_)]
                            # 3.15.53 (arahan tim 16 Des 2026: 'setiap obstacle kondisinya harus real ada'): rel nonaktif
                            # dan rencana tol dari data tim dibuktikan dengan data OSM di titik yang sama (<= 30 m).
                            #  - rel nonaktif tim: OSM rel aktif / rel nonaktif yang relnya masih terpasang -> reject;
                            #    OSM hanya bekas rel yang sudah dibongkar -> peringatan; OSM tidak punya data -> tetap reject
                            #    (data tim dianggap benar sampai ada bukti sebaliknya)
                            #  - rencana tol tim: OSM tol beroperasi / sedang dibangun -> reject; belum ada -> peringatan
                            #    penting (jalannya belum ada)
                            lim_nyata_ = float(qcp("obstacle_bukti_osm_m", 30.0))
                            sisa_ = []
                            for h_ in obs_hits_:
                                if h_["kind"] == "rel_nonaktif":
                                    dk_ = _osm.dekat_titik(roads_, h_["lon"], h_["lat"], kx_o, ky_o, ("rel", "rel_nonaktif"),
                                                           lim_nyata_)
                                    # 3.15.56 (arahan tim, KAI passive): OSM hanya mencatat bekas rel yang sudah dibongkar
                                    # -> TETAP reject (lahan milik KAI)
                                    # 3.15.56: data tim = bukti lahan KAI, KECUALI OSM di titik itu jelas mencatat pemilik
                                    # bukan penyelenggara KA (lori PG/PTPN, trem kota, operator lain) -> peringatan
                                    if dk_ and not any(r_["kind"] == "rel" or r_.get("milik", "ka") in ("ka", "?", "")
                                                       for _d, r_ in dk_):
                                        r0_ = dk_[0][1]
                                        qc.append((QgsPointXY(h_["lon"], h_["lat"]), "WARN_OBSTACLE_REL_DIBONGKAR",
                                                   "Jalur kabel %s OBSTACLE %s '%s' (rentang %s, tikor %.6f, %.6f; data "
                                                   "obstacle tim %s), tetapi OpenStreetMap di titik ini (%.0f m) mencatat "
                                                   "jalur itu bukan milik penyelenggara KA (%s, %s): bukan alasan reject. "
                                                   "Pastikan status lahannya ke KAI (Daop/Divre); bila masih aset KAI, "
                                                   "minta izin atau pindahkan rute." % (
                                                       h_["mode"], h_["label"], h_["name"] or "-", h_["seg"], h_["lat"],
                                                       h_["lon"], obs_src_, dk_[0][0],
                                                       {"lori": "rel lori", "trem": "bekas trem"}.get(
                                                           r0_.get("milik"), "pemilik lain"), r0_.get("pemilik") or "-")))
                                        continue
                                    if dk_ and not any(r_["kind"] == "rel" or not r_.get("bongkar") for _d, r_ in dk_):
                                        h_["catatan"] = (" OpenStreetMap di titik ini (%.0f m) mencatat relnya sudah "
                                                         "dibongkar (railway=abandoned/razed)." % dk_[0][0])
                                elif h_["kind"] == "tol_rencana":
                                    dk_ = _osm.dekat_titik(roads_, h_["lon"], h_["lat"], kx_o, ky_o, ("tol",), lim_nyata_)
                                    if not dk_:
                                        qc.append((QgsPointXY(h_["lon"], h_["lat"]), "WARN_OBSTACLE_RENCANA_TOL",
                                                   "Jalur kabel %s OBSTACLE %s '%s' (rentang %s, tikor %.6f, %.6f; data "
                                                   "obstacle tim %s), tetapi jalan tolnya belum ada di lapangan menurut "
                                                   "OpenStreetMap (tidak ada tol beroperasi/sedang dibangun <= %.0f m): bukan "
                                                   "alasan reject. Bila trase tol akan dibangun dalam umur desain, hindari "
                                                   "trase ini atau koordinasikan dengan BPJT/pengelola." % (
                                                       h_["mode"], h_["label"], h_["name"] or "-", h_["seg"], h_["lat"],
                                                       h_["lon"], obs_src_, lim_nyata_)))
                                        continue
                                sisa_.append(h_)
                            obs_hits_ = sisa_
                            for h_ in obs_hits_:
                                qc.append((QgsPointXY(h_["lon"], h_["lat"]), "JALUR_MELINTAS_OBSTACLE",
                                           "Jalur kabel %s OBSTACLE %s '%s' (rentang %s, tikor %.6f, %.6f; data obstacle tim %s). "
                                           "Obstacle tim tidak boleh dilintasi jalur kabel: pindahkan rute, atau lampirkan izin "
                                           "pemilik/pengelola kawasan bila memang diizinkan.%s" % (
                                               h_["mode"], h_["label"], h_["name"] or "-", h_["seg"], h_["lat"], h_["lon"],
                                               obs_src_, ((h_.get("catatan") or "") + " Lahan jalur KA nonaktif (KAI passive) tetap milik KAI walau relnya sudah dibongkar, menjadi jalan, atau ditempati rumah (grondkaart KAI; ruang milik jalur KA, PP 56/2009 Pasal 59 ayat 1). Izin pemanfaatan "
                                                          "aset KAI (Daop/Divre).") if h_["kind"] == "rel_nonaktif" else "")))
                    except Exception as e_:
                        _log.note(e_)
                        obs_src_ = "obstacle tidak dicek (%s)" % str(e_)[:60]
                    # ===== 3.15.56 (arahan tim 16 Des 2026): KAWASAN TERLARANG - "semua kawasan terlarang yang secara
                    # teori tidak boleh dilintasi kabel atau ada tiang di situ atau justru ada HP nyasar". Poligon OSM
                    # bundel (istana, parlemen, militer, markas polisi, lapas, kedutaan, bandara, pembangkit, gardu induk,
                    # migas, lahan KA, konservasi) + poligon obstacle tim (hutan lindung, industri, militer).
                    # Jalur masuk/memotong kawasan OSM, tiang BARU di dalam kawasan, HP di dalam kawasan = ERROR.
                    kws_n_ = {"jalur": 0, "tiang": 0, "hp": 0}
                    kws_src_ = ""
                    try:
                        if bool(qcp("kawasan_terlarang", True)):
                            kf_ = _kws.query(bb_)
                            kws_src_ = _kws.sumber()
                            obs_seg_ = {h_["seg"] for h_ in obs_hits_}
                            for h_ in _obst.crossings([("%s - %s" % (_pn(ka_), _pn(kb_)), (a_.x(), a_.y()), (b_.x(), b_.y()))
                                                       for ka_, kb_, _L, a_, b_ in seg_list], kf_, kx_o, ky_o):
                                if h_["seg"] in obs_seg_:     # sudah dilaporkan obstacle tim pada rentang yang sama
                                    continue
                                kws_n_["jalur"] += 1
                                qc.append((QgsPointXY(h_["lon"], h_["lat"]), "JALUR_MELINTAS_KAWASAN_TERLARANG",
                                           "Jalur kabel %s KAWASAN TERLARANG: %s '%s' (rentang %s, tikor %.6f, %.6f; data "
                                           "%s). Kawasan ini tidak boleh dilintasi kabel tanpa izin pengelolanya: pindahkan "
                                           "rute keluar kawasan, atau lampirkan izin pengelola kawasan." % (
                                               h_["mode"], _kws.LABEL.get(h_["kind"], h_["kind"]), h_["name"] or "-",
                                               h_["seg"], h_["lat"], h_["lon"], kws_src_)))
                            kpoly_ = kf_ + [f_ for f_ in obs_poly_]
                            tp_ = [(names[i_] or "tiang", poles[i_].x(), poles[i_].y()) for i_ in used_
                                   if kinds[i_] != "existing"]
                            for h_ in _kws.inside(tp_, kpoly_):
                                kws_n_["tiang"] += 1
                                qc.append((QgsPointXY(h_["lon"], h_["lat"]), "TIANG_DI_KAWASAN_TERLARANG",
                                           "Tiang baru %s berdiri di dalam KAWASAN TERLARANG: %s '%s' (tikor %.6f, %.6f; data "
                                           "%s). Tiang tidak boleh didirikan di kawasan ini tanpa izin pengelolanya: "
                                           "pindahkan tiang keluar kawasan." % (
                                               h_["titik"], _kws.LABEL.get(h_["kind"], h_["kind"]), h_["name"] or "-",
                                               h_["lat"], h_["lon"],
                                               obs_src_ if isinstance(h_["_fid"], int) else kws_src_)))
                            for h_ in _kws.inside([(hid_, x_, y_) for x_, y_, hid_ in hp_xy], kpoly_):
                                kws_n_["hp"] += 1
                                qc.append((QgsPointXY(h_["lon"], h_["lat"]), "HP_DI_KAWASAN_TERLARANG",
                                           "%s berada di dalam KAWASAN TERLARANG: %s '%s' (tikor %.6f, %.6f; data %s): "
                                           "bukan rumah yang boleh dilayani tanpa izin pengelola kawasan (HP nyasar / "
                                           "koordinat salah). Keluarkan dari HPDB atau perbaiki koordinatnya." % (
                                               h_["titik"], _kws.LABEL.get(h_["kind"], h_["kind"]), h_["name"] or "-",
                                               h_["lat"], h_["lon"],
                                               obs_src_ if isinstance(h_["_fid"], int) else kws_src_)))
                    except Exception as e_k:
                        _log.note(e_k)
                        kws_src_ = "kawasan terlarang tidak dicek (%s)" % str(e_k)[:60]
                    n_near_ = {"tol": sum(1 for n_ in near_ if n_["kind"] == "tol"),
                               "rel": sum(1 for n_ in near_ if n_["kind"] in ("rel", "rel_nonaktif"))}
                    parts_ = []
                    if n_k_["tol"] or n_k_["rel"]:
                        parts_.append(("Memotong jalan tol/rel", "ERROR", "%s - rute tidak boleh lewat tanpa izin "
                                       "(pindahkan rute atau lampirkan izin & metode)" % ", ".join(
                                           t_ for t_ in ("%d titik jalan tol" % n_k_["tol"] if n_k_["tol"] else "",
                                                         "%d titik rel kereta" % n_k_["rel"] if n_k_["rel"] else "") if t_)))
                    if n_k_.get("rel_nonaktif"):
                        # 3.15.8: rel non aktif = obstacle tim -> alasan reject; 3.15.56: termasuk bekas rel yang sudah
                        # dibongkar (KAI passive, lahan tetap milik KAI)
                        parts_.append(("Memotong jalur KA nonaktif (KAI passive)", "ERROR", "%d titik jalur KA nonaktif%s "
                                       "(lahan milik KAI): pindahkan rute atau lampirkan izin KAI" % (
                                           n_k_["rel_nonaktif"], (", %d di antaranya relnya sudah dibongkar" % n_k_["rel_bekas"])
                                           if n_k_.get("rel_bekas") else "")))
                    if n_k_.get("rel_cek"):
                        # 3.15.56: bekas rel yang tidak terbukti milik penyelenggara KA -> peringatan cek kepemilikan
                        parts_.append(("Melintasi bekas rel, pemilik belum terbukti KA", "WARNING",
                                       "%d titik: OSM tidak mencatat jalur ini milik KAI/penyelenggara KA (trem kota, "
                                       "operator lain, atau tanpa keterangan) - pastikan status lahannya" % n_k_["rel_cek"]))
                    if obs_hits_:
                        jn_ = {}
                        for h_ in obs_hits_:
                            jn_[h_["label"]] = jn_.get(h_["label"], 0) + 1
                        parts_.append(("Melintasi obstacle tim", "ERROR", "%s - pindahkan rute (data %s)" % (
                            ", ".join("%d titik %s" % (v_, k_) for k_, v_ in sorted(jn_.items())), obs_src_)))
                    if any(kws_n_.values()):
                        # 3.15.56: kawasan terlarang (OSM bundel + kawasan tim)
                        parts_.append(("Kawasan terlarang", "ERROR", "%s - keluarkan dari kawasan atau lampirkan izin "
                                       "pengelolanya" % ", ".join(t_ for t_ in (
                                           "jalur melintas %d titik" % kws_n_["jalur"] if kws_n_["jalur"] else "",
                                           "%d tiang baru di dalam" % kws_n_["tiang"] if kws_n_["tiang"] else "",
                                           "%d HP di dalam" % kws_n_["hp"] if kws_n_["hp"] else "") if t_)))
                    if n_k_["besar"]:
                        parts_.append(("Memotong jalan besar", "WARNING", "%d titik jalan nasional/arteri (>= 4 lajur atau "
                                       ">= 14 m): wajib izin penyelenggara jalan" % n_k_["besar"]))
                    if dijalan_:
                        parts_.append(("Tiang di badan/bahu jalan besar", "WARNING",
                                       "%d tiang baru (%s): pindahkan ke jalan "
                                       "lingkungan atau tepi luar ruang milik jalan; jalur menyusuri jalan besar +-%.0f m" % (len(dijalan_), ", ".join(
                                           names[t_["pole"]] or "-" for t_ in dijalan_[:6]), susur_m_)))
                    if seberang_:
                        parts_.append(("Drop menyeberang jalan besar", "ERROR", "%d HP hanya terjangkau tiang di seberang "
                                       "jalan besar/tol/rel: layani dari tiang di sisinya sendiri" % len(seberang_)))
                    n_rendah_ = sum(1 for x_ in xr_ if x_["kind"] == "besar" and x_.get("clr") is not None and
                                    x_["clr"] < clear_fail)
                    if n_rendah_:
                        parts_.append(("Kabel rendah di atas jalan besar", "ERROR", "%d penyeberangan < %.1f m: tiang 9 m di "
                                       "kedua sisi" % (n_rendah_, clear_fail)))
                    if n_near_["tol"] or n_near_["rel"]:
                        # 3.15.51: label disamakan dengan remarks (sejak 3.15.8 alasan reject, dulu tertulis WARNING)
                        parts_.append(("Tiang dekat tol/rel", "ERROR", "%s" % ", ".join(
                            t_ for t_ in ("%d tiang < 15 m dari jalan tol" % n_near_["tol"] if n_near_["tol"] else "",
                                          "%d tiang < 10 m dari rel" % n_near_["rel"] if n_near_["rel"] else "") if t_)))
                    notes_ = ["Info: jalan kolektor %d titik, sungai/kanal %d titik%s (izin biasa, tidak membuat CEK)"
                              % (n_k_["sedang"], n_k_["sungai"], (", bekas rel lori PG %d titik" % n_k_["rel_lori"])
                                 if n_k_.get("rel_lori") else ""),
                              "Sumber: %s. Data OSM bisa belum lengkap (ruas baru); verifikasi di citra terbaru" % src_,
                              ("Obstacle tim: %s" % obs_src_) if obs_src_ else
                              "Obstacle tim: tidak ada berkas *OBSTACLE*.kmz di folder referensi (rel/tol/kawasan dari OSM saja)",
                              "Kawasan terlarang: %s" % (kws_src_ or "tidak dicek")]
                    if not relna_ok_:
                        # 3.15.8: tidak lolos diam-diam - bagian rel nonaktif bertanda '--' (tidak dicek) dan bila tidak
                        # ada temuan lain standar 10 menjadi 'tidak dicek' (bukan OK)
                        parts_.append(("Rel KA nonaktif", None, "TIDAK DICEK - data rel nonaktif tidak bisa diunduh "
                                       "(offline/server OSM sibuk). Cek manual di citra/peta aset KAI, atau taruh file "
                                       "*REL_NONAKTIF*.kmz / *ASET_KAI*.kmz di folder data referensi"))
                    if not [p_ for p_ in parts_ if p_[1] is not None]:
                        if not relna_ok_:
                            std10 = (None, "sebagian tidak dicek: jalan tol, rel aktif, jalan besar tidak ada persilangan; "
                                     + seg_text(parts_, notes_))
                        else:
                            std10 = (True, "tidak ada persilangan jalan tol, rel kereta, atau jalan besar. " + ". ".join(notes_))
                    else:
                        std10 = (False, seg_text(parts_, notes_))
                    osm_line = ("  Persilangan (OpenStreetMap): jalan tol %d, rel kereta %d, jalan besar %d, jalan kolektor %d, "
                                "sungai %d; rel nonaktif %s, rel lori %d; tiang dekat tol %d, dekat rel %d; tiang di jalan besar %d, "
                                "drop menyeberang %d (sumber: %s)" % (
                                    n_k_["tol"], n_k_["rel"], n_k_["besar"], n_k_["sedang"], n_k_["sungai"],
                                    n_k_["rel_nonaktif"] if relna_ok_ else "tidak dicek", n_k_.get("rel_lori", 0),
                                    n_near_["tol"], n_near_["rel"], len(dijalan_), len(seberang_), src_))
                    if n_k_.get("rel_bekas"):
                        osm_line = osm_line.replace("; rel nonaktif ", "; bekas rel dibongkar %d, rel nonaktif "
                                                    % n_k_["rel_bekas"], 1)
                    if n_k_.get("rel_cek"):
                        osm_line = osm_line.replace(", rel lori ", ", bekas rel pemilik belum terbukti KA %d, rel lori "
                                                    % n_k_["rel_cek"], 1)
                    rep.append("")
                    rep.append("PERSILANGAN JALUR DENGAN JALAN TOL / REL / JALAN BESAR / SUNGAI (standar 10)")
                    rep.append(osm_line.strip())
                    # 3.15.8: label rel nonaktif/lori (dulu KeyError -> standar 10 'tidak dicek - galat' bila ada rel nonaktif)
                    lab_ = {"tol": "[ERROR] jalan tol", "rel": "[ERROR] rel kereta", "besar": "[CEK]   jalan besar",
                            "sedang": "[i]     jalan kolektor", "sungai": "[i]     sungai/kanal",
                            "rel_nonaktif": "[ERROR] rel KA nonaktif (KAI passive)", "rel_lori": "[i]     bekas rel lori PG",
                            "rel_bekas": "[ERROR] jalur KA nonaktif, rel sudah dibongkar (KAI passive, lahan KAI)",
                            "rel_cek": "[CEK]   bekas rel, pemilik belum terbukti KA"}
                    for x_ in xr_:
                        k_lab_ = "rel_lori" if x_.get("lori") else (
                            ("rel_cek" if x_.get("milik", "ka") not in ("ka", "") else
                             ("rel_bekas" if x_.get("bongkar") else "rel_nonaktif"))
                            if x_["kind"] == "rel_nonaktif" else x_["kind"])
                        rep.append("  - %s %s: rentang %s, tikor %.6f, %.6f%s" % (
                            lab_[k_lab_] + ((" [%s]" % x_["pemilik"]) if x_["kind"] == "rel_nonaktif" and
                                            x_.get("pemilik") else ""), x_["name"], x_["seg"], x_["lat"], x_["lon"],
                            " (jembatan/layang)" if (x_["bridge"] or x_["tunnel"]) else ""))
                    for n_ in near_:
                        rep.append("  - [CEK]   tiang %s %.0f m dari %s %s" % (
                            n_["pole"], n_["d"], "jalan tol" if n_["kind"] == "tol" else "rel", n_["name"]))
                    for t_ in dijalan_:
                        rep.append("  - [%s] tiang baru %s di badan/bahu jalan besar %s: %.1f m dari as (batas %.1f m), "
                                   "tikor %.6f, %.6f" % ("CEK", names[t_["pole"]] or "-", t_["name"], t_["d"], t_["batas"],
                                                        t_["lat"], t_["lon"]))
                    if sek_na_:
                        rep.append("  - [i]     %d HP menurut garis peta di seberang jalan sekunder, tetapi tidak terbukti dari denah "
                                   "bangunan (jalan < 10 m, satu sisi tanpa bangunan, atau denah tidak ada): bukan temuan" % sek_na_)
                    if seberang_:
                        rep.append("  - [ERROR] %d HP drop menyeberang jalan besar/tol/rel (tiang di sisinya sendiri tidak "
                                   "ada dalam %.0f m):" % (len(seberang_), hp_max))
                        for s_ in seberang_:
                            rep.append("      %s -> %s %.0f m, menyeberang %s%s" % (
                                s_["hp"], s_["tiang"], s_["d"], s_["name"],
                                ("; tiang sisi sendiri terdekat %s %.0f m" % s_["sisi"]) if s_.get("sisi") else ""))
            except Exception as e:
                osm_line = "  Persilangan jalan tol/rel/jalan besar (OpenStreetMap): tidak dicek - galat %s" % str(e)[:100]
                std10 = (None, "tidak dicek - galat %s" % str(e)[:100])
                _log.note(e)
        elif not seg_list:
            std10 = (None, "tidak dicek - tidak ada garis jalur kabel")
        # ===== 3.14.1: RT / RW-lingkungan HPDB vs nama wilayah cluster dan vs tetangga terdekat =====
        rtrw_seg = None
        if not kmz_only:
            try:
                ri_ = _col("NEIGHBORHOOD_NO_RT")
                wi_ = _col("HAMLET_NO_RW")
                ci_ = _col("CLUSTER_NAME")

                def _cv(i_):
                    return [(r_[i_] if i_ is not None and i_ < len(r_) else "") for r_, _p in data]
                rt_v_, rw_v_, cn_v_ = _cv(ri_), _cv(wi_), _cv(ci_)
                rows_ = [meta[k_][0] for k_ in range(len(data))]
                # pembanding resmi: nama Funnel cluster ini; bila tidak memuat nomor wilayah, nama folder cluster
                mine_ = locals().get("mine")
                if locals().get("salinan_"):
                    # 3.15.26: Funnel 'cluster ini' dipilih dari letak HP; bila koordinat HPDB disalin dari cluster lain,
                    # funnel itu milik cluster sumber salinan (JATIRAWA RW 02 -> 'RW 003 JATIRAWA'), jadi bukan pembanding RT/RW
                    catat_rtrw_ = ("  Catatan: Funnel '%s' (letak HP) tidak dipakai sebagai pembanding - koordinat HPDB disalin "
                                   "dari cluster lain" % (mine_[1] if mine_ else "-"))
                    mine_ = None
                else:
                    catat_rtrw_ = ""
                refs_ = ([("Funnel cluster ini", mine_[1])] if mine_ else []) + [("nama folder cluster",
                                                                                  cluster_label(outdir, hpdb))]
                ref_src_, ref_lab_ = next(((a_, b_) for a_, b_ in refs_ if any(_kons.area_ref(b_).values())), refs_[-1])
                mm_ = _kons.area_mismatch(ref_lab_, ref_src_, rows_, rt_v_, rw_v_, cn_v_)
                if label_mix_n:
                    # CLUSTER_NAME minoritas sudah dilaporkan sebagai CLUSTER_NAME campur: jangan dihitung dua kali
                    mm_ = [m_ for m_ in mm_ if m_["col"] != "CLUSTER_NAME" or m_["n"] * 2 >= len(data)]
                kx_, ky_ = _geo.m_per_deg(sum(p_.y() for _r, p_ in data) / max(1, len(data)))
                xy_ = [(p_.x() * kx_, p_.y() * ky_) for _r, p_ in data]
                odd_ = []
                ref_n_ = _kons.area_ref(ref_lab_)
                for col_, vals_, want_ in (("RT", rt_v_, ref_n_["RT"]), ("RW/lingkungan", rw_v_, ref_n_["RW"])):
                    grp_ = {}
                    for i_, own_, maj_, n_maj_, n_nb_ in _kons.neighbour_odd(
                            xy_, vals_, radius_m=float(qcp("rtrw_neighbour_m", 60.0))):
                        if want_ and own_ in want_ and maj_ not in want_:
                            continue        # nilai rumah ini justru sesuai nama wilayah; tetangganya yang sudah dilaporkan
                        grp_.setdefault((own_, maj_), []).append((i_, n_maj_, n_nb_))
                    for (own_, maj_), it_ in sorted(grp_.items(), key=lambda kv: -len(kv[1])):
                        odd_.append((col_, own_, maj_, it_))
                checked_ = any(_kons.area_ref(ref_lab_).values()) or any(
                    len({x_ for x_ in (_kons.parse_numbers(v_) and tuple(_kons.parse_numbers(v_)) for v_ in vs_) if x_}) > 1
                    for vs_ in (rt_v_, rw_v_))
                if mm_ or odd_:
                    rep.append("")
                    rep.append("RT / RW-LINGKUNGAN DI HPDB (pembanding: %s '%s' dan tetangga terdekat)" % (ref_src_, ref_lab_))
                    if catat_rtrw_:
                        rep.append(catat_rtrw_)
                for m_ in mm_:
                    txt_ = m_["text"] + ": cek lokasi rumah; perbaiki kolomnya di HPDB, atau keluarkan HP bila memang " \
                                        "milik wilayah/cluster lain"
                    rep.append("  [CEK] " + txt_)
                    qc.append((data[m_["idx"][0]][1], "WARN_HPDB_RT_RW_TIDAK_SESUAI", txt_, None, m_["n"], None))
                for col_, own_, maj_, it_ in odd_:
                    rr_ = [rows_[i_] for i_, _a, _b in it_]
                    txt_ = ("%d HP kolom %s = '%s' (baris %s), tetangga %s %s: rumah ini dikelilingi rumah %s %s (%d dari %d "
                            "tetangga terdekat <= %.0f m). Kemungkinan salah ketik/salin; cek lalu samakan bila memang satu "
                            "wilayah" % (len(it_), col_, own_, _kons.rows_txt(rr_), col_, maj_, col_, maj_, it_[0][1], it_[0][2],
                                         float(qcp("rtrw_neighbour_m", 60.0))))
                    rep.append("  [CEK] " + txt_)
                    qc.append((data[it_[0][0]][1], "WARN_HPDB_RT_RW_TIDAK_SESUAI", txt_, None, len(it_), None))
                # 3.15.0: nomor RT/RW di nama berkas (HPDB, KMZ, BAKP, TSSR) vs nama wilayah cluster
                fl_ar_ = [("HPDB", hpdb or ""), ("KMZ", cluster_kmz or "")]
                fl_ar_ += [("TSSR", f_) for f_ in (_tssr.find_tssr(outdir) or [])[:2]]
                fl_ar_ += [("BAKP", f_) for f_ in (_bakp.find_bakp(outdir) or [])[:2]]
                fm_ = _kons.filename_area_mismatch(ref_lab_, [f_ for f_ in fl_ar_ if f_[1]])
                if fm_:
                    txt_ = ("nomor wilayah di nama berkas berbeda dari wilayah cluster (%s '%s'): %s - berkas itu kemungkinan "
                            "milik wilayah/cluster lain yang ikut tersalin (mis. BAKP RT lain); pastikan isinya untuk wilayah "
                            "ini lalu perbaiki nama atau ganti berkasnya" % (ref_src_, ref_lab_, "; ".join(
                                "%s '%s' = %s (seharusnya %s)" % f_ for f_ in fm_)))
                    if not (mm_ or odd_):
                        rep.append("")
                        rep.append("RT / RW-LINGKUNGAN (pembanding: %s '%s')" % (ref_src_, ref_lab_))
                        if catat_rtrw_:
                            rep.append(catat_rtrw_)
                    rep.append("  [CEK] " + txt_)
                    qc.append((data[0][1], "WARN_NAMA_BERKAS_WILAYAH_BEDA", txt_, None, len(fm_), None))
                elif catat_rtrw_ and not (mm_ or odd_):
                    rep.append("")
                    rep.append("RT / RW-LINGKUNGAN (pembanding: %s '%s')" % (ref_src_, ref_lab_))
                    rep.append(catat_rtrw_)
                n_bad_ = sum(m_["n"] for m_ in mm_) + sum(len(o_[3]) for o_ in odd_)
                if fm_ and not (mm_ or odd_):
                    rtrw_seg = ("RT/RW di HPDB & nama berkas", "WARNING", "; ".join(
                        "%s bernama %s, seharusnya %s" % (f_[0], f_[2], f_[3]) for f_ in fm_[:3]))
                elif mm_ or odd_:
                    rtrw_seg = ("RT/RW di HPDB", "WARNING", "%d HP perlu dicek: %s" % (n_bad_, "; ".join(
                        ["%s '%s' %d HP, seharusnya %s" % (m_["col"], m_["value"], m_["n"], m_["expect"]) for m_ in mm_[:3]] +
                        ["%s %s di tengah rumah %s %s: %d HP" % (o_[0], o_[1], o_[0], o_[2], len(o_[3])) for o_ in odd_[:2]] +
                        ["%s bernama %s, seharusnya %s" % (f_[0], f_[2], f_[3]) for f_ in fm_[:2]])))
                elif checked_:
                    rtrw_seg = ("RT/RW di HPDB", True, "sesuai %s '%s' dan konsisten dengan tetangga" % (ref_src_, ref_lab_))
                else:
                    rtrw_seg = ("RT/RW di HPDB", None, "tidak dicek (nama cluster tidak memuat nomor RT/RW dan kolom RT/RW "
                                                       "seragam atau kosong)")
            except Exception as e:
                rep.append("  ! Cek RT/RW HPDB gagal: %s" % str(e)[:120])
                _log.note(e)
        if rtrw_seg is not None and 3 in std:
            # status standar 3 (wilayah HPDB vs FINDIM) tidak diubah; RT/RW ditulis sebagai bagian tersendiri
            # 3.15.0: temuan RT/RW membuat standar 3 [CEK] (sebelumnya status tetap '--' bila FINDIM tidak ada, sehingga
            # di laporan HTML kartu standar 3 tampil 'belum diverifikasi' dan temuan RT/RW mudah terlewat)
            ok3_ = False if rtrw_seg[1] == "WARNING" else std[3][0]
            std[3] = (ok3_, seg_text([("Kelurahan/kecamatan vs FINDIM", std[3][0], std[3][1]), rtrw_seg]))
        # ===== 3.15.49: isian task Salesforce vs data cluster (arahan pengguna 14 Des 2026) =====
        sf_res_ = None
        if not kmz_only and data:
            try:
                n_kmz_sf_ = (kmz_ev0 - len(locals().get("kmz_dupf") or ())) if kmz_ev0 else None
                sf_res_ = self._cek_salesforce(outdir, funnel_dir, cl_id, data, headers, sf_best_,
                                               locals().get("att"), mine, near, qc, rep, feedback,
                                               hp_n=(len(data), n_kmz_sf_, len(kmz_to_), to_masih_n_),
                                               pic=pic_group)
            except Exception as e:
                rep.append("  ! Cek Salesforce gagal: %s" % str(e)[:160])
                _log.note(e)
            if sf_res_ and sf_res_.get("seg") and 3 in std:
                sg_ = sf_res_["seg"]
                std[3] = (False if sg_[1] in (False, "WARNING") else std[3][0],
                          "%s | %s" % (std[3][1], seg_text([sg_])) if std[3][1] else seg_text([sg_]))
        # ===== 8. BAKP (izin warga) =====
        bk_mode = opt.get("bakp", 0)
        bres = None
        if kmz_only:
            std[8] = (None, "HPDB TIDAK ADA - BAKP tidak dicek otomatis (jumlah HP per RT/lingkungan butuh HPDB); cek manual")
            rep.append("")
            rep.append("BAKP: DILEWATI (tidak ada HPDB, mode QC KMZ saja) - tetap cek BAKP secara manual!")
        elif bk_mode == 0:
            try:
                def _maj(*names):
                    i_ = self._pick(headers, list(names), "\x00")
                    cnt_ = {}
                    for r_, _p in data:
                        v_ = r_[i_].strip() if i_ is not None and i_ < len(r_) else ""
                        if v_ and v_ != "-":
                            cnt_[v_] = cnt_.get(v_, 0) + 1
                    return max(cnt_, key=cnt_.get) if cnt_ else ""
                # nama vendor dari nama file HPDB TANPA ekstensi (dulu 'HPDB_..._83HP_AIA.xlsx' -> vendor 'AIA.xlsx')
                # 3.9.5: juga dari nama folder cluster ('..._50HP_EKSPANINDO IOH PULSAR', '... - (38HP) RPS'); review
                # Jambi Argenta 2026: HPDB tanpa akhiran vendor -> daftar periksa BAKP tertulis 'Mitra / vendor: -'
                vm = re.search(r"_\d+\s*HP[_\s]+([A-Za-z][A-Za-z.\s]*)", os.path.splitext(os.path.basename(hpdb))[0]) or \
                    re.search(r"PT[.\s_]+([A-Za-z]+)", os.path.basename(outdir.rstrip("\\/"))) or \
                    re.search(r"[_\s(]\d+\s*HP\)?[_\s]+([A-Za-z][A-Za-z._\s]*)$", os.path.basename(outdir.rstrip("\\/")))
                def _grp(*names):
                    i_ = self._pick(headers, list(names), "\x00")
                    if i_ is None:
                        return []
                    c_ = Counter((r_[i_].strip() if i_ < len(r_) else "") for r_, _p in data)
                    c_.pop("", None)
                    c_.pop("-", None)
                    return c_.most_common(8) if len(c_) > 1 or (c_ and len(data) > 0) else []
                hp_groups = []
                for lab_, cols_ in (("RT", ("NEIGHBORHOOD_NO_RT",)), ("RW/Lingkungan", ("HAMLET_NO_RW",)),
                                    ("CLUSTER_NAME", ("CLUSTER_NAME",))):
                    g_ = _grp(*cols_)
                    if g_ and len(g_) > 1:
                        hp_groups.append("%s: %s" % (lab_, ", ".join("%s = %d HP" % kv for kv in g_)))
                # 3.15.54: bila Cluster ID di nama file HPDB beda dari cluster yang dicek (HPDB_NAMA_FILE_ID_BEDA), ID
                # BAKP dicocokkan ke ID cluster yang dicek, bukan ke ID nama HPDB yang salah (dulu BAKP yang benar ikut
                # dituduh 'ID beda'). Di luar kasus itu ID tetap sama seperti sebelumnya.
                id_bk_ = cl_id
                if cl_id and hpdb and cl_id in os.path.basename(hpdb):
                    a_bk_ = cluster_id_acuan(outdir, cluster_kmz)[0]
                    if a_bk_ and a_bk_ not in os.path.basename(hpdb):
                        id_bk_ = a_bk_
                exp_bk = {"cluster_id": id_bk_, "hp_hpdb": len(data), "hp_kmz": n_kmz if kmz_hp else None,
                          "hp_groups": "; ".join(hp_groups), "shared_with": bakp_shared,
                          "cluster_name": cluster_label(outdir, hpdb),
                          "kota": _maj("CITY", "KOTA"), "kecamatan": _maj("DISTRICT", "KECAMATAN"),
                          "kelurahan": _maj("SUBDISTRICT", "KELURAHAN"),
                          "vendor": vm.group(1).replace("_", " ").strip(" .") if vm else ""}
                if att and att.get("findim") and exp_bk["kelurahan"]:
                    _st, _best, _d, _s = check_admin(att, exp_bk["kelurahan"], exp_bk["kecamatan"], exp_bk["kota"], "")
                    _ej = None
                    if _st == "BEDA_EJAAN_KELURAHAN":
                        # 3.15.32: ejaan kelurahan beda FINDIM -> diputuskan dengan data resmi Kemendagri
                        try:
                            _kp = find_kemendagri(funnel_dir)
                            _st, _best, _d, _s, _ej = arbitrase_ejaan(
                                att, load_kemendagri(_kp, att) if _kp else None, exp_bk["kelurahan"], exp_bk["kecamatan"],
                                exp_bk["kota"], "", (_st, _best, _d, _s))
                        except Exception as e_:
                            _log.note(e_)
                    # 3.15.8: baris FINDIM yang tidak konsisten tidak dipakai sebagai 'nilai seharusnya' di daftar BAKP
                    # 3.15.8: FINDIM selalu jadi acuan wilayah di daftar BAKP (dulu hanya bila HPDB beda dari FINDIM)
                    if _best and _ej == "FINDIM_SALAH":
                        exp_bk["findim"] = ("%s [nama resmi Kemendagri; FINDIM %s menulis '%s']" % (
                            nama_kel(_best["kel"]), _best["findim_ejaan"]["id"], nama_kel(_best["findim_ejaan"]["kel"])),
                            _best["findim_ejaan"]["kec"], _best["findim_ejaan"]["city"])
                    elif _best and _st != "FINDIM_TIDAK_KONSISTEN":
                        exp_bk["findim"] = (_best["kel"], _best["kec"], _best["city"])
                bres = _bakp.check_cluster(outdir, exp_bk, feedback, manual=opt.get("bakp_file") or None)
                # 3.15.8: nama berkas BAKP yang menyebut kelurahan/kecamatan LAIN di kota yang sama (menurut FINDIM)
                try:
                    # hanya bila wilayah HPDB cocok dengan FINDIM (kolom bergeser / FINDIM tidak konsisten = acuan belum
                    # pasti -> uji 23 Nov 2026: Karundang & Kampoeng Sejati salah tunjuk)
                    if bres.get("file") and att and att.get("findim") and _best and _st == "OK":
                        fn_ = adm_norm(os.path.splitext(os.path.basename(bres["file"]))[0])
                        own_ = {_best["n_kel"], _best["n_kec"]}
                        lain_ = sorted({(f_["kel"] if f_["n_kel"] in fn_ else f_["kec"])
                                        for f_ in att["findim"] if (_best["tv"] & f_["tv"])
                                        for nm_ in (f_["n_kel"], f_["n_kec"])
                                        if len(nm_) >= 5 and nm_ in fn_ and nm_ not in own_
                                        and not any(nm_ in o_ for o_ in own_)})
                        if lain_ and data:
                            qc.append((data[0][1], "WARN_BAKP_WILAYAH_LAIN_DI_NAMA_FILE",
                                       "nama file BAKP '%s' menyebut wilayah lain (%s), padahal cluster ini Kel. %s, Kec. %s "
                                       "(FINDIM): pastikan BAKP untuk kelurahan/kecamatan cluster ini - beda wilayah = reject"
                                       % (os.path.basename(bres["file"]), ", ".join(lain_[:3]), _best["kel"], _best["kec"])))
                except Exception as e_:
                    _log.note(e_)
                rep.extend(bres["lines"])
                std[8] = (bres["ok"], bres["summary"])
                warn = getattr(feedback, "pushWarning", feedback.pushInfo)
                warn("REMINDER: check the community permit document (%s) - the checklist is in the HTML report."
                     % (os.path.basename(bres["file"]) if bres["file"] else "no permit file yet!"))
                anchor = data[0][1] if data else None
                if anchor is not None:
                    for k_, o_, t_ in bres["items"]:
                        if o_ is False:
                            qc.append((anchor, k_, t_))
                        elif o_ is None:
                            qc.append((anchor, k_ if k_.startswith(("INFO_", "UNV_")) else "INFO_" + k_, t_))
            except Exception as e:
                feedback.reportError("Permit document check skipped: %s" % e, fatalError=False)
                rep.append("")
                rep.append("BAKP: cek otomatis dilewati (%s) - tetap cek BAKP secara manual!" % e)
                std[8] = (None, "cek manual BAKP (otomatis gagal: %s)" % str(e)[:60])
        else:
            std[8] = (None, "dilewati (pilihan pengguna) - tetap pastikan BAKP sudah dicek")
        # 3.15.33: rentang 50-60 m (<= 60 m = bukan reject). Kota ber-Perwal 50 m -> PERINGATAN (WARN_RENTANG_REGULASI_DAERAH,
        # remarks catatan); daerah lain -> tidak ditulis. Temuan > 60 m dan semua aturan lain tidak berubah.
        pw_ = locals().get("perwal_reg")
        qc_reg_ = []
        for it_ in qc:
            if it_[1] == "INFO_RENTANG_REGULASI":
                if not pw_:
                    continue
                ket_ = str(it_[2]).replace("(Perwal/rancangan Permen Kominfo)", "(%s)" % pw_)
                if pw_ not in ket_:
                    ket_ += " [%s]" % pw_
                it_ = (it_[0], "WARN_RENTANG_REGULASI_DAERAH", ket_ + "; peringatan, bukan alasan reject") + tuple(it_[3:])
            qc_reg_.append(it_)
        qc[:] = qc_reg_
        n_reg = sum(1 for it_ in qc if it_[1] == "WARN_RENTANG_REGULASI_DAERAH")
        lmax = max([x[0] for x in long_list] or [0])
        n_np_spans = len({(frozenset((ka, kb)), int(round(L / 2.0))) for ka, kb, L, pts in spans
                          if ka[0] == "P" and kb[0] == "P"
                          and not (kinds[ka[1]] == "existing" and kinds[kb[1]] == "existing")})   # tanpa rentang ganda
        seg9 = [("Rentang lebih dari %.0f m" % span_max, long_n == 0,
                 ("tidak ada (%d rentang dengan tiang baru dicek, diukur sepanjang jalur)" % n_np_spans) if not long_n else
                 "%d rentang; terpanjang %.1f m (%s [%s]): %s" % (
                     long_n, lmax, max(long_list)[1], max(long_list)[2],
                     ("lebih %.2f m dari batas %.0f m: tetap pelanggaran, sisipkan tiang di tengah"
                      % (lmax - span_max, span_max))
                     if lmax - span_max < hp_tol else "sisipkan tiang di tengah"))]
        if n_reg:
            # 3.15.33: hanya kota ber-Perwal 50 m - PERINGATAN, status standar 9 tetap ditentukan > 60 m
            seg9.append(("Rentang %.0f-%.0f m" % (SPAN_REG, span_max), "WARNING",
                         "%d rentang di atas batas %.0f m %s (masih <= %.0f m: peringatan, bukan alasan reject; minta "
                         "justifikasi/izin pemda atau sisipkan tiang)" % (n_reg, SPAN_REG, pw_, span_max)))
        std[9] = (long_n == 0, seg_text(seg9, ["Catatan: rentang antar-tiang existing (EP-EP) tidak dinilai"]))
        std[10] = locals().get("std10") or (None, "tidak dicek")
        # 3.15.47: HP yang lewat jalur/akses > batas (sudah dinilai ulang dengan tiang saudara 1 PIC) = alasan reject,
        # jadi standar 1 ikut gagal
        n_via_left_ = sum(1 for q_ in qc if q_[1] == "HP_JAUH_LEWAT_JALUR")
        if n_via_left_ and 1 in std:
            std[1] = (False, "%s; %d HP > %.0f m ke tiang bila diukur lewat jalur/akses" % (
                std[1][1] if std[1][0] is False else "garis lurus semua HP <= %.0f m" % hp_max, n_via_left_, hp_max))
        judul = {1: "Jarak HP ke tiang (<= %.0f m)" % hp_max, 2: "Boundary RFS / Funnel / cluster lain",
                 3: "Wilayah HPDB vs FINDIM", 4: "HP duplikat & kecocokan HPDB-KMZ",
                 5: "HP di luar boundary (Funnel & KMZ)", 6: "Status desain cluster", 7: "Bisa colo ke FDT existing",
                 8: "BAKP (izin warga)", 9: "Jarak tiang ke tiang NP (<= %.0f m)" % span_max,
                 10: "Persilangan jalan tol / rel / jalan besar"}
        if 8 in std and std[8][1]:
            # kode teknis pemeriksa BAKP (mis. 'BAKP_NOT_SUPPLIED: ...') tidak perlu tampil di ringkasan
            std[8] = (std[8][0], re.sub(r"^[A-Z][A-Z0-9_]{3,}:\s*", "", std[8][1]))
        # 3.15.0: status standar harus sama dengan temuannya di SEMUA keluaran (ringkasan teks, HTML, Word, QC_TEMUAN).
        # Audit Nov 2026: standar 1, 4, 9 tertulis [OK]/Lolos padahal memuat temuan WARNING (mis. HP jauh lewat jalur,
        # koordinat HP beda foto, rentang > batas regulasi), dan standar 2 '--' padahal ada temuan boundary. Aturan:
        # ada temuan ERROR/WARNING di suatu standar -> standar itu [CEK]; teks bagian lain (yang lolos / tidak dicek)
        # tetap ditulis. Standar 7 dikecualikan (status False-nya berarti 'perlu FDT baru', keputusan perencanaan).
        n_std_ = {}
        for it_ in qc:
            if qc_severity(it_[1]) in ("ERROR", "WARNING"):
                k_ = qc_label(it_[1])[0]
                n_std_[k_] = n_std_.get(k_, 0) + 1
        for k_, n_ in n_std_.items():
            if k_ in std and k_ != 7 and std[k_][0] is not False:
                was_ = "syarat utama lolos" if std[k_][0] is True else "sebagian tidak dicek"
                std[k_] = (False, "%s | Temuan terkait [CEK]: %d titik perlu diperbaiki/ditinjau (%s; rinciannya di daftar "
                                  "temuan)" % (std[k_][1], n_, was_))
        summ = ["RINGKASAN STANDAR REVIEW STRAND",
                "  Arti status: [OK] lolos | [CEK] ada temuan, perbaiki atau tinjau | [--] tidak dicek otomatis (alasan ditulis)."
                " Standar yang berisi beberapa bagian menulis status tiap bagian, jadi terlihat bagian mana yang membuat [CEK]."]
        for k in range(1, 11):
            ok, txt = std.get(k, (None, "-"))
            summ.append("  %d. %-30s [%s] %s" % (k, judul[k], {True: "OK", False: "CEK", None: "--"}[ok], txt))
        summ.append("  Kabel rendah tengah bentang (info): %d < %.1f m; %d antara %.1f-%.1f m (tinjau bila melintang jalan)"
                    % (clear_n, clear_fail, clear_rev, clear_fail, clear_road))
        summ.append("  Efisiensi (info): NP bisa dihapus %d, ujung jalur tanpa HP %d | Profil %s (%s)" % (
            len(removable), loops, opt["prof"]["key"], opt["prof"]["src"]))
        if ignored:
            summ.append("  Diabaikan sesuai aturan: " + "; ".join("%s: %d" % kv for kv in sorted(ignored.items())))
        def _kt(t_):
            # tanpa HPDB tidak ada 'baris HPDB': nomor yang tertulis = urutan titik HP di KMZ. Panjang teks tidak bertambah
            # (batas remarks 255 karakter tetap terjaga).
            t_ = re.sub(r"\(baris (\d+) HPDB\)", r"(titik KMZ \1)", str(t_))
            t_ = t_.replace("HPDB baris", "titik KMZ").replace("baris HPDB", "titik KMZ")
            return re.sub(r"\bbaris\b", "titik", t_)
        if kmz_only:
            summ.insert(1, "  !! PERINGATAN: TANPA HPDB - hanya QC KMZ. Standar 3, 4 (HPDB vs KMZ) dan 8 tidak dicek; "
                           "bukan review lengkap.")
        # ===== 3.15.29: HPDB perbaikan (dulu alat terpisah 'Cek & Perbaiki HPDB') - satu paket dengan Survey QC =====
        # Hanya bila ada temuan template/wilayah HPDB. Berkas asli vendor tidak diubah; perbaikan yang PASTI benar saja
        # (susunan 42 kolom, nama sheet HP MANAGEMENT, tulisan wilayah FINDIM); sisanya dicatat sebagai perlu manual.
        tpl_kinds_ = ("HPDB_HEADER_TIDAK_SESUAI", "HPDB_SHEET_TIDAK_SESUAI", "HPDB_ISIAN_WAJIB_SALAH",
                      "HPDB_WILAYAH_BEDA_FINDIM", "HPDB_KODE_POS_BEDA_FINDIM", "HPDB_ISI_DI_LUAR_TABEL")
        if not kmz_only and hpdb and str(hpdb).lower().endswith((".xlsx", ".xlsm")) and \
                any(it_[1] in tpl_kinds_ for it_ in qc):
            try:
                from . import hpdb_alat as _hal
                att_h_ = locals().get("att") or {}
                mst_ = _hal.load_master(_hal.find_template(funnel_dir)) if funnel_dir else None
                fx_ = _hal.check_cluster(os.path.dirname(hpdb), att_h_, fix_dir=os.path.join(inp, "HPDB_PERBAIKAN"),
                                         master=mst_)
                if fx_.get("out"):
                    rep.append("")
                    rep.append("HPDB PERBAIKAN (otomatis, berkas asli vendor tidak diubah): %s" % fx_["out"])
                    rep.append("  diubah otomatis: %d hal; perlu diperbaiki manual: %d hal%s" % (
                        len(fx_.get("ubah") or []), len(fx_.get("manual") or []),
                        "" if fx_.get("siap") else " (lihat sheet catatan di berkas itu)"))
                    feedback.pushInfo("Corrected HPDB written: %s" % fx_["out"])
            except Exception as e:
                _log.note(e)
                rep.append("  ! HPDB perbaikan tidak dibuat: %s" % str(e)[:160])
        # ===== Remarks review otomatis (<= 255 karakter, nomor baris HPDB asli) =====
        rmk = None
        try:
            fl_ = []
            seen_h = set()
            for it_ in qc:
                k_ = it_[1]
                d_ = {"kind": k_, "sev": qc_severity(k_), "ket": it_[2], "val": it_[4] if len(it_) > 4 else None,
                      "lim": it_[5] if len(it_) > 5 else None}
                if k_ in rem_hints and k_ not in seen_h:
                    seen_h.add(k_)
                    d_["hint"] = rem_hints[k_][0]
                    for h_ in rem_hints[k_][1:]:
                        fl_.append({"kind": k_, "sev": d_["sev"], "ket": "", "val": None, "lim": None, "hint": h_})
                fl_.append(d_)
            # remarks.build sudah mendukung findim_stale sejak 3.6 tetapi belum pernah diisi: ID cluster baru yang belum ada
            # di FINDIM usang (Pematangsiantar 2026: FINDIM 9 Nov 2022, 1455 hari) ikut jadi alasan reject
            rmk = _remarks.build(fl_, rowmap=hid_row, findim_stale=findim_stale_, route=route_int)
            if locals().get("pesan_mitra_"):
                # 3.15.76: remarks yang akan keluar bila semua jawaban <= batas / ada yang > batas (dipakai kotak jawaban di HTML)
                try:
                    dsr_ = [f_ for f_ in fl_ if f_["kind"] != "WARN_HP_ARAH_DROP"]
                    jauh_ = [dict(f_, kind="HP_DROP_KONFIRMASI_JAUH", sev=qc_severity("HP_DROP_KONFIRMASI_JAUH"))
                             for f_ in fl_ if f_["kind"] == "WARN_HP_ARAH_DROP"]
                    for nm_v_, fl_v_ in (("aman", dsr_), ("jauh", dsr_ + jauh_)):
                        rv_ = _remarks.build(fl_v_, rowmap=hid_row, findim_stale=findim_stale_, route=route_int, style="sederhana")
                        pesan_mitra_[nm_v_] = [rv_["status"], rv_["text"]]
                except Exception as e_pm:
                    _log.note(e_pm)
            try:      # 3.15.3: kode alasan reject (sama untuk gaya rinci & sederhana) untuk penanda di HTML/Word
                rmk["blocking"] = sorted({getattr(p_, "key", "") for p_ in _remarks.phrases(
                    fl_, hid_row, findim_stale_, route_int)[0] if p_[1]} - {""})
            except Exception as _e:
                _log.note(_e)
            alasan_ = []
            try:      # 3.15.29: alasan reject terstruktur untuk ringkasan reject 1 halaman (Word & HTML)
                alasan_ = _remarks.alasan_reject(fl_, hid_row, findim_stale_, route_int)
            except Exception as _e:
                _log.note(_e)
            if kmz_only:
                rmk["text"] = _kt(rmk["text"])
                rmk["length"] = len(rmk["text"])
                rmk["notes"] = [_kt(n_) for n_ in rmk["notes"]]
                rmk["dropped"] = [_kt(n_) for n_ in rmk["dropped"]]
                rmk["notes"].insert(0, "TANPA HPDB: QC hanya dari KMZ (cek HPDB vs KMZ, ID/alamat, FINDIM, BAKP dilewati); "
                                       "nomor 'titik' = urutan titik HP di folder HP KMZ")
            # 3.14.0: remarks SEDERHANA (bawaan) - kalimat pendek tanpa angka; versi rinci disimpan untuk pemeriksa
            if opt.get("remark_style", "sederhana") == "sederhana":
                rs_ = _remarks.build(fl_, rowmap=hid_row, findim_stale=findim_stale_, route=route_int, style="sederhana")
                rs_["notes"] = rmk["notes"]
                rs_["dropped"] = rmk["dropped"]
                rs_["rinci"] = rmk["text"]
                rs_["blocking"] = rmk.get("blocking") or rs_.get("blocking") or []
                rmk = rs_
            if kmz_only:
                for a_ in alasan_:
                    a_["judul"], a_["rincian"] = _kt(a_["judul"]), _kt(a_["rincian"])
            rmk["alasan"] = alasan_ if rmk.get("status") == "REJECT" else []
            # 3.14.0: jenis data dinilai otomatis - 1 PIC/berdampingan atau cluster mandiri
            if pic_group:
                rmk["jenis"] = "1 PIC / berdampingan dengan %s" % ", ".join(
                    "%s (%s)" % (g_["label"], "satu jaringan" if g_["one_net"] else "berdampingan") for g_ in pic_group)
            else:
                rmk["jenis"] = "cluster mandiri (tidak terdeteksi 1 PIC / berdampingan dengan cluster lain di folder ini)"
            summ.append("  REMARKS (%s, %d karakter): %s" % (rmk["status"], rmk["length"], rmk["text"]))
            summ.append("    jenis data (otomatis): %s" % rmk["jenis"])
            if rmk.get("rinci") and rmk["rinci"] != rmk["text"]:
                summ.append("    rincian: %s" % rmk["rinci"])
            for n_ in rmk["notes"]:
                summ.append("    catatan: %s" % n_)
            if rmk["dropped"]:
                summ.append("    tidak muat 255 karakter: %s" % "; ".join(rmk["dropped"]))
            if pic_group:
                summ.append("    1 PIC / jaringan bersama: %s -> review bersama" % "; ".join(
                    "%s (%s)" % (g_["label"], "satu jaringan" if g_["one_net"] else "kemungkinan") for g_ in pic_group))
            # 3.15.55: bila Cluster ID di nama HPDB salah (HPDB_NAMA_FILE_ID_BEDA), kepala REMARKS menulis ID cluster
            # yang sebenarnya dicek, bukan ID dari nama HPDB yang salah
            id_tampil_ = next((q_[5] for q_ in qc if q_[1] == "HPDB_NAMA_FILE_ID_BEDA" and len(q_) > 5 and q_[5]), cl_id)
            with open(outp("REMARKS.txt"), "w", encoding="utf-8") as fh_:
                fh_.write("Cluster : %s\nID      : %s\nStatus  : %s\nPanjang : %d karakter (maks 255)\n\n%s\n\n" % (
                    cluster_label(outdir, hpdb), id_tampil_ or "-", rmk["status"], rmk["length"], rmk["text"]))
                fh_.write("Jenis data (dinilai otomatis): %s\n\n" % rmk["jenis"])
                if rmk.get("rinci") and rmk["rinci"] != rmk["text"]:
                    fh_.write("Rincian untuk pemeriksa (baris, jarak, nilai):\n%s\n\n" % rmk["rinci"])
                if rmk["notes"]:
                    fh_.write("Catatan (bukan alasan reject):\n" + "".join("- %s\n" % n_ for n_ in rmk["notes"]) + "\n")
                if rmk["dropped"]:
                    fh_.write("Temuan lain yang tidak muat:\n" + "".join("- %s\n" % n_ for n_ in rmk["dropped"]) + "\n")
                if pic_group:
                    fh_.write("1 PIC desain / jaringan bersama:\n" + "".join(
                        "- %s: %s\n" % (g_["label"], "; ".join(g_["signals"])) for g_ in pic_group) + "\n")
                fh_.write("BAKP tetap WAJIB dicek manual (isian Cluster ID, homepass per RT/lingkungan, tanda tangan & "
                          "stempel basah, kompensasi).\nDibuat %s v%s.\n" % (__product__, __version__))
        except Exception as e:
            feedback.reportError("Automatic remarks not created: %s" % e, fatalError=False)
        summ.append("")

        id_lap_ = next((q_[5] for q_ in qc if q_[1] == "HPDB_NAMA_FILE_ID_BEDA" and len(q_) > 5 and q_[5]), cl_id)  # 3.15.55
        head = ["LAPORAN INPUT DESAIN OTOMATIS APD",
                "Alat    : %s v%s (c) %s, integritas %s" % (__product__, __version__, __author__, integrity_status()),
                "Cluster : %s  (kode %s%s)" % (
                    cluster_label(outdir, hpdb), kode, ", ID %s" % id_lap_ if id_lap_ else ""),
                "Dibuat  : %s" % _dt.datetime.now().strftime("%d-%m-%Y %H:%M"),
                "HPDB    : %s" % (hpdb or "TIDAK ADA - QC KMZ saja (cek berbasis HPDB dilewati, bukan input desain)"),
                "Tiang   : %s" % pole_path, "Jalur   : %s" % road_path,
                "Snap    : %.1f m, perilaku: prefer aligning nodes, don't insert new vertices" % snap_m,
                "Input   : Roads=%s, cutting points=%s, Homepass=%s" % (
                    os.path.basename(roads_path), os.path.basename(pole_out), os.path.basename(hp_path)), ""]
        # 3.15.8: berkas yang namanya tanpa kata kunci (salah ketik / diganti) dan dikenali dari ISINYA disebut jelas
        try:
            by_content_ = []
            if hpdb and not _kenali.name_is_hpdb(os.path.basename(hpdb)):
                pf_ = _kenali.sheet_profile(hpdb)
                by_content_.append("HPDB '%s' (%s)" % (os.path.basename(hpdb), pf_.get("reason") or "kolom koordinat HP"))
            if cluster_kmz and not re.search(r"KMZ|SURVE|CLUSTER|\d{9,12}", os.path.basename(cluster_kmz), re.IGNORECASE):
                by_content_.append("KMZ '%s' (%s)" % (os.path.basename(cluster_kmz),
                                                      _kenali.kmz_profile(cluster_kmz).get("reason", "")))
            for t_ in (_tssr.find_tssr(outdir) or [])[:2]:
                if not _tssr.TSSR_RX.search(os.path.basename(t_)):
                    by_content_.append("TSSR '%s' (teks dokumen memuat TSSR/Site Survey)" % os.path.relpath(t_, outdir))
            asal_ = _arsip.origin(outdir)
            if asal_:
                head.insert(len(head) - 1, "Bahan dari arsip (diekstrak otomatis oleh Seranta): " + asal_)
            if by_content_:
                head.insert(len(head) - 1, "Dikenali dari ISI berkas (nama tanpa kata kunci): " + "; ".join(by_content_))
        except Exception as e:
            _log.note(e)
        if kmz_only:
            qc[:] = [(it_[0], it_[1], _kt(it_[2])) + tuple(it_[3:]) for it_ in qc]
            rep[:] = [_kt(x_) for x_ in rep]
            summ[:] = [_kt(x_) for x_ in summ]
        # ===== Temuan QC: satu Shapefile per kategori (folder QC) + gabungan + KMZ =====
        qc_map, qc_cats = self._write_qc(qc, inp, outp, kode, context, feedback)
        try:
            if kmz_only:
                rep.append("")
                rep.append("MANIFEST INPUT DESAIN OTOMATIS: tidak dibuat (tanpa HPDB, hasil ini bukan input desain)")
                raise _SkipManifest()
            # 3.15.8: HP.shp harus lengkap sebelum manifest dihitung. Jalan pertama skrip standalone (review Jambi
            # 20-11-2026) kehilangan .shx/.prj/.cpg setelah _write lolos -> manifest BELUM TERVERIFIKASI. Bila ada bagian
            # yang hilang, HP.shp ditulis ulang dari layer HP di memori (isi sama).
            fix_ = self._pulihkan_shp(hp, hp_path, context, feedback)
            if fix_:
                rep.append("")
                rep.append("  ! %s" % fix_)
            man = self._write_manifest(outp("manifest_input.json"), kode, cl_id, hpdb, headers, (ilon, ilat, iid), data,
                                       hp_path, hp_csv, roads_path, pole_out, qprof, opt)
            feedback.pushInfo("Input manifest: %s (%s)" % (os.path.basename(man[0]), man[1]))
            rep.append("")
            rep.append("MANIFEST INPUT DESAIN OTOMATIS: %s -> %s" % (os.path.basename(man[0]), man[1]))
            for line_ in man[2]:
                rep.append("  " + line_)
        except _SkipManifest:
            pass
        except Exception as e:
            feedback.reportError("manifest_input.json not written: %s" % e, fatalError=False)
        qc_path = outp("QC_TEMUAN.kmz")
        refs = ref_summary(funnel_dir) if funnel_dir else []
        head.append("DATA REFERENSI : %s" % (funnel_dir or "TIDAK ADA (isian 2 kosong, tidak ditemukan otomatis)"))
        for lab, fl in refs:
            head.append("  [%s] %-14s %s" % ("v" if fl else "x", lab, ", ".join(fl) if fl else "tidak ada"))
        if not funnel_dir or not refs or not refs[0][1]:
            head.append("  -> Tanpa file *FUNNEL* standar 2 & 5 tidak dicek. Salin folder referensi tim dan pilih di isian 2.")
        head.append("")
        lap = outp("LAPORAN_INPUT.txt")
        with open(lap, "w", encoding="utf-8") as fh:
            fh.write("\n".join(head + summ + rep) + "\n")
        for line in head + summ + rep:
            feedback.pushInfo(line)
        feedback.pushInfo("")
        feedback.pushInfo("Report saved in: %s" % lap)
        lap_html = outp("RINGKASAN_QC.html")
        fid_map, snaps_uri, word_name, map_html = {}, {}, None, ""
        try:
            fid_map = qc_fid_map(qc)
            feedback.setProgressText("Finding map pictures and Word report")
            # atribut HP dari HPDB (kolom terisi saja) untuk panel detail peta interaktif
            hp_attrs = []
            pri_ = ("ID", "HOMEPASS_ID", "HOMEPASS_ADDRESS_PREFIX", "HOMEPASS_ADDRESS", "HOMEPASS_HOUSE_NUMBER", "HOMEPASS_ADDRESS_BLOCK",
                    "NEIGHBORHOOD_NO_RT", "HAMLET_NO_RW", "CLUSTER_NAME", "SUBDISTRICT", "DISTRICT", "CITY", "BUILDING_TYPE",
                    "HOMEPASS_STATUS", "HOMEPASS_RFSDATE", "HOMEPASS_LATITUDE", "HOMEPASS_LONGITUDE")
            ordr_ = sorted(range(len(headers)), key=lambda k_: (pri_.index(str(headers[k_]).upper())
                                                                 if str(headers[k_]).upper() in pri_ else 99, k_))
            for r_, _p in data:
                a_ = {}
                for k_ in ordr_:
                    v_ = r_[k_] if k_ < len(r_) else ""
                    if str(v_).strip() in ("", "-", "None"):
                        continue
                    if "DATE" in str(headers[k_]).upper() and re.match(r"^\d{5}(\.0+)?$", str(v_).strip()):
                        try:      # tanggal serial Excel -> dd-mm-yyyy
                            v_ = (_dt.date(1899, 12, 30) + _dt.timedelta(days=int(float(v_)))).strftime("%d-%m-%Y")
                        except (ValueError, OverflowError):
                            pass
                    a_[headers[k_]] = v_
                hp_attrs.append(a_)
            hp_rows = {meta[k_][0]: (hp_attrs[k_] if k_ < len(hp_attrs) else {}) for k_ in range(len(data))}
            src_ = {"HPDB": os.path.basename(hpdb or "") or ("TIDAK ADA - QC KMZ saja" if kmz_only else ""), "KMZ cluster": os.path.basename(cluster_kmz or pole_path or ""),
                    "Profil": "%s (versi aturan %s)" % (qprof.get("profile_id"), qprof.get("rule_version")),
                    "Alat": "%s v%s" % (__product__, __version__), "Dibuat": _dt.datetime.now().strftime("%d-%m-%Y %H:%M")}
            word_name, snaps_uri, map_data = self._qc_word(
                qc, outp, inp, kode, cluster_label(outdir, hpdb), std, judul, poles, names, kinds,
                locals().get("hp_xy") or [], segs, own_bnd, [f["poly"] for f in (locals().get("own_f") or [])], feedback,
                hp_attrs=hp_attrs, heights=heights, hp_rows=hp_rows, src=src_, others=cross_scene, remarks=rmk)
            from . import mapview as _mv
            map_html = _mv.block(map_data, "Peta temuan QC survei")
        except Exception as e:
            feedback.reportError("Finding pictures / Word report / map not created: %s" % e, fatalError=False)
        # 3.15.16: paket Google Earth satu klik dari HTML: Funnel existing + new city (terbaru, +-1 km, tertanam), KMZ cluster
        # (dan KMZ cluster saudara 1 PIC) lewat NetworkLink ke file aslinya, file Funnel lengkap & QC_TEMUAN (belum dicentang).
        # Hanya tampilan; gagal = catatan saja.
        ge_href = None
        try:
            sib_kmz_ = []
            for g_ in (pic_group or []):
                d_ = g_.get("dir")
                if d_ and os.path.isdir(d_):
                    c_ = kmz_candidates(d_)
                    if c_:          # kmz_candidates mengembalikan nama file (relatif terhadap folder)
                        sib_kmz_.append((g_["label"], c_[0] if os.path.isabs(c_[0]) else os.path.join(d_, c_[0])))
            xy_ = locals().get("hp_xy") or []
            ctr_ = ((sum(h[0] for h in xy_) / len(xy_), sum(h[1] for h in xy_) / len(xy_)) if xy_ else None)
            ge_path = outp("GOOGLE_EARTH.kml")
            write_ge_paket(ge_path, cluster_label(outdir, hpdb), ctr_, locals().get("near") or [], funnel_files,
                           cluster_kmz, sib_kmz_, outp("QC_TEMUAN.kmz"))
            ge_href = _file_uri(ge_path)
            feedback.pushInfo("Google Earth package: %s (+%d sibling KMZ of the one-PIC group)" % (
                os.path.basename(ge_path), len(sib_kmz_)))
        except Exception as e:
            feedback.reportError("Google Earth package not created (results are unaffected): %s" % str(e)[:300],
                                 fatalError=False)
        try:
            _report_html.build(
                lap_html,
                {"product": __product__, "version": __version__, "author": __author__,
                 "cluster": cluster_label(outdir, hpdb), "kode": kode, "cl_id": cl_id,
                 "date": _dt.datetime.now().strftime("%d-%m-%Y %H:%M"),
                 "profile": "%s (%s)" % (opt["prof"]["name"], opt["prof"]["src"]),
                 "ref_dir": funnel_dir, "refs": refs, "qc_counts": qc_counts(qc), "qc_by_std": qc_by_std(qc),
                 "qc_profile_id": qprof.get("profile_id"), "rule_version": qprof.get("rule_version"),
                 "fid_map": fid_map, "snaps": snaps_uri, "word": word_name, "ge": ge_href, "map_html": map_html, "remarks": rmk,
                 "pesan_mitra": locals().get("pesan_mitra_"),
                 "evidence": (map_data or {}).get("EV", {}) if "map_data" in locals() else {},
                 "qc_params": [(k, e.get("v"), e.get("unit"), _qc.DASAR_LABEL.get(e.get("dasar"), e.get("dasar")),
                                e.get("sumber"), e.get("status")) for k, e in qprof["params"].items()
                               if k in ("span_max_m", "span_reg_m", "hp_pole_max_m", "clear_road_m", "sag_pct", "dup_near_m",
                                        "edge_tol_m", "bend_info_deg", "bend_warn_deg", "pole_on_line_m", "colo_radius_m",
                                        "fat_max_hp", "fdt_max_premises", "fdt_max_spl")]},
                std, judul, summ[1 + len(judul):], bres,
                [("Roads", os.path.basename(roads_path)), ("Cutting points (tiang)", os.path.basename(pole_out)),
                 ("Homepass (titik KMZ, TANPA HPDB - bukan input desain)" if kmz_only else "Homepass",
                  os.path.basename(hp_path))]
                + ([] if kmz_only else
                   [("Homepass CSV (Comma Delimited)", os.path.basename(outp("HP.csv"))),
                    ("Manifest impor (cek siap impor + SHA-256)", os.path.basename(outp("manifest_input.json")))])
                + [("Laporan teks", os.path.basename(lap))]
                + ([("Temuan QC (QGIS)", os.path.basename(qc_map))] if qc_map else []),
                "\n".join(head + summ + rep))
            feedback.pushInfo("HTML summary: %s" % lap_html)
        except Exception as e:
            feedback.reportError("HTML summary not created: %s" % e, fatalError=False)
            lap_html = lap

        if workdir:
            import shutil
            dst = os.path.join(workdir, os.path.basename(inp))   # tiap cluster subfolder sendiri
            os.makedirs(dst, exist_ok=True)
            for fn in os.listdir(inp):
                if os.path.isfile(os.path.join(inp, fn)):
                    shutil.copy2(os.path.join(inp, fn), os.path.join(dst, fn))
            feedback.pushInfo("Also copied to: %s" % dst)

        grp = kode if opt["naming"] == 0 else os.path.basename(outdir.rstrip("\\/"))
        loads = [(hp_path, "HP"), (roads_path, "ROADS"), (pole_map or pole_out, "POLE")]
        if show:
            loads.insert(0, (fun_path, "FUNNEL_SEKITAR"))
        for cpath_, cname_, cn_ in qc_cats:          # satu layer per kategori temuan (sub-grup "QC TEMUAN")
            loads.append((cpath_, "QC " + cname_))
        if not qc_cats and qc_map:
            loads.append((qc_map, "QC_TEMUAN"))
        loads.extend(colo_layers)
        # 3.15.16: isi KMZ cluster ikut dimuat (titik/garis/poligon) di grup cluster ini, di bawah layer analisis, agar
        # pengguna tidak perlu membuka KMZ cluster sendiri. Hanya tampilan; gagal = catatan saja.
        kmz_title_ = {}
        if cluster_kmz and os.path.isfile(cluster_kmz):
            try:
                for uri_, ln_ in self._write_kmz_view(cluster_kmz, outp("KMZ_CLUSTER.gpkg"), context):
                    kmz_title_[ln_] = "KMZ %s (%s)" % (os.path.splitext(os.path.basename(cluster_kmz))[0][:60],
                                                       {"KMZ_TITIK": "titik", "KMZ_GARIS": "garis"}.get(ln_, "poligon"))
                    loads.append((uri_, ln_))
            except Exception as e:
                feedback.reportError("Cluster KMZ layer not written (results are unaffected): %s" % str(e)[:300],
                                     fatalError=False)
        # Muat layer lewat mekanisme resmi Processing (aman, dijalankan QGIS di thread utama).
        for k, (pth, nm) in enumerate(loads):
            try:
                det = QgsProcessingContext.LayerDetails("%s %s" % (grp, nm), context.project(), nm)
                try:
                    det.groupName = grp            # QGIS 3.32+: satu grup per cluster
                    det.layerSortKey = k
                except Exception as _e:
                    _log.note(_e)
                if nm.startswith("QC") and pth.endswith(".shp"):
                    pp = QcStyler(grp, nm[3:] if nm.startswith("QC ") else nm)
                    _KEEP_ALIVE.append(pp)
                    det.setPostProcessor(pp)
                if nm == "POLE" and pth.endswith(".gpkg"):
                    pp = PoleStyler()
                    _KEEP_ALIVE.append(pp)
                    det.setPostProcessor(pp)
                if nm == "FUNNEL_SEKITAR":
                    pp = FunnelStyler("FUNNEL +-1 km: %s" % " + ".join(
                        os.path.splitext(os.path.basename(f_))[0] for f_ in funnel_files) if funnel_files else None)
                    _KEEP_ALIVE.append(pp)
                    det.setPostProcessor(pp)
                if nm in kmz_title_:
                    pp = KmzStyler(kmz_title_[nm])
                    _KEEP_ALIVE.append(pp)
                    det.setPostProcessor(pp)
                if nm == "FDT_SEKITAR":
                    pp = FdtStyler()
                    _KEEP_ALIVE.append(pp)
                    det.setPostProcessor(pp)
                # 3.15.8: GeoPackage (SQLite) tidak bisa dibuka QGIS lewat awalan path panjang '\\?\'; nama keluaran
                # Seranta sudah dipendekkan (< 260 karakter), jadi awalan dibuang saat layer dimuat
                if pth.startswith("\\\\?\\") and len(pth.split("|")[0]) - 4 < 260:
                    pth = pth[4:]
                context.addLayerToLoadOnCompletion(pth, det)
            except Exception as e:
                feedback.reportError("Layer %s not loaded automatically (the file is still there): %s" % (nm, e), fatalError=False)
            self._to_load.append((pth, nm, grp))
        feedback.setProgress(100)
        n_cek = sum(1 for it in qc if not it[1].startswith("INFO"))
        b8 = std.get(8, (None, ""))
        # data ringkas untuk laporan HTML gabungan (grup 1 PIC / batch): standar 1-9 dan temuan ber-ID yang sama dengan
        # laporan per cluster (F-0001..)
        std_rows_ = []
        for k_ in range(1, 11):
            ok_, txt_ = std.get(k_, (None, "-"))
            std_rows_.append((k_, judul[k_], ok_, _kt(txt_) if kmz_only else str(txt_)))
        find_ = []
        try:
            items_, order_ = qc_order(qc)
            for n_, i_ in enumerate(order_, 1):
                it_ = items_[i_]
                no_, lab_ = qc_label(it_[1])
                find_.append({"fid": "F-%04d" % n_, "kind": it_[1], "sev": qc_severity(it_[1]), "std": no_,
                              "label": lab_, "ket": _short(it_[2], 400),
                              "lon": round(it_[0].x(), 7), "lat": round(it_[0].y(), 7)})
        except Exception as e:
            _log.note(e)
        return {"inp": inp, "kode": kode, "hp": len(data), "poles": len(poles), "laporan": lap_html,
                "remarks": rmk, "cl_id": cl_id, "label": cluster_label(outdir, hpdb), "salesforce": sf_res_,
                "std_rows": std_rows_, "findings": find_, "kmz_only": kmz_only,
                "word": os.path.join(inp, word_name) if word_name and not os.path.isabs(str(word_name)) else word_name,
                "pic": [g_["label"] for g_ in pic_group], "dir": outdir,
                "pic_info": [{"dir": g_.get("dir"), "label": g_["label"], "one_net": g_["one_net"],
                              "signals": g_["signals"], "shared": g_.get("shared") or [], "n_hp": g_.get("n_hp"),
                              "overlap": g_.get("overlap"), "gap_m": g_.get("gap_m"), "route_m": g_.get("route_m", 0),
                              "pole_kinds": g_.get("pole_kinds") or [], "same_bakp": g_.get("same_bakp", False),
                              "same_tssr": g_.get("same_tssr", False)}
                             for g_ in pic_group],
                # 3.10.0: bahan rekap grup & strand (wilayah induk): sidik dokumen, funnel, colo, HP TSSR, label HPDB
                "bakp_sha": bakp_sha(outdir) if not kmz_only else "", "tssr_sha": tssr_sha(outdir) if not kmz_only else "",
                "tssr_hp": tssr_hp_, "tssr_shared": list(tssr_shared),
                "funnel": (_nmf(mine[1], mine[4]) or "") if locals().get("mine") else "",
                "colo_info": ({"code": rec["code"], "d_entry": round(rec["d_entry"]), "spare": rec["spare"],
                               "hp_total": rec["hp_total"]} if rec else None),
                "label_mix": label_mix_n,
                "hp_cover_sib": hp_cover_sib[0], "node_sib": node_span_sib[0], "span_sib": node_span_sib[1], "funnel_key": _kunci_nama(mine[1], mine[4]) if locals().get("mine") else "",
                "commercial": (lambda c_: Counter(r_[c_].strip() for r_, _p in data if c_ < len(r_) and r_[c_].strip()
                                                  not in ("", "-")).most_common(1)[0][0]
                               if c_ is not None and data else "")(_col("CLUSTER_COMMERCIAL_NAME")) if not kmz_only else "",
                "bakp": {True: "OK", False: "CEK", None: "--"}[b8[0]],
                "qc": "%d+%di" % (n_cek, len(qc) - n_cek),
                "colo": rec["code"] if rec else ("FDT baru" if std.get(7, (None,))[0] is False else "-")}

    def postProcessAlgorithm(self, context, feedback):
        # Layer dimuat oleh QGIS dari daftar addLayerToLoadOnCompletion (lihat _run_cluster).
        pth = getattr(self, "_open_path", None)
        if pth and os.path.exists(pth):
            try:
                from qgis.PyQt.QtCore import QUrl
                from qgis.PyQt.QtGui import QDesktopServices
                # 3.15.8: tanpa awalan path panjang '\\?\' (peramban tidak mengenalnya; nama keluaran sudah pendek)
                QDesktopServices.openUrl(QUrl.fromLocalFile(pth[4:] if pth.startswith("\\\\?\\") else pth))
            except Exception as _e:
                _log.note(_e)
        return {}
