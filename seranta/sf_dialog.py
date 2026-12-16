# -*- coding: utf-8 -*-
"""3.15.50: jendela 'Tempel halaman Salesforce' - satu kode untuk plugin QGIS (qgis.PyQt) dan Simpul (qgis.PyQt dipetakan
ke PySide6 oleh simpul.kompat). Menyimpan halaman task (teks Ctrl+A, Ctrl+C) atau screenshot (Win+Shift+S) ke folder
Salesforce; mesin memakai hanya task yang Cluster ID Temporary-nya sama dengan cluster yang sedang diperiksa."""
import os
import tempfile

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QGuiApplication, QKeySequence
from qgis.PyQt.QtWidgets import (QAbstractItemView, QApplication, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                                 QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)
try:
    from qgis.PyQt.QtWidgets import QShortcut          # Qt5
except ImportError:
    from qgis.PyQt.QtGui import QShortcut              # Qt6 (Simpul/PySide6)

from . import _log
from . import salesforce as _sf
from . import sf_tempel as _st

_T = {
    "judul": ("Tempel halaman Salesforce", "Paste from Salesforce"),
    "cara": ("<b>Cara:</b> buka halaman task di Salesforce, lalu <b>Ctrl+A</b> dan <b>Ctrl+C</b> (paling tepat), atau ambil "
             "screenshot bagian detail task dengan <b>Win+Shift+S</b>. Kembali ke sini dan tekan <b>Ctrl+V</b> atau "
             "tombol Tempel. Ulangi untuk tiap cluster (1 PIC: tiap cluster saudara).<br>Seranta hanya memakai task yang "
             "<b>Cluster ID Temporary</b>-nya sama dengan cluster yang sedang diperiksa; tempelan cluster lain tidak "
             "ikut terbaca.",
             "<b>How:</b> open the task page in Salesforce and press <b>Ctrl+A</b> then <b>Ctrl+C</b> (most exact), or "
             "take a screenshot of the task details with <b>Win+Shift+S</b>. Come back here and press <b>Ctrl+V</b> or "
             "Paste. Repeat for each cluster (1 PIC: every sibling cluster).<br>Seranta only uses the task whose "
             "<b>Cluster ID Temporary</b> matches the cluster being checked; other clusters' pages are ignored."),
    "tempel": ("Tempel (Ctrl+V)", "Paste (Ctrl+V)"),
    "pilih": ("Pilih screenshot/berkas…", "Choose screenshots/files…"),
    "hapus": ("Hapus yang dipilih", "Remove selected"),
    "folder": ("Buka folder", "Open folder"),
    "tutup": ("Tutup", "Close"),
    "kosong": ("Papan klip kosong: salin halaman task atau ambil screenshot dulu.",
               "The clipboard is empty: copy the task page or take a screenshot first."),
    "kolom": (["Cluster ID", "Cluster Name", "Kota", "Kecamatan", "Kelurahan", "Cluster ID LMS", "Jumlah HP", "Sumber"],
              ["Cluster ID", "Cluster Name", "City", "District", "Sub-district", "Cluster ID LMS", "Homepass", "Source"]),
    "jumlah": ("%d task tersimpan di %s", "%d task(s) saved in %s"),
    "baca": ("Membaca…", "Reading…"),
}


def _e(cls, scope, name):
    """Enum Qt yang sama di PyQt5 (tak bercakupan) dan PyQt6/PySide6 (bercakupan)."""
    s = getattr(cls, scope, None)
    return getattr(s, name) if s is not None and hasattr(s, name) else getattr(cls, name)


def _t(k, en):
    return _T[k][1 if en else 0]


class SfDialog(QDialog):
    def __init__(self, parent, folder, cache_dir=None, en=False):
        super().__init__(parent)
        self.folder, self.cache_dir, self.en = folder, cache_dir, en
        os.makedirs(folder, exist_ok=True)
        self.setWindowTitle(_t("judul", en))
        self.resize(980, 560)
        v = QVBoxLayout(self)
        cara = QLabel(_t("cara", en))
        cara.setWordWrap(True)
        cara.setTextFormat(_e(Qt, "TextFormat", "RichText"))
        v.addWidget(cara)
        h = QHBoxLayout()
        for key, fn in (("tempel", self.tempel), ("pilih", self.pilih), ("hapus", self.hapus), ("folder", self.buka)):
            b = QPushButton(_t(key, en))
            b.clicked.connect(fn)
            h.addWidget(b)
            if key == "tempel":
                b.setDefault(True)
        h.addStretch(1)
        v.addLayout(h)
        self.pesan = QLabel("")
        self.pesan.setWordWrap(True)
        v.addWidget(self.pesan)
        kol = _t("kolom", en)
        self.tabel = QTableWidget(0, len(kol))
        self.tabel.setHorizontalHeaderLabels(kol)
        self.tabel.verticalHeader().hide()
        self.tabel.setEditTriggers(_e(QAbstractItemView, "EditTrigger", "NoEditTriggers"))
        self.tabel.setSelectionBehavior(_e(QAbstractItemView, "SelectionBehavior", "SelectRows"))
        self.tabel.horizontalHeader().setSectionResizeMode(1, _e(QHeaderView, "ResizeMode", "Stretch"))
        v.addWidget(self.tabel, 1)
        self.info = QLabel("")
        v.addWidget(self.info)
        b = QPushButton(_t("tutup", en))
        b.clicked.connect(self.accept)
        hb = QHBoxLayout()
        hb.addStretch(1)
        hb.addWidget(b)
        v.addLayout(hb)
        self._sc = QShortcut(QKeySequence(_e(QKeySequence, "StandardKey", "Paste")), self)
        self._sc.activated.connect(self.tempel)
        self.segarkan()

    # ------------------------------------------------------------------ data
    def segarkan(self):
        try:
            rows = _st.daftar(self.folder, self.cache_dir)
        except Exception as e:      # noqa: BLE001
            _log.note(e)
            rows = []
        self._rows = rows
        self.tabel.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, k in enumerate(("id", "name", "kota", "kec", "kel", "lms", "hp",
                                   "sumber_en" if self.en else "sumber")):
                it = QTableWidgetItem(str(r.get(k) or ""))
                it.setToolTip(r.get("berkas") or "")
                self.tabel.setItem(i, j, it)
        self.tabel.resizeColumnsToContents()
        self.info.setText(_t("jumlah", self.en) % (len([r for r in rows if r.get("id")]), self.folder))

    def _lapor(self, hasil):
        ok = hasil.get("ok")
        self.pesan.setText(("✓ " if ok else "! ") + ((self.en and hasil.get("pesan_en")) or hasil.get("pesan") or ""))
        self.pesan.setStyleSheet("color:%s;font-weight:600" % ("#1b7f3b" if ok else "#a15c00"))
        self.segarkan()

    def _sibuk(self, fn, *a):
        self.pesan.setText(_t("baca", self.en))
        QApplication.setOverrideCursor(_e(Qt, "CursorShape", "WaitCursor"))
        QApplication.processEvents()
        try:
            return fn(*a)
        except Exception as e:      # noqa: BLE001 - tampilkan, jangan tutup jendela
            _log.note(e)
            return {"ok": False, "pesan": str(e)[:200]}
        finally:
            QApplication.restoreOverrideCursor()

    def _gambar_qimage(self, img):
        fd, p = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            img.save(p, "PNG")
            with open(p, "rb") as fh:
                return fh.read()
        finally:
            os.remove(p)

    def _berkas(self, path):
        low = path.lower()
        if low.endswith(_st._sg.EXT):
            with open(path, "rb") as fh:
                return _st.simpan_gambar(self.folder, fh.read(), os.path.splitext(low)[1], self.cache_dir)
        if low.endswith(".txt"):
            return _st.simpan_teks(self.folder, _sf._baca_teks(path))
        if low.endswith((".csv", ".xlsx")):
            if not _sf._berisi_kunci(path):
                return {"ok": False, "pesan": "%s: bukan ekspor Report Salesforce (tidak ada 'Cluster ID Temporary')"
                        % os.path.basename(path)}
            import shutil
            shutil.copy2(path, os.path.join(self.folder, os.path.basename(path)))
            return {"ok": True, "pesan": "%s disalin" % os.path.basename(path),
                    "pesan_en": "%s copied" % os.path.basename(path)}
        return {"ok": False, "pesan": "%s: jenis berkas tidak dikenali" % os.path.basename(path)}

    # ------------------------------------------------------------------ aksi
    def tempel(self):
        md = QGuiApplication.clipboard().mimeData()
        if md is not None and md.hasImage():
            img = QGuiApplication.clipboard().image()
            if not img.isNull():
                data = self._gambar_qimage(img)
                self._lapor(self._sibuk(_st.simpan_gambar, self.folder, data, ".png", self.cache_dir))
                return
        if md is not None and md.hasUrls():
            ps = [u.toLocalFile() for u in md.urls() if u.isLocalFile()]
            if ps:
                self._banyak(ps)
                return
        if md is not None and md.hasText() and md.text().strip():
            self._lapor(self._sibuk(_st.simpan_teks, self.folder, md.text()))
            return
        self._lapor({"ok": False, "pesan": _t("kosong", self.en)})

    def _banyak(self, ps):
        hasil = [self._sibuk(self._berkas, p) for p in ps]
        ok = [h for h in hasil if h.get("ok")]
        gagal = [h.get("pesan") or "" for h in hasil if not h.get("ok")]
        self._lapor({"ok": not gagal, "pesan": "; ".join([h.get("pesan") or "" for h in ok] + gagal)[:600]})

    def pilih(self):
        ps, _f = QFileDialog.getOpenFileNames(self, _t("pilih", self.en), "",
                                              "Salesforce (*.png *.jpg *.jpeg *.webp *.bmp *.txt *.csv *.xlsx)")
        if ps:
            self._banyak(ps)

    def hapus(self):
        rows = sorted({i.row() for i in self.tabel.selectedIndexes()})
        if not rows:
            return
        files = sorted({self._rows[r]["path"] for r in rows if r < len(self._rows)})
        if QMessageBox.question(self, _t("judul", self.en), "\n".join(os.path.basename(f) for f in files) +
                                ("\n\nPindahkan ke .arsip (tidak dibaca lagi)?" if not self.en else
                                 "\n\nMove to .arsip (no longer read)?")) != _e(QMessageBox, "StandardButton", "Yes"):
            return
        for f in files:
            try:
                _st.arsipkan(f)
            except OSError as e:
                _log.note(e)
        self.segarkan()

    def buka(self):
        try:
            os.startfile(self.folder)        # noqa: S606  # nosec B606 - folder milik pengguna sendiri
        except (AttributeError, OSError) as e:
            _log.note(e)
