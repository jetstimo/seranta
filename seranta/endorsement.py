# -*- coding: utf-8 -*-
"""3.15.72: desain lama di Design Lite (HP_DEKAT_DESAIN_LAMA) dicari sendiri as-built-nya.

ID desain lama -> perantara berkunci tim (Apps Script, hanya membaca) -> Link Endorsment -> KMZ as-built (juga di
subfolder) -> titik rumahnya dibandingkan dengan aturan HP duplikat yang sudah ada (lintas_cluster.compare).

Pengaturan di ARSIP_DESAIN.txt pada folder referensi (tanpa kedua baris ini modul tidak melakukan apa pun):
    URL_ENDORSEMENT=https://script.google.com/macros/s/.../exec
    KUNCI_ENDORSEMENT=...
Yang tidak bisa dibuktikan (ID tidak ada, folder tertutup, KMZ tanpa titik rumah, KMZ bukan desain itu) TIDAK dianggap
sudah dibandingkan: temuannya tetap ada."""
import json
import math
import os
import re
import zipfile

from . import lintas_cluster as _lintas

URL_RX = re.compile(r"^\s*URL_ENDORSEMENT\s*[=:]\s*(https://script\.google\.com/(?:a/macros/[\w.-]+|macros)/s/[\w-]+/exec)\s*$",
                    re.I)
KUNCI_RX = re.compile(r"^\s*KUNCI_ENDORSEMENT\s*[=:]\s*([0-9a-f]{32,128})\s*$", re.I)
HP_FOLDER = re.compile(r"^\s*(HP|HOME\s*PASS(ES|ED)?|HOMEPAS)\s*(\(\s*HP\s*\))?\s*$", re.I)
FOLDER_LEWAT = re.compile(r"OTDR|\bSOR\b|FOTO|PHOTO|CLST", re.I)
BERKAS_LEWAT = re.compile(r"FUNNEL|DESIGN\s*LITE|OBSTACLE", re.I)
ASBUILT = re.compile(r"(?<![A-Z])ABD(?![A-Z])|AS[\s_-]*BUILT|A[CK]TUAL|FINAL|AFTER\s*ATP", re.I)
MAKS_ID = 40            # desain lama per cluster
PER_MINTA = 20          # batas perantara
MAKS_KMZ = 8            # KMZ dibaca per desain
MAKS_SUB = 12           # subfolder dibuka per desain


def setelan(ref_dir):
    """(url, kunci) dari ARSIP_DESAIN.txt; ('', '') bila belum diatur atau dimatikan (SERANTA_ENDORSEMENT='-')."""
    if os.environ.get("SERANTA_ENDORSEMENT", "").strip() == "-" or not ref_dir:
        return "", ""
    url = kunci = ""
    for b in _lintas._arsip_txt(ref_dir):
        m, k = URL_RX.match(b), KUNCI_RX.match(b)
        if m:
            url = m.group(1)
        elif k:
            kunci = k.group(1)
    return (url, kunci) if url and kunci else ("", "")


def tanya(url, kunci, ids):
    """{ID: [link, ...]} dari perantara. ID yang tidak ada di sheet tidak ada di hasil. Gagal -> RuntimeError."""
    import time
    import urllib.request
    out = {}
    ids = list(ids)
    for i in range(0, len(ids), PER_MINTA):
        badan = json.dumps({"k": kunci, "id": ids[i:i + PER_MINTA]}).encode("utf-8")
        jawab, galat = None, ""
        for n in range(2):
            try:
                req = urllib.request.Request(url, data=badan, headers={"Content-Type": "text/plain;charset=utf-8"})
                with urllib.request.urlopen(req, timeout=60) as r:  # nosec B310 - hanya https script.google.com (URL_RX)
                    jawab = json.loads(r.read().decode("utf-8"))
                break
            except Exception as e:       # noqa: BLE001 - dicoba lagi, lalu dilaporkan
                galat = type(e).__name__
                if n == 0:
                    time.sleep(2.0)
        if not isinstance(jawab, dict):
            raise RuntimeError("perantara endorsement tidak menjawab (%s)" % (galat or "jawaban tidak dikenal"))
        if not jawab.get("ok"):
            raise RuntimeError("perantara endorsement menolak: %s" % str(jawab.get("pesan") or "?")[:60])
        for k, v in (jawab.get("data") or {}).items():
            out[str(k)] = [str(x) for x in (v if isinstance(v, list) else [v]) if x]
    return out


class TanyaAwal(object):
    """tanya() di latar belakang (hanya jaringan) selagi cluster tetangga dibaca; hasil / galatnya sama."""
    def __init__(self, ref_dir, ids):
        import threading
        self.ids, self._peta, self._galat = set(ids), None, ""
        url, kunci = setelan(ref_dir)

        def kerja():
            try:
                self._peta = tanya(url, kunci, sorted(self.ids))
            except Exception as e:       # noqa: BLE001 - dilaporkan oleh hasil()
                self._galat = str(e) if isinstance(e, RuntimeError) else type(e).__name__
        self._t = threading.Thread(target=kerja, daemon=True)
        self._t.start()

    def hasil(self):
        self._t.join(150)
        if self._peta is None:
            raise RuntimeError(self._galat or "perantara endorsement tidak menjawab")
        return self._peta


def tanya_awal(ref_dir, lama):
    """TanyaAwal untuk desain lama di sekitar cluster, atau None (belum diatur, tidak ada, terlalu banyak, atau di browser)."""
    if _lintas._web() or not setelan(ref_dir)[0] or not 0 < len(lama) <= MAKS_ID:
        return None
    return TanyaAwal(ref_dir, lama)


def id_drive(link):
    """[(jenis 'folder'|'file'|'?', id)] dari satu isian Link Endorsment (format bermacam-macam)."""
    out = []
    for m in re.finditer(r"/folders/([\w-]{15,})|/file/d/([\w-]{15,})|[?&]id=([\w-]{15,})", str(link or "")):
        x = ("folder", m.group(1)) if m.group(1) else ("file", m.group(2)) if m.group(2) else ("?", m.group(3))
        if x[1] not in [y[1] for y in out]:
            out.append(x)
    return out


def _kmz_di(fid):
    """KMZ/KML di folder endorsement (subfolder sampai 2 tingkat) -> [(tgl, nama, id)]."""
    out, antre, buka = [], [(fid, 0)], 0
    while antre:
        f, dalam = antre.pop(0)
        try:
            _judul, isi = _lintas._drive_daftar(f)
        except Exception:                # noqa: BLE001 - folder utama: dilaporkan; subfolder: tidak boleh dianggap kosong
            raise RuntimeError("folder endorsement tidak bisa dibuka")
        for jenis, i, nama, tgl in isi:
            if jenis == "folder":
                if dalam < 2 and buka < MAKS_SUB and not FOLDER_LEWAT.search(nama):
                    buka += 1
                    antre.append((i, dalam + 1))
            elif re.search(r"\.km[lz]$", nama, re.I) and not BERKAS_LEWAT.search(nama):
                out.append((tgl or "", nama, i))
    return out


def _unduh(fid, nama, simpan):
    """Path salinan KMZ; diunduh ulang bila isi di Drive berubah."""
    tanda = _lintas._drive_tanda(fid)
    p = os.path.join(simpan, re.sub(r"[^\w-]", "_", fid) + os.path.splitext(nama)[1].lower())
    try:
        with open(p + ".tanda", encoding="utf-8") as f:
            if f.read() == tanda and os.path.isfile(p):
                return p
    except OSError as e:
        _ = e                            # belum pernah diunduh
    data = _lintas._drive_berkas(fid)
    if getattr(data, "fid", ""):         # Seranta Web: isi diambil jembatan browser
        data = _lintas.DRIVE_ISI(data.fid)
    if len(data) > _lintas.APD_MAKS_BYTE:
        raise RuntimeError("KMZ terlalu besar")
    os.makedirs(simpan, exist_ok=True)
    tmp = "%s.%d.tmp" % (p, os.getpid())
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, p)
    with open(p + ".tanda", "w", encoding="utf-8") as f:
        f.write(tanda)
    return p


def _calon(did, links, simpan):
    """-> ([(tgl, nama, [(x, y, nama rumah)])], alasan bila kosong)"""
    fids = [x for ln in links for x in id_drive(ln)]
    if not fids:
        return [], "Link Endorsment di sheet kosong atau bukan link Drive"
    kmz = []
    try:
        for jenis, fid in fids:
            if jenis == "file":
                kmz.append(("", "berkas.kmz", fid))
            else:
                kmz += _kmz_di(fid)
    except RuntimeError as e:
        return [], str(e)
    if not kmz:
        return [], "folder endorsement tidak memuat KMZ"
    # as-built (ABD/AKTUAL/FINAL) dulu, lalu yang terbaru, lalu nama ber-ID; isi yang sama dibaca sekali
    kmz.sort(key=lambda k: k[1])
    kmz.sort(key=lambda k: (bool(ASBUILT.search(k[1])), k[0], did in k[1]), reverse=True)
    out, gagal, dilihat = [], 0, set()
    for tgl, nama, fid in kmz[:MAKS_KMZ]:
        try:
            pts = _lintas.apd_baca(_unduh(fid, nama, simpan), HP_FOLDER)
        except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile) as e:
            _ = e
            gagal += 1
            continue
        kunci = tuple(sorted((round(p[0], 6), round(p[1], 6)) for p in pts))
        if pts and kunci not in dilihat:
            dilihat.add(kunci)
            out.append((tgl, nama, pts))
    if gagal:                            # berkas yang gagal bisa jadi yang terbaru: jangan menilai dari sisanya
        return [], "%d KMZ endorsement gagal diunduh/dibaca" % gagal
    return out, "" if out else "KMZ endorsement tidak memuat titik rumah"


def _jarak_min(pts, hp):
    kx = 111320.0 * math.cos(math.radians(hp[0][1]))
    return min(math.hypot((p[0] - h[0]) * kx, (p[1] - h[1]) * 110540.0) for p in pts for h in hp)


def saudara(lama, hp_xy, kabel, ref_dir, simpan, log=None, awal=None):
    """lama: hasil lintas_cluster.desain_lama; hp_xy: HP cluster ini; kabel(did, bbox) -> kabel Design Lite desain itu.
    -> (entri pembanding untuk lintas_cluster.compare, {ID: dict(ok, teks, link)})"""
    url, kunci = setelan(ref_dir)
    ids = sorted(lama, key=lambda d: (-lama[d]["n_hp"], d))[:MAKS_ID]
    if not url or not ids:
        return [], {}
    if log:
        log("Endorsement: looking up %d old design ID(s) near this cluster" % len(ids))
    if _lintas._web() and not _lintas.DRIVE_WEB:
        return [], {d: {"ok": False, "teks": "kunci Drive belum diatur di Seranta Web", "link": ""} for d in ids}
    try:
        peta = awal.hasil() if awal is not None and awal.ids >= set(ids) else tanya(url, kunci, ids)
    except RuntimeError as e:
        return [], {d: {"ok": False, "teks": str(e), "link": ""} for d in ids}

    def satu(did):
        if did not in peta:
            return [], "ID tidak ada di sheet endorsement"
        try:
            return _calon(did, peta[did], simpan)
        except Exception as e:           # noqa: BLE001 - satu desain gagal tidak menghentikan yang lain
            return [], "endorsement gagal dibaca (%s)" % type(e).__name__
    hasil = [satu(d) for d in ids] if _lintas._web() else _lintas._paralel(satu, ids, 4)
    entri, info = [], {}
    for did, (calon, teks) in zip(ids, hasil):
        link = (peta.get(did) or [""])[0]
        info[did] = {"ok": False, "teks": teks, "link": link}
        for tgl, nama, pts in calon:
            bb = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
            # bukti KMZ itu memang desain ID ini: >= 75% rumahnya <= 30 m dari kabel ID itu di Design Lite
            _ok, frak = _lintas.apd_milik_desain([(p[0], p[1]) for p in pts], kabel(did, bb), [])
            if not _ok:
                info[did]["teks"] = ("KMZ endorsement '%s' tidak cocok dengan jalur desain itu (%.0f%% rumah <= %.0f m dari "
                                     "kabelnya)" % (nama[:50], 100.0 * frak, _lintas.APD_MILIK_M))
                continue
            info[did].update(ok=True, teks="KMZ as-built '%s'%s: %d rumah, terdekat %.0f m dari HP cluster ini" % (
                nama[:60], (" (%s)" % tgl) if tgl else "", len(pts), _jarak_min(pts, hp_xy)))
            entri.append({"label": "%s (as-built endorsement)" % did, "kode": "ENDO_%s" % did, "bbox": bb,
                          "hp": [{"x": x, "y": y, "hn": n, "hid": "", "row": None, "adr": "", "blk": ""} for x, y, n in pts],
                          "bnd": [], "poles": [], "lines": [], "dir": "", "arsip": "KMZ APD", "apd": nama,
                          "ids_arsip": [did]})
            break
    return entri, info
