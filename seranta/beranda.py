# -*- coding: utf-8 -*-
"""3.15.19: Beranda Seranta - satu jendela untuk semua alat, status data referensi dan urutan kerja QC.

Part of Seranta - FTTH Design Assistant.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
"""
import datetime as _dt
import os

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                                 QTextBrowser, QToolButton, QVBoxLayout)

try:
    from . import _log
except ImportError:
    import _log

HERE = os.path.dirname(__file__)


TB_TEXT_BESIDE = getattr(getattr(Qt, "ToolButtonStyle", Qt), "ToolButtonTextBesideIcon")
RICH = getattr(getattr(Qt, "TextFormat", Qt), "RichText")
HLINE = getattr(getattr(QFrame, "Shape", QFrame), "HLine")


def _ref_status():
    """(baris HTML status, path folder referensi, path template) dari pengaturan Seranta."""
    try:
        from . import buat_input_desain as _b
        from . import hpdb_alat as _h
        from . import data_jalan_ui as _dj
    except ImportError:
        import buat_input_desain as _b
        import hpdb_alat as _h
        import data_jalan_ui as _dj
    st = QgsSettings()
    ref = st.value("seranta/ref_dir", "") or st.value("seranta/funnel_dir", "") or ""
    ok, warn, bad = "#1e7d4f", "#a15c00", "#b3261e"
    rows = []

    def row(label, color, text, hint=""):
        rows.append("<tr><td style='padding:2px 10px 2px 0'><b>%s</b></td><td style='color:%s'>&#9679;</td>"
                    "<td style='padding-left:4px'>%s%s</td></tr>" % (
                        label, color, text, ("<br><span style='color:#5b6b6c'>%s</span>" % hint) if hint else ""))
    if ref and os.path.isdir(ref):
        row("Folder referensi", ok, os.path.basename(ref) or ref, ref)
        fp, fd = _h.find_findim(ref)
        if fp:
            age = (_dt.date.today() - fd).days if fd else None
            row("FINDIM", ok if age is not None and age <= 90 else warn,
                "%s" % os.path.basename(fp),
                ("tanggal di nama berkas %s (%d hari)%s" % (fd.strftime("%d-%m-%Y"), age,
                 "; pastikan isinya FINDIM terbaru" if age > 90 else "")) if age is not None else "")
        else:
            row("FINDIM", bad, "tidak ada di folder referensi", "cek wilayah HPDB tidak bisa dilakukan")
        for kind, label in (("funnel", "Funnel"), ("designlite", "Design Lite")):
            n = len(_b.ref_files(ref, kind))
            row(label, ok if n else warn, "%d berkas" % n if n else "tidak ditemukan")
    else:
        row("Folder referensi", bad, "belum dipilih", "pilih folder berisi Funnel, Design Lite dan FINDIM")
    tpl = st.value("seranta/hpdb_template", "") or ""
    if not (tpl and os.path.isfile(tpl)):
        tpl = _h.find_template(ref) if ref else None
    row("Template HPDB", ok if tpl else warn, os.path.basename(tpl) if tpl else "belum dipilih",
        "acuan header HP MANAGEMENT &amp; tulisan wilayah resmi" if tpl else
        "pilih HPDB_xxxxIFT_.xlsx agar alat Perbaiki HPDB memakai daftar wilayah resmi template")
    try:
        on = _dj.has_offline()
    except Exception as e:
        _log.note(e)
        on = False
    row("Data jalan offline", ok if on else warn, "terpasang" if on else "belum ada",
        "" if on else "cek jalan/rel memakai server OSM publik (lebih lambat)")
    return "<table>%s</table>" % "".join(rows), ref, tpl


class Beranda(QDialog):
    """actions: dict nama -> fungsi (survey, hpdb, nav, roads, about)."""

    def __init__(self, parent, version, integrity, actions):
        super().__init__(parent)
        self.actions = actions
        self.setWindowTitle("Seranta - Beranda")
        self.setWindowIcon(QIcon(os.path.join(HERE, "icon.png")))
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QIcon(os.path.join(HERE, "icon.png")).pixmap(48, 48))
        head.addWidget(logo)
        resmi = str(integrity).upper().startswith(("ASLI", "OFFICIAL"))
        t = QLabel("<div style='font-size:16pt;font-weight:600'>Seranta</div>"
                   "<div>FTTH Design Assistant v%s</div><div style='color:%s'>Keaslian: %s</div>"
                   % (version, "#1e7d4f" if resmi else "#a15c00", str(integrity).split(" (")[0]))
        t.setTextFormat(RICH)
        t.setWordWrap(True)
        t.setToolTip(str(integrity))
        head.addWidget(t, 1)
        lay.addLayout(head)
        lay.addWidget(self._line())
        # langkah kerja
        cap = QLabel("<b>Langkah kerja QC survey</b> &nbsp;<span style='color:#5b6b6c'>(urut dari kiri; cukup pilih "
                     "folder)</span>")
        cap.setTextFormat(RICH)
        lay.addWidget(cap)
        g = QGridLayout()
        steps = [
            ("hpdb", "icon.png", "1. Cek && Perbaiki HPDB",
             "Detik per cluster, tanpa KMZ. Header & isian template HP MANAGEMENT, wilayah persis FINDIM, ID di OLT "
             "CLUSTER. Membuat HPDB sesuai template (berkas asli tidak diubah)."),
            ("survey", "icon.png", "2. Survey QC lengkap",
             "Jarak HP-tiang, bentang, batas funnel/boundary, duplikat, BAKP, rel/tol, 1 PIC. Hasil: remarks, "
             "laporan HTML/Word dan input auto-design."),
            ("nav", "icon_nav.png", "3. Navigator temuan",
             "Telusuri temuan per kategori dan zoom ke lokasinya di peta (setelah hasil QC dimuat)."),
        ]
        for i, (key, ic, title, desc) in enumerate(steps):
            g.addWidget(self._card(key, ic, title, desc), 0, i)
        lay.addLayout(g)
        lay.addWidget(self._line())
        # status data
        cap2 = QLabel("<b>Status data</b>")
        cap2.setTextFormat(RICH)
        lay.addWidget(cap2)
        self.status = QLabel()
        self.status.setTextFormat(RICH)
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        b = QHBoxLayout()
        for text, fn in (("Pilih folder referensi...", self.pick_ref), ("Pilih template HPDB...", self.pick_tpl),
                         ("Data jalan offline...", lambda: self._go("roads"))):
            pb = QPushButton(text)
            pb.clicked.connect(fn)
            b.addWidget(pb)
        b.addStretch(1)
        lay.addLayout(b)
        lay.addWidget(self._line())
        # bantuan
        foot = QHBoxLayout()
        for text, fn in (("Dasar aturan && alasan reject", self.rules), ("Tentang && verifikasi rilis",
                                                                       lambda: self._go("about"))):
            pb = QPushButton(text)
            pb.clicked.connect(fn)
            foot.addWidget(pb)
        foot.addStretch(1)
        close = QPushButton("Tutup")
        close.clicked.connect(self.accept)
        foot.addWidget(close)
        lay.addLayout(foot)
        tip = QLabel("<span style='color:#5b6b6c'>Tip: pilih folder induk untuk memeriksa banyak cluster sekaligus. "
                     "Laporan & remarks berbahasa Indonesia; batas 50 m HP-tiang dan 60 m bentang mengikuti handbook."
                     "</span>")
        tip.setTextFormat(RICH)
        tip.setWordWrap(True)
        lay.addWidget(tip)
        self.refresh()
        self.resize(860, self.sizeHint().height())

    @staticmethod
    def _line():
        f = QFrame()
        f.setFrameShape(HLINE)
        return f

    def _card(self, key, icon, title, desc):
        w = QToolButton()
        w.setIcon(QIcon(os.path.join(HERE, icon)))
        w.setIconSize(QSize(28, 28))
        w.setToolButtonStyle(TB_TEXT_BESIDE)
        w.setText(title)
        w.setToolTip(desc)
        w.setMinimumHeight(44)
        w.clicked.connect(lambda checked=False, k=key: self._go(k))
        box = QFrame()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        w.setMinimumWidth(190)
        v.addWidget(w)
        d = QLabel("<span style='color:#3d4b4c'>%s</span>" % desc)
        d.setTextFormat(RICH)
        d.setWordWrap(True)
        v.addWidget(d)
        v.addStretch(1)
        return box

    def refresh(self):
        try:
            html, _ref, _tpl = _ref_status()
        except Exception as e:
            _log.note(e)
            html = "status tidak terbaca: %s" % e
        self.status.setText(html)
        self.status.setMinimumHeight(self.status.sizeHint().height() + 8)   # tabel HTML + wordWrap: tinggi kurang

    def _go(self, key):
        fn = self.actions.get(key)
        if key in ("survey", "hpdb", "nav"):
            self.accept()
        if fn:
            fn()
        if key not in ("survey", "hpdb", "nav"):
            self.refresh()

    def pick_ref(self):
        st = QgsSettings()
        d = QFileDialog.getExistingDirectory(self, "Folder data referensi (Funnel, Design Lite, FINDIM)",
                                             st.value("seranta/ref_dir", "") or "")
        if d:
            st.setValue("seranta/ref_dir", d)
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
