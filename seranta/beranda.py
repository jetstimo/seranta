# -*- coding: utf-8 -*-
"""Seranta Home - satu-satunya pintu masuk Seranta di QGIS.

3.15.21: tiga kajian + status data rujukan. 3.15.22 (arahan pengguna 4 Des 2026: 'about tampilkan juga di UI-nya,
font disesuaikan, desain lebih kekinian dan user friendly'): kepala bergradasi dengan lencana versi & keaslian, kartu
kajian dengan langkah dan petunjuk input, panel Data rujukan dan panel Tentang Seranta berdampingan, huruf Segoe UI.

Part of Seranta - FTTH Design Assistant.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
"""
import datetime as _dt
import os

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QSize, Qt, QTimer
from qgis.PyQt.QtGui import QFont, QFontDatabase, QIcon
from qgis.PyQt.QtWidgets import (QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                                 QPushButton, QSizePolicy, QTextBrowser, QVBoxLayout)

try:
    from . import _log
except ImportError:
    import _log

HERE = os.path.dirname(__file__)
RICH = getattr(getattr(Qt, "TextFormat", Qt), "RichText")
_AF = getattr(Qt, "AlignmentFlag", Qt)
TOP = getattr(_AF, "AlignTop") | getattr(_AF, "AlignLeft")
CENTER = getattr(_AF, "AlignCenter")
POINTER = getattr(getattr(Qt, "CursorShape", Qt), "PointingHandCursor")
EXPAND = getattr(getattr(QSizePolicy, "Policy", QSizePolicy), "Expanding")
PREF = getattr(getattr(QSizePolicy, "Policy", QSizePolicy), "Preferred")

# warna: netral tenang + satu aksen teal
INK, MUTED, LINE, BG, CARD, ACC, ACC_D, ACC_L = ("#102a2e", "#5b6b70", "#e1e8ea", "#f3f6f7", "#ffffff",
                                                 "#0f766e", "#0b5f58", "#e6f4f2")
OK, WARN, BAD = "#1e7d4f", "#b26a00", "#b3261e"
FONTS = ("Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans", "Helvetica Neue", "Arial")
KEY_FP = "92C4-D078-D1FC-1C5B"

QSS = """
QDialog#seranta { background: %(bg)s; }
QLabel { color: %(ink)s; }
QFrame#hero { border-radius: 16px;
              background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0b5f58, stop:0.6 #0f766e, stop:1 #14a08f); }
QFrame#hero QLabel { color: white; background: transparent; }
QLabel#judul { font-size: 22pt; font-weight: 700; }
QLabel#tagline { color: #d5f0ec; font-size: 10.5pt; }
QLabel#pil { background: rgba(255,255,255,0.16); border: 1px solid rgba(255,255,255,0.28); border-radius: 11px;
             padding: 3px 10px; font-size: 9pt; font-weight: 600; }
QLabel#bagian { color: %(muted)s; font-size: 9pt; font-weight: 700; letter-spacing: 1px; }
QFrame#kartu { background: %(card)s; border: 1px solid %(line)s; border-radius: 14px; }
QFrame#kartu:hover { border: 1px solid %(acc)s; background: #fbfefd; }
QLabel#nomor { background: %(accl)s; color: %(acc)s; border-radius: 16px; font-size: 11pt; font-weight: 700; }
QLabel#langkah { color: %(muted)s; font-size: 8.5pt; font-weight: 600; letter-spacing: 1px; }
QLabel#kjudul { font-size: 13pt; font-weight: 700; }
QLabel#kdesk { color: %(muted)s; font-size: 9.5pt; }
QLabel#hint { color: %(acc)s; background: %(accl)s; border-radius: 6px; padding: 5px 8px; font-size: 8.5pt; }
QPushButton#mulai { background: %(acc)s; color: white; border: none; border-radius: 9px; padding: 9px 14px;
                    font-weight: 600; }
QPushButton#mulai:hover { background: %(accd)s; }
QFrame#panel { background: %(card)s; border: 1px solid %(line)s; border-radius: 14px; }
QLabel#ptitle { font-size: 11pt; font-weight: 700; }
QLabel#about { color: %(ink)s; }
QLabel#kecilteks { color: %(muted)s; font-size: 8.5pt; }
QPushButton#kecil { background: transparent; color: %(acc)s; border: 1px solid %(line)s; border-radius: 7px;
                    padding: 5px 10px; font-size: 9pt; }
QPushButton#kecil:hover { border: 1px solid %(acc)s; background: %(accl)s; }
QLabel#tip { color: %(muted)s; font-size: 9pt; }
QPushButton#tutup { background: %(card)s; color: %(ink)s; border: 1px solid %(line)s; border-radius: 9px;
                    padding: 7px 20px; }
QPushButton#tutup:hover { border: 1px solid %(acc)s; }
""" % {"bg": BG, "ink": INK, "muted": MUTED, "card": CARD, "line": LINE, "acc": ACC, "accd": ACC_D, "accl": ACC_L}


def _font():
    """Huruf dasar Home: Segoe UI Variable/Segoe UI (Windows), jatuh ke huruf sistem bila tidak ada."""
    f = QFont()
    try:
        ada = set(QFontDatabase.families())         # Qt6: statis
    except TypeError:
        ada = set(QFontDatabase().families())       # Qt5
    for fam in FONTS:
        if fam in ada:
            f.setFamily(fam)
            break
    f.setPointSizeF(10)
    return f


def _keaslian_pendek(integrity):
    """'DIMODIFIKASI dari rilis resmi 3.15.21 (a.py, b.py ...) - ...' -> 'DIMODIFIKASI dari rilis resmi 3.15.21'."""
    s = str(integrity)
    for sep in (" (", " - "):
        if sep in s:
            s = s.split(sep)[0]
    return s

# 3.15.29 (arahan pengguna 7 Des 2026): Cek HPDB tidak lagi alat terpisah - sudah satu paket di Survey QC (template,
# nama sheet, isian wajib, wilayah FINDIM; HPDB perbaikan ditulis otomatis ke folder HPDB_PERBAIKAN).
KAJIAN = [
    ("survey", "Survey QC",
     "Satu pemeriksaan lengkap per cluster: HPDB (template, sheet, isian wajib, wilayah FINDIM), KMZ dan BAKP - jarak "
     "rumah ke tiang, bentang, Funnel/Boundary, data ganda, rel/tol, 1 PIC. Hasil: ringkasan reject 1 halaman (Word & "
     "HTML), remarks, HPDB perbaikan, input auto-design.",
     "Input: folder cluster, folder induk, atau .zip/.rar/.7z"),
    ("nav", "Navigator Temuan",
     "Telusuri temuan hasil Survey QC per kategori, beri status review, dan perbesar peta langsung ke lokasi "
     "tiap temuan.",
     "Dipakai setelah Survey QC selesai"),
]


def _mods():
    try:
        from . import buat_input_desain as _b
        from . import hpdb_alat as _h
        from . import data_jalan_ui as _dj
    except ImportError:
        import buat_input_desain as _b
        import hpdb_alat as _h
        import data_jalan_ui as _dj
    return _b, _h, _dj


def _ref_status():
    """[(label, warna, teks, petunjuk)], path folder referensi, path template."""
    _b, _h, _dj = _mods()
    st = QgsSettings()
    ref = st.value("seranta/ref_dir", "") or st.value("seranta/funnel_dir", "") or ""
    rows = []
    if ref and os.path.isdir(ref):
        rows.append(("Folder referensi", OK, os.path.basename(ref) or ref, ""))
        fp, fd = _h.find_findim(ref)
        if fp:
            age = (_dt.date.today() - fd).days if fd else None
            nm_ = os.path.basename(fp)
            if nm_.startswith("FINDIM_GoogleSheets_"):      # 3.15.39: salinan dari tautan Google Sheets
                nm_ = "Google Sheets (diperbarui saat QC)"
            rows.append(("FINDIM", OK if age is not None and age <= 90 else WARN, nm_,
                         ("%s (%d hari)%s" % (fd.strftime("%d-%m-%Y"), age, " - minta yang terbaru" if age > 90 else ""))
                         if age is not None else ""))
        else:
            rows.append(("FINDIM", BAD, "tidak ada", "wilayah HPDB tidak bisa dicek"))
        # 3.15.41: baris 'Wilayah Kemendagri' dihapus - wilayah HPDB hanya dinilai terhadap FINDIM
        for kind, label in (("funnel", "Funnel"), ("designlite", "Design Lite")):
            n = len(_b.ref_files(ref, kind))
            rows.append((label, OK if n else WARN, "%d berkas" % n if n else "tidak ditemukan", ""))
    else:
        rows.append(("Folder referensi", BAD, "belum dipilih", "berisi Funnel, Design Lite dan FINDIM"))
    tpl = st.value("seranta/hpdb_template", "") or ""
    if not (tpl and os.path.isfile(tpl)):
        tpl = _h.find_template(ref) if ref else None
    rows.append(("Template HPDB", OK if tpl else WARN, os.path.basename(tpl) if tpl else "belum dipilih",
                 "" if tpl else "acuan judul kolom HP MANAGEMENT"))
    try:
        on = _dj.has_offline()
    except Exception as e:
        _log.note(e)
        on = False
    rows.append(("Data jalan offline", OK if on else WARN, "terpasang" if on else "belum ada",
                 "" if on else "tanpa ini cek jalan memakai server OSM publik"))
    if ref and os.path.isdir(ref):      # 3.15.50: tempelan halaman/screenshot task Salesforce
        rows.append(_sf_status(ref))
    return rows, ref, tpl


def _sf_status(ref):
    d = os.path.join(ref, "SALESFORCE")
    n = 0
    if os.path.isdir(d):
        n = sum(1 for f in os.listdir(d) if f.upper().startswith("SF_") and os.path.isfile(os.path.join(d, f)))
    try:
        from . import sf_gambar as _sg
    except ImportError:
        import sf_gambar as _sg
    ocr = _sg.cari_ocr()[0] is not None
    return ("Salesforce", OK if n else MUTED, ("%d task ditempel" % n) if n else "belum ada tempelan",
            "screenshot dibaca Simpul (OCR)" if ocr else "screenshot butuh Simpul; tempel teks selalu bisa")


def _label(text, name=None, wrap=False, rich=False):
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    if wrap:
        lb.setWordWrap(True)
    if rich:
        lb.setTextFormat(RICH)
    return lb


class Beranda(QDialog):
    """actions: dict nama -> fungsi (survey, hpdb, nav, roads, about, verify opsional)."""

    def __init__(self, parent, version, integrity, actions):
        super().__init__(parent)
        self.actions = actions
        self.version = version
        self.integrity = str(integrity)
        self.setObjectName("seranta")
        try:
            self.setFont(_font())
        except Exception as e:
            _log.note(e)
        self.setStyleSheet(QSS)
        self.setWindowTitle("Seranta Home")
        self.setWindowIcon(QIcon(os.path.join(HERE, "icon.png")))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(14)
        lay.addWidget(self._hero())

        lay.addWidget(_label("PILIH KAJIAN", "bagian"))
        g = QGridLayout()
        g.setSpacing(14)
        for i, (key, title, desc, hint) in enumerate(KAJIAN):
            g.addWidget(self._kartu(i + 1, key, title, desc, hint), 0, i)
        lay.addLayout(g)

        bawah = QHBoxLayout()
        bawah.setSpacing(14)
        bawah.addWidget(self._panel_data(), 3)
        bawah.addWidget(self._panel_about(), 2)
        lay.addLayout(bawah)

        foot = QHBoxLayout()
        foot.addWidget(_label("Tip: di jendela Cek HPDB / Survey QC ada tombol <b>&larr; Seranta Home</b> untuk "
                              "kembali ke sini dan lanjut ke kajian berikutnya.", "tip", wrap=True, rich=True), 1)
        close = QPushButton("Tutup")
        close.setObjectName("tutup")
        close.setCursor(POINTER)
        close.clicked.connect(self.accept)
        foot.addWidget(close)
        lay.addLayout(foot)
        self.refresh()
        self.resize(1000, self.sizeHint().height())

    # ------------------------------------------------------------------ bagian
    def _hero(self):
        f = QFrame()
        f.setObjectName("hero")
        h = QHBoxLayout(f)
        h.setContentsMargins(22, 18, 22, 18)
        h.setSpacing(16)
        logo = QLabel()
        logo.setPixmap(QIcon(os.path.join(HERE, "icon.png")).pixmap(56, 56))
        h.addWidget(logo)
        tx = QVBoxLayout()
        tx.setSpacing(2)
        tx.addWidget(_label("Seranta", "judul"))
        tx.addWidget(_label("Asisten QC survey &amp; input desain FTTH &mdash; pilih kajian, pilih data, selesai.",
                            "tagline", rich=True))
        h.addLayout(tx, 1)
        pills = QVBoxLayout()
        pills.setSpacing(6)
        resmi = self.integrity.upper().startswith(("ASLI", "OFFICIAL"))
        v = _label("Versi %s" % self.version, "pil")
        v.setAlignment(CENTER)
        r = _label("Rilis resmi" if resmi else "Bukan rilis resmi", "pil")
        r.setAlignment(CENTER)
        r.setToolTip(self.integrity)
        pills.addWidget(v)
        pills.addWidget(r)
        h.addLayout(pills)
        return f

    def _kartu(self, no, key, title, desc, hint):
        f = QFrame()
        f.setObjectName("kartu")
        f.setSizePolicy(EXPAND, PREF)
        f.setMinimumWidth(270)
        v = QVBoxLayout(f)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(9)
        top = QHBoxLayout()
        top.setSpacing(10)
        n = _label(str(no), "nomor")
        n.setFixedSize(QSize(32, 32))
        n.setAlignment(CENTER)
        top.addWidget(n)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        tv.addWidget(_label("LANGKAH %d" % no, "langkah"))
        tv.addWidget(_label(title, "kjudul"))
        top.addLayout(tv, 1)
        v.addLayout(top)
        d = _label(desc, "kdesk", wrap=True)
        d.setMinimumHeight(86)      # QLabel wordWrap di grid sering kurang tinggi -> teks terpotong
        d.setAlignment(TOP)
        v.addWidget(d, 1)
        hl = _label(hint, "hint", wrap=True)
        v.addWidget(hl)
        pb = QPushButton("Mulai %s  →" % title)
        pb.setObjectName("mulai")
        pb.setCursor(POINTER)
        pb.clicked.connect(lambda checked=False, k=key: self._go(k))
        v.addWidget(pb)
        return f

    def _panel_data(self):
        box = QFrame()
        box.setObjectName("panel")
        bv = QVBoxLayout(box)
        bv.setContentsMargins(18, 14, 18, 14)
        bv.setSpacing(8)
        bv.addWidget(_label("Data rujukan", "ptitle"))
        self.status = _label("", wrap=True, rich=True)
        self.status.setAlignment(TOP)
        bv.addWidget(self.status, 1)
        b = QHBoxLayout()
        b.setSpacing(8)
        for text, fn in (("Ubah folder referensi", self.pick_ref), ("Pilih template HPDB", self.pick_tpl),
                         ("Data jalan offline", lambda: self._go("roads")),
                         ("Tempel halaman Salesforce", self.tempel_sf)):
            b.addWidget(self._kecil(text, fn))
        b.addStretch(1)
        bv.addLayout(b)
        return box

    def _panel_about(self):
        try:
            author = _mods()[0].__author__
        except Exception as e:
            _log.note(e)
            author = "Joseph Edward Timothy Siahaan"
        box = QFrame()
        box.setObjectName("panel")
        bv = QVBoxLayout(box)
        bv.setContentsMargins(18, 14, 18, 14)
        bv.setSpacing(8)
        bv.addWidget(_label("Tentang Seranta", "ptitle"))
        resmi = self.integrity.upper().startswith(("ASLI", "OFFICIAL"))
        rows = (("Produk", "Seranta&trade; &ndash; FTTH Design Assistant"),
                ("Versi", self.version),
                ("Pembuat", author),
                ("Keaslian", "<span style='color:%s'>%s</span>" % (OK if resmi else WARN,
                                                                   _keaslian_pendek(self.integrity))),
                ("Kunci resmi", "<span style='font-family:Consolas,monospace'>%s</span>" % KEY_FP),
                ("Lisensi", "GNU GPL v3 atau lebih baru"))
        html = "<table cellspacing='0'>%s</table>" % "".join(
            "<tr><td style='padding:2px 12px 2px 0;color:%s'>%s</td><td style='padding:2px 0'>%s</td></tr>"
            % (MUTED, k, val) for k, val in rows)
        info = _label(html, "about", wrap=True, rich=True)
        info.setAlignment(TOP)
        info.setToolTip(self.integrity)
        info.setMinimumHeight(25 * len(rows) + 22)     # cadangan bila satu baris terlipat
        bv.addWidget(info)
        bv.addWidget(_label("Salinan & modifikasi wajib mencantumkan nama pembuat; versi ubahan harus diberi nama "
                            "lain. Laporan ditulis dalam Bahasa Indonesia.", "kecilteks", wrap=True))
        bv.addStretch(1)
        b = QHBoxLayout()
        b.setSpacing(8)
        if self.actions.get("verify"):
            b.addWidget(self._kecil("Verifikasi online", lambda: self._go("verify")))
        b.addWidget(self._kecil("Dasar aturan && alasan reject", self.rules))
        if self.actions.get("about"):
            b.addWidget(self._kecil("Detail", lambda: self._go("about")))
        b.addStretch(1)
        bv.addLayout(b)
        return box

    def _kecil(self, text, fn):
        pb = QPushButton(text)
        pb.setObjectName("kecil")
        pb.setCursor(POINTER)
        pb.clicked.connect(fn)
        return pb

    # ------------------------------------------------------------------ aksi
    def refresh(self):
        try:
            rows, _ref, _tpl = _ref_status()
            html = "".join(
                "<tr><td style='color:%s;padding:3px 8px 3px 0'>&#9679;</td>"
                "<td style='padding:3px 14px 3px 0;color:%s'>%s</td><td style='padding:3px 0'>%s%s</td></tr>" % (
                    col, MUTED, lab, txt,
                    (" &nbsp;<span style='color:%s;font-size:8.5pt'>%s</span>" % (MUTED, hint)) if hint else "")
                for lab, col, txt, hint in rows)
            html = "<table cellspacing='0'>%s</table>" % html
        except Exception as e:
            _log.note(e)
            html = "status tidak terbaca: %s" % e
        self.status.setText(html)
        # tabel HTML + wordWrap: sizeHint QLabel kurang tinggi -> tinggi dihitung dari jumlah baris
        self.status.setMinimumHeight(26 * html.count("<tr>") + 4)

    def _go(self, key):
        fn = self.actions.get(key)
        if key in ("survey", "hpdb", "nav"):
            self.accept()
            if fn:
                # 3.15.22: dijalankan setelah exec() Home selesai, agar 'Seranta Home' dari jendela kajian tidak
                # menumpuk dialog bersarang
                QTimer.singleShot(0, fn)
            return
        if fn:
            fn()
        self.refresh()

    def pick_ref(self):
        st = QgsSettings()
        d = QFileDialog.getExistingDirectory(self, "Folder data referensi (Funnel, Design Lite, FINDIM)",
                                             st.value("seranta/ref_dir", "") or "")
        if d:
            st.setValue("seranta/ref_dir", d)
            self.refresh()
            try:        # 3.15.49: cache Funnel/Design Lite folder baru disiapkan di latar belakang
                from qgis.utils import iface as _iface
                _b, _h, _dj = _mods()
                if _iface is not None:
                    _dj.siapkan_referensi(_iface)
            except Exception as e_:      # noqa: BLE001
                _log.note(e_)

    def tempel_sf(self):
        """3.15.50: simpan halaman task / screenshot Salesforce ke <folder referensi>/SALESFORCE."""
        ref = QgsSettings().value("seranta/ref_dir", "") or ""
        if not (ref and os.path.isdir(ref)):
            QMessageBox.information(self, "Seranta", "Pilih folder referensi dulu (tombol 'Ubah folder referensi'). "
                                    "Tempelan Salesforce disimpan di subfolder SALESFORCE di dalamnya.")
            return
        try:
            from . import sf_dialog as _sd
            from .buat_input_desain import _cache_root
        except ImportError:
            import sf_dialog as _sd
            from buat_input_desain import _cache_root
        try:
            cache = _cache_root()
        except Exception as e:      # noqa: BLE001
            _log.note(e)
            cache = None
        _sd.SfDialog(self, os.path.join(ref, "SALESFORCE"), cache).exec()
        self.refresh()

    def pick_tpl(self):
        st = QgsSettings()
        f, _flt = QFileDialog.getOpenFileName(self, "Template HPDB (sheet HP MANAGEMENT)",
                                              st.value("seranta/hpdb_template", "") or "", "Excel (*.xlsx *.xlsm)")
        if f:
            st.setValue("seranta/hpdb_template", f)
            self.refresh()

    def rules(self):
        p = os.path.join(HERE, "DASAR_ATURAN.md")
        dlg = QDialog(self)
        dlg.setWindowTitle("Seranta - Dasar aturan & alasan reject")
        dlg.resize(860, 640)
        v = QVBoxLayout(dlg)
        tb = QTextBrowser()
        tb.setOpenExternalLinks(True)
        try:
            with open(p, encoding="utf-8") as fh:
                txt = fh.read()
            if hasattr(tb, "setMarkdown"):
                tb.setMarkdown(txt)
            else:
                tb.setPlainText(txt)
        except Exception as e:
            tb.setPlainText("DASAR_ATURAN.md tidak terbaca: %s" % e)
        v.addWidget(tb)
        pb = QPushButton("Tutup")
        pb.clicked.connect(dlg.accept)
        v.addWidget(pb)
        (dlg.exec if hasattr(dlg, "exec") else dlg.exec_)()
