# -*- coding: utf-8 -*-
"""3.15.50: 'Tempel halaman Salesforce' - simpan halaman task (teks hasil Ctrl+A, Ctrl+C) atau screenshot ke folder
SALESFORCE, dikenali dari isinya dan dinamai menurut Cluster ID Temporary: SF_<id>_<waktu>.txt/.png.

Dipakai plugin QGIS (Seranta Home), Simpul (pustaka 'salesforce') dan Seranta Web (folder /data/sf di browser).
Tiap cluster hanya satu berkas aktif: tempelan baru untuk ID yang sama memindahkan yang lama ke .arsip (tidak dibaca
mesin, tidak dihapus). Mesin memilih task menurut ID cluster yang sedang diperiksa, jadi tempelan cluster lain di folder
yang sama tidak ikut terbaca."""
import datetime as _dt
import os
import re
import shutil

from . import salesforce as _sf
from . import sf_gambar as _sg

FOLDER = "SALESFORCE"


def folder_ref(ref_dir):
    """Folder tempelan di dalam folder referensi (dibuat bila belum ada)."""
    d = os.path.join(ref_dir, FOLDER)
    os.makedirs(d, exist_ok=True)
    return d


def _waktu():
    return _dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def _arsip_lama(d, idn, kecuali):
    """Pindahkan tempelan lama untuk ID yang sama ke .arsip."""
    for f in os.listdir(d):
        p = os.path.join(d, f)
        if p == kecuali or not os.path.isfile(p):
            continue
        m = re.match(r"SF_(\w+?)_\d{8}-\d{6}\.", f)
        if m and _sf.id_norm(m.group(1)) == idn:
            arsipkan(p)


def arsipkan(path):
    d = os.path.join(os.path.dirname(path), ".arsip")
    os.makedirs(d, exist_ok=True)
    tujuan = os.path.join(d, os.path.basename(path))
    if os.path.exists(tujuan):
        os.remove(tujuan)
    os.replace(path, tujuan)
    return tujuan


_EN = {"teks halaman": "task page text", "tabel Report": "Report table", "screenshot": "screenshot",
       "Report": "Report export", "screenshot (belum terbaca)": "screenshot (not read yet)"}


def _ringkas(t, sumber, path):
    return {"sumber_en": _EN.get(sumber, sumber),"id": _sf.id_norm(t.get("id") or t.get("tmp")), "name": t.get("name") or "", "kota": t.get("kota") or "",
            "kec": t.get("kec") or "", "kel": t.get("kel") or "", "lms": t.get("lms") or "", "hp": t.get("hp") or "",
            "task": t.get("task") or "", "stage": t.get("stage") or "", "sumber": sumber, "path": path,
            "berkas": os.path.basename(path)}


def simpan_teks(d, teks):
    """Teks yang disalin dari halaman task (atau tabel Report). -> dict(ok, pesan, tugas [ringkasan], path)."""
    teks = (teks or "").replace("\r\n", "\n")
    os.makedirs(d, exist_ok=True)
    if "\t" in teks and sum(1 for ln in teks.splitlines()[:25] if _sf._KUNCI in _sf._lab(ln) and ln.count("\t") >= 3):
        import csv
        import io
        tasks = _sf._rows_to_tasks(list(csv.reader(io.StringIO(teks), delimiter="\t")), "tempel")
        if tasks:
            p = os.path.join(d, "SF_REPORT_%s.txt" % _waktu())
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(teks)
            return {"ok": True, "pesan": "%d task dari tabel Report disimpan" % len(tasks), "path": p,
                    "pesan_en": "%d task(s) from the Report table saved" % len(tasks),
                    "tugas": [_ringkas(t, "tabel Report", p) for t in tasks]}
    tasks = _sf._parse_txt(teks, "tempel")
    if not tasks:
        return {"ok": False, "path": "", "tugas": [],
                "pesan": "Yang ditempel bukan halaman task Salesforce (tidak ada 'Cluster ID Temporary'). Buka halaman "
                         "task, tekan Ctrl+A lalu Ctrl+C, kemudian tempel lagi.",
                "pesan_en": "This is not a Salesforce task page (no 'Cluster ID Temporary'). Open the task page, press "
                            "Ctrl+A then Ctrl+C, and paste again."}
    t = tasks[0]
    idn = _sf.id_norm(t.get("id") or t.get("tmp"))
    p = os.path.join(d, "SF_%s_%s.txt" % (idn, _waktu()))
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(teks)
    _arsip_lama(d, idn, p)
    return {"ok": True, "pesan": "Task %s %s disimpan" % (idn, t.get("name") or ""), "path": p,
            "pesan_en": "Task %s %s saved" % (idn, t.get("name") or ""),
            "tugas": [_ringkas(t, "teks halaman", p)]}


def simpan_gambar(d, data, ext=".png", cache_dir=None):
    """Screenshot (bytes). Dibaca OCR untuk dikenali. -> dict(ok, pesan, tugas, path)."""
    os.makedirs(d, exist_ok=True)
    ext = ext if ext.startswith(".") else "." + ext
    if ext.lower() not in _sg.EXT:
        ext = ".png"
    p = os.path.join(d, "SF_%s%s" % (_waktu(), ext.lower()))
    with open(p, "wb") as fh:
        fh.write(data)
    return kenali_gambar(p, cache_dir)


def kenali_gambar(p, cache_dir=None):
    """Screenshot yang sudah ada di folder tempelan: OCR, lalu dinamai SF_<id>_<waktu>.<ext>."""
    d = os.path.dirname(p)
    tsv = _sg.tsv_banyak([p], cache_dir).get(p)
    if tsv is None:
        return {"ok": False, "path": p, "tugas": [], "simpan": True,
                "pesan": "Screenshot disimpan, tetapi belum bisa dibaca: %s" % _sg.TIDAK_TERBACA.get(p, "OCR gagal"),
                "pesan_en": "Screenshot saved but not read yet: %s" % _sg.TIDAK_TERBACA.get(p, "OCR failed")}
    tasks = _sg.task_dari_tsv(tsv, os.path.basename(p))
    if not tasks:
        os.remove(p)
        return {"ok": False, "path": "", "tugas": [],
                "pesan": "Gambar ini bukan halaman task Salesforce (label 'Cluster ID Temporary' dan isian cluster tidak "
                         "terbaca). Ambil screenshot bagian detail task (Cluster ID Temporary sampai Cluster ID LMS).",
                "pesan_en": "This image is not a Salesforce task page (the 'Cluster ID Temporary' label and cluster "
                            "fields were not found). Take a screenshot of the task details, from Cluster ID Temporary "
                            "to Cluster ID LMS."}
    t = tasks[0]
    idn = _sf.id_ocr(_sf.id_norm(t.get("id") or t.get("tmp")))
    q = os.path.join(d, "SF_%s_%s%s" % (idn, _waktu(), os.path.splitext(p)[1].lower()))
    if os.path.basename(p) != os.path.basename(q):
        shutil.move(p, q)
    _arsip_lama(d, idn, q)
    return {"ok": True, "pesan": "Task %s %s dari screenshot disimpan" % (idn, t.get("name") or ""), "path": q,
            "pesan_en": "Task %s %s saved from the screenshot" % (idn, t.get("name") or ""),
            "tugas": [_ringkas(t, "screenshot", q)]}


def daftar(d, cache_dir=None, baca_baru=False):
    """Tempelan aktif di folder ini (terbaru dulu): [ringkasan task]. Screenshot dibaca dari cache OCR (atau OCR bila
    baca_baru)."""
    if not d or not os.path.isdir(d):
        return []
    out = []
    fs = sorted((os.path.join(d, f) for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))
                 and not f.startswith((".", "~$"))), key=os.path.getmtime, reverse=True)
    for p in fs:
        low = p.lower()
        try:
            if low.endswith(_sg.EXT):
                s = _sg.sha(p)
                tsv = _sg.baca_cache(cache_dir, s)
                if tsv is None and baca_baru:
                    tsv = _sg.tsv_banyak([p], cache_dir).get(p)
                tk = _sg.task_dari_tsv(tsv, os.path.basename(p)) if tsv else []
                if tk:
                    out.append(_ringkas(tk[0], "screenshot", p))
                else:
                    out.append({"id": "", "name": "", "sumber": "screenshot (belum terbaca)", "path": p,
                                "sumber_en": "screenshot (not read yet)",
                                "berkas": os.path.basename(p)})
            elif low.endswith((".txt", ".csv", ".xlsx")):
                for t in _sf.baca(p, None) if not low.endswith(".xlsx") else []:
                    out.append(_ringkas(t, "teks halaman" if low.endswith(".txt") else "Report", p))
        except (OSError, ValueError) as e:
            _sg._note(e)
    return out
