# -*- coding: utf-8 -*-
# Seranta - standalone application: main window
# Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
"""Jendela utama aplikasi Seranta.

Tata letak mengikuti aplikasi QC/GIS kerja (ArcGIS Pro, FME Workbench, QField): rel navigasi kiri berurutan sesuai
alur kerja (Beranda -> HPDB -> Survey QC -> Peta & Temuan -> Riwayat), halaman alat = formulir sederhana + log + kartu
hasil, peta dengan panel layer dan Navigator temuan, pemberitahuan pembaruan di kepala jendela."""
import html
import json
import os
import time

from qgis.core import QgsApplication, QgsProject, QgsSettings
from qgis.gui import QgsLayerTreeMapCanvasBridge, QgsLayerTreeView, QgsMapCanvas, QgsMapToolPan, QgsMapToolZoom, \
    QgsMessageBar
from qgis.core import QgsLayerTreeModel
from qgis.PyQt.QtCore import QSize, Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import (QAbstractItemView, QDockWidget, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
                                 QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
                                 QProgressBar, QPushButton, QScrollArea, QStackedWidget, QTableWidget,
                                 QTableWidgetItem, QTextBrowser, QToolBar, QVBoxLayout, QWidget)

try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from seranta import _log
from seranta.app import main as M
from seranta.app import updater
from seranta.app.runner import AlgForm, Run

PKG = M.PKG_DIR
ALG_HPDB = "seranta:cek_perbaiki_hpdb"
ALG_QC = "seranta:buat_input_desain_apd"


def _q(scope, name):
    """Enum Qt5/Qt6."""
    parts = scope.split(".")
    obj = Qt
    for p in parts:
        obj = getattr(obj, p, obj)
    return getattr(obj, name)


STYLE = """
QMainWindow, QWidget#page { background: #f5f7f8; }
QListWidget#nav { background: #0f3b45; color: #dce9eb; border: none; font-size: 10.5pt; outline: 0; }
QListWidget#nav::item { padding: 11px 14px; border-left: 3px solid transparent; }
QListWidget#nav::item:selected { background: #17535f; color: white; border-left: 3px solid #4fc1d0; }
QListWidget#nav::item:hover { background: #154a55; }
QFrame#header { background: #0b2f37; }
QLabel#title { color: white; font-size: 14pt; font-weight: 600; }
QLabel#sub { color: #9fc3c9; }
QLabel#h1 { font-size: 15pt; font-weight: 600; color: #0f3b45; }
QLabel#lead { color: #4b5d60; }
QFrame#card { background: white; border: 1px solid #dfe6e8; border-radius: 8px; }
QPushButton#primary { background: #1d7f8f; color: white; border: none; border-radius: 5px; padding: 8px 18px;
                      font-weight: 600; }
QPushButton#primary:hover { background: #16707e; }
QPushButton#primary:disabled { background: #9db9be; }
QPushButton#update { background: #f2b134; color: #2b2100; border: none; border-radius: 4px; padding: 5px 12px;
                     font-weight: 600; }
QPlainTextEdit#log { background: #0e1c20; color: #d6e4e6; font-family: Consolas, Menlo, monospace; font-size: 9pt;
                     border-radius: 6px; }
"""


class Shim:
    """Pengganti iface QGIS yang dipakai modul Seranta (Navigator, data jalan offline, Beranda)."""

    def __init__(self, win):
        self.win = win

    def mainWindow(self):              # noqa: N802 - nama API QGIS
        return self.win

    def mapCanvas(self):               # noqa: N802
        return self.win.map.canvas

    def messageBar(self):              # noqa: N802
        return self.win.bar

    def setActiveLayer(self, lyr):     # noqa: N802
        self.win.map.view.setCurrentLayer(lyr)
        return True

    def activeLayer(self):             # noqa: N802
        return self.win.map.view.currentLayer()

    def zoomToActiveLayer(self):       # noqa: N802
        lyr = self.activeLayer()
        if lyr is not None:
            self.win.map.zoom_to([lyr])

    def addDockWidget(self, area, dock):   # noqa: N802
        self.win.map.addDockWidget(area, dock)


# ------------------------------------------------------------------ halaman
def _page(title, lead=""):
    w = QWidget()
    w.setObjectName("page")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(26, 20, 26, 20)
    t = QLabel(title)
    t.setObjectName("h1")
    lay.addWidget(t)
    if lead:
        ld = QLabel(lead)
        ld.setObjectName("lead")
        ld.setWordWrap(True)
        lay.addWidget(ld)
    return w, lay


def _card():
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 14, 16, 14)
    return f, lay


class ToolPage(QWidget):
    """Formulir alat + Jalankan + kemajuan + log + kartu hasil."""

    def __init__(self, win, alg_id, title, lead):
        super().__init__()
        self.win, self.alg_id, self.title = win, alg_id, title
        self.run = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(sc)
        page, lay = _page(title, lead)
        sc.setWidget(page)
        alg = QgsApplication.processingRegistry().algorithmById(alg_id)
        card, cl = _card()
        self.form = AlgForm(alg)
        cl.addWidget(self.form)
        row = QHBoxLayout()
        self.go = QPushButton("Jalankan")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.start)
        self.stop = QPushButton("Batal")
        self.stop.setEnabled(False)
        self.stop.clicked.connect(self.cancel)
        rst = QPushButton("Kembalikan nilai bawaan")
        rst.clicked.connect(self.reset)
        row.addWidget(self.go)
        row.addWidget(self.stop)
        row.addStretch(1)
        row.addWidget(rst)
        cl.addLayout(row)
        lay.addWidget(card)
        self.prog = QProgressBar()
        self.prog.setTextVisible(True)
        self.prog.hide()
        lay.addWidget(self.prog)
        self.result, rl = _card()
        self.res_lab = QLabel()
        self.res_lab.setWordWrap(True)
        self.res_lab.setTextFormat(_q("TextFormat", "RichText"))
        rl.addWidget(self.res_lab)
        rb = QHBoxLayout()
        self.b_rep = QPushButton("Buka laporan")
        self.b_rep.clicked.connect(self.open_report)
        self.b_dir = QPushButton("Buka folder hasil")
        self.b_dir.clicked.connect(self.open_dir)
        self.b_map = QPushButton("Lihat di peta")
        self.b_map.clicked.connect(lambda: self.win.go("map"))
        for b in (self.b_rep, self.b_dir, self.b_map):
            rb.addWidget(b)
        rb.addStretch(1)
        rl.addLayout(rb)
        self.result.hide()
        lay.addWidget(self.result)
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(220)
        lay.addWidget(self.log, 1)
        self.last = {}

    def set_folder(self, path):
        for k in ("OUTDIR", "FOLDER"):
            self.form.set_value(k, path)

    def reset(self):
        self.form.reset()
        alg = QgsApplication.processingRegistry().algorithmById(self.alg_id)
        lay = self.form.parentWidget().layout()
        idx = lay.indexOf(self.form)
        self.form.setParent(None)
        self.form = AlgForm(alg)
        lay.insertWidget(idx, self.form)

    def _log(self, kind, text):
        col = {"err": "#ff8a80", "warn": "#ffd166", "step": "#7fd3df", "debug": "#7d8f92"}.get(kind, "#d6e4e6")
        self.log.appendHtml("<span style='color:%s'>%s</span>" % (col, html.escape(text).replace("\n", "<br>")))

    def start(self):
        params = self.form.values()
        self.form.save()
        self.log.clear()
        self.result.hide()
        try:
            self.run = Run(self.alg_id, params)
            self.run.feedback.line.connect(self._log)
            self.run.feedback.progressChanged.connect(lambda v: self.prog.setValue(int(v)))
            self.run.done.connect(self.finished)
            self.run.start()
        except Exception as e:
            QMessageBox.warning(self, "Seranta", "Belum bisa dijalankan:\n%s" % e)
            return
        self.prog.setValue(0)
        self.prog.show()
        self.go.setEnabled(False)
        self.stop.setEnabled(True)
        self._log("step", "Menjalankan %s ..." % self.title)

    def cancel(self):
        if self.run:
            self.run.cancel()
            self._log("warn", "Dibatalkan oleh pengguna; menunggu langkah yang sedang berjalan selesai ...")

    def finished(self, ok, res):
        self.go.setEnabled(True)
        self.stop.setEnabled(False)
        self.prog.hide()
        self.last = res
        reps = res.get("_laporan") or []
        folder = res.get("OUTDIR") or (self.run.params.get("OUTDIR") or self.run.params.get("FOLDER") or "")
        self.last["_folder"] = folder
        n_lyr = len(self.run.layers) if self.run else 0
        if ok:
            msg = "<b style='color:#1d7f8f'>Selesai</b> dalam %s detik. %d laporan, %d layer dimuat ke peta." % (
                res.get("_detik"), len(reps), n_lyr)
            self.win.bar.pushSuccess("Seranta", "%s selesai" % self.title)
        else:
            msg = "<b style='color:#b3261e'>Gagal / dibatalkan</b> - lihat log di bawah."
        self.res_lab.setText(msg)
        self.b_rep.setEnabled(bool(reps))
        self.b_dir.setEnabled(bool(folder) and os.path.isdir(str(folder)))
        self.b_map.setEnabled(n_lyr > 0)
        self.result.show()
        self.win.history_add(self.title, folder, ok, res.get("_detik"), reps[0] if reps else "")
        if ok and n_lyr:
            self.win.map.after_run(self.run.layers)

    def open_report(self):
        reps = self.last.get("_laporan") or []
        if reps:
            QDesktopServices.openUrl(QUrl.fromLocalFile(reps[0]))

    def open_dir(self):
        f = self.last.get("_folder")
        if f:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))


class MapPage(QMainWindow):
    """Peta: kanvas + panel layer + Navigator temuan (modul yang sama dengan plugin)."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.canvas = QgsMapCanvas()
        self.canvas.setCanvasColor(_q("GlobalColor", "white"))
        self.setCentralWidget(self.canvas)
        proj = QgsProject.instance()
        self.bridge = QgsLayerTreeMapCanvasBridge(proj.layerTreeRoot(), self.canvas)
        model = QgsLayerTreeModel(proj.layerTreeRoot(), self)   # parent wajib: tanpa itu model dibuang GC -> panel kosong
        self.model = model
        for flag in ("AllowNodeChangeVisibility", "AllowNodeReorder", "ShowLegend", "AllowNodeRename"):
            f = getattr(QgsLayerTreeModel, flag, None) or getattr(getattr(QgsLayerTreeModel, "Flag", object), flag, None)
            if f is not None:
                model.setFlag(f)
        self.view = QgsLayerTreeView()
        self.view.setModel(model)
        dock = QDockWidget("Layer")
        dock.setObjectName("layers")
        dock.setWidget(self.view)
        self.addDockWidget(_q("DockWidgetArea", "LeftDockWidgetArea"), dock)
        self.t_pan = QgsMapToolPan(self.canvas)
        self.t_zin = QgsMapToolZoom(self.canvas, False)
        self.t_zout = QgsMapToolZoom(self.canvas, True)
        self.canvas.setMapTool(self.t_pan)
        tb = QToolBar("Peta")
        tb.setIconSize(QSize(20, 20))
        self.addToolBar(tb)

        def act(icon, text, fn):
            a = QAction(QgsApplication.getThemeIcon(icon), text, self)
            a.triggered.connect(fn)
            tb.addAction(a)
            return a
        act("/mActionPan.svg", "Geser", lambda: self.canvas.setMapTool(self.t_pan))
        act("/mActionZoomIn.svg", "Perbesar", lambda: self.canvas.setMapTool(self.t_zin))
        act("/mActionZoomOut.svg", "Perkecil", lambda: self.canvas.setMapTool(self.t_zout))
        act("/mActionZoomFullExtent.svg", "Semua layer", self.zoom_all)
        tb.addSeparator()
        act("/mActionAddOgrLayer.svg", "Tambah data (KMZ, SHP, GPKG, CSV ...)", self.add_data)
        act("/mActionAddXyzLayer.svg", "Peta dasar (satelit / OSM)", self.toggle_basemap)
        act("/mActionRemoveLayer.svg", "Bersihkan peta", self.clear)
        self.nav = None
        try:
            from seranta.qc_navigator import QcNavigator
            self.nav = QcNavigator(win.shim, self)
            self.addDockWidget(_q("DockWidgetArea", "RightDockWidgetArea"), self.nav)
        except Exception as e:
            _log.note(e, "navigator")

    def zoom_to(self, layers):
        from qgis.core import QgsCoordinateTransform, QgsRectangle
        ext = None
        dst = self.canvas.mapSettings().destinationCrs()
        for lyr in layers:
            try:
                e = lyr.extent()
                if e.isNull():
                    continue
                if lyr.crs() != dst and dst.isValid():
                    e = QgsCoordinateTransform(lyr.crs(), dst, QgsProject.instance()).transformBoundingBox(e)
                if ext is None:
                    ext = QgsRectangle(e)
                else:
                    ext.combineExtentWith(e)
            except Exception as _e:
                _log.note(_e)
        if ext is not None and (ext.width() > 0 or ext.height() > 0):
            ext.scale(1.1)
            self.canvas.setExtent(ext)
            self.canvas.refresh()

    def zoom_all(self):
        self.zoom_to([lyr for lyr in QgsProject.instance().mapLayers().values() if lyr.providerType() != "wms"])

    def ensure_basemap(self):
        try:
            from seranta import basemap
            ms = self.canvas.mapSettings()
            basemap.ensure(None, ms.extent(), ms.destinationCrs())
        except Exception as e:
            _log.note(e, "basemap")

    def after_run(self, layers):
        proj = QgsProject.instance()
        if not proj.crs().isValid() or proj.crs().authid() in ("", "EPSG:4326"):
            from qgis.core import QgsCoordinateReferenceSystem
            proj.setCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        self.canvas.setDestinationCrs(proj.crs())
        self.zoom_to([lyr for lyr in layers if lyr.isValid()])
        self.ensure_basemap()
        if self.nav is not None:
            try:
                self.nav.refresh()
            except Exception as e:
                _log.note(e)

    def toggle_basemap(self):
        try:
            from seranta import basemap
            basemap.set_choice("osm" if basemap.choice() == "sat" else "sat")
        except Exception as e:
            _log.note(e)
        self.ensure_basemap()

    def add_data(self):
        st = QgsSettings()
        fs = QFileDialog.getOpenFileNames(self, "Tambah data", st.value("seranta_app/last_dir", ""),
                                          "Data GIS (*.kmz *.kml *.shp *.gpkg *.geojson *.csv *.tif);;Semua (*.*)")[0]
        from qgis.core import QgsRasterLayer, QgsVectorLayer
        added = []
        for f in fs:
            lyr = QgsRasterLayer(f, os.path.basename(f)) if f.lower().endswith(".tif") else \
                QgsVectorLayer(f, os.path.splitext(os.path.basename(f))[0], "ogr")
            if lyr.isValid():
                QgsProject.instance().addMapLayer(lyr)
                added.append(lyr)
        if fs:
            st.setValue("seranta_app/last_dir", os.path.dirname(fs[0]))
        if added:
            self.after_run(added)

    def clear(self):
        if QMessageBox.question(self, "Seranta", "Kosongkan peta? (berkas hasil QC tidak dihapus)") == \
                getattr(getattr(QMessageBox, "StandardButton", QMessageBox), "Yes"):
            QgsProject.instance().removeAllMapLayers()
            QgsProject.instance().layerTreeRoot().removeAllChildren()
            if self.nav is not None:
                self.nav.refresh()


class HistoryPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        page, lay = _page("Riwayat", "Pemeriksaan yang pernah dijalankan di aplikasi ini. Klik dua kali untuk membuka "
                                     "laporannya.")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.t = QTableWidget(0, 5)
        self.t.setHorizontalHeaderLabels(["Waktu", "Alat", "Folder", "Hasil", "Detik"])
        self.t.horizontalHeader().setSectionResizeMode(2, getattr(getattr(QHeaderView, "ResizeMode", QHeaderView),
                                                                  "Stretch"))
        self.t.setEditTriggers(getattr(getattr(QAbstractItemView, "EditTrigger", QAbstractItemView), "NoEditTriggers"))
        self.t.setSelectionBehavior(getattr(getattr(QAbstractItemView, "SelectionBehavior", QAbstractItemView),
                                            "SelectRows"))
        self.t.cellDoubleClicked.connect(self.open)
        lay.addWidget(self.t, 1)
        self.refresh()

    def items(self):
        try:
            return json.loads(QgsSettings().value("seranta_app/history", "[]") or "[]")
        except ValueError:
            return []

    def refresh(self):
        its = self.items()
        self.t.setRowCount(len(its))
        for r, it in enumerate(its):
            for c, v in enumerate((it.get("t"), it.get("alat"), it.get("folder"), "OK" if it.get("ok") else "GAGAL",
                                   str(it.get("detik", "")))):
                self.t.setItem(r, c, QTableWidgetItem(str(v or "")))

    def open(self, row, col):
        its = self.items()
        if row < len(its):
            p = its[row].get("laporan") if col != 2 else its[row].get("folder")
            p = p or its[row].get("folder")
            if p and os.path.exists(p):
                QDesktopServices.openUrl(QUrl.fromLocalFile(p))


class UpdatePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.info = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        page, lay = _page("Pembaruan", "Seranta memeriksa rilis resmi terbaru. Setiap pembaruan diperiksa SHA-256 dan "
                                       "tanda tangan digital pembuat sebelum dipasang; versi sebelumnya disimpan untuk "
                                       "dikembalikan.")
        outer.addWidget(page)
        card, cl = _card()
        self.lab = QLabel()
        self.lab.setWordWrap(True)
        self.lab.setTextFormat(_q("TextFormat", "RichText"))
        self.lab.setOpenExternalLinks(True)
        cl.addWidget(self.lab)
        row = QHBoxLayout()
        self.b_check = QPushButton("Periksa sekarang")
        self.b_check.clicked.connect(lambda: self.check(quiet=False))
        self.b_apply = QPushButton("Perbarui sekarang")
        self.b_apply.setObjectName("primary")
        self.b_apply.clicked.connect(self.apply)
        self.b_back = QPushButton("Kembalikan versi sebelumnya")
        self.b_back.clicked.connect(self.rollback)
        b_site = QPushButton("Situs Seranta")
        b_site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(updater.SITE)))
        for b in (self.b_check, self.b_apply, self.b_back):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(b_site)
        cl.addLayout(row)
        lay.addWidget(card)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        lay.addWidget(self.notes, 1)
        self.render()

    def render(self):
        from seranta.buat_input_desain import __version__, integrity_status
        inst = M.installed()
        i = self.info
        txt = "<b>Terpasang:</b> Seranta %s<br><b>Keaslian:</b> %s<br>" % (__version__, html.escape(
            integrity_status(en=False)))
        if i:
            txt += "<b>Rilis terbaru:</b> %s (dicek %s) - %s" % (
                i["terbaru"], i["dicek"], "<b style='color:#b26a00'>ada versi baru</b>" if i["lebih_baru"]
                else "<span style='color:#1d7f8f'>sudah versi terbaru</span>")
        if not inst:
            txt += ("<br><i>Mode pengembangan (dijalankan dari folder sumber): pembaruan otomatis hanya untuk "
                    "aplikasi yang dipasang dengan pemasang Seranta.</i>")
        self.lab.setText(txt)
        self.b_apply.setEnabled(bool(inst and i and i["lebih_baru"]))
        self.b_back.setEnabled(bool(inst and updater.can_rollback(M.HOME_DIR)))
        if i and i.get("catatan"):
            self.notes.setMarkdown(i["catatan"]) if hasattr(self.notes, "setMarkdown") else \
                self.notes.setPlainText(i["catatan"])

    def check(self, quiet=True):
        st = QgsSettings()
        try:
            self.info = updater.check()
            st.setValue("seranta_app/update_checked", str(time.time()))
        except Exception as e:
            if not quiet:
                QMessageBox.warning(self, "Seranta", "Tidak bisa memeriksa pembaruan (cek internet/proxy):\n%s" % e)
            return
        self.render()
        self.win.show_update(self.info)

    def apply(self):
        if not self.info:
            return
        yes = getattr(getattr(QMessageBox, "StandardButton", QMessageBox), "Yes")
        if QMessageBox.question(self, "Seranta", "Pasang Seranta %s sekarang? Aplikasi akan dimulai ulang." %
                                self.info["terbaru"]) != yes:
            return
        QgsApplication.setOverrideCursor(_q("CursorShape", "WaitCursor"))
        try:
            ver = updater.apply(self.info, M.HOME_DIR, lambda t: self.win.bar.pushInfo("Pembaruan", t))
        except Exception as e:
            QgsApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Seranta", "Pembaruan dibatalkan, versi sekarang tetap dipakai:\n%s" % e)
            return
        QgsApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Seranta", "Seranta %s terpasang (tanda tangan ASLI). Aplikasi dimulai ulang."
                                % ver)
        updater.restart(M.HOME_DIR)

    def rollback(self):
        yes = getattr(getattr(QMessageBox, "StandardButton", QMessageBox), "Yes")
        if QMessageBox.question(self, "Seranta", "Kembalikan versi sebelumnya dan mulai ulang?") != yes:
            return
        try:
            updater.rollback(M.HOME_DIR)
        except OSError as e:
            QMessageBox.critical(self, "Seranta", "Gagal: %s" % e)
            return
        updater.restart(M.HOME_DIR)


class AboutPage(QWidget):
    def __init__(self):
        super().__init__()
        from seranta.buat_input_desain import __version__, __author__, integrity_status
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        page, lay = _page("Tentang Seranta")
        outer.addWidget(page)
        card, cl = _card()
        lab = QLabel(
            "<b>Seranta&trade; - FTTH Design Assistant</b> v%s<br>Pembuat: %s<br>Keaslian: %s<br><br>"
            "Aplikasi QC survey FTTH/GPON satu folder: cek &amp; perbaiki HPDB, Survey QC lengkap (HP-tiang, bentang, "
            "boundary, duplikat, BAKP, rel/tol, 1 PIC), laporan HTML/Word, remarks dan input auto-design.<br><br>"
            "Mesin GIS: pustaka QGIS (GDAL/PROJ) - dipakai di belakang layar. Data jalan &copy; OpenStreetMap "
            "contributors (ODbL).<br>Lisensi GNU GPL v3 atau lebih baru dengan ketentuan bagian 7 (nama pembuat "
            "dipertahankan; versi ubahan wajib berganti nama). Rilis resmi ditandatangani digital; sidik kunci "
            "<b>92C4-D078-D1FC-1C5B</b>." % (__version__, __author__, html.escape(integrity_status(en=False))))
        lab.setWordWrap(True)
        lab.setTextFormat(_q("TextFormat", "RichText"))
        cl.addWidget(lab)
        lay.addWidget(card)
        lay.addStretch(1)


# ------------------------------------------------------------------ jendela utama
class MainWindow(QMainWindow):
    # 3.15.29: Cek HPDB sudah satu paket di Survey QC (halaman terpisah tidak ditampilkan lagi)
    PAGES = [("home", "Beranda"), ("qc", "1. Survey QC"),
             ("map", "2. Peta & Temuan"), ("hist", "Riwayat"), ("upd", "Pembaruan"), ("about", "Tentang")]

    def __init__(self, update_check=True, imported=None):
        super().__init__()
        from seranta.buat_input_desain import __version__
        self.setWindowTitle("Seranta %s" % __version__)
        self.setWindowIcon(QIcon(os.path.join(PKG, "icon.png")))
        self.setStyleSheet(STYLE)
        self.resize(1320, 840)
        self.shim = Shim(self)
        root = QWidget()
        rl = QVBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        # kepala
        head = QFrame()
        head.setObjectName("header")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 10, 16, 10)
        logo = QLabel()
        logo.setPixmap(QIcon(os.path.join(PKG, "icon.png")).pixmap(34, 34))
        hl.addWidget(logo)
        tt = QVBoxLayout()
        a = QLabel("Seranta")
        a.setObjectName("title")
        b = QLabel("FTTH Design Assistant  -  v%s" % __version__)
        b.setObjectName("sub")
        tt.addWidget(a)
        tt.addWidget(b)
        hl.addLayout(tt)
        hl.addStretch(1)
        self.upd_btn = QPushButton()
        self.upd_btn.setObjectName("update")
        self.upd_btn.hide()
        self.upd_btn.clicked.connect(lambda: self.go("upd"))
        hl.addWidget(self.upd_btn)
        rl.addWidget(head)
        self.bar = QgsMessageBar()
        rl.addWidget(self.bar)
        body = QHBoxLayout()
        body.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        fm = self.nav.fontMetrics()
        tw = fm.horizontalAdvance("3. Peta & Temuan") if hasattr(fm, "horizontalAdvance") else fm.width("3. Peta & Temuan")
        self.nav.setFixedWidth(int(tw * 1.25) + 70)
        self.stack = QStackedWidget()
        body.addWidget(self.nav)
        body.addWidget(self.stack, 1)
        rl.addLayout(body, 1)
        self.setCentralWidget(root)
        # halaman
        self.map = MapPage(self)
        self.pages = {
            "hpdb": ToolPage(self, ALG_HPDB, "Cek & Perbaiki HPDB",
                             "Detik per cluster, tanpa KMZ: header & isian wajib sesuai template HP MANAGEMENT, "
                             "tulisan wilayah identik FINDIM, ID di OLT CLUSTER. Menulis HPDB sesuai template ke "
                             "subfolder _HPDB_SESUAI_TEMPLATE (berkas asli vendor tidak diubah)."),
            "qc": ToolPage(self, ALG_QC, "Survey QC & Design Input",
                           "Pilih folder survey (HPDB + KMZ) atau folder induk berisi banyak cluster. Hasil: laporan "
                           "HTML/Word, REMARKS, layer temuan per kategori dan input auto-design (HP, POLE, ROADS)."),
            "map": self.map,
            "hist": HistoryPage(self),
            "upd": UpdatePage(self),
            "about": AboutPage(),
        }
        self.pages["home"] = self._home()
        for key, label in self.PAGES:
            it = QListWidgetItem(label)
            it.setData(_q("ItemDataRole", "UserRole"), key)
            it.setSizeHint(QSize(200, 42))
            self.nav.addItem(it)
            self.stack.addWidget(self.pages[key])
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)
        self.statusBar().showMessage("Siap. Mesin analisis Seranta %s (sama dengan plugin QGIS)." % __version__)
        if imported:
            self.bar.pushInfo("Seranta", "Pengaturan dari QGIS dibawa: folder referensi, template HPDB, peta dasar.")
        if update_check:
            QTimer.singleShot(4000, self._auto_check)
        try:        # 3.15.49: cache Funnel/Design Lite disiapkan di latar belakang -> Survey QC pertama tidak menunggu
            from seranta import data_jalan_ui as _dj_ref
            QTimer.singleShot(6000, lambda: _dj_ref.siapkan_referensi(self.shim))
        except Exception as e_ref:      # noqa: BLE001
            print("siapkan referensi:", e_ref)

    def _home(self):
        """Beranda plugin (status data referensi + langkah kerja) disematkan sebagai halaman."""
        try:
            from seranta.beranda import Beranda
            from seranta.buat_input_desain import __version__, integrity_status
            from seranta import data_jalan_ui
            b = Beranda(self, __version__, integrity_status(en=False), {
                "survey": lambda: self.go("qc"), "hpdb": lambda: self.go("hpdb"), "nav": lambda: self.go("map"),
                "roads": lambda: data_jalan_ui.dialog(self.shim), "about": lambda: self.go("about"),
                "desktop": self._make_icon})
            b.setWindowFlags(_q("WindowType", "Widget"))
            b.accept = lambda: None
            b.reject = lambda: None
            for btn in b.findChildren(QPushButton):
                if btn.text() == "Tutup":
                    btn.hide()
                if "Aplikasi Seranta" in btn.text():
                    btn.setText("Buat ulang ikon aplikasi")
            if b.layout() is not None:
                b.layout().addStretch(1)
                b.setMaximumWidth(1100)
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setWidget(b)
            return sc
        except Exception as e:
            _log.note(e, "beranda")
            w, _l = _page("Beranda")
            return w

    def _make_icon(self):
        from seranta.app import install
        try:
            meta = install.install(M.HOME_DIR if M.installed() else None,
                                   copy_from=None if M.installed() else PKG)
            self.bar.pushSuccess("Seranta", "Ikon aplikasi dibuat: %s" % ", ".join(meta["berkas"][-2:]))
        except Exception as e:
            QMessageBox.warning(self, "Seranta", "Gagal membuat ikon: %s" % e)

    def go(self, key):
        for i in range(self.nav.count()):
            if self.nav.item(i).data(_q("ItemDataRole", "UserRole")) == key:
                self.nav.setCurrentRow(i)
                return

    def history_add(self, alat, folder, ok, detik, laporan):
        st = QgsSettings()
        try:
            its = json.loads(st.value("seranta_app/history", "[]") or "[]")
        except ValueError:
            its = []
        its.insert(0, {"t": time.strftime("%Y-%m-%d %H:%M"), "alat": alat, "folder": str(folder or ""),
                       "ok": bool(ok), "detik": detik, "laporan": laporan})
        st.setValue("seranta_app/history", json.dumps(its[:200]))
        self.pages["hist"].refresh()

    def _auto_check(self):
        st = QgsSettings()
        if str(st.value("seranta_app/auto_update_check", "true")).lower() not in ("true", "1"):
            return
        try:
            last = float(st.value("seranta_app/update_checked", "0") or 0)
        except ValueError:
            last = 0
        if time.time() - last < 20 * 3600:
            return
        self.pages["upd"].check(quiet=True)

    def show_update(self, info):
        if info and info.get("lebih_baru"):
            self.upd_btn.setText("Versi baru %s tersedia - perbarui" % info["terbaru"])
            self.upd_btn.show()
            self.bar.pushInfo("Seranta", "Seranta %s tersedia. Buka menu Pembaruan." % info["terbaru"])
        else:
            self.upd_btn.hide()

    def closeEvent(self, e):          # noqa: N802
        busy = [p for p in (self.pages["hpdb"], self.pages["qc"]) if p.run and not p.go.isEnabled()]
        if busy:
            yes = getattr(getattr(QMessageBox, "StandardButton", QMessageBox), "Yes")
            if QMessageBox.question(self, "Seranta", "Pemeriksaan masih berjalan. Tutup juga?") != yes:
                e.ignore()
                return
            for p in busy:
                p.cancel()
        e.accept()
