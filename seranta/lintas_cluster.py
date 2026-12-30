# -*- coding: utf-8 -*-
"""
Seranta - FTTH Design Assistant
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later.

QC LINTAS CLUSTER (cluster saudara)
-----------------------------------
Satu wilayah survei (mis. satu Funnel induk "RT 023 PASIR PUTIH") sering dipecah menjadi beberapa sub-cluster yang
disurvei dan diserahkan terpisah (RT 05, RT 22, RT 23, ...). Pemeriksaan per cluster tidak bisa melihat bahwa:
  1. rumah yang sama tercatat di dua cluster (HP duplikat lintas cluster: titik HPDB/KMZ disalin ke dua cluster);
  2. HP cluster ini masuk ke BOUNDARY cluster saudara;
  3. BOUNDARY dua cluster saling tumpang tindih;
  4. ID cluster yang sama dipakai di nama file dua cluster berbeda.
Pemeriksaan Funnel tidak menolong, karena semua sub-cluster berada di dalam SATU poligon Funnel induk yang sama.

Modul ini murni Python (tanpa QGIS) agar bisa diuji otomatis. Pembaca XLSX dan pencari file HPDB/KMZ disuntikkan
dari buat_input_desain (read_xlsx, find_hpdb, find_kmz, hpdb_candidates, kode_wilayah, cluster_label).

Dasar ambang (lihat DASAR_ATURAN.md):
  * koordinat sama <= 0,5 m = satu titik yang disalin (ERROR, sama dengan aturan duplikat di dalam cluster);
  * nomor rumah/nama titik sama dalam <= 15 m = rumah yang sama (GPS ponsel 4,9 m langit terbuka, GPS.gov;
    7-13 m di permukiman, Merry & Bettinger PLOS ONE 2019) -> ERROR;
  * 0,5-5 m dengan nomor rumah kosong = kemungkinan duplikat (INFO); 3.15.60: deret >= 3 pasangan <= 3 m = ERROR;
  * HP > 10 m di dalam BOUNDARY cluster saudara = ERROR; <= 10 m = INFO tepi (garis BOUNDARY digambar tangan).
"""
import io
import math
import os
import re
import zipfile
try:
    from . import xml_toleran as _xt   # 3.15.34: KML dengan awalan namespace tanpa deklarasi
except ImportError:
    import xml_toleran as _xt

try:
    from . import geodesi as _geo
except ImportError:          # diuji tanpa paket
    import geodesi as _geo

# 3.15.34: KML dibaca lewat xml_toleran (defusedxml bila terpasang)

RULE_VERSION = "2026.11-r17"

HP_RX = re.compile(r"\b(hp|homepass|home ?pass|rumah)\b", re.IGNORECASE)
# 'EVIDEN' (tanpa -CE) dipakai vendor di KMZ 1 PIC Tomohon 2026; dulu tidak dikenali sebagai folder foto
EVID_RX = re.compile(r"evid[ae]n[cs]e|evid[ae]n\b|evident|foto|photo|dokumentasi", re.IGNORECASE)
DUPF_RX = re.compile(r"duplikat|duplicate|\berror\b", re.IGNORECASE)
BND_RX = re.compile(r"b(?:o?u|o)nd[ae]?r(?:y|i|ie)?|batas", re.IGNORECASE)   # 3.15.8: + BUNDARY, BOUNDRI
# NP6M / EP9M / TIANG7 / T6: kata tiang boleh menempel angka (nama folder vendor)
POLE_RX = re.compile(r"(?<![a-z])(poles?|tiang|np|ep|te)(?![a-z])|\bt\d{1,2}m?\b", re.IGNORECASE)
ROUTE_RX = re.compile(r"(?<![a-z])(routes?|cables?|kabel|jalur|lines?)(?![a-z])", re.IGNORECASE)   # 3.15.8: + LINE
ID_RX = re.compile(r"(?<!\d)(\d{9,12})(?!\d)")
ZW_RX = re.compile(u"[\u200b-\u200f\u2060\ufeff]")
GENERIC_NAMES = {"", "HP", "HOMEPASS", "RUMAH", "UNTITLEDPLACEMARK", "TITIK", "POINT", "NA", "NONE", "NULL"}
SKIP_DIR_RX = re.compile(r"^(INPUT|HASIL|QC_|_|~)", re.IGNORECASE)
# jenis tiang (sama dengan buat_input_desain.EXIST_RX/NEW_RX): tiang eksisting dipakai bersama bukan BOQ tiang baru ganda
EXIST_POLE_RX = re.compile(r"\b(ep|ext|exs|exist\w*|eksist\w*|existing|te|tiang ?eksisting)\b|^(ep|te|ext)[\s\-_]?\d",
                           re.IGNORECASE)
NEW_POLE_RX = re.compile(r"\b(np|new|baru)\b|^np[\s\-_]?\d", re.IGNORECASE)


POLE_ROUTE_M = 5.0     # tiang cluster saudara <= 5 m dari jalur cluster itu = bagian jalurnya (GPS.gov 4,9 m)


def pole_kind_of(name, dirs=""):
    """'existing' / 'new' / '' dari nama tiang lalu folder terdalam (sama dengan buat_input_desain.pole_kind)."""
    folders = [f for f in str(dirs or "").split(" / ") if f]
    for t in [name or ""] + list(reversed(folders)):
        if NEW_POLE_RX.search(t):
            return "new"
        if EXIST_POLE_RX.search(t):
            return "existing"
    return ""


# ----------------------------------------------------------------------------------------- geometri
def dist_m(x1, y1, x2, y2):
    return _geo.dist_m(x1, y1, x2, y2)


def _pip(x, y, ring):
    """Titik di dalam cincin, aturan bilangan lilitan tidak nol (3.15.2; sama dengan buat_input_desain._pip): area yang
    dilingkupi dua kali oleh garis batas yang menimpa dirinya sendiri dihitung di dalam, bukan di luar."""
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


def edge_dist_m(x, y, poly):
    kx, ky = _geo.m_per_deg(y)
    best = 1e9
    for r in [poly[0]] + list(poly[1]):
        for i in range(len(r)):
            ax, ay = (r[i - 1][0] - x) * kx, (r[i - 1][1] - y) * ky
            bx, by = (r[i][0] - x) * kx, (r[i][1] - y) * ky
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1e-12)))
            best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


def depth_m(x, y, polys):
    """Kedalaman bertanda terhadap gabungan poligon: + di dalam (jarak ke tepi), - di luar. None bila tanpa poligon."""
    if not polys:
        return None
    inside = [p for p in polys if in_poly(x, y, p)]
    if inside:
        return max(edge_dist_m(x, y, p) for p in inside)
    return -min(edge_dist_m(x, y, p) for p in polys)


def _bbox_pts(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def _bbox_union(*bbs):
    bbs = [b for b in bbs if b]
    if not bbs:
        return None
    return (min(b[0] for b in bbs), min(b[1] for b in bbs), max(b[2] for b in bbs), max(b[3] for b in bbs))


def _bbox_gap_m(a, b):
    """Jarak (m) antara dua bbox; 0 bila bersinggungan."""
    if not a or not b:
        return 1e12
    dx = max(0.0, max(a[0], b[0]) - min(a[2], b[2]))
    dy = max(0.0, max(a[1], b[1]) - min(a[3], b[3]))
    kx, ky = _geo.m_per_deg((a[1] + a[3]) / 2.0)
    return math.hypot(dx * kx, dy * ky)


def round_area(a):
    """Luas hasil sampel grid dibulatkan sesuai resolusinya (galat sampel ~0,5-1 %): tampilan tidak memberi
    ketelitian semu dan tidak berubah karena pergeseran sampel sub-meter (uji stabilitas antar-wilayah)."""
    a = float(a or 0.0)
    step = 1.0 if a < 100 else 5.0 if a < 1000 else 10.0 if a < 10000 else 100.0
    return int(round(a / step) * step)


def overlap_area(polys_a, polys_b, max_samples=40000):
    """Luas irisan (m2) dua himpunan poligon, dihitung dengan sampel grid (cukup teliti untuk keputusan QC).
    Kembali (luas_m2, titik_tengah (x, y) atau None, [(x, y) sampel di irisan, maks 400])."""
    if not polys_a or not polys_b:
        return 0.0, None, []
    ba = _bbox_union(*[_bbox_pts(p[0]) for p in polys_a])
    bb = _bbox_union(*[_bbox_pts(p[0]) for p in polys_b])
    x0, y0, x1, y1 = max(ba[0], bb[0]), max(ba[1], bb[1]), min(ba[2], bb[2]), min(ba[3], bb[3])
    if x0 >= x1 or y0 >= y1:
        return 0.0, None, []
    kx, ky = _geo.m_per_deg((y0 + y1) / 2.0)
    w, h = (x1 - x0) * kx, (y1 - y0) * ky
    step = max(1.0, math.sqrt(w * h / float(max_samples)))
    nx, ny = max(1, int(w / step)), max(1, int(h / step))
    sx, sy = (x1 - x0) / nx, (y1 - y0) / ny
    # 3.15.3: sampel yang sama, dihitung per baris (garis sapuan): titik potong tiap cincin dengan baris y dicari sekali,
    # lalu tiap sampel cukup pencarian biner. Aturan di-dalam sama dengan _pip (bilangan lilitan), jadi hasilnya sama,
    # tetapi tidak lagi menelusuri semua titik sudut poligon untuk setiap sampel (dulu +-1 detik per pasangan cluster).
    from bisect import bisect_right

    def ring_row(ring, y):
        ev, j = [], len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i]
            xj, yj = ring[j]
            if yj <= y:
                if yi > y:
                    ev.append((xj + (y - yj) * (xi - xj) / (yi - yj), 1))
            elif yi <= y:
                ev.append((xj + (y - yj) * (xi - xj) / (yi - yj), -1))
            j = i
        ev.sort()
        suf = [0] * (len(ev) + 1)
        for k in range(len(ev) - 1, -1, -1):
            suf[k] = suf[k + 1] + ev[k][1]
        return [e[0] for e in ev], suf

    def rows(polys, y):
        return [(ring_row(p[0], y), [ring_row(h, y) for h in p[1]]) for p in polys]

    def inside(rw, x):
        for (xs, suf), holes in rw:
            if xs and suf[bisect_right(xs, x)] != 0 and not any(
                    hx and hs[bisect_right(hx, x)] != 0 for hx, hs in holes):
                return True
        return False
    found = []
    for j in range(ny):
        y = y0 + (j + 0.5) * sy
        ra, rb = rows(polys_a, y), rows(polys_b, y)
        for i in range(nx):
            x = x0 + (i + 0.5) * sx
            if inside(ra, x) and inside(rb, x):
                found.append((i, j, x, y))
    found.sort()                      # urutan sama dengan versi lama (x dulu, lalu y)
    hits = [(x, y) for _i, _j, x, y in found]
    if not hits:
        return 0.0, None, []
    area = len(hits) * (sx * kx) * (sy * ky)
    cx = sum(p[0] for p in hits) / len(hits)
    cy = sum(p[1] for p in hits) / len(hits)
    # titik tengah harus di dalam irisan (irisan bisa berbentuk L): ambil sampel terdekat ke rata-rata
    c = min(hits, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
    stride = max(1, len(hits) // 400)
    return area, c, hits[::stride]


# ----------------------------------------------------------------------------------------- teks
def norm_name(v):
    """Nomor rumah / nama titik dinormalkan: '​Kantin Kaka' -> 'KANTINKAKA', 11 -> '11', '-' -> ''."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    t = ZW_RX.sub("", str(v)).upper()
    t = re.sub(r"[^A-Z0-9?]", "", t)
    if t.endswith(".0") and t[:-2].isdigit():
        t = t[:-2]
    t = t.strip("?") if t.strip("?") == "" else t
    return "" if t in GENERIC_NAMES or t in ("0", "-") else t


GENERIC_WORDS = {"RUMAH", "TOKO", "WARUNG", "KOS", "KOST", "KONTRAKAN", "RUKO", "KANTOR", "GUDANG", "BENGKEL",
                 "MASJID", "MUSHOLA", "MUSHALLA", "SEKOLAH", "KANTIN", "KIOS", "LAUNDRY", "SALON", "CAFE", "KAFE",
                 "KOSONG", "TANAH", "LAHAN", "BANGUNAN", "GEDUNG", "HP", "HOMEPASS", "RR", "NA"}


def norm_street(v):
    """Nama jalan dinormalkan: 'Jl. RB. Siagian' = 'RB SIAGIAN'; '-' -> ''."""
    t = ZW_RX.sub("", str(v or "")).upper()
    # 3.15.8: 'JL. X GG.' (rumah di gang) bukan jalan yang sama dengan 'JL. X' -> penanda '|GG' dipertahankan
    # (uji Tegal Pengabean 21-11-2026: no. 2 di Jl. Sumoprawiro dan no. 2 di gang Sumoprawiro, 10 m, dua rumah)
    gang = bool(re.search(r"\b(GG|GANG|LRG|LORONG)\b", t))
    t = re.sub(r"\b(JL|JLN|JALAN|GG|GANG|LRG|LORONG)\b\.?", " ", t)
    t = re.sub(r"[^A-Z0-9]", "", t)
    if t in ("", "0", "NA"):
        return ""
    return t + ("|GG" if gang else "")


def street_differs(a, b):
    """3.15.8: dua alamat terisi yang menunjuk jalan berbeda (nama beda nyata, atau satu di gang dan satu tidak).
    Salah ketik kecil ('SUMOPRAWIRO'/'SUMOPRAWIRA') tetap dianggap jalan yang sama."""
    import difflib
    if not a or not b or a == b:
        return False
    ba, ga = (a.split("|", 1) + [""])[:2]
    bb, gb = (b.split("|", 1) + [""])[:2]
    if ga != gb:
        return True
    return difflib.SequenceMatcher(None, ba, bb).ratio() < 0.85


def norm_block(v):
    """Blok alamat dinormalkan: 'Blok C' = 'C', '-' -> ''. Dua rumah bernomor sama di blok berbeda = dua rumah."""
    t = ZW_RX.sub("", str(v or "")).upper()
    t = re.sub(r"\b(BLOK|BLOCK|BLK)\b\.?", " ", t)
    t = re.sub(r"[^A-Z0-9]", "", t)
    return "" if t in ("", "0", "NA") else t


def blocks_differ(a, b):
    """True bila kedua titik punya blok terisi dan berbeda (nomor rumah sama di blok lain bukan duplikat)."""
    a, b = a or "", b or ""
    return bool(a) and bool(b) and a != b


def label_kind(n):
    """Jenis label titik survei (n = hasil norm_name):
    'seq'  : nomor urut aplikasi survei (?327, N087) - unik per survei -> pengenal kuat;
    'name' : nama usaha/bangunan (TOKO TAUFIK, KOPYCO) - jarang berulang di sekitar -> pengenal kuat;
    'num'  : nomor rumah biasa (3, 11, 35B) - bisa berulang di gang lain -> pengenal lemah;
    ''     : kosong/generik."""
    if not n:
        return ""
    if re.match(r"^\?+[A-Z]?\d+[A-Z]?$", n) or re.match(r"^[A-Z]\d{3,}$", n):
        return "seq"
    if re.match(r"^\d{1,4}[A-Z]{0,2}$", n):
        return "num"
    letters = re.sub(r"[^A-Z]", "", n)
    # 3.15.8: label yang hanya JENIS usaha/bangunan ('TOKO KLONTONG', 'WARUNG KOPI', 'RUMAH KOSONG') bukan nama unik:
    # dipakai berulang untuk bangunan berbeda (uji Aceh Besar 21-11-2026: 'TOKO KLONTONG' 30-49 m = 'HP double')
    if _GENERIC_ONLY_RX.match(n.lstrip("?")):
        return ""
    if len(letters) >= 4 and n.lstrip("?") not in GENERIC_WORDS:
        return "gen" if generic_unit(n) else "name"
    return ""


GENERIC_BIZ = {"KLONTONG", "KELONTONG", "SEMBAKO", "KOPI", "MAKAN", "NASI", "BAKSO", "MIE", "PULSA", "JAHIT", "PENJAHIT",
               "CUKUR", "PANGKAS", "FOTOCOPY", "FOTOCOPI", "FOTOKOPI", "ATK", "MOTOR", "MOBIL", "SAYUR", "BUAH", "KUE",
               "OBAT", "APOTEK", "KOSONG", "TINGGAL", "PRIBADI", "WARGA", "BESI", "BANGUNAN", "ELEKTRONIK", "HP", "BAJU",
               "KELONTONG", "GROSIR", "ECERAN", "SNACK", "MINUMAN", "ES", "GAS", "BENSIN", "PERTAMINI", "DAGING", "IKAN"}
_GENERIC_ONLY_RX = re.compile(r"^(?:%s)(?:%s)*$" % (
    "|".join(sorted(GENERIC_WORDS - {"HP", "RR", "NA"}, key=len, reverse=True)),
    "|".join(sorted((GENERIC_WORDS | GENERIC_BIZ) - {"RR", "NA"}, key=len, reverse=True))))
_GEN_RX = re.compile(r"^(%s)(?:NO|NOMOR|NOMER|UNIT|BLOK|BLK)?([A-Z]{0,2}\d{1,4}[A-Z]{0,2})$"
                     % "|".join(sorted(GENERIC_WORDS - {"HP", "RR", "NA"}, key=len, reverse=True)))


def generic_unit(n):
    """Label umum = kata generik + nomor unit ('RUKO-1', 'Toko 2', 'KIOS A3', 'Kos No 12' -> ternormal RUKO1, TOKO2, ...).
    Penomoran unit seperti ini diulang di setiap deret bangunan/lingkungan (review Tomohon 2026: 'RUKO-1' L3 dan
    'Ruko-1' L7 berjarak 17 m), jadi label sama BUKAN bukti rumah yang sama: pengenal lemah. Kembali (kata, nomor) atau
    None. Hanya mempersempit jenis 'name' (tidak pernah membuat label baru dianggap pengenal)."""
    m = _GEN_RX.match((n or "").lstrip("?"))
    return (m.group(1), m.group(2)) if m else None


def series_relation(pa, pb, word):
    """Hubungan deret label umum '<word>-n' di dua cluster (review Tomohon 2026: L7 'Ruko-1..4' ke selatan dan L3
    'RUKO-1..2' ke utara, celah 17 m, jarak antarunit +-5 m = satu deret bangunan yang dinomori ulang per lingkungan).
    Kembali None bila salah satu deret < 2 unit; selain itu dict(n_a, n_b, celah, jarak_unit, pisah):
      celah      = jarak terdekat antara titik deret A dan deret B (m);
      jarak_unit = median jarak tetangga terdekat di dalam deret (m), yaitu lebar unit di lapangan;
      pisah      = celah > 1,5 x jarak_unit (deret tidak saling tumpang: unit berbeda). Hanya menambah keterangan;
                   tingkat temuan tetap WARNING (cek citra)."""
    def pts(hp):
        out = []
        for p in hp:
            g = generic_unit(norm_name(p.get("hn")))
            if g and g[0] == word and "x" in p and "y" in p:
                out.append((p["x"], p["y"]))
        return out
    a, b = pts(pa), pts(pb)
    if len(a) < 2 or len(b) < 2:
        return None

    def nn(ps):
        return [min(dist_m(x, y, u, v) for j, (u, v) in enumerate(ps) if j != i) for i, (x, y) in enumerate(ps)]
    sp = sorted(nn(a) + nn(b))
    unit = sp[len(sp) // 2]
    gap = min(dist_m(x, y, u, v) for x, y in a for u, v in b)
    return {"n_a": len(a), "n_b": len(b), "celah": gap, "jarak_unit": unit, "pisah": gap > 1.5 * max(unit, 1.0)}


def similar(a, b):
    """Kemiripan dua label nama (0-1), untuk salah ketik: 'KANTIN KAKA' vs 'KANTIN KAKAK'."""
    import difflib
    a, b = a.lstrip("?"), b.lstrip("?")
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def match_rank(d, a, b, dup_exact=0.5, dup_near=5.0, name_m=15.0, label_m=25.0, fuzzy_m=30.0, fuzzy=0.85, bldg_m=2.0,
               same_street=False, street_m=30.0, label_warn_m=50.0, gen_m=5.0):
    """Peringkat kecocokan dua titik HP (jarak d meter, label ternormal a & b). Pola diambil dari temuan tim QC
    (review Jambi): rumah dianggap sama bila titiknya disalin (koordinat sama) ATAU label survei/nama usahanya sama
    walau titik bergeser. Kembali (rank, alasan) atau None:
      0 koordinat sama                      -> ERROR
      1 label kuat sama (?NNN / nama usaha) dalam label_m, atau nomor rumah sama dalam name_m -> ERROR
      3 nama mirip (salah ketik) dalam fuzzy_m                                                 -> WARNING
      4 berimpit <= bldg_m dengan label berbeda (satu bangunan, dua titik)                    -> WARNING
      5 label kuat sama tetapi label_m-label_warn_m (duplikat atau salah ketik label)        -> WARNING
      6 label umum sama ('RUKO-1') pada gen_m-label_m: bisa unit lain bernomor sama -> WARNING (cek citra)
      2 0,5-5 m dengan label kosong                                                            -> INFO
    Label umum (kata generik + nomor unit) hanya pasti sama dalam gen_m; di luar label_m tidak dilaporkan."""
    if d <= dup_exact:
        return 0, "koordinat sama (%.1f m)" % d
    ka, kb = label_kind(a), label_kind(b)
    if a and a == b and ka == "gen":
        if d <= gen_m:
            return 1, "label umum sama '%s', titik bergeser %.1f m (<= %.0f m: unit yang sama)" % (a, d, gen_m)
        if d <= label_m:
            return 6, "label umum sama '%s' berjarak %.1f m (nomor unit dipakai ulang per deret), cek citra" % (a, d)
        return None
    if a and a == b:
        lim = label_m if ka in ("seq", "name") else (street_m if same_street else name_m)
        if d <= lim:
            return 1, "label survei/nomor rumah sama '%s'%s, titik bergeser %.1f m" % (
                a, " di jalan yang sama" if ka == "num" and same_street else "", d)
        if ka in ("seq", "name") and d <= label_warn_m:
            return 5, "label survei/nama sama '%s' tetapi berjarak %.1f m: rumah yang sama, atau salah label" % (a, d)
    if ka == "name" and kb == "name" and d <= fuzzy_m:
        r = similar(a, b)
        if r >= fuzzy:
            return 3, "nama mirip '%s' ~ '%s' (%.0f%%), berjarak %.1f m" % (a, b, r * 100, d)
    if d <= bldg_m and a and b and a != b:
        return 4, "dua titik berimpit %.1f m (label berbeda '%s' / '%s'): kemungkinan satu bangunan" % (d, a, b)
    if d <= dup_near and (not a or not b):
        return 2, "berjarak %.1f m, nomor rumah kosong" % d
    return None


RANK_ORDER = {0: 0, 1: 1, 5: 2, 6: 3, 3: 4, 4: 5, 2: 6}


def same_label_pairs(pts, label_m=25.0, name_m=15.0, dup_exact=0.5, street_m=30.0, label_warn_m=50.0, gen_m=5.0):
    """Di dalam SATU cluster: pasangan HP dengan label kuat yang sama (atau nomor rumah sama berdekatan) tetapi
    koordinat berbeda (> dup_exact; yang berimpit sudah dilaporkan sebagai duplikat koordinat).
    pts: [dict(x, y, hn)]. Kembali [(i, j, d, label, pasti)]; pasti=False untuk label kuat pada label_m-label_warn_m."""
    by = {}
    for i, p in enumerate(pts):
        n = norm_name(p.get("hn"))
        if label_kind(n):
            by.setdefault(n, []).append(i)
    out = []
    for n, ix in by.items():
        if len(ix) < 2:
            continue
        for a in range(len(ix)):
            for b in range(a + 1, len(ix)):
                i, j = ix[a], ix[b]
                if blocks_differ(pts[i].get("blk"), pts[j].get("blk")):
                    continue                     # nomor rumah sama di blok berbeda: dua rumah, bukan duplikat
                sa, sb = pts[i].get("adr", ""), pts[j].get("adr", "")
                d = dist_m(pts[i]["x"], pts[i]["y"], pts[j]["x"], pts[j]["y"])
                if label_kind(n) == "gen":           # label umum 'RUKO-1': pasti hanya <= gen_m, sampai label_m cek citra
                    if dup_exact < d <= gen_m:
                        out.append((i, j, d, n, True))
                    elif gen_m < d <= label_m and dup_exact < d:
                        out.append((i, j, d, n, False))
                    continue
                strong = label_kind(n) in ("seq", "name")
                if not strong and street_differs(sa, sb):
                    continue                     # 3.15.8: nomor rumah sama di jalan/gang berbeda = dua rumah
                lim = label_m if strong else (street_m if sa and sa == sb else name_m)
                if dup_exact < d <= lim:
                    out.append((i, j, d, n, True))
                elif strong and lim < d <= label_warn_m:
                    out.append((i, j, d, n, False))
    return out


def ids_in(*texts):
    out = set()
    for t in texts:
        for m in ID_RX.finditer(os.path.basename(str(t or ""))):
            out.add(m.group(1))
    return out


# ----------------------------------------------------------------------------------------- pembaca
def _strip(tag):
    return tag.rsplit("}", 1)[-1]


def _kml_bytes(path):
    if path.lower().endswith(".kmz"):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".kml")]
            if not names:
                return None
            return z.read("doc.kml" if "doc.kml" in names else names[0])
    with open(path, "rb") as fh:
        return fh.read()


def _ring(el):
    txt = " ".join(x.text or "" for x in el.iter() if _strip(x.tag) == "coordinates")
    out = []
    for tok in txt.split():
        v = tok.split(",")
        if len(v) >= 2:
            try:
                out.append((float(v[0]), float(v[1])))
            except ValueError:
                pass
    if len(out) >= 3 and out[0] != out[-1]:
        out.append(out[0])
    return out


def read_kmz(path):
    """HP (titik di folder HP, tanpa folder bukti foto/duplikat), BOUNDARY (poligon di folder BOUNDARY), tiang."""
    res = {"hp": [], "bnd": [], "poles": [], "doc": "", "hp_dupf": 0, "lines": [], "pole_dirs": [], "hp_dirs": [],
           "folder_ids": {}, "bnd_names": []}
    data = _kml_bytes(path)
    if not data:
        return res
    root = _xt.fromstring(data)   # KMZ milik pengguna sendiri

    def walk(el, folders, is_doc=False):
        for ch in el:
            tag = _strip(ch.tag)
            if tag in ("Folder", "Document"):
                nm = ""
                for c in ch:
                    if _strip(c.tag) == "name":
                        nm = (c.text or "").strip()
                        break
                if tag == "Document" and not res["doc"]:
                    res["doc"] = nm
                walk(ch, folders + [nm] if tag == "Folder" else folders)
            elif tag == "Placemark":
                pname = ""
                for c in ch:
                    if _strip(c.tag) == "name":
                        pname = (c.text or "").strip()
                for g in ch.iter():
                    gt = _strip(g.tag)
                    if gt == "Polygon" and any(BND_RX.search(f) for f in folders):
                        outer, holes = [], []
                        for b in g:
                            bt = _strip(b.tag)
                            r = _ring(b)
                            if len(r) < 4:
                                continue
                            if bt == "outerBoundaryIs" and not outer:
                                outer = r
                            elif bt == "innerBoundaryIs":
                                holes.append(r)
                        if outer:
                            res["bnd"].append((outer, holes))
                            res["bnd_names"].append(pname)
                    elif gt == "LineString" and any(ROUTE_RX.search(f) for f in folders) \
                            and not any(BND_RX.search(f) for f in folders):
                        r = _ring(g)
                        if len(r) >= 2 and r[0] == r[-1] and len(r) > 3:
                            r = r[:-1]                   # _ring menutup cincin; garis kabel tidak ditutup
                        if len(r) >= 2:
                            res["lines"].append(r)
                    elif gt == "Point":
                        r = _ring(g)
                        if not r:
                            continue
                        x, y = r[0]
                        for f in folders:              # ID cluster lain yang tersisip sebagai sub-folder KMZ
                            for m_ in ID_RX.finditer(f):
                                res["folder_ids"].setdefault(m_.group(1), {"hp": 0, "pole": 0, "folder": f})
                        fid_ = [m_.group(1) for f in folders for m_ in ID_RX.finditer(f)]
                        # 3.15.8: peran folder TERDALAM menentukan: tiang di 'NAMA_316 HP / POLE / New Pole' bukan HP
                        hp_i_ = max((i_ for i_, f in enumerate(folders) if HP_RX.search(f)), default=None)
                        role_i_ = max((i_ for i_, f in enumerate(folders) if ROUTE_RX.search(f) or
                                       re.search(r"(?<![a-z])(poles?|tiang|np|ep)(?![a-z])", f, re.IGNORECASE)),
                                      default=None)
                        if hp_i_ is not None and (role_i_ is None or hp_i_ > role_i_):
                            if any(EVID_RX.search(f) for f in folders):
                                continue
                            if any(DUPF_RX.search(f) for f in folders):
                                res["hp_dupf"] += 1      # sudah ditandai surveyor sebagai duplikat
                                continue
                            res["hp"].append((x, y, pname))
                            res["hp_dirs"].append(" / ".join(folders))
                            if fid_:
                                res["folder_ids"][fid_[-1]]["hp"] += 1
                        elif any(POLE_RX.search(f) for f in folders):
                            res["poles"].append((x, y, pname))
                            res["pole_dirs"].append(" / ".join(folders))
                            if fid_:
                                res["folder_ids"][fid_[-1]]["pole"] += 1
    walk(root, [])
    return res


def _norm_h(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def hpdb_points(sheets):
    """Dari list (nama_sheet, baris) -> [dict(x, y, hn, pid, row)]. Sheet dengan kolom HOMEPASS_LATITUDE/LONGITUDE
    diutamakan (bukan sheet POLE)."""
    best = None
    for name, rows in sheets:
        for i, r in enumerate(rows[:20]):
            hn = [_norm_h(c) for c in r]
            if any("LATITUDE" in c for c in hn) and any("LONGITUDE" in c for c in hn):
                sc = (5 if "HOMEPASSLATITUDE" in hn else 1) + (2 if re.search(r"HP|HOMEPASS", name or "", re.I) else 0)
                if best is None or sc > best[0]:
                    best = (sc, rows, i, hn)
                break
    if best is None:
        return []
    _sc, rows, h, hn = best

    def col(exact, contains=None):
        for e in exact:
            if e in hn:
                return hn.index(e)
        if contains:
            for i, c in enumerate(hn):
                if contains in c:
                    return i
        return None
    ilat = col(["HOMEPASSLATITUDE"], "LATITUDE")
    ilon = col(["HOMEPASSLONGITUDE"], "LONGITUDE")
    ihn = col(["HOMEPASSHOUSENUMBER"], "HOUSENUMBER")
    ipid = col(["HOMEPASSIDPARTNER"], "IDPARTNER")
    iadr = col(["HOMEPASSADDRESS"])
    iblk = col(["HOMEPASSADDRESSBLOCK"], "ADDRESSBLOCK")
    out = []
    for j, r in enumerate(rows[h + 1:], start=h + 2):
        if not r or not any(str(v).strip() for v in r if v is not None):
            continue

        def g(i):
            return r[i] if i is not None and i < len(r) else ""
        try:
            lat = float(str(g(ilat)).replace(",", ".").strip())
            lon = float(str(g(ilon)).replace(",", ".").strip())
        except (TypeError, ValueError):
            continue
        if -11.5 <= lon <= 6.5 and 94 <= lat <= 141.5:
            lat, lon = lon, lat
        if not (-11.5 <= lat <= 6.5 and 94 <= lon <= 141.5):
            continue
        out.append({"x": lon, "y": lat, "hn": str(g(ihn) if g(ihn) is not None else "").strip(),
                    "pid": str(g(ipid) or "").strip(), "row": j, "adr": norm_street(g(iadr)),
                    "blk": norm_block(g(iblk))})
    return out


def _read_csv(path):
    import csv
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            with open(path, newline="", encoding=enc) as fh:
                sample = fh.read(4096)
                fh.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
                except csv.Error:
                    dialect = csv.excel
                return [("csv", [list(r) for r in csv.reader(fh, dialect)])]
        except UnicodeDecodeError:
            continue
    return []


# ----------------------------------------------------------------------------------------- cluster
def load_cluster(cdir, helpers, hpdb=None, kmz=None, near_bbox=None, near_km=2.0):
    """Baca satu folder cluster saudara. helpers: dict fungsi dari buat_input_desain
    (find_hpdb, find_kmz, read_xlsx, kode_wilayah, cluster_label). Kembali dict atau None bila tidak bisa dibaca."""
    note = []
    try:
        hpdb = hpdb or helpers["find_hpdb"](cdir)
    except Exception as e:
        hpdb, _ = None, note.append("HPDB tidak dipilih: %s" % str(e)[:120])
    try:
        kmz = kmz or helpers["find_kmz"](cdir)
    except Exception as e:
        kmz, _ = None, note.append("KMZ tidak dipilih: %s" % str(e)[:120])
    pts, k = [], {"hp": [], "bnd": [], "poles": [], "doc": "", "hp_dupf": 0, "lines": [], "folder_ids": {}}
    if kmz:
        try:
            k = read_kmz(kmz)
        except Exception as e:
            note.append("KMZ gagal dibaca: %s" % str(e)[:120])
    kbb = _bbox_union(_bbox_pts([(x, y) for x, y, _n in k["hp"]]), *[_bbox_pts(b[0]) for b in k["bnd"]])
    tsha = ""
    if helpers.get("tssr_sha"):
        try:
            tsha = helpers["tssr_sha"](cdir) or ""
        except Exception:
            tsha = ""
    if near_bbox and kbb and _bbox_gap_m(near_bbox, kbb) > near_km * 1000.0:
        # cluster jauh: HPDB tidak perlu dibaca. bbox ikut disimpan: hasil ini di-cache per folder dalam mode batch,
        # dan cluster yang jauh dari cluster A bisa bertetangga dengan cluster B (review Minahasa 2026: 2547640213 dibaca
        # 'jauh' saat memproses 2547640209 lalu ikut dianggap jauh saat memproses 2547640211 yang bersebelahan).
        return {"far": True, "dir": cdir, "bbox": kbb, "tssr_sha": tsha}
    if hpdb:
        try:
            ext = os.path.splitext(hpdb)[1].lower()
            sheets = _read_csv(hpdb) if ext == ".csv" else (helpers["read_xlsx"](hpdb) if ext in (".xlsx", ".xlsm") else [])
            pts = hpdb_points(sheets)
        except Exception as e:
            note.append("HPDB gagal dibaca: %s" % str(e)[:120])
    src = "HPDB"
    if not pts and k["hp"]:
        pts = [{"x": x, "y": y, "hn": nm, "pid": "", "row": None} for x, y, nm in k["hp"]]
        src = "KMZ"
    if not pts and not k["bnd"]:
        return None
    label = helpers["cluster_label"](cdir, hpdb or "")
    bsha = ""
    if helpers.get("bakp_sha"):
        try:
            bsha = helpers["bakp_sha"](cdir) or ""
        except Exception:
            bsha = ""
    return {"dir": cdir, "label": label, "kode": helpers["kode_wilayah"](cdir, hpdb or ""),
            "hpdb": hpdb, "kmz": kmz, "hp": pts, "hp_src": src, "bnd": k["bnd"], "poles": k["poles"],
            "bnd_name": next((n_ for n_ in k.get("bnd_names") or [] if n_), ""),
            "lines": k.get("lines", []), "folder_ids": k.get("folder_ids", {}), "bakp_sha": bsha, "tssr_sha": tsha,
            "pole_kinds": [pole_kind_of(n_, d_) for (_x, _y, n_), d_ in
                           zip(k["poles"], k.get("pole_dirs") or [""] * len(k["poles"]))],
            "doc": k["doc"], "note": note,
            "ids_hpdb": ids_in(hpdb), "ids_other": ids_in(kmz, k["doc"], cdir) - ids_in(hpdb),
            "bbox": _bbox_union(_bbox_pts([(p["x"], p["y"]) for p in pts]),
                                *[_bbox_pts(b[0]) for b in k["bnd"]])}


def sibling_dirs(outdir, has_hpdb, extra=(), max_dirs=120):
    """Folder cluster saudara: subfolder lain di folder induk yang berisi HPDB (dan satu tingkat lebih dalam untuk
    hasil ekstrak ZIP bertingkat), ditambah folder pembanding pilihan pengguna (satu folder cluster atau folder induk)."""
    own = os.path.normcase(os.path.abspath(outdir))
    seen, out = {own}, []

    def subdirs(d):
        try:
            return [os.path.join(d, x) for x in sorted(os.listdir(d))
                    if os.path.isdir(os.path.join(d, x)) and not SKIP_DIR_RX.match(x)]
        except OSError:
            return []

    def ok(d):
        try:
            return bool(has_hpdb(d))
        except Exception:
            return False

    def add(d):
        n = os.path.normcase(os.path.abspath(d))
        if n in seen or own.startswith(n + os.sep) or n.startswith(own + os.sep):
            return False
        seen.add(n)
        pb = os.path.join(d, "_PER_BERKAS")
        if os.path.isdir(pb):
            # 3.14.0: folder berisi beberapa cluster yang sudah dipecah per berkas -> saudara = tiap cluster di dalamnya
            hit = False
            for c in subdirs(pb):
                hit = add(c) or hit
            return hit
        if ok(d):
            out.append(d)
            return True
        return False

    parent = os.path.dirname(os.path.abspath(outdir))
    roots = [parent]
    for e in extra or []:
        if e and os.path.isdir(e):
            if ok(e):
                add(e)                       # folder pembanding = satu folder cluster
            else:
                roots.append(e)              # folder pembanding = folder induk

    def scan(r):
        for d in subdirs(r):
            if len(out) >= max_dirs:
                return
            if not add(d):
                for d2 in subdirs(d)[:20]:   # ZIP bertingkat: FOLDER/FOLDER/<file>
                    add(d2)
    for r in roots:
        scan(r)
    # Folder cluster bertingkat (mis. MINAHASA/<ID>_..._78HP_RPS/<ID> - ... (78HP)/HPDB.xlsx): folder induk langsung
    # hanya berisi cluster ini sendiri, jadi cluster saudara ada satu tingkat di atasnya. Naik maks 2 tingkat selama
    # belum ada saudara dan folder induk tidak berisi HPDB sendiri.
    up = parent
    for _lvl in range(2):
        if out or len(out) >= max_dirs:
            break
        gp = os.path.dirname(up)
        if not gp or gp == up or ok(up):
            break
        scan(gp)
        up = gp
    return out


# ----------------------------------------------------------------------------------------- pembanding
def _grid(pts, cell):
    """cell: (derajat bujur, derajat lintang) dari geodesi.cell_deg."""
    g = {}
    for i, p in enumerate(pts):
        g.setdefault(_geo.cell_of(p["x"], p["y"], cell), []).append(i)
    return g


def _near(g, cell, x, y):
    cx, cy = _geo.cell_of(x, y, cell)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for i in g.get((cx + dx, cy + dy), ()):
                yield i


def _nearest_pole(x, y, poles):
    if not poles:
        return None
    return min(dist_m(x, y, px, py) for px, py, _n in poles)


SERIES_M = 30.0      # nomor tetangga (n+-1, n+-2) di jalan yang sama dalam radius ini = deret penomoran cluster itu


def _house_no(hn):
    m = re.search(r"(\d+)", str(hn or ""))
    return int(m.group(1)) if m and re.match(r"^\s*(no\.?\s*)?\d+\s*[a-z]?\s*$", str(hn or ""), re.IGNORECASE) else None


def _in_series(p, hps):
    """True bila di cluster yang sama ada rumah bernomor n+-1 atau n+-2 di jalan yang sama, <= SERIES_M dari p."""
    n = _house_no(p.get("hn"))
    if n is None:
        return False
    for o in hps:
        if o is p or (o.get("adr") or "") != (p.get("adr") or ""):
            continue
        k = _house_no(o.get("hn"))
        if k is not None and 1 <= abs(k - n) <= 2 and dist_m(p["x"], p["y"], o["x"], o["y"]) <= SERIES_M:
            return True
    return False


def _two_series(h, q, own, s):
    """3.15.8: rumah h (cluster ini) dan q (saudara) bernomor sama tetapi bagian dari dua deret penomoran berbeda."""
    if not (own.get("bnd") and s.get("bnd")):
        return False
    if in_poly_any(h["x"], h["y"], s["bnd"]) or in_poly_any(q["x"], q["y"], own["bnd"]):
        return False
    if not (in_poly_any(h["x"], h["y"], own["bnd"]) and in_poly_any(q["x"], q["y"], s["bnd"])):
        return False
    return _in_series(h, own["hp"]) and _in_series(q, s["hp"])


def _bnd_gap_m(A, B):
    """Jarak terdekat (m) antara dua himpunan poligon BOUNDARY (0 bila beririsan/bersinggungan); pendekatan titik
    sudut ke tepi, cukup untuk memutuskan 'berdampingan' (<= beberapa meter)."""
    if not A or not B:
        return None
    best = 1e12
    # 3.15.3: kotak pembatas tiap poligon dipakai sebagai batas bawah jarak (hasil sama persis): poligon yang kotaknya
    # tidak memuat titik tidak diuji 'di dalam', dan poligon yang kotaknya sudah lebih jauh dari jarak terbaik dilewati.
    for P, Q in ((A, B), (B, A)):
        qb = [(q, _bbox_pts(q[0])) for q in Q]
        for poly in P:
            for x, y in poly[0][::max(1, len(poly[0]) // 400)]:
                if any(b and b[0] <= x <= b[2] and b[1] <= y <= b[3] and in_poly(x, y, q) for q, b in qb):
                    return 0.0
                kx, ky = _geo.m_per_deg(y)
                for q, b in qb:
                    if b and math.hypot(max(0.0, b[0] - x, x - b[2]) * kx, max(0.0, b[1] - y, y - b[3]) * ky) >= best:
                        continue
                    best = min(best, edge_dist_m(x, y, q))
    return best


def _pt_seg_m(x, y, a, b):
    kx, ky = _geo.m_per_deg(y)
    ax, ay = (a[0] - x) * kx, (a[1] - y) * ky
    bx, by = (b[0] - x) * kx, (b[1] - y) * ky
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1e-12)))
    return math.hypot(ax + t * dx, ay + t * dy)


def shared_poles(own_poles, sib_poles, same_m=1.0):
    """Tiang yang tercatat di dua cluster (koordinat <= same_m).
    -> [(x, y, nama_sendiri, nama_saudara, jarak, indeks_sendiri, indeks_saudara)]"""
    out = []
    if not own_poles or not sib_poles:
        return out
    cell = _geo.cell_deg(max(same_m, 1.0), [p[1] for p in own_poles] + [p[1] for p in sib_poles])
    g = {}
    for j, (x, y, _n) in enumerate(sib_poles):
        g.setdefault(_geo.cell_of(x, y, cell), []).append(j)
    used = set()
    for i_own, (x, y, n) in enumerate(own_poles):
        cx, cy = _geo.cell_of(x, y, cell)
        best = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in g.get((cx + dx, cy + dy), ()):
                    if j in used:
                        continue
                    d = dist_m(x, y, sib_poles[j][0], sib_poles[j][1])
                    if d <= same_m and (best is None or d < best[0]):
                        best = (d, j)
        if best:
            used.add(best[1])
            out.append((x, y, n, sib_poles[best[1]][2], best[0], i_own, best[1]))
    return out


def lines_connected(own_lines, sib_lines, own_poles=(), sib_poles=(), tol_m=1.5):
    """True bila jalur kabel dua cluster tersambung: ujung/titik jalur satu cluster <= tol_m dari jalur cluster lain."""
    if not own_lines or not sib_lines:
        return False
    bb = _bbox_union(*[_bbox_pts(ln_) for ln_ in sib_lines])
    pad = tol_m / 90000.0
    for line in own_lines:
        for x, y in line:
            if bb and not (bb[0] - pad <= x <= bb[2] + pad and bb[1] - pad <= y <= bb[3] + pad):
                continue
            for sl in sib_lines:
                for i in range(1, len(sl)):
                    if _pt_seg_m(x, y, sl[i - 1], sl[i]) <= tol_m:
                        return True
    return False


def bnd_fingerprint(bnd, nd=6):
    """Sidik poligon BOUNDARY (titik dibulatkan 1e-6 derajat +-0,1 m, urutan & arah titik diabaikan): sama = poligon yang
    disalin. '' bila tidak ada BOUNDARY."""
    if not bnd:
        return ""
    rings = []
    for b in bnd:
        outer = b[0] if b and isinstance(b[0], (list, tuple)) and b[0] and isinstance(b[0][0], (list, tuple)) else b
        pts = sorted({(round(x, nd), round(y, nd)) for x, y in outer})
        rings.append(tuple(pts))
    return repr(sorted(rings))


def shared_route_m(own_lines, sib_lines, tol_m=2.0, step_m=2.0, max_angle=20.0):
    """Panjang (m) jalur kabel cluster ini yang menumpuk di atas jalur cluster lain: titik sampel tiap step_m di ruas
    sendiri yang <= tol_m dari ruas saudara yang searah (selisih arah <= max_angle derajat). Ruas yang hanya bersentuhan
    di ujung/simpang menghasilkan beberapa meter saja; jalur yang digambar dua kali (satu jaringan 1 PIC yang dimasukkan
    ke dua KMZ) menghasilkan puluhan-ratusan meter. -> (panjang_m, titik_tengah_bertumpuk atau None)."""
    if not own_lines or not sib_lines:
        return 0.0, None
    segs = []
    for sl in sib_lines:
        for i in range(1, len(sl)):
            a, b = sl[i - 1], sl[i]
            segs.append((a, b, min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
    if not segs:
        return 0.0, None
    pad = tol_m / 90000.0
    cos_lim = math.cos(math.radians(max_angle))
    total, hits = 0.0, []
    for line in own_lines:
        for i in range(1, len(line)):
            a, b = line[i - 1], line[i]
            kx, ky = _geo.m_per_deg((a[1] + b[1]) / 2.0)
            vx, vy = (b[0] - a[0]) * kx, (b[1] - a[1]) * ky
            L = math.hypot(vx, vy)
            if L < 0.01:
                continue
            cand = [s for s in segs if not (s[4] < min(a[0], b[0]) - pad or s[2] > max(a[0], b[0]) + pad or
                                            s[5] < min(a[1], b[1]) - pad or s[3] > max(a[1], b[1]) + pad)]
            par = []
            for s in cand:
                wx, wy = (s[1][0] - s[0][0]) * kx, (s[1][1] - s[0][1]) * ky
                W = math.hypot(wx, wy)
                if W >= 0.01 and abs(vx * wx + vy * wy) / (L * W) >= cos_lim:
                    par.append(s)
            if not par:
                continue
            n = max(1, int(math.ceil(L / step_m)))
            for k in range(n):
                t = (k + 0.5) / n
                x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                if any(_pt_seg_m(x, y, s[0], s[1]) <= tol_m for s in par):
                    total += L / n
                    hits.append((x, y))
    mid = hits[len(hits) // 2] if hits else None
    return total, mid


def seq_labels_restart(own_hp, sib_hp, min_common=5, frac=0.5, far_m=100.0):
    """True bila penomoran label survei urut (?NNN) DIULANG di cluster saudara: sebagian besar label urut cluster yang
    lebih kecil juga ada di cluster lain, tetapi pasangan berlabel sama berjauhan (median > far_m). Pola KMZ 1 PIC
    (review Tomohon 2026: tiap lingkungan mulai lagi dari '? -1'; 72-98% label sama, median 116-699 m). Pada pasangan
    seperti itu label urut bukan pengenal rumah lintas cluster; duplikat tetap dikenali dari koordinat."""
    def seqs(pts):
        out = {}
        for p in pts:
            n = norm_name(p.get("hn"))
            if label_kind(n) == "seq":
                out.setdefault(n, []).append(p)
        return out
    a, b = seqs(own_hp), seqs(sib_hp)
    if not a or not b:
        return False
    common = set(a) & set(b)
    if len(common) < min_common or len(common) < frac * min(len(a), len(b)):
        return False
    ds = sorted(min(dist_m(p["x"], p["y"], q["x"], q["y"]) for p in a[n] for q in b[n]) for n in common)
    return ds[len(ds) // 2] > far_m


def copied_from(own, sib, pairs, bnd_tol=10.0, max_same_label=0.2, min_share=0.8):
    """3.15.26: koordinat HPDB DISALIN dari HPDB cluster lain (TEGAL JATIRAWA RW 02, 7 Des 2026: 87 HP = baris 4-90 HPDB
    RW 03 dengan label diganti). pairs = [(hp cluster ini, hp cluster saudara)] berkoordinat sama persis.
    Syarat ketat: label pasangan hampir semua berbeda (label sama = versi lain cluster yang sama, aturan lama), lalu arah
    salinan dari BOUNDARY: titik itu di luar BOUNDARY cluster ini dan di dalam BOUNDARY cluster saudara -> cluster INI yang
    menyalin ('ini', ERROR di sini). Kebalikannya -> cluster saudara yang menyalin ('itu', catatan saja di sini).
    Tanpa BOUNDARY / tidak tegas -> '?' (catatan, tidak ada temuan). None bila bukan pola salinan."""
    n = len(pairs)
    if n < 5:
        return None
    same = sum(1 for h, q in pairs if norm_name(h.get("hn")) and norm_name(h.get("hn")) == norm_name(q.get("hn")))
    if same > max_same_label * n:
        return None
    ob, sb = own.get("bnd") or [], sib.get("bnd") or []
    own_out = own_in = sib_in = sib_out = 0
    for h, _q in pairs:
        do = depth_m(h["x"], h["y"], ob) if ob else None
        ds = depth_m(h["x"], h["y"], sb) if sb else None
        if do is not None:
            own_out += do < -bnd_tol
            own_in += do >= -bnd_tol
        if ds is not None:
            sib_in += ds >= -bnd_tol
            sib_out += ds < -bnd_tol
    k = min_share * n
    if ob and own_out >= k and (not sb or sib_in >= k):
        arah = "ini"            # titik di wilayah cluster saudara, bukan di wilayah sendiri: cluster ini yang menyalin
    elif sb and sib_out >= k and (not ob or own_in >= k):
        arah = "itu"            # titik di wilayah sendiri, bukan di wilayah cluster saudara: cluster itu yang menyalin
    else:
        arah = "?"
    h0, q0 = pairs[0]
    own_rows = _rows_txt([h for h, _q in pairs], 40)
    sib_rows = _rows_txt([q for _h, q in pairs], 40)
    contoh = "%s '%s' = '%s'%s" % (h0.get("hid") or "-", h0.get("hn") or "-", q0.get("hn") or "-",
                                   (" baris %d HPDB %s" % (q0["row"], sib["label"])) if q0.get("row") else "")
    if arah == "ini":
        ket = ("%d dari %d HP HPDB cluster ini%s berkoordinat sama persis dengan HP cluster %s%s, tetapi labelnya berbeda "
               "(mis. %s): kolom koordinat HPDB disalin dari HPDB cluster lain. %d titik itu di luar BOUNDARY KMZ cluster ini%s. "
               "Isi ulang koordinat HPDB dari titik KMZ cluster ini; HP di luar boundary, jarak ke tiang dan RT/RW dinilai "
               "ulang setelah koordinat benar" % (
                   n, len(own["hp"]), own_rows, sib["label"], sib_rows.replace(" (baris", " (HPDB baris"), contoh,
                   own_out, (", di dalam BOUNDARY cluster %s" % sib["label"]) if sb else ""))
        return {"arah": arah, "n": n, "rows": [h.get("row") for h, _q in pairs if h.get("row")],
                "pts": [(h["x"], h["y"]) for h, _q in pairs],
                "sib": sib["label"],
                "report": "%d HP berkoordinat sama dengan cluster ini tetapi label berbeda dan di luar BOUNDARY cluster ini: "
                          "KOORDINAT HPDB CLUSTER INI DISALIN DARI CLUSTER ITU (ERROR, lihat temuan "
                          "HPDB_KOORDINAT_SALINAN_CLUSTER_LAIN)" % n,
                "finding": {"x": h0["x"], "y": h0["y"], "kind": "HPDB_KOORDINAT_SALINAN_CLUSTER_LAIN", "ket": ket,
                            "val": n, "lim": None, "line": None, "other": sib["label"], "other_row": q0.get("row"),
                            "other_file": sib.get("hpdb") or sib.get("kmz")}}
    if arah == "itu":
        return {"arah": arah, "n": n, "sib": sib["label"],
                "report": "%d HP cluster itu memakai koordinat HP cluster ini%s dengan label lain dan titiknya di luar "
                          "BOUNDARY cluster itu: koordinat HPDB cluster itu disalin dari cluster ini (perbaikan di cluster "
                          "itu, bukan alasan reject cluster ini)" % (n, own_rows)}
    return {"arah": arah, "n": n, "sib": sib["label"],
            "report": "%d HP berkoordinat sama dengan cluster ini tetapi label berbeda: salah satu HPDB kemungkinan menyalin "
                      "koordinat yang lain; arah salinan tidak bisa dipastikan dari BOUNDARY - cek manual" % n}


# 3.15.60 (review TEGAL PECABEAN RW 06 vs GROBOG WETAN RW 07, 18 Des 2026): satu deret rumah di sisi jalan yang sama
# disurvei oleh dua cluster. Nomor rumah kosong / label urut diulang per cluster, sehingga tiap pasangan hanya INFO
# 'kemungkinan duplikat'. Satu titik berdekatan bisa kebetulan (rumah bersebelahan di batas cluster); >= DERET_DUP_MIN
# pasangan satu-satu <= DERET_DUP_M yang saling bersambung <= DERET_LINK_M = rumah yang sama -> ERROR.
DERET_DUP_M = 3.0
DERET_DUP_MIN = 3
DERET_LINK_M = 30.0


def deret_duplikat(matched, dup_m=DERET_DUP_M, min_n=DERET_DUP_MIN, link_m=DERET_LINK_M):
    """matched = [(hp cluster ini, (rank, d, j, alasan))]. Pasangan rank 2 (nomor rumah kosong) <= dup_m, satu titik
    cluster saudara dipakai sekali (pasangan terdekat). Kembali {id(hp): ukuran deret} untuk deret >= min_n titik yang
    bersambung (jarak antar-HP cluster ini <= link_m)."""
    best = {}
    for h, b in matched:
        if b[0] == 2 and b[1] <= dup_m:
            k = b[2]
            if k not in best or (b[1], h.get("row") or 0) < (best[k][1][1], best[k][0].get("row") or 0):
                best[k] = (h, b)
    pts = sorted((v[0] for v in best.values()), key=lambda h: (h.get("row") or 0, h["x"], h["y"]))
    if len(pts) < min_n:
        return {}
    par = list(range(len(pts)))

    def root(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    for i in range(len(pts)):
        for k in range(i + 1, len(pts)):
            if dist_m(pts[i]["x"], pts[i]["y"], pts[k]["x"], pts[k]["y"]) <= link_m:
                par[root(i)] = root(k)
    grp = {}
    for i in range(len(pts)):
        grp.setdefault(root(i), []).append(pts[i])
    out = {}
    for g in grp.values():
        if len(g) >= min_n:
            for h in g:
                out[id(h)] = len(g)
    return out


def compare(own, sibs, dup_exact=0.5, dup_near=5.0, name_m=15.0, bnd_tol=10.0, near_km=2.0, same_frac=0.6,
            label_m=25.0, fuzzy_m=30.0, fuzzy=0.85, bldg_m=2.0, street_m=30.0, label_warn_m=50.0,
            pole_same_m=1.0, pic_gap_m=300.0, hp_per_spl=32, fdt_cap=384, ratio=4, induk_frac=0.5, route_dup_m=30.0,
            gen_m=5.0, tol_1pic=True):
    """own: dict(label, kode, hp=[dict(x, y, hn, hid)], bnd, poles=[(x, y, nama)], ids_hpdb, ids_other, bbox).
    sibs: hasil load_cluster. Kembali dict(findings, report, counts, used, skipped, scene)."""
    res = {"findings": [], "report": [], "used": [], "skipped": [], "counts": {}, "scene": {"bnd": [], "hp": []},
           "pic": []}
    F, R = res["findings"], res["report"]
    res["bnd_same"] = []
    own_fp = bnd_fingerprint(own.get("bnd"))
    own_bb = own.get("bbox") or _bbox_pts([(p["x"], p["y"]) for p in own["hp"]])
    reach = max(name_m, label_m, fuzzy_m, street_m, label_warn_m)
    cell = _geo.cell_deg(reach, [p["y"] for p in own["hp"]] +
                         [q["y"] for x in sibs if x and not x.get("far") for q in (x.get("hp") or [])])
    n_dup = n_maybe = n_warn = n_in = n_edge = n_ov = n_id = n_induk = n_induk_info = n_in_tol = 0
    dup_pairs = []
    # urutan saudara tetap (kode, label, folder): hasil & remarks tidak bergantung urutan folder di disk/zip
    sibs = sorted((x for x in sibs if x is not None),
                  key=lambda x: (str(x.get("kode") or ""), str(x.get("label") or ""), str(x.get("dir") or "")))
    for s in sibs:
        if s is None or s.get("far"):
            continue
        if s["kode"] == own["kode"]:
            res["skipped"].append((s["label"], "kode cluster sama (%s): versi lain cluster ini" % s["kode"]))
            continue
        gap = _bbox_gap_m(own_bb, s["bbox"])
        if gap > near_km * 1000.0:
            continue                                     # cluster jauh: bukan tetangga, tidak dilaporkan
        g = _grid(s["hp"], cell)
        # penomoran label urut diulang per cluster (KMZ 1 PIC): label urut tidak dipakai sebagai pengenal lintas cluster
        restart = seq_labels_restart(own["hp"], s["hp"], far_m=2.0 * label_warn_m)
        if restart:
            res["seq_restart"] = res.get("seq_restart", []) + [s["label"]]
        # ---- 1. HP duplikat lintas cluster ----
        matched = []
        for h in own["hp"]:
            best = None
            for j in _near(g, cell, h["x"], h["y"]):
                q = s["hp"][j]
                d = dist_m(h["x"], h["y"], q["x"], q["y"])
                if d > reach:
                    continue
                sa, sb = h.get("adr", ""), q.get("adr", "")
                na, nb = norm_name(h["hn"]), norm_name(q["hn"])
                if restart:
                    na = "" if label_kind(na) == "seq" else na
                    nb = "" if label_kind(nb) == "seq" else nb
                if na and na == nb and blocks_differ(h.get("blk"), q.get("blk")):
                    nb = nb + "#BLOK" + q.get("blk", "")   # nomor sama, blok beda -> bukan label yang sama
                m = match_rank(d, na, nb, dup_exact, dup_near, name_m, label_m,
                               fuzzy_m, fuzzy, bldg_m, bool(sa) and sa == sb, street_m, label_warn_m, gen_m)
                if m is None:
                    continue
                rank = m[0]
                if best is None or (RANK_ORDER[rank], d, j) < (RANK_ORDER[best[0]], best[1], best[2]):
                    best = (rank, d, j, m[1])
            if best is not None:
                matched.append((h, best))
        n_exact = sum(1 for _h, b in matched if b[0] == 0)
        if s["hp"] and n_exact >= same_frac * min(len(s["hp"]), len(own["hp"])) and n_exact >= 5:
            # 3.15.26 (TEGAL JATIRAWA RW 02, 7 Des 2026): koordinat sama persis TETAPI label berbeda = kolom koordinat HPDB
            # disalin dari cluster lain (87 HP RW 02 = baris 4-90 HPDB RW 03, label 'FLAMBOYAN ?-1' diganti 'AKASIA 7').
            # Dulu hanya 'versi lain cluster yang sama' sehingga akarnya tidak terbaca: 87 HP di luar boundary / jauh dari
            # tiang dan RT/RW dinilai dengan funnel cluster sumber salinan.
            salin = copied_from(own, s, [(h, s["hp"][b[2]]) for h, b in matched if b[0] == 0], bnd_tol)
            if salin:
                if salin["arah"] == "ini":
                    F.append(salin["finding"])
                    res["copied"] = res.get("copied", []) + [salin]
                res["skipped"].append((s["label"], salin["report"]))
                continue
            res["skipped"].append((s["label"], "%d dari %d HP berkoordinat sama dengan cluster ini: kemungkinan versi lain "
                                               "cluster yang sama (bukan cluster saudara)" % (n_exact, len(s["hp"]))))
            continue
        arsip_ = s.get("arsip")
        if not arsip_:
            res["used"].append(s)
            res["scene"]["bnd"].extend((b, s["label"]) for b in s["bnd"])
            res["scene"]["hp"].extend((q["x"], q["y"], q["hn"], s["label"]) for q in s["hp"])
        nF_ = len(F)
        dup_own = set()
        deret_ = deret_duplikat(matched)
        for h, (rank, d, j, why) in matched:
            q = s["hp"][j]
            dup_own.add(id(h))
            if id(h) in deret_:
                # 3.15.60: titik berdekatan bernomor kosong yang membentuk DERET = rumah yang sama disurvei dua cluster
                rank, why = 1, "berjarak %.1f m, nomor rumah kosong; satu deret %d HP berpasangan <= %.0f m dengan HP cluster " \
                               "itu (rumah yang sama disurvei dua cluster)" % (d, deret_[id(h)], DERET_DUP_M)
            do, ds = depth_m(h["x"], h["y"], own["bnd"]), depth_m(q["x"], q["y"], s["bnd"])
            po, ps = _nearest_pole(h["x"], h["y"], own["poles"]), _nearest_pole(q["x"], q["y"], s["poles"])
            keep = _keep_advice(own["label"], s["label"], do, ds, po, ps)
            nm = h["hn"] or q["hn"] or "-"
            if rank == 6:
                gu = generic_unit(norm_name(h["hn"]) or norm_name(q["hn"]))
                rel = series_relation(own["hp"], s["hp"], gu[0]) if gu else None
                lab = norm_name(h["hn"]) or norm_name(q["hn"])
                if rel and rel["pisah"]:     # teks ringkas: kolom shapefile/kartu laporan dipotong +-250 karakter
                    why = ("label umum '%s' sama, %.1f m; deret %s-n tidak tumpang (celah %.0f m, antarunit %.0f m): "
                           "kemungkinan unit berbeda, cek citra" % (lab, d, gu[0], rel["celah"], rel["jarak_unit"]))
                elif rel:
                    why = ("label umum '%s' sama, %.1f m; deret %s-n saling tumpang (celah %.0f m, antarunit %.0f m): "
                           "kemungkinan disurvei dua kali, cek citra" % (lab, d, gu[0], rel["celah"], rel["jarak_unit"]))
                keep = "Bila dari citra memang bangunan yang sama: " + keep[0].lower() + keep[1:] + \
                       " Bila berbeda: beri label unik/catat di remarks tambahan."
            if s.get("desain_dir"):
                keep += " Data cluster itu dari arsip desain tim (%s, %s)." % (
                    os.path.basename(os.path.dirname(s["desain_dir"].rstrip("\\/"))) + "\\" +
                    os.path.basename(s["desain_dir"].rstrip("\\/")), s.get("desain_tgl") or "?")
            elif s.get("apd"):
                keep += " Data cluster itu dari KMZ desain APD %s." % s["apd"]
            elif arsip_:
                keep += " Data cluster itu dari arsip HP Seranta (dicek %s)." % arsip_
            ket = ("%s (no. rumah %s) juga tercatat di cluster %s%s: %s. %s" % (
                h["hid"], nm, s["label"], (" baris %d" % q["row"]) if q.get("row") else "", why, keep))
            kind = {0: "HP_DUPLIKAT_LINTAS_CLUSTER", 1: "HP_DUPLIKAT_LINTAS_CLUSTER",
                    3: "WARN_HP_MUNGKIN_DUPLIKAT_LINTAS_CLUSTER", 4: "WARN_HP_MUNGKIN_DUPLIKAT_LINTAS_CLUSTER",
                    5: "WARN_HP_MUNGKIN_DUPLIKAT_LINTAS_CLUSTER", 6: "WARN_HP_MUNGKIN_DUPLIKAT_LINTAS_CLUSTER",
                    2: "INFO_HP_MUNGKIN_DUPLIKAT_LINTAS_CLUSTER"}[rank]
            # 3.15.8: nomor rumah sama di dua DERET penomoran berbeda (penomoran per RT/RW). Uji Tegal Pedagangan 23 Nov
            # 2026: Jl. Jeruk No 06-08 RW 04 RT 2 (sisi utara, deret No 01-22) dan No 06-08 RW 03 RT 03 (sisi selatan
            # +-25 m, deret sendiri) dilaporkan 'HP duplikat' sehingga kedua cluster di-reject. Bukan rumah yang sama bila
            # kedua cluster punya nomor tetangga (n+-1/n+-2) di jalan itu dekat titiknya dan tiap rumah ada di BOUNDARY
            # cluster-nya sendiri, tidak di BOUNDARY cluster lain.
            if rank == 1 and d > dup_near and _two_series(h, q, own, s):
                kind, rank = "INFO_HP_NOMOR_SAMA_DERET_BEDA", 2
                ket = ("%s (no. rumah %s) dan cluster %s%s memakai nomor rumah yang sama di jalan yang sama, berjarak %.1f m, "
                       "tetapi masing-masing bagian dari deret penomoran clusternya sendiri (nomor tetangga ada di kedua deret) "
                       "dan masing-masing di BOUNDARY clusternya: kemungkinan besar rumah berbeda (penomoran per RT/RW). "
                       "Cek citra bila ragu; bukan alasan reject." % (
                           h["hid"], nm, s["label"], (" baris %d" % q["row"]) if q.get("row") else "", d))
            if rank in (0, 1):
                n_dup += 1
            elif rank in (3, 4, 5, 6):
                n_warn += 1
            else:
                n_maybe += 1
            dup_pairs.append((h["hid"], nm, s["label"], d, rank))
            F.append({"x": h["x"], "y": h["y"], "kind": kind, "ket": ket, "val": round(d, 1),
                      "lim": DERET_DUP_M if id(h) in deret_ else {0: dup_exact, 1: (label_m if label_kind(norm_name(nm)) in ("seq", "name") else
                                                gen_m if label_kind(norm_name(nm)) == "gen" else
                                                (street_m if h.get("adr") and h.get("adr") == q.get("adr") else name_m)),
                              3: fuzzy_m, 4: bldg_m, 5: label_warn_m, 6: label_m, 2: dup_near}[rank],
                      "line": [(h["x"], h["y"]), (q["x"], q["y"])] if d > 0.05 else None,
                      "other": s["label"], "other_row": q.get("row"), "other_file": s.get("hpdb") or s.get("kmz")})
        if arsip_:
            # 3.15.60: cluster dari arsip HP hanya dipakai untuk HP duplikat (BOUNDARY/tiang/jalur tidak diarsipkan)
            res.setdefault("arsip_used", []).append((s["label"], arsip_, len(F) - nF_))
            continue
        # BOUNDARY identik (poligon yang sama disalin ke KMZ beberapa cluster; review Jambi Suka Karya 2026: 7 KMZ RT memuat
        # BOUNDARY 'RT 014 SUKA KARYA KOTA BARU' yang sama persis): satu akar masalah untuk seluruh paket wilayah. Dilaporkan
        # SEKALI per cluster sebagai boundary induk (lihat setelah perulangan), bukan per pasangan cluster dan bukan per HP.
        same_bnd = bool(own_fp) and own_fp == bnd_fingerprint(s.get("bnd"))
        if same_bnd:
            res["bnd_same"].append(s)
        sb_ = [] if same_bnd else s["bnd"]
        ob_ = [] if same_bnd else own["bnd"]
        ov_ = None          # 3.10.0: data irisan pasangan ini untuk rekap grup (luas, HP di irisan kedua sisi)
        # ---- 5. Satu PIC desain / jaringan bersama (temuan review Jambi & Minahasa 2026) ----
        # Beberapa cluster sering didesain satu PIC sebagai SATU jaringan: tiang dipakai bersama (tercatat di dua KMZ),
        # kabel tersambung, satu cluster tersisip sebagai sub-folder KMZ cluster lain, BAKP yang sama, BOUNDARY
        # berdampingan/tumpang tindih. Per cluster semua itu tidak terlihat; di sini dikumpulkan sebagai sinyal.
        sp = shared_poles(own.get("poles") or [], s.get("poles") or [], pole_same_m)
        conn = lines_connected(own.get("lines") or [], s.get("lines") or [])
        # 3.10.0: panjang berimpit dihitung dua arah dan diambil yang terbesar, supaya kedua cluster melaporkan angka
        # yang sama (dulu RT 08->RT 16 45 m tetapi RT 16->RT 08 48 m untuk pasangan yang sama)
        if conn:
            rt_a = shared_route_m(own.get("lines") or [], s.get("lines") or [])
            rt_b = shared_route_m(s.get("lines") or [], own.get("lines") or [])
            rt_m = max(rt_a, rt_b, key=lambda t: (round(t[0], 3), t[1] is not None))[0]
        else:
            rt_m = 0.0
        rt_dup = rt_m >= route_dup_m
        gap_b = _bnd_gap_m(own.get("bnd") or [], s.get("bnd") or [])
        same_bakp = bool(own.get("bakp_sha")) and own.get("bakp_sha") == s.get("bakp_sha")
        sib_ids = s.get("ids_hpdb") or set()
        own_ids = own.get("ids_hpdb") or set()
        emb_in_own = sorted(i_ for i_ in (own.get("folder_ids") or {}) if i_ in sib_ids)
        emb_in_sib = sorted(i_ for i_ in (s.get("folder_ids") or {}) if i_ in own_ids)
        sig = []
        if sp:
            sig.append("%d tiang sama koordinat" % len(sp))
        if conn:
            sig.append("jalur kabel tersambung")
        if rt_dup:
            sig.append("jalur berimpit +-%.0f m" % rt_m)
        if emb_in_own:
            sig.append("KMZ cluster ini memuat folder cluster %s" % ", ".join(emb_in_own))
        if emb_in_sib:
            sig.append("KMZ %s memuat folder cluster ini" % s["label"])
        if same_bakp:
            sig.append("file BAKP identik")
        if same_bnd:
            sig.append("BOUNDARY identik%s" % ((" ('%s')" % own.get("bnd_name")) if own.get("bnd_name") else ""))
        elif gap_b is not None and gap_b <= 5.0:
            sig.append("BOUNDARY %s" % ("tumpang tindih/bersinggungan" if gap_b == 0 else "berdampingan %.0f m" % gap_b))
        one_net = bool(sp or conn or emb_in_own or emb_in_sib)
        maybe = (not one_net) and bool(same_bakp or (gap_b is not None and gap_b <= 5.0)) and gap <= pic_gap_m
        # ---- 3.11.0: toleransi boundary bertumpuk dalam 1 PIC / berdampingan (revisi pembuat, 5 Nov 2026) ----
        # Boundary wilayah RT/RW/lingkungan yang didesain satu PIC atau berdampingan BOLEH bertumpuk; yang tetap salah
        # adalah boundary yang masuk ke FUNNEL lain. Pasangan ditoleransi bila (1) satu jaringan / 1 PIC / berdampingan,
        # (2) funnel kedua cluster sama, atau - bila funnel tidak bisa dicek (tanpa data referensi) - ada bukti satu
        # wilayah induk (BAKP/TSSR identik, BOUNDARY induk sama). Funnel berbeda = LINTAS FUNNEL, tetap ERROR.
        same_tssr = bool(own.get("tssr_sha")) and own.get("tssr_sha") == s.get("tssr_sha")
        of_, sf_ = own.get("funnel_key") or "", s.get("funnel_key") or ""
        beda_funnel = bool(of_ and sf_ and of_ != sf_)
        # 3.14.0 (diuji lalu DITOLAK): nama wilayah induk yang sama BUKAN bukti satu funnel. Uji di QGIS pengguna dengan
        # data funnel asli: 7 lingkungan KAKASKASEN (Tomohon) masing-masing funnel sendiri -> bila nama dipakai, tiang
        # saudara lintas funnel ikut dihitung dan LINGKUNGAN 7 lolos 'Approve dgn catatan' padahal seharusnya Reject.
        # Tanpa data funnel/dokumen, boundary bertumpuk tetap tidak ditoleransi (aman), dengan catatan funnel belum dicek.
        satu_induk = (bool(of_) and of_ == sf_) or ((not of_ or not sf_) and bool(same_bakp or same_tssr or same_bnd))
        tol = bool(tol_1pic) and bool(one_net or maybe) and satu_induk and not beda_funnel
        fun_txt = (" LINTAS FUNNEL: funnel cluster ini '%s', cluster %s di funnel '%s'." % (
            own.get("funnel") or of_, s["label"], s.get("funnel") or sf_)) if beda_funnel else ""
        why_tol = ("funnel sama '%s'" % (own.get("funnel") or of_)) if of_ and of_ == sf_ else \
            ("satu wilayah induk: %s" % ", ".join(w_ for w_, ok_w in (("BAKP identik", same_bakp), ("TSSR identik", same_tssr),
                                                                     ("BOUNDARY induk sama", same_bnd)) if ok_w))
        # ---- 3.15.8: SIAPA PENYEBABNYA (funnel pemilik) ----
        # Dulu tiang ganda dan boundary bertumpuk lintas funnel menjadi alasan reject di KEDUA cluster. Uji Tomohon Matani
        # Satu (23 Nov 2026): 3 tiang baru berada di funnel & boundary Lingkungan 3 tetapi juga dicatat KMZ Lingkungan 4;
        # boundary Lingkungan 2 masuk 48 m ke funnel Lingkungan 3 dan memuat HP Lingkungan 3. Lingkungan 3 benar di kedua
        # hal, tetapi ikut di-reject. Sekarang titik dinilai menurut funnel (poligon funnel kedua cluster berbeda): yang
        # benar (di funnel sendiri, bukan di funnel saudara) cukup catatan; yang keluar dari funnelnya tetap alasan reject.
        ofp_, sfp_ = own.get("funnel_poly"), s.get("funnel_poly")
        fun_ok = bool(beda_funnel and ofp_ and sfp_)

        def _owner(x_, y_):
            """'own' / 'sib' / None menurut funnel (bila kedua funnel berbeda dan diketahui)."""
            if not fun_ok:
                return None
            a_, b_ = in_poly(x_, y_, ofp_), in_poly(x_, y_, sfp_)
            return "own" if a_ and not b_ else ("sib" if b_ and not a_ else None)
        # ---- 2. HP cluster ini di dalam BOUNDARY cluster saudara ----
        # BOUNDARY induk/gabungan (review Jambi 2026: KMZ Bagan Pete RT 04 masih memuat BOUNDARY 390 HP sebelum dipecah,
        # sehingga 158 HP Pinang Merah dan 85 HP Simpang Rimbo 'masuk BOUNDARY cluster saudara'). Bila BOUNDARY satu
        # cluster menelan sebagian besar HP cluster lain, akar masalahnya satu: BOUNDARY itu belum dipotong. Kesalahan
        # dilaporkan sekali di cluster pemilik BOUNDARY besar (ERROR), di cluster lain cukup satu catatan.
        own_in_s = [h for h in own["hp"] if sb_ and in_poly_any(h["x"], h["y"], sb_)]
        s_in_own = [q for q in s["hp"] if ob_ and in_poly_any(q["x"], q["y"], ob_)]
        sib_induk = bool(sb_) and len(own_in_s) >= max(5, induk_frac * len(own["hp"]))
        own_induk = bool(ob_) and len(s_in_own) >= max(5, induk_frac * len(s["hp"]))
        if sib_induk:
            n_induk_info += 1
            c0 = own_in_s[len(own_in_s) // 2]
            F.append({"x": c0["x"], "y": c0["y"], "kind": "INFO_HP_DI_BOUNDARY_INDUK_CLUSTER_LAIN",
                      "ket": "%d dari %d HP cluster ini%s berada di dalam BOUNDARY cluster %s, yang ternyata memuat sebagian "
                             "besar cluster ini: BOUNDARY %s kemungkinan masih BOUNDARY induk/gabungan sebelum dipecah. "
                             "Perbaiki BOUNDARY di cluster %s; di cluster ini cukup dicatat (bukan HP salah cluster)."
                             % (len(own_in_s), len(own["hp"]), _rows_txt(own_in_s), s["label"], s["label"], s["label"]),
                      "val": len(own_in_s), "lim": None, "line": None, "other": s["label"], "unit": "HP"})
        if sb_ and not sib_induk:
            for h in own["hp"]:
                if id(h) in dup_own:
                    continue                             # satu akar masalah, satu temuan (sudah di duplikat)
                inside = [b for b in sb_ if in_poly(h["x"], h["y"], b)]
                if not inside:
                    continue
                dep = max(edge_dist_m(h["x"], h["y"], b) for b in inside)
                own_in = bool(ob_) and any(in_poly(h["x"], h["y"], b) for b in ob_)
                tail = (" BOUNDARY cluster ini dan %s tumpang tindih di titik ini." % s["label"]) if own_in else ""
                if dep > bnd_tol and tol:
                    n_in_tol += 1
                    po_ = _nearest_pole(h["x"], h["y"], own["poles"])
                    ps_ = _nearest_pole(h["x"], h["y"], s["poles"])
                    hint_ = (" Tiang terdekat ada di cluster %s (%.0f m, di cluster ini %.0f m): pertimbangkan rumah ini "
                             "masuk cluster %s." % (s["label"], ps_, po_, s["label"])) \
                        if po_ is not None and ps_ is not None and ps_ + 10.0 < po_ else ""
                    F.append({"x": h["x"], "y": h["y"], "kind": "INFO_HP_DI_BOUNDARY_SAUDARA_1PIC",
                              "ket": "%s (no. rumah %s) %.1f m di dalam BOUNDARY cluster %s - 1 PIC/berdampingan, %s: "
                                     "boundary bertumpuk diterima, bukan alasan reject. Pastikan rumah ini hanya tercatat di "
                                     "HPDB satu cluster.%s" % (h["hid"], h["hn"] or "-", dep, s["label"], why_tol, hint_),
                              "val": round(dep, 1), "lim": bnd_tol, "line": None, "other": s["label"]})
                elif dep > bnd_tol and _owner(h["x"], h["y"]) == "own":
                    # rumah ini di funnel cluster ini (benar); BOUNDARY saudara yang masuk ke funnel cluster ini
                    F.append({"x": h["x"], "y": h["y"], "kind": "INFO_HP_BENAR_BOUNDARY_SAUDARA_MASUK",
                              "ket": "%s (no. rumah %s) %.1f m di dalam BOUNDARY cluster %s, tetapi rumah ini berada di funnel "
                                     "cluster ini '%s' (benar di cluster ini). BOUNDARY cluster %s yang masuk ke funnel cluster "
                                     "ini: perbaikan di cluster %s, bukan alasan reject cluster ini."
                                     % (h["hid"], h["hn"] or "-", dep, s["label"], own.get("funnel") or "", s["label"],
                                        s["label"]),
                              "val": round(dep, 1), "lim": bnd_tol, "line": None, "other": s["label"]})
                elif dep > bnd_tol:
                    n_in += 1
                    F.append({"x": h["x"], "y": h["y"], "kind": "HP_DI_BOUNDARY_CLUSTER_LAIN",
                              "ket": "%s (no. rumah %s) berada %.1f m di dalam BOUNDARY cluster %s (> %.0f m).%s%s Tentukan "
                                     "satu cluster pemilik rumah ini; keluarkan dari cluster yang lain dan rapikan BOUNDARY."
                                     % (h["hid"], h["hn"] or "-", dep, s["label"], bnd_tol, tail, fun_txt),
                              "val": round(dep, 1), "lim": bnd_tol, "line": None, "other": s["label"]})
                else:
                    n_edge += 1
                    F.append({"x": h["x"], "y": h["y"], "kind": "INFO_HP_TEPI_BOUNDARY_CLUSTER_LAIN",
                              "ket": "%s (no. rumah %s) %.1f m di dalam tepi BOUNDARY cluster %s (dalam toleransi GPS %.0f m)"
                                     % (h["hid"], h["hn"] or "-", dep, s["label"], bnd_tol),
                              "val": round(dep, 1), "lim": bnd_tol, "line": None, "other": s["label"]})
        # ---- 3. BOUNDARY tumpang tindih ----
        if ob_ and sb_ and own_induk:
            n_ov += 1
            n_induk += 1
            c0 = s_in_own[len(s_in_own) // 2]
            F.append({"x": c0["x"], "y": c0["y"], "kind": "BOUNDARY_MEMUAT_CLUSTER_LAIN",
                      "ket": "BOUNDARY cluster ini memuat %d dari %d HP cluster %s%s: BOUNDARY masih BOUNDARY induk/gabungan "
                             "(belum dipotong sesuai HP cluster ini). Gambar ulang BOUNDARY hanya di sekitar HP cluster ini."
                             % (len(s_in_own), len(s["hp"]), s["label"], _rows_txt(s_in_own)),
                      "val": len(s_in_own), "lim": None, "line": None, "other": s["label"], "unit": "HP"})
        elif ob_ and sb_ and sib_induk:
            n_ov += 1
            c0 = own_in_s[len(own_in_s) // 2]
            F.append({"x": c0["x"], "y": c0["y"], "kind": "INFO_BOUNDARY_BERIRISAN_CLUSTER_LAIN",
                      "ket": "BOUNDARY cluster ini berada di dalam BOUNDARY induk/gabungan cluster %s (lihat catatan BOUNDARY "
                             "induk); perbaikan ada di cluster %s." % (s["label"], s["label"]),
                      "val": None, "lim": None, "line": None, "other": s["label"]})
        elif ob_ and sb_:
            area, c, samples = overlap_area(ob_, sb_)
            area = round_area(area)
            if area > 0 and c:
                deep_own = [h for h in own["hp"] if in_poly_any(h["x"], h["y"], sb_) and in_poly_any(h["x"], h["y"], ob_)]
                deep_sib = [q for q in s["hp"] if in_poly_any(q["x"], q["y"], sb_) and in_poly_any(q["x"], q["y"], ob_)]
                # lebar irisan = jarak terjauh sampel irisan dari tepi poligon terdekat (pendekatan setengah lebar)
                width = 2.0 * max((min(edge_dist_m(x, y, b) for b in ob_ + sb_) for x, y in samples), default=0)
                serious = bool(deep_own or deep_sib) and width > bnd_tol
                # 3.15.8: irisan yang seluruhnya di funnel cluster ini = BOUNDARY saudara yang masuk (perbaikan di saudara);
                # irisan di funnel saudara = BOUNDARY cluster ini yang masuk (tetap alasan reject di sini)
                pts_ = list(samples or []) + [c]
                own_side = fun_ok and pts_ and sum(1 for x_, y_ in pts_ if _owner(x_, y_) == "own") >= 0.8 * len(pts_)
                sib_side = fun_ok and pts_ and sum(1 for x_, y_ in pts_ if _owner(x_, y_) == "sib") >= 0.8 * len(pts_)
                if serious and sib_side and not tol:
                    fun_txt = (" BOUNDARY cluster ini masuk ke funnel cluster %s '%s': gambar ulang BOUNDARY cluster ini "
                               "sesuai funnelnya sendiri '%s'." % (s["label"], s.get("funnel") or "", own.get("funnel") or ""))
                ov_ = {"m2": area, "width": round(width, 1), "serious": serious, "tolerated": tol, "beda_funnel": beda_funnel,
                       "own_rows": sorted(int(h["row"]) for h in deep_own if h.get("row")),
                       "sib_rows": sorted(int(q["row"]) for q in deep_sib if q.get("row")),
                       "n_own": len(deep_own), "n_sib": len(deep_sib),
                       "fault": "sib" if (serious and own_side and not tol) else ("own" if serious and sib_side else "")}
                n_ov += 1
                if serious and own_side and not tol:
                    F.append({"x": c[0], "y": c[1], "kind": "INFO_BOUNDARY_SAUDARA_MASUK_FUNNEL_INI",
                              "ket": "BOUNDARY cluster %s masuk ke funnel cluster ini '%s' (irisan +-%.0f m2, lebar +-%.0f m; "
                                     "%d HP cluster ini di irisan%s). HP & BOUNDARY cluster ini sudah sesuai funnelnya: "
                                     "perbaikan (gambar ulang BOUNDARY) di cluster %s, bukan alasan reject cluster ini."
                                     % (s["label"], own.get("funnel") or "", area, width, len(deep_own), _rows_txt(deep_own),
                                        s["label"]),
                              "val": round(area, 0), "lim": None, "line": None, "other": s["label"], "unit": "m2"})
                else:
                    F.append({"x": c[0], "y": c[1],
                              "kind": ("INFO_BOUNDARY_BERIRISAN_1PIC" if serious and tol else
                                       "WARN_BOUNDARY_BERIRISAN_CLUSTER_LAIN" if serious else
                                       "INFO_BOUNDARY_BERIRISAN_CLUSTER_LAIN"),
                              "ket": "BOUNDARY cluster ini tumpang tindih dengan BOUNDARY cluster %s: luas irisan +-%.0f m2, "
                                     "lebar maks +-%.0f m; di dalam irisan ada %d HP cluster ini%s dan %d HP cluster %s%s. %s"
                                     % (s["label"], area, width, len(deep_own), _rows_txt(deep_own), len(deep_sib),
                                        s["label"], _rows_txt(deep_sib),
                                        ("Boundary bertumpuk dalam 1 PIC/berdampingan (%s): diterima, bukan alasan reject; "
                                         "pastikan setiap rumah hanya di HPDB satu cluster." % why_tol) if serious and tol else
                                        ("Rapikan garis BOUNDARY agar satu rumah hanya masuk satu cluster." + fun_txt)
                                        if serious else
                                        "Irisan tipis di garis batas bersama (wajar untuk garis yang digambar tangan)."),
                              "val": round(area, 0), "lim": None, "line": None, "other": s["label"], "unit": "m2"})
        # ---- 4. ID cluster dipakai cluster lain ----
        own_h, own_o = own.get("ids_hpdb", set()), own.get("ids_other", set())
        same_any = (own_h | own_o) & (s["ids_hpdb"] | s["ids_other"])
        if same_any:
            n_id += 1
            ids = ", ".join(sorted(same_any))
            where = []
            if s["ids_hpdb"] & same_any:
                where.append("nama file HPDB")
            if s["kmz"] and ids_in(s["kmz"]) & same_any:
                where.append("nama file KMZ")
            if ids_in(s["doc"]) & same_any:
                where.append("nama dokumen di dalam KMZ")
            if own_h & s["ids_hpdb"]:
                kind, lead = "WARN_ID_CLUSTER_GANDA", "HPDB cluster ini dan HPDB cluster %s memakai ID cluster yang sama %s." % (s["label"], ids)
            elif (own_o & s["ids_hpdb"]) and not (own_h & same_any):
                kind, lead = ("WARN_ID_CLUSTER_GANDA", "KMZ/folder cluster ini memakai ID %s, padahal ID itu tercantum di nama "
                              "HPDB cluster %s (kemungkinan salin-tempel nama file)." % (ids, s["label"]))
            else:
                kind, lead = "INFO_ID_CLUSTER_SAMA_DI_CLUSTER_LAIN", "ID cluster %s juga dipakai cluster %s (%s)." % (
                    ids, s["label"], ", ".join(where) or "nama file")
            F.append({"x": own["hp"][0]["x"], "y": own["hp"][0]["y"], "kind": kind,
                      "ket": lead + " Pastikan setiap cluster memakai ID-nya sendiri di HPDB, KMZ dan BAKP; bila ini ID "
                                    "induk Funnel yang memang dipakai bersama, cukup dicatat.",
                      "val": None, "lim": None, "line": None, "other": s["label"]})
        # ---- 5. (sinyal dihitung lebih awal, lihat sebelum langkah 2) ----
        ok_ = own.get("pole_kinds") or []
        sk_ = s.get("pole_kinds") or []
        sp_kinds = [((ok_[t[5]] if t[5] < len(ok_) else ""), (sk_[t[6]] if t[6] < len(sk_) else "")) for t in sp]
        if one_net or maybe:
            res["pic"].append({"label": s["label"], "kode": s["kode"], "n_hp": len(s["hp"]), "one_net": one_net,
                               "signals": sig, "shared": sp, "ids": sorted(sib_ids), "dir": s.get("dir"),
                               "route_m": round(rt_m) if rt_dup else 0,
                               "gap_m": None if gap_b is None else round(gap_b, 1), "overlap": ov_,
                               "pole_kinds": sp_kinds, "same_bakp": same_bakp,
                               "same_tssr": same_tssr, "tolerated": tol, "beda_funnel": beda_funnel,
                               "funnel": s.get("funnel") or "", "poles": list(s.get("poles") or []),
                               # tiang <= 5 m dari jalur cluster saudara = dilewati jalurnya (akurasi GPS ponsel 4,9 m,
                               # GPS.gov; review Suka Karya: 98% tiang KMZ <= 5 m dari jalurnya sendiri, hanya 68% <= 2 m)
                               "pole_on_route": [any(_pt_seg_m(px_, py_, ln_[i_ - 1], ln_[i_]) <= POLE_ROUTE_M
                                                     for ln_ in (s.get("lines") or []) for i_ in range(1, len(ln_)))
                                                 for px_, py_, _n in (s.get("poles") or [])] if (tol or one_net) else [],
                               "pole_kinds_sib": list(s.get("pole_kinds") or []),
                               # 3.13.0: garis jalur cluster saudara (untuk menilai jalur terputus yang tersambung lewat saudara)
                               # 3.15.8: juga untuk SATU JARINGAN lintas funnel (topologi jalur dinilai bersama, lihat
                               # buat_input_desain 'WARN_JALUR_LINTAS_FUNNEL_1PIC'); toleransi tiang/HP tetap hanya satu funnel
                               "lines": [list(ln_) for ln_ in (s.get("lines") or [])] if (tol or one_net) else [],
                               "bnd": list(s.get("bnd") or []) if tol else [],
                               # 3.15.44: BOUNDARY saudara SATU JARINGAN (juga lintas funnel) hanya untuk menentukan di
                               # wilayah cluster mana bagian jalur bersama > batas berada (dinilai sekali, di cluster itu)
                               "bnd_net": list(s.get("bnd") or []) if (tol or one_net) else []})
        # Jalur berimpit TANPA tiang ganda bukan kesalahan: dua kabel distribusi boleh lewat ruas tiang yang sama
        # (Tomohon 2026: jalur Lingk. 2 berimpit 572 m dengan Lingk. 4 di atas 14 tiang Lingk. 4, tiang hanya tercatat
        # sekali). Yang salah adalah tiang yang dicatat di dua KMZ (temuan tiang ganda di atas). Jalur berimpit hanya
        # dipakai sebagai sinyal satu jaringan / 1 PIC dan keterangan pada temuan tiang ganda.
        # 3.15.8: tiang ganda di funnel cluster INI (bukan di funnel saudara) = tiang milik cluster ini; yang salah adalah
        # KMZ saudara yang ikut mencatatnya -> di sini cukup catatan, di saudara tetap alasan reject (BOQ ganda)
        sp_own = [t for t in sp if _owner(t[0], t[1]) == "own"]
        if sp_own:
            F.append({"x": sp_own[0][0], "y": sp_own[0][1], "kind": "INFO_TIANG_MILIK_CLUSTER_INI_DICATAT_SAUDARA",
                      "ket": "%d tiang di funnel cluster ini '%s' juga dicatat di KMZ cluster %s (koordinat sama): %s. "
                             "Tiang milik cluster ini; cluster %s yang harus menghapusnya dari KMZ/BOQ-nya (jalurnya boleh "
                             "menumpang tiang ini). Bukan alasan reject cluster ini."
                             % (len(sp_own), own.get("funnel") or "", s["label"],
                                "; ".join("%.6f, %.6f" % (t[1], t[0]) for t in sp_own[:4]) + (" ..." if len(sp_own) > 4 else ""),
                                s["label"]),
                      "val": len(sp_own), "lim": None, "line": None, "other": s["label"], "unit": "tiang",
                      "pts": [(t[0], t[1]) for t in sp_own]})
            keep_ = [i_ for i_, t in enumerate(sp) if t not in sp_own]
            sp, sp_kinds = [sp[i_] for i_ in keep_], [sp_kinds[i_] for i_ in keep_]
        if sp:
            own_by_sib_ = fun_ok and all(_owner(t[0], t[1]) == "sib" for t in sp)
            n_h = sum(1 for t in sp if t[4] > 0.05)
            # 3.10.0: bedakan tiang BARU ganda (BOQ tiang baru dihitung dua kali) dari tiang EKSISTING yang dipakai dua
            # cluster (bukan BOQ tiang baru; yang ganda adalah catatan sewa/attachment). Review Suka Karya 2026: tiang EP di
            # RT 05 = TE di RT 06 dilaporkan 'BOQ ganda'. Kode temuan & tingkat tetap sama (status cluster tidak bergeser).
            n_new = sum(1 for a_, b_ in sp_kinds if "new" in (a_, b_))
            n_ex = sum(1 for a_, b_ in sp_kinds if a_ == "existing" and b_ == "existing")
            n_unk = len(sp) - n_new - n_ex
            code_diff = [(t[2], t[3]) for t in sp if norm_name(t[2]) != norm_name(t[3])]
            jenis = []
            if n_new:
                jenis.append("%d tiang BARU (BOQ tiang baru ganda)" % n_new)
            if n_ex:
                jenis.append("%d tiang EKSISTING di kedua cluster (bukan BOQ tiang baru; catat sekali sebagai tiang "
                             "bersama agar sewa/attachment tidak dihitung dua kali)" % n_ex)
            if n_unk:
                jenis.append("%d tiang jenis tidak terbaca" % n_unk)
            F.append({"x": sp[0][0], "y": sp[0][1], "kind": "WARN_TIANG_GANDA_LINTAS_CLUSTER",
                      "ket": ("%d tiang cluster ini juga tercatat di KMZ cluster %s (koordinat sama <= %.1f m): %s. Jenis: %s.%s "
                              + ("Tiang ini berada di funnel cluster %s, bukan di funnel cluster ini: hapus dari KMZ/BOQ "
                                 "cluster ini (jalur boleh menumpang tiang cluster tersebut)." % s["label"].replace("%", "%%")
                                 if own_by_sib_ else
                                 "Satu tiang fisik hanya boleh dihitung di satu cluster; tentukan cluster pemiliknya, di "
                                 "cluster lain jadikan tiang existing/bersama."))
                             % (len(sp), s["label"], pole_same_m,
                                "; ".join("%.6f, %.6f" % (t[1], t[0]) for t in sp[:4]) + (" ..." if len(sp) > 4 else ""),
                                "; ".join(jenis),
                                (" Nama/kode tiang beda di kedua KMZ: %s." % ", ".join(
                                    "%s vs %s" % c_ for c_ in code_diff[:3])) if code_diff else "")
                             + (" Jalur kabel kedua cluster berimpit +-%.0f m." % rt_m if rt_dup else ""),
                      "val": len(sp), "lim": None, "line": None, "other": s["label"], "unit": "tiang",
                      "pts": [(t[0], t[1]) for t in sp], "n_shift": n_h})
    if res["bnd_same"]:
        same = res["bnd_same"]
        inside = [q for x in same for q in x["hp"] if in_poly_any(q["x"], q["y"], own["bnd"])]
        c0 = inside[len(inside) // 2] if inside else own["hp"][0]
        n_ov += 1
        n_induk += 1
        F.append({"x": c0["x"], "y": c0["y"], "kind": "BOUNDARY_MEMUAT_CLUSTER_LAIN",
                  "ket": "BOUNDARY cluster ini identik dengan BOUNDARY %d cluster lain%s (%s): boundary wilayah/funnel induk "
                         "yang disalin ke setiap KMZ, belum dipotong per cluster; memuat %d HP cluster lain. Gambar ulang "
                         "BOUNDARY tiap cluster hanya di sekitar HP-nya." % (
                             len(same), (" '%s'" % own["bnd_name"]) if own.get("bnd_name") else "",
                             ", ".join(x["label"] for x in same[:6]) + (" ..." if len(same) > 6 else ""), len(inside)),
                  "val": len(same), "lim": None, "line": None, "other": ", ".join(x["label"] for x in same),
                  "unit": "cluster"})
    if res["pic"]:
        tot = len(own["hp"]) + sum(g["n_hp"] for g in res["pic"])
        spl = int(math.ceil(tot / float(hp_per_spl or 32)))
        net = [g for g in res["pic"] if g["one_net"]]
        x0, y0 = own["hp"][0]["x"], own["hp"][0]["y"]
        F.append({"x": x0, "y": y0, "kind": "INFO_SATU_PIC_DESAIN",
                  "ket": "Cluster ini %s dengan: %s. Total %d HP (butuh %d splitter 1x%d; %s). Review sebagai satu "
                         "paket: tiang bersama dihitung sekali, BOUNDARY tidak saling masuk, HP tidak ganda, colo/FDT "
                         "direncanakan bersama." % (
                             "SATU JARINGAN (1 PIC desain)" if net else "kemungkinan satu PIC desain (jaringan terpisah)",
                             "; ".join("%s [%s]" % (g["label"], ", ".join(g["signals"])) for g in res["pic"]),
                             tot, spl, ratio,
                             "muat 1 FDT %d HP" % fdt_cap if tot <= fdt_cap else "lebih dari 1 FDT %d HP" % fdt_cap),
                  "val": tot, "lim": fdt_cap, "line": None, "other": ", ".join(g["label"] for g in res["pic"])})
    res["counts"] = {"dup": n_dup, "warn": n_warn, "maybe": n_maybe, "in_bnd": n_in, "edge": n_edge, "overlap": n_ov, "id": n_id,
                     "in_bnd_1pic": n_in_tol,
                     "pole_shared": sum(len(g["shared"]) for g in res["pic"]), "pic": len(res["pic"]),
                     "route_m": sum(g.get("route_m", 0) for g in res["pic"]),
                     "induk": n_induk, "induk_info": n_induk_info}
    # ---- laporan teks ----
    R.append("LINTAS CLUSTER (cluster saudara di folder yang sama / folder pembanding)")
    if not res["used"]:
        n_cand = sum(1 for x in sibs if x is not None)
        if not n_cand:
            # bedakan 'tidak ada folder' dari 'ada tetapi jauh': dulu keduanya tertulis 'radius 2 km' sehingga kegagalan
            # menemukan folder saudara (mode KMZ saja, review Tomohon 2026) tampak seperti hasil pemeriksaan
            R.append("  Cluster saudara dibandingkan : 0 (tidak ada folder cluster lain di folder induk / folder pembanding)")
        else:
            R.append("  Cluster saudara dibandingkan : 0 (%d folder cluster lain ditemukan, tidak ada yang dalam radius %.0f km "
                     "atau semuanya versi lain cluster ini)" % (n_cand, near_km))
    else:
        R.append("  Cluster saudara dibandingkan : %d" % len(res["used"]))
        for s in res["used"]:
            R.append("    - %-34s %4d HP (%s)%s%s" % (s["label"][:34], len(s["hp"]), s["hp_src"],
                                                    ", BOUNDARY %d" % len(s["bnd"]) if s["bnd"] else ", tanpa BOUNDARY",
                                                    ("; " + "; ".join(s["note"])) if s["note"] else ""))
    for nm, why in res["skipped"]:
        R.append("    ~ diabaikan: %s (%s)" % (nm, why))
    ars_ = [a for a in res.get("arsip_used") or [] if a[1] not in ("KMZ APD", ARSIP_DESAIN_TANDA)]
    ard_ = [a for a in res.get("arsip_used") or [] if a[1] == ARSIP_DESAIN_TANDA]
    apd_ = [a for a in res.get("arsip_used") or [] if a[1] == "KMZ APD"]
    if ars_:
        R.append("  Arsip HP (cluster yang sudah dicek, %s): %d cluster dibandingkan (HP duplikat saja)" % (
            "ARSIP_HP_CLUSTER*.json", len(ars_)))
        for nm, tg, nf in ars_:
            R.append("    - %-34s dicek %s: %d temuan HP" % (nm[:34], tg, nf))
    if apd_:
        # 3.15.64: KMZ desain APD (folder HP) di folder referensi / folder induk cluster
        R.append("  KMZ desain APD (folder HP desain lama): %d desain dibandingkan (HP duplikat saja)" % len(apd_))
        for nm, tg, nf in apd_:
            R.append("    - %-60s: %d temuan HP" % (nm[:60], nf))
    ai_ = own.get("arsip_desain_info")
    if ai_:
        # 3.15.65: arsip desain tim (folder Drive 'FTTH IOH')
        R.append("  Arsip desain tim (%s): %s; %d folder desain, %d dibaca baru, %d dalam radius %.0f km -> %d dibandingkan "
                 "(HP duplikat saja)%s" % ("; ".join(ai_["akar"]), ai_["cakup"], ai_["n_folder"], ai_["n_baca"],
                                          ai_["n_dekat"], near_km, len(ard_),
                                          ("; gagal dibaca: " + "; ".join(ai_["gagal"][:3])) if ai_["gagal"] else ""))
        for c_ in ai_.get("salin") or []:
            R.append("    * %s" % c_)
        for nm, tg, nf in ard_:
            R.append("    - %-60s: %d temuan HP" % (nm[:60], nf))
    R.append("  HP duplikat lintas cluster    : %d (ERROR)" % n_dup)
    for hid, nm, other, d, rank in dup_pairs[:40]:
        if rank in (0, 1):
            R.append("    - %s no. rumah %-20s = cluster %s (%.1f m)" % (hid, nm[:20], other, d))
    R.append("  Mungkin duplikat (WARNING)    : %d (label sama %.0f-%.0f m, nama mirip <= %.0f m, titik berimpit <= %.0f m "
             "beda label)" % (n_warn, label_m, label_warn_m, fuzzy_m, bldg_m))
    R.append("  Kemungkinan duplikat lintas   : %d (info, 0,5-%.0f m, no. rumah kosong)" % (n_maybe, dup_near))
    R.append("  Aturan: koordinat <= %.1f m; label ?NNN/nama usaha sama <= %.0f m; nomor rumah sama <= %.0f m "
             "(<= %.0f m bila nama jalan sama)" % (dup_exact, label_m, name_m, street_m))
    R.append("  HP di dalam BOUNDARY cluster lain: %d (> %.0f m, ERROR); %d di tepi (info)" % (n_in, bnd_tol, n_edge))
    if n_in_tol:
        R.append("  HP di BOUNDARY cluster saudara 1 PIC (satu funnel/wilayah induk): %d - boundary bertumpuk diterima "
                 "(catatan, bukan alasan reject)" % n_in_tol)
    R.append("  BOUNDARY tumpang tindih       : %d cluster" % n_ov)
    if res["bnd_same"]:
        R.append("  BOUNDARY identik (induk)      : %d cluster%s -> boundary wilayah induk disalin ke setiap KMZ, belum "
                 "dipotong per cluster (ERROR, dilaporkan sekali)" % (
                     len(res["bnd_same"]), (" ('%s')" % own["bnd_name"]) if own.get("bnd_name") else ""))
    if n_induk:
        R.append("  ! BOUNDARY cluster ini memuat sebagian besar HP %d cluster lain (BOUNDARY induk/gabungan): ERROR" % n_induk)
    if n_induk_info:
        R.append("  HP di BOUNDARY induk cluster lain: %d cluster (perbaikan di cluster pemilik BOUNDARY, info)" % n_induk_info)
    if n_id:
        R.append("  ID cluster dipakai cluster lain: %d" % n_id)
    R.append("  Tiang tercatat di 2 cluster   : %d (WARNING; BOQ tiang tidak boleh ganda)" % res["counts"]["pole_shared"])
    R.append("  Jalur berimpit (info)         : %s (>= %.0f m searah <= 2 m; jalur bersama boleh, asal tiang tidak "
             "dicatat ganda)" % (", ".join("%s +-%d m" % (g["label"][:34], g["route_m"]) for g in res["pic"]
                                           if g.get("route_m")) or "0", route_dup_m))
    if res.get("seq_restart"):
        R.append("  Label urut (?NNN) diulang di  : %s -> label urut bukan pengenal lintas cluster (penomoran tiap "
                 "lingkungan mulai dari 1); duplikat dinilai dari koordinat & nama" % ", ".join(
                     x[:34] for x in res["seq_restart"]))
    if res["pic"]:
        tot = len(own["hp"]) + sum(g["n_hp"] for g in res["pic"])
        R.append("  SATU PIC DESAIN / JARINGAN BERSAMA:")
        for g in res["pic"]:
            R.append("    - %-34s %s: %s" % (g["label"][:34], "SATU JARINGAN" if g["one_net"] else "kemungkinan 1 PIC",
                                             "; ".join(g["signals"])))
        R.append("    Total HP grup %d -> %d splitter 1x%d (%d HP/splitter), %s" % (
            tot, int(math.ceil(tot / float(hp_per_spl or 32))), ratio, hp_per_spl,
            "muat 1 FDT %d HP" % fdt_cap if tot <= fdt_cap else "lebih dari kapasitas 1 FDT %d HP" % fdt_cap))
        R.append("    Saran review: periksa grup ini bersama (tiang bersama dihitung sekali, BOUNDARY tidak saling masuk, "
                 "HP tidak ganda, satu rencana FDT).")
    return res


def _rows_txt(pts, max_items=6):
    """' (baris 80, 81)' dari daftar HP ber-'row' (nomor baris HPDB asli); '' bila tidak ada nomor baris."""
    v = sorted({int(p["row"]) for p in pts if p.get("row")})
    if not v:
        return ""
    parts, a, b = [], v[0], v[0]
    for n in v[1:]:
        if n == b + 1:
            b = n
            continue
        parts.append((a, b))
        a = b = n
    parts.append((a, b))
    t = ["%d" % a if a == b else ("%d, %d" % (a, b) if b == a + 1 else "%d-%d" % (a, b)) for a, b in parts]
    return " (baris %s)" % (", ".join(t[:max_items]) + (" dst" if len(t) > max_items else ""))


def in_poly_any(x, y, polys):
    return any(in_poly(x, y, p) for p in polys)


def _keep_advice(own_lbl, sib_lbl, do, ds, po, ps):
    """Saran cluster pemilik rumah: di dalam BOUNDARY siapa, lalu tiang mana yang lebih dekat (kabel drop lebih pendek)."""
    io = do is not None and do > 0
    is_ = ds is not None and ds > 0
    if io and not is_:
        return "Saran: pertahankan di cluster ini (di dalam BOUNDARY-nya), hapus dari %s." % sib_lbl
    if is_ and not io:
        return "Saran: hapus dari cluster ini; rumah berada di dalam BOUNDARY %s." % sib_lbl
    if do is not None and ds is not None and abs(do - ds) >= 3.0:
        win = own_lbl if do > ds else sib_lbl
        return "Saran: pertahankan di %s (lebih dalam di BOUNDARY-nya: %.0f m vs %.0f m)." % (
            "cluster ini" if win == own_lbl else win, max(do, ds), min(do, ds))
    if po is not None and ps is not None and abs(po - ps) >= 3.0:
        win = "cluster ini" if po < ps else sib_lbl
        return "Saran: pertahankan di %s (tiang terdekat %.0f m vs %.0f m)." % (win, min(po, ps), max(po, ps))
    return "Tentukan satu cluster pemilik, lalu hapus dari cluster yang lain."


# ---------- 3.15.60: arsip HP cluster yang sudah dicek (folder data referensi) ----------
# Review TEGAL 18 Des 2026: PECABEAN RW 06 diajukan setelah GROBOG WETAN RW 07 lolos QC dan didesain. Design Lite kota
# itu hanya memuat FDT + kabel (tanpa titik HP), sehingga rumah yang sama di dua cluster tidak terlihat bila keduanya
# tidak ada di satu folder. Setiap run yang mencatat rencana colo juga menyimpan HP/BOUNDARY/tiang cluster ke
# ARSIP_HP_CLUSTER.json di folder referensi; run berikutnya membandingkan HP-nya (aturan HP duplikat lintas cluster yang
# sama) dengan cluster arsip <= 2 km yang tidak ada sebagai folder saudara. Arsip tidak pernah ikut terbit.
ARSIP_NAMA = "ARSIP_HP_CLUSTER.json"
ARSIP_HARI = 365


def _tgl_ord(s):
    try:
        d, m, y = [int(v) for v in str(s).split("-")]
        return y * 372 + m * 31 + d
    except (TypeError, ValueError):
        return 0


def arsip_baca(path):
    """{kode: entri}; {} bila file tidak ada / rusak."""
    import json
    if not path or not os.path.isfile(path):
        return {}
    try:
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
        c = d.get("cluster") if isinstance(d, dict) else None
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError) as e:
        _ = e
        return {}


def arsip_simpan(path, own, tanggal):
    """Tambah/ganti entri cluster ini (kunci = kode cluster). Entri > ARSIP_HARI hari dibuang. Tulis atomik."""
    c = arsip_baca(path)
    c[str(own["kode"])] = _arsip_entri(own, tanggal)
    _arsip_tulis(path, c, tanggal)


def _arsip_entri(own, tanggal):
    r7 = lambda v: round(float(v), 7)
    return {
        "label": own.get("label") or "", "kode": own["kode"], "tanggal": tanggal,
        "ids": sorted(str(i) for i in (own.get("ids_hpdb") or ())),
        "bbox": [r7(v) for v in own["bbox"]],
        "hp": [[r7(p["x"]), r7(p["y"]), p.get("hn") or "", p.get("hid") or "", p.get("row") or 0,
                p.get("adr") or "", p.get("blk") or ""] for p in own["hp"]],
        "bnd": [{"o": [[r7(pt[0]), r7(pt[1])] for pt in poly[0]],
                 "h": [[[r7(pt[0]), r7(pt[1])] for pt in ring] for ring in poly[1]]} for poly in (own.get("bnd") or [])],
        "poles": [[r7(pl[0]), r7(pl[1]), str(pl[2] or "") if len(pl) > 2 else ""] for pl in (own.get("poles") or [])]}


def _arsip_tulis(path, c, tanggal):
    import json
    batas = _tgl_ord(tanggal) - ARSIP_HARI
    c = {k: v for k, v in c.items() if _tgl_ord(v.get("tanggal")) >= batas}
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump({"versi": 1, "keterangan": "Arsip HP Seranta (data internal, jangan dibagikan)", "cluster": c}, f,
                  ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def arsip_isi(path, dirs, helpers, hari_ini, log=None):
    """3.15.60: isi arsip dari folder cluster lama di laptop (sekali jalan). Pembaca = load_cluster, sama persis dengan
    pembaca cluster saudara, jadi hasil banding dari arsip = hasil banding bila folder itu ditaruh sebagai saudara.
    Versi ganda satu cluster (kode sama atau ID HPDB sama): HPDB terbaru dipakai. Entri yang sudah ada dan tanggalnya
    tidak lebih lama (mis. hasil cek Seranta) tidak ditimpa. Tanggal entri = tanggal berkas HPDB.
    -> (jumlah ditambah/diganti, jumlah dilewati, catatan)"""
    import datetime as _d
    calon = {}
    catatan = []
    for d in dirs:
        try:
            s = load_cluster(d, helpers)
        except Exception as e:      # noqa: BLE001 - satu folder rusak tidak menghentikan yang lain
            catatan.append("%s: %s" % (os.path.basename(d), str(e)[:100]))
            continue
        if not s or s.get("far") or not s.get("hp") or s.get("hp_src") != "HPDB" or not s.get("hpdb"):
            catatan.append("%s: dilewati (HPDB tidak terbaca)" % os.path.basename(d))
            continue
        if not ids_cluster(s):
            catatan.append("%s: dilewati (tidak ada ID cluster di HPDB / nama folder)" % os.path.basename(d))
            continue
        mt = os.path.getmtime(s["hpdb"])
        kunci = str(s["kode"])
        lama = calon.get(kunci)
        if lama is None or mt > lama[0]:
            calon[kunci] = (mt, s)
    pilih = {}
    for kunci, (mt, s) in sorted(calon.items(), key=lambda kv: -kv[1][0]):
        ids = frozenset(ids_cluster(s))
        if any(ids & ids_cluster(v[1]) for v in pilih.values()):
            continue
        pilih[kunci] = (mt, s)
    c = arsip_baca(path)
    n_add, n_skip = 0, 0
    for kunci, (mt, s) in pilih.items():
        tgl = _d.date.fromtimestamp(mt).strftime("%d-%m-%Y")
        ada = c.get(kunci)
        if ada and _tgl_ord(ada.get("tanggal")) >= _tgl_ord(tgl):
            n_skip += 1
            continue
        own = dict(s)
        own["ids_hpdb"] = ids_cluster(s)       # ID dari HPDB + nama folder: versi lain cluster yang dicek tetap dikenali
        c[kunci] = _arsip_entri(own, tgl)
        n_add += 1
        if log:
            log("%s: %d HP (%s)" % (s.get("label") or kunci, len(s["hp"]), tgl))
    _arsip_tulis(path, c, hari_ini)
    return n_add, n_skip, catatan


def arsip_saudara(arsip, own, sibs, near_km=2.0):
    """Entri arsip sebagai cluster pembanding (hanya HP duplikat): bukan cluster ini (kode / ID cluster sama), bukan
    cluster yang sudah ada sebagai folder saudara, dan <= near_km dari cluster ini."""
    own_ids = {str(i) for i in (own.get("ids_hpdb") or ())}
    ada = {str(s.get("kode")) for s in sibs if s} | {str(own.get("kode"))}
    out = []
    for k in sorted(arsip):
        e = arsip[k]
        try:
            if str(e.get("kode")) in ada or (own_ids and own_ids & set(e.get("ids") or ())):
                continue
            bb = tuple(e["bbox"])
            if _bbox_gap_m(own["bbox"], bb) > near_km * 1000.0:
                continue
            hp = [{"x": h[0], "y": h[1], "hn": h[2], "hid": h[3], "row": h[4] or None, "adr": h[5], "blk": h[6]}
                  for h in e.get("hp") or []]
            out.append({"label": e.get("label") or k, "kode": e.get("kode") or k, "bbox": bb, "hp": hp,
                        "bnd": [([tuple(p) for p in poly["o"]], [[tuple(p) for p in r] for r in poly.get("h") or []])
                                for poly in e.get("bnd") or []],
                        "poles": [tuple(p) for p in e.get("poles") or []], "lines": [], "dir": "",
                        "arsip": e.get("tanggal") or "?", "ids_arsip": [str(i) for i in e.get("ids") or ()]})
        except (KeyError, TypeError, ValueError, IndexError) as ex:
            _ = ex
            continue
    return out


# ---------- 3.15.64: KMZ desain APD sebagai pembanding HP (TEGAL PEKAUMAN RW 01 vs RW 008, 21 Des 2026) ----------
# Desain lama (mis. '2292610176_APD Distribusi KMZ_RW 008 PEKAUMAN_3-06-2024.kmz', unduhan Salesforce/Design team) memuat
# folder HP dengan titik rumah desain itu. Design Lite hanya memuat kabel, sehingga dulu rumahnya tidak bisa dibandingkan
# (HP_DEKAT_DESAIN_LAMA = reject). KMZ APD yang ditaruh di folder referensi (atau subfolder 'APD'/'DESAIN') atau di folder
# induk cluster dibaca sebagai entri pembanding seperti arsip HP: hanya HP duplikat, aturan pasangan sama persis.
APD_POLA = re.compile(r"^\D{0,20}?(\d{9,12})_APD[^\\/]*\.km[lz]$", re.IGNORECASE)
APD_SUBFOLDER = re.compile(r"APD|DESAIN|DESIGN", re.IGNORECASE)
_APD_HP_FOLDER = re.compile(r"^\s*(HP|HOME\s*PASS(ES)?)\s*$", re.IGNORECASE)


APD_BUKAN = re.compile(r"FUNNEL|DESIGN\s*LITE|OBSTACLE|HPDB|RFS", re.IGNORECASE)
APD_MAKS_BYTE = 30 * 1024 * 1024


def apd_berkas(dirs, skip_ids=()):
    """[(id, path)] KMZ/KML desain APD di setiap folder `dirs` (tanpa rekursi) dan subfolder langsungnya yang bernama
    APD/DESAIN/DESIGN. ID di skip_ids (cluster ini) dilewati; path ganda dibuang.
    Berkas tanpa ID di nama (mis. 'TOMOHON SELATAN_LINGKUNGAN 1 & 2 TUMATANGTANG_RPS.kmz', TOMOHON LANSOT LKG 06,
    21 Des 2026) hanya dibaca dari subfolder APD/DESAIN (ditaruh pengguna dengan sengaja) -> id ''."""
    skip = {str(i) for i in skip_ids or ()}
    seen, out = set(), []
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        try:
            sub = [os.path.join(d, n) for n in sorted(os.listdir(d))
                   if APD_SUBFOLDER.search(n) and os.path.isdir(os.path.join(d, n))]
        except OSError:
            sub = []
        for c in [d] + sub:
            try:
                names = sorted(os.listdir(c))
            except OSError:
                continue
            for n in names:
                m = APD_POLA.match(n)
                p = os.path.join(c, n)
                if not os.path.isfile(p):
                    continue
                if m:
                    did = m.group(1)
                    if did in skip:
                        continue
                elif c != d and re.search(r"\.km[lz]$", n, re.I) and not ID_RX.search(n) and not APD_BUKAN.search(n):
                    did = ""
                else:
                    continue
                try:
                    if os.path.getsize(p) > APD_MAKS_BYTE:
                        continue
                except OSError:
                    continue
                k = os.path.normcase(os.path.abspath(p))
                if k not in seen:
                    seen.add(k)
                    out.append((did, p))
    return out


def apd_baca(path, pola=None):
    """Titik HP KMZ/KML desain APD: [(x, y, nama)] dari Placemark Point di folder bernama HP / HOMEPASS (di tingkat mana
    pun). Folder TAKE OUT dilewati. pola = nama folder HP lain (KMZ as-built endorsement)."""
    pola = pola or _APD_HP_FOLDER
    if path.lower().endswith(".kmz"):
        with zipfile.ZipFile(path) as z:
            kml = [n for n in z.namelist() if n.lower().endswith(".kml")]
            if not kml:
                return []
            kml.sort(key=lambda n: (n.lower() != "doc.kml", n))
            t = z.read(kml[0]).decode("utf-8", "replace")
    else:
        with io.open(path, encoding="utf-8", errors="replace") as f:
            t = f.read()
    out, stack = [], []
    for m in re.finditer(r"<Folder\b[^>]*>|</Folder>|<Placemark\b[^>]*>.*?</Placemark>", t, re.S):
        s = m.group(0)
        if s.startswith("<Folder"):
            nm = re.match(r"<Folder\b[^>]*>\s*<name>([^<]*)</name>", t[m.start():m.start() + 600])
            stack.append(nm.group(1).strip() if nm else "")
        elif s == "</Folder>":
            if stack:
                stack.pop()
        elif "<Point" in s and any(pola.match(f) for f in stack) and \
                not any(re.search(r"TAKE\s*OUT", f, re.I) for f in stack):
            co = re.search(r"<coordinates>\s*([-\d.eE+]+)\s*,\s*([-\d.eE+]+)", s)
            if not co:
                continue
            nm = re.search(r"<name>([^<]*)</name>", s)
            x, y = float(co.group(1)), float(co.group(2))
            if -180 <= x <= 180 and -90 <= y <= 90:
                out.append((x, y, (nm.group(1).strip() if nm else "")))
    return out


def apd_saudara(files, own, sibs, near_km=2.0):
    """Entri pembanding (seperti arsip_saudara) dari KMZ desain APD: bukan cluster ini, bukan cluster yang sudah
    dibandingkan sebagai folder saudara / arsip, <= near_km dari cluster ini. Satu ID beberapa berkas -> berkas terbaru."""
    own_ids = {str(i) for i in (own.get("ids_hpdb") or ())}
    ada = set(own_ids)
    for s in sibs:
        if s:
            ada |= ids_cluster(s)
    pilih = {}
    for did, p in files:
        if did and did in ada:
            continue
        try:
            mt = os.path.getmtime(p)
        except OSError:
            continue
        kunci = did or ("#" + os.path.normcase(os.path.abspath(p)))     # tanpa ID: tiap berkas sendiri
        if kunci not in pilih or mt > pilih[kunci][0]:
            pilih[kunci] = (mt, p)
    out = []
    for kunci in sorted(pilih):
        p = pilih[kunci][1]
        did = "" if kunci.startswith("#") else kunci
        try:
            pts = apd_baca(p)
        except (OSError, ValueError, zipfile.BadZipFile) as ex:
            _ = ex
            continue
        if not pts:
            continue
        bb = (min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts))
        if _bbox_gap_m(own["bbox"], bb) > near_km * 1000.0:
            continue
        nama = os.path.splitext(os.path.basename(p))[0]
        out.append({"label": nama, "kode": "APD_%s" % (did or nama), "bbox": bb,
                    "hp": [{"x": x, "y": y, "hn": n, "hid": "", "row": None, "adr": "", "blk": ""} for x, y, n in pts],
                    "bnd": [], "poles": [], "lines": [], "dir": "", "arsip": "KMZ APD", "apd": os.path.basename(p),
                    "ids_arsip": [did] if did else []})
    return out


# ---------- 3.15.65: ARSIP DESAIN tim (folder Google Drive 'FTTH IOH': <KOTA>\<ID>_<nama>\ APD KMZ + HPDB) ----------
# Folder desain di arsip dibaca dengan pembaca yang SAMA dengan cluster saudara (load_cluster: HPDB + KMZ), lalu dipakai
# seperti arsip HP (hanya HP duplikat; BOUNDARY/tiang desain lama tidak dinilai). Indeks per laptop (cache, bukan folder
# bersama): tiap folder desain dibaca sekali, dibaca ulang bila berkasnya berubah.
ARSIP_DESAIN_NAMA = ("FTTH IOH",)
ARSIP_DESAIN_TXT = "ARSIP_DESAIN.txt"
ARSIP_DESAIN_TANDA = "ARSIP DESAIN"
_ARSIP_DESAIN_VERSI = 1


def arsip_desain_akar(ref_dir=""):
    """Folder akar arsip desain yang ada di laptop ini (urutan: SERANTA_ARSIP_DESAIN, ARSIP_DESAIN.txt di folder
    referensi, lalu lokasi baku Google Drive for desktop / mirror / unduhan). SERANTA_ARSIP_DESAIN='-' = mati."""
    env = os.environ.get("SERANTA_ARSIP_DESAIN")
    if env is not None:
        return [] if env.strip() in ("", "-") else [p for p in env.split(os.pathsep) if os.path.isdir(p)]
    cands = []
    if ref_dir:
        cands += [b for b in _arsip_txt(ref_dir) if not ARSIP_DRIVE_RX.search(b) and not b.lower().endswith(".zip")]
        cands += [os.path.join(ref_dir, n) for n in ARSIP_DESAIN_NAMA]
    if os.name == "nt":
        for huruf in "DEFGHIJKLMNOPQRSTUVWXYZ":
            r = huruf + ":\\"
            for md in ("My Drive", "Drive Saya", "Drive Saya (Google)"):
                cands += [os.path.join(r, md, n) for n in ARSIP_DESAIN_NAMA]
            sd = os.path.join(r, "Shared drives")
            if os.path.isdir(sd):
                try:
                    cands += [os.path.join(sd, d, n) for d in sorted(os.listdir(sd)) for n in ARSIP_DESAIN_NAMA]
                except OSError as e:
                    _ = e
    home = os.path.expanduser("~")
    for sub in ("My Drive", "Google Drive", os.path.join("Google Drive", "My Drive"), "Downloads", "Documents", "Desktop"):
        cands += [os.path.join(home, sub, n) for n in ARSIP_DESAIN_NAMA]
    out, seen = [], set()
    for c in cands:
        try:
            ok = bool(c) and os.path.isdir(c)
        except (OSError, ValueError):
            ok = False
        k = os.path.normcase(os.path.abspath(c)) if ok else ""
        if ok and k not in seen:
            seen.add(k)
            out.append(c)
    return out


def _arsip_txt(ref_dir):
    """Baris isi ARSIP_DESAIN.txt di folder referensi (# = komentar)."""
    try:
        with io.open(os.path.join(ref_dir, ARSIP_DESAIN_TXT), encoding="utf-8-sig") as f:
            return [ln.strip().strip('"') for ln in f if ln.strip() and not ln.strip().startswith("#")]
    except OSError as e:
        _ = e                                           # berkas pengaturan tidak ada
    return []


def _kota_kunci(s):
    s = re.sub(r"^\s*(KAB(UPATEN)?\.?|KOTA)\s+", "", str(s or "").upper())
    return re.sub(r"[^A-Z0-9]+", "", s)


def _kota_calon(nama):
    if isinstance(nama, str):
        nama = [nama]
    calon = [_kota_kunci(re.sub(r"^HPDB[_ ]*", "", os.path.basename(str(n or "")), flags=re.I)) for n in nama if n]
    return [c for c in calon if c]


def _kota_pilih(nama_kota, calon):
    """Nama kota (folder) yang menjadi awal nama cluster ini; yang terpanjang saja. 3.15.68: bila tidak ada, folder
    yang ejaannya hampir sama dengan salah satu calon utuh (mis. folder 'LHOKSUMAWE' untuk kota HPDB 'KOTA LHOKSEUMAWE':
    beda 1 huruf); syarat ketat (huruf awal sama, panjang beda <= 2, kemiripan >= 0.88) agar tidak salah kota."""
    kunci = [(len(_kota_kunci(a)), a) for a in nama_kota
             if _kota_kunci(a) and any(c.startswith(_kota_kunci(a)) for c in calon)]
    panjang = max((k for k, _a in kunci), default=0)
    hasil = [a for k, a in kunci if k == panjang]
    if hasil:
        return hasil
    import difflib
    skor = []
    for a in nama_kota:
        ka = _kota_kunci(a)
        if len(ka) < 5:
            continue
        for c in calon:
            if c[:2] == ka[:2] and abs(len(c) - len(ka)) <= 2:
                r = difflib.SequenceMatcher(None, ka, c).ratio()
                if r >= 0.88:
                    skor.append((r, a))
    terbaik = max((r for r, _a in skor), default=0)
    return sorted({a for r, a in skor if r == terbaik})


def arsip_desain_folder(akar_list, nama):
    """Folder desain (nama memuat ID cluster) di arsip, sampai 3 tingkat di bawah akar. Bila nama kota folder di akar
    menjadi AWAL salah satu nama cluster ini (label, kode, nama HPDB, nama folder; mis. 'TEGAL_2292637379_...',
    'HPDB_TEGAL_...'), hanya kota itu yang dipakai (yang terpanjang). -> (daftar folder, keterangan cakupan)"""
    if isinstance(nama, str):
        nama = [nama]
    calon = [_kota_kunci(re.sub(r"^HPDB[_ ]*", "", os.path.basename(str(n or "")), flags=re.I)) for n in nama if n]
    calon = [c for c in calon if c]
    kota = calon[0] if calon else ""
    dirs, cakup = [], []

    def desain_tanpa_id(d):
        try:
            return any(_arsip_jenis(n) for n in os.listdir(d) if os.path.isfile(os.path.join(d, n)))
        except OSError:
            return False
    for akar in akar_list:
        try:
            anak = [os.path.join(akar, n) for n in sorted(os.listdir(akar)) if os.path.isdir(os.path.join(akar, n))]
        except OSError:
            continue
        pil_ = set(_kota_pilih([os.path.basename(a) for a in anak], calon))
        cocok = [a for a in anak if os.path.basename(a) in pil_]
        pakai = cocok or anak
        cakup.append("%s: %s" % (os.path.basename(akar.rstrip("\\/")) or akar,
                                 ", ".join(os.path.basename(a) for a in cocok) if cocok
                                 else "semua %d folder (kota '%s' tidak ada)" % (len(anak), kota or "?")))

        def jalan(d, tingkat):
            if ID_RX.search(os.path.basename(d)) or (tingkat >= 2 and desain_tanpa_id(d)):
                dirs.append(d)
                return
            if tingkat >= 3:
                return
            try:
                sub = [os.path.join(d, n) for n in sorted(os.listdir(d)) if os.path.isdir(os.path.join(d, n))]
            except OSError:
                return
            for s in sub:
                jalan(s, tingkat + 1)
        for a in pakai:
            jalan(a, 1)
    return dirs, "; ".join(cakup)


def _sidik_folder(d):
    try:
        return sorted([n, os.path.getsize(os.path.join(d, n)), int(os.path.getmtime(os.path.join(d, n)))]
                      for n in os.listdir(d) if os.path.isfile(os.path.join(d, n)))
    except OSError:
        return None


def _indeks_baca(path):
    import json
    try:
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and d.get("versi") == _ARSIP_DESAIN_VERSI and isinstance(d.get("folder"), dict):
            return d["folder"]
    except (OSError, ValueError) as e:
        _ = e                                           # indeks belum ada / rusak: dibangun ulang
    return {}


def _indeks_tulis(path, isi):
    import json
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump({"versi": _ARSIP_DESAIN_VERSI, "keterangan": "Indeks arsip desain Seranta (data internal)",
                       "folder": isi}, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
    except OSError as e:
        _ = e                                           # indeks tidak tertulis: run berikutnya membaca ulang


def _desain_sendiri(own, d, e, ids_lain):
    """3.15.69: folder desain TANPA ID angka di namanya = cluster ini sendiri (atau cluster yang sudah dibandingkan)?
    Ya bila ID di nama HPDB/KMZ-nya sama, kode IFT sama, atau namanya sama DAN >= 50% HP cluster ini <= 30 m dari
    HP desain itu (nama sama saja tidak cukup)."""
    if set(e.get("ids_isi") or ()) & ids_lain:
        return True
    teks = "%s %s" % (own.get("label") or "", own.get("kode") or "")
    nm = os.path.basename(d.rstrip("\\/"))
    if {k.upper() for k in _KODE_IFT_RX.findall(teks)} & {k.upper() for k in _KODE_IFT_RX.findall(nm)}:
        return True

    def tok(x):
        return {str(int(w)) if w.isdigit() else w for w in re.findall(r"[A-Z]+|[0-9]+", x.upper())}
    td = tok(re.sub(r"\bCR\b.*|SPLIT.*|INDUKAN.*", " ", _KODE_IFT_RX.sub(" ", nm), flags=re.I | re.S))
    if len(td) < 2 or not td <= tok(teks):
        return False
    hp, hd = own.get("hp") or [], (e.get("entri") or {}).get("hp") or []
    if not hp or not hd:
        return False
    n = sum(1 for p in hp if any(abs(p["y"] - q[1]) < 0.0003 and dist_m(p["x"], p["y"], q[0], q[1]) <= 30.0 for q in hd))
    return n * 2 >= len(hp)


def arsip_desain_saudara(akar_list, nama, helpers, own, sibs, indeks_path, near_km=2.0, log=None, label_akar=None):
    """Entri pembanding (seperti arsip_saudara) dari folder desain di arsip yang <= near_km dari cluster ini, bukan
    cluster ini dan bukan cluster yang sudah dibandingkan. label_akar: {akar: nama tampil} (salinan Drive/zip).
    -> (daftar entri, dict info untuk laporan)"""
    import datetime as _d
    label_akar = label_akar or {}
    dirs, cakup = arsip_desain_folder(akar_list, nama)
    for a_, l_ in label_akar.items():
        cakup = cakup.replace((os.path.basename(a_.rstrip("\\/")) or a_) + ": ", l_ + ": ")
    info = {"akar": [label_akar.get(a, a) for a in akar_list], "cakup": cakup, "n_folder": len(dirs), "n_baca": 0,
            "n_dekat": 0, "gagal": []}
    if not dirs:
        return [], info
    own_ids = {str(i) for i in (own.get("ids_hpdb") or ())}
    ada = set(own_ids)
    for s in sibs:
        if s:
            ada |= ids_cluster(s)
    ada0 = set(ada)
    idx = _indeks_baca(indeks_path)
    ubah = False
    pilih = {}
    for d in dirs:
        ids_d = set(ID_RX.findall(os.path.basename(d)))
        if ids_d & ada:
            continue                                     # cluster ini / sudah dibandingkan / desain sama di akar sebelumnya
        k = os.path.normcase(os.path.abspath(d))
        sid = _sidik_folder(d)
        if sid is None:
            continue
        e = idx.get(k)
        if not e or e.get("sidik") != sid:
            e = None
        if e is not None and not e.get("bbox"):
            continue                                     # tidak terbaca sebelumnya (berkas sama): tidak dibuka lagi
        if e is not None and _bbox_gap_m(own["bbox"], tuple(e["bbox"])) > near_km * 1000.0:
            continue                                     # jauh (dari indeks): tidak dibuka
        if e is None or not e.get("entri"):
            try:
                s = load_cluster(d, helpers, near_bbox=own["bbox"], near_km=near_km)
            except Exception as ex:      # noqa: BLE001 - satu folder rusak tidak menghentikan yang lain
                info["gagal"].append("%s: %s" % (os.path.basename(d), str(ex)[:80]))
                continue
            info["n_baca"] += 1
            if not s or not s.get("bbox"):
                idx[k] = {"sidik": sid, "bbox": None, "entri": None}
                ubah = True
                continue
            if s.get("far"):
                idx[k] = {"sidik": sid, "bbox": list(s["bbox"]), "entri": None}
                ubah = True
                continue
            o2 = dict(s)
            o2["ids_hpdb"] = ids_cluster(s)
            mt = max((x[2] for x in sid), default=0)
            e = {"sidik": sid, "bbox": list(s["bbox"]),
                 "entri": _arsip_entri(o2, _d.date.fromtimestamp(mt).strftime("%d-%m-%Y") if mt else "?"),
                 "sumber": s.get("hp_src") or ""}
            if not ids_d:
                e["ids_isi"] = sorted(ids_in(s.get("hpdb")) | ids_in(s.get("kmz")))
            idx[k] = e
            ubah = True
        if _bbox_gap_m(own["bbox"], tuple(e["bbox"])) > near_km * 1000.0:
            continue
        if not ids_d and _desain_sendiri(own, d, e, ada0):
            continue
        pilih[k] = (d, e)
        ada |= ids_d
    if ubah:
        _indeks_tulis(indeks_path, idx)
    out = []
    for k, (d, e) in sorted(pilih.items(), key=lambda x: (os.path.basename(x[1][0]), x[0])):
        ent = dict(e["entri"])
        ent["kode"] = "ARSIPDESAIN_%s" % (ent.get("kode") or os.path.basename(d))
        got = arsip_saudara({ent["kode"]: ent}, own, [], near_km=near_km)
        for g in got:
            g["arsip"] = ARSIP_DESAIN_TANDA
            g["desain_dir"] = d
            g["desain_tgl"] = ent.get("tanggal") or "?"
            g["desain_src"] = e.get("sumber") or ""
            out.append(g)
    info["n_dekat"] = len(out)
    if log:
        log("Arsip desain: %d folder (%s), %d dibaca, %d dalam %.0f km" % (len(dirs), cakup, info["n_baca"], len(out),
                                                                           near_km))
    return out, info


# 3.15.66: arsip desain TANPA folder lokal. Sumbernya (a) link folder Drive bersama (baris https://drive.google.com/...
# di ARSIP_DESAIN.txt folder referensi; dibuka tanpa login, hanya bila folder dibagikan "siapa saja yang punya link")
# dan (b) zip hasil "Download" folder di Drive (di folder referensi, subfolder ARSIP_DESAIN / FTTH IOH, atau baris .zip di
# ARSIP_DESAIN.txt) - cara untuk Seranta Web, karena browser tidak boleh mengambil isi Drive. Hanya kota cluster ini yang
# dipakai. Lokasi tiap desain dihitung dari KMZ-nya (sekali, disimpan); berkas desain yang <= near_km saja yang disalin ke
# cache laptop, lalu dibaca arsip_desain_saudara seperti folder lokal (aturan pembanding sama). Isi Drive tidak diubah.
ARSIP_DRIVE_RX = re.compile(r"drive\.google\.com/(?:drive/(?:u/\d+/)?folders/|open\?id=|embeddedfolderview\?id=)([\w-]{10,})")
ARSIP_ZIP_SUB = ("ARSIP_DESAIN",) + ARSIP_DESAIN_NAMA
_ARSIP_DATA_EXT = (".kmz", ".kml", ".xlsx", ".xlsm", ".csv")
_ARSIP_PARALEL = 32                              # unduhan Drive serentak (tiap berkas kecil; waktu habis di jeda jaringan)
# sama dengan HPDB_NAME_RX / NOT_HPDB_RX di buat_input_desain.hpdb_candidates: bila TEPAT SATU spreadsheet bernama HPDB,
# hanya itu yang dipilih find_hpdb -> spreadsheet lain (Splice Plan dll.) tidak perlu disalin
_HPDB_NAMA_RX = re.compile(r"HP\s*[-_ ]?\s*(DB|BD)\b|HP\s*[-_ ]?\s*(DB|BD)(?=[-_ ]|$)|HOME\s*PASS", re.IGNORECASE)
_BUKAN_HPDB_RX = re.compile(r"TSSR|\bBOM\b|BAKP|ATTRIBUT|ATRIBUT|FINDIM|DAILY|SPLICE|FDT.?FAT.?CODE|TEMPLATE|TAMPLATE"
                            r"|REKAP[_ ]?BATCH|REMARKS|QC_?TEMUAN|COLO_RENCANA|EVID[AE]N[CS]E|EVIDENT", re.IGNORECASE)


def _berkas_perlu(berkas):
    """Berkas salinan yang dibaca pembanding: semua KMZ/KML; spreadsheet: bila tepat satu bernama HPDB di folder desain
    itu (pilihan find_hpdb pasti berkas itu), hanya itu; selain itu semua spreadsheet (pilihan dari isi)."""
    lembar = [r for r in berkas if "/" not in r and os.path.splitext(r)[1].lower() in (".xlsx", ".xlsm", ".xls", ".csv")
              and not os.path.basename(r).startswith("~$")]
    nama = [r for r in lembar if _HPDB_NAMA_RX.search(os.path.splitext(r)[0]) and not _BUKAN_HPDB_RX.search(r)]
    if len(nama) != 1:
        return dict(berkas)
    buang = set(lembar) - set(nama)
    return {r: v for r, v in berkas.items() if r not in buang}


# 3.15.69: isi Drive selalu yang terbaru. Daftar folder kota dibuka tiap pemeriksaan; folder desain yang dekat (atau
# lokasinya belum diketahui) dibuka ulang bila daftarnya > 5 menit dan tiap berkasnya dicek perubahan ISI (Drive tidak
# mengubah tanggal di daftar bila isi berkas diganti di tempat); folder desain yang jauh cukup tiap 12 jam.
_ARSIP_LIST_TTL = 12 * 3600
_ARSIP_LIST_DEKAT_TTL = 300
_ARSIP_PARALEL_TANDA = 48
_ARSIP_DALAM = 6                                 # subfolder di dalam folder desain
_FEEDER_RX = re.compile(r"FEE?DER", re.IGNORECASE)
_KODE_IFT_RX = re.compile(r"IFT(?:\d{2})?[A-Z]{3}\d{4}", re.IGNORECASE)
_SUB_LAMA_RX = re.compile(r"\bOLD|(?<![A-Z])LAMA(?![A-Z])|BACK\s*UP|\bBAK\b|CANCEL|BATAL|TIDAK\s*DIPAKAI", re.IGNORECASE)
_SUB_BARU_RX = re.compile(r"UPDATE|\bREV|BARU|\bNEW|FINAL|LATEST", re.IGNORECASE)
_KMZ_NAMA_RX = re.compile(r"APD[ _-]*DISTRIBUSI[ _-]*KMZ", re.IGNORECASE)
_BUKAN_KMZ_EXT = (".xls", ".pdf", ".dwg", ".dxf", ".rar", ".zip", ".7z", ".doc", ".docx", ".png", ".jpg", ".jpeg", ".txt")


def _arsip_jenis(nama):
    """'kmz' (KMZ/KML desain, bukan feeder), 'hpdb' (spreadsheet bernama HPDB) atau ''."""
    ext = os.path.splitext(nama)[1].lower()
    if os.path.basename(nama).startswith("~$"):
        return ""
    if ext in (".kmz", ".kml"):
        return "" if _FEEDER_RX.search(nama) else "kmz"
    if ext in (".xlsx", ".xlsm", ".csv") and _HPDB_NAMA_RX.search(os.path.splitext(nama)[0]) and \
            not _BUKAN_HPDB_RX.search(nama):
        return "hpdb"
    return ""


def _berkas_terkini(berkas):
    """Versi yang berlaku dari satu folder desain {rel: (kunci, tgl, sumber)}: berkas di tingkat atas. Subfolder dipakai
    (per jenis: KMZ, HPDB) hanya bila (a) di atas tidak ada jenis itu, atau (b) subfolder itu bernama UPDATE/REV/NEW/...
    dan berkasnya LEBIH BARU daripada yang di atas. Subfolder 'Old Ver' dll. tidak pernah mengalahkan yang di atas."""
    sub = {}
    for r, v in berkas.items():
        if "/" in r:
            d, n = r.rsplit("/", 1)
            sub.setdefault(d, {})[n] = v
    out = {r: v for r, v in berkas.items() if "/" not in r}
    if not sub:
        return out
    if not out and not any(_arsip_jenis(n) for fs in sub.values() for n in fs):
        for d in sorted(sub):                            # hanya berkas bernama bebas di subfolder: dipilih dari isinya
            if not _SUB_LAMA_RX.search(d):
                out.update(sub[d])
        return out
    for jenis in ("kmz", "hpdb"):
        atas = [n for n in out if _arsip_jenis(n) == jenis]
        tgl_a = max((out[n][1] or "" for n in atas), default="")
        calon = []
        for d, fs in sub.items():
            isi = {n: v for n, v in fs.items() if _arsip_jenis(n) == jenis}
            if not isi:
                continue
            lama = bool(_SUB_LAMA_RX.search(d))
            t = max(v[1] or "" for v in isi.values())
            if atas and (lama or not _SUB_BARU_RX.search(d) or not tgl_a or t <= tgl_a):
                continue
            calon.append((not lama, t, d, isi))
        if calon:
            for n in atas:
                out.pop(n)
            out.update(max(calon, key=lambda x: x[:3])[3])
    return out


_ARSIP_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Seranta"}
_BULAN = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10,
          "NOV": 11, "DEC": 12}


def _aman(n):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(n)).strip().rstrip(".") or "_"


def _pendek(n, maks=60):
    """Nama aman & pendek untuk salinan (batas panjang path Windows 260); nama terpotong diberi sidik agar tidak bentrok."""
    import hashlib
    s = _aman(n)
    if len(s) <= maks:
        return s
    stem, ext = os.path.splitext(s)
    if len(ext) > 8:
        stem, ext = s, ""
    h = hashlib.sha256(s.encode("utf-8")).hexdigest()[:6]
    return stem[:maks - len(ext) - 7].rstrip(" ._") + "~" + h + ext


DRIVE_WEB = False       # Seranta Web: True bila jembatan browser (Google Drive API) sudah dipasang


def _web():
    import sys
    return sys.platform == "emscripten"


def arsip_desain_sumber(ref_dir=""):
    """-> (daftar id folder Drive, daftar kelompok zip [[path, ...], ...]) untuk arsip desain."""
    env = os.environ.get("SERANTA_ARSIP_DESAIN")
    if env is not None:
        if env.strip() in ("", "-"):
            return [], []
        baris = [b.strip().strip('"') for b in re.split(r"[;\n]", env) if b.strip()]
    else:
        baris = _arsip_txt(ref_dir) if ref_dir else []
    fids = []
    for b in baris:
        m = ARSIP_DRIVE_RX.search(b)
        if m and m.group(1) not in fids:
            fids.append(m.group(1))
    zips = [b for b in baris if b.lower().endswith(".zip") and os.path.isfile(b)]
    if ref_dir and env is None:
        for d in [ref_dir] + [os.path.join(ref_dir, s) for s in ARSIP_ZIP_SUB]:
            try:
                zips += [os.path.join(d, n) for n in sorted(os.listdir(d)) if n.lower().endswith(".zip")]
            except OSError as e:
                _ = e
    grup, seen = {}, set()
    for z in zips:
        k = os.path.normcase(os.path.abspath(z))
        if k in seen:
            continue
        seen.add(k)
        # zip besar dari Drive dipecah: NAMA-20261221T010203Z-001.zip, -002.zip ... (satu folder bisa terbelah)
        g = re.sub(r"-\d{3}\.zip$", "", os.path.basename(z), flags=re.I).upper()
        grup.setdefault((os.path.dirname(k), g), []).append(z)
    return fids, [grup[k] for k in sorted(grup)]


def _paralel(fn, items, n=_ARSIP_PARALEL):
    items = list(items)
    if not items:
        return []
    if _web() or n <= 1 or len(items) == 1:
        return [fn(x) for x in items]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(n, len(items))) as ex:
        return list(ex.map(fn, items))


def _drive_ambil(url, timeout=40, n=3):
    import time
    import urllib.request
    err = None
    for i in range(n):
        try:
            req = urllib.request.Request(url, headers=_ARSIP_UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310 - hanya https Google Drive (dibentuk di sini)
                return r.read()
        except Exception as e:           # noqa: BLE001 - dicoba lagi, lalu dilaporkan
            err = e
            time.sleep(1.0 + 2.0 * i)
    raise err


def _drive_tgl(s):
    """Kolom 'LAST MODIFIED' embeddedfolderview ('6/5/24', 'Dec 3', '3:45 PM') -> 'YYYY-MM-DD' atau ''."""
    import datetime as _d
    s = (s or "").strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})$", s)
    if m:
        mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        try:
            return _d.date(y, mo, d).isoformat()
        except ValueError:
            return ""
    m = re.match(r"^([A-Za-z]{3})\w*\s+(\d{1,2})$", s)
    if m and m.group(1).upper() in _BULAN:
        hari = _d.date.today()
        try:
            x = _d.date(hari.year, _BULAN[m.group(1).upper()], int(m.group(2)))
        except ValueError:
            return ""
        return (x if x <= hari else x.replace(year=hari.year - 1)).isoformat()
    if re.search(r"\d:\d\d", s):
        return _d.date.today().isoformat()
    return ""


def _pisah_kembar(isi):
    """3.15.70: Drive membolehkan dua folder bernama SAMA PERSIS di satu tempat; nama dipakai sebagai kunci, jadi dulu salah
    satunya terlewat. Folder ber-id terkecil memakai nama aslinya, yang lain diberi akhiran id. Urutan daftar tetap."""
    pertama, dilihat = {}, set()
    for j, i, n, _t in isi:
        if j == "folder":
            pertama[n] = min(i, pertama.get(n, i))
    out = []
    for j, i, n, t in isi:
        if j == "folder":
            if i in dilihat:
                continue
            dilihat.add(i)
            if pertama[n] != i:
                n = "%s ~%s" % (n, i[:6])
        out.append((j, i, n, t))
    return out


def _drive_daftar(fid):
    """Isi satu folder Drive publik -> (judul, [(jenis 'folder'|'file', id, nama, tgl)])."""
    import html
    t = _drive_ambil("https://drive.google.com/embeddedfolderview?id=%s" % fid).decode("utf-8", "replace")
    m = re.search(r"<title>(.*?)</title>", t, re.S)
    judul = html.unescape(m.group(1)).strip() if m else ""
    out = []
    for blok in t.split('<div class="flip-entry" ')[1:]:
        a = re.search(r'<a href="([^"]+)"', blok)
        nm = re.search(r'class="flip-entry-title">([^<]*)<', blok)
        tg = re.search(r'flip-entry-last-modified"><div>([^<]*)<', blok)
        if not a or not nm:
            continue
        href, nama = html.unescape(a.group(1)), html.unescape(nm.group(1)).strip()
        f = re.search(r"/folders/([\w-]+)", href)
        d = re.search(r"/file/d/([\w-]+)", href)
        if f:
            out.append(("folder", f.group(1), nama, _drive_tgl(tg.group(1) if tg else "")))
        elif d:
            out.append(("file", d.group(1), nama, _drive_tgl(tg.group(1) if tg else "")))
    if not out and "flip-entries" not in t:
        raise RuntimeError("folder Drive tidak bisa dibuka tanpa login (cek pengaturan bagikan link)")
    return judul, _pisah_kembar(out)


def _drive_berkas(fid):
    data = _drive_ambil("https://drive.usercontent.google.com/download?id=%s&export=download&confirm=t" % fid,
                        timeout=120)
    if data[:15].lower().startswith(b"<!doctype html") or data[:5].lower() == b"<html":
        raise RuntimeError("Drive mengirim halaman, bukan berkas (batas unduh / akses)")
    return data


def _drive_tanda(fid):
    """Penanda ISI berkas Drive (waktu unggah isi + ukuran) lewat permintaan 1 byte; berubah bila isi diganti."""
    import urllib.error
    import urllib.request
    err = None
    for _i in range(2):
        try:
            req = urllib.request.Request("https://drive.usercontent.google.com/download?id=%s&export=download&confirm=t"
                                         % fid, headers=dict(_ARSIP_UA, Range="bytes=0-0"))
            with urllib.request.urlopen(req, timeout=30) as r:  # nosec B310 - hanya https Google Drive (dibentuk di sini)
                lm, ct = r.headers.get("last-modified"), str(r.headers.get("content-type") or "")
                uk = str(r.headers.get("content-range") or r.headers.get("content-length") or "").rsplit("/", 1)[-1]
            if lm and "text/html" not in ct:
                return "%s|%s" % (lm, uk)
            err = RuntimeError("tanpa penanda isi")
        except urllib.error.HTTPError as e:
            if e.code == 416:                            # berkas kosong (0 byte) di Drive
                return "kosong|0"
            err = e
        except Exception as e:           # noqa: BLE001 - dicoba lagi, lalu dilaporkan
            err = e
    raise err


def _kmz_bbox_bytes(nama, data):
    import tempfile
    fd, p = tempfile.mkstemp(suffix=os.path.splitext(nama)[1].lower() or ".kmz")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        k = read_kmz(p)
        return _bbox_union(_bbox_pts([(x, y) for x, y, _n in k["hp"]]), *[_bbox_pts(b[0]) for b in k["bnd"]])
    except Exception as e:               # noqa: BLE001 - KMZ rusak: lokasi tidak diketahui
        _ = e
        return None
    finally:
        try:
            os.remove(p)
        except OSError as e:
            _ = e


def _bbox_kasar(nama, data):
    """Kotak SEMUA koordinat KML di dalam KMZ (pasti memuat kotak HP + boundary), tanpa mengurai XML: +-8x lebih cepat.
    Titik di luar Indonesia (mis. 0,0) diabaikan. None bila tidak yakin -> dihitung penuh."""
    try:
        if data[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                nm = [n for n in z.namelist() if n.lower().endswith(".kml")]
                data = z.read("doc.kml" if "doc.kml" in nm else nm[0]) if nm else b""
        bag = data.split(b"<coordinates>")
        if len(bag) < 2 or b":coordinates" in data:
            return None
        x0, y0, x1, y1 = 999.0, 999.0, -999.0, -999.0
        for b in bag[1:]:
            for t in b.split(b"<", 1)[0].split():
                v = t.split(b",")
                x, y = float(v[0]), float(v[1])
                if 94.0 < x < 142.0 and -12.0 < y < 7.0:
                    x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x), max(y1, y)
        return (x0, y0, x1, y1) if x1 > -999.0 else None
    except Exception as e:               # noqa: BLE001 - bentuk tidak biasa: dihitung penuh oleh pembaca KMZ
        _ = (nama, e)
        return None


def _kmz_lokasi(nama, data, dekat):
    """-> (bbox, kasar). Desain yang jelas jauh cukup kotak kasarnya; selain itu kotak HP + boundary yang tepat."""
    bb = _bbox_kasar(nama, data)
    if bb and not dekat(bb):
        return bb, True
    return _kmz_bbox_bytes(nama, data), False


def _zip_isi(paths):
    """Kelompok zip unduhan Drive -> {kota: {desain: {relpath: (path_zip, nama_member, kunci, tgl)}}}.
    Desain = folder bernama ID yang punya folder induk tanpa ID (kota); zip paket cluster vendor tidak lolos."""
    out, lain = {}, {}
    for zp in paths:
        try:
            z = zipfile.ZipFile(zp)
        except (OSError, zipfile.BadZipFile) as e:
            _ = e
            continue
        with z:
            for zi in z.infolist():
                if zi.is_dir() or zi.file_size > 300 * 1024 * 1024:
                    continue
                parts = [p for p in zi.filename.replace("\\", "/").split("/") if p]
                i = next((j for j, p in enumerate(parts[:-1]) if ID_RX.search(p)), None)
                if not os.path.splitext(parts[-1])[1].lower() in _ARSIP_DATA_EXT:
                    continue
                tuju = out
                if i is None and len(parts) >= 3:            # 3.15.69: kota/desain tanpa ID angka (mis. IFTBKL0171 ...)
                    i, tuju = 1, lain
                if i is None or i < 1:
                    continue
                kota, desain = parts[i - 1], parts[i]
                rel = "/".join(_pendek(p, 40) for p in parts[i + 1:-1]) + ("/" if len(parts) > i + 2 else "") + \
                    _pendek(parts[-1])
                y, mo, d = zi.date_time[:3]
                tuju.setdefault(kota, {}).setdefault(desain, {})[rel] = (
                    zp, zi.filename, "%s|%d|%d" % (os.path.basename(zp), zi.CRC, zi.file_size),
                    "%04d-%02d-%02d" % (y, mo, d))
    n_desain = sum(1 for k in out.values() for d, f in k.items() if any(r.lower().endswith((".kmz", ".kml")) for r in f))
    if n_desain < 2:
        return {}
    for kota, ds in lain.items():
        for desain, fs in ds.items():
            if kota in out and any("/" not in r and _arsip_jenis(r) for r in fs):
                out[kota].setdefault(desain, fs)
    return out


def _json_baca(path):
    import json
    try:
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError) as e:
        _ = e
    return {}


def _json_tulis(path, isi):
    import json
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(isi, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
    except OSError as e:
        _ = e


def _salin_desain(ddir, berkas, ambil, tulis_ke, n_par=_ARSIP_PARALEL):
    """Samakan isi folder salinan desain dengan daftar berkas {rel: (kunci, tgl, sumber)}. -> (n berkas baru, byte)."""
    import datetime as _d
    import time
    import zlib
    os.makedirs(ddir, exist_ok=True)
    catat = tulis_ke.setdefault(ddir, {})
    perlu = [(rel, v) for rel, v in sorted(berkas.items())
             if catat.get(rel) != v[0] or not os.path.isfile(os.path.join(ddir, rel))]

    def satu(item):
        rel, v = item
        try:
            return rel, v, ambil(v[2]), ""
        except Exception as e:           # noqa: BLE001 - dilaporkan, folder lain jalan terus
            return rel, v, None, str(e)[:80]
    n, nb, gagal = 0, 0, []
    for rel, v, data, err in _paralel(satu, perlu, n_par):
        if data is None:
            gagal.append("%s: %s" % (rel, err))
            continue
        p = os.path.join(ddir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        if v[1]:
            try:
                ts = time.mktime(_d.datetime.strptime(v[1], "%Y-%m-%d").replace(hour=12).timetuple()) + \
                    zlib.crc32(str(v[0]).encode("utf-8")) % 3600
                os.utime(p, (ts, ts))
            except (ValueError, OSError, OverflowError) as e:
                _ = e
        catat[rel] = v[0]
        n, nb = n + 1, nb + len(data)
    for d, _ds, fs in os.walk(ddir):                    # berkas yang sudah tidak ada di sumber
        for f in fs:
            rel = os.path.relpath(os.path.join(d, f), ddir).replace(os.sep, "/")
            if rel not in berkas:
                try:
                    os.remove(os.path.join(d, f))
                except OSError as e:
                    _ = e
                catat.pop(rel, None)
    return n, nb, gagal


def arsip_desain_kota_lokal(akar_list, nama):
    """Nama folder kota cluster ini yang sudah ada di folder arsip lokal (Drive for desktop / salinan)."""
    calon, out = _kota_calon(nama), []
    for akar in akar_list:
        try:
            out += _kota_pilih([n for n in os.listdir(akar) if os.path.isdir(os.path.join(akar, n))], calon)
        except OSError as e:
            _ = e
    return out


def arsip_desain_salin(ref_dir, nama, own_bbox, cache_dir, near_km=2.0, kota_lokal=(), log=None):
    """Salin desain <= near_km dari sumber Drive/zip ke cache_dir. -> (akar salinan [], {akar: label}, catatan [])."""
    import time
    fids, zgrup = arsip_desain_sumber(ref_dir)
    if not (fids or zgrup) or not own_bbox:
        return [], {}, []
    calon = _kota_calon(nama)
    lokal = {_kota_kunci(k) for k in kota_lokal}
    man_p = os.path.join(cache_dir, "sumber.json")
    man = _json_baca(man_p)
    if man.get("versi") != 1:
        man = {"versi": 1, "keterangan": "Salinan arsip desain Seranta (data internal)", "sumber": {}, "salin": {}}
    akar, label, catat = [], {}, []
    sekarang = time.time()
    simpan_kmz = {}                                       # isi KMZ yang sudah diunduh run ini (untuk lokasi)

    def dekat(bb):
        return bool(bb) and _bbox_gap_m(own_bbox, tuple(bb)) <= near_km * 1000.0

    def proses(kunci_s, lbl, kota_map, list_desain, list_berkas, ambil0, tanda=None):
        """kota_map: {nama kota: id}; list_desain(id_kota) -> {nama desain: id}; list_berkas(id_desain) ->
        {rel: (kunci, tgl, id_ambil)}; ambil0(id_ambil) -> bytes; tanda(id_ambil) -> penanda isi (Drive)."""
        def ambil(ref, ingat=False):
            k_ = repr(ref)
            if k_ in simpan_kmz:
                return simpan_kmz.pop(k_) if not ingat else simpan_kmz[k_]
            data = ambil0(ref)
            if ingat:
                simpan_kmz[k_] = data
            return data
        ms = man["sumber"].setdefault(kunci_s, {"kota": {}})
        pilih = _kota_pilih(list(kota_map), calon)
        if not pilih:
            catat.append("%s: kota cluster ini tidak ada (%d folder kota)" % (lbl, len(kota_map)))
            return
        import hashlib
        root = os.path.join(cache_dir, "s", hashlib.sha256(kunci_s.encode("utf-8")).hexdigest()[:10])
        for kota in pilih:
            if _kota_kunci(kota) in lokal:
                catat.append("%s / %s: dilewati, sudah ada folder arsip di laptop ini" % (lbl, kota))
                continue
            mk = ms["kota"].setdefault(kota, {"desain": {}})
            try:
                dmap = list_desain(kota_map[kota])
                mk["dmap"] = dmap
            except Exception as e:       # noqa: BLE001 - offline / Drive menolak: pakai daftar terakhir
                dmap = mk.get("dmap") or {}
                catat.append("%s / %s: daftar desain tidak terbuka (%s); dipakai salinan terakhir (%d desain)"
                             % (lbl, kota, str(e)[:60], len(dmap)))

            def buka(nd):
                md = mk["desain"].get(nd) or {}
                ttl = _ARSIP_LIST_TTL if md.get("bbox") and not dekat(md["bbox"]) else _ARSIP_LIST_DEKAT_TTL
                if md.get("id") == dmap[nd] and md.get("berkas") is not None and sekarang - md.get("t", 0) < ttl:
                    return nd, md, ""
                try:
                    b = _berkas_terkini(list_berkas(dmap[nd]))
                    md2 = {"id": dmap[nd], "t": sekarang, "berkas": b, "bkey": md.get("bkey"), "bbox": md.get("bbox"),
                           "kasar": md.get("kasar")}
                    return nd, md2, ""
                except Exception as e:   # noqa: BLE001
                    return nd, md, str(e)[:60]
            gagal_l = 0
            for nd, md, err in _paralel(buka, sorted(dmap)):
                if err:
                    gagal_l += 1
                if md:
                    mk["desain"][nd] = md
            # lokasi tiap desain dari KMZ-nya (dihitung ulang hanya bila KMZ berubah)
            perlu = []
            for nd in sorted(dmap):
                md = mk["desain"].get(nd) or {}
                kmz = {r: v for r, v in (md.get("berkas") or {}).items() if r.lower().endswith((".kmz", ".kml"))}
                bkey = "|".join("%s=%s" % (r, kmz[r][0]) for r in sorted(kmz))
                # 3.15.69: KMZ feeder tidak memuat HP / boundary -> tidak dibuka untuk lokasi bila ada KMZ desainnya
                kmz = {r: v for r, v in kmz.items() if _arsip_jenis(r) == "kmz"} or kmz
                if kmz and (md.get("bkey") != bkey or (md.get("kasar") and dekat(md.get("bbox")))):
                    perlu.append((nd, kmz, bkey))

            def lokasi(item):
                nd, kmz, bkey = item
                bbs, kasar = [], False
                for r, v in sorted(kmz.items()):
                    try:
                        b_, k_ = _kmz_lokasi(r, ambil(v[2], ingat=True), dekat)
                    except Exception as e:   # noqa: BLE001
                        return nd, None, bkey, str(e)[:60], False
                    bbs.append(b_)
                    kasar = kasar or k_
                bb = _bbox_union(*[b for b in bbs if b])
                return nd, (list(bb) if bb else None), bkey, "", kasar
            n_lok = 0
            for nd, bb, bkey, err, kasar in _paralel(lokasi, perlu):
                if err:
                    gagal_l += 1
                    continue
                mk["desain"][nd]["bbox"], mk["desain"][nd]["bkey"], mk["desain"][nd]["kasar"] = bb, bkey, kasar
                n_lok += 1
            # lokasi tidak terbaca dari KMZ (mis. hanya KMZ Feeder tanpa titik HP, atau tanpa KMZ): disalin juga, lokasinya
            # lalu diambil dari HPDB oleh load_cluster - sama dengan folder arsip lokal
            dk = [nd for nd in sorted(dmap) if (mk["desain"].get(nd) or {}).get("berkas") is not None and
                  (dekat(mk["desain"][nd].get("bbox")) or not mk["desain"][nd].get("bbox"))]
            tetap = {repr(v[2]) for nd in dk for v in (mk["desain"][nd].get("berkas") or {}).values()}
            for k_ in [k_ for k_ in simpan_kmz if k_ not in tetap]:
                simpan_kmz.pop(k_, None)                  # KMZ desain jauh tidak disimpan di memori
            n_b, n_byte, g_b = 0, 0, []
            for nd in dk:                                 # folder catatan salinan dibuat dulu (tidak serentak)
                man["salin"].setdefault(os.path.join(root, _pendek(kota, 30), _pendek(nd, 60)), {})

            # 3.15.69: isi berkas desain dekat dicek (diganti di tempat = tanggal di daftar Drive tetap)
            sig, gagal_t = {}, 0
            if tanda:
                def cek_tanda(x):
                    try:
                        return x, tanda(x[2])
                    except Exception as e:   # noqa: BLE001 - dihitung, lalu dicatat di laporan
                        _ = e
                        return x, None
                perlu_t = []
                for nd in dk:
                    md = mk["desain"][nd]
                    if sekarang - (md.get("tanda") or {}).get("t", 0) < _ARSIP_LIST_DEKAT_TTL:
                        sig.update({(nd, r): t_ for r, t_ in md["tanda"]["isi"].items()})
                    perlu_t += [(nd, r, v[2]) for r, v in _berkas_perlu(md.get("berkas") or {}).items() if not sig.get((nd, r))]
                for (nd, r, _i), t_ in _paralel(cek_tanda, perlu_t, _ARSIP_PARALEL_TANDA):
                    if t_:
                        sig[(nd, r)] = t_
                    else:
                        gagal_t += 1
                for nd in dk:
                    mk["desain"][nd]["tanda"] = {"t": sekarang, "isi": {r: t_ for (n_, r), t_ in sig.items() if n_ == nd}}

            def salin1(nd):
                md = mk["desain"][nd]
                ddir = os.path.join(root, _pendek(kota, 30), _pendek(nd, 60))
                b = _berkas_perlu(md.get("berkas") or {})
                if tanda:
                    lama_ = man["salin"].get(ddir) or {}
                    b2 = {}
                    for r, v in b.items():
                        if sig.get((nd, r)):
                            k0 = "%s|%s" % (v[0], sig[(nd, r)])
                        else:                            # tidak bisa dicek: salinan terakhir berkas yang sama dipakai
                            k0 = lama_[r] if str(lama_.get(r) or "").startswith(v[0]) else v[0]
                        b2[r] = (k0, v[1], v[2])
                    b = b2
                try:
                    return _salin_desain(ddir, b, ambil, man["salin"], 4)
                except Exception as e:   # noqa: BLE001 - satu desain gagal disalin, yang lain jalan terus
                    return 0, 0, ["%s: %s" % (nd, str(e)[:80])]
            for n1, nb1, g1 in _paralel(salin1, dk, 4):  # 4 desain x 4 berkas serentak
                n_b, n_byte, g_b = n_b + n1, n_byte + nb1, g_b + g1
            if dk:
                if root not in akar:
                    akar.append(root)
                    label[root] = lbl
            simpan_kmz.clear()                            # KMZ desain jauh tidak disimpan
            catat.append("%s / %s: %d desain, lokasi %d dihitung baru, %d dalam %.0f km, %d berkas disalin baru (%.1f MB)%s"
                         % (lbl, kota, len(dmap), n_lok, len(dk), near_km, n_b, n_byte / 1e6,
                            (("; %d gagal dibuka" % (gagal_l + len(g_b))) if (gagal_l or g_b) else "") +
                            (("; %d berkas tidak bisa dicek pembaruannya, dipakai salinan terakhir" % gagal_t)
                             if gagal_t else "")))

    for fid in fids:
        lbl = "Drive"
        if _web() and not DRIVE_WEB:
            catat.append("Drive: link folder belum bisa dibuka dari browser; sambungkan Drive (kunci API) atau unggah zip "
                         "folder kota di kartu 'Team design archive'")
            continue
        try:
            judul, isi = _drive_daftar(fid)
            lbl = "Drive '%s'" % (judul or fid[:8])
            man["sumber"].setdefault("drive_" + fid, {"kota": {}})["root"] = [judul, isi]
        except Exception as e:           # noqa: BLE001 - offline: daftar terakhir
            judul, isi = (man["sumber"].get("drive_" + fid) or {}).get("root") or ["", []]
            lbl = "Drive '%s'" % (judul or fid[:8])
            catat.append("%s: tidak terjangkau (%s); dipakai salinan terakhir" % (lbl, str(e)[:60]))
        folder = [(i, n) for j, i, n, _t in isi if j == "folder"]
        if folder and sum(1 for _i, n in folder if ID_RX.search(n)) * 2 > len(folder):
            kota_map = {judul or "KOTA": fid}               # link langsung ke folder satu kota
        else:
            kota_map = {n: i for i, n in folder}

        def list_desain(kid):
            """Folder desain satu kota: semua yang ber-ID, folder tanpa ID yang berisi KMZ desain / HPDB, dan desain di
            dalam folder pengelompok (mis. kota/BATCH 2/desain)."""
            out, lain = {}, []

            def bagi(isi):
                sub = []
                for j, i, n, _t in isi:
                    if j != "folder":
                        continue
                    if ID_RX.search(n):
                        out.setdefault(n, i)
                    elif not _SUB_LAMA_RX.search(n):
                        sub.append((n, i))
                return sub

            def buka_l(x):
                try:
                    return x, _drive_daftar(x[1])[1]
                except Exception as e:   # noqa: BLE001 - dicatat, folder lain jalan terus
                    return x, str(e)[:60]
            lain = bagi(_drive_daftar(kid)[1])
            for _lapis in range(4):
                nanti = []
                for (n, i), isi in _paralel(buka_l, lain):
                    if isinstance(isi, str):
                        catat.append("%s: folder '%s' tidak terbuka (%s)" % (lbl, n, isi))
                    elif any(j == "file" and _arsip_jenis(nf) for j, _i, nf, _t in isi):
                        out[n if n not in out else "%s ~%s" % (n, i[:6])] = i
                    else:
                        nanti += bagi(isi)
                lain = nanti
                if not lain:
                    break
            return out

        def list_berkas(did, kedalaman=0, awal=""):
            out, ragu = {}, {}
            for j, i, n, tg in _drive_daftar(did)[1]:
                ext = os.path.splitext(n)[1].lower()
                if j == "folder" and kedalaman < _ARSIP_DALAM:
                    out.update(list_berkas(i, kedalaman + 1, awal + _pendek(n, 40) + "/"))
                elif j == "file" and ext in _ARSIP_DATA_EXT:
                    out[awal + _pendek(n)] = (i + "|" + tg, tg, i)
                elif j == "file" and ext not in _BUKAN_KMZ_EXT and _KMZ_NAMA_RX.search(n) and not _FEEDER_RX.search(n):
                    ragu[awal + _pendek(n + ".kmz")] = (i + "|" + tg, tg, i)    # KMZ yang diunggah tanpa akhiran .kmz
            if ragu and not any(r.startswith(awal) and "/" not in r[len(awal):] and _arsip_jenis(r) == "kmz" for r in out):
                out.update(ragu)
            return out

        if folder and not _kota_pilih(list(kota_map), calon) and len(folder) <= 15 and kota_map != {judul or "KOTA": fid}:
            # 3.15.69: tingkat tambahan di atas kota (mis. folder per tahun: 2026 / TEGAL / desain)
            ketemu = False
            for i_t, n_t in folder:
                try:
                    sub_k = {n: i for j, i, n, _t in _drive_daftar(i_t)[1] if j == "folder"}
                except Exception as e:   # noqa: BLE001
                    catat.append("%s: folder '%s' tidak terbuka (%s)" % (lbl, n_t, str(e)[:60]))
                    continue
                if _kota_pilih(list(sub_k), calon):
                    ketemu = True
                    proses("drive_" + i_t, "%s / %s" % (lbl, n_t), sub_k, list_desain, list_berkas, _drive_berkas,
                           _drive_tanda)
            if ketemu:
                continue
        proses("drive_" + fid, lbl, kota_map, list_desain, list_berkas, _drive_berkas, _drive_tanda)

    for zg in zgrup:
        nm = os.path.basename(zg[0]) + (" (+%d bagian)" % (len(zg) - 1) if len(zg) > 1 else "")
        lbl = "zip '%s'" % nm
        isi = _zip_isi(zg)
        if not isi:
            continue                                         # bukan zip arsip desain (mis. paket cluster)
        kunci_s = "zip_" + "_".join("%s_%d" % (os.path.basename(z), os.path.getsize(z)) for z in sorted(zg))[:120]
        rel_map = {}
        for kota, ds in isi.items():
            for nd, fs in ds.items():
                rel_map[(kota, nd)] = {r: (v[2], v[3], (v[0], v[1])) for r, v in fs.items()}
        zcache = {}

        def ambil_zip(ref):
            zp, mem = ref
            z = zcache.get(zp)
            if z is None:
                z = zcache[zp] = zipfile.ZipFile(zp)
            return z.read(mem)
        proses(kunci_s, lbl, {k: k for k in isi}, lambda k: {nd: (k, nd) for nd in isi[k]},
               lambda kd: rel_map[tuple(kd)], ambil_zip)
        for z in zcache.values():
            z.close()

    man["sumber"] = {k: v for k, v in man["sumber"].items() if k.startswith("drive_") or
                     any(k == "zip_" + "_".join("%s_%d" % (os.path.basename(z), os.path.getsize(z)) for z in sorted(g))[:120]
                         for g in zgrup)}
    _json_tulis(man_p, man)
    if log:
        for c in catat:
            log("Arsip desain " + c)
    return akar, label, catat


# KMZ desain tanpa ID dianggap desain lama ID X bila (a) >= APD_MILIK_FRAK titik HP-nya <= APD_MILIK_M dari kabel X
# (kalibrasi 21-12-2026: APD RW 008 asli 91%, survei TUMATANGTANG 84%, KMZ cluster tetangga 8%) DAN (b) setiap HP cluster
# ini yang dekat kabel X punya HP KMZ <= APD_MILIK_M dari titik kabel terdekatnya (rumah desain X di bagian itu ada di KMZ).
APD_MILIK_M = 30.0
APD_MILIK_FRAK = 0.75


def apd_milik_desain(kmz_hp, cables, hp_dekat, lim_m=APD_MILIK_M, frak=APD_MILIK_FRAK):
    """kmz_hp: [(x, y)] HP KMZ desain; cables: kabel Design Lite satu ID [dict(coords)]; hp_dekat: [(x, y)] HP cluster ini
    yang dekat kabel itu. -> (ya/tidak, bagian HP KMZ <= lim_m dari kabel)"""
    segs = [(c["coords"][i], c["coords"][i + 1]) for c in cables for i in range(len(c["coords"]) - 1)]
    if not kmz_hp or not segs:
        return False, 0.0
    lat0 = sum(p[1] for p in kmz_hp) / float(len(kmz_hp))
    kx, ky = 111320.0 * math.cos(math.radians(lat0)), 110540.0

    def proyeksi(x, y):
        best = None
        for a, b in segs:
            ax, ay = (a[0] - x) * kx, (a[1] - y) * ky
            dx, dy = (b[0] - a[0]) * kx, (b[1] - a[1]) * ky
            t = max(0.0, min(1.0, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1e-12)))
            d = math.hypot(ax + t * dx, ay + t * dy)
            if best is None or d < best[0]:
                best = (d, a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        return best

    dekat = sum(1 for x, y in kmz_hp if proyeksi(x, y)[0] <= lim_m)
    bagian = dekat / float(len(kmz_hp))
    if bagian < frak:
        return False, bagian
    for x, y in hp_dekat:
        _d, px, py = proyeksi(x, y)
        if min(math.hypot((px - a) * kx, (py - b) * ky) for a, b in kmz_hp) > lim_m:
            return False, bagian
    return True, bagian


# 3.15.60: desain lama di Design Lite yang HP-nya belum ikut dibandingkan. Design Lite (17-12-2026, 23 wilayah) tidak memuat
# titik HP desain, hanya FDT + kabel. Kabel desain ID lain <= DESAIN_LAMA_M dari >= DESAIN_LAMA_MIN HP cluster ini = rumahnya
# bisa sama (TEGAL PECABEAN RW 06 vs GROBOG WETAN RW 07: 9 dari 10 HP dobel <= 10 m dari kabel desain lama; minimal 3 HP =
# sama dengan aturan deret duplikat), tetapi tanpa HPDB desain itu duplikat TIDAK bisa dinilai. Hasil = daftar ID untuk
# dibandingkan (bukan temuan). Kajian 18-12-2026: menebak HP dobel dari kabel tepat 14% (9/63), jadi tidak dipakai.
# 3.15.62 (keputusan pengguna 18-12-2026): desain lama yang belum dibandingkan = REJECT (HP_DEKAT_DESAIN_LAMA, standar 4)
# sampai strand desain itu dibandingkan. Yang dinilai: rumah belum terbukti tidak dobel, BUKAN tebakan HP mana yang dobel.
DESAIN_LAMA_M = 15.0
DESAIN_LAMA_MIN = 3


def nama_sama(a, b):
    """Nama cluster sama (urutan kata, huruf besar/kecil, nol di depan angka diabaikan): 'LINGKUNGAN 7-KAKASKASEN' =
    'KAKASKASEN LINGKUNGAN 07'."""
    def tok(s):
        return {str(int(w)) if w.isdigit() else w for w in re.findall(r"[A-Z0-9]+", str(s or "").upper())}
    ta, tb = tok(a), tok(b)
    return bool(ta) and ta == tb


def ids_cluster(s):
    """ID cluster yang HP-nya ikut dibandingkan dari satu cluster saudara / entri arsip."""
    out = {str(i) for i in (s.get("ids_hpdb") or ())} | {str(i) for i in (s.get("ids_arsip") or ())}
    out |= set(ID_RX.findall("%s %s %s" % (s.get("label") or "", s.get("kode") or "",
                                            os.path.basename(str(s.get("dir") or "").rstrip("\\/")))))
    return out


def desain_lama(hp_xy, cables, skip_ids, lim_m=DESAIN_LAMA_M, min_n=DESAIN_LAMA_MIN):
    """hp_xy: [(x, y, ...)] WGS84; cables: [dict(design, coords, bb)] dari read_dl_cables. Desain ber-ID (bukan skip_ids)
    yang kabelnya <= lim_m dari HP -> {id: dict(design, n_hp, d_min)}; n_hp = jumlah HP cluster ini <= lim_m dari kabelnya."""
    if not hp_xy or not cables:
        return {}
    lat0 = sum(h[1] for h in hp_xy) / float(len(hp_xy))
    kx = 111320.0 * math.cos(math.radians(lat0))
    ky = 110540.0
    pad_x, pad_y = lim_m / kx, lim_m / ky
    skip = {str(i) for i in skip_ids or ()}
    per = {}
    for c in cables:
        m = ID_RX.search(c.get("design") or "")
        if not m or m.group(1) in skip:
            continue
        per.setdefault(m.group(1), [c["design"], []])[1].append(c)
    out = {}
    for did, (dname, cs) in per.items():
        near, dmin, idx, i_min = 0, None, [], None
        for k_h, h in enumerate(hp_xy):
            x, y = h[0], h[1]
            best = None
            for c in cs:
                bb = c["bb"]
                if x < bb[0] - pad_x or x > bb[2] + pad_x or y < bb[1] - pad_y or y > bb[3] + pad_y:
                    continue
                p = c["coords"]
                for i in range(len(p) - 1):
                    ax, ay = (p[i][0] - x) * kx, (p[i][1] - y) * ky
                    bx, by = (p[i + 1][0] - x) * kx, (p[i + 1][1] - y) * ky
                    dx, dy = bx - ax, by - ay
                    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1e-12)))
                    d = math.hypot(ax + t * dx, ay + t * dy)
                    if best is None or d < best:
                        best = d
            if best is not None and best <= lim_m:
                near += 1
                idx.append(k_h)
                if dmin is None or best < dmin:
                    dmin, i_min = best, k_h
        if near >= min_n:
            # 3.15.62: idx = indeks HP (urutan hp_xy) <= lim_m dari kabel, i_min = HP terdekat (titik temuan)
            out[did] = {"design": dname, "n_hp": near, "d_min": dmin, "idx": idx, "i_min": i_min}
    return out


# ---------- 3.15.61: folder referensi BERSAMA tim (OneDrive / Google Drive tersinkron) ----------
# Laptop berbeda membaca folder yang sama. Supaya dua laptop tidak pernah menimpa berkas yang sama (dan sinkronisasi tidak
# membuat salinan konflik yang isinya hilang), tiap laptop MENULIS berkasnya sendiri (ARSIP_HP_CLUSTER_<laptop>.json,
# COLO_RENCANA_<laptop>.csv) dan setiap run MEMBACA semua berkas yang cocok pola: berkas tiap laptop, berkas lama tanpa
# nama laptop, dan salinan konflik OneDrive/Drive ("ARSIP_HP_CLUSTER-LAPTOP.json", "ARSIP_HP_CLUSTER (1).json").
ARSIP_POLA = re.compile(r"^ARSIP_HP_CLUSTER.*\.json$", re.IGNORECASE)


def nama_laptop():
    """Nama komputer untuk nama berkas (huruf/angka/-), mis. 'LAPTOP-7Q2K'. Browser / tanpa nama -> 'LAPTOP'."""
    n = os.environ.get("COMPUTERNAME") or ""
    if not n:
        try:
            import socket
            n = socket.gethostname() or ""
        except Exception as e:      # noqa: BLE001 - Pyodide/sandbox tanpa socket
            _ = e
            n = ""
    n = re.sub(r"[^A-Za-z0-9-]+", "-", n).strip("-").upper()[:40]
    return n if n and n != "LOCALHOST" else "LAPTOP"


def berkas_bersama(folder, pola):
    """Berkas di `folder` (tanpa subfolder) yang namanya cocok `pola`, urut nama."""
    try:
        nama = os.listdir(folder)
    except OSError:
        return []
    return [os.path.join(folder, n) for n in sorted(nama) if pola.match(n) and os.path.isfile(os.path.join(folder, n))]


def arsip_berkas(folder):
    """Berkas arsip yang DITULIS laptop ini."""
    return os.path.join(folder, "ARSIP_HP_CLUSTER_%s.json" % nama_laptop())


def arsip_baca_folder(folder):
    """{kode: entri} gabungan semua berkas arsip di folder. Kode sama di beberapa berkas -> entri bertanggal terbaru
    (tanggal sama: berkas yang diubah paling akhir). Satu berkas saja = isi berkas itu apa adanya (sama dengan 3.15.60)."""
    out, skor = {}, {}
    for p in berkas_bersama(folder, ARSIP_POLA):
        try:
            mt = os.path.getmtime(p)
        except OSError:
            continue
        for k, e in arsip_baca(p).items():
            s = (_tgl_ord(e.get("tanggal")) if isinstance(e, dict) else 0, mt)
            if k not in skor or s > skor[k]:
                skor[k], out[k] = s, e
    return out
