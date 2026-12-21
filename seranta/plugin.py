# -*- coding: utf-8 -*-
# Seranta - FTTH Design Assistant - menus, toolbar and Processing registration
# Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
try:
    from . import _log
except ImportError:  # dijalankan sebagai modul lepas (uji unit)
    import _log
import os

from qgis.core import QgsApplication, QgsSettings
from qgis.PyQt.QtGui import QIcon

try:                                    # Qt6 / QGIS 4
    from qgis.PyQt.QtGui import QAction
except ImportError:                     # Qt5 / QGIS 3
    from qgis.PyQt.QtWidgets import QAction

from .provider import SerantaProvider

MENU = "&Seranta"
HERE = os.path.dirname(__file__)
LEBAR_TEKS = 90      # 3.15.63: batas karakter per baris di jendela kajian QGIS


def _ringkas_lebar(dlg):
    """3.15.63 (arahan pengguna 21 Des 2026, khusus QGIS): teks pilihan dan kotak centang yang panjang membuat
    jendela Survey QC / Cek HPDB lebih lebar dari layar, sehingga tombol '...' pemilih folder/berkas tersembunyi di
    kanan. Hanya tampilan yang diubah: kotak pilihan tidak lagi selebar pilihan terpanjangnya (teks lengkap di
    tooltip dan daftar pilihan), teks kotak centang dan judul isian dibungkus ke beberapa baris. Nilai parameter,
    urutan pilihan dan aturan pemeriksaan tidak berubah."""
    import textwrap
    from qgis.PyQt.QtWidgets import QCheckBox, QComboBox, QLabel
    try:
        pol = getattr(getattr(QComboBox, "SizeAdjustPolicy", QComboBox), "AdjustToMinimumContentsLengthWithIcon")
        for cb in dlg.findChildren(QComboBox):
            panjang = max([len(cb.itemText(i)) for i in range(cb.count())] or [0])
            if panjang > 45:
                cb.setSizeAdjustPolicy(pol)
                cb.setMinimumContentsLength(40)
                for i in range(cb.count()):
                    cb.setItemData(i, cb.itemText(i), 3)          # 3 = Qt.ToolTipRole
                cb.setToolTip(cb.currentText())
                cb.currentTextChanged.connect(cb.setToolTip)
                cb.view().setMinimumWidth(min(panjang * 7, 1100))  # daftar pilihan tetap terbaca utuh
        for ck in dlg.findChildren(QCheckBox):
            t = ck.text()
            if len(t) > LEBAR_TEKS and "\n" not in t:
                ck.setToolTip(t)
                ck.setText("\n".join(textwrap.wrap(t, LEBAR_TEKS)))
        for lb in dlg.findChildren(QLabel):
            if len(lb.text()) > LEBAR_TEKS and not lb.wordWrap():
                lb.setWordWrap(True)
    except Exception as e:
        _log.note(e)
TOOLS = [
    ("seranta:buat_input_desain_apd", "Survey QC && Design Input",
     "Pick a survey folder (homepass spreadsheet + KMZ): checks the survey and prepares the auto-design input"),
    ("seranta:alokasi_fdt_fat", "2. FDT && FAT Allocation",
     "Pick a checked cluster folder: estimates FATs, reuse of existing FDTs and new FDTs, with a link budget"),
    ("seranta:pasca_desain_fdt_fat_code", "3. Post-Design Tables",
     "Pick the auto-design output folder: FDT-FAT code table, colour-coded closure tables and post-design checks"),
    ("seranta:qc_apd_pasca_desain", "4. Design Package QC",
     "Pick the final design folder or KMZ: rule-based QC with a plain-language report"),
]


class SerantaPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.actions = []
        self.nav = None

    def initProcessing(self):  # noqa: N802 - QGIS API name
        self.provider = SerantaProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def _add(self, label, tip, slot, toolbar=False, icon=None):
        act = QAction(icon or QIcon(os.path.join(HERE, "icon.png")), label, self.iface.mainWindow())
        act.setToolTip(tip)
        act.setStatusTip(tip)
        act.triggered.connect(slot)
        if toolbar:
            self.iface.addToolBarIcon(act)
        self.iface.addPluginToVectorMenu(MENU, act)
        self.actions.append(act)
        return act

    def initGui(self):  # noqa: N802 - QGIS API name
        self.initProcessing()
        self._build_actions()
        try:
            from .qc_navigator import QcNavigator, RIGHT_DOCK
            self.nav = QcNavigator(self.iface, home=self.home)
            self.iface.addDockWidget(RIGHT_DOCK, self.nav)
            self._tabify()
            self.nav.hide()
        except Exception:
            self.nav = None
        self._welcome()
        # 3.15.49: cache data referensi (Funnel/Design Lite) dibangun diam-diam di latar belakang 10 detik setelah QGIS
        # terbuka (hanya bila ada berkas versi baru) -> Survey QC pertama tidak menunggu
        try:
            from qgis.PyQt.QtCore import QTimer
            from . import data_jalan_ui
            QTimer.singleShot(10000, lambda: data_jalan_ui.siapkan_referensi(self.iface))
        except Exception as e:
            _log.note(e)
        # 3.15.21 (arahan pengguna 4 Des 2026): tidak ada jendela yang muncul sendiri saat QGIS dibuka; tawaran data
        # jalan offline ada di Seranta Home (Data rujukan > Data jalan offline).

    def _build_actions(self):
        """3.15.21 (arahan pengguna 4 Des 2026: 'hanya Seranta Home dengan 3 pilihan kajian, sederhana'): satu menu
        dan satu tombol toolbar, Seranta Home. Cek HPDB, Survey QC, Navigator Temuan, data jalan offline, dasar aturan
        dan Tentang dibuka dari Home. Algoritma tetap terdaftar di Processing Toolbox."""
        self._add("Seranta", "Seranta Home: Cek HPDB, Survey QC dan Navigator Temuan dalam satu jendela", self.home,
                  toolbar=True)

    def install_app(self):
        from qgis.PyQt.QtWidgets import QMessageBox
        from .app import install
        yes = getattr(getattr(QMessageBox, "StandardButton", QMessageBox), "Yes")
        no = getattr(getattr(QMessageBox, "StandardButton", QMessageBox), "No")
        msg = ("Pasang <b>aplikasi Seranta</b> (mandiri)?<br><br>Seranta terbuka di jendelanya sendiri, tanpa "
               "antarmuka QGIS: Beranda, Cek &amp; Perbaiki HPDB, Survey QC, Peta &amp; Temuan, Riwayat. Mesin "
               "analisisnya sama dengan plugin ini (hasil identik). Pembaruan otomatis dari rilis resmi bertanda "
               "tangan. Pustaka GIS memakai QGIS yang terpasang; pengaturan QGIS Anda tidak berubah.<br><br>"
               "Lokasi: %s" % install.default_home())
        if QMessageBox.question(self.iface.mainWindow(), "Seranta", msg, yes | no) != yes:
            return
        try:
            meta = install.install(copy_from=HERE)
        except Exception as e:
            QMessageBox.warning(self.iface.mainWindow(), "Seranta", "Gagal memasang aplikasi: %s" % e)
            return
        QMessageBox.information(self.iface.mainWindow(), "Seranta",
                                "Aplikasi Seranta %s terpasang. Buka lewat ikon <b>Seranta</b> di Desktop / menu "
                                "aplikasi.<br><br>%s" % (meta["versi"], "<br>".join(meta["berkas"])))

    def home(self):
        from .beranda import Beranda
        from .buat_input_desain import __version__, integrity_status
        dlg = Beranda(self.iface.mainWindow(), __version__, integrity_status(en=False), {
            "survey": lambda: self.run("seranta:buat_input_desain_apd"),
            "hpdb": lambda: self.run("seranta:cek_perbaiki_hpdb"),
            "nav": self.show_nav, "roads": self.offline_roads, "about": self.about, "verify": self._verify_online})
        (dlg.exec if hasattr(dlg, "exec") else dlg.exec_)()

    def offline_roads(self):
        from . import data_jalan_ui
        data_jalan_ui.dialog(self.iface)

    def _clear_actions(self):
        for act in self.actions:
            self.iface.removePluginVectorMenu(MENU, act)
            try:
                self.iface.removeToolBarIcon(act)
            except Exception as _e:
                _log.note(_e)
        self.actions = []

    def _welcome(self):
        st = QgsSettings()
        key = "seranta/welcomed"
        if st.value(key, "") == "1":
            return
        st.setValue(key, "1")
        try:
            self.iface.messageBar().pushInfo(
                "Seranta",
                "Terpasang. Buka lewat tombol Seranta di toolbar (atau menu Vector > Seranta > Seranta).")
        except Exception as _e:
            _log.note(_e)

    def _tabify(self):
        """Letakkan panel Navigator sebagai tab di samping Processing Toolbox agar cukup tinggi untuk dibaca."""
        try:
            from qgis.PyQt.QtWidgets import QDockWidget
            for d in self.iface.mainWindow().findChildren(QDockWidget):
                if d.objectName() in ("ProcessingToolbox", "processingToolbox") and d.isVisible():
                    self.iface.mainWindow().tabifyDockWidget(d, self.nav)
                    break
        except Exception as _e:
            _log.note(_e)

    def show_nav(self):
        if self.nav is None:
            from .qc_navigator import QcNavigator, RIGHT_DOCK
            self.nav = QcNavigator(self.iface, home=self.home)
            self.iface.addDockWidget(RIGHT_DOCK, self.nav)
        self.nav.refresh()
        try:
            from qgis.core import QgsProject
            from .qc_navigator import is_qc_layer
            from . import basemap
            if any(is_qc_layer(lyr) for lyr in QgsProject.instance().mapLayers().values()):
                ms = self.iface.mapCanvas().mapSettings()
                basemap.ensure(None, ms.extent(), ms.destinationCrs())
        except Exception as _e:
            _log.note(_e)
        self.nav.show()
        self.nav.raise_()

    def unload(self):
        if self.nav is not None:
            try:
                self.nav.cleanup()
                self.iface.removeDockWidget(self.nav)
                self.nav.deleteLater()
            except Exception as _e:
                _log.note(_e)
            self.nav = None
        self._clear_actions()
        if self.provider:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    def run(self, alg):
        """3.15.22 (arahan pengguna 4 Des 2026: 'sudah cek HPDB, ingin lanjut ke QC'): jendela kajian diberi tombol
        'Seranta Home' di samping Run/Close. Home tidak dibuka sendiri saat jendela ditutup."""
        import processing
        from qgis.PyQt.QtCore import QTimer
        from qgis.PyQt.QtWidgets import QDialogButtonBox, QPushButton
        try:
            dlg = processing.createAlgorithmDialog(alg, {})
        except Exception as e:
            _log.note(e)
            dlg = None
        if dlg is None:
            processing.execAlgorithmDialog(alg, {})
            return
        try:
            bb = dlg.findChild(QDialogButtonBox)
            if bb is not None:
                hb = QPushButton("←  Seranta Home")
                hb.setToolTip("Tutup jendela ini dan kembali ke Seranta Home untuk memilih kajian lain")
                bb.addButton(hb, getattr(getattr(QDialogButtonBox, "ButtonRole", QDialogButtonBox), "ResetRole"))

                def back():
                    dlg.close()
                    if not dlg.isVisible():     # proses masih berjalan & pengguna batal menutup -> tetap di sini
                        QTimer.singleShot(0, self.home)
                hb.clicked.connect(back)
        except Exception as e:
            _log.note(e)
        _ringkas_lebar(dlg)
        dlg.show()
        (dlg.exec if hasattr(dlg, "exec") else dlg.exec_)()
        # 3.15.48: wilayah tanpa data bangunan (server OSM gagal) disiapkan dari .osm.pbf lokal di latar belakang
        if alg == "seranta:buat_input_desain_apd":
            try:
                from . import data_jalan_ui
                data_jalan_ui.siapkan_bangunan(self.iface)
            except Exception as e:
                _log.note(e)

    def about(self):
        from qgis.PyQt.QtWidgets import QMessageBox
        from .buat_input_desain import __version__, __author__, integrity_status
        box = QMessageBox(self.iface.mainWindow())
        box.setWindowTitle("Seranta")
        box.setText(
            "<b>Seranta&trade; - FTTH Design Assistant</b> v%s<br>Author: %s<br>File integrity: %s<br><br>"
            "One-folder survey QC and design input for FTTH/GPON access networks. Reports are written in "
            "Indonesian.<br><br>"
            "Licence: GNU GPL v3 or later with the section 7 terms in LICENSE: copies and modifications must keep the "
            "author's name, modified versions must be renamed and marked as modified and may not claim authorship. "
            "Official releases are digitally signed by the author; the official release key fingerprint is "
            "<b>92C4-D078-D1FC-1C5B</b> (also published on plugins.qgis.org and github.com/jetstimo/seranta). "
            "Seranta&trade; is a trademark of Joseph Edward Timothy Siahaan."
            % (__version__, __author__, integrity_status(en=True)))
        role = getattr(getattr(QMessageBox, "ButtonRole", QMessageBox), "ActionRole")
        ok = getattr(getattr(QMessageBox, "StandardButton", QMessageBox), "Ok")
        ver_b = box.addButton("Verify online", role)
        box.addButton(ok)
        (box.exec if hasattr(box, "exec") else box.exec_)()
        if box.clickedButton() is ver_b:
            self._verify_online()

    def _verify_online(self):
        """Lapis 4: cocokkan salinan terpasang dengan RILIS_RESMI.json di GitHub pembuat (lewat proxy QGIS)."""
        from qgis.PyQt.QtWidgets import QMessageBox
        from . import keaslian

        def fetch(url):
            from qgis.core import QgsBlockingNetworkRequest
            from qgis.PyQt.QtCore import QUrl
            from qgis.PyQt.QtNetwork import QNetworkRequest
            req = QgsBlockingNetworkRequest()
            err = req.get(QNetworkRequest(QUrl(url)), True)
            if err != getattr(QgsBlockingNetworkRequest, "NoError", 0):
                raise IOError(req.errorMessage())
            return bytes(req.reply().content())
        try:
            code, text = keaslian.verify_online(fetch)
        except Exception as e:      # verifikasi tidak boleh membuat QGIS galat
            code, text = "GAGAL", str(e)[:120]
        title = "Official release verified" if code == "TERVERIFIKASI" else "Not verified"
        (QMessageBox.information if code == "TERVERIFIKASI" else QMessageBox.warning)(
            self.iface.mainWindow(), "Seranta - " + title, text)
