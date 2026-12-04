# -*- coding: utf-8 -*-
# Seranta - standalone application: launcher and app icon per OS (pure Python, no Qt needed)
# Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
"""Pasang aplikasi Seranta: peluncur + ikon aplikasi + penanda instalasi.

Struktur instalasi (HOME):
  Windows  %LOCALAPPDATA%\\Seranta\\        seranta\\ (mesin+aplikasi, zip rilis resmi), Seranta.bat, Seranta.vbs
  macOS    ~/Library/Application Support/Seranta/app/   + ~/Applications/Seranta.app
  Linux    ~/.local/share/seranta/app/                  + ~/.local/share/applications/seranta.desktop
Peluncur mencari QGIS LTR yang terpasang (pustaka GIS) setiap kali dibuka, jadi tetap jalan setelah QGIS naik versi.

Pemakaian: python -m seranta.app.install [--from-plugin]   (dijalankan pemasang/plugin; aman diulang)
"""
import json
import os
import shutil
import struct
import sys
import time

APP = "Seranta"
PKG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seranta.ico")
PNG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seranta_256.png")
MARKER = "seranta_app.json"


def default_home():
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local"), APP)
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/Seranta/app")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "seranta", "app")


def version():
    import re
    with open(os.path.join(PKG_DIR, "metadata.txt"), encoding="utf-8") as f:
        m = re.search(r"^version=(.+)$", f.read(), re.M)
    return m.group(1).strip() if m else "?"


# ---------------------------------------------------------------- berkas ikon
def icns_bytes(png256):
    el = b"ic08" + struct.pack(">I", 8 + len(png256)) + png256
    return b"icns" + struct.pack(">I", 8 + len(el)) + el


def _lnk_string(s):
    b = s.encode("utf-16-le")
    return struct.pack("<H", len(b) // 2) + b


def lnk_bytes(target, args="", workdir="", icon="", desc=""):
    """Shell Link (MS-SHLLINK) tanpa IDList: LinkInfo (path lokal ANSI + Unicode), string data dan
    EnvironmentVariableDataBlock berisi target. Diuji: Windows membuka target dengan argumen & ikon."""
    flags = 0x02 | 0x80 | 0x200
    flags |= (0x04 if desc else 0) | (0x10 if workdir else 0) | (0x20 if args else 0) | (0x40 if icon else 0)
    clsid = bytes.fromhex("0114020000000000c000000000000046")
    head = struct.pack("<I", 0x4C) + clsid + struct.pack("<II", flags, 0x20) + b"\0" * 24 + \
        struct.pack("<IiI", 0, 0, 1) + b"\0" * 12
    if len(head) != 0x4C:
        raise ValueError("ShellLinkHeader size")
    vol = struct.pack("<IIII", 0x11, 3, 0, 0x10) + b"\0"
    enc = "mbcs" if os.name == "nt" else "latin-1"
    ansi = target.encode(enc, "replace") + b"\0"
    uni = target.encode("utf-16-le") + b"\0\0"
    hsz = 0x24
    o_base = hsz + len(vol)
    o_suf = o_base + len(ansi)
    o_ubase = o_suf + 1
    o_usuf = o_ubase + len(uni)
    total = o_usuf + 2
    info = struct.pack("<IIIIIIIII", total, hsz, 1, hsz, o_base, 0, o_suf, o_ubase, o_usuf) + \
        vol + ansi + b"\0" + uni + b"\0\0"
    sd = b"".join(_lnk_string(s) for s in (desc, workdir, args, icon) if s)
    ta = target.encode(enc, "replace")[:259]
    tu = target.encode("utf-16-le")[:518]
    env = struct.pack("<II", 0x314, 0xA0000001) + ta.ljust(260, b"\0") + tu.ljust(520, b"\0")
    return head + info + sd + env + b"\0\0\0\0"


def _write(path, data, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    os.replace(tmp, path)
    if mode:
        os.chmod(path, mode)
    return path


def _desktop_dir():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:   # CSIDL_DESKTOP
                return buf.value                    # ikut pengalihan Desktop ke OneDrive
        except (OSError, AttributeError, ValueError):
            pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


# ---------------------------------------------------------------- peluncur per OS
WIN_BAT = r"""@echo off
rem Seranta - peluncur aplikasi. Memakai pustaka GIS dari QGIS LTR yang terpasang (dicari ulang bila QGIS naik versi).
setlocal
set "SERANTA_HOME=%~dp0"
set "Q=__QGIS__"
if not exist "%Q%\bin\o4w_env.bat" set "Q="
if not defined Q for /d %%d in ("%ProgramFiles%\QGIS *") do if exist "%%d\bin\o4w_env.bat" set "Q=%%d"
if not defined Q (
  mshta "javascript:alert('Seranta membutuhkan QGIS LTR. Pasang dari https://qgis.org/download/ lalu buka Seranta lagi.');close()"
  exit /b 1
)
call "%Q%\bin\o4w_env.bat"
set "QA=qgis-ltr"
if not exist "%OSGEO4W_ROOT%\apps\qgis-ltr\python" set "QA=qgis"
path %OSGEO4W_ROOT%\apps\%QA%\bin;%PATH%
set "QGIS_PREFIX_PATH=%OSGEO4W_ROOT:\=/%/apps/%QA%"
set GDAL_FILENAME_IS_UTF8=YES
set VSI_CACHE=TRUE
set VSI_CACHE_SIZE=1000000
set "QT_PLUGIN_PATH=%OSGEO4W_ROOT%\apps\%QA%\qtplugins;%OSGEO4W_ROOT%\apps\qt5\plugins;%OSGEO4W_ROOT%\apps\qt6\plugins"
set "PYTHONPATH=%OSGEO4W_ROOT%\apps\%QA%\python;%SERANTA_HOME:~0,-1%"
cd /d "%SERANTA_HOME%"
set "PW=pythonw"
if defined PYTHONHOME if exist "%PYTHONHOME%\pythonw.exe" set "PW=%PYTHONHOME%\pythonw.exe"
"%PW%" -m seranta.app %*
"""

WIN_VBS = 'CreateObject("WScript.Shell").Run """" & CreateObject("Scripting.FileSystemObject")' \
          '.GetParentFolderName(WScript.ScriptFullName) & "\\Seranta.bat"" ", 0, False\r\n'

MAC_SH = """#!/bin/bash
# Seranta - peluncur macOS: memakai pustaka GIS dari QGIS LTR yang terpasang
HOME_DIR="__HOME__"
Q=""
for a in "/Applications/QGIS-LTR.app" "$HOME/Applications/QGIS-LTR.app" "/Applications/QGIS.app" "$HOME/Applications/QGIS.app"; do
  [ -d "$a" ] && { Q="$a"; break; }
done
if [ -z "$Q" ]; then
  osascript -e 'display alert "Seranta membutuhkan QGIS LTR" message "Pasang dari https://qgis.org/download/ lalu buka Seranta lagi."'
  exit 1
fi
PY=""
for p in "$Q/Contents/MacOS/bin/python3" "$Q/Contents/Frameworks/Python.framework/Versions/Current/bin/python3" "$Q/Contents/MacOS/python3"; do
  [ -x "$p" ] && { PY="$p"; break; }
done
[ -n "$PY" ] || { osascript -e 'display alert "Python QGIS tidak ditemukan"'; exit 1; }
export QGIS_PREFIX_PATH="$Q/Contents/MacOS"
export PYTHONPATH="$Q/Contents/Resources/python:$Q/Contents/Resources/python/plugins:$HOME_DIR"
cd "$HOME_DIR"
exec "$PY" -m seranta.app "$@"
"""

LINUX_SH = """#!/bin/sh
# Seranta - peluncur Linux: memakai pustaka GIS dari paket QGIS LTR
HOME_DIR="__HOME__"
export QGIS_PREFIX_PATH="${QGIS_PREFIX_PATH:-/usr}"
export PYTHONPATH="/usr/share/qgis/python:/usr/share/qgis/python/plugins:$HOME_DIR"
cd "$HOME_DIR"
exec python3 -m seranta.app "$@"
"""


def qgis_root_win():
    """Folder QGIS (OSGEO4W_ROOT) yang menjalankan Python ini, bila ada."""
    for c in (os.environ.get("OSGEO4W_ROOT", ""), os.path.dirname(os.path.dirname(sys.executable)),
              os.path.dirname(os.path.dirname(os.path.dirname(sys.executable)))):
        if c and os.path.isfile(os.path.join(c, "bin", "o4w_env.bat")):
            try:
                import ctypes
                buf = ctypes.create_unicode_buffer(1024)
                if ctypes.windll.kernel32.GetLongPathNameW(c, buf, 1024):
                    return buf.value
            except (OSError, AttributeError):
                pass
            return c
    return ""


def write_launchers(home, platform=None, user_home=None, desk=None):
    platform = platform or sys.platform
    user_home = user_home or os.path.expanduser("~")
    files = []
    with open(PNG, "rb") as f:
        png = f.read()
    if platform.startswith("win"):
        bat = WIN_BAT.replace("__QGIS__", qgis_root_win()).replace("\n", "\r\n")
        files.append(_write(os.path.join(home, "Seranta.bat"), bat.encode("mbcs" if os.name == "nt" else "utf-8")))
        vbs = _write(os.path.join(home, "Seranta.vbs"), WIN_VBS.encode("ascii"))
        ico = os.path.join(home, "seranta.ico")
        shutil.copyfile(ICO, ico)
        wscript = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "wscript.exe")
        data = lnk_bytes(wscript, '"%s"' % vbs, home, ico, "Seranta - FTTH survey QC")
        test_dir = os.environ.get("SERANTA_LINK_DIR", "")      # uji: ikon ke folder ini, bukan Desktop/Start Menu
        desk = desk or test_dir or _desktop_dir()
        files.append(_write(os.path.join(desk, APP + ".lnk"), data))
        sm = test_dir or os.path.join(os.environ.get("APPDATA", os.path.join(user_home, "AppData", "Roaming")),
                                      "Microsoft", "Windows", "Start Menu", "Programs")
        files.append(_write(os.path.join(sm, APP + ".lnk"), data))
    elif platform == "darwin":
        c = os.path.join(user_home, "Applications", APP + ".app", "Contents")
        plist = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" "
                 "\"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n<plist version=\"1.0\"><dict>"
                 "<key>CFBundleName</key><string>Seranta</string><key>CFBundleDisplayName</key><string>Seranta</string>"
                 "<key>CFBundleIdentifier</key><string>id.seranta.app</string><key>CFBundleVersion</key><string>%s"
                 "</string><key>CFBundleExecutable</key><string>seranta</string><key>CFBundleIconFile</key>"
                 "<string>seranta</string><key>CFBundlePackageType</key><string>APPL</string>"
                 "<key>LSMinimumSystemVersion</key><string>10.15</string></dict></plist>\n") % version()
        _write(os.path.join(c, "Info.plist"), plist)
        _write(os.path.join(c, "Resources", "seranta.icns"), icns_bytes(png))
        files.append(_write(os.path.join(c, "MacOS", "seranta"), MAC_SH.replace("__HOME__", home), 0o700))
    else:
        sh = _write(os.path.join(home, "seranta.sh"), LINUX_SH.replace("__HOME__", home), 0o700)
        icon = _write(os.path.join(home, "seranta.png"), png)
        de = ("[Desktop Entry]\nType=Application\nName=Seranta\nComment=FTTH survey QC\nExec=\"%s\" %%F\nIcon=%s\n"
              "Terminal=false\nCategories=Science;Geography;\n") % (sh, icon)
        files.append(_write(os.path.join(user_home, ".local", "share", "applications", "seranta.desktop"), de, 0o700))
    return files


def install(home=None, copy_from=None):
    """Pasang/segarkan aplikasi di HOME. copy_from = folder paket seranta yang disalin ke HOME/seranta (dipakai
    tombol 'Pasang aplikasi' di plugin QGIS); kosong = paket sudah di HOME (pemasang/pembaru)."""
    home = home or default_home()
    os.makedirs(home, exist_ok=True)
    if copy_from and os.path.normcase(os.path.abspath(copy_from)) != os.path.normcase(os.path.join(home, "seranta")):
        dst = os.path.join(home, "seranta")
        tmp = dst + "._baru"
        if os.path.isdir(tmp):
            shutil.rmtree(tmp)
        shutil.copytree(copy_from, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        if os.path.isdir(dst):
            old = dst + "._lama"
            if os.path.isdir(old):
                shutil.rmtree(old)
            os.replace(dst, old)
        os.replace(tmp, dst)
    files = write_launchers(home)
    if sys.platform.startswith("win"):
        launcher = os.path.join(home, "Seranta.vbs")
    elif sys.platform == "darwin":
        launcher = os.path.join(os.path.expanduser("~"), "Applications", APP + ".app")
    else:
        launcher = os.path.join(home, "seranta.sh")
    meta = {"versi": version(), "dipasang": time.strftime("%Y-%m-%d %H:%M"), "peluncur": launcher, "berkas": files}
    _write(os.path.join(home, MARKER), json.dumps(meta, indent=1))
    return meta


if __name__ == "__main__":
    if "--from-plugin" in sys.argv:          # salin paket plugin ke folder aplikasi bawaan
        print(json.dumps(install(copy_from=PKG_DIR), indent=1))
    else:                                    # paket sudah di HOME/seranta (pemasang): HOME = folder induknya
        print(json.dumps(install(home=os.path.dirname(PKG_DIR)), indent=1))
