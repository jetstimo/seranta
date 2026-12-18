# -*- coding: utf-8 -*-
"""3.15.49 (arahan pengguna 14 Des 2026): cek isian task Salesforce 'APD FTTH Task Management' terhadap data cluster.

Tanpa login: data Salesforce berasal dari berkas yang disimpan pengguna sendiri.
- Ekspor Report / List View (CSV atau XLSX), satu berkas untuk banyak task (1 PIC multi-cluster, satu batch).
- Salinan teks halaman task (Ctrl+A, Ctrl+C di halaman task, tempel ke Notepad, simpan .txt).
Berkas dikenali dari ISINYA (ada judul 'Cluster ID Temporary'), bukan dari namanya, dan dicari di folder referensi,
folder cluster dan folder induknya. Berkas hanya dibaca di laptop, tidak dikirim ke mana pun.

Kolom yang dibandingkan (semua beda = REJECT, arahan pengguna 14 Des 2026):
  Cluster ID Temporary -> ID cluster (nama berkas/folder HPDB)
  Cluster Name         -> CLUSTER_COMMERCIAL_NAME di HPDB
  Kota/Kecamatan/Kelurahan -> tulisan FINDIM untuk wilayah HPDB
  Cluster ID LMS       -> Plan_OLT Funnel cluster ini (mis. 'KOTA LHOKSEUMAWE POP 1')
Perbandingan: huruf besar/kecil dan spasi ganda diabaikan; ejaan, tanda baca dan nomor harus sama.

3.15.50: juga SCREENSHOT halaman task (PNG/JPG/WEBP/BMP), dibaca OCR Tesseract (sf_gambar.py), dan berkas hasil tombol
'Tempel halaman Salesforce' (sf_tempel.py, folder SALESFORCE di folder referensi). Isian dari screenshot yang bedanya
hanya huruf/angka mirip (O/0, I/1, S/5, B/8, Z/2, G/6) atau tanda baca/spasi = PERINGATAN 'cek ulang' (bisa salah baca
OCR), bukan reject; beda lain tetap REJECT.
"""
import csv
import io
import os
import re
import zipfile

KOLOM = (("id", "Cluster ID Temporary"), ("name", "Cluster Name"), ("kota", "Kota"), ("kec", "Kecamatan"),
         ("kel", "Kelurahan"), ("lms", "Cluster ID LMS"))
_LABEL = {
    "id": ("cluster id temporary",),
    "tmp": ("task temporary cluster",),
    "task": ("task id",),
    "name": ("cluster name",),
    "kota": ("kota", "kota/kabupaten", "kabupaten/kota", "city"),
    "kec": ("kecamatan",),
    "kel": ("kelurahan", "kelurahan/desa", "desa/kelurahan"),
    "lms": ("cluster id lms", "cluster lms", "id lms"),
    "stage": ("stage",),
    "hp": ("jumlah homepass", "jumlah hp"),
    "rem1": ("remark pic design",),
    "rem2": ("remark revisi",),
}
# label lain di halaman task: dipakai agar nilai kosong pada salinan halaman tidak mengambil label berikutnya
_LAIN = {"cluster id iforte", "parent tmp cluster", "jenis project", "other project", "priority", "jumlah fat", "jumlah fdt", "fdt", "fdt code", "homepass id start", "homepass id end",
         "pic review", "remark revisi", "link strand / site file", "tanggal strand", "status strand",
         "tanggal request e-mail", "task review", "design", "apd ftth task management"}
_KUNCI = "cluster id temporary"
_EXT = (".csv", ".xlsx", ".txt")
DIR_TAMBAHAN = []           # folder Salesforce tambahan (Seranta Web: /data/sf, tempat hasil 'Tempel')
TERAKHIR = {"gambar": [], "tidak_terbaca": []}
_MAX_B = 30 * 1024 * 1024
_MEMO = {}


def _lab(s):
    return re.sub(r"\s+", " ", str(s or "").replace("﻿", "").replace("*", "")).strip().lower()


def norm(v):
    """Nilai untuk dibandingkan: huruf besar, spasi dirapikan; '-' / kosong = ''."""
    v = re.sub(r"\s+", " ", str(v or "").replace(" ", " ")).strip().upper()
    return "" if v in ("-", "--", "N/A", "NULL") else v


def id_norm(v):
    """ID cluster: hanya angka (Excel bisa menulis 2357037884.0 atau 2,357,037,884)."""
    v = str(v or "").strip()
    if re.match(r"^\d+\.0+$", v):
        v = v.split(".")[0]
    return re.sub(r"[^0-9A-Za-z]", "", v).upper()


def _key_of(label):
    lb = _lab(label)
    for k, cands in _LABEL.items():
        if lb in cands:
            return k
    return None


def _rows_to_tasks(rows, src):
    """Baris tabel (header di salah satu dari 25 baris teratas) -> list dict task."""
    out = []
    hi = None
    for i, r in enumerate(rows[:25]):
        if any(_lab(c) == _KUNCI for c in r):
            hi = i
            break
    if hi is None:
        return out
    cols = {}
    for j, c in enumerate(rows[hi]):
        k = _key_of(c)
        if k and k not in cols:
            cols[k] = j
    for r in rows[hi + 1:]:
        d = {k: (str(r[j]).strip() if j < len(r) and r[j] is not None else "") for k, j in cols.items()}
        if not id_norm(d.get("id")) and not id_norm(d.get("tmp")):
            continue
        d["_src"] = src
        out.append(d)
    return out


def _parse_txt(text, src):
    """Salinan teks halaman task Lightning: label lalu nilai (baris berikut, atau dipisah tab)."""
    lines = [re.sub(r"\s+", " ", x.replace(" ", " ")).strip() for x in text.splitlines()]
    lines = [x for x in lines if x and not re.match(r"^(edit|ubah|help|bantuan)\b", x, re.IGNORECASE)]
    known = {c for v in _LABEL.values() for c in v} | _LAIN
    d = {}
    for i, x in enumerate(lines):
        if "\t" in x:
            a, _t, b = x.partition("\t")
            k = _key_of(a)
            if k and k not in d:
                d[k] = b.strip()
            continue
        k = _key_of(x)
        if not k or k in d:
            continue
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        d[k] = "" if _lab(nxt) in known else nxt
    if not id_norm(d.get("id")) and not id_norm(d.get("tmp")):
        return []
    d["_src"] = src
    return [d]


def _berisi_kunci(path):
    """Cek cepat: berkas memuat judul 'Cluster ID Temporary'."""
    pl = path.lower()
    try:
        if os.path.getsize(path) > _MAX_B:
            return False
        if pl.endswith(".xlsx"):
            with zipfile.ZipFile(path) as z:
                nm = [n for n in z.namelist() if n == "xl/sharedStrings.xml" or n.startswith("xl/worksheets/")]
                return any(_KUNCI in re.sub(r"\s+", " ", z.read(n)[:4000000].decode("utf-8", "ignore")).lower()
                           for n in nm[:6])
        with open(path, "rb") as fh:
            head = fh.read(256 * 1024)
        for enc in ("utf-8-sig", "utf-16", "cp1252"):
            try:
                t = head.decode(enc)
            except UnicodeDecodeError:
                continue
            if _KUNCI in re.sub(r"\s+", " ", t).lower():
                return True
        return False
    except (OSError, zipfile.BadZipFile, KeyError):
        return False


def _baca_teks(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def baca(path, read_xlsx=None):
    """Satu berkas -> list task (dict: id, tmp, task, name, kota, kec, kel, lms, stage, _src)."""
    st = os.stat(path)
    key = (os.path.abspath(path).lower(), st.st_mtime, st.st_size)
    if key in _MEMO:
        return _MEMO[key]
    src = os.path.basename(path)
    out = []
    pl = path.lower()
    if pl.endswith(".xlsx") and read_xlsx:
        for _nm, rows in read_xlsx(path, max_empty=50):
            out.extend(_rows_to_tasks(rows, src))
    elif pl.endswith(".csv"):
        t = _baca_teks(path)
        first = t.split("\n", 1)[0]
        delim = max((",", ";", "\t"), key=first.count)
        out = _rows_to_tasks(list(csv.reader(io.StringIO(t), delimiter=delim)), src)
    elif pl.endswith(".txt"):
        t = _baca_teks(path)
        if "\t" in t and sum(1 for ln in t.splitlines()[:25] if _KUNCI in _lab(ln) and ln.count("\t") >= 3):
            out = _rows_to_tasks(list(csv.reader(io.StringIO(t), delimiter="\t")), src)   # tabel disalin dari Report
        else:
            out = _parse_txt(t, src)
    for d in out:
        d["_mtime"] = st.st_mtime
    _MEMO[key] = out
    return out


def cari_berkas(dirs, depth=2, gambar=None):
    """Berkas ekspor/salinan Salesforce di folder-folder ini (subfolder maks `depth`), dikenali dari isinya.
    gambar: list yang diisi kandidat screenshot (3.15.50), atau None = gambar tidak dicari."""
    from . import sf_gambar as _sg
    seen, out = set(), []
    for base in dirs:
        lim = depth
        if isinstance(base, (tuple, list)):
            base, lim = base
        if not base or not os.path.isdir(base):
            continue
        for root, ds, fs in os.walk(base):
            rel = os.path.relpath(root, base)
            dp = 0 if rel == "." else rel.count(os.sep) + 1
            ds[:] = [] if dp >= lim else sorted(x for x in ds if not x.startswith((".", "_"))
                                                  and not x.upper().startswith(("INPUT", "HASIL")))
            for f in sorted(fs):
                p = os.path.abspath(os.path.join(root, f))
                if f.startswith("~$") or p.lower() in seen:
                    continue
                if gambar is not None and f.lower().endswith(_sg.EXT):
                    # 3.15.50: screenshot - di folder cluster/induk hanya yang langsung di folder itu (foto evidence di
                    # subfolder tidak dibaca); di folder referensi s/d 2 tingkat. Isi dikenali OCR saat dimuat.
                    if (dp == 0 or lim >= 2 or os.path.basename(root).upper() == "SALESFORCE") and _sg.kandidat(p):
                        seen.add(p.lower())
                        gambar.append(p)
                    continue
                if not f.lower().endswith(_EXT):
                    continue
                if re.match(r"^(HPDB|HP_?DB|TSSR|BAKP|REMARKS|REKAP|COLO)", f, re.IGNORECASE):
                    continue
                seen.add(p.lower())
                if _berisi_kunci(p):
                    out.append(p)
    return out


def muat(dirs, read_xlsx=None, log=None, cache_dir=None):
    """-> (task per ID cluster {id: [task terbaru dulu]}, semua task, daftar berkas).
    3.15.50: screenshot ikut dibaca (OCR, cache per isi berkas); TERAKHIR berisi screenshot yang terbaca dan yang tidak."""
    from . import sf_gambar as _sg
    gbr = []
    files = cari_berkas(list(dirs) + [(d, 2) for d in DIR_TAMBAHAN], gambar=gbr)
    semua = []
    for p in files:
        try:
            semua.extend(baca(p, read_xlsx))
        except (OSError, ValueError, zipfile.BadZipFile, csv.Error) as e:
            if log:
                log("Salesforce file not readable: %s (%s)" % (os.path.basename(p), e))
    TERAKHIR["gambar"], TERAKHIR["tidak_terbaca"] = [], []
    if gbr:
        tsv = _sg.tsv_banyak(gbr, cache_dir)
        for p in gbr:
            t = tsv.get(p)
            if t is None:
                if _sg.bernama_sf(p):
                    TERAKHIR["tidak_terbaca"].append((p, _sg.TIDAK_TERBACA.get(p, "tidak terbaca")))
                continue
            tk = _sg.task_dari_tsv(t, os.path.basename(p))
            for d in tk:
                d["_mtime"] = os.path.getmtime(p)
            if tk:
                semua.extend(tk)
                files.append(p)
                TERAKHIR["gambar"].append(p)
    per = {}
    for d in sorted(semua, key=lambda x: (-x.get("_mtime", 0), bool(x.get("_ocr")))):
        for k in ("id", "tmp"):
            i = id_norm(d.get(k))
            if d.get("_ocr"):
                i = id_ocr(i)
            if i and d not in per.setdefault(i, []):
                per[i].append(d)
    return per, semua, files


def link_strand(dirs):
    """3.15.60: {ID cluster: (link, nama berkas)} dari salinan teks halaman task (.txt) yang memuat 'Link Strand / Site
    File'. Hanya membaca berkas di laptop; link dibuka pengguna sendiri di browser-nya (login oleh pengguna). Berkas
    terbaru menang. Pembacaan isian lain (cek Salesforce) tidak berubah."""
    out = {}
    try:
        files = [p for p in cari_berkas(dirs) if p.lower().endswith(".txt")]
        files.sort(key=os.path.getmtime)
    except OSError as e:
        _ = e
        return out
    for p in files:
        try:
            t = _baca_teks(p)
        except OSError as e:
            _ = e
            continue
        m = re.search(r"link strand\s*/\s*site file[ \t]*(?:\r?\n[ \t]*)?(https?://[^\s<>\"']+)", t, re.IGNORECASE)
        tk = _parse_txt(t, os.path.basename(p)) if m else []
        for d in tk:
            for k in ("id", "tmp"):
                i = id_norm(d.get(k))
                if i:
                    out[i] = (m.group(1), os.path.basename(p))
    return out


def pilih_task(per, semua, cl_id, acuan):
    """Task milik cluster ini: menurut ID; bila tidak ada, menurut Cluster Name + wilayah (ID Salesforce salah ketik).
    -> (task atau None, cara)."""
    i = id_norm(cl_id)
    if i and per.get(i):
        return per[i][0], "id"
    if i and per.get(id_ocr(i)):                 # ID dari screenshot dengan huruf mirip angka (O/0, I/1, ...)
        return per[id_ocr(i)][0], "id"
    nm = norm(acuan.get("name"))
    if nm:
        c = [d for d in semua if norm(d.get("name")) == nm
             and (not norm(acuan.get("kel")) or norm(d.get("kel")) == norm(acuan.get("kel")))]
        if c:
            return sorted(c, key=lambda x: -x.get("_mtime", 0))[0], "nama"
    return None, ""


_MIRIP = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "|": "1", "!": "1", "S": "5", "Z": "2",
                        "B": "8", "G": "6"})


def id_ocr(i):
    """ID cluster hasil OCR: huruf yang mirip angka dijadikan angka (ID cluster selalu angka)."""
    return str(i or "").upper().translate(_MIRIP)


def mirip_ocr(a, b):
    """True bila a dan b hanya beda huruf/angka yang sering tertukar saat OCR, tanda baca, atau spasi."""
    f = lambda s: re.sub(r"[^0-9A-Z]", "", norm(s).replace("RN", "M").replace("VV", "W")).translate(_MIRIP)  # noqa: E731
    return f(a) == f(b) and bool(f(a))


def angka(v):
    """'200', '200.0', '1,200' -> 200; kosong/bukan angka -> None."""
    v = str(v or "").strip()
    if re.match(r"^\d+\.0+$", v):
        v = v.split(".")[0]
    v = re.sub(r"[.,\s](?=\d{3}\b)", "", v)
    return int(v) if re.match(r"^\d+$", v) else None


def take_out_remark(task):
    """Jumlah HP take out yang ditulis di Remark PIC Design / Remark Revisi ('take out 13 HP', 'TO 5 HP') atau None."""
    for k in ("rem1", "rem2"):
        m = re.search(r"\btake[\s_-]*out\b\D{0,20}?(\d{1,4})|(\d{1,4})\s*(?:hp|homepass)\s*(?:di)?\s*take[\s_-]*out",
                      str(task.get(k) or ""), re.IGNORECASE)
        if m:
            return int(m.group(1) or m.group(2))
    return None


def cek_homepass(task, n_hpdb, n_kmz=None, n_to_kmz=0):
    """Jumlah Homepass Salesforce vs HPDB (dan KMZ). -> (hasil, teks, n_take_out, sumber_take_out).
    hasil: 'sama' | 'take_out' (Salesforce belum diperbarui setelah take out yang tercatat; bukan reject) | 'beda'."""
    sf = angka(task.get("hp"))
    to_r = take_out_remark(task)
    srcs = []
    if n_to_kmz:
        srcs.append("%d titik folder TAKE OUT di KMZ" % n_to_kmz)
    if to_r:
        srcs.append("Remark Salesforce 'take out %d'" % to_r)
    n_to = max(n_to_kmz or 0, to_r or 0)
    acu = "HPDB %d baris%s" % (n_hpdb, ("; KMZ %d titik" % n_kmz) if n_kmz is not None else "")
    if sf is not None and sf == n_hpdb:
        return "sama", acu, n_to, srcs
    if sf is not None and n_to and sf == n_hpdb + n_to:
        return "take_out", acu, n_to, srcs
    if task.get("_ocr") and (sf is None or mirip_ocr(task.get("hp"), str(n_hpdb))):
        return "ragu", acu, n_to, srcs           # 3.15.50: angka screenshot mungkin salah baca OCR (bukan reject)
    return "beda", acu, n_to, srcs


def bandingkan(task, acuan, ragu=None):
    """-> (beda [(label, tertulis, seharusnya, sumber)], tidak_dicek [label]).
    ragu (list, 3.15.50): diisi beda dari screenshot yang mungkin salah baca OCR (tidak masuk `beda`)."""
    beda, lewat = [], []
    for k, lab in KOLOM:
        ref, sumber = acuan.get(k) or "", acuan.get(k + "_src") or ""
        if k == "id":
            sf = task.get("id") or task.get("tmp") or ""
            if not id_norm(ref):
                lewat.append(lab)
            elif id_norm(sf) != id_norm(ref):
                if task.get("_ocr") and ragu is not None and id_ocr(id_norm(sf)) == id_ocr(id_norm(ref)):
                    ragu.append((lab, str(sf).strip(), str(ref), sumber))
                else:
                    beda.append((lab, str(sf).strip(), str(ref), sumber))
            continue
        if not norm(ref):
            lewat.append(lab)
            continue
        sf = task.get(k, "")
        if norm(sf) != norm(ref):
            # 3.15.50: screenshot - isian yang tidak terbaca (label/nilai tidak tertangkap OCR) tidak boleh jadi reject
            if task.get("_ocr") and ragu is not None and (mirip_ocr(sf, ref) or not norm(sf)):
                ragu.append((lab, str(sf or "").strip(), str(ref).strip(), sumber))
            else:
                beda.append((lab, str(sf or "").strip(), str(ref).strip(), sumber))
    t2 = task.get("tmp")
    if t2 and acuan.get("id") and id_norm(t2) != id_norm(acuan["id"]) and not any(b[0] == "Task Temporary Cluster"
                                                                                  for b in beda) and \
            not (task.get("_ocr") and id_ocr(id_norm(t2)) == id_ocr(id_norm(acuan["id"]))):
        beda.append(("Task Temporary Cluster", str(t2).strip(), str(acuan["id"]), acuan.get("id_src") or ""))
    return beda, lewat
