# -*- coding: utf-8 -*-
# Seranta - standalone application bootstrap
# Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
"""Menyalakan aplikasi: QgsApplication dengan profil Seranta sendiri, Processing + provider Seranta, jendela utama."""
import os
import sys

APP_NAME = "Seranta"
PKG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # .../seranta
HOME_DIR = os.path.dirname(PKG_DIR)                                         # folder instalasi aplikasi
MARKER = "seranta_app.json"            # ada = aplikasi terpasang (pembaruan otomatis aktif)


def data_dir():
    """Folder data pengguna aplikasi (pengaturan, riwayat) - terpisah dari QGIS."""
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "Seranta")


def installed():
    return os.path.isfile(os.path.join(HOME_DIR, MARKER))


def qgis_default_profile():
    if sys.platform.startswith("win"):
        p = os.path.join(os.environ.get("APPDATA", ""), "QGIS", "QGIS3", "profiles", "default")
    elif sys.platform == "darwin":
        p = os.path.expanduser("~/Library/Application Support/QGIS/QGIS3/profiles/default")
    else:
        p = os.path.expanduser("~/.local/share/QGIS/QGIS3/profiles/default")
    return p if os.path.isdir(p) else ""


def import_settings_once():
    """Pertama kali: bawa pengaturan Seranta & proxy dari profil QGIS 'default' (folder referensi, template HPDB,
    peta dasar, proxy kantor) supaya pengguna plugin langsung bekerja di aplikasi."""
    from qgis.core import QgsSettings
    from qgis.PyQt.QtCore import QSettings
    st = QgsSettings()
    if st.value("seranta_app/imported", "") == "1":
        return []
    st.setValue("seranta_app/imported", "1")
    prof = qgis_default_profile()
    ini = os.path.join(prof, "QGIS", "QGIS3.ini") if prof else ""
    if not ini or not os.path.isfile(ini):
        return []
    src = QSettings(ini, getattr(getattr(QSettings, "Format", QSettings), "IniFormat"))
    done = []
    for k in src.allKeys():
        if (k.startswith("seranta/") or k.startswith("proxy/")) and k != "seranta/welcomed" and st.value(k) in (None, ""):
            st.setValue(k, src.value(k))
            done.append(k)
    return done


def _prefix():
    p = os.environ.get("QGIS_PREFIX_PATH", "")
    if p:
        return p
    # macOS bundle / Linux paket: tebak dari lokasi qgis.core
    import qgis.core as qc
    d = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(qc.__file__))))
    return d


def start_qgis(argv, gui=True):
    from qgis.core import QgsApplication
    from qgis.PyQt.QtCore import QCoreApplication
    # identitas aplikasi SEBELUM QgsApplication dibuat: pengaturan di %APPDATA%\Seranta\profiles\default
    # (terpisah dari QGIS dan dari skrip Python lain), bukan %APPDATA%\python\...
    QCoreApplication.setOrganizationName(APP_NAME)
    QCoreApplication.setOrganizationDomain("seranta.id")
    QCoreApplication.setApplicationName(APP_NAME)
    QgsApplication.setPrefixPath(_prefix(), True)
    args = [a.encode("utf-8") if isinstance(a, str) else a for a in argv]
    try:
        app = QgsApplication(args, gui)
    except TypeError:                       # binding Qt6/PyQGIS lain: argumen str
        app = QgsApplication(list(argv), gui)
    app.initQgis()
    plug = os.path.join(QgsApplication.prefixPath(), "python", "plugins")
    if os.path.isdir(plug) and plug not in sys.path:
        sys.path.append(plug)
    from processing.core.Processing import Processing
    Processing.initialize()
    from seranta.provider import SerantaProvider
    prov = SerantaProvider()
    QgsApplication.processingRegistry().addProvider(prov)
    app._seranta_provider = prov          # jaga referensi
    return app


def run(argv):
    app = start_qgis(argv)
    from qgis.PyQt.QtGui import QIcon
    app.setWindowIcon(QIcon(os.path.join(PKG_DIR, "icon.png")))
    imported = import_settings_once()
    if "--install" in argv:
        from seranta.app import install
        try:
            install.install()
        except Exception as e:      # ikon gagal dibuat tidak boleh menghentikan aplikasi
            from seranta import _log
            _log.note(e, "install")
    from seranta.app.ui import MainWindow
    win = MainWindow(update_check="--no-update-check" not in argv, imported=imported)
    win.showMaximized()
    rc = (app.exec if hasattr(app, "exec") else app.exec_)()
    app.exitQgis()
    return rc
