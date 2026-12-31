# -*- coding: utf-8 -*-
"""
One-page HTML QC summary (traffic lights, BAKP reminder + checklist, output files, full log).

Part of Seranta - FTTH Design Assistant.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. Licensed under GPL-3.0-or-later (see LICENSE).
"""
import html as _h
import json
import os
import re

_E = _h.escape
_ST = {True: ("OK", "ok"), False: ("CEK", "bad"), None: ("--", "na")}
_SEV = dict(zip(("ERROR", "WARNING", "INFO", "UNVERIFIED", "PASS", "CEK"), ("bad", "wrn", "inf", "unv", "ok", "bad")))
_SEVT = {"ERROR": "bad-t", "WARNING": "wrn-t", "CEK": "bad-t"}
LAST_HTML = {}          # path -> isi laporan yang baru ditulis (dipakai laporan_grup._embed)
SOFT_STD = {7}        # standar yang "tidak terpenuhi" berarti keputusan perencanaan, bukan kesalahan data

_CSS = """
:root{--ink:#14213d;--mut:#5b6474;--line:#dfe3ea;--ok:#1a7f37;--okb:#e7f5ea;--bad:#c62828;--badb:#fdecec;
--na:#6b7280;--nab:#f1f3f6;--warn:#8a5a00;--warnb:#fff4d6;--brand:#0B2A5B;--teal:#0E6E7E}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 "Segoe UI",Roboto,Arial,sans-serif;color:var(--ink);background:#f6f7f9}
header{background:linear-gradient(120deg,var(--brand),var(--teal));color:#fff;padding:18px 24px}
header h1{margin:0;font-size:20px}header .sub{opacity:.85;font-size:13px}
main{max-width:1100px;margin:0 auto;padding:18px 16px 40px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:14px 0}
h2{font-size:16px;margin:0 0 10px}
.warn{background:var(--warnb);border:2px solid #f2b705;color:var(--warn)}
.warn h2{color:var(--warn)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px}
.std{border-radius:10px;padding:10px 12px;border:1px solid var(--line)}
.std .t{font-weight:600}.std .v{font-size:12.5px;color:var(--mut)}
.std.ok{background:var(--okb);border-color:#b7e1c1}.std.bad{background:var(--badb);border-color:#f3b8b8}.std.na{background:var(--nab)}
.pill{display:inline-block;font-weight:700;font-size:11px;border-radius:99px;padding:1px 8px;margin-right:6px;color:#fff}
.pill.ok{background:var(--ok)}.pill.bad{background:var(--bad)}.pill.na{background:var(--na)}.pill.wrn{background:#e8590c}.pill.inf{background:#b08900}.pill.unv{background:#7c7c7c}
.wrn-t{color:#b54708}.small{font-size:12px;color:var(--mut)}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}
td input{transform:scale(1.25)}
ul{margin:6px 0 0 18px;padding:0}li{margin:2px 0}
.std .f{margin-top:8px;font-size:12.5px}.std .f ul{margin:4px 0 0 16px;padding:0}.std .f li{margin:2px 0;word-break:break-word}.go{font-size:11.5px;text-decoration:none;white-space:nowrap;margin-left:4px}.bad-t{color:var(--bad)}.na-t{color:var(--na)}
figure{display:inline-block;margin:6px;vertical-align:top;width:calc(50% - 14px);min-width:280px}
figure img{width:100%;border:1px solid var(--line);border-radius:6px}figcaption{font-size:12px;color:var(--mut);text-align:center}
pre{white-space:pre-wrap;font:12px/1.45 Consolas,monospace;background:#fbfbfc;border:1px solid var(--line);border-radius:8px;padding:10px;max-height:520px;overflow:auto}
.btn{display:inline-block;border:1px solid var(--line);background:#fff;border-radius:8px;padding:6px 12px;cursor:pointer;font:inherit}
.files code{background:#eef1f5;border-radius:4px;padding:1px 5px}
footer{font-size:11.5px;color:var(--mut);text-align:center;margin-top:18px}
@media print{.btn{display:none}body{background:#fff}.card{break-inside:avoid}}
"""


# 3.15.8: kepala laporan yang mudah dipahami awam - arti keputusan, langkah perbaikan bernomor (satu per jenis temuan,
# alasan reject lebih dulu) dan daftar istilah. Kartu standar, F-xxxx, peta dan remarks TIDAK berubah.
_DECISION_MEAN = {
    "REJECT": "Data survei dikembalikan ke vendor: perbaiki langkah bertanda <b>alasan reject</b> di bawah, lalu kirim ulang.",
    "APPROVE": "Data survei bisa dipakai untuk desain. Catatan berwarna biru hanya informasi.",
}
_DECISION_MID = ("Data boleh lanjut ke desain, tetapi catatan di bawah harus dibereskan atau dikonfirmasi ke vendor "
                 "sebelum desain dikirim.")
_GLOSSARY = (
    ("HP / homepass", "rumah atau bangunan yang akan bisa berlangganan internet."),
    ("HPDB", "daftar homepass (Excel) dari vendor survei: satu baris per rumah, dengan koordinat."),
    ("KMZ cluster", "peta survei (Google Earth) berisi titik HP, tiang, jalur kabel dan batas cluster."),
    ("Boundary / Funnel", "batas wilayah cluster (dari vendor) / batas wilayah layanan yang disetujui (dari tim)."),
    ("BAKP", "berita acara kesepakatan perizinan: surat izin warga/RT-RW yang ditandatangani dan distempel."),
    ("TSSR", "laporan survei lapangan (Word) berisi jumlah HP, foto dan kondisi lokasi."),
    ("NP / EP", "tiang baru (new pole) / tiang yang sudah ada (existing pole)."),
    ("Span / rentang", "jarak antar dua tiang berurutan; batas umum 60 m (di beberapa daerah 50 m)."),
    ("FDT / colo", "kotak distribusi optik di jaringan yang ada; 'colo' = cluster ini disambungkan ke FDT itu."),
    ("1 PIC", "beberapa cluster yang dirancang satu orang sebagai satu jaringan, jadi dinilai bersama."),
    ("FINDIM", "data wilayah resmi (kelurahan, kecamatan, kota) yang dipakai untuk mencocokkan alamat HPDB."),
    ("OSM", "OpenStreetMap: peta jalan dan rel terbuka yang dipakai untuk cek persilangan jalan tol/rel."),
)
_SEV_RANK = {"ERROR": 0, "WARNING": 1, "UNVERIFIED": 2, "INFO": 3}


def _steps(by_std, blk, status, X, judul, limit=12):
    """Langkah perbaikan bernomor: satu per jenis temuan (kode), alasan reject dulu, lalu ERROR, WARNING. INFO tidak."""
    grp = {}
    for k, lst in (by_std or {}).items():
        for t in lst:
            sev, lab = t[0], t[1]
            kind = t[5] if len(t) > 5 else ""
            if sev not in ("ERROR", "WARNING"):
                continue
            key = kind or lab
            g = grp.setdefault(key, {"sev": sev, "lab": lab, "n": 0, "std": k, "kind": kind})
            g["n"] += 1
            if _SEV_RANK.get(sev, 9) < _SEV_RANK.get(g["sev"], 9):
                g["sev"] = sev

    def is_blk(kind):
        return bool(kind) and any(kind == b_ or (b_.endswith("_") and kind.startswith(b_)) for b_ in (blk or []))
    # 3.15.8: urutan SAMA dengan remarks (REMARKS.txt/CSV/Word): prioritas remarks.PRIORITY, alasan reject dulu. Dulu
    # diurutkan per tingkat/standar sehingga alasan nomor 1-3 di HTML berbeda dari kalimat remarks (uji 24 Nov 2026)
    try:
        from . import remarks as _rm
    except ImportError:
        import remarks as _rm

    def prio(kind):
        k = _rm._group_key(kind) if kind else None
        return _rm.PRIORITY.index(k) if k in _rm.PRIORITY else len(_rm.PRIORITY)
    rows = sorted(grp.values(), key=lambda g: (not is_blk(g["kind"]), prio(g["kind"]), _SEV_RANK.get(g["sev"], 9),
                                               g["std"], g["lab"]))
    head = _DECISION_MEAN.get(status, _DECISION_MID) if status else ""
    if not rows:
        body = "<p class='lead'>Tidak ada temuan yang perlu diperbaiki.</p>"
    else:
        lis = []
        for g in rows[:limit]:
            _arti, aksi = X.tool1_kind_text(g["kind"])
            reason = is_blk(g["kind"]) if blk else (g["sev"] == "ERROR")
            tag = " <b style='color:#c62828'>(alasan reject)</b>" if (status == "REJECT" and reason) else ""
            where = ("<a href='#s%d'>standar %d</a>" % (g["std"], g["std"])) if g["std"] else "<a href='#s0'>jalur &amp; tiang</a>"
            lis.append("<li><b>%s</b>%s - %d titik (%s).%s</li>" % (
                _E(g["lab"]), tag, g["n"], where, (" <span class='small'>Yang dilakukan: %s</span>" % _E(aksi)) if aksi else ""))
        more = ("<p class='small'>+%d jenis temuan lain: lihat kartu standar di bawah.</p>" % (len(rows) - limit)
                if len(rows) > limit else "")
        body = "<ol>%s</ol>%s" % ("".join(lis), more)
    return ("<section class='block' id='langkah'><h2>Apa yang harus dilakukan</h2>%s%s<p class='small'>Klik nama standar "
            "untuk melihat lokasi tiap titik (F-xxxx) di peta.</p></section>" % (
                ("<p class='lead'>%s</p>" % head) if head else "", body))


_RINGKAS_CSS = """<style>
.rj{background:#fff;color:#161616;border:1px solid #e0e0e0;border-radius:12px;padding:14px 16px;margin:14px 0}
.rj p,.rj td{color:#262626}
.rj h2{margin:0 0 4px;color:#a2191f}.rj .lead{margin:0 0 10px;color:#393939}
.rj table{width:100%;border-collapse:collapse}.rj td,.rj th{border-top:1px solid #e0e0e0;padding:8px 6px;vertical-align:top;text-align:left}
.rj th{font-size:12px;color:#393939;background:#f4f4f4;border-top:0}.rj td.no{width:28px;font-weight:700;text-align:center}
.rj .jd{font-weight:700;color:#a2191f}.rj .ri{margin:2px 0}.rj .bk{margin:2px 0;font-size:13px}.rj .bk b{color:#161616}
.rj .bk .btn{padding:1px 7px;font-size:12px;margin-left:4px}.rj .bk .map{font-size:12px}
.rj .fx{margin:3px 0 0;color:#0043ce;font-size:13px}.rj .ln{font-size:12px;color:#6f6f6f}
.rj td.pt{width:230px}.rj td.pt img{width:220px;border:1px solid #e0e0e0;border-radius:6px;display:block}
.rj .np{font-size:12px;color:#8d8d8d;font-style:italic}.rj .ok{color:#198038;font-weight:700}
.rj .ak{margin:6px 0 0;font-size:13px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.rj .ak code{font-size:12px;background:#f4f4f4;padding:1px 5px;border-radius:4px}.rj .ak .btn{padding:2px 8px;font-size:12px}
.dt-btn{margin:6px 0 0}.lipat{position:absolute;left:-300vw;top:0;width:min(1180px,96vw)}
.lipat.buka{position:static;left:auto;width:auto}
@media print{.lipat:not(.buka){display:none}.dt-btn{display:none}.rj td.pt img{width:180px}}
@media (max-width:720px){.rj td.pt{width:auto;display:block}.rj td.pt img{width:100%}}
</style>"""


# koordinat desimal "lat, lon" di teks bukti (tikor 0.580599, 123.072988 / -6.2345678,107.1234567)
_LL_RX = re.compile(r"(?<![\d.])(-?\d{1,2}\.\d{4,}),\s*(-?\d{1,3}\.\d{4,})(?![\d.])")


def _ringkasan(rm, snaps):
    """3.15.29: halaman pertama HTML = ringkasan alasan REJECT (sama persis dengan Word 1 halaman)."""
    try:
        from . import report_ui as U
    except ImportError:
        import report_ui as U
    st = (rm or {}).get("status") or ""
    rows = (rm or {}).get("ringkas") or []
    if st == "REJECT" and not rows:
        # pengaman: Word/peta tidak dibuat -> pakai alasan remarks apa adanya (status REJECT tidak boleh tampil 'tidak ada')
        rows = [{"judul": a.get("judul"), "rincian": a.get("rincian"), "bukti": [], "aksi": ""}
                for a in (rm.get("alasan") or [])] or [{"judul": "Alasan reject", "rincian": rm.get("text") or "-"}]
    if st != "REJECT" or not rows:
        return ("<section class='rj'><h2 style='color:#198038'>Tidak ada alasan reject</h2><p class='lead'>Status: "
                "<span class='ok'>%s</span>. Data survei bisa dilanjutkan ke desain.</p></section>" % _E(st or "-"))
    trs = []

    def _bukti(b):
        # 3.15.43 (arahan pengguna 11 Des 2026): setiap bukti yang menyebut tikor punya tombol salin + tautan peta,
        # juga alasan tanpa gambar peta (mis. jarak HP ke tiang: 'tikor 0.580599, 123.072988'); dulu hanya baris Lokasi
        # alasan bergambar yang punya tombol, jadi tikor harus disalin manual
        t = "<p class='bk'><b>Bukti:</b> %s" % _E(b)
        for m in _LL_RX.finditer(b or ""):
            la, lo = float(m.group(1)), float(m.group(2))
            if abs(la) <= 90 and abs(lo) <= 180:
                ll_ = "%s, %s" % (m.group(1), m.group(2))
                t += (" <button class='btn' type='button' data-copy='%s' title='Salin koordinat lat, lon %s'>Salin "
                      "koordinat</button> %s" % (ll_, ll_, U.map_link(lo, la)))
        return t + "</p>"
    for k, r in enumerate(rows, 1):
        bk = "".join(_bukti(b) for b in (r.get("bukti") or [])[:2])
        if r.get("n_lain"):
            bk += "<p class='ln'>+%d lokasi lain dengan masalah sama (lihat detail di bawah)</p>" % r["n_lain"]
        fx = ("<p class='fx'><b>Perbaikan:</b> %s</p>" % _E(r["aksi"])) if r.get("aksi") else ""
        # 3.15.30 (arahan pengguna 7 Des 2026: 'copy koordinat dan lain-lain yang tadinya ada ... jangan hilang'):
        # tiap alasan berpeta langsung punya koordinat + tombol salin, Google Maps/Earth, dan tautan ke temuannya
        fid_ = r.get("fid_img") or r.get("fid_sp") or (r.get("fids") or [None])[0]
        ak = []
        if r.get("fid_img") and r.get("lat") is not None:
            ll_ = "%.6f, %.6f" % (r["lat"], r["lon"])
            ak.append("<b>Lokasi:</b> <code>%s</code> <button class='btn' type='button' data-copy='%s' title='Salin "
                      "koordinat lat, lon'>Salin koordinat</button> %s" % (ll_, ll_, U.map_link(r["lon"], r["lat"])))
        if fid_:
            ak.append("<a href='#%s' title='Buka temuan ini di daftar lengkap (peta, data sumber, aturan vs nilai)'>"
                      "Lihat temuan %s</a>" % (_E(fid_), _E(fid_)))
        fx += ("<p class='ak'>%s</p>" % " &nbsp;·&nbsp; ".join(ak)) if ak else ""
        img = snaps.get(r.get("fid_img")) if r.get("fid_img") else None
        pt = ("<img src='%s' alt='Peta bukti %s'>" % (img, _E(r["fid_img"]))) if img else \
            "<span class='np'>tanpa peta (data tabel/berkas)</span>"
        trs.append("<tr><td class='no'>%d</td><td><div class='jd'>%s</div><p class='ri'>%s</p>%s%s</td><td class='pt'>%s"
                   "</td></tr>" % (k, _E(r.get("judul") or ""), _E(r.get("rincian") or ""), bk, fx, pt))
    return ("<section class='rj' id='ringkas'><h2>%d alasan reject</h2><p class='lead'><b>Remarks:</b> %s</p>"
            "<table><tr><th>No</th><th>Alasan reject, bukti, dan perbaikan</th><th>Peta bukti</th></tr>%s</table>"
            "</section>" % (len(rows), _E(rm.get("text") or ""), "".join(trs)))


def _glossary():
    rows = "".join("<tr><td><b>%s</b></td><td>%s</td></tr>" % (_E(a), _E(b)) for a, b in _GLOSSARY)
    return ("<section class='block'><details class='plain'><summary>Arti istilah di laporan ini</summary>"
            "<div class='scroll'><table>%s</table></div></details></section>" % rows)


_PM_JS = """<script>(function(){var D=%s,K="seranta-drop-"+D.id+"-"+D.sidik,sel=[].slice.call(document.querySelectorAll("#pesan-mitra select")),
H=document.getElementById("pm-hasil"),C=document.getElementById("pm-salin"),S=document.getElementById("pm-simpan"),s={};
try{s=JSON.parse(localStorage.getItem(K)||"{}")}catch(e){}
function m(x){return x.toFixed(1).replace(".",",")+" m"}
function upd(){var n=0,j=[];sel.forEach(function(e,i){var r=D.rumah[i],v=e.value===""?-1:+e.value;if(v<0)return;n++;
if(r.tiang[v][1]>D.batas)j.push((r.no||("baris "+r.baris))+" "+m(r.tiang[v][1]));});
S.disabled=!n;var q=n===sel.length?(j.length?D.jauh:D.aman):null;C.hidden=!q;
if(!q){H.textContent=n?("Terjawab "+n+" dari "+sel.length+" rumah."+(j.length?" Lewat batas: "+j.join(", ")+".":"")):"Belum ada jawaban.";return;}
C.dataset.copy=q[1];H.innerHTML="";var b=document.createElement("b");b.textContent="Hasil setelah jawaban: "+q[0];
b.style.color=q[0]==="REJECT"?"#c62828":"#1a7f37";H.appendChild(b);
H.appendChild(document.createTextNode((j.length?" (lewat batas "+D.batas+" m: "+j.join(", ")+")":" (semua drop dalam batas "+D.batas+" m)")+". "+q[1]));}
sel.forEach(function(e,i){var k=D.rumah[i].baris;if(s[k]!==undefined&&e.querySelector('option[value="'+s[k]+'"]'))e.value=s[k];
e.addEventListener("change",function(){s[k]=e.value;try{localStorage.setItem(K,JSON.stringify(s))}catch(x){}upd();});});
S.addEventListener("click",function(){var L=["# sidik "+D.sidik].concat(D.lama);sel.forEach(function(e,i){var r=D.rumah[i];
if(e.value!=="")L.push("baris "+r.baris+" ("+(r.no||"-")+") = "+r.tiang[+e.value][0]);});
var a=document.createElement("a");a.href=URL.createObjectURL(new Blob([L.join("\\r\\n")+"\\r\\n"],{type:"text/plain"}));
a.download="KONFIRMASI_DROP_"+(D.id||"CLUSTER")+".txt";document.body.appendChild(a);a.click();a.remove();
setTimeout(function(){URL.revokeObjectURL(a.href)},4000);});
upd();})();</script>"""


def _pesan_mitra(pm):
    """3.15.76: pertanyaan arah drop: salin pesan, pilih jawaban mitra, status dan remarks langsung keluar (tanpa jalankan ulang)."""
    if not pm or not pm.get("rumah") or not pm.get("aman") or not pm.get("jauh"):
        return ""
    bar = []
    for r in pm["rumah"]:
        nama = _E(str(r["no"] or "baris %d" % r["baris"]))
        opsi = "".join("<option value='%d'>%s (%s m%s)</option>" % (
            i, _E(str(n)), ("%.1f" % x).replace(".", ","), ", lewat batas" if x > pm["batas"] else "")
            for i, (n, x) in enumerate(r["tiang"]))
        bar.append("<p style='margin:0 0 8px'><label>Rumah <b>%s</b> ditarik dari "
                   "<select style='font:inherit;padding:5px 8px;max-width:100%%'><option value=''>belum dijawab</option>%s</select>"
                   "</label></p>" % (nama, opsi))
    data = json.dumps(pm, ensure_ascii=False).replace("<", "\\u003c")
    return ("<section class='block' id='pesan-mitra'><h2>Tanya mitra: drop ditarik dari tiang mana?</h2>"
            "<p class='lead'>Kirim pesannya, lalu pilih jawaban mitra di bawah. Status dan remarks langsung keluar.</p>"
            "<p><button class='btn pri' type='button' data-copy='%s'>Salin pesan untuk mitra</button></p>%s"
            "<p id='pm-hasil' role='status' style='margin:12px 0'></p>"
            "<p><button class='btn pri' type='button' id='pm-salin' data-copy='' hidden>Salin remarks</button> "
            "<button class='btn' type='button' id='pm-simpan' disabled>Simpan jawaban</button></p>"
            "<p class='small'>Simpan jawaban hanya perlu bila Word dan laporan ingin ikut diperbarui: simpan, lalu jalankan Seranta "
            "lagi. Di QGIS dan Simpul berkas di folder Downloads terbaca sendiri; di Seranta Web masukkan ke folder cluster.</p>"
            "</section>" % (_E(pm["teks"]), "".join(bar))) + _PM_JS.replace("%s", data, 1)


def build(path, meta, std, judul, extra_lines, bakp, files, full_text):
    """meta: dict(product, version, author, cluster, kode, cl_id, date, profile, qc_by_std, qc_counts, qc_params, refs,
    ref_dir, qc_profile_id, rule_version); std: {k: (ok, text)}, judul: {k: title}, bakp: dict dari bakp.check_cluster
    atau None, files: [(label, filename)], full_text: laporan teks lengkap."""
    try:
        from . import report_ui as U
        from . import penjelasan as X
    except ImportError:
        import report_ui as U
        import penjelasan as X
    U.reset_ids()
    by_std = meta.get("qc_by_std") or {}
    fid_map = meta.get("fid_map") or {}          # (kind, lon7, lat7, ket) -> F-0001 (sama dengan QC_TEMUAN & Word)
    snaps = meta.get("snaps") or {}              # F-0001 -> data URI gambar peta
    evid = meta.get("evidence") or {}            # F-0001 -> bukti terstruktur (aturan vs nilai, kutipan data sumber, jejak)
    blk = (meta.get("remarks") or {}).get("blocking") or []      # kode temuan yang menjadi alasan reject (remarks.py)
    counts = {}
    for st, _no, _lab, n, _ex, _src, _slug in (meta.get("qc_counts") or []):
        sv = "ERROR" if st == "CEK" else st
        counts[sv] = counts.get(sv, 0) + n

    def std_sev(k):
        ok = std.get(k, (None,))[0]
        if ok is True:
            return "PASS"
        if ok is None:
            return "UNVERIFIED"
        sevs = [t[0] for t in by_std.get(k, [])]
        # standar 7 (colo FDT) adalah keputusan perencanaan (FDT baru / bagi ke beberapa FDT), bukan kesalahan data
        return min(sevs, key=lambda v: U.SEV_ORDER.index(v) if v in U.SEV_ORDER else 9) if sevs else (
            "WARNING" if k in SOFT_STD else "ERROR")

    def finds(lst, limit=None):
        # 3.15.6: SEMUA temuan didaftar di kartu standarnya (dulu 40 per standar, sisanya "+N titik lain"), sehingga
        # HTML saja sudah lengkap dan sama dengan Word dan QC_TEMUAN.shp tanpa perlu mengunduh Word.
        limit = len(lst) if limit is None else limit
        if not lst:
            return ""
        lis = []
        for t in lst[:limit]:
            sev, lab, ket, lat, lon = t[:5]
            kind = t[5] if len(t) > 5 else ""
            if sev != "ERROR" and kind and any(kind == b_ or (b_.endswith("_") and kind.startswith(b_)) for b_ in blk):
                lab += " (alasan reject)"
            arti, aksi = X.tool1_kind_text(kind)
            fid = fid_map.get((kind, lon, lat, ket))
            lis.append(U.finding_li(sev, lab, "", ket, aksi, ("<code>%s</code> %s" % (_E(kind), _E(arti))) if kind else "",
                                    (lon, lat), fid=fid, snap=snaps.get(fid), ev=evid.get(fid)))
        more = ("<li class='more'>+%d titik lain. Semua titik ada di folder QC (QGIS), QC_TEMUAN.kmz dan panel Navigator QC.</li>"
                % (len(lst) - limit)) if len(lst) > limit else ""
        return "<ul class='finds'>%s%s</ul>" % ("".join(lis), more)

    keys = sorted(judul)
    order = sorted(keys, key=lambda k: (U.SEV_ORDER.index(std_sev(k)), k))
    cards, items = [], []
    for k in order:
        sev = std_sev(k)
        ex = X.TOOL1_STD.get(k, {})
        c = {}
        for t in by_std.get(k, []):
            c[t[0]] = c.get(t[0], 0) + 1
        if sev == "PASS" and not c:
            c = {}
        anchor = "s%d" % k
        items.append((anchor, "%d. %s" % (k, judul[k].split(" (")[0][:16]), sev))
        txt = str(std.get(k, (None, "-"))[1])
        cards.append(U.rule_card(anchor, sev, "%d. %s" % (k, judul[k]), U.plain(txt), c, ex.get("cek", ""), ex.get("alasan", ""),
                                 ex.get("tindakan", ""), finds(by_std.get(k, [])), is_open=sev in ("ERROR", "WARNING")))
    gen = by_std.get(0, [])
    if gen:
        c = {}
        for t in gen:
            c[t[0]] = c.get(t[0], 0) + 1
        sev = min(c, key=lambda v: U.SEV_ORDER.index(v) if v in U.SEV_ORDER else 9)
        items.append(("s0", "Jalur & tiang", sev))
        cards.append(U.rule_card(
            "s0", sev, "Jalur kabel dan tiang (pemeriksaan tambahan)", "%d temuan" % len(gen), c,
            "Ujung jalur, belokan dan percabangan tanpa tiang, tiang nganggur, kabel rendah, dan peluang efisiensi.",
            "Hal-hal ini tidak masuk standar review bernomor, tetapi menentukan apakah jalur bisa dibangun dengan rapi.",
            "Perbaiki yang berwarna merah/kuning; yang biru adalah saran penghematan.", finds(gen),
            is_open=sev in ("ERROR", "WARNING")))
    extra = "".join("<li>%s</li>" % _E(x.strip()) for x in extra_lines if x.strip())
    sec = []
    if extra:
        sec.append("<section class='block'><h2>Catatan tambahan</h2><div class='stat'><ul>%s</ul></div></section>" % extra)
    qcc = meta.get("qc_counts") or []
    if qcc:
        rows = "".join("<tr><td>%s</td><td>%s</td><td>%s<br><code>QC/%s.shp</code></td><td class='n'>%d</td><td>%s</td>"
                       "<td>%s</td></tr>" % (U.chip("ERROR" if st == "CEK" else st), no or "-", _E(lab), _E(slug), n, _E(ex_),
                                            _E(srcs)) for st, no, lab, n, ex_, srcs, slug in qcc)
        sec.append("<section class='block'><h2>Ringkasan semua jenis temuan</h2><p class='lead'>Satu baris per jenis temuan. "
                   "Lokasi tiap titik ada di folder <code>QC</code> (satu layer per jenis). Di QGIS, panel <b>Navigator QC</b> "
                   "membawa peta langsung ke titik temuan. Untuk aplikasi peta lain pakai <code>QC_TEMUAN.kmz</code>.</p>"
                   "<div class='scroll'><table><tr><th>Tingkat</th><th>Std</th><th>Jenis dan file</th><th class='n'>Jumlah</th>"
                   "<th>Contoh</th><th>Dasar aturan</th></tr>%s</table></div></section>" % rows)
    refs = meta.get("refs") or []
    if meta.get("ref_dir"):
        rr = "".join("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            U.chip("PASS", "ada") if fl_ else U.chip("ERROR", "tidak ada"), _E(lab), _E(", ".join(fl_)) if fl_ else "-")
            for lab, fl_ in refs)
        hint = "" if (refs and refs[0][1]) else ("<div class='unvbox'><b>Funnel tidak ditemukan.</b> Tanpa file Funnel, standar 2 "
                                                 "dan 5 tidak dicek. Tambahkan file Funnel ke folder referensi.</div>")
        sec.append("<section class='block'><h2>Data referensi yang dipakai</h2><p class='lead'>Folder <code>%s</code></p>"
                   "<div class='scroll'><table><tr><th>Status</th><th>Data</th><th>File</th></tr>%s</table></div>%s</section>"
                   % (_E(meta["ref_dir"]), rr, hint))
    else:
        sec.append("<section class='block'><h2>Data referensi belum dipilih</h2><div class='unvbox'><b>Beberapa standar belum bisa "
                   "dicek.</b> Isian folder referensi kosong, sehingga Funnel (standar 2 dan 5), jaringan existing (6 dan 7) dan "
                   "data wilayah (3) tidak dicek. Pilih folder referensi tim di isian 2 lalu jalankan ulang.</div></section>")
    bk_html = ""
    if bakp is not None:
        fname = os.path.basename(bakp.get("file") or "") or "Belum ada. Minta BAKP ke vendor survei."
        its = "".join("<li>%s</li>" % _E(U.plain(t)) for _k, o, t in bakp.get("items", []))
        rows = "".join("<tr><td><input type='checkbox' data-k='%d' aria-label='Sudah dicek'></td><td><b>%s</b></td><td>%s</td>"
                       "<td>%s</td></tr>" % (i, _E(a), _E(str(b)), _E(c)) for i, (a, b, c) in enumerate(bakp.get("checklist", [])))
        imgs = "".join("<figure style='margin:8px 0'><img style='max-width:100%%;border:1px solid var(--line);border-radius:8px' "
                       "src='data:image/jpeg;base64,%s' alt='BAKP halaman %s'><figcaption class='src'>BAKP halaman %s</figcaption>"
                       "</figure>" % (b64, no, no) for no, b64 in bakp.get("pages", []))
        bk_html = ("<section class='block' id='bakp'><h2>Periksa BAKP sebelum desain dikirim</h2><p class='lead'>File: <b>%s</b>. "
                   "Bandingkan isian tulisan tangan di BAKP dengan nilai seharusnya, lalu centang. Centang tersimpan di browser ini."
                   "</p>%s<div class='scroll'><table><tr><th>Sudah</th><th>Butir</th><th>Nilai seharusnya</th><th>Catatan</th></tr>"
                   "%s</table></div><p id='bk-done' style='font-weight:600'></p>%s</section>" % (
                       _E(fname), ("<div class='stat'><ul>%s</ul></div>" % its) if its else "", rows,
                       ("<details class='plain'><summary>Lihat halaman BAKP</summary>%s</details>" % imgs) if imgs else ""))
    sec.append(bk_html)
    prm = meta.get("qc_params") or []
    if prm:
        rows_p = "".join("<tr><td><code>%s</code></td><td class='n'>%s %s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            _E(k), _E(str(v)), _E(u or ""), _E(d), _E(src), U.chip("PASS", "disahkan") if st == "APPROVED"
            else U.chip("UNVERIFIED", "parameter rekayasa")) for k, v, u, d, src, st in prm)
        sec.append("<section class='block'><details class='plain'><summary>Profil standar %s (versi aturan %s): dasar setiap "
                   "angka</summary><div class='scroll'><table><tr><th>Parameter</th><th class='n'>Nilai</th><th>Dasar</th>"
                   "<th>Sumber</th><th>Status</th></tr>%s</table></div></details></section>" % (
                       _E(meta.get("qc_profile_id", "")), _E(meta.get("rule_version", "")), rows_p))
    fl = "".join("<tr><td>%s</td><td><code>%s</code></td></tr>" % (_E(a), _E(b)) for a, b in files)
    sec.append("<section class='block'><h2>File input untuk desain otomatis</h2><p class='lead'>Semua file ada di folder yang sama "
               "dengan laporan ini.</p><div class='scroll'><table><tr><th>Isi</th><th>File</th></tr>%s</table></div></section>" % fl)
    sec.append("<section class='block'><details class='plain'><summary>Laporan lengkap (teks)</summary><pre>%s</pre></details>"
               "</section>" % _E(full_text))
    n_bad = sum(1 for k in keys if std_sev(k) in ("ERROR", "WARNING"))
    n_unv = sum(1 for k in keys if std_sev(k) == "UNVERIFIED")
    if n_bad:
        verdict = "<b>%d dari %d standar review perlu dicek</b> sebelum data dipakai untuk desain%s." % (
            n_bad, len(keys), (", dan %d belum bisa dicek" % n_unv) if n_unv else "")
    elif n_unv:
        verdict = "Tidak ada pelanggaran, tetapi <b>%d standar belum bisa dicek</b> karena datanya belum ada." % n_unv
    else:
        verdict = "Semua %d standar review terpenuhi. Data siap dipakai untuk desain." % len(keys)
    # 3.15.3: keputusan review (Reject / Approve dengan catatan / Approve) dan remarks yang SAMA PERSIS dengan REMARKS.txt,
    # REMARKS_BATCH.csv, laporan gabungan dan Word ditulis paling atas. Dulu kepala laporan hanya menghitung standar yang
    # perlu dicek, sehingga pembaca HTML tidak melihat keputusan dan bisa menyimpulkan berbeda dari remarks.
    rm = meta.get("remarks") or {}
    if rm.get("status"):
        col = {"REJECT": "#c62828", "APPROVE": "#1a7f37"}.get(rm["status"], "#b54708")
        verdict = ("<span style='display:block;font-size:1.15em;font-weight:700;color:%s'>Hasil QC: %s</span>" % (
                       col, _E({"REJECT": "REJECT", "APPROVE": "APPROVE"}.get(rm["status"], "APPROVE DENGAN CATATAN"))))
    steps_html = _steps(by_std, blk, rm.get("status"), X, judul) + _glossary()
    js = """<script>(function(){var key="seranta-bakp-"+%s,boxes=[].slice.call(document.querySelectorAll("input[data-k]"));
function load(){try{return JSON.parse(localStorage.getItem(key)||"{}")}catch(e){return {}}}
function save(s){try{localStorage.setItem(key,JSON.stringify(s))}catch(e){}}
function upd(){var n=boxes.filter(function(b){return b.checked}).length,el=document.getElementById("bk-done");
if(el){el.textContent=n===boxes.length&&n?"Semua butir BAKP sudah dicek.":(n+" dari "+boxes.length+" butir sudah dicek.");}}
var s=load();boxes.forEach(function(b){b.checked=!!s[b.dataset.k];b.addEventListener("change",function(){s[b.dataset.k]=b.checked;save(s);upd();});});upd();})();
</script>""" % repr(str(meta.get("kode", "")) + "-" + os.path.basename((bakp or {}).get("file") or ""))
    # 3.15.29 (arahan pengguna 7 Des 2026): paling atas = ringkasan alasan REJECT (sama dengan Word halaman 1).
    # 3.15.30 (arahan pengguna 7 Des 2026: 'yang membantu jangan hilang'): rincian untuk reviewer (langkah, peta, kartu
    # standar dengan tombol Koordinat / Salin tautan / Salin gambar / Data sumber) kembali TERBUKA di bawah ringkasan;
    # tombol tetap bisa menyembunyikannya.
    detail = steps_html + (meta.get("map_html") or "") + U.howto() + "".join(cards) + "".join(sec)
    body_ = (_RINGKAS_CSS + _ringkasan(rm, snaps) + _pesan_mitra(meta.get("pesan_mitra")) +
             "<button type='button' class='btn dt-btn' id='dt-btn' aria-expanded='true' aria-controls='detail'>Sembunyikan "
             "detail lengkap</button>"
             "<div id='detail' class='lipat buka' aria-hidden='false'>%s</div>" % detail)
    js += """<script>(function(){var b=document.getElementById("dt-btn"),d=document.getElementById("detail");if(!b||!d)return;
function buka(on){d.classList.toggle("buka",on);d.setAttribute("aria-hidden",on?"false":"true");b.setAttribute("aria-expanded",on?"true":"false");
b.textContent=on?"Sembunyikan detail lengkap":"Tampilkan detail lengkap untuk reviewer (peta, semua standar, semua temuan)";
window.dispatchEvent(new Event("resize"));}
b.addEventListener("click",function(){buka(!d.classList.contains("buka"));});
function bk(){if(!d.classList.contains("buka"))buka(true);}
var q=document.getElementById("q"),u=document.getElementById("undone"),x=document.getElementById("xall");
if(q)q.addEventListener("input",function(){if(q.value)bk();});if(u)u.addEventListener("change",function(){if(u.checked)bk();});
if(x)x.addEventListener("click",bk);
document.addEventListener("click",function(e){var a=e.target.closest&&e.target.closest("a[href^='#']");if(!a)return;
var t=document.getElementById(a.getAttribute("href").slice(1));if(t&&d.contains(t)&&!d.classList.contains("buka")){buka(true);setTimeout(function(){t.scrollIntoView();},30);}});
})();</script>"""
    doc = U.page("QC %s" % meta.get("kode", ""), "QC data survei sebelum desain", meta.get("cluster", ""), verdict,
                 # 3.15.30: tombol saring tingkat + 'Jalur aturan' (titik tiap standar) dan profil desain kembali di
                 # kepala laporan (3.15.29 mengirim None/[] sehingga keduanya hilang)
                 [("Kode cluster", meta.get("kode", "")), ("ID", meta.get("cl_id", "")), ("Dibuat", meta.get("date", "")),
                  ("Profil desain", meta.get("profile", "")),
                  ("Alat", "%s v%s" % (meta.get("product", ""), meta.get("version", "")))],
                 counts, items, body_,
                 "%s v%s. &copy; 2026 %s, GPL-3.0-or-later. Hasil QC adalah alat bantu; keputusan desain tetap pada desainer "
                 "dan reviewer." % (_E(meta.get("product", "")), _E(meta.get("version", "")), _E(meta.get("author", ""))),
                 run_key=str(meta.get("kode", "")), word_href=meta.get("word"), ge_href=meta.get("ge"))
    doc = doc.replace("</body>", js + "</body>")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)
    # 3.15.2: isi laporan diingat sebentar agar laporan gabungan (batch / grup 1 PIC) tidak membaca ulang berkas yang
    # baru ditulis (pembacaan ulang berkas besar yang baru dibuat +-1 detik per cluster di Windows).
    LAST_HTML[os.path.normcase(os.path.abspath(path))] = doc
    while len(LAST_HTML) > 40:
        LAST_HTML.pop(next(iter(LAST_HTML)))
    return path
