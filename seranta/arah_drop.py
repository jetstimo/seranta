# -*- coding: utf-8 -*-
"""3.15.75: ARAH DROP - rumah yang perlu ditanyakan ke lapangan 'ditarik dari tiang mana?', dan berkas jawabannya.

Kasus CIANJUR GUNTENG (31 Des 2026): A07 dan A08 berjarak 13-20 m dari tiang NP6-47, tetapi keduanya ada di gang blok A dan
menurut mitra drop ditarik dari tiang jalan utara (53,5 dan 63,8 m). Gangnya tidak ada di peta jalan, jadi arah rumah tidak
bisa dibuktikan dari data; yang bisa dilihat hanya kejanggalannya.

1. kandidat(): rumah berblok yang (a) tiang terdekatnya <= batas tetapi mayoritas melayani blok LAIN, (b) tiang blok
   sendiri yang terdekat > batas dan <= JAUH_MAKS_M (lebih jauh = perumahan lain dengan huruf sama), (c) nomor rumahnya
   terputus dari deret yang dilayani tiang blok sendiri (deret biasa bersambung mengikuti jalan, nomor gang melompat).
   Hasilnya PERTANYAAN, bukan alasan reject. Uji 31 Des 2026: 822 rumah berblok di 11 cluster -> hanya A07 dan A08.
2. baca_konfirmasi(): jawaban lapangan di folder cluster (KONFIRMASI_DROP*.txt), satu baris per rumah: 'A08 = NP6-58' atau
   'baris 35 = NP6-58'. Jarak lurus = panjang drop minimum, jadi > batas pasti melanggar.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later.
"""
import collections
import math
import os
import re
import zlib

JAUH_MAKS_M = 75.0      # 1,5 x batas drop: tiang blok sendiri yang lebih jauh bukan calon penarik drop
DERET_M = 30.0          # dua rumah bernomor berurutan <= 30 m = satu deret
DERET_LOMPAT = 2        # selisih nomor 2: deret ganjil/genap di satu sisi jalan
BLOK_MIN = 4
BUKAN_BLOK = ("", "-", "0", "NN", "NO", "RT", "RW", "HP", "H")


def _angka(s):
    m = re.search(r"(\d+)[A-Za-z]?\s*$", str(s or ""))
    return int(m.group(1)) if m else None


def _blok(nomor, blok):
    b = str(blok or "").strip().upper()
    if b not in BUKAN_BLOK:
        return b
    m = re.match(r"^([A-Z]{1,2})[\s.\-/]*\d+[A-Z]?$", str(nomor or "").strip().upper())
    return m.group(1) if m and m.group(1) not in BUKAN_BLOK else ""


def _jarak(lat):
    kx = 111320.0 * math.cos(math.radians(lat))
    return lambda a, b: math.hypot((a[0] - b[0]) * kx, (a[1] - b[1]) * 110574.0)


def kandidat(hp, tiang, batas):
    """hp = [(lon, lat, nomor, blok)], tiang = [(lon, lat)] -> [(i_hp, i_dekat, d_dekat, i_sendiri, d_sendiri)]."""
    if not hp or not tiang:
        return []
    G = [_blok(h[2], h[3]) for h in hp]
    n = collections.Counter(g for g in G if g)
    if len([1 for v in n.values() if v >= BLOK_MIN]) < 2:
        return []
    d = _jarak(hp[0][1])
    dekat = [min((d(h, q), j) for j, q in enumerate(tiang)) for h in hp]
    layan = collections.defaultdict(list)
    for i, (x, j) in enumerate(dekat):
        if G[i] and x <= batas:
            layan[j].append(i)

    def milik(j, g, kecuali=None):
        v = [i for i in layan.get(j, ()) if i != kecuali]
        s = sum(1 for i in v if G[i] == g)
        return s >= 2 and 2 * s >= len(v)

    # deret nomor berurutan per blok (union-find)
    p = list(range(len(hp)))

    def akar(i):
        while p[i] != i:
            p[i] = p[p[i]]
            i = p[i]
        return i
    N = [_angka(h[2]) for h in hp]
    per = collections.defaultdict(list)
    for i, g in enumerate(G):
        if g and N[i] is not None:
            per[g].append(i)
    for v in per.values():
        for a, i in enumerate(v):
            for k in v[:a]:
                if abs(N[i] - N[k]) <= DERET_LOMPAT and d(hp[i], hp[k]) <= DERET_M:
                    p[akar(i)] = akar(k)
    deret_ok = {akar(i) for i in range(len(hp)) if G[i] and milik(dekat[i][1], G[i])}
    out = []
    for i, h in enumerate(hp):
        g, (x, j) = G[i], dekat[i]
        if not g or n[g] < BLOK_MIN or x > batas or akar(i) in deret_ok:
            continue
        lain = [k for k in layan[j] if k != i]
        beda = sum(1 for k in lain if G[k] != g)
        if beda < 2 or beda < 0.6 * len(lain):
            continue
        sendiri = [(d(h, tiang[t]), t) for t in layan if t != j and milik(t, g, i)]
        if sendiri and batas < min(sendiri)[0] <= JAUH_MAKS_M:
            y, t = min(sendiri)
            out.append((i, j, x, t, y))
    return out


def _kunci(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def berkas(folder):
    """KONFIRMASI_DROP*.txt di folder cluster (dan satu tingkat di bawahnya), bukan di folder hasil INPUT_*."""
    out = []
    for r, dn, fs in os.walk(folder):
        dalam = os.path.relpath(r, folder) != "."
        dn[:] = [] if dalam else sorted(x for x in dn if not x.upper().startswith(("INPUT", "HASIL_")))
        out += [os.path.join(r, f) for f in sorted(fs) if "KONFIRMASI_DROP" in f.upper() and f.lower().endswith(".txt")]
    return out


def sidik(hp, tiang):
    """Sidik data cluster (rumah + tiang): jawaban dari folder unduhan hanya dipakai untuk data yang sama persis."""
    s = "|".join("%.6f,%.6f,%s" % (h[0], h[1], h[2]) for h in hp) + "#" + "|".join("%.6f,%.6f" % (q[0], q[1]) for q in tiang)
    return "%08x" % (zlib.crc32(s.encode("utf-8")) & 0xffffffff)


def dari_unduhan(cl_id, sd, folder=None):
    """3.15.76: jawaban yang disimpan dari tombol di HTML (Downloads\\KONFIRMASI_DROP_<ID>*.txt), terbaru saja, sidik harus sama."""
    d = folder or os.path.join(os.path.expanduser("~"), "Downloads")
    if not cl_id or not os.path.isdir(d):
        return []
    rx = re.compile(r"^KONFIRMASI_DROP_%s(\D.*)?\.txt$" % re.escape(str(cl_id)), re.I)
    fs = sorted((os.path.join(d, f) for f in os.listdir(d) if rx.match(f)), key=os.path.getmtime, reverse=True)
    for f in fs[:1]:
        with open(f, "rb") as fh:
            if ("# sidik %s" % sd).encode("ascii") in fh.read(200000):
                return [f]
    return []


def baca_konfirmasi(files, hp, baris, tiang, nama):
    """-> ([(i_hp, i_tiang, jarak_m)], [catatan baris yang tidak bisa dipakai]). nama = daftar nama per tiang."""
    hasil, salah = {}, []
    d = _jarak(hp[0][1]) if hp else None
    pn, hn = collections.defaultdict(list), collections.defaultdict(list)
    for j, nm in enumerate(nama):
        for x in {_kunci(q) for q in nm}:
            pn[x].append(j)
    for i, h in enumerate(hp):
        hn[_kunci(h[2])].append(i)
    brs = {b: i for i, b in enumerate(baris)}
    for f in files:
        with open(f, "rb") as fh:
            raw = fh.read(200000)
        teks = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "replace")
        for ln in teks.splitlines():
            ln = ln.split("#")[0].strip()
            if "=" not in ln:
                continue
            kiri, kanan = [q.strip() for q in ln.split("=", 1)]
            if not _kunci(kiri) or not _kunci(kanan):
                continue            # belum diisi
            m = re.match(r"^baris\s*(\d+)", kiri, re.I)
            if m:
                ih = [brs[int(m.group(1))]] if int(m.group(1)) in brs else []
                no = re.search(r"\((.+)\)\s*$", kiri)
                if ih and no and _kunci(no.group(1)) != _kunci(hp[ih[0]][2]):
                    salah.append("'%s': baris itu sekarang rumah %s" % (ln[:60], hp[ih[0]][2] or "-"))
                    continue
            else:
                ih = hn.get(_kunci(kiri), [])
            ip = pn.get(_kunci(kanan), [])
            if len(ih) != 1:
                salah.append("'%s': %s" % (ln[:60], "rumah tidak ditemukan" if not ih else
                                           "ada %d rumah bernomor sama, tulis 'baris N = tiang'" % len(ih)))
            elif not ip:
                salah.append("'%s': tiang tidak ada di KMZ" % ln[:60])
            else:
                x, j = min((d(hp[ih[0]], tiang[q]), q) for q in ip)
                if ih[0] in hasil and hasil[ih[0]][0] != j:
                    salah.append("'%s': rumah ini punya dua jawaban berbeda" % ln[:60])
                    continue
                hasil[ih[0]] = (j, x)
    return [(i, j, x) for i, (j, x) in sorted(hasil.items())], salah


def pilihan(hp, tiang, nama, i, maks=100.0):
    """Tiang di sekitar rumah i untuk daftar pilihan di HTML: [(nama, jarak)], terdekat dulu."""
    d = _jarak(hp[i][1])
    return [(nama[j], round(x, 1)) for x, j in sorted((d(hp[i], q), j) for j, q in enumerate(tiang)) if x <= maks][:12]


def pesan(cluster, isi, batas):
    """3.15.76: pesan siap salin untuk tombol di HTML (isi sama dengan berkas KONFIRMASI_DROP, tanpa tanda #)."""
    t = ["Mohon konfirmasi tiang penarik drop di cluster %s:" % cluster]
    for _b, no, la, lo, a, x, c, y in isi:
        t.append("- Rumah %s: ditarik dari %s (%.1f m) atau %s (%.1f m, lewat batas %.0f m)? "
                 "https://www.google.com/maps?q=%.6f,%.6f" % (no, a, x, c, y, batas, la, lo))
    t.append("Mohon sebutkan nomor tiangnya, dengan foto depan rumah dan jalur drop.")
    return "\n".join(t)


def pertanyaan(cluster, isi, batas):
    """Teks siap kirim + lembar jawaban. isi = [(baris, nomor, lat, lon, tiang_dekat, d, tiang_blok, d2)]."""
    t = ["# PERTANYAAN UNTUK TIM LAPANGAN / MITRA (salin dan kirim):", "#",
         "# Mohon konfirmasi tiang penarik drop di cluster %s:" % cluster]
    for _b, no, la, lo, a, x, c, y in isi:
        t.append("# - Rumah %s: ditarik dari %s (%.1f m) atau %s (%.1f m, lewat batas %.0f m)? "
                 "https://www.google.com/maps?q=%.6f,%.6f" % (no, a, x, c, y, batas, la, lo))
    t += ["# Mohon sebutkan nomor tiangnya, dengan foto depan rumah dan jalur drop.", "#",
          "# LEMBAR JAWABAN: isi nomor tiang setelah tanda =, simpan berkas ini di folder cluster",
          "# (nama berkas tetap memuat KONFIRMASI_DROP), lalu jalankan Seranta lagi. Rumah lain boleh ditambahkan.", ""]
    t += ["baris %d (%s) = " % (q[0], q[1]) for q in isi]
    return "\r\n".join(t) + "\r\n"
