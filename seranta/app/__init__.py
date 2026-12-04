# -*- coding: utf-8 -*-
# Seranta - FTTH Design Assistant - standalone application
# Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
"""Aplikasi Seranta mandiri (3.15.20).

Arsitektur: satu mesin analisis (paket `seranta` - algoritma Processing yang sama persis dengan plugin, ikut
ditandatangani) + kulit aplikasi sendiri (paket ini): jendela, peta, formulir alat, riwayat, pembaruan. Pustaka QGIS
(qgis.core/qgis.gui, GDAL, PROJ) dipakai sebagai mesin GIS di belakang layar, tanpa antarmuka QGIS - seperti ArcGIS
Pro memakai ArcObjects. Karena algoritmanya sama, hasil QC identik dengan plugin dan suite uji ketahanan.

Rilis: satu zip bertanda tangan (seranta.<versi>.zip) dipakai sebagai plugin QGIS sekaligus mesin+kulit aplikasi.
Pembaruan aplikasi = unduh zip rilis resmi, periksa SHA-256 dan tanda tangan dengan kunci yang SUDAH terpasang,
tukar folder, mulai ulang (versi lama disimpan untuk dikembalikan).
"""
