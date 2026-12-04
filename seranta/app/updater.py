# -*- coding: utf-8 -*-
# Seranta - standalone application: signed updates from the official release channel
# Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
"""Pembaruan aplikasi.

1. Cek: rilis terbaru di GitHub jetstimo/seranta (lewat jaringan & proxy QGIS) dibandingkan versi terpasang.
2. Unduh zip rilis + .sha256; SHA-256 harus cocok.
3. Ekstrak ke folder sementara (nama berkas diperiksa: tidak boleh keluar folder), lalu periksa TANDA TANGAN dengan
   kunci publik yang SUDAH terpasang (keaslian.check) - harus 'ASLI' dan versinya sama dengan rilis. Rilis yang
   kuncinya diganti atau berkasnya diubah ditolak.
4. Tukar folder: seranta -> seranta._lama (cadangan untuk 'Kembalikan versi sebelumnya'), baru -> seranta.
5. Mulai ulang lewat peluncur.
"""
import hashlib
import io
import json
import os
import re
import shutil
import time
import zipfile

REPO = "jetstimo/seranta"
API = "https://api.github.com/repos/%s/releases/latest" % REPO
PAGE = "https://github.com/%s/releases" % REPO
SITE = "https://jetstimo.github.io/seranta/"


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))[:4])


def fetch(url, timeout_s=60):
    """Unduh lewat QgsBlockingNetworkRequest (proxy & sertifikat mengikuti pengaturan QGIS/aplikasi)."""
    from qgis.core import QgsBlockingNetworkRequest
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtNetwork import QNetworkRequest
    req = QNetworkRequest(QUrl(url))
    req.setRawHeader(b"User-Agent", b"Seranta-App")
    try:
        attr = getattr(getattr(QNetworkRequest, "Attribute", QNetworkRequest), "RedirectPolicyAttribute")
        pol = getattr(getattr(QNetworkRequest, "RedirectPolicy", QNetworkRequest), "NoLessSafeRedirectPolicy")
        req.setAttribute(attr, pol)
    except AttributeError:
        pass
    br = QgsBlockingNetworkRequest()
    err = br.get(req, True)
    if err != getattr(QgsBlockingNetworkRequest, "NoError", 0):
        raise IOError(br.errorMessage() or "unduhan gagal")
    return bytes(br.reply().content())


def current_version():
    from seranta.buat_input_desain import __version__
    return __version__


def check():
    """-> dict: terbaru, terpasang, lebih_baru, catatan, zip, sha, halaman."""
    data = json.loads(fetch(API).decode("utf-8"))
    tag = data.get("tag_name") or ""
    zip_a = next((a for a in data.get("assets", []) if re.match(r"seranta\.[\d.]+\.zip$", a.get("name", ""))), None)
    sha_a = next((a for a in data.get("assets", []) if a.get("name", "").endswith(".zip.sha256")), None)
    cur = current_version()
    return {"terbaru": tag.lstrip("v"), "terpasang": cur, "lebih_baru": vtuple(tag) > vtuple(cur),
            "catatan": data.get("body") or "", "zip": zip_a and zip_a["browser_download_url"],
            "sha": sha_a and sha_a["browser_download_url"], "halaman": data.get("html_url") or PAGE,
            "dicek": time.strftime("%Y-%m-%d %H:%M")}


def _safe_extract(blob, dst):
    root = os.path.abspath(dst)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for n in z.namelist():
            p = os.path.abspath(os.path.join(root, n))
            if not (p == root or p.startswith(root + os.sep)):
                raise ValueError("nama berkas tidak aman di zip: %s" % n)
        z.extractall(root)


def _retry(fn, *a):
    last = None
    for _ in range(10):            # antivirus/pengindeks kadang menahan folder sebentar
        try:
            return fn(*a)
        except OSError as e:
            last = e
            time.sleep(0.5)
    raise last


def apply(info, home, progress=None):
    """Pasang rilis dari info (hasil check()) ke HOME/seranta. -> versi baru. Melempar galat bila tidak lolos."""
    from seranta import keaslian

    def step(t):
        if progress:
            progress(t)
    if not info.get("zip") or not info.get("sha"):
        raise ValueError("rilis tidak berisi zip dan .sha256")
    step("Mengunduh %s ..." % os.path.basename(info["zip"]))
    blob = fetch(info["zip"])
    want = fetch(info["sha"]).decode("ascii", "replace").split()[0].strip().lower()
    got = hashlib.sha256(blob).hexdigest()
    if want != got:
        raise ValueError("SHA-256 tidak cocok - unduhan rusak atau bukan rilis resmi")
    step("SHA-256 cocok. Memeriksa tanda tangan ...")
    stage = os.path.join(home, "_baru")
    if os.path.isdir(stage):
        shutil.rmtree(stage)
    os.makedirs(stage)
    _safe_extract(blob, stage)
    new_pkg = os.path.join(stage, "seranta")
    code, ver, det = keaslian.check(new_pkg)
    if code != "ASLI":
        shutil.rmtree(stage, ignore_errors=True)
        raise ValueError("tanda tangan rilis tidak sah (%s %s)" % (code, ", ".join(det[:3])))
    if vtuple(ver) != vtuple(info.get("terbaru")):
        shutil.rmtree(stage, ignore_errors=True)
        raise ValueError("versi di tanda tangan (%s) tidak sama dengan rilis (%s)" % (ver, info.get("terbaru")))
    step("Tanda tangan ASLI (%s). Memasang ..." % ver)
    cur = os.path.join(home, "seranta")
    old = os.path.join(home, "seranta._lama")
    if os.path.isdir(old):
        shutil.rmtree(old)
    _retry(os.replace, cur, old)
    try:
        _retry(os.replace, new_pkg, cur)
    except OSError:
        _retry(os.replace, old, cur)          # kembalikan
        raise
    shutil.rmtree(stage, ignore_errors=True)
    try:
        from seranta.app import install
        install.write_launchers(home)
    except Exception as e:                    # peluncur lama tetap berfungsi
        from seranta import _log
        _log.note(e, "write_launchers")
    return ver


def can_rollback(home):
    return os.path.isdir(os.path.join(home, "seranta._lama"))


def rollback(home):
    cur, old, tmp = (os.path.join(home, n) for n in ("seranta", "seranta._lama", "seranta._tukar"))
    _retry(os.replace, cur, tmp)
    _retry(os.replace, old, cur)
    _retry(os.replace, tmp, old)


def restart(home):
    """Jalankan peluncur lalu keluar."""
    import sys
    from qgis.PyQt.QtCore import QProcess
    from qgis.PyQt.QtWidgets import QApplication
    if sys.platform.startswith("win"):
        ok = QProcess.startDetached("wscript.exe", [os.path.join(home, "Seranta.vbs")])
    elif sys.platform == "darwin":
        ok = QProcess.startDetached("open", ["-n", os.path.join(os.path.expanduser("~"), "Applications", "Seranta.app")])
    else:
        ok = QProcess.startDetached(os.path.join(home, "seranta.sh"), [])
    ok = ok[0] if isinstance(ok, tuple) else ok
    if ok:
        QApplication.quit()
    return ok
