# -*- coding: utf-8 -*-
"""
BAKP reminder & offline check (Berita Acara Kesepakatan Perijinan / community permit form).

Part of Seranta - FTTH Design Assistant.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. Licensed under GPL-3.0-or-later (see LICENSE).

No AI, no internet, no account needed. The tool:
  * reminds the designer that the BAKP must be checked and builds a visual checklist that puts each
    BAKP page next to the values it must match (cluster ID, homepass, kelurahan/kecamatan, RT/RW, vendor);
  * detects, offline, stamps or signatures that were pasted digitally (the same transparent image reused
    on several pages, or a coloured stamp on a black-and-white scan), counts pages, and checks the
    cluster ID in the file name.
Only the Python standard library, numpy and the Qt bundled with QGIS are used (Pillow as fallback).
"""
try:
    from . import _log
except ImportError:  # dijalankan sebagai modul lepas (uji unit)
    import _log
import base64
import hashlib
import os
import re
import zlib

try:
    import numpy as np
except Exception:          # pragma: no cover - numpy ships with QGIS
    np = None

MODES = ["Check automatically (offline) + checklist in the report (recommended)", "Skip"]
BAKP_RX = re.compile(r"BAKP|PERI[JZ]INAN|KESEPAKATAN|BA[\s_-]*KP|BERITA[\s_-]*ACARA|IZIN[\s_-]*WARGA|PERSETUJUAN[\s_-]*WARGA",
                     re.IGNORECASE)
IMG_EXT = (".pdf", ".jpg", ".jpeg", ".png")
MAX_PAGES = 40          # dulu 6: BAKP gabungan beberapa RT (16 halaman, review Jambi 2026) tidak terbaca utuh
SCAN_MAX_PAGES = 6      # batas halaman untuk MENGENALI kandidat BAKP dari isi file (bukan batas baca)
SET_HASH_MAX = 50       # beda hash halaman (dari 256 bit) <= ini = templat halaman 1 BAKP yang sama (awal set baru)


# ---------------------------------------------------------------------------------------------
# Mencari file BAKP
# ---------------------------------------------------------------------------------------------
def find_bakp(folder):
    """Semua file BAKP di folder cluster (dan satu tingkat subfolder, kecuali folder hasil INPUT*)."""
    hits = []
    for root, dirs, files in os.walk(folder):
        rel = os.path.relpath(root, folder)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = sorted(d for d in dirs if not d.upper().startswith(("INPUT", "HASIL_PASCA"))) if depth < 1 else []
        for f in sorted(files):
            if f.startswith("~$") or not f.lower().endswith(IMG_EXT):
                continue
            if BAKP_RX.search(f) or _typo_bakp(f):
                hits.append(os.path.join(root, f))
    return hits


_AREA_STOP = {"BAKP", "BA", "KP", "KELURAHAN", "KEL", "DESA", "GAMPONG", "NAGARI", "KECAMATAN", "KEC", "PDF", "SCAN",
              "IZIN", "WARGA", "BERITA", "ACARA", "PERIZINAN", "PERIJINAN", "KESEPAKATAN", "RT", "RW", "LINGKUNGAN", "LK",
              "DUSUN", "FINAL", "REV", "HP", "LINGK", "RPS", "IOH", "BMI", "DGT", "PULSAR", "JL", "JALAN"}


def _area_tokens(name):
    return {t for t in re.findall(r"[A-Z]{3,}", os.path.splitext(name)[0].upper()) if t not in _AREA_STOP}


def _sibling_area_bakp(folder, cid=""):
    """BAKP wilayah di folder cluster saudara (satu/dua tingkat ke atas). -> (path, nama folder saudara) atau None."""
    me = os.path.abspath(folder)
    mine = set()
    for p in (me, os.path.dirname(me)):
        mine |= _area_tokens(os.path.basename(p))
    if not mine:
        return None
    for up in (os.path.dirname(me), os.path.dirname(os.path.dirname(me))):
        try:
            sibs = [os.path.join(up, d) for d in sorted(os.listdir(up)) if os.path.isdir(os.path.join(up, d))]
        except OSError:
            continue
        for s in sibs:
            if os.path.normcase(s) in (os.path.normcase(me), os.path.normcase(os.path.dirname(me))) or \
                    os.path.basename(s).upper().startswith(("INPUT", "_")):
                continue
            for p in find_bakp(s):
                f = os.path.basename(p)
                ids = ids_in_name(f)
                tok = _area_tokens(f)
                if tok and tok <= mine and (not ids or (cid and cid in ids)):
                    return p, os.path.basename(s)
    return None


def _typo_bakp(name):
    """3.14.0: salah ketik satu huruf/tukar huruf pada kata BAKP (BKAP, BAPK, BAKB) di nama berkas."""
    try:
        from . import kenali as _k
    except ImportError:
        import kenali as _k
    return any(len(t) == 4 and t != "BAKO" and _k.lev(t, "BAKP", 3) <= 1 for t in _k.tokens(name))


OTHER_DOC_RX = re.compile(r"HPDB|KMZ|TSSR|EVID[AE]N[CS]E|FOTO|PHOTO|SURVEY|BOQ|BOM|INVOICE|QC_|RINGKASAN|LAPORAN",
                          re.IGNORECASE)
CONTENT_RX = re.compile(rb"BERITA\s*ACARA|KESEPAKATAN|PERI[JZ]INAN|PERSETUJUAN\s+WARGA", re.IGNORECASE)
# 3.15.45: kata kunci pada TEKS PDF yang sudah diurai (huruf saja, tanpa spasi; potongan TJ/kerning ikut tersambung)
TEXT_RX = re.compile(r"BERITAACARA|KESEPAKATAN|PERI[JZ]INAN|PERSETUJUANWARGA|IZINWARGA")
# judul formulir BAKP: cukup kuat untuk mengenali BAKP walau nama berkasnya seperti dokumen lain (mis. 'HPDB_....pdf')
TITLE_RX = re.compile(r"BERITAACARAKESEPAKATAN|KESEPAKATANPERI[JZ]INAN|BERITAACARAPERI[JZ]INAN")
PDF_READ_MAX = 40000000     # byte PDF yang diurai untuk mencari teks/halaman (BAKP hasil scan 5-14 MB)
_STREAM_RX = re.compile(rb"<<((?:[^<>]|<<(?:[^<>]|<<[^<>]*>>)*>>|<[0-9A-Fa-f\s]*>)*)>>\s*stream\r?\n", re.S)


def _pdf_streams(data):
    """Isi setiap stream PDF (FlateDecode diurai; stream gambar dilewati). -> [bytes]."""
    out = []
    for m in _STREAM_RX.finditer(data):
        d = m.group(1)
        if re.search(rb"/Subtype\s*/Image|/DCTDecode|/JPXDecode|/CCITTFax|/JBIG2", d):
            continue
        a = m.end()
        b = data.find(b"endstream", a)
        if b < 0:
            continue
        raw = data[a:b]
        if b"/FlateDecode" in d:
            try:
                raw = zlib.decompressobj().decompress(raw, 4000000)
            except zlib.error:
                continue
        elif re.search(rb"/Filter", d):
            continue                      # filter lain (LZW/ASCII85) jarang di teks BAKP: dilewati
        out.append(raw)
    return out


def _pdf_literal(s):
    """Isi string literal PDF '(...)' (tanpa kurung) -> bytes, escape diurai."""
    out, i, n = bytearray(), 0, len(s)
    while i < n:
        c = s[i]
        if c == 0x5C and i + 1 < n:       # backslash
            e = s[i + 1]
            if 0x30 <= e <= 0x37:
                j = i + 1
                while j < n and j < i + 4 and 0x30 <= s[j] <= 0x37:
                    j += 1
                out.append(int(s[i + 1:j], 8) & 0xFF)
                i = j
                continue
            out += {0x6E: b"\n", 0x72: b"\r", 0x74: b"\t", 0x62: b"\b", 0x66: b"\f"}.get(e, bytes([e]))
            i += 2
            continue
        out.append(c)
        i += 1
    return bytes(out)


_LIT_RX = re.compile(rb"\(((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*)\)", re.S)
_HEX_RX = re.compile(rb"<([0-9A-Fa-f\s]+)>")


def _cmaps(streams):
    """Peta ToUnicode (bfchar/bfrange) setiap font: [{kode_hex_huruf_besar: teks}]."""
    maps = []
    for s in streams:
        if b"begincmap" not in s:
            continue
        m = {}
        for blk in re.findall(rb"beginbfchar(.*?)endbfchar", s, re.S):
            for a, b in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
                m[a.upper()] = _u16(b)
        for blk in re.findall(rb"beginbfrange(.*?)endbfrange", s, re.S):
            for a, b, rest in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]+>|\[[^\]]*\])", blk):
                lo, hi, w = int(a, 16), int(b, 16), len(a)
                if hi - lo > 4096:
                    continue
                if rest.startswith(b"["):
                    for k, d in enumerate(re.findall(rb"<([0-9A-Fa-f]+)>", rest)):
                        m[("%0*X" % (w, lo + k)).encode()] = _u16(d)
                else:
                    base = int(rest[1:-1], 16)
                    for k in range(hi - lo + 1):
                        m[("%0*X" % (w, lo + k)).encode()] = chr(base + k) if base + k < 0x110000 else ""
        if m:
            maps.append(m)
    return maps


def _u16(h):
    try:
        return bytes.fromhex(h.decode()).decode("utf-16-be", "ignore")
    except ValueError:
        return ""


def pdf_text(path, max_bytes=PDF_READ_MAX):
    """Teks PDF (huruf besar, HANYA huruf A-Z; tanpa pustaka luar) dari string literal dan string hex (ToUnicode) di
    content stream yang sudah diurai FlateDecode. Cukup untuk mengenali judul formulir; bukan ekstraksi tata letak.
    PDF hasil scan (gambar saja) menghasilkan teks kosong."""
    return pdf_info(path, max_bytes)[0]


def pdf_info(path, max_bytes=PDF_READ_MAX):
    """(teks seperti pdf_text, jumlah halaman). Halaman juga dihitung di object stream terkompresi (/ObjStm): PDF scan
    modern menyimpan objek /Page di sana sehingga hitungan dari byte mentah = 0."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(max_bytes)
    except OSError:
        return "", 0
    streams = _pdf_streams(data)
    n_pages = len(re.findall(rb"/Type\s*/Page[^s]", data)) + sum(
        len(re.findall(rb"/Type\s*/Page[^s]", s)) for s in streams if b"/Type" in s and b"begincmap" not in s)
    return _pdf_text_streams(streams), n_pages


def _pdf_text_streams(streams):
    maps = _cmaps(streams)
    parts = []
    for s in streams:
        if b"begincmap" in s or (b"Tj" not in s and b"TJ" not in s and b"'" not in s):
            continue
        for bt in re.findall(rb"BT(.*?)ET", s, re.S):
            for lit in _LIT_RX.findall(bt):
                parts.append(_pdf_literal(lit).decode("latin-1"))
            hexes = [h for h in _HEX_RX.findall(bt)]
            if hexes and maps:
                for m in maps:                    # font tidak dipetakan per halaman: tiap peta dicoba, teks digabung
                    t = []
                    for h in hexes:
                        h = re.sub(rb"\s+", b"", h).upper()
                        w = 4 if any(len(k) == 4 for k in list(m)[:5]) else 2
                        t.append("".join(m.get(h[i:i + w], "") for i in range(0, len(h) - w + 1, w)))
                    parts.append("".join(t))
            elif hexes:
                for h in hexes:
                    try:
                        parts.append(bytes.fromhex(re.sub(rb"\s+", b"", h).decode()).decode("latin-1"))
                    except ValueError:
                        continue
    # 3.15.45: huruf saja, agar 'BERITA  ACARA' / 'BE RI TA' (kerning TJ) tetap cocok
    return re.sub(r"[^A-Z]+", "", "\n".join(parts).upper())


def find_candidates(folder, cluster_id=""):
    """Kandidat BAKP yang namanya TIDAK memuat kata BAKP (spesifikasi X-01 / O.1 / UAT-14): dokumen PDF/gambar di
    folder cluster yang bukan HPDB/KMZ/TSSR/foto evidence. Skor: ID cluster di nama (+3), teks PDF memuat 'Berita
    Acara/Kesepakatan/Perijinan' (+3; 3.15.45: teks diurai dari stream terkompresi), PDF hasil scan 1-6 halaman (+1),
    3.15.45: nama wilayah cluster di nama file (+2); nama seperti dokumen lain (HPDB/KMZ/...) tetap dipertimbangkan bila
    isi PDF memuat judul formulir BAKP. -> [(skor, path, alasan)] urut skor."""
    out = []
    try:
        files = [(folder, f) for f in sorted(os.listdir(folder))]
        # 3.15.8: juga satu tingkat subfolder (mis. 'DOKUMEN\scan 0001.pdf'), kecuali folder hasil/foto
        for d in sorted(os.listdir(folder)):
            pd_ = os.path.join(folder, d)
            if os.path.isdir(pd_) and not d.upper().startswith(("INPUT", "HASIL", "QC", "_")) \
                    and not re.search(r"EVID|FOTO|PHOTO|GAMBAR|IMG", d, re.IGNORECASE):
                files += [(pd_, f) for f in sorted(os.listdir(pd_))]
    except OSError:
        return out
    # 3.15.45: nama wilayah cluster (dari nama folder cluster & induknya) untuk mengenali scan BAKP bernama wilayah saja
    mine = set()
    for p_ in (os.path.abspath(folder), os.path.dirname(os.path.abspath(folder))):
        mine |= _area_tokens(os.path.basename(p_))
    for dd_, f in files:
        p = os.path.join(dd_, f)
        if f.startswith("~$") or not os.path.isfile(p) or not f.lower().endswith(IMG_EXT) or BAKP_RX.search(f):
            continue
        # 3.15.45: isi PDF dibaca (stream FlateDecode + ToUnicode), bukan hanya byte mentah: teks PDF hasil Word/iLovePDF
        # terkompresi sehingga 'Berita Acara ... Perizinan' dulu tidak pernah ditemukan
        txt, n_obj = pdf_info(p) if f.lower().endswith(".pdf") else ("", 0)
        if OTHER_DOC_RX.search(f) and not TITLE_RX.search(txt):
            continue
        score, why = 0, []
        if OTHER_DOC_RX.search(f):
            score += 1
            why.append("judul formulir BAKP di isi PDF walau nama file seperti dokumen lain")
        if cluster_id and cluster_id in f:
            score += 3
            why.append("ID cluster %s di nama file" % cluster_id)
        tok_ = _area_tokens(f)
        ids_ = ids_in_name(f)
        if tok_ and mine and tok_ <= mine and (not ids_ or (cluster_id and cluster_id in ids_)) and \
                not (cluster_id and cluster_id in f):
            score += 2
            why.append("nama wilayah cluster di nama file")
        if f.lower().endswith(".pdf"):
            try:
                with open(p, "rb") as fh:
                    head = fh.read(2000000)
                if CONTENT_RX.search(head) or TEXT_RX.search(txt):
                    score += 3
                    why.append("teks 'Berita Acara/Kesepakatan/Perijinan' di PDF")
                n = len(re.findall(rb"/Type\s*/Page[^s]", head)) or n_obj
                if 1 <= n <= SCAN_MAX_PAGES and re.search(rb"/Subtype\s*/Image", head):
                    score += 1
                    why.append("PDF hasil scan %d halaman" % n)
                if re.search(rb"CamScanner|intsig|Scanner", head, re.IGNORECASE):
                    score += 1
                    why.append("dibuat aplikasi pemindai")
            except OSError as _e:
                _log.note(_e)
        out.append((score, p, "; ".join(why)))
    # 3.15.8: scan PDF yang namanya tanpa kata kunci DAN tanpa ID cluster (mis. 'scan 001.pdf') dulu tidak dikenali (skor
    # maks 2). Bila hanya ada SATU dokumen PDF hasil scan di folder cluster, itulah calon BAKP (+2).
    scans = [o for o in out if o[1].lower().endswith(".pdf") and o[0] >= 1]
    pdfs = [o for o in out if o[1].lower().endswith(".pdf")]
    if len(scans) == 1 and len(pdfs) == 1:
        sc, p, why = scans[0]
        out[out.index(scans[0])] = (sc + 2, p, (why + "; " if why else "") + "satu-satunya PDF scan di folder cluster")
    out = [o for o in out if o[0] >= 3]
    out.sort(key=lambda t: -t[0])
    return out


def ids_in_name(name):
    return re.findall(r"(?<!\d)(\d{9,12})(?!\d)", os.path.basename(name))


# ---------------------------------------------------------------------------------------------
# Pembongkar PDF (hanya yang dibutuhkan: halaman, gambar per halaman, metadata)
# ---------------------------------------------------------------------------------------------
_OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")
_REF = rb"(\d+)\s+\d+\s+R"


def _match_dict(b, i):
    """b[i:] dimulai dengan '<<'; kembalikan indeks setelah '>>' yang berpasangan."""
    depth, n = 0, len(b)
    while i < n:
        if b.startswith(b"<<", i):
            depth += 1
            i += 2
        elif b.startswith(b">>", i):
            depth -= 1
            i += 2
            if depth == 0:
                return i
        elif b[i:i + 1] == b"(":                 # string literal: lewati
            lvl = 0
            while i < n:
                c = b[i:i + 1]
                if c == b"\\":
                    i += 2
                    continue
                if c == b"(":
                    lvl += 1
                elif c == b")":
                    lvl -= 1
                    if lvl == 0:
                        i += 1
                        break
                i += 1
        else:
            i += 1
    return n


class PdfDoc:
    def __init__(self, data):
        self.data = data
        self.objs = {}      # num -> (dict_bytes, stream_bytes|None)
        self._parse()

    def _length_of(self, d):
        m = re.search(rb"/Length\s+" + _REF, d)
        if m:
            mm = re.search(rb"(?<!\d)" + m.group(1) + rb"\s+0\s+obj\s*(\d+)", self.data)
            return int(mm.group(1)) if mm else None
        m = re.search(rb"/Length\s+(\d+)", d)
        return int(m.group(1)) if m else None

    def _parse(self):
        data, pos = self.data, 0
        while True:
            m = _OBJ.search(data, pos)
            if not m:
                break
            num, i = int(m.group(1)), m.end()
            while i < len(data) and data[i:i + 1] in b" \r\n\t":
                i += 1
            dct, stream = b"", None
            if data.startswith(b"<<", i):
                j = _match_dict(data, i)
                dct = data[i:j]
                k = j
                while k < len(data) and data[k:k + 1] in b" \r\n\t":
                    k += 1
                if data.startswith(b"stream", k):
                    s = k + 6
                    if data[s:s + 2] == b"\r\n":
                        s += 2
                    elif data[s:s + 1] in (b"\n", b"\r"):
                        s += 1
                    ln = self._length_of(dct)
                    e = s + ln if ln is not None else -1
                    if ln is None or data.find(b"endstream", e, e + 64) < 0:
                        e = data.find(b"endstream", s)
                        while e > s and data[e - 1:e] in b"\r\n":
                            e -= 1
                    stream = data[s:e]
                    end = data.find(b"endobj", e)
                else:
                    end = data.find(b"endobj", j)
            else:
                end = data.find(b"endobj", i)
                dct = data[i:end] if end > 0 else b""
            self.objs[num] = (dct, stream)
            if end < 0:
                break
            pos = end + 6
        self._parse_objstm()

    def _parse_objstm(self):
        """PDF 1.5+ (mis. hasil CamScanner): objek halaman/katalog disimpan terkompresi di dalam /ObjStm, sehingga
        pembaca objek polos di atas tidak menemukan halaman sama sekali (BAKP Pematangsiantar 2026 terbaca 'Halaman: 0'
        padahal 4 halaman). Objek di dalam ObjStm ditambahkan bila nomornya belum ada (objek polos tetap diutamakan)."""
        for num, (d, s) in list(self.objs.items()):
            if s is None or not re.search(rb"/Type\s*/ObjStm", d):
                continue
            try:
                raw = zlib.decompress(s) if re.search(rb"/FlateDecode", d) else s
                n = int(re.search(rb"/N\s+(\d+)", d).group(1))
                first = int(re.search(rb"/First\s+(\d+)", d).group(1))
                hdr = [int(x) for x in raw[:first].split()]
                pairs = [(hdr[2 * k], hdr[2 * k + 1]) for k in range(min(n, len(hdr) // 2))]
                for k, (onum, off) in enumerate(pairs):
                    if onum in self.objs:
                        continue
                    a = first + off
                    b = first + pairs[k + 1][1] if k + 1 < len(pairs) else len(raw)
                    body = raw[a:b].strip()
                    if body.startswith(b"<<"):
                        body = body[:_match_dict(body, 0)]
                    self.objs[onum] = (body, None)
            except Exception as e:      # ObjStm rusak/filter lain: lewati, objek polos tetap terbaca
                _log.note(e)

    # ---- helpers
    def get(self, num):
        return self.objs.get(int(num), (b"", None))

    def _sub(self, d, key):
        """Nilai kunci: (ref_num) atau (inline_bytes)."""
        m = re.search(rb"/" + key + rb"\s*(<<|" + _REF + rb")", d)
        if not m:
            return None
        if m.group(1) == b"<<":
            j = _match_dict(d, m.start(1))
            return d[m.start(1):j]
        return self.get(int(m.group(2)))[0]

    def pages(self):
        """Daftar (dict_halaman, resources_terwaris) sesuai urutan pohon halaman."""
        root = None
        for n, (d, _) in self.objs.items():
            if re.search(rb"/Type\s*/Catalog", d):
                m = re.search(rb"/Pages\s+" + _REF, d)
                root = int(m.group(1)) if m else None
                break
        out, seen = [], set()

        def walk(num, res):
            if num in seen or len(out) > 500:
                return
            seen.add(num)
            d = self.get(num)[0]
            r = self._sub(d, b"Resources") or res
            if re.search(rb"/Type\s*/Pages", d):
                km = re.search(rb"/Kids\s*\[([^\]]*)\]", d)
                for k in re.findall(_REF, km.group(1) if km else b""):
                    walk(int(k), r)
            elif re.search(rb"/Type\s*/Page(?![s\w])", d):
                out.append((d, r))
        if root:
            walk(root, None)
        if not out:          # cadangan: urutan objek
            for n in sorted(self.objs):
                d = self.objs[n][0]
                if re.search(rb"/Type\s*/Page(?![s\w])", d):
                    out.append((d, self._sub(d, b"Resources")))
        return out

    def images_on(self, res, depth=0):
        """Gambar (num, dict, stream) yang dipakai sumber daya halaman/form."""
        if not res or depth > 3:
            return []
        xo = self._sub(res, b"XObject")
        if not xo:
            return []
        out = []
        for num in re.findall(rb"/[^\s/<>\[\]]+\s+" + _REF, xo):
            num = int(num)
            d, s = self.get(num)
            if re.search(rb"/Subtype\s*/Image", d):
                out.append((num, d, s))
            elif re.search(rb"/Subtype\s*/Form", d):
                out.extend(self.images_on(self._sub(d, b"Resources") or res, depth + 1))
        return out

    def info(self):
        meta = {}
        for n, (d, _) in self.objs.items():
            if re.search(rb"/Producer|/Creator", d) and not re.search(rb"/Type\s*/(Page|Catalog|XObject)", d):
                for k in (b"Producer", b"Creator", b"Author", b"Title"):
                    m = re.search(rb"/" + k + rb"\s*\(([^)]*)\)", d)
                    if m:
                        meta[k.decode()] = m.group(1).decode("latin-1", "replace")
        return meta

    def title_subject(self):
        """Judul & subjek PDF (string literal atau hex UTF-16 '<FEFF...>' seperti keluaran CamScanner). Dipakai hanya
        untuk mencari ID cluster yang tertulis di metadata; tidak memengaruhi cek aplikasi edit (info())."""
        out = []
        for n, (d, _) in self.objs.items():
            if re.search(rb"/Type\s*/(Page|Catalog|XObject)", d):
                continue
            for k in (b"Title", b"Subject"):
                m = re.search(rb"/" + k + rb"\s*(\(([^)]*)\)|<([0-9A-Fa-f\s]*)>)", d)
                if not m:
                    continue
                if m.group(2) is not None:
                    out.append(m.group(2).decode("latin-1", "replace"))
                else:
                    try:
                        b = bytes.fromhex(re.sub(rb"\s", b"", m.group(3)).decode("ascii"))
                        out.append(b[2:].decode("utf-16-be", "replace") if b[:2] == b"\xfe\xff" else
                                   b.decode("latin-1", "replace"))
                    except ValueError:
                        pass
        return out


def _int(d, key, default=0):
    m = re.search(rb"/" + key + rb"\s+(\d+)", d)
    return int(m.group(1)) if m else default


def _filters(d):
    m = re.search(rb"/Filter\s*(\[[^\]]*\]|/\w+)", d)
    return [f.decode() for f in re.findall(rb"/(\w+)", m.group(1))] if m else []


def _png_unpredict(raw, cols, bpp):
    stride, out, prev, i = cols * bpp, bytearray(), bytearray(cols * bpp), 0
    while i < len(raw):
        ft, row = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(len(row)):
            a = row[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if ft == 1:
                row[x] = (row[x] + a) & 255
            elif ft == 2:
                row[x] = (row[x] + b) & 255
            elif ft == 3:
                row[x] = (row[x] + ((a + b) >> 1)) & 255
            elif ft == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[x] = (row[x] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 255
        out += row
        prev = row
    return bytes(out)


def pdf_image_array(doc, d, s):
    """Gambar PDF -> numpy HxWx3 uint8 (DCT/JPEG, Flate 8-bit gray/RGB). None bila tak didukung."""
    if s is None:
        return None
    fl = _filters(d)
    w, h, bpc = _int(d, b"Width"), _int(d, b"Height"), _int(d, b"BitsPerComponent", 8)
    try:
        while fl and fl[0] in ("FlateDecode", "Fl"):
            s = zlib.decompress(s)
            fl = fl[1:]
            if not fl:
                break
        if fl and fl[0] in ("DCTDecode", "DCT"):
            return decode_image(s)
        if fl:
            return None                      # JPX/CCITT/JBIG2: tidak didukung -> cek visual
        if bpc != 8 or not w or not h:
            return None
        ncomp = 3 if re.search(rb"DeviceRGB|/N\s+3", d + _cs_bytes(doc, d)) else 1
        pm = re.search(rb"/Predictor\s+(\d+)", d)
        if pm and int(pm.group(1)) >= 10:
            s = _png_unpredict(s, w, ncomp)
        a = np.frombuffer(s[:w * h * ncomp], np.uint8)
        if a.size < w * h * ncomp:
            return None
        a = a.reshape(h, w, ncomp)
        return np.repeat(a, 3, axis=2) if ncomp == 1 else a
    except Exception:
        return None


def _cs_bytes(doc, d):
    m = re.search(rb"/ColorSpace\s+" + _REF, d)
    if not m:
        return b""
    cd = doc.get(int(m.group(1)))[0]
    m2 = re.search(rb"\[\s*/ICCBased\s+" + _REF, cd)
    return doc.get(int(m2.group(1)))[0] if m2 else cd


# ---------------------------------------------------------------------------------------------
# Gambar: decode/encode/resize (Qt bawaan QGIS; cadangan Pillow)
# ---------------------------------------------------------------------------------------------
def _qt():
    try:
        from qgis.PyQt.QtGui import QImage
        from qgis.PyQt.QtCore import QByteArray, QBuffer, QIODevice
        return QImage, QByteArray, QBuffer, QIODevice
    except Exception:
        return None


def _qfmt(QImage, name):
    return getattr(QImage, name, None) or getattr(QImage.Format, name)


def decode_image(b):
    q = _qt()
    if q:
        QImage = q[0]
        img = QImage()
        if img.loadFromData(b):
            img = img.convertToFormat(_qfmt(QImage, "Format_RGB888"))
            w, h, bpl = img.width(), img.height(), img.bytesPerLine()
            ptr = img.constBits()
            try:
                ptr.setsize(h * bpl)
                buf = bytes(ptr)
            except AttributeError:      # PySide6 (aplikasi Simpul): memoryview langsung
                buf = bytes(ptr.asstring(h * bpl)) if hasattr(ptr, "asstring") else bytes(ptr)[:h * bpl]
            return np.frombuffer(buf, np.uint8).reshape(h, bpl)[:, :w * 3].reshape(h, w, 3).copy()
    try:
        from PIL import Image
        import io
        return np.asarray(Image.open(io.BytesIO(b)).convert("RGB")).copy()
    except Exception:
        return None


def encode_jpeg(a, quality=85):
    a = np.ascontiguousarray(a, dtype=np.uint8)
    h, w = a.shape[:2]
    q = _qt()
    if q:
        QImage, QByteArray, QBuffer, QIODevice = q
        img = QImage(a.tobytes(), w, h, 3 * w, _qfmt(QImage, "Format_RGB888")).copy()
        ba = QByteArray()
        bf = QBuffer(ba)
        wo = getattr(QIODevice, "WriteOnly", None) or QIODevice.OpenModeFlag.WriteOnly
        bf.open(wo)
        img.save(bf, "JPEG", quality)
        bf.close()
        return bytes(ba)
    from PIL import Image
    import io
    out = io.BytesIO()
    Image.fromarray(a).save(out, "JPEG", quality=quality)
    return out.getvalue()


def shrink(a, max_side):
    """Perkecil dengan rata-rata blok (tajam untuk teks) hingga sisi terpanjang <= max_side."""
    h, w = a.shape[:2]
    f = int(np.ceil(max(h, w) / float(max_side)))
    if f <= 1:
        return a
    hh, ww = (h // f) * f, (w // f) * f
    # 3.15.2: jumlah bilangan bulat per sumbu lalu bagi (hasil sama persis dengan rata-rata float yang dipotong ke
    # uint8, tetapi beberapa kali lebih cepat: dulu langkah ini +-1 detik per BAKP hasil scan)
    acc = np.zeros((hh // f, ww // f, 3), dtype=np.uint32)
    for i in range(f):
        for j in range(f):
            acc += a[i:hh:f, j:ww:f]
    return (acc // (f * f)).astype(np.uint8)


def fit(a, max_side):
    """Perkecil ke <= max_side dengan faktor pecahan (nearest pada grid rata-rata 2x)."""
    h, w = a.shape[:2]
    s = max(h, w) / float(max_side)
    if s <= 1:
        return a
    if s >= 2:
        a = shrink(a, int(max(h, w) / (s / 2.0)))     # turunkan dulu kira-kira 2x target
        h, w = a.shape[:2]
        s = max(h, w) / float(max_side)
    ys = (np.arange(int(h / s)) * s).astype(int)
    xs = (np.arange(int(w / s)) * s).astype(int)
    return a[ys][:, xs]


# ---------------------------------------------------------------------------------------------
# Muat dokumen BAKP -> halaman + tempelan
# ---------------------------------------------------------------------------------------------
def load_bakp(path):
    """Kembalikan dict: pages[{arr, w, h}], overlays[{arr, page, hash, smask, w, h}], meta, notes."""
    res = {"path": path, "pages": [], "overlays": [], "meta": {}, "notes": [], "n_pages": 0}
    data = open(path, "rb").read()
    res["sha"] = hashlib.sha256(data).hexdigest()
    if not path.lower().endswith(".pdf"):
        a = decode_image(data)
        if a is None:
            res["notes"].append("gambar tidak bisa dibaca")
        else:
            res["pages"].append({"arr": a, "w": a.shape[1], "h": a.shape[0]})
        res["n_pages"] = len(res["pages"])
        return res
    doc = PdfDoc(data)
    res["meta"] = doc.info()
    try:
        res["title_subject"] = doc.title_subject()
    except Exception as e:
        res["title_subject"] = []
        _log.note(e)
    pages = doc.pages()
    res["n_pages"] = len(pages)
    for pi, (pd, rs) in enumerate(pages[:MAX_PAGES], 1):
        imgs = doc.images_on(rs)
        if not imgs:
            res["notes"].append("halaman %d tanpa gambar scan (PDF digital/teks) - cek visual" % pi)
            continue
        big = max(imgs, key=lambda t: _int(t[1], b"Width") * _int(t[1], b"Height"))
        a = pdf_image_array(doc, big[1], big[2])
        if a is None:
            res["notes"].append("halaman %d: format gambar %s belum didukung - cek visual" % (pi, "/".join(_filters(big[1])) or "?"))
        else:
            res["pages"].append({"arr": a, "w": a.shape[1], "h": a.shape[0], "no": pi})
        for num, d, s in imgs:
            if num == big[0]:
                continue
            w, h = _int(d, b"Width"), _int(d, b"Height")
            if re.search(rb"/ImageMask\s+true", d) or not s or w * h == 0:
                continue
            if re.search(rb"/Subtype\s*/Image", d) and any(num == int(x) for x in re.findall(rb"/SMask\s+" + _REF, b"".join(dd for _, dd, _ in imgs))):
                continue                     # objek ini adalah mask milik gambar lain
            aspect = w / float(h)
            if aspect > 5 or aspect < 0.2 or min(w, h) < 80:
                res["wm"] = res.get("wm", 0) + 1
                continue
            arr = pdf_image_array(doc, d, s)
            sm = re.search(rb"/SMask\s+" + _REF, d)
            if sm is not None and arr is not None:          # tempel di atas latar putih seperti tampil di PDF
                md, ms = doc.get(int(sm.group(1)))
                m = pdf_image_array(doc, md, ms)
                if m is not None and m.shape[:2] == arr.shape[:2]:
                    al = m[..., :1].astype(np.float32) / 255.0
                    arr = (arr * al + 255.0 * (1 - al)).astype(np.uint8)
            res["overlays"].append({"page": pi, "w": w, "h": h, "hash": hashlib.sha256(s).hexdigest(),
                                    "smask": sm is not None, "arr": arr})
    if res.get("wm"):
        res["notes"].append("%d watermark/label kecil (mis. 'Dipindai dengan CamScanner') diabaikan" % res["wm"])
    if res["n_pages"] > MAX_PAGES:
        res["notes"].append("hanya %d halaman pertama yang dibaca dari %d" % (MAX_PAGES, res["n_pages"]))
    return res


# ---------------------------------------------------------------------------------------------
# Analisis offline (tanpa internet)
# ---------------------------------------------------------------------------------------------
def ink_stats(a):
    s = shrink(a, 900).astype(np.int16)
    r, g, b = s[..., 0], s[..., 1], s[..., 2]
    mx, mn = s.max(axis=2), s.min(axis=2)
    sat = mx - mn
    colored = (sat > 45) & (mx < 245)
    stamp = colored & (b > r - 10) & (b > g + 20)            # biru/ungu: tinta stempel & pulpen
    red = colored & (r > g + 50) & (r > b + 30)
    hh, ww = sat.shape
    ys, xs = np.nonzero(stamp)
    box = None
    if ys.size > 50:
        y0, y1 = np.percentile(ys, [5, 95])
        x0, x1 = np.percentile(xs, [5, 95])
        box = (x0 / ww, y0 / hh, x1 / ww, y1 / hh)
    return {"gray": float((sat > 25).mean()) < 0.003, "blue_frac": float(stamp.mean()),
            "red_frac": float(red.mean()), "box": box}


def page_sets(pages, max_diff=SET_HASH_MAX):
    """[(hal_awal, hal_akhir)] set BAKP di dalam satu PDF. Halaman yang mirip halaman 1 (templat 'BERITA ACARA
    KESEPAKATAN PERIJINAN') membuka set baru. Diuji pada BAKP gabungan 16 halaman (4 set): beda hash halaman awal set
    11-38 bit, halaman lain >= 87 bit."""
    pg = [p for p in pages if p.get("arr") is not None]
    if len(pg) < 2:
        return [(1, max(1, len(pages)))] if pages else []
    hs = [(p.get("no", i + 1), ahash(shrink(p["arr"], 400))) for i, p in enumerate(pg)]
    h1 = hs[0][1]
    starts = [hs[0][0]] + [no for no, h in hs[1:] if int((h != h1).sum()) <= max_diff]
    last = hs[-1][0]
    return [(a, (starts[i + 1] - 1) if i + 1 < len(starts) else last) for i, a in enumerate(starts)]


def ahash(a, n=16):
    """Hash rata-rata 16x16 (256 bit) untuk mengenali gambar yang sama walau dikompres ulang."""
    g = a.astype(np.float32).mean(axis=2)
    h, w = g.shape
    ys = (np.arange(n + 1) * h / n).astype(int)
    xs = (np.arange(n + 1) * w / n).astype(int)
    m = np.array([[g[ys[i]:ys[i + 1], xs[j]:xs[j + 1]].mean() for j in range(n)] for i in range(n)])
    return m > m.mean()


def offline_check(doc):
    """Temuan dari struktur file & tinta. Hasil: dict ringkas + daftar (kode, ok, teks)."""
    items, info = [], {}
    pages = doc["pages"]
    info["n_pages"] = doc["n_pages"]
    # 3.9.5: semua halaman berupa gambar (scan/foto) -> isian tulisan tangan tidak terbaca otomatis
    info["scan"] = bool(pages) and len(pages) >= (doc["n_pages"] or 0) > 0
    info["title_subject"] = doc.get("title_subject") or []
    groups = []                      # kelompok gambar tempelan yang identik secara visual
    # Lencana aplikasi pemindai (mis. 'Dipindai dengan CamScanner', 240x90 px) ikut tertanam sebagai gambar kecil di
    # SETIAP halaman. Itu bukan stempel/tanda tangan: kecil (< 2% luas halaman) dan abu-abu, atau muncul di >= 80%
    # halaman pada ukuran yang sama. Disaring dulu agar tidak dilaporkan sebagai "stempel ditempel digital".
    area = {p["no"]: float(p["w"] * p["h"]) for p in pages if p.get("w") and p.get("h")}
    n_pg = max(1, doc.get("n_pages") or len(pages))
    by_hash = {}
    for ov in doc["overlays"]:
        by_hash.setdefault(ov["hash"], set()).add(ov["page"])
    keep, badge = [], 0
    for ov in doc["overlays"]:
        pa = area.get(ov["page"]) or 0.0
        small = pa > 0 and (ov["w"] * ov["h"]) / pa < 0.02
        gray = ov.get("arr") is not None and ink_stats(ov["arr"])["gray"]
        everywhere = len(by_hash.get(ov["hash"], ())) >= max(2, int(round(0.8 * n_pg)))
        if small and (gray or everywhere):
            badge += 1
            continue
        keep.append(ov)
    if badge:
        doc.setdefault("notes", []).append("%d lencana/watermark aplikasi pemindai (gambar kecil abu-abu atau sama di "
                                           "hampir semua halaman) diabaikan - bukan stempel/tanda tangan" % badge)
    doc["overlays"] = keep
    for ov in doc["overlays"]:
        ov["ahash"] = ahash(ov["arr"]) if ov.get("arr") is not None else None
        for g in groups:
            if ov["hash"] == g[0]["hash"] or (ov["ahash"] is not None and g[0]["ahash"] is not None
                                              and int((ov["ahash"] != g[0]["ahash"]).sum()) <= 24):
                g.append(ov)
                break
        else:
            groups.append([ov])
    dup = [g for g in groups if len(g) >= 2]
    tempel = [ov for ov in doc["overlays"] if ov["smask"] or any(ov in g for g in dup)]
    info["overlay_pages"] = sorted({ov["page"] for ov in tempel})
    # BAKP gabungan: satu PDF berisi beberapa set BAKP (satu per RT/lingkungan). Awal set = halaman yang templatnya
    # sama dengan halaman 1 (hash visual halaman penuh). Temuan per halaman lalu bisa dikaitkan ke set-nya.
    sets = page_sets(pages)
    info["sets"] = sets

    def set_of(pg):
        for k_, (a_, b_) in enumerate(sets, 1):
            if a_ <= pg <= b_:
                return k_
        return None
    ov_color = ""
    for ov in tempel:
        if ov.get("arr") is not None:
            st = ink_stats(ov["arr"])
            if not st["gray"] and st["blue_frac"] > 0.01:
                ov_color = "biru/ungu"
                break
    info["overlay_color"] = ov_color
    if dup:
        n = max(len(g) for g in dup)
        hal = sorted({ov["page"] for g in dup for ov in g})
        st_ = sorted({set_of(h_) for h_ in hal if set_of(h_)})
        set_txt = ""
        if len(sets) > 1 and st_:
            set_txt = " (set %s dari %d: halaman %s; set lain hasil scan biasa - pastikan set mana milik cluster ini)" % (
                ", ".join(map(str, st_)), len(sets), "; ".join("%d-%d" % sets[k_ - 1] for k_ in st_))
        items.append(("BAKP_STEMPEL_TTD_TEMPELAN_DIGITAL", False,
                      "gambar stempel/tanda tangan%s yang sama ditempel digital %d kali (halaman %s)%s - minta BAKP "
                      "dengan tanda tangan & stempel basah (hasil scan asli)" % (
                          (" " + ov_color) if ov_color else "", n, ", ".join(map(str, hal)), set_txt)))
    elif tempel:
        items.append(("BAKP_ADA_GAMBAR_TEMPELAN", False,
                      "ada gambar tempelan transparan di halaman %s (kemungkinan stempel/ttd digital) - cek keaslian"
                      % ", ".join(map(str, info["overlay_pages"]))))
    stats = []
    for p in pages:
        st = ink_stats(p["arr"])
        st["no"] = p.get("no", 1)
        stats.append(st)
    info["ink"] = stats
    if stats and all(s["gray"] for s in stats) and ov_color:
        info["bw"] = True
        items.append(("INFO_BAKP_HALAMAN_HITAM_PUTIH_STEMPEL_BERWARNA", None,
                      "halaman hasil scan hitam-putih tetapi stempel berwarna %s -> stempel ditambahkan setelah scan" % ov_color))
    elif stats and all(s["gray"] for s in stats):
        info["bw"] = True
        items.append(("BAKP_SCAN_HITAM_PUTIH", None,
                      "scan hitam-putih: keaslian stempel dicek visual (lihat daftar periksa)"))
    else:
        info["bw"] = False
        stamp_pages = [s["no"] for s in stats if s["blue_frac"] > 0.0015]
        info["stamp_pages"] = stamp_pages
    meta = doc.get("meta", {})
    prod = " ".join(meta.values())
    if re.search(r"photoshop|canva|illustrator|gimp|paint", prod, re.IGNORECASE):
        items.append(("BAKP_DIEDIT_APLIKASI_GRAFIS", False, "metadata PDF menunjukkan aplikasi edit gambar: %s" % prod[:80]))
    return info, items



# ---------------------------------------------------------------------------------------------
# Checklist: what the reviewer must verify on the BAKP, with the expected values
# ---------------------------------------------------------------------------------------------
def checklist(exp):
    """Butir pemeriksaan BAKP + nilai seharusnya (dari HPDB/KMZ/FINDIM)."""
    lok = " / ".join(v for v in (exp.get("kelurahan"), exp.get("kecamatan"), exp.get("kota")) if v) or "-"
    fd = exp.get("findim")
    if fd:
        # 3.15.8: acuan wilayah BAKP = FINDIM (masukan pengguna 23 Nov 2026), bukan isian HPDB
        lok = "Kel. %s, Kec. %s, %s (FINDIM)" % fd + ("; HPDB: %s" % lok if lok != "-" else "")
    hp = str(exp.get("hp_hpdb") or "-")
    if exp.get("hp_kmz") and exp.get("hp_kmz") != exp.get("hp_hpdb"):
        hp += " (KMZ %s)" % exp["hp_kmz"]
    return [
        ("Cluster ID", exp.get("cluster_id") or "-", "tabel atas dan bagian bawah halaman 1 harus sama"),
        ("Homepass", hp, "tidak boleh kurang dari HP yang didesain"),
    ] + ([("Homepass per RT/RW/lingkungan", exp["hp_groups"],
           "tiap set BAKP / baris lampiran >= jumlah HP HPDB di RT/lingkungan itu")] if exp.get("hp_groups") else []) + [
        ("Kelurahan & Kecamatan (WAJIB sama FINDIM)", lok,
         "kelurahan atau kecamatan di BAKP beda dari FINDIM = REJECT (ejaan beda juga)"),
        ("RT/RW / nama cluster", exp.get("cluster_name") or "-", "nomor RT/RW sama dengan nama cluster"),
        ("Pilihan persetujuan", "menyetujui", "kata 'tidak menyetujui' harus dicoret"),
        ("Tanda tangan & stempel Ketua RT/RW", "ada, basah (bukan tempelan)", "nama & cap jelas"),
        ("Tanggal BAKP", "terisi, tidak di masa depan", "hari, tanggal, bulan, tahun"),
        ("Mitra / vendor", exp.get("vendor") or "-", "nama PT pelaksana"),
        ("Lembar verifikasi warga (bila ada)", "permit approved", "catat bila ada kompensasi; kotak 'Kompensasi' "
                                                                   "dicentang bila catatan menyebut nominal"),
        ("BAKP tingkat kelurahan (ttd Lurah)", "kolom Cluster ID/Homepass terisi, atau ada lampiran daftar Cluster ID + HP",
         "tanpa ID & jumlah HP, BAKP tidak bisa dikaitkan ke cluster (review Minahasa 2026)"),
    ]


def evaluate(off, exp):
    """Temuan offline + cek nama file. Kembalikan items[(kode, ok, teks)]."""
    items = list(off[1])
    want_id = exp.get("cluster_id", "")
    fname = exp.get("bakp_file", "")
    fid = ids_in_name(fname)
    if want_id and not fid:
        items.append(("INFO_BAKP_NAMA_FILE_TANPA_ID", None,
                      "nama file BAKP tidak memuat Cluster ID (disarankan BAKP_<ID>_<nama>.pdf)"))
    elif want_id and want_id not in fid:
        items.append(("BAKP_NAMA_FILE_ID_BEDA", False,
                      "nama file BAKP memuat ID %s, sedangkan HPDB/KMZ %s" % (", ".join(fid), want_id)))
    # ID cluster di judul/subjek PDF (aplikasi scan memakai nama dokumen yang diketik surveyor): ID lain = kemungkinan BAKP
    # cluster lain (Pematangsiantar 2026: BAKP 2184641132 berjudul 'Cls 2184634529 Cls Name Lingkungan3 Bahkapul')
    mid = sorted({m_ for t_ in (off[0].get("title_subject") or []) for m_ in re.findall(r"(?<!\d)(\d{9,12})(?!\d)", t_)})
    if want_id and mid and want_id not in mid:
        items.append(("WARN_BAKP_ID_METADATA_BEDA", False,
                      "judul/subjek PDF BAKP memuat ID %s, sedangkan HPDB/KMZ %s: kemungkinan BAKP cluster lain - cocokkan "
                      "Cluster ID di isian BAKP" % (", ".join(mid), want_id)))
    sets = off[0].get("sets") or []
    if len(sets) > 1:
        items.append(("INFO_BAKP_GABUNGAN", None,
                      "BAKP gabungan: %d set dalam satu file (halaman %s). Cocokkan set untuk RT/lingkungan cluster ini; "
                      "jumlah homepass tiap set harus >= HP HPDB di RT/lingkungan itu" % (
                          len(sets), "; ".join("%d-%d" % ab for ab in sets))))
    if exp.get("shared_with"):
        items.append(("INFO_BAKP_DIPAKAI_CLUSTER_LAIN", None,
                      "file BAKP yang sama dipakai juga oleh cluster %s - pastikan setiap cluster tercantum (ID & HP) di "
                      "BAKP / lampiran daftar cluster" % ", ".join(exp["shared_with"][:4])))
    if off[0].get("scan"):
        # review Jambi/Tegal/Minahasa/Cianjur (November 2026): kompensasi (Rp 3,5-35 juta), kotak verifikasi kosong, Cluster
        # ID/homepass kosong di BAKP kelurahan, dan stempel RW lain hanya terlihat di gambar - tidak bisa dibaca otomatis
        items.append(("INFO_BAKP_HASIL_SCAN", None,
                      "BAKP hasil scan (%d halaman gambar): tulisan tangan TIDAK dibaca otomatis - baca manual Cluster ID & "
                      "homepass, RT/RW di stempel, nominal kompensasi di catatan, centang 'Permit Approved'/'Kompensasi', "
                      "dan tanda tangan vendor/operator/RT" % off[0].get("n_pages", 0)))
    n = off[0].get("n_pages", 0)
    if n and n < 2:
        items.append(("INFO_BAKP_HALAMAN_SEDIKIT", None, "BAKP hanya %d halaman; format standar 2-4 halaman" % n))
    return items


def pages_b64(doc, max_side=1300, q=78):
    return [(p.get("no", i + 1), base64.b64encode(encode_jpeg(fit(p["arr"], max_side), q)).decode("ascii"))
            for i, p in enumerate(doc["pages"])]


# ---------------------------------------------------------------------------------------------
# One entry point for the main tool
# ---------------------------------------------------------------------------------------------
def check_cluster(folder, exp, feedback=None, manual=None):
    """Kembalikan dict: ok, summary, lines[], items[], checklist[], pages[(no, b64)], file, status.
    status (spesifikasi O.1): BAKP_MAPPED (dipilih manual), BAKP_FOUND (nama memuat BAKP), BAKP_UNRECOGNIZED
    (kandidat dari isi/ID cluster - perlu konfirmasi), BAKP_NOT_SUPPLIED (tidak ada sumber -> belum bisa diputuskan)."""
    res = {"ok": None, "summary": "", "lines": ["", "BAKP (BERITA ACARA KESEPAKATAN PERIJINAN) - WAJIB DICEK MANUAL"],
           "items": [], "checklist": checklist(exp), "pages": [], "file": "", "status": ""}
    L = res["lines"]
    if manual and os.path.isfile(manual):
        files, res["status"] = [manual], "BAKP_MAPPED"
        L.append("  Sumber    : dipilih manual (BAKP_MAPPED)")
    else:
        files = find_bakp(folder)
        res["status"] = "BAKP_FOUND" if files else ""
    if not files:
        cands = find_candidates(folder, exp.get("cluster_id", ""))
        if cands:
            sc, path0, why = cands[0]
            files, res["status"] = [path0], "BAKP_UNRECOGNIZED"
            L.append("  Kandidat  : %s (nama tanpa kata BAKP; dikenali dari %s) -> BAKP_UNRECOGNIZED, konfirmasi atau "
                     "pilih manual di isian 'file BAKP'" % (os.path.basename(path0), why))
            if len(cands) > 1 and cands[1][0] >= sc:       # 3.15.8: dua calon sama kuat -> peringatan, bukan tebakan diam
                L.append("  PERHATIAN : ada %d calon BAKP sama kuat (%s) - yang dibaca: %s; pilih manual bila salah"
                         % (sum(1 for c_ in cands if c_[0] >= sc), ", ".join(os.path.basename(c_[1]) for c_ in cands[:3]),
                            os.path.basename(path0)))
            res["items"].append(("UNV_BAKP_KANDIDAT_PERLU_KONFIRMASI", None,
                                 "BAKP dikenali dari isi/nama (%s): %s - konfirmasi, atau pilih file di isian opsional BAKP"
                                 % (why, os.path.basename(path0))))
            for _s, pth, w in cands[1:3]:
                L.append("  Kandidat lain: %s (%s)" % (os.path.basename(pth), w))
    if not files:
        # 3.15.8: BAKP strand/1 PIC sering diletakkan sekali di folder induk -> dipakai bersama (bukan 'tidak ada')
        par = os.path.dirname(os.path.abspath(folder))
        try:
            cid = str(exp.get("cluster_id") or "")
            up = [os.path.join(par, f) for f in sorted(os.listdir(par)) if f.lower().endswith(IMG_EXT)
                  and not f.startswith("~$") and (BAKP_RX.search(f) or _typo_bakp(f))
                  # BAKP ber-ID cluster LAIN di folder induk bukan milik cluster ini
                  and (not ids_in_name(f) or (cid and cid in ids_in_name(f)))]
        except OSError:
            up = []
        if up:
            files, res["status"] = up, "BAKP_FOUND"
            L.append("  Sumber    : BAKP di folder induk (dipakai bersama cluster satu strand/1 PIC): %s"
                     % ", ".join(os.path.basename(x) for x in up[:3]))
        else:
            # BAKP tingkat kelurahan/desa yang disimpan di folder cluster SAUDARA (uji Minahasa: 'Bakp Kelurahan Tuutu.pdf'
            # hanya di folder Lingkungan 02, berlaku juga untuk Lingkungan 03). Dipakai bila nama wilayah di nama BAKP
            # ada di nama folder cluster ini dan BAKP itu tidak ber-ID cluster lain.
            sib = _sibling_area_bakp(folder, cid)
            if sib:
                files, res["status"] = [sib[0]], "BAKP_FOUND"
                L.append("  Sumber    : BAKP wilayah '%s' di folder cluster saudara %s (dipakai bersama) - pastikan "
                         "lampirannya memuat cluster ini" % (os.path.basename(sib[0]), sib[1]))
                res["items"].append(("UNV_BAKP_DARI_CLUSTER_SAUDARA", None,
                                     "BAKP wilayah %s diambil dari folder cluster saudara %s: pastikan BAKP itu memuat "
                                     "lingkungan/RT cluster ini dan jumlah HP-nya" % (os.path.basename(sib[0]), sib[1])))
    if not files:
        res.update(ok=None, status="BAKP_NOT_SUPPLIED",
                   summary="BAKP_NOT_SUPPLIED: tidak ada file BAKP/kandidat di folder cluster - minta ke vendor; kepatuhan "
                           "belum bisa diputuskan")
        L.append("  ! Tidak ada file BAKP (nama memuat BAKP, atau dokumen ber-ID cluster) di folder cluster. Minta BAKP ke "
                 "vendor sebelum desain, atau pilih file di isian opsional BAKP.")
        res["items"].append(("UNV_BAKP_NOT_SUPPLIED", None, "BAKP_NOT_SUPPLIED: file BAKP tidak ada di folder cluster"))
        return res
    path = max(files, key=os.path.getmtime)
    res["file"] = path
    L.append("  File BAKP : %s%s" % (os.path.basename(path), " (+%d file lain)" % (len(files) - 1) if len(files) > 1 else ""))
    exp = dict(exp, bakp_file=os.path.basename(path))
    if not exp.get("vendor"):
        vm = re.search(r"PT[.\s_]+([A-Za-z]+)", os.path.basename(path))
        if vm:
            exp["vendor"] = vm.group(1)
            res["checklist"] = checklist(exp)
    try:
        doc = load_bakp(path)
        off = offline_check(doc)
    except Exception as e:
        doc, off = None, ({"n_pages": 0}, [])
        L.append("  ! BAKP tidak bisa dibuka otomatis (%s) - buka manual" % e)
    if doc:
        L.append("  Halaman   : %d%s" % (doc["n_pages"], ("; " + "; ".join(doc["notes"][:2])) if doc["notes"] else ""))
        try:
            res["pages"] = pages_b64(doc)
        except Exception:
            res["pages"] = []
    items = evaluate(off, exp)
    for k, o, t in items:
        L.append("  %s %s" % ({True: "[OK] ", False: "[CEK]", None: "[i]  "}[o], t))
    L.append("  JANGAN LUPA cocokkan isian BAKP dengan nilai berikut (centang di laporan HTML):")
    for a, b, c in res["checklist"]:
        L.append("    [ ] %-34s : %s  (%s)" % (a, b, c))
    n_cek = sum(1 for _, o, _ in items if o is False)
    res["ok"] = False if n_cek else None
    res["summary"] = ("%d temuan otomatis; " % n_cek if n_cek else "") + "WAJIB cek manual isian BAKP (daftar periksa di laporan HTML)"
    if res["status"] == "BAKP_UNRECOGNIZED":
        res["summary"] = "kandidat BAKP %s (perlu konfirmasi); " % os.path.basename(path) + res["summary"]
    if any(k == "UNV_BAKP_DARI_CLUSTER_SAUDARA" for k, _o, _t in res["items"]):
        res["summary"] = "BAKP wilayah dari folder cluster saudara (pastikan memuat cluster ini); " + res["summary"]
    # 3.15.8: catatan yang dibuat saat mencari berkas (kandidat dari isi, BAKP dari cluster saudara) dulu tertimpa di sini
    res["items"] = list(res["items"]) + items
    return res
