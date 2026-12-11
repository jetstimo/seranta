# -*- coding: utf-8 -*-
"""3.15.38 (arahan pengguna 11 Des 2026): FINDIM dibaca langsung dari tautan Google Sheets.

FINDIM diperbarui tiap beberapa hari; file Excel di folder referensi mudah tertinggal. Cukup taruh berkas tautan di
folder referensi (nama memuat 'FINDIM' atau 'attribut', berakhiran .url atau .txt, isinya tautan
https://docs.google.com/spreadsheets/d/<ID>/...). Seranta mengunduh salinan .xlsx dari tautan itu (ekspor Google
Sheets, cukup akses 'siapa saja yang memiliki link dapat melihat'), menyimpannya di cache laptop, lalu membacanya
PERSIS seperti file Excel FINDIM biasa (pembacaan & aturan cek tidak berubah).

- Diperiksa ulang paling cepat tiap SEGAR_JAM jam (ekspor FINDIM besar butuh beberapa menit).
- Tiap unduhan yang sah (workbook dengan sheet FINDIM/OLT CLUSTER) menggantikan salinan sebelumnya.
- Unduhan gagal (offline, akses ditutup): salinan terakhir dipakai dengan catatan; belum ada salinan sama sekali:
  file Excel FINDIM di folder referensi dipakai seperti dulu.
- Tautan & isi FINDIM tidak pernah ikut paket publik: tautan ada di folder referensi pengguna, salinan di cache lokal.
"""
import datetime as _dt
import hashlib
import json
import os
import re
import tempfile
import time
import zipfile

try:
    from . import _log
except ImportError:          # dijalankan di luar paket (uji)
    import _log

SEGAR_JAM = 6.0
LINK_RX = re.compile(r"https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,})")
NAMA_RX = re.compile(r"attribut|atribut|FINDIM", re.IGNORECASE)
_SESI = {}           # sid -> hasil siapkan() dalam satu sesi (QGIS/batch): tidak memeriksa ulang tiap cluster
GID_RX = re.compile(r"[#?&]gid=(\d+)")
_GID = {}            # 3.15.40: sid -> gid sheet di tautan (FINDIM 2024); None = seluruh workbook (xlsx)


def cari_tautan(ref_dir, depth=2):
    """(path berkas tautan, ID spreadsheet) pertama di folder referensi, atau (None, None)."""
    if not ref_dir or not os.path.isdir(ref_dir):
        return None, None
    for root, dirs, files in os.walk(ref_dir):
        rel = os.path.relpath(root, ref_dir)
        d = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = [] if d >= depth else sorted(x for x in dirs if not x.startswith(".")
                                                and not x.upper().startswith(("INPUT", "HASIL_PASCA")))
        for f in sorted(files):
            if not f.lower().endswith((".url", ".txt")) or not NAMA_RX.search(f):
                continue
            p_ = os.path.join(root, f)
            try:
                if os.path.getsize(p_) > 65536:
                    continue
                with open(p_, "r", encoding="utf-8-sig", errors="replace") as fh:
                    isi_ = fh.read()
                m = LINK_RX.search(isi_)
            except OSError as e:
                _log.note(e)
                continue
            if m:
                # 3.15.40 (arahan pengguna 11 Des 2026): FINDIM terbaru = HANYA sheet yang ditunjuk tautan (gid, mis.
                # FINDIM 2024), diunduh sebagai CSV satu sheet (+-11 detik, dulu seluruh workbook 51 MB +-50 detik)
                gm_ = GID_RX.search(isi_[m.end():m.end() + 400])
                _GID[m.group(1)] = gm_.group(1) if gm_ else None
                return p_, m.group(1)
    return None, None


def _folder(cache_root):
    p_ = os.path.join(cache_root, "findim_online")
    os.makedirs(p_, exist_ok=True)
    return p_


def _baca_meta(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _tulis_meta(path, meta):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(meta, ensure_ascii=False, indent=1))
    os.replace(tmp, path)


def _berkas(d, sid):
    """Path salinan di cache: nama tanpa ID spreadsheet (nama berkas tampil di laporan; ID = kunci akses tautan)."""
    nm = "FINDIM_GoogleSheets_%s" % hashlib.sha256(sid.encode("ascii")).hexdigest()[:8]
    gid = _GID.get(sid)
    return os.path.join(d, nm + ("_sheet%s.csv" % gid if gid else ".xlsx"))


def _sah(path):
    """Ekspor yang sah: workbook .xlsx dengan sheet FINDIM atau OLT CLUSTER, atau CSV satu sheet FINDIM berkolom id &
    KELURAHAN (bukan halaman login/galat)."""
    if path.lower().endswith(".csv"):
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
                kepala = [x.strip().lower() for x in fh.readline().split(",")]
        except OSError:
            return False
        return "id" in kepala and "kelurahan" in kepala
    try:
        with zipfile.ZipFile(path) as z:
            wb = z.read("xl/workbook.xml").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return False
    return bool(re.search(r'name="[^"]*(FINDIM|OLT[ _]?CLUSTER)', wb, re.IGNORECASE))


def _bersihkan(cache_root, sekarang):
    """Hasil baca FINDIM (findim_*.json.gz, puluhan MB) dari salinan online yang sudah diganti tidak terpakai lagi:
    hapus yang tidak tersentuh > 2 hari agar cache tidak menumpuk (paling banyak 4 unduhan sehari)."""
    try:
        for f in os.listdir(cache_root):
            p_ = os.path.join(cache_root, f)
            if f.startswith("findim_") and f.endswith(".json.gz") and sekarang - os.path.getmtime(p_) > 2 * 86400:
                os.remove(p_)
    except OSError as e:
        _log.note(e)


def _unduh(sid, tujuan, timeout=900):
    import urllib.request
    gid = _GID.get(sid)
    url = ("https://docs.google.com/spreadsheets/d/%s/export?format=csv&gid=%s" % (sid, gid) if gid else
           "https://docs.google.com/spreadsheets/d/%s/export?format=xlsx" % sid)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Seranta FINDIM)"})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(tujuan, "wb") as fh:  # nosec B310 (https tetap)
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            fh.write(b)


def _waktu(ts):
    return _dt.datetime.fromtimestamp(ts).strftime("%d-%m-%Y %H:%M")


def siapkan(ref_dir, cache_root, feedback=None, paksa=False):
    """Salinan FINDIM dari Google Sheets bila folder referensi memuat berkas tautan.
    Hasil None (tidak ada tautan / belum pernah berhasil diunduh) atau dict:
    {path, sid, tautan, cek (epoch unduhan/cek terakhir yang berhasil), berubah (epoch isi terakhir berubah),
     status: 'baru'|'sama'|'cache'|'gagal', pesan}."""
    lf, sid = cari_tautan(ref_dir)
    if not sid:
        return None
    s_ = _SESI.get(sid)
    if s_ and not paksa and time.time() - s_[0] < 600:      # QGIS terbuka lama: meta diperiksa lagi tiap 10 menit
        return s_[1]
    d = _folder(cache_root)
    xl = _berkas(d, sid)
    mp = os.path.splitext(xl)[0] + ".json"
    meta = _baca_meta(mp) if os.path.exists(xl) else {}
    umur_jam = (time.time() - meta.get("cek", 0)) / 3600.0
    hasil = None
    if meta and umur_jam < SEGAR_JAM and not paksa:
        hasil = dict(meta, path=xl, tautan=lf, status="cache",
                     pesan="FINDIM Google Sheets diperiksa %s (diperiksa ulang tiap %g jam)" % (
                         _waktu(meta["cek"]), SEGAR_JAM))
    else:
        if feedback:
            feedback.pushInfo("Mengunduh FINDIM terbaru dari Google Sheets (bisa beberapa menit)...")
        fd, tmp = tempfile.mkstemp(suffix=os.path.splitext(xl)[1], dir=d)
        os.close(fd)
        try:
            t0 = time.time()
            _unduh(sid, tmp)
            if not _sah(tmp):
                raise ValueError("isi unduhan bukan sheet/workbook FINDIM (akses tautan mungkin dibatasi; pastikan "
                                 "'Siapa saja yang memiliki link' dapat melihat)")
            # ekspor Google tidak deterministik (urutan teks bersama & gaya berubah tiap ekspor), jadi tiap unduhan
            # yang sah selalu menggantikan salinan; pembacaan ulang FINDIM (+-45 detik) paling sering tiap SEGAR_JAM
            os.replace(tmp, xl)
            sekarang = time.time()
            meta.update(cek=sekarang, ukuran=os.path.getsize(xl), detik=round(sekarang - t0, 1))
            _tulis_meta(mp, meta)
            _bersihkan(cache_root, sekarang)
            hasil = dict(meta, path=xl, tautan=lf, status="baru",
                         pesan="FINDIM Google Sheets diunduh %s" % _waktu(sekarang))
        except Exception as e:      # jaringan/akses: jangan hentikan QC
            _log.note(e)
            if os.path.exists(tmp):
                os.remove(tmp)
            if meta:
                hasil = dict(meta, path=xl, tautan=lf, status="gagal",
                             pesan="FINDIM Google Sheets tidak bisa diunduh (%s); memakai salinan %s" % (
                                 str(e)[:120], _waktu(meta["cek"])))
            elif feedback:
                feedback.pushInfo("FINDIM Google Sheets tidak bisa diunduh (%s); memakai file Excel di folder "
                                  "referensi bila ada" % str(e)[:120])
    if hasil and feedback:
        feedback.pushInfo(hasil["pesan"])
    _SESI[sid] = (time.time(), hasil)
    return hasil


def salinan(ref_dir, cache_root):
    """3.15.39: salinan FINDIM online yang SUDAH ada di laptop, TANPA jaringan (dipakai ref_files, mis. saat Beranda
    Seranta dibuka - dulu memicu unduhan +-50 detik di layar QGIS). None bila tidak ada tautan / belum pernah diunduh.
    Unduhan hanya lewat siapkan() di proses QC / Cek & Perbaiki HPDB (berjalan dengan progres)."""
    lf, sid = cari_tautan(ref_dir)
    if not sid:
        return None
    s_ = _SESI.get(sid)
    if s_ and s_[1]:
        return s_[1]
    xl = _berkas(os.path.join(cache_root, "findim_online"), sid)
    if not os.path.exists(xl):
        return None
    meta = _baca_meta(os.path.splitext(xl)[0] + ".json")
    if not meta.get("cek"):
        return None
    return dict(meta, path=xl, tautan=lf, status="cache", pesan="FINDIM Google Sheets diunduh %s" % _waktu(meta["cek"]))


def keterangan(path):
    """Dict meta bila `path` adalah salinan FINDIM online (untuk baris laporan), selain itu None."""
    for _t, v in _SESI.values():
        if v and os.path.normcase(os.path.abspath(v["path"])) == os.path.normcase(os.path.abspath(path)):
            return v
    return None
