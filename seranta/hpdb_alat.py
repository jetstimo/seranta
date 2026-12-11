# -*- coding: utf-8 -*-
"""3.15.19: Cek & Perbaiki HPDB (template HP MANAGEMENT + FINDIM), tanpa KMZ, beberapa detik per cluster.

Untuk tiap cluster di folder yang dipilih:
- header kolom A-BK dibandingkan dengan template HP MANAGEMENT (HPDB_202505IFT_.xlsx), isian wajib sel merah dicek;
- wilayah AC-AG dibandingkan PERSIS dengan FINDIM (bukan hanya mirip), ID cluster dicari di sheet OLT CLUSTER IOH,
  jumlah baris HP dibandingkan dengan angka 'NNNHP' di nama folder/berkas;
- (opsional) dibuat HPDB baru berformat template persis (judul baris 1, data mulai baris 2, 63 kolom A-BK) di folder
  terpisah. Hanya nilai yang PASTI benar yang diubah (judul kolom lama, NON HOME -> NON-HOME, singkatan JL/GG, wilayah
  sesuai FINDIM); yang tidak bisa dipastikan (nomor rumah kosong, kelurahan tak ada di FINDIM) ditandai merah untuk
  diisi manual. Berkas asli vendor tidak pernah diubah.

Part of Seranta - FTTH Design Assistant.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
"""
import datetime as _dt
import html
import os
import re

from qgis.core import (QgsProcessingAlgorithm, QgsProcessingException, QgsProcessingParameterBoolean,
                       QgsProcessingParameterFile, QgsSettings)
from qgis.PyQt.QtCore import QCoreApplication

try:
    from . import _log
    from . import hpdb_template as _tpl
    from . import xlsx_writer as _xw
    from . import buat_input_desain as _b
    from . import arsip as _arsip
except ImportError:      # uji lepas
    import _log
    import hpdb_template as _tpl
    import xlsx_writer as _xw
    import buat_input_desain as _b
    import arsip as _arsip

SKIP_DIR_RX = re.compile(r"^(INPUT|HASIL|_|\.)|HPDB_SESUAI_TEMPLATE", re.IGNORECASE)
HP_IN_NAME_RX = re.compile(r"(?<![\d.])(\d{2,5})\s*-?\s*HP\b", re.IGNORECASE)


def cluster_dirs(root, max_depth=4):
    """Folder yang memuat HPDB (bukan folder hasil Seranta)."""
    out = []
    for cur, dirs, _files in os.walk(root):
        rel = os.path.relpath(cur, root)
        d = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = [] if d >= max_depth else sorted(x for x in dirs if not SKIP_DIR_RX.search(x))
        try:
            if _b.hpdb_candidates(cur):
                out.append(cur)
        except Exception as e:
            _log.note(e)
    return out


def _hp_sheet(path):
    """(nama sheet, baris, indeks baris judul, sheet lain) dari HPDB."""
    sheets = _b.read_xlsx(path) if path.lower().endswith((".xlsx", ".xlsm")) else [("CSV", _read_csv(path))]
    best = None
    for name, rows in sheets:
        for i, r in enumerate(rows[:15]):
            if any(_tpl._n(c) in ("HOMEPASSLATITUDE", "LATITUDE") for c in r):
                if best is None or ("HOMEPASSLATITUDE" in {_tpl._n(c) for c in r}):
                    best = (name, rows, i)
                break
    if best is None:
        return None
    others = [(n, rws) for n, rws in sheets if n != best[0]]
    return best + (others,)


def _read_csv(path):
    import csv
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
        txt = fh.read()
    dl = ";" if txt.count(";") > txt.count(",") else ","
    return [list(r) for r in csv.reader(txt.splitlines(), delimiter=dl)]


def find_findim(ref_dir):
    """(path, tanggal) FINDIM terbaru di folder referensi, atau (None, None)."""
    try:
        for pth, tgl, _n in _b.latest_per_kind(_b.ref_files(ref_dir, "attributes"))[:1]:
            return pth, tgl
    except Exception as e:
        _log.note(e)
    return None, None


TPL_NAME_RX = re.compile(r"HPDB_?\d{6}|TEMPLATE|TAMPLATE|IFT", re.IGNORECASE)
_MASTER = {}


def _sheet_names(path):
    import zipfile
    with zipfile.ZipFile(path) as z:
        wb = z.read("xl/workbook.xml").decode("utf-8", "replace")
    return re.findall(r'<sheet [^>]*name="([^"]+)"', wb)


def find_template(*dirs):
    """Berkas template HPDB (sheet 'HP MANAGEMENT' + acuan wilayah FINAL-*): pilihan terakhir pengguna, lalu folder
    referensi dan folder induk yang diberikan (2 tingkat). Berkas HPDB cluster (nama ber-ID 9-12 digit) dilewati."""
    seen = []
    try:
        last = QgsSettings().value("seranta/hpdb_template", "") or ""
        if last and os.path.isfile(last):
            return last
    except Exception as e:
        _log.note(e)
    for d0 in dirs:
        if not d0 or not os.path.isdir(d0):
            continue
        for cur, ds, fs in os.walk(d0):
            rel = os.path.relpath(cur, d0)
            dep = 0 if rel == "." else rel.count(os.sep) + 1
            ds[:] = [] if dep >= 2 else sorted(x for x in ds if not SKIP_DIR_RX.search(x))
            for f in fs:
                p = os.path.join(cur, f)
                if (f.lower().endswith((".xlsx", ".xlsm")) and not f.startswith("~$") and TPL_NAME_RX.search(f)
                        and not re.search(r"(?<!\d)\d{9,12}(?!\d)", f) and p not in seen):
                    seen.append(p)
                    try:
                        if "HP MANAGEMENT" in _sheet_names(p) and os.path.getsize(p) > 500000:
                            return p
                    except Exception as e:
                        _log.note(e)
    return None


def load_master(path):
    """Acuan wilayah resmi di template (sheet berjudul FINAL-KELURAHAN ... KODE POS) dan region per kota (sheet
    berjudul Region / FINAL-CITY, dipakai rumus kolom M template). -> dict atau None."""
    if not path:
        return None
    key = (path, os.path.getmtime(path))
    if key in _MASTER:
        return _MASTER[key]
    m = {"kel": {}, "region": {}, "path": path}
    for name, rows in _b.read_xlsx(path, want=lambda n: n != "HP MANAGEMENT", max_empty=50):
        if not rows:
            continue
        h = [str(c).strip().upper() for c in rows[0]]
        if "FINAL-KELURAHAN" in h and "FINAL-CITY" in h:
            ix = {k: h.index(k) for k in ("FINAL-PROVINCE", "FINAL-CITY", "FINAL-KECAMATAN", "FINAL-KELURAHAN")}
            ip = h.index("KODE POS") if "KODE POS" in h else None
            ir3 = h.index("REGION") if "REGION" in h else None
            for r in rows[1:]:
                def g(i):
                    return str(r[i]).strip() if i is not None and i < len(r) else ""
                kel = g(ix["FINAL-KELURAHAN"])
                if not kel:
                    continue
                if g(ir3):
                    m.setdefault("reg3", {}).setdefault(g(ix["FINAL-CITY"]), set()).add(g(ir3))
                m["kel"].setdefault(_b.adm_norm(kel), []).append({
                    "kel": kel, "kec": g(ix["FINAL-KECAMATAN"]), "city": g(ix["FINAL-CITY"]),
                    "prov": g(ix["FINAL-PROVINCE"]), "pos": _b._clean_number(g(ip)) if g(ip) else ""})
        elif "REGION" in h and "FINAL-CITY" in h:
            ir, ic = h.index("REGION"), h.index("FINAL-CITY")
            for r in rows[1:]:
                if ic < len(r) and ir < len(r) and str(r[ic]).strip():
                    m["region"].setdefault(str(r[ic]).strip(), str(r[ir]).strip())
    if not m["kel"]:
        return None
    _MASTER.clear()
    _MASTER[key] = m
    return m


def wilayah_fn(att, master=None, kmd=None):
    """Fungsi wilayah() untuk hpdb_template.convert. Acuan TULISAN PERSIS: kolom *_final_* FINDIM; bila kosong (ID
    baru), diturunkan dari kolom deskriptif FINDIM (3.15.20: 'Kelurahan Manembo-nembo Atas' -> 'MANEMBO-NEMBO ATAS',
    'Kota Bitung' -> 'KOTA BITUNG'); template hanya cadangan. Kelurahan harus cocok; kota/provinsi beda nyata = cek manual."""
    def from_master(kel, kec, city):
        if not master:
            return None
        c = master["kel"].get(_b.adm_norm(kel), [])
        nt, nc, kh = _b.adm_norm(city), _b.adm_norm(kec), _b.city_kind(city)
        c = [x for x in c if _b.adm_norm(x["city"]) == nt and (not kh or _b.city_kind(x["city"]) in ("", kh))] \
            or ([] if nt else c)
        if len(c) > 1:
            c = [x for x in c if _b.adm_norm(x["kec"]) == nc] or c
        return c[0] if len(c) == 1 or (c and len({(x["kec"], x["city"]) for x in c}) == 1) else None

    def f(kel, kec, city, prov):
        if not kel:
            return {"ket": "kelurahan kosong"}
        best, stt, diff = None, "", []
        if att and att.get("findim"):
            stt, best, diff, sug = _b.check_admin(att, kel, kec, city, prov)
            if stt == "BEDA_EJAAN_KELURAHAN":
                # 3.15.32: ejaan kelurahan beda FINDIM di kota & kecamatan yang sama -> diputuskan dengan Kemendagri.
                # HPDB = Kemendagri: tulisan HPDB benar (FINDIM salah ketik). FINDIM = Kemendagri: ejaan HPDB diperbaiki
                # ke tulisan FINDIM. Tidak terputuskan: cek manual.
                stt, best, diff, sug, ej_ = _b.arbitrase_ejaan(att, kmd, kel, kec, city, prov, (stt, best, diff, sug))
                if ej_ == "HPDB_SALAH":
                    diff = []
            if best is None and kmd and kmd.get("findim"):
                # 3.15.21: kelurahan tidak ada di FINDIM -> data resmi Kemendagri sebagai rujukan cadangan
                stt, best, diff, sug2 = _b.check_admin(kmd, kel, kec, city, prov)
                sug = sug or sug2
            if best is None:
                return {"ket": "kelurahan '%s' tidak ada di FINDIM%s%s" % (
                    kel, " maupun data Kemendagri" if kmd else "", ("; mirip: " + sug[0]) if sug else "")}
            if stt == "FINDIM_TIDAK_KONSISTEN":
                return {"ket": "baris FINDIM %s tidak konsisten (%s); cek manual" % (best["id"], best["inkons"])}
            if set(diff) - {"kecamatan"}:
                return {"ket": "%s beda dengan FINDIM %s (%s, %s); cek manual" % (
                    "/".join(diff), best["id"], best["city"], best["prov"])}
        # 3.15.20: kolom final kosong -> tulisan diturunkan dari kolom deskriptif FINDIM (findim_tulisan), sama
        # dengan acuan Survey QC (HPDB_WILAYAH_TULISAN_BEDA_FINDIM)
        fin, turunan = _b.findim_tulisan(att, best) if best else (["", "", "", ""], False)
        src, w = "", None
        if all(fin):
            w = {"kel": fin[0], "kec": fin[1], "city": fin[2], "prov": fin[3],
                 "pos": best["pos"] or (best.get("findim_ejaan") or {}).get("pos", "")}
            src = ("data resmi %s untuk kelurahan (FINDIM %s mengeja '%s')" % (
                best["id"], best["findim_ejaan"]["id"], _b.nama_kel(best["findim_ejaan"]["kel"]))) \
                if best.get("findim_ejaan") else \
                ("data resmi %s (kelurahan belum ada di FINDIM)" % best["id"]) if best.get("sumber") == "Kemendagri" \
                else "FINDIM %s%s" % (best["id"], " (kolom deskriptif)" if turunan else "")
        else:
            mr = from_master(kel, kec, city)
            if mr:
                w = dict(mr)
                if best and best.get("pos"):
                    w["pos"] = best["pos"]
                # 'lemah': bukan FINDIM (keputusan pengguna: utamanya identik FINDIM) -> saran, tidak diubah otomatis
                w["lemah"] = True
                src = "daftar wilayah template (FINDIM %s kolom final kosong)" % (best["id"] if best else "-")
        if not w:
            return {"ket": "tulisan resmi wilayah tidak tersedia (FINDIM final kosong%s); tulisan HPDB dibiarkan" % (
                "" if master else ", template HPDB tidak ditemukan"), "skip": True}
        w = {k: (str(v).upper() if k not in ("pos", "lemah") else v) for k, v in w.items()}
        w["id"] = src
        if master:
            # kolom M diisi rumus template (region menurut kota, sheet Region/FINAL-CITY); diubah hanya bila daftar
            # wilayah template untuk kota itu menyebut region yang sama (template 2025: KAB. SUMEDANG BRO vs WJRO)
            r2, r3 = master["region"].get(w["city"], ""), master.get("reg3", {}).get(w["city"], set())
            w["reg"] = r2 if r2 and (not r3 or r3 == {r2}) else ""
            if r2 and r3 and r3 != {r2}:
                w["reg_konflik"] = "rumus template '%s', daftar wilayah template '%s'" % (r2, "/".join(sorted(r3)))
        return w
    return f


def check_cluster(folder, att, fix_dir=None, feedback=None, master=None, kmd=None):
    """Cek satu cluster; bila fix_dir diisi, tulis HPDB sesuai template. -> dict hasil."""
    res = {"folder": folder, "nama": os.path.basename(folder), "hpdb": "", "id": "", "status": "",
           "temuan": [], "ubah": [], "manual": [], "buang": [], "out": "", "n": 0}
    cands = _b.hpdb_candidates(folder)
    if len(cands) != 1:
        res["status"] = "PERIKSA"
        res["temuan"].append(("ERROR", "HPDB", "%d berkas kandidat HPDB: %s" % (len(cands), ", ".join(cands[:4]))))
        return res
    hp = os.path.join(folder, cands[0])
    res["hpdb"] = hp
    res["id"] = _b.cluster_id_of(hp, folder) or ""
    if hp.lower().endswith(".xls"):
        res["status"] = "PERIKSA"
        res["temuan"].append(("ERROR", "HPDB", "format .xls lama: simpan ulang sebagai .xlsx lalu ulangi"))
        return res
    got = _hp_sheet(hp)
    if not got:
        res["status"] = "PERIKSA"
        res["temuan"].append(("ERROR", "HPDB", "baris judul HOMEPASS_LATITUDE tidak ditemukan"))
        return res
    sname, rows, h, others = got
    header, body = rows[h], rows[h + 1:]
    data = [r for r in body if _tpl.is_hp_row(r)]
    res["n"] = len(data)
    res["sheet"] = sname
    T = res["temuan"]
    # 1. struktur sheet & header
    # 3.15.28 (arahan atasan pengguna 7 Des 2026): nama sheet selain HP MANAGEMENT / HPDB = reject
    if not _tpl.sheet_ok(sname):
        T.append(("ERROR", "Sheet", "nama sheet '%s' (template: 'HP MANAGEMENT / HPDB')" % sname))
    if h != 1:
        T.append(("INFO", "Sheet", "judul di baris %d (template: baris 1)" % (h + 1)))
    hdiff, hext = _tpl.check_header(header)
    if hdiff:
        T.append(("ERROR", "Header", "%d kolom beda template: %s" % (len(hdiff), "; ".join(
            "%s '%s' seharusnya '%s'" % (l_, g_ or "(kosong)", w_) for l_, g_, w_ in hdiff[:8]))))
    if hext:
        T.append(("WARNING", "Header", "%d kolom tambahan setelah AP (%s ...)" % (
            len(hext), ", ".join(n_ for _l, n_ in hext[:3]))))
    # 1b. 3.15.23 (arahan pengguna 4 Des 2026, DUSUN DARUSSALAM): catatan kerja di kolom tanpa judul = reject
    luar = _tpl.isi_tanpa_judul(header, body, h + 2)
    if luar:
        T.append(("ERROR", "Di luar tabel", "%d sel berisi di kolom tanpa judul (%s) - catatan/coretan kerja, hapus: %s" % (
            sum(len(c_) for _l, c_ in luar), ", ".join(l_ for l_, _c in luar),
            "; ".join("kolom %s %d sel, mis. %s" % (l_, len(c_), ", ".join(
                "'%s'" % s_ for s_ in list(dict.fromkeys(b_[1][:30] for b_ in c_))[:3])) for l_, c_ in luar[:4]))))
    # 1c. 3.15.23 (JAYAMEKAR RW 02): kolom koordinat ditempel ganda / berlanjut di bawah tabel tanpa data HP
    hn_ = [_tpl._t(c).upper() for c in header]
    ila = next((k for k, c in enumerate(hn_) if c in ("HOMEPASS_LATITUDE", "LATITUDE")), None)
    ilo = next((k for k, c in enumerate(hn_) if c in ("HOMEPASS_LONGITUDE", "LONGITUDE")), None)
    if ila is not None and ilo is not None:
        def _ko(r):
            return (_tpl._t(r[ila]) if ila < len(r) else "", _tpl._t(r[ilo]) if ilo < len(r) else "")
        sisa = [h + 2 + k for k, r in enumerate(body) if any(_ko(r)) and not any(
            _tpl._t(c) not in _tpl.KOSONG for i_, c in enumerate(r) if i_ not in (ila, ilo))]
        if sisa:
            T.append(("ERROR", "Di luar tabel", "%d baris hanya berisi koordinat tanpa data HP (baris %d-%d): sisa "
                      "tempelan kolom koordinat, hapus" % (len(sisa), sisa[0], sisa[-1])))
        nos = [h + 2 + k for k, r in enumerate(body) if _tpl.is_hp_row(r)]
        kembar = [(nos[k - 1], nos[k]) for k in range(1, len(data))
                  if all(_ko(data[k])) and _ko(data[k]) == _ko(data[k - 1])]
        if len(kembar) >= 3:
            T.append(("ERROR", "Koordinat", "%d pasang baris berurutan berkoordinat sama (mis. baris %s): kolom koordinat "
                      "kemungkinan ditempel ganda/tergeser - cocokkan dengan titik KMZ per label" % (
                          len(kembar), ", ".join("%d & %d" % kv for kv in kembar[:3]))))
    # 2. isian wajib (pada posisi/nama template)
    for l_, n_, ru_, bad_ in _tpl.check_rows(header, body, h + 2):
        isi = sorted({b_[1] or "(kosong)" for b_ in bad_})[:3]
        T.append(("ERROR", "Isian wajib", "kolom %s %s %s: %d baris (tertulis %s)" % (
            l_, n_, _tpl.rule_text(ru_), len(bad_), ", ".join("'%s'" % s for s in isi))))
    # 3. wilayah vs FINDIM (persis)
    mp, _left = _tpl.source_map(header)
    ti = {n: i for i, n in enumerate(_tpl.TEMPLATE)}

    def val(r, name):
        i = mp.get(ti[name])
        return _tpl._t(r[i]) if i is not None and i < len(r) else ""
    if (att and att.get("findim")) or master:
        combos = {}
        for r in data:
            k = tuple(val(r, n) for n in ("SUBDISTRICT", "DISTRICT", "CITY", "PROVINCE", "POSTAL_CODE",
                                          "IOH_BUSINESS_AREA"))
            combos[k] = combos.get(k, 0) + 1
        wf = wilayah_fn(att, master, kmd)
        for (kel, kec, city, prov, pos, reg), n in sorted(combos.items(), key=lambda kv: -kv[1]):
            w = wf(kel, kec, city, prov)
            if not w.get("kel"):
                T.append(("INFO" if w.get("skip") else "ERROR", "FINDIM", "%d baris %s/%s/%s/%s: %s" % (
                    n, kel, kec, city, prov, w.get("ket"))))
                continue
            # 3.15.21: penjelasan yang mudah dimengerti per kolom (tanda hubung, spasi, awalan KOTA/KAB., ejaan)
            beda = ["%s tertulis '%s', seharusnya '%s' (%s)" % (lab, a or "-", b_, _b.jelaskan_beda_tulisan(a, b_))
                    for lab, a, b_ in (
                        ("Kelurahan (AC)", kel, w["kel"]), ("Kecamatan (AD)", kec, w["kec"]),
                        ("Kota/Kab (AE)", city, w["city"]), ("Provinsi (AF)", prov, w["prov"]),
                        ("Kode pos (AG)", _b._clean_number(pos) if pos else pos, w["pos"]))
                    if b_ and a != b_]
            if beda:
                T.append(("WARNING" if w.get("lemah") else "ERROR", "FINDIM",
                          "%d baris tulisan beda dengan %s: %s%s" % (n, w["id"], "; ".join(beda),
                                                                    " (saran, tidak diubah otomatis; konfirmasi)"
                                                                    if w.get("lemah") else "")))
            else:
                T.append(("INFO", "FINDIM", "%d baris wilayah sama persis dengan %s (%s / %s / %s / %s / %s)" % (
                    n, w["id"], w["kel"], w["kec"], w["city"], w["prov"], w["pos"] or "-")))
            if w.get("reg") and reg != w["reg"]:
                T.append(("WARNING", "Kolom M", "%d baris IOH_BUSINESS_AREA '%s'; rumus template untuk %s = '%s'" % (
                    n, reg or "-", w["city"], w["reg"])))
            elif w.get("reg_konflik"):
                T.append(("INFO", "Kolom M", "IOH_BUSINESS_AREA '%s' dibiarkan: template sendiri tidak konsisten untuk "
                          "%s (%s); konfirmasi ke IOH" % (reg or "-", w["city"], w["reg_konflik"])))
            if not w["pos"]:
                T.append(("INFO", "FINDIM", "kode pos acuan kosong untuk %s; kode pos HPDB '%s' belum bisa "
                          "diverifikasi" % (w["kel"], pos or "-")))
        cid = res["id"]
        if cid:
            o = att.get("olt", {}).get(_b._clean_number(cid))
            if not o:
                T.append(("WARNING", "OLT CLUSTER", "ID %s tidak ada di sheet OLT CLUSTER IOH" % cid))
            else:
                names = sorted({val(r, "CLUSTER_NAME") for r in data})
                T.append(("INFO", "OLT CLUSTER", "ID %s terdaftar: '%s', OLT %s; CLUSTER_NAME HPDB %s" % (
                    cid, o[0], o[1], ", ".join("'%s'" % x for x in names[:3]))))
    else:
        T.append(("WARNING", "FINDIM", "FINDIM tidak ditemukan di folder referensi: wilayah tidak dicek"))
    # 3b. kolom X: template meminta 'NOMOR RUMAH SAJA' (bukan label survei ?-1 atau nama bangunan) - tidak dikarang
    lab_ = [val(r, "HOMEPASS_ADDRESS_NUMBER") for r in data]
    sv_ = [x for x in lab_ if re.match(r"^\?\s*-?\s*\d+$", x)]
    nm_ = [x for x in lab_ if x and x not in _tpl.KOSONG and not re.search(r"\d", x)]
    if sv_:
        T.append(("WARNING", "Kolom X", "%d baris berisi label survei (%s ...), bukan nomor rumah" % (
            len(sv_), ", ".join(sv_[:3]))))
    if nm_:
        T.append(("WARNING", "Kolom X", "%d baris berisi nama/teks tanpa angka (%s ...); template: nomor rumah saja" % (
            len(nm_), ", ".join("'%s'" % x for x in nm_[:3]))))
    # 4. jumlah HP vs nama
    m = HP_IN_NAME_RX.search(res["nama"]) or HP_IN_NAME_RX.search(os.path.basename(hp))
    if m and int(m.group(1)) != len(data):
        T.append(("WARNING", "Jumlah HP", "nama menyebut %s HP, HPDB berisi %d baris HP" % (m.group(1), len(data))))
    names = {}
    for r in data:
        names[val(r, "CLUSTER_NAME")] = names.get(val(r, "CLUSTER_NAME"), 0) + 1
    if len(names) > 1:
        T.append(("WARNING", "CLUSTER_NAME", "lebih dari satu CLUSTER_NAME: " + "; ".join(
            "'%s' x%d" % kv for kv in sorted(names.items(), key=lambda kv: -kv[1])[:4])))
    res["status"] = "TIDAK SESUAI" if any(t[0] == "ERROR" for t in T) else "SESUAI"
    # 5. HPDB perbaikan
    if fix_dir is not None:
        cv = _tpl.convert(header, body, h + 2, wilayah_fn(att, master, kmd) if (att or master) else None)
        res["ubah"], res["manual"], res["buang"] = cv["ubah"], cv["manual"], cv["buang"]
        # 3.15.21 (KERTAJAYA RW 01, 4 Des 2026): nama folder unduhan Drive panjang + nama HPDB panjang melewati batas
        # 260 karakter Windows -> 'No such file or directory'. Subfolder hasil memakai nama pendek (tanpa akhiran
        # unduhan '-20261204T071641Z-1-001') dan penulisan memakai path panjang Windows (\\?\).
        od = os.path.join(fix_dir, _nama_pendek(res["nama"]))
        _makedirs_lp(od)
        out = os.path.join(od, os.path.splitext(os.path.basename(hp))[0] + ".xlsx")
        write_template(_lp(out), cv, others)
        res["out"] = out
        sisa = {(m_[1], m_[2]) for m_ in cv["manual"]}
        res["siap"] = not sisa
    return res


def _nama_pendek(nama):
    """'X_174HP_RPS-20261204T071641Z-1-001' -> 'X_174HP_RPS' (akhiran unduhan Google Drive dibuang), maks 80 karakter."""
    n = re.sub(r"-\d{8}T\d{6}Z-\d+-\d+$", "", str(nama or "").strip()) or "cluster"
    return n[:80].rstrip(" .")


def _lp(p):
    """Path panjang Windows: awalan \\\\?\\ bila path >= 240 karakter (batas MAX_PATH 260)."""
    p = os.path.abspath(p)
    if os.name == "nt" and len(p) >= 240 and not p.startswith("\\\\?\\"):
        return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p
    return p


def _makedirs_lp(d):
    os.makedirs(_lp(d), exist_ok=True)


def _cellv(v):
    if isinstance(v, str) and re.match(r"^-?\d+(\.\d+)?$", v) and not re.match(r"^0\d", v) and len(v) < 16:
        return float(v) if "." in v else int(v)
    return v


def _xv(ref, v, s):
    """Sel xlsx (XML murni). Angka tetap angka, teks tetap teks (tidak ditebak ulang), kosong = sel bergaya saja."""
    if v is None or v == "":
        return '<c r="%s" s="%d"/>' % (ref, s) if s else ""
    if isinstance(v, bool):
        v = str(v)
    if isinstance(v, (int, float)) and v == v and v not in (float("inf"), float("-inf")):
        return '<c r="%s" s="%d"><v>%r</v></c>' % (ref, s, v)
    t = _xw.escape(str(v)).replace("\r", "")
    t = re.sub(u"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", t)
    return '<c r="%s" s="%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, s, t[:32000])


def _tulis_xlsx_template(path, cv, others, manual):
    """3.15.29: HPDB template persis TANPA openpyxl (zip + XML murni): judul baris 1 berwarna seperti template, data mulai
    baris 2, sel yang perlu diisi manusia merah, sheet lain disalin. Dulu openpyxl.Workbook(); di QGIS, setelah pipeline
    Survey QC penuh, pemanggilan itu bisa membuat QGIS crash (access violation, uji MINAHASA 7 Des 2026)."""
    import zipfile
    fills = []
    for i in range(len(_tpl.TEMPLATE_EXACT)):
        c = _tpl.HEADER_FILL.get(i, "FF92D050")
        if c not in fills:
            fills.append(c)
    red = "FFFFC7CE"
    st_fill = {c: 2 + k for k, c in enumerate(fills)}           # cellXfs: 0 biasa, 1 merah, 2.. judul per warna
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/>'
              '</font></fonts><fills count="%d"><fill><patternFill patternType="none"/></fill><fill><patternFill '
              'patternType="gray125"/></fill>%s</fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf '
              'numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="%d"><xf numFmtId="0" '
              'fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="0" fillId="2" borderId="0" xfId="0" '
              'applyFill="1"/>%s</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/>'
              '</cellStyles></styleSheet>') % (
        3 + len(fills),
        "".join('<fill><patternFill patternType="solid"><fgColor rgb="%s"/><bgColor indexed="64"/></patternFill></fill>'
                % c for c in [red] + fills),
        2 + len(fills),
        "".join('<xf numFmtId="0" fontId="1" fillId="%d" borderId="0" xfId="0" applyFont="1" applyFill="1"/>' % (3 + k)
                for k in range(len(fills))))
    ns = ('xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
    hd = _tpl.TEMPLATE_EXACT
    o = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet %s><sheetViews><sheetView tabSelected="1" '
         'workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView>'
         '</sheetViews><sheetFormatPr defaultRowHeight="15"/><cols>' % ns]
    for i, name in enumerate(hd):
        o.append('<col min="%d" max="%d" width="%d" customWidth="1"/>' % (i + 1, i + 1, max(12, min(34, len(name) + 2))))
    o.append('</cols><sheetData><row r="1">')
    o.append("".join(_xv("%s1" % _tpl.col_letter(i), name, st_fill[_tpl.HEADER_FILL.get(i, "FF92D050")])
                     for i, name in enumerate(hd)))
    o.append("</row>")
    for k, v in enumerate(cv["rows"]):
        rn = 2 + k
        cs = "".join(_xv("%s%d" % (_tpl.col_letter(i), rn), x, 1 if (rn, _tpl.col_letter(i)) in manual else 0)
                     for i, x in enumerate(v))
        o.append('<row r="%d">%s</row>' % (rn, cs))
    o.append("</sheetData></worksheet>")
    sheets = [("HP MANAGEMENT", "".join(o))]
    used = {"HP MANAGEMENT"}
    for n, rws in others:
        nm = re.sub(r"[\[\]:*?/\\]", "_", str(n or "Sheet"))[:31] or "Sheet"
        b, j = nm, 2
        while nm.upper() in {u.upper() for u in used}:
            nm = ("%s_%d" % (b[:28], j))
            j += 1
        used.add(nm)
        x = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet %s><sheetData>' % ns]
        for ri, r in enumerate(rws or [], start=1):
            x.append('<row r="%d">%s</row>' % (ri, "".join(_xv("%s%d" % (_tpl.col_letter(ci), ri), _cellv(c), 0)
                                                          for ci, c in enumerate(r))))
        x.append("</sheetData></worksheet>")
        sheets.append((nm, "".join(x)))
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook %s><bookViews><workbookView activeTab="0"/>'
          '</bookViews><sheets>' % ns]
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
          'spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/'
          'vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
    for i, (nm, _x) in enumerate(sheets, start=1):
        wb.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (_xw.escape(nm), i, i))
        rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                    'worksheet" Target="worksheets/sheet%d.xml"/>' % (i, i))
        ct.append('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-'
                  'officedocument.spreadsheetml.worksheet+xml"/>' % i)
    wb.append("</sheets></workbook>")
    rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                'styles" Target="styles.xml"/></Relationships>' % (len(sheets) + 1))
    ct.append("</Types>")
    root = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>')
    tmp = path + ".tmp.xlsx"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "".join(ct))
        z.writestr("_rels/.rels", root)
        z.writestr("xl/workbook.xml", "".join(wb))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rels))
        z.writestr("xl/styles.xml", styles)
        for i, (_nm, x) in enumerate(sheets, start=1):
            z.writestr("xl/worksheets/sheet%d.xml" % i, x)
    os.replace(tmp, path)
    return path


def write_template(path, cv, others):
    """HPDB berformat template persis (judul baris 1 berwarna seperti template, data baris 2, sel isian manual merah).
    3.15.29: selalu penulis XML murni Seranta (hasil sama di QGIS dan Simpul, tanpa openpyxl)."""
    manual = {(r, l) for r, l, _n, _v, _p in cv["manual"]}
    return _tulis_xlsx_template(path, cv, others, manual)


def _h(s):
    return html.escape(str(s))


def write_reports(out_dir, results, ref_info):
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M")
    xl = os.path.join(out_dir, "CEK_HPDB_%s.xlsx" % stamp)
    s1 = _xw.Sheet("Ringkasan", ["Cluster", "ID", "Status", "HP", "Temuan", "HPDB perbaikan", "Perlu isi manual",
                                 "HPDB asal"], [44, 13, 15, 7, 90, 50, 30, 60])
    s2 = _xw.Sheet("Perubahan", ["Cluster", "Baris baru", "Kolom", "Nama kolom", "Isi lama", "Isi baru", "Alasan"],
                   [40, 10, 7, 30, 28, 28, 50])
    s3 = _xw.Sheet("Isi manual", ["Cluster", "Baris baru", "Kolom", "Nama kolom", "Isi sekarang", "Yang perlu"],
                   [40, 10, 7, 30, 28, 60])
    for r in results:
        st = {"SESUAI": 9, "TIDAK SESUAI": 5}.get(r["status"], 6)
        s1.add([r["nama"], r["id"], r["status"], r["n"],
                "\n".join("[%s] %s: %s" % t for t in r["temuan"]), r.get("out", ""),
                ("%d sel" % len(r["manual"])) if r.get("out") else "", r["hpdb"]],
               [None, None, st, None, 2, None, None, None])
        for x in r["ubah"]:
            s2.add([r["nama"]] + list(x))
        for x in r["manual"]:
            s3.add([r["nama"]] + list(x))
    _xw.write(xl, [s1, s2, s3], title="Cek HPDB")
    # HTML ringkas dan informatif
    rows = []
    for r in results:
        col = {"SESUAI": "#1e7d4f", "TIDAK SESUAI": "#b3261e"}.get(r["status"], "#a15c00")
        items = "".join("<li class='%s'><b>%s</b> %s</li>" % (_h(t[0].lower()), _h(t[1]), _h(t[2])) for t in r["temuan"])
        fx = ""
        if r.get("out"):
            agg = {}
            for x in r["ubah"]:
                k = (x[1], x[2], x[5])
                agg[k] = agg.get(k, 0) + 1
            ch = "".join("<li>kolom %s %s &rarr; '%s': %d sel</li>" % (_h(k[0]), _h(k[1]), _h(k[2]), n)
                         for k, n in sorted(agg.items(), key=lambda kv: -kv[1])[:12])
            magg = {}
            for x in r["manual"]:
                k = (x[1], x[2], x[4])
                magg[k] = magg.get(k, 0) + 1
            mn = "".join("<li>kolom %s %s: %s (%d sel)</li>" % (_h(k[0]), _h(k[1]), _h(k[2]), n)
                         for k, n in sorted(magg.items(), key=lambda kv: -kv[1])[:8])
            fx = ("<div class='fix'><b>HPDB sesuai template:</b> <a href='file:///%s'>%s</a> &mdash; %s"
                  "<ul>%s</ul>%s</div>" % (
                      _h(r["out"].replace(os.sep, "/")), _h(os.path.basename(r["out"])),
                      "<span class='ok'>siap dikirim ulang (cek sekilas)</span>" if r.get("siap") else
                      "<span class='bad'>%d sel masih perlu diisi manual (merah)</span>" % len(r["manual"]),
                      ch or "<li>tidak ada nilai yang diubah</li>",
                      ("<b>Perlu diisi manual:</b><ul>%s</ul>" % mn) if mn else ""))
        rows.append("<section><h2><span class='st' style='background:%s'>%s</span> %s</h2>"
                    "<p class='meta'>ID %s &middot; %d HP &middot; %s</p><ul>%s</ul>%s</section>" % (
                        col, _h(r["status"]), _h(r["nama"]), _h(r["id"] or "-"), r["n"], _h(os.path.basename(r["hpdb"])),
                        items, fx))
    n_ok = sum(1 for r in results if r["status"] == "SESUAI")
    page = ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Cek HPDB</title><style>"
            "body{font:14px Segoe UI,Arial,sans-serif;margin:24px;color:#1d2a2b;background:#f6f8f8}"
            "h1{margin:0 0 4px}section{background:#fff;border:1px solid #dde3e3;border-radius:8px;padding:12px 16px;margin:12px 0}"
            "h2{font-size:16px;margin:0}.st{color:#fff;border-radius:4px;padding:2px 8px;font-size:12px;margin-right:6px}"
            ".meta{color:#5b6b6c;margin:4px 0}li.error b{color:#b3261e}li.warning b{color:#a15c00}li.info b{color:#2f6fb0}"
            ".fix{background:#eef6f1;border-radius:6px;padding:8px 12px}.ok{color:#1e7d4f;font-weight:600}"
            ".bad{color:#b3261e;font-weight:600}</style></head><body>"
            "<h1>Cek HPDB: template HP MANAGEMENT &amp; FINDIM</h1>"
            "<p class='meta'>%s &middot; %d cluster, %d sesuai &middot; FINDIM: %s &middot; Seranta v%s</p>"
            "<p class='meta'>Aturan: header A-BK sama persis dengan template (isi AK-BK bebas); C = IFORTE SOLUSI INFOTEK; T = JALAN/GANG/LORONG; "
            "X terisi; AC-AG sama persis dengan FINDIM; AH/AI koordinat; AJ = HOME/NON-HOME. Berkas asli vendor tidak diubah; "
            "HPDB perbaikan ada di folder hasil. Rincian tiap sel: %s</p>%s</body></html>" % (
                _dt.datetime.now().strftime("%d-%m-%Y %H:%M"), len(results), n_ok, _h(ref_info), _b.__version__,
                _h(os.path.basename(xl)), "".join(rows)))
    hp_ = os.path.join(out_dir, "CEK_HPDB_%s.html" % stamp)
    with open(hp_, "w", encoding="utf-8") as fh:
        fh.write(page)
    return hp_, xl


class CekPerbaikiHpdb(QgsProcessingAlgorithm):
    FOLDER, REF, TPL, FIX, OUT, OPEN = "FOLDER", "REF", "TEMPLATE", "FIX", "OUT", "OPEN"
    ARCHIVE = "ARCHIVE"

    def tr(self, s):
        return QCoreApplication.translate("CekPerbaikiHpdb", s)

    def createInstance(self):
        return CekPerbaikiHpdb()

    def name(self):
        return "cek_perbaiki_hpdb"

    def displayName(self):
        return self.tr("HPDB Check & Fix (template + FINDIM)")

    def group(self):
        return self.tr("FTTH Design")

    def groupId(self):
        return "ftth_design"

    def shortHelpString(self):
        return self.tr(
            "<p><b>Fast HPDB check, no KMZ needed</b> (seconds per cluster). Pick one cluster folder or a parent folder.</p>"
            "<p>Checks every homepass spreadsheet against the <b>HP MANAGEMENT template</b> (headers A-BK exactly, "
            "mandatory red cells) and the <b>area register (FINDIM)</b>: village, district, city, province and postal "
            "code must be written exactly as in FINDIM, the cluster ID must be in OLT CLUSTER, and the homepass count is "
            "compared with the folder name.</p>"
            "<p><b>Fix</b>: writes a new spreadsheet in the exact template layout (header row 2, data from row 3) into a "
            "separate subfolder <code>_HPDB_SESUAI_TEMPLATE</code> (one folder per cluster, same file name; skipped by "
            "Survey QC). Only values that are certain are changed "
            "(old column names, NON HOME to NON-HOME, JL/GG abbreviations, area names as in FINDIM); cells that need a "
            "person (empty house number, village not in FINDIM) are marked red. The vendor's original file is never "
            "changed. Report: HTML and Excel (every changed cell).</p>")

    def initAlgorithm(self, config=None):
        # 3.15.21 (arahan pengguna 4 Des 2026): sama dengan Survey QC - folder satu cluster, folder induk banyak cluster
        # (juga berisi .zip/.rar/.7z), atau SATU arsip berisi satu/banyak cluster; arsip diekstrak otomatis
        self.addParameter(QgsProcessingParameterFile(
            self.FOLDER, self.tr("Cluster folder, or a parent folder with many clusters (archives inside are extracted)"),
            behavior=_b.FOLDER_BEHAVIOR, optional=True))
        self.addParameter(QgsProcessingParameterFile(
            self.ARCHIVE, self.tr("OR one archive (.zip / .rar / .7z) with one or many clusters - extracted "
                                  "automatically next to the archive"),
            behavior=_b.FILE_BEHAVIOR, optional=True, fileFilter="Archive (*.zip *.rar *.7z *.ZIP *.RAR *.7Z)"))
        try:
            last = QgsSettings().value("seranta/ref_dir", "") or ""
            last = last if last and os.path.isdir(last) else None
        except Exception:
            last = None
        self.addParameter(QgsProcessingParameterFile(
            self.REF, self.tr("Reference data folder with the FINDIM workbook (remembered from Survey QC)"),
            behavior=_b.FOLDER_BEHAVIOR, optional=True, defaultValue=last))
        try:
            lt = QgsSettings().value("seranta/hpdb_template", "") or ""
            lt = lt if lt and os.path.isfile(lt) else None
        except Exception:
            lt = None
        self.addParameter(QgsProcessingParameterFile(
            self.TPL, self.tr("HPDB template workbook (HP MANAGEMENT + official area list; remembered, empty = search "
                              "the reference folder)"),
            behavior=_b.FILE_BEHAVIOR, optional=True, defaultValue=lt, fileFilter="Excel (*.xlsx *.xlsm)"))
        self.addParameter(QgsProcessingParameterBoolean(
            self.FIX, self.tr("Also write corrected HPDB files in the template layout (original files are not changed)"),
            defaultValue=True))
        p = QgsProcessingParameterFile(self.OUT, self.tr("Output folder (empty = subfolder _HPDB_SESUAI_TEMPLATE)"),
                                       behavior=_b.FOLDER_BEHAVIOR, optional=True)
        p.setFlags(p.flags() | _b.ADVANCED_FLAG)
        self.addParameter(p)
        p = QgsProcessingParameterBoolean(self.OPEN, self.tr("Open the report when finished"), defaultValue=True)
        p.setFlags(p.flags() | _b.ADVANCED_FLAG)
        self.addParameter(p)

    def processAlgorithm(self, parameters, context, feedback):
        root = self.parameterAsFile(parameters, self.FOLDER, context)
        arc = self.parameterAsFile(parameters, self.ARCHIVE, context) if self.ARCHIVE in parameters else ""
        if not arc and root and os.path.isfile(root) and root.lower().endswith(_arsip.ARC_EXT):
            arc = root          # path arsip ditempel / diseret ke isian folder
        has_ = lambda d_: bool(_b.hpdb_candidates(d_))   # noqa: E731
        if arc:
            if root and os.path.isdir(root):
                feedback.pushInfo("Both a folder and an archive were given: the archive is used.")
            try:
                root = _arsip.open_archive(arc, has_, _b.HPDB_NAME_RX, feedback)
            except _arsip.ArsipError as e:
                raise QgsProcessingException("ARCHIVE NOT OPENED: %s. Extract it manually, then pick the extracted "
                                             "folder." % e)
            if root.startswith("\\\\?\\") and len(root) < 250:
                root = root[4:]
            feedback.pushInfo("Archive %s -> checking folder %s" % (os.path.basename(arc), root))
        if not root or not os.path.isdir(root):
            raise QgsProcessingException("Pick a cluster folder (or parent folder), or an archive (.zip / .rar / .7z).")
        root = os.path.abspath(root)
        # arsip di dalam folder (satu atau banyak cluster, juga bertingkat) diekstrak dulu - sama dengan Survey QC
        try:
            _arsip.prepare(root, has_, _b.HPDB_NAME_RX, feedback)
        except Exception as e:
            _log.note(e)
            feedback.reportError("Archives in the folder could not be checked: %s" % e, fatalError=False)
        ref = self.parameterAsFile(parameters, self.REF, context) or ""
        if not ref or not os.path.isdir(ref):
            ref = _b.find_ref_dir(root) or ""
        if ref:
            try:            # 3.15.39: FINDIM dari tautan Google Sheets diperbarui di sini (proses berjalan dengan progres)
                _b._fonline.siapkan(ref, _b._cache_root(), feedback)
            except Exception as e:
                _log.note(e)
        fpath, fdate = find_findim(ref) if ref else (None, None)
        att = None
        if fpath:
            try:
                att = _b.load_attributes(fpath, feedback)
                QgsSettings().setValue("seranta/ref_dir", ref)
            except Exception as e:
                feedback.reportError("FINDIM not readable: %s" % e, fatalError=False)
        ref_info = ("%s (%s)" % (os.path.basename(fpath), fdate.strftime("%d-%m-%Y") if fdate else "-")) if fpath \
            else "tidak ditemukan"
        tpl = self.parameterAsFile(parameters, self.TPL, context) or ""
        tpl = tpl if tpl and os.path.isfile(tpl) else find_template(ref, os.path.dirname(root))
        master = None
        if tpl:
            try:
                master = load_master(tpl)
                if master:
                    QgsSettings().setValue("seranta/hpdb_template", tpl)
            except Exception as e:
                feedback.reportError("HPDB template not readable: %s" % e, fatalError=False)
        ref_info += "; template: %s" % (os.path.basename(tpl) if master else "tidak ditemukan (acuan tulisan "
                                        "wilayah dari FINDIM)")
        kmd = None
        kp = _b.find_kemendagri(ref)      # 3.15.32: tanpa folder referensi pun memakai salinan bawaan plugin
        if kp:
            try:
                kmd = _b.load_kemendagri(kp, att)
                ref_info += "; cadangan: %s" % os.path.basename(kp)
            except Exception as e:
                feedback.reportError("Kemendagri data not readable: %s" % e, fatalError=False)
        feedback.pushInfo("FINDIM: %s" % ref_info)
        dirs = cluster_dirs(root)
        if not dirs:
            raise QgsProcessingException("No homepass spreadsheet (HPDB) found in %s" % root)
        # awalan '_' : dilewati pencarian cluster Survey QC & alat ini (bukan cluster)
        out_dir = self.parameterAsFile(parameters, self.OUT, context) or os.path.join(root, "_HPDB_SESUAI_TEMPLATE")
        os.makedirs(out_dir, exist_ok=True)
        fix = self.parameterAsBool(parameters, self.FIX, context)
        results = []
        for k, d in enumerate(dirs):
            if feedback.isCanceled():
                break
            feedback.setProgress(100.0 * k / len(dirs))
            feedback.pushInfo("[%d/%d] %s" % (k + 1, len(dirs), os.path.basename(d)))
            try:
                r = check_cluster(d, att, out_dir if fix else None, feedback, master, kmd)
            except Exception as e:
                _log.note(e)
                r = {"folder": d, "nama": os.path.basename(d), "hpdb": "", "id": "", "status": "GAGAL", "n": 0,
                     "temuan": [("ERROR", "Berkas", "gagal dibaca: %s" % str(e)[:160])], "ubah": [], "manual": [],
                     "buang": []}
            for t in r["temuan"]:
                feedback.pushInfo("   [%s] %s: %s" % t)
            if r.get("out"):
                feedback.pushInfo("   -> %s (%d nilai diubah, %d sel perlu diisi manual)" % (
                    r["out"], len(r["ubah"]), len(r["manual"])))
            results.append(r)
        hp_, xl = write_reports(out_dir, results, ref_info)
        feedback.pushInfo("Report: %s" % hp_)
        if self.parameterAsBool(parameters, self.OPEN, context):
            try:
                from qgis.PyQt.QtGui import QDesktopServices
                from qgis.PyQt.QtCore import QUrl
                QDesktopServices.openUrl(QUrl.fromLocalFile(hp_))
            except Exception as e:
                _log.note(e)
        return {"OUTPUT": hp_, "EXCEL": xl, "FOLDER": out_dir}
