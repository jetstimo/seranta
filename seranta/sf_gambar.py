# -*- coding: utf-8 -*-
"""3.15.50 (arahan pengguna 14 Des 2026): screenshot halaman task Salesforce -> isian task, tanpa login.

Pembaca teks (OCR) = Tesseract 5 dengan data 'eng' tessdata_fast, PSM 11 (teks tersebar), sama di ketiga platform:
- QGIS dan Simpul: Tesseract yang dibawa Simpul (komponen 'ocr'), dijalankan sebagai PROSES TERPISAH (tidak memuat DLL
  ke QGIS). Plugin QGIS tanpa Simpul terpasang: screenshot tidak bisa dibaca -> laporan menyebutnya (tidak diam-diam).
- Seranta Web: Tesseract WebAssembly (tesseract.js-core) di pekerja browser, dipanggil lewat BACKEND.
Sebelum dibaca, gambar disiapkan SAMA di semua platform (siapkan_gambar): latar transparan jadi putih, lalu diperbesar 2x
dengan menggandakan piksel (tanpa interpolasi, jadi pikselnya identik di mana pun) bila sisi terpanjang <= 2600 px;
screenshot layar laptop 1280-1600 px terbaca utuh (tanpa ini isian kecil bisa terlewat).
Hasil OCR (teks + kotak tiap kata, format TSV Tesseract) disimpan per isi berkas (SHA-256), jadi tiap screenshot hanya
dibaca sekali. Isian diambil dari POSISI kata: label (mis. 'Cluster Name') lalu nilai di kanannya pada baris yang sama,
berhenti di label berikutnya atau jeda lebar (ikon pensil, kolom kanan). Tata letak hasil OCR (blok/baris) tidak dipakai
karena bisa berbeda antar-mesin; keputusan juga tidak memakai angka keyakinan OCR karena alasan yang sama.

Screenshot hanya dipakai bila memuat 'Cluster ID Temporary' (atau 'Task Temporary Cluster') dan minimal dua isian lain;
gambar lain (foto evidence, screenshot lain) diabaikan. Foto kamera (EXIF Make), foto WhatsApp/kamera menurut nama, dan
gambar terlalu kecil/besar tidak dibaca sama sekali."""
import hashlib
import json
import os
import re
import statistics
import subprocess  # nosec B404
import sys
import tempfile

try:
    from . import _log
except ImportError:          # dipakai sebagai modul lepas (uji)
    _log = None

EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
VERSI = "tess5-eng-fast-psm11-px2-v1"        # kunci cache hasil OCR (desktop dan Seranta Web memakai kunci yang sama)
SUB = "ocr_salesforce"
MIN_B, MAKS_B = 12 * 1024, 25 * 1024 * 1024
MAKS_OCR = 40                           # paling banyak screenshot BARU yang dibaca dalam satu pemeriksaan
BACKEND = None                          # fungsi([path]) -> {path: tsv}; None = desktop (Tesseract Simpul)
_MEMO = {}
TIDAK_TERBACA = {}                      # path -> alasan (OCR tidak tersedia / gagal)

_NAMA_FOTO = re.compile(r"^(IMG[-_]\d{8}[-_]WA\d+|IMG[-_]?\d{8}|DSC|DSCN|PXL_|P\d{7}|WhatsApp Image|VID)", re.IGNORECASE)
_NAMA_SF = re.compile(r"(^SF[_ -]|salesforce|screenshot|screen shot|cuplikan|tangkapan|capture|snip|image\d*\.)",
                      re.IGNORECASE)


def _note(e):
    if _log is not None:
        _log.note(e)


# ----------------------------------------------------------------------------- kepala berkas (tanpa decode piksel)
def _exif_make(seg):
    """True bila blok EXIF memuat tag Make (0x010F) di IFD0 = foto kamera/HP."""
    try:
        if not seg.startswith(b"Exif\x00\x00"):
            return False
        t = seg[6:]
        le = t[:2] == b"II"
        o = "<" if le else ">"
        import struct
        ifd = struct.unpack(o + "I", t[4:8])[0]
        n = struct.unpack(o + "H", t[ifd:ifd + 2])[0]
        for i in range(min(n, 200)):
            e = ifd + 2 + 12 * i
            if struct.unpack(o + "H", t[e:e + 2])[0] == 0x010F:
                return True
    except Exception as e:      # noqa: BLE001 - EXIF rusak = bukan penanda kamera
        _note(e)
    return False


def info(path):
    """-> (lebar, tinggi, foto_kamera) dari kepala berkas; (0, 0, False) bila tidak dikenali."""
    import struct
    try:
        with open(path, "rb") as fh:
            h = fh.read(65536)
    except OSError:
        return 0, 0, False
    try:
        if h[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", h[16:24]) + (False,)
        if h[:2] == b"BM":
            w, ht = struct.unpack("<ii", h[18:26])
            return abs(w), abs(ht), False
        if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
            k = h[12:16]
            if k == b"VP8X":
                return (int.from_bytes(h[24:27], "little") + 1, int.from_bytes(h[27:30], "little") + 1,
                        b"EXIF" in h[:4096] and b"Make" in h[:65536])
            if k == b"VP8 ":
                return struct.unpack("<H", h[26:28])[0] & 0x3FFF, struct.unpack("<H", h[28:30])[0] & 0x3FFF, False
            if k == b"VP8L":
                b = int.from_bytes(h[21:25], "little")
                return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1, False
            return 0, 0, False
        if h[:2] == b"\xff\xd8":
            i, kamera, wh = 2, False, (0, 0)
            with open(path, "rb") as fh:
                d = fh.read(min(os.path.getsize(path), 4 * 1024 * 1024))
            while i + 4 <= len(d):
                if d[i] != 0xFF:
                    i += 1
                    continue
                m = d[i + 1]
                if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                    i += 2
                    continue
                ln = struct.unpack(">H", d[i + 2:i + 4])[0]
                if m == 0xE1:
                    kamera = kamera or _exif_make(d[i + 4:i + 2 + ln])
                elif 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                    ht, w = struct.unpack(">HH", d[i + 5:i + 9])
                    wh = (w, ht)
                    break
                elif m == 0xDA:
                    break
                i += 2 + ln
            return wh[0], wh[1], kamera
    except Exception as e:      # noqa: BLE001 - kepala rusak = bukan kandidat
        _note(e)
    return 0, 0, False


def kandidat(path):
    """Gambar ini layak dibaca sebagai screenshot Salesforce? (tanpa OCR, cepat)."""
    nm = os.path.basename(path)
    if not nm.lower().endswith(EXT) or nm.startswith(("~$", ".")):
        return False
    try:
        sz = os.path.getsize(path)
    except OSError:
        return False
    if not (MIN_B <= sz <= MAKS_B):
        return False
    if _NAMA_FOTO.match(nm) and not _NAMA_SF.search(nm):
        return False
    w, h, kamera = info(path)
    if kamera or w < 480 or h < 240 or w > 9000 or h > 9000:
        return False
    return True


def bernama_sf(path):
    """Nama berkas menunjukkan screenshot/halaman Salesforce (dipakai untuk peringatan bila OCR tidak tersedia)."""
    return bool(_NAMA_SF.search(os.path.basename(path))) or \
        os.path.basename(os.path.dirname(path)).upper() == "SALESFORCE"


# ----------------------------------------------------------------------------- OCR + cache
def sha(path):
    hh = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            hh.update(b)
    return hh.hexdigest()


def _cache_file(cache_dir, s):
    return os.path.join(cache_dir, SUB, "%s_%s.tsv" % (s, VERSI)) if cache_dir else None


def simpan_cache(cache_dir, s, tsv):
    p = _cache_file(cache_dir, s)
    if not p:
        return
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
            fh.write(tsv)
        os.replace(p + ".tmp", p)
    except OSError as e:
        _note(e)


def baca_cache(cache_dir, s):
    if s in _MEMO:
        return _MEMO[s]
    p = _cache_file(cache_dir, s)
    if p and os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as fh:
                _MEMO[s] = fh.read()
            return _MEMO[s]
        except OSError as e:
            _note(e)
    return None


def cari_ocr():
    """-> (python.exe, folder ocr) Tesseract bawaan Simpul, atau (None, alasan)."""
    py_, d_ = os.environ.get("SERANTA_OCR_PY"), os.environ.get("SERANTA_OCR_DIR")
    cands = []
    if py_ and d_:
        cands.append((py_, d_))
    la = os.environ.get("LOCALAPPDATA")
    if la:
        akar = os.path.join(la, "Programs", "Simpul")
        try:
            with open(os.path.join(akar, "aktif.json"), encoding="utf-8") as fh:
                v = (json.load(fh).get("komponen", {}).get("ocr") or {}).get("versi")
            if v:
                cands.append((os.path.join(akar, "runtime", "python", "python.exe"),
                              os.path.join(akar, "komponen", "ocr", v, "ocr")))
        except (OSError, ValueError) as e:
            _note(e)
    dev = os.path.join(os.path.expanduser("~"), "Documents", "Seranta", "simpul")
    cands.append((os.path.join(dev, "runtime", "python", "python.exe"), os.path.join(dev, "ocr")))
    for py_, d_ in cands:
        if os.path.isfile(py_) and os.path.isfile(os.path.join(d_, "ocr_cli.py")) and \
                os.path.isfile(os.path.join(d_, "tessdata", "eng.traineddata")):
            return py_, d_
    return None, "pembaca screenshot (OCR) belum terpasang - pasang/perbarui Simpul"


def _ocr_desktop(paths, siapkan=False):
    py_, d_ = cari_ocr()
    if not py_:
        return {p: {"galat": d_} for p in paths}
    tmp = tempfile.mkdtemp(prefix="seranta_ocr_")
    try:
        req, out = os.path.join(tmp, "minta.json"), os.path.join(tmp, "hasil.json")
        with open(req, "w", encoding="utf-8") as fh:
            json.dump({"berkas": list(paths), "siapkan": bool(siapkan), "skala_maks": SKALA_MAKS}, fh)
        fl = 0
        if sys.platform == "win32":
            fl = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "QGIS_PREFIX", "GDAL",
                                                                                  "PROJ", "QT_"))}
        # OCR bawaan Simpul: python sendiri (-I), skrip tetap, daftar argumen tanpa shell
        r = subprocess.run([py_, "-I", "-B", os.path.join(d_, "ocr_cli.py"), req, out],  # nosec B603
                           capture_output=True, timeout=60 + 20 * len(paths), creationflags=fl, env=env, cwd=tmp)
        if r.returncode or not os.path.isfile(out):
            msg = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or ["kode %d" % r.returncode]
            return {p: {"galat": "OCR gagal: %s" % msg[0][:160]} for p in paths}
        with open(out, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {p: {"galat": "OCR gagal: %s" % str(e)[:160]} for p in paths}
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


SKALA_MAKS = 2600                       # sisi terpanjang <= ini -> diperbesar 2x


def siapkan_gambar(src, dst):
    """Gambar untuk OCR (PNG di dst): RGB berlatar putih, diperbesar 2x piksel-ganda bila sisi terpanjang <= SKALA_MAKS.
    Kode yang sama dipakai komponen ocr Simpul bila Pillow tidak ada di Python pemanggil. -> True bila berhasil."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return False
    im = Image.open(src)
    im.load()
    if im.mode in ("RGBA", "LA", "P", "PA"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg
    im = im.convert("RGB")
    if max(im.size) <= SKALA_MAKS:
        a = np.asarray(im)
        im = Image.fromarray(np.ascontiguousarray(a.repeat(2, axis=0).repeat(2, axis=1)))
    im.save(dst, "PNG")
    return True


def tsv_banyak(paths, cache_dir):
    """{path: tsv atau None}; yang belum ada di cache dibaca sekaligus (maks MAKS_OCR baru per panggilan)."""
    out, perlu = {}, []
    for p in paths:
        try:
            s = sha(p)
        except OSError as e:
            _note(e)
            out[p] = None
            continue
        t = baca_cache(cache_dir, s)
        if t is not None:
            out[p] = t
        else:
            perlu.append((p, s))
    if perlu:
        lewat = perlu[MAKS_OCR:]
        perlu = perlu[:MAKS_OCR]
        for p, _s in lewat:
            out[p] = None
            TIDAK_TERBACA[p] = "lebih dari %d screenshot baru dalam satu pemeriksaan" % MAKS_OCR
        tmp = tempfile.mkdtemp(prefix="seranta_ocr_in_")
        try:
            siap, peta = True, {}
            for i, (p, _s) in enumerate(perlu):
                q = os.path.join(tmp, "g%d.png" % i)
                try:
                    if not siapkan_gambar(p, q):
                        siap = False
                        break
                    peta[p] = q
                except (OSError, ValueError, MemoryError) as e:     # gambar rusak: dibiarkan, OCR yang melapor
                    _note(e)
                    peta[p] = p
            if not siap:
                peta = {p: p for p, _s in perlu}           # tanpa Pillow: disiapkan komponen ocr Simpul (kode sama)
            q2p = {q: p for p, q in peta.items()}
            if BACKEND is not None:
                r0 = BACKEND([peta[p] for p, _s in perlu]) or {}
                res = {}
                for q, p in q2p.items():
                    v = r0.get(q)
                    res[p] = {"tsv": v} if isinstance(v, str) else (v or {"galat": "belum dibaca OCR browser"})
            else:
                r0 = _ocr_desktop([peta[p] for p, _s in perlu], siapkan=not siap)
                res = {q2p[q]: v for q, v in r0.items() if q in q2p}
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
        for p, s in perlu:
            r = res.get(p) or {}
            if isinstance(r.get("tsv"), str):
                _MEMO[s] = r["tsv"]
                simpan_cache(cache_dir, s, r["tsv"])
                out[p] = r["tsv"]
            else:
                out[p] = None
                TIDAK_TERBACA[p] = r.get("galat") or "OCR gagal"
    return out


# ----------------------------------------------------------------------------- TSV -> isian task
def _kunci(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def kata(tsv):
    out = []
    for ln in tsv.splitlines():
        c = ln.rstrip("\r").split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        try:
            x, y, w, h = (int(v) for v in c[6:10])
        except ValueError:
            continue
        out.append({"t": c[11].strip(), "x0": x, "y0": y, "x1": x + w, "y1": y + h, "yc": y + h / 2.0})
    return out


def _beda1(a, b):
    """True bila a dan b berbeda tepat satu huruf (hilang, lebih, atau salah)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(1 for x, y in zip(a, b) if x != y) == 1
    s, p = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(s) and s[i] == p[i]:
        i += 1
    return s[i:] == p[i + 1:]


def _baris(ws, H):
    rs = []
    for w in sorted(ws, key=lambda w: (w["yc"], w["x0"])):
        best = None
        for r in rs:
            d = abs(r["yc"] - w["yc"])
            if d <= 0.6 * H and (best is None or d < best[0]):
                best = (d, r)
        if best:
            r = best[1]
            r["w"].append(w)
            r["yc"] = sum(v["yc"] for v in r["w"]) / len(r["w"])
        else:
            rs.append({"yc": w["yc"], "w": [w]})
    for r in rs:
        r["w"].sort(key=lambda w: w["x0"])
    return rs


def _daftar_label():
    from . import salesforce as _sf
    lab = [(k, c) for k, cs in _sf._LABEL.items() for c in cs]
    lab += [("tmp", "task temporary")]          # label terlipat dua baris ('Task Temporary' / 'Cluster')
    lab += [(None, c) for c in _sf._LAIN] + [(None, "tanggal request e")]
    best = {}
    for k, c in lab:                 # satu label satu arti; label isian menang atas label lain yang sama tulisannya
        kc = _kunci(c)
        if kc and (kc not in best or (best[kc][0] is None and k is not None)):
            best[kc] = (k, c)
    return sorted(best.values(), key=lambda kc: (-len(_kunci(kc[1])), kc[1]))


def isian(tsv):
    """TSV OCR -> dict isian (id, tmp, task, name, kota, kec, kel, lms, stage, hp, rem1, rem2) atau {}."""
    ws = kata(tsv)
    if len(ws) < 6:
        return {}
    H = statistics.median([w["y1"] - w["y0"] for w in ws]) or 10
    labels = _daftar_label()
    rs = _baris(ws, H)
    spans = []                       # (kunci, x0, x1, yc, baris)
    for r in rs:
        w = r["w"]
        i = 0
        while i < len(w):
            if i > 0 and w[i]["x0"] - w[i - 1]["x1"] < 2.5 * H:
                i += 1
                continue
            accs, acc = [], ""                       # gabungan kata dari i: [(j, teks)]
            for j in range(i, min(len(w), i + 7)):
                if j > i and w[j]["x0"] - w[j - 1]["x1"] > 1.6 * H:
                    break
                acc += _kunci(w[j]["t"])
                accs.append((j, acc))
            hit = None
            for k, lb in labels:                     # 1) tulisan label persis (label terpanjang dulu)
                kl = _kunci(lb)
                hit = next(((k, i, j) for j, a_ in accs if a_ == kl), None)
                if hit:
                    break
            if not hit:
                # 2) satu huruf label tidak/salah terbaca ('luster Name'): hanya label >= 8 huruf dan hanya bila
                # tepat satu label yang sedekat itu (mis. 'Jumlah FOT' tidak dipaksakan ke FAT atau FDT)
                dekat = {}
                for k, lb in labels:
                    kl = _kunci(lb)
                    if len(kl) >= 8:
                        j_ = next((j for j, a_ in accs if _beda1(a_, kl)), None)
                        if j_ is not None:
                            dekat.setdefault(kl, (k, i, j_))
                if len(dekat) == 1:
                    hit = next(iter(dekat.values()))
            if hit:
                k, a, b = hit
                spans.append({"k": k, "x0": w[a]["x0"], "x1": w[b]["x1"], "yc": w[b]["yc"], "r": r})
                i = b + 1
            else:
                i += 1
    d = {}
    for s in spans:
        if s["k"] is None:
            continue
        nxt = min([t["x0"] for t in spans if t is not s and abs(t["yc"] - s["yc"]) <= 0.6 * H and t["x0"] > s["x1"]],
                  default=10 ** 9)
        cand = sorted((w for w in ws if w["x0"] >= s["x1"] and w["x1"] <= nxt + 1 and abs(w["yc"] - s["yc"]) <= 0.6 * H),
                      key=lambda w: w["x0"])
        vals = []
        for v in cand:
            if not re.search(r"[0-9A-Za-z]", v["t"]):
                if vals:
                    break
                continue
            if vals and v["x0"] - vals[-1]["x1"] > 2.0 * H:
                break
            vals.append(v)
        txt = " ".join(v["t"] for v in vals).strip()
        # titik dan koma tidak bisa dibedakan andal oleh OCR pada huruf kecil ('KAB.' terbaca 'KAB,' atau 'KAB,.'):
        # deretan titik/koma = satu titik (hanya untuk isian dari screenshot; teks tempelan dibandingkan persis)
        txt = re.sub(r"[.,]+", ".", txt)
        # titik/koma nyasar di akhir nilai (OCR membaca noda tepi huruf sebagai '.'); singkatan pendek (KAB., KEC.,
        # JL.) dibiarkan. Kunci cache tetap: yang disimpan TSV mentah, aturan ini berlaku sama di desktop dan Web.
        txt = re.sub(r"(?<=[0-9A-Za-z]{4})[.,]$", "", txt)
        if txt in ("-", "--"):
            txt = ""
        if s["k"] not in d or (not d[s["k"]] and txt):
            d[s["k"]] = txt
    return d


def task_dari_tsv(tsv, src):
    """-> [task] (format salesforce.baca) bila gambar ini halaman task Salesforce; selain itu []."""
    from . import salesforce as _sf
    d = isian(tsv or "")
    if not (_sf.id_norm(d.get("id")) or _sf.id_norm(d.get("tmp"))):
        return []
    if sum(1 for k in ("name", "kota", "kec", "kel", "lms", "hp") if k in d) < 2:
        return []
    d["_src"] = src
    d["_ocr"] = True
    return [d]
