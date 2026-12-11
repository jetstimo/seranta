# -*- coding: utf-8 -*-
"""3.15.18 (arahan pengguna 'UPDATE SERANTA 2 DES 2026'): template HPDB HP MANAGEMENT (HPDB_202505IFT_.xlsx) dan
susunan folder POLE di KMZ. Keduanya keputusan REJECT bila tidak sesuai.

- Header: kolom A-BK (63 kolom, template terbaru 9 Des 2026) harus sama persis dengan template (urutan, huruf
  besar/kecil, ejaan). Spasi di awal/akhir sel diabaikan (tak terlihat; template sendiri menulis
  'HOMEPASS_BUSINESS_SEGMENT ' dengan spasi). Kolom tambahan setelah BK = warning.
- 3.15.36 (arahan pengguna 'UPDATE SERANTA' 9 Des 2026, REFERENSI HEADER TERBARU): kolom AK-BK (CUSTOMER_ID ...
  ONT_MAC_ADDRESS, DWELLING_TYPE) judulnya wajib sama; ISINYA BEBAS (kosong, '-', atau isian lain) - tidak dicek.
- Isian wajib (sel merah di template): C = 'IFORTE SOLUSI INFOTEK'; T = JALAN/GANG/LORONG; X terisi; AC-AG terisi (dan
  sama dengan FINDIM - dicek di bagian ADMINISTRASI); AH/AI terisi angka; AJ = HOME/NON-HOME.
- KMZ: subfolder langsung di folder POLE hanya boleh 'NP 6M', 'NP 7M', 'NP 9M', 'EP' (boleh tidak lengkap); nama lain,
  titik langsung di POLE, atau KMZ tanpa folder POLE = reject.
Modul murni Python (tanpa QGIS) agar mudah diuji."""
import re

TEMPLATE = [
    "HOMEPASS_ID_IOH", "HOMEPASS_ID_PARTNER", "HOMEPASS_OWNER", "HOMEPASS_PROJECTNAME", "HOMEPASS_ADDITION_TYPE",
    "HOMEPASS_RFSDATE", "HOMEPASS_AVAILABILITY", "HOMEPASS_STATUS", "HOMEPASS_CLASS", "HOMEPASS_BUSINESS_SEGMENT",
    "SITE_ID", "SITE_TYPE", "IOH_BUSINESS_AREA", "CLUSTER_COMMERCIAL_NAME", "CLUSTER_NAME", "BUILDING_TYPE",
    "BUILDING_TOWER_COMMERCIAL_NAME", "BUILDING_TOWER_NAME", "PROPERTY_MANAGEMENT_NAME", "HOMEPASS_ADDRESS_PREFIX",
    "HOMEPASS_ADDRESS", "HOMEPASS_ADDRESS_SUFFIX", "HOMEPASS_ADDRESS_BLOCK", "HOMEPASS_ADDRESS_NUMBER",
    "NEIGHBORHOOD_NO_RT", "HAMLET_NO_RW", "FLOOR", "HOMEPASS_UNIT_NUMBER", "SUBDISTRICT", "DISTRICT", "CITY",
    "PROVINCE", "POSTAL_CODE", "HOMEPASS_LATITUDE", "HOMEPASS_LONGITUDE", "HOMEPASS_HOME_CATEGORY", "CUSTOMER_ID",
    "CUSTOMER_NAME", "CUSTOMER_SERVICE_ACTIVATION_DATE", "CUSTOMER_BILLING_ACTIVATION_DATE", "CUSTOMER_STATUS",
    # 3.15.36: template terbaru - 21 kolom baru AP-BJ, DWELLING_TYPE pindah dari AP ke BK
    "NNI1_HOSTNAME", "NNI2_HOSTNAME", "OLT_RACK", "OLT_ID", "OLT_CODE", "FDT_ID", "FDT_CODE", "FDT_LATITUDE",
    "FDT_LONGITUDE", "FAT_ID", "FAT_CODE", "FAT_LATITUDE", "FAT_LONGITUDE", "FAT_PORT_ID", "OLT_FRAME", "OLT_SLOT",
    "OLT_PORT", "OLT_LATITUDE", "OLT_LONGITUDE", "ONT_SERIAL_NUMBER", "ONT_MAC_ADDRESS",
    "DWELLING_TYPE"]
# kolom AK (indeks 36) s.d. BK: judul wajib sama, isi bebas
AWAL_ISI_BEBAS = 36

OWNER = "IFORTE SOLUSI INFOTEK"
PREFIX_OK = ("JALAN", "GANG", "LORONG")
CATEGORY_OK = ("HOME", "NON-HOME")
POLE_SUB_OK = ("NP 6M", "NP 7M", "NP 9M", "EP")
POLE_RX = re.compile(r"(?i)^\s*poles?\s*$")
KOSONG = ("", "-")

# (huruf kolom, nama kolom, jenis aturan)
RULES = [
    ("C", "HOMEPASS_OWNER", "owner"),
    ("T", "HOMEPASS_ADDRESS_PREFIX", "prefix"),
    ("X", "HOMEPASS_ADDRESS_NUMBER", "isi"),
    ("AC", "SUBDISTRICT", "isi"), ("AD", "DISTRICT", "isi"), ("AE", "CITY", "isi"), ("AF", "PROVINCE", "isi"),
    ("AG", "POSTAL_CODE", "isi"),
    ("AH", "HOMEPASS_LATITUDE", "angka"), ("AI", "HOMEPASS_LONGITUDE", "angka"),
    ("AJ", "HOMEPASS_HOME_CATEGORY", "kategori"),
]


def col_letter(i):
    """0 -> A, 27 -> AB."""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _t(v):
    return str(v if v is not None else "").strip()


# 3.15.28 (arahan atasan pengguna, 7 Des 2026): nama sheet data HP wajib 'HP MANAGEMENT' atau 'HPDB'; selain itu reject.
# Huruf besar/kecil dan spasi di awal/akhir/ganda diabaikan; ejaan lain ('ROW to COLUMN', 'Sheet1', 'HP_MANAGEMENT') = salah.
SHEET_SAH = ("HP MANAGEMENT", "HPDB")


def sheet_ok(name):
    return re.sub(r"\s+", " ", _t(name)).upper() in SHEET_SAH


def check_header(header):
    """header: daftar teks sel baris judul. -> (beda [(huruf, tertulis, seharusnya)], tambahan [(huruf, nama)])."""
    h = [_t(c) for c in header]
    while h and not h[-1]:
        h.pop()
    diff = []
    for i, want in enumerate(TEMPLATE):
        got = h[i] if i < len(h) else ""
        if got != want:
            diff.append((col_letter(i), got, want))
    extra = [(col_letter(i), c) for i, c in enumerate(h[len(TEMPLATE):], start=len(TEMPLATE)) if c]
    return diff, extra


def isi_tanpa_judul(header, rows, first_row):
    """3.15.23 (arahan pengguna 4 Des 2026, HPDB DUSUN DARUSSALAM: catatan 'ok' / 'Nooook' dan label rumah di kolom BM-BN
    di samping tabel): sel berisi di kolom yang tidak berjudul (di kanan kolom terakhir atau kolom kosong di tengah)
    = coretan/catatan kerja yang tertinggal di HPDB -> REJECT.
    rows: baris setelah judul; first_row: nomor baris spreadsheet baris pertama.
    -> [(huruf kolom, [(nomor baris, isi)])] urut kolom."""
    h = [_t(c) for c in header]
    per = {}
    for k, r in enumerate(rows):
        for i, c in enumerate(r):
            v = _t(c)
            if v and (i >= len(h) or not h[i]):
                per.setdefault(i, []).append((first_row + k, v))
    return [(col_letter(i), per[i]) for i in sorted(per)]


def _index(header, name, pos):
    """Kolom menurut nama persis; bila tidak ada, posisi template (vendor sering hanya salah judul)."""
    h = [_t(c) for c in header]
    if name in h:
        return h.index(name)
    up = [c.upper() for c in h]
    if name in up:
        return up.index(name)
    return pos if pos < len(h) else None


def is_hp_row(r):
    return sum(1 for c in r if _t(c) not in KOSONG) >= 3


def check_rows(header, rows, first_row):
    """rows: baris data setelah judul (first_row = nomor baris spreadsheet baris pertama).
    -> daftar (huruf, nama, aturan, [(nomor baris, isi)]) untuk kolom yang dilanggar."""
    out = []
    for letter, name, rule in RULES:
        pos = TEMPLATE.index(name)
        ix = _index(header, name, pos)
        bad = []
        for j, r in enumerate(rows, start=first_row):
            if not is_hp_row(r):
                continue
            v = _t(r[ix]) if ix is not None and ix < len(r) else ""
            if rule == "owner":
                ok = v == OWNER
            elif rule == "prefix":
                ok = v in PREFIX_OK
            elif rule == "kategori":
                ok = v in CATEGORY_OK
            elif rule == "angka":
                try:
                    float(v.replace(",", "."))
                    ok = True
                except ValueError:
                    ok = False
            else:
                ok = v not in KOSONG
            if not ok:
                bad.append((j, v))
        if bad:
            out.append((letter, name, rule, bad))
    return out


def rule_text(rule):
    return {"owner": "harus '%s'" % OWNER, "prefix": "harus JALAN/GANG/LORONG", "kategori": "harus HOME/NON-HOME",
            "angka": "wajib terisi koordinat", "isi": "wajib terisi"}[rule]


# ---------- 3.15.19: konversi HPDB format lama (63 kolom 'ROW to COLUMN') ke template HP MANAGEMENT ----------
# Header persis seperti berkas template HPDB_202505IFT_.xlsx (kolom J memang berakhiran spasi di template).
TEMPLATE_EXACT = [("HOMEPASS_BUSINESS_SEGMENT " if t == "HOMEPASS_BUSINESS_SEGMENT" else t) for t in TEMPLATE]
# warna judul template: hijau (data partner), biru (opsional), merah (data pelanggan, diisi operator)
HEADER_FILL = {i: ("FFFF0000" if 36 <= i <= 40 else "FF00B0F0" if i in (4, 6, 7, 9, 10, 15, 16, 17, 18) else "FF92D050")
               for i in range(len(TEMPLATE))}


def _n(s):
    s = re.sub(r"(?i)LONG?T+ITUDE|LONGT?ITUTE", "LONGITUDE", str(s or ""))
    s = re.sub(r"(?i)LATT+ITUDE|LATT?ITUTE", "LATITUDE", s)
    return re.sub(r"[^A-Z0-9]", "", s.upper())


# nama kolom format lama / salah tulis yang lazim -> kolom template (dibandingkan tanpa spasi & garis bawah)
ALIASES = {
    "HOMEPASS_ADDRESS_NUMBER": ("HOMEPASSHOUSENUMBER", "HOUSENUMBER", "NOMORRUMAH", "NORUMAH"),
    "CUSTOMER_SERVICE_ACTIVATION_DATE": ("CUSTOMERACTIVATIONDATE",),
    "CUSTOMER_BILLING_ACTIVATION_DATE": ("CUSTOMERBILLINGCYCLE", "CUSTOMERBILLINGDATE"),
    "SUBDISTRICT": ("KELURAHAN", "DESA"), "DISTRICT": ("KECAMATAN",), "CITY": ("KOTA", "KABUPATEN", "KOTAKABUPATEN"),
    "PROVINCE": ("PROVINSI", "PROPINSI"), "POSTAL_CODE": ("KODEPOS", "POSTCODE"),
    "HOMEPASS_LATITUDE": ("LATITUDE", "LAT"), "HOMEPASS_LONGITUDE": ("LONGITUDE", "LONG", "LON", "LNG"),
    "HOMEPASS_HOME_CATEGORY": ("HOMECATEGORY",), "NEIGHBORHOOD_NO_RT": ("RT",), "HAMLET_NO_RW": ("RW",),
}

_PREFIX_MAP = {"JALAN": "JALAN", "JL": "JALAN", "JLN": "JALAN", "JLAN": "JALAN", "JALANRAYA": "JALAN", "JLRAYA": "JALAN",
               "GANG": "GANG", "GG": "GANG", "GNG": "GANG", "LORONG": "LORONG", "LR": "LORONG", "LRG": "LORONG",
               "LRNG": "LORONG"}
_NONHOME_RX = re.compile(r"RUKO|TOKO|KIOS|WARUNG|KANTOR|SEKOLAH|MASJID|MUSHOLA|MUSHALA|GEREJA|PURA|VIHARA|KLENTENG|"
                         r"PUSKESMAS|KLINIK|BENGKEL|GUDANG|PABRIK|HOTEL|LOSMEN|KOS\b|KOST|APOTEK|BANK|MINIMARKET|"
                         r"INDOMARET|ALFAMART|RUMAH MAKAN|RESTO|CAFE|KAFE|SALON|LAUNDRY|BALAI|POS\b|SOHO|COMMERCIAL|BISNIS|USAHA")
_HOME_RX = re.compile(r"^(HOUSE|HOME|RUMAH|RESIDEN\w*|LANDED|SDU)$")


def _num(v):
    try:
        return float(str(v).strip().replace(",", "."))
    except ValueError:
        return None


def source_map(header):
    """Kolom asal untuk tiap kolom template -> ({indeks template: indeks asal}, [(huruf, nama) kolom asal tak terpakai])."""
    src = {}
    for i, c in enumerate(header):
        k = _n(c)
        if k and k not in src:
            src[k] = i
    out = {}
    for ti, name in enumerate(TEMPLATE):
        for k in (_n(name),) + ALIASES.get(name, ()):
            if k in src and src[k] not in out.values():
                out[ti] = src[k]
                break
    used = set(out.values())
    left = [(col_letter(i), _t(c)) for i, c in enumerate(header) if _t(c) and i not in used]
    return out, left


def convert(header, rows, first_row, wilayah=None):
    """Susun ulang baris HPDB menjadi 63 kolom template HP MANAGEMENT dan perbaiki isian wajib yang PASTI benar.

    wilayah(kel, kec, kota, prov) -> None atau dict {kel, kec, city, prov, pos, reg, ket} dari FINDIM (sudah diputuskan
    pemanggil: hanya bila kelurahan cocok dan baris FINDIM konsisten).
    -> dict(rows=[[63 nilai]], asal=[nomor baris asal], ubah=[(baris_baru, huruf, kolom, lama, baru, alasan)],
            manual=[(baris_baru, huruf, kolom, isi, perlu)], buang=[(huruf, nama, jumlah_sel_berisi)], peta=mapping)
    Nilai yang tidak bisa dipastikan (nomor rumah kosong, koordinat bukan angka, kelurahan tak ada di FINDIM) TIDAK
    dikarang: ditandai 'manual'."""
    mp, left = source_map(header)
    out, asal, ubah, manual = [], [], [], []
    ix = {n: i for i, n in enumerate(TEMPLATE)}
    L = {n: col_letter(i) for i, n in enumerate(TEMPLATE)}
    buang = []
    for letter, name in left:
        ci = next(i for i, c in enumerate(header) if col_letter(i) == letter)
        nb = sum(1 for r in rows if is_hp_row(r) and ci < len(r) and _t(r[ci]) not in KOSONG)
        buang.append((letter, name, nb))
    cache = {}
    for j, r in enumerate(rows, start=first_row):
        if not is_hp_row(r):
            continue
        rn = 2 + len(out)                                     # 3.15.36: judul di baris 1, data mulai baris 2
        v = [(_t(r[mp[ti]]) if ti in mp and mp[ti] < len(r) else "") for ti in range(len(TEMPLATE))]

        def setv(name, new, why):
            old = v[ix[name]]
            if new != old:
                v[ix[name]] = new
                ubah.append((rn, L[name], name, old, new, why))
        # C pemilik homepass
        if v[ix["HOMEPASS_OWNER"]] != OWNER:
            setv("HOMEPASS_OWNER", OWNER, "pemilik homepass wajib '%s'" % OWNER)
        # T awalan alamat
        pre = v[ix["HOMEPASS_ADDRESS_PREFIX"]]
        k = _n(pre)
        if pre not in PREFIX_OK:
            if k in _PREFIX_MAP:
                setv("HOMEPASS_ADDRESS_PREFIX", _PREFIX_MAP[k], "singkatan/ejaan dibakukan")
            else:
                m = re.match(r"\s*(JALAN|JLN?|GANG|GG|LORONG|LRG?)\b\.?", v[ix["HOMEPASS_ADDRESS"]].upper())
                if m:
                    setv("HOMEPASS_ADDRESS_PREFIX", _PREFIX_MAP[_n(m.group(1))],
                         "diambil dari awal HOMEPASS_ADDRESS '%s'" % v[ix["HOMEPASS_ADDRESS"]][:30])
                else:
                    manual.append((rn, L["HOMEPASS_ADDRESS_PREFIX"], "HOMEPASS_ADDRESS_PREFIX", pre, "isi JALAN/GANG/LORONG"))
        # X nomor rumah
        if v[ix["HOMEPASS_ADDRESS_NUMBER"]] in KOSONG:
            manual.append((rn, L["HOMEPASS_ADDRESS_NUMBER"], "HOMEPASS_ADDRESS_NUMBER", v[ix["HOMEPASS_ADDRESS_NUMBER"]],
                           "isi nomor rumah"))
        # AC-AG wilayah = FINDIM, M = region FINDIM
        key = tuple(v[ix[n]] for n in ("SUBDISTRICT", "DISTRICT", "CITY", "PROVINCE"))
        if key not in cache:
            cache[key] = wilayah(*key) if wilayah else None
        w = cache[key]
        if w and w.get("kel"):
            for name, f in (("SUBDISTRICT", "kel"), ("DISTRICT", "kec"), ("CITY", "city"), ("PROVINCE", "prov"),
                            ("POSTAL_CODE", "pos")):
                if w.get(f) and w.get("lemah"):
                    # acuan bukan FINDIM (kolom final kosong): saran saja, nilai vendor tidak diubah
                    if str(v[ix[name]]) != str(w[f]):
                        manual.append((rn, L[name], name, v[ix[name]],
                                       "konfirmasi: %s menulis '%s' (FINDIM final kosong)" % (w.get("id", ""), w[f])))
                elif w.get(f):
                    setv(name, w[f], "disamakan dengan %s" % w.get("id", ""))
                elif v[ix[name]] in KOSONG:
                    manual.append((rn, L[name], name, v[ix[name]], "FINDIM juga kosong; isi sesuai BAKP"))
            if w.get("reg") and v[ix["IOH_BUSINESS_AREA"]] != w["reg"]:
                setv("IOH_BUSINESS_AREA", w["reg"], "rumus kolom M template: region menurut CITY")
        else:
            for name in ("SUBDISTRICT", "DISTRICT", "CITY", "PROVINCE", "POSTAL_CODE"):
                if v[ix[name]] in KOSONG:
                    manual.append((rn, L[name], name, v[ix[name]], "wajib terisi"))
            if not (w or {}).get("skip"):       # skip: kelurahan cocok FINDIM, hanya acuan tulisan resmi yang tak ada
                manual.append((rn, L["SUBDISTRICT"], "SUBDISTRICT", key[0],
                               (w or {}).get("ket") or "wilayah tidak bisa dipastikan dari FINDIM; cek manual"))
        # AH/AI koordinat
        for name in ("HOMEPASS_LATITUDE", "HOMEPASS_LONGITUDE"):
            x = _num(v[ix[name]])
            if x is None:
                manual.append((rn, L[name], name, v[ix[name]], "koordinat harus angka"))
            else:
                v[ix[name]] = x
        # AJ kategori
        cat = v[ix["HOMEPASS_HOME_CATEGORY"]]
        if cat not in CATEGORY_OK:
            kc = _n(cat)
            bt = v[ix["BUILDING_TYPE"]].upper().strip()
            if kc in ("HOME", "RUMAH", "RESIDENTIAL"):
                setv("HOMEPASS_HOME_CATEGORY", "HOME", "ejaan dibakukan")
            elif kc in ("NONHOME", "NONRUMAH", "NONRESIDENTIAL", "BUSINESS"):
                setv("HOMEPASS_HOME_CATEGORY", "NON-HOME", "ejaan dibakukan (pakai tanda hubung)")
            elif _HOME_RX.match(bt):
                setv("HOMEPASS_HOME_CATEGORY", "HOME", "dari BUILDING_TYPE '%s'" % bt)
            elif _NONHOME_RX.search(bt) or _NONHOME_RX.search(v[ix["HOMEPASS_ADDRESS_NUMBER"]].upper()):
                setv("HOMEPASS_HOME_CATEGORY", "NON-HOME", "dari BUILDING_TYPE/nama bangunan")
            else:
                manual.append((rn, L["HOMEPASS_HOME_CATEGORY"], "HOMEPASS_HOME_CATEGORY", cat, "isi HOME atau NON-HOME"))
        # kode pos & tanggal RFS sebagai angka seperti template
        for name in ("POSTAL_CODE", "HOMEPASS_RFSDATE"):
            if re.match(r"^\d+(\.0)?$", str(v[ix[name]])):
                v[ix[name]] = int(float(v[ix[name]]))
        out.append(v)
        asal.append(j)
    return {"rows": out, "asal": asal, "ubah": ubah, "manual": manual, "buang": buang, "peta": mp}


def check_pole_folders(root, strip=None):
    """root: elemen KML. -> (ada_folder_pole, masalah [(teks, [(x, y)])]). Hanya tingkat langsung di bawah POLE."""
    def loc(t):
        return t.rsplit("}", 1)[-1]

    def name(el):
        return next(((c.text or "").strip() for c in el if loc(c.tag) == "name"), "")

    def pts(el):
        out = []
        for g in el.iter():
            if loc(g.tag) == "coordinates" and g.text:
                p = g.text.strip().split()
                if p:
                    try:
                        x, y = p[0].split(",")[:2]
                        out.append((float(x), float(y)))
                    except ValueError:
                        continue
        return out

    poles, issues = [], []

    def walk(el):
        for ch in el:
            tg = loc(ch.tag)
            # 3.15.40 (KARANGPAWITAN 2296533789, 11 Des 2026): POLE bisa <Document> (ikon bola dunia di Google Earth,
            # folder ditempel dari KMZ lain) - itu sah, sama seperti <Folder>; dulu dianggap 'tidak punya folder POLE'
            if tg in ("Folder", "Document") and POLE_RX.match(name(ch)):
                poles.append(ch)
            elif tg in ("Folder", "Document"):
                walk(ch)
    walk(root)
    for pf in poles:
        loose = []
        for ch in pf:
            tg = loc(ch.tag)
            if tg in ("Folder", "Document"):
                nm = name(ch)
                if nm not in POLE_SUB_OK:
                    issues.append(("subfolder '%s'" % nm, pts(ch)))
            elif tg == "Placemark":
                loose.append(ch)
        if loose:
            issues.append(("%d titik langsung di folder %s tanpa subfolder" % (len(loose), name(pf)),
                           [p for ch in loose for p in pts(ch)]))
    return bool(poles), issues
