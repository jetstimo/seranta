# -*- coding: utf-8 -*-
# Seranta - standalone application: algorithm forms and runs (same Processing algorithms as the plugin)
# Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
"""Formulir dari definisi parameter algoritma (nilai bawaan sama dengan dialog QGIS) dan menjalankan algoritma lewat
QgsProcessingAlgRunnerTask - jalur yang sama dengan dialog Processing QGIS (algoritma berjalan di latar belakang,
postProcess di utas utama), lalu layer hasil dimuat dengan post-processor (gaya) yang sama."""
import os
import time

from qgis.core import (QgsApplication, QgsProcessingAlgRunnerTask, QgsProcessingContext, QgsProcessingFeedback,
                       QgsProcessingParameterDefinition, QgsProcessingUtils, QgsProject, QgsSettings, QgsVectorLayer)
from qgis.PyQt.QtCore import pyqtSignal, QObject
from qgis.PyQt.QtWidgets import (QSizePolicy, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
                                 QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QToolButton, QVBoxLayout,
                                 QWidget)

from seranta import _log

ADV = getattr(getattr(QgsProcessingParameterDefinition, "Flag", QgsProcessingParameterDefinition), "FlagAdvanced",
              None)
if ADV is None:
    from qgis.core import Qgis
    ADV = Qgis.ProcessingParameterFlag.Advanced
HIDDEN = getattr(getattr(QgsProcessingParameterDefinition, "Flag", QgsProcessingParameterDefinition), "FlagHidden",
                 None)
if HIDDEN is None:
    from qgis.core import Qgis
    HIDDEN = Qgis.ProcessingParameterFlag.Hidden


def _is_folder(p):
    try:
        from seranta.buat_input_desain import FOLDER_BEHAVIOR
        return p.behavior() == FOLDER_BEHAVIOR
    except Exception as _e:
        _log.note(_e)
        return False


class PathEdit(QWidget):
    def __init__(self, folder, flt="", parent=None):
        super().__init__(parent)
        self.folder, self.flt = folder, flt
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.ed = QLineEdit()
        self.ed.setPlaceholderText("pilih folder..." if folder else "pilih berkas... (kosong = otomatis)")
        b = QToolButton()
        b.setText("...")
        b.clicked.connect(self.browse)
        lay.addWidget(self.ed, 1)
        lay.addWidget(b)

    def browse(self):
        start = self.ed.text() or QgsSettings().value("seranta_app/last_dir", "")
        if self.folder:
            p = QFileDialog.getExistingDirectory(self, "Pilih folder", start)
        else:
            p = QFileDialog.getOpenFileName(self, "Pilih berkas", start, self.flt or "Semua berkas (*.*)")[0]
        if p:
            self.ed.setText(os.path.normpath(p))
            QgsSettings().setValue("seranta_app/last_dir", os.path.dirname(p) if not self.folder else p)

    def value(self):
        return self.ed.text().strip()

    def setValue(self, v):
        self.ed.setText(str(v or ""))


LABELS = {      # label isian utama berbahasa Indonesia (isian lanjutan memakai deskripsi algoritma)
    "buat_input_desain_apd/OUTDIR": "Folder survey (spreadsheet homepass + KMZ), atau folder induk berisi banyak cluster",
    "buat_input_desain_apd/ARCHIVE": "ATAU arsip survey (.zip / .rar / .7z) - diekstrak otomatis di sebelah arsip",
    "cek_perbaiki_hpdb/FOLDER": "Folder cluster, atau folder induk berisi banyak cluster",
    "cek_perbaiki_hpdb/REF": "Folder data referensi berisi FINDIM (diingat dari Survey QC)",
    "cek_perbaiki_hpdb/TEMPLATE": "Template HPDB (HP MANAGEMENT + daftar wilayah resmi; kosong = cari di folder referensi)",
    "cek_perbaiki_hpdb/FIX": "Tulis juga HPDB yang sudah diperbaiki sesuai template (berkas asli tidak diubah)",
    "cek_perbaiki_hpdb/OUT": "Folder hasil (kosong = subfolder _HPDB_SESUAI_TEMPLATE)",
    "cek_perbaiki_hpdb/OPEN": "Buka laporan setelah selesai",
}


class AlgForm(QWidget):
    """Isian utama di atas; isian 'Lanjutan' di kotak yang bisa dibuka (nilai bawaan dari algoritma)."""

    def __init__(self, alg, parent=None):
        super().__init__(parent)
        self.alg = alg
        self.w = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        main = QFormLayout()
        self.adv_box = QGroupBox("Pengaturan lanjutan (nilai bawaan sudah aman)")
        self.adv_box.setCheckable(True)
        self.adv_box.setChecked(False)
        box_lay = QVBoxLayout(self.adv_box)
        self.adv_w = QWidget()                 # satu widget: disembunyikan utuh (jarak baris ikut hilang)
        box_lay.addWidget(self.adv_w)
        adv = QFormLayout(self.adv_w)
        adv.setContentsMargins(0, 0, 0, 0)
        self.adv_inner = []
        for p in alg.parameterDefinitions():
            if p.flags() & HIDDEN:
                continue
            w = self._widget(p)
            if w is None:
                continue
            self.w[p.name()] = (p, w)
            lab = QLabel(LABELS.get("%s/%s" % (alg.name(), p.name()), p.description()))
            lab.setWordWrap(True)
            lab.setToolTip(p.description())
            if p.flags() & ADV:
                adv.addRow(lab, w)
                self.adv_inner += [lab, w]
            else:
                main.addRow(lab, w)
        lay.addLayout(main)
        lay.addWidget(self.adv_box)
        sp = getattr(QSizePolicy, "Policy", QSizePolicy)
        self.adv_box.setSizePolicy(sp.Preferred, sp.Maximum)    # tertutup: tidak menyisakan ruang kosong
        self.setSizePolicy(sp.Preferred, sp.Maximum)
        self.adv_box.toggled.connect(self._adv_vis)
        self._adv_vis(False)
        self.load()

    def _adv_vis(self, on):
        self.adv_w.setVisible(on)

    def _widget(self, p):
        t = p.type()
        d = p.defaultValue()
        if t == "file":
            w = PathEdit(_is_folder(p), getattr(p, "fileFilter", lambda: "")() or "")
            if d:
                w.setValue(d)
            return w
        if t == "enum":
            w = QComboBox()
            w.addItems([str(o) for o in p.options()])
            try:
                w.setCurrentIndex(int(d or 0))
            except (TypeError, ValueError):
                w.setCurrentIndex(0)
            return w
        if t == "boolean":
            w = QCheckBox()
            w.setChecked(bool(d))
            return w
        if t == "number":
            from qgis.core import QgsProcessingParameterNumber
            dbl = p.dataType() != getattr(getattr(QgsProcessingParameterNumber, "Type", QgsProcessingParameterNumber),
                                          "Integer", 0)
            w = QDoubleSpinBox() if dbl else QSpinBox()
            if dbl:
                w.setDecimals(2)
            w.setRange(p.minimum() if p.minimum() > -1e12 else -1e9, p.maximum() if p.maximum() < 1e12 else 1e9)
            if d is not None:
                w.setValue(float(d) if dbl else int(d))
            return w
        w = QLineEdit()
        if d is not None:
            w.setText(str(d))
        return w

    @staticmethod
    def _get(w):
        if isinstance(w, PathEdit):
            return w.value()
        if isinstance(w, QComboBox):
            return w.currentIndex()
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            return w.value()
        return w.text()

    @staticmethod
    def _set(w, v):
        if v is None:
            return
        if isinstance(w, PathEdit):
            w.setValue(v)
        elif isinstance(w, QComboBox):
            w.setCurrentIndex(int(v))
        elif isinstance(w, QCheckBox):
            w.setChecked(str(v).lower() in ("true", "1"))
        elif isinstance(w, QDoubleSpinBox):
            w.setValue(float(v))
        elif isinstance(w, QSpinBox):
            w.setValue(int(float(v)))
        else:
            w.setText(str(v))

    def _key(self, name):
        return "seranta_app/form/%s/%s" % (self.alg.id().replace(":", "_"), name)

    def load(self):
        st = QgsSettings()
        for name, (p, w) in self.w.items():
            v = st.value(self._key(name))
            if v not in (None, ""):
                try:
                    self._set(w, v)
                except (TypeError, ValueError) as _e:
                    _log.note(_e)

    def save(self):
        st = QgsSettings()
        for name, (p, w) in self.w.items():
            st.setValue(self._key(name), self._get(w))

    def reset(self):
        st = QgsSettings()
        for name in self.w:
            st.remove(self._key(name))

    def values(self):
        out = {}
        for name, (p, w) in self.w.items():
            v = self._get(w)
            if v == "" and p.flags() & getattr(getattr(QgsProcessingParameterDefinition, "Flag",
                                                       QgsProcessingParameterDefinition), "FlagOptional", 8):
                continue
            out[name] = v
        return out

    def set_value(self, name, v):
        if name in self.w:
            self._set(self.w[name][1], v)


class Feedback(QgsProcessingFeedback):
    line = pyqtSignal(str, str)

    def pushInfo(self, t):
        self.line.emit("info", t)

    def pushCommandInfo(self, t):
        self.line.emit("info", t)

    def pushDebugInfo(self, t):
        self.line.emit("debug", t)

    def pushConsoleInfo(self, t):
        self.line.emit("debug", t)

    def pushWarning(self, t):
        self.line.emit("warn", t)

    def reportError(self, t, fatalError=False):
        self.line.emit("err", t)

    def setProgressText(self, t):
        self.line.emit("step", t)


class Run(QObject):
    """Satu kali jalan algoritma. Sinyal done(ok, hasil) di utas utama setelah postProcess & layer dimuat."""
    done = pyqtSignal(bool, dict)

    def __init__(self, alg_id, params, project=None):
        super().__init__()
        self.alg_id, self.params = alg_id, dict(params)
        self.project = project or QgsProject.instance()
        self.context = QgsProcessingContext()
        self.context.setProject(self.project)
        self.feedback = Feedback()
        self.t0 = time.time()
        self.task = None
        self.layers = []

    def start(self):
        alg = QgsApplication.processingRegistry().createAlgorithmById(self.alg_id)
        if alg is None:
            raise RuntimeError("Algoritma %s tidak ditemukan" % self.alg_id)
        ok, msg = alg.checkParameterValues(self.params, self.context)
        if not ok:
            raise ValueError(msg)
        self.task = QgsProcessingAlgRunnerTask(alg, self.params, self.context, self.feedback)
        self.task.executed.connect(self._executed)
        QgsApplication.taskManager().addTask(self.task)

    def cancel(self):
        self.feedback.cancel()

    def _executed(self, ok, results):
        res = dict(results or {})
        if ok:
            try:
                self.layers = load_layers(self.context, self.project, self.feedback)
            except Exception as e:
                self.feedback.reportError("Layer hasil tidak dimuat otomatis: %s" % e)
        res["_detik"] = round(time.time() - self.t0, 1)
        res["_laporan"] = find_reports(res, self.params, self.t0)
        self.done.emit(bool(ok), res)


def load_layers(context, project, feedback=None):
    """Seperti QGIS (handleAlgorithmResults): layer dari addLayerToLoadOnCompletion dimuat ke proyek, dikelompokkan,
    lalu post-processor algoritma (pewarnaan temuan/KMZ) dijalankan."""
    out = []
    root = project.layerTreeRoot()
    for path, det in context.layersToLoadOnCompletion().items():
        lyr = QgsProcessingUtils.mapLayerFromString(path, context)
        if lyr is None:
            lyr = QgsVectorLayer(path, det.name or os.path.basename(path), "ogr")
        if lyr is None or not lyr.isValid():
            continue
        if det.name:
            lyr.setName(det.name)
        grp_name = getattr(det, "groupName", "") or ""
        project.addMapLayer(lyr, not grp_name)
        if grp_name:
            g = root.findGroup(grp_name) or root.insertGroup(0, grp_name)
            g.addLayer(lyr)
        pp = det.postProcessor()
        if pp is not None:
            try:
                pp.postProcessLayer(lyr, context, feedback)
            except Exception as e:
                _log.note(e, "postProcessLayer")
        out.append(lyr)
    context.setLayersToLoadOnCompletion({})
    return out


def find_reports(results, params, t0):
    """Laporan HTML yang ditulis selama run (folder keluaran algoritma)."""
    roots = []
    for k in ("OUTDIR", "FOLDER", "OUT"):
        for v in (results.get(k), params.get(k)):
            if v and os.path.isdir(str(v)) and str(v) not in roots:
                roots.append(str(v))
    found = []
    for r in roots:
        base_depth = r.rstrip("\\/").count(os.sep)
        for dp, dn, fn in os.walk(r):
            if dp.count(os.sep) - base_depth > 3:
                dn[:] = []
                continue
            for f in fn:
                if f.lower().endswith(".html"):
                    p = os.path.join(dp, f)
                    try:
                        if os.path.getmtime(p) >= t0 - 2:
                            found.append(p)
                    except OSError:
                        continue
    found.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return found
