# -*- coding: utf-8 -*-
"""Akses rumah dari jalur survei (Python murni, bisa diuji tanpa QGIS).

Garis jalur survei (ROUTE CABLE) digambar di sepanjang jalan dan gang yang bisa dilalui kabel. Kabel drop dari tiang
ke rumah praktis mengikuti akses itu: dari tiang menyusuri jalur sampai titik terdekat ke rumah, lalu masuk ke rumah.
Dua hal yang tidak terlihat dari jarak garis lurus:

* rumah DALAM (jauh dari jalur mana pun, mis. di belakang rumah lain): akses masuknya perlu dicek di lapangan /
  street view (izin melintas pekarangan, gang yang belum digambar);
* jarak tiang ke rumah LEWAT AKSES lebih panjang dari batas walaupun garis lurusnya masih di bawah batas.

Semua koordinat dalam meter (proyeksi lokal). Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later.
"""
import heapq
import math

# Ruas lain selain yang terdekat TIDAK dipakai (0): jalan masuk dari ruas itu belum tentu bebas rumah lain. Uji 3.15.49
# dengan 10 m menghapus 4 temuan TOMOHON yang sudah dipastikan reject; ruas mana pun dengan tarikan yang terbukti bebas
# bangunan sudah dinilai drop_bebas.ukur. Parameter tetap ada untuk kajian.
SLACK_M = 0.0


def _proj(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 <= 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    q = (ax + t * dx, ay + t * dy)
    return math.hypot(p[0] - q[0], p[1] - q[1]), t, q


class Akses(object):
    """segs: [(kunci_a, kunci_b, titik_a, titik_b)] ruas jalur; pole_keys: kunci simpul yang berupa tiang."""

    def __init__(self, segs, pole_keys, cell=50.0):
        self.segs = [(a, b, pa, pb, math.hypot(pb[0] - pa[0], pb[1] - pa[1])) for a, b, pa, pb in segs]
        self.cell = cell
        self.grid = {}
        adj = {}
        for i, (a, b, pa, pb, L) in enumerate(self.segs):
            adj.setdefault(a, []).append((b, L))
            adj.setdefault(b, []).append((a, L))
            for cx in range(int(min(pa[0], pb[0]) // cell), int(max(pa[0], pb[0]) // cell) + 1):
                for cy in range(int(min(pa[1], pb[1]) // cell), int(max(pa[1], pb[1]) // cell) + 1):
                    self.grid.setdefault((cx, cy), []).append(i)
        # jarak setiap simpul ke tiang terdekat SEPANJANG jalur (Dijkstra banyak sumber, sekali saja)
        self.to_pole = {}
        heap = []
        for k in pole_keys:
            if k in adj:
                self.to_pole[k] = (0.0, k)
                heap.append((0.0, k))
        heapq.heapify(heap)
        while heap:
            d, k = heapq.heappop(heap)
            if d > self.to_pole[k][0]:
                continue
            for j, w in adj.get(k, ()):
                nd = d + w
                if j not in self.to_pole or nd < self.to_pole[j][0]:
                    self.to_pole[j] = (nd, self.to_pole[k][1])
                    heapq.heappush(heap, (nd, j))

    def foot(self, p, rmax=500.0):
        """(jarak tegak lurus ke jalur, indeks ruas, t) terdekat, mencari bertahap sampai rmax."""
        r = self.cell
        while r <= rmax * 2:
            k = int(r // self.cell)
            cx, cy = int(p[0] // self.cell), int(p[1] // self.cell)
            best = None
            for i in range(cx - k, cx + k + 1):
                for j in range(cy - k, cy + k + 1):
                    for s in self.grid.get((i, j), ()):
                        a, b, pa, pb, L = self.segs[s]
                        d, t, _q = _proj(p, pa, pb)
                        if best is None or d < best[0] or (d == best[0] and s < best[1]):
                            best = (d, s, t)
            if best is not None and best[0] <= r:
                return best
            r *= 2
        return best if best and best[0] <= rmax else None

    def _lewat(self, s, d, t):
        """[(jarak tiang->rumah lewat ruas s dengan jarak masuk d di posisi t, kunci tiang)]."""
        a, b, pa, pb, L = self.segs[s]
        opts = []
        if a in self.to_pole:
            opts.append((self.to_pole[a][0] + t * L + d, self.to_pole[a][1]))
        if b in self.to_pole:
            opts.append((self.to_pole[b][0] + (1 - t) * L + d, self.to_pole[b][1]))
        return opts

    def access(self, p, slack=SLACK_M):
        """(jarak masuk dari jalur, jarak tiang->rumah lewat jalur, kunci tiang) atau None bila tidak terhubung.

        slack > 0 (kajian saja): ruas lain yang jarak masuknya <= terdekat + slack ikut dihitung, tanpa bukti bebas
        bangunan - karena itu bawaannya 0 (lihat SLACK_M)."""
        ft = self.foot(p)
        if ft is None:
            return None
        h, s, t = ft
        opts = self._lewat(s, h, t)
        if slack > 0:
            r = h + slack
            k = int(r // self.cell) + 1
            cx, cy = int(p[0] // self.cell), int(p[1] // self.cell)
            seen = {s}
            for i in range(cx - k, cx + k + 1):
                for j in range(cy - k, cy + k + 1):
                    for s2 in self.grid.get((i, j), ()):
                        if s2 in seen:
                            continue
                        seen.add(s2)
                        _a, _b, pa, pb, _L = self.segs[s2]
                        d2, t2, _q = _proj(p, pa, pb)
                        if d2 <= r:
                            opts.extend(self._lewat(s2, d2, t2))
        if not opts:
            return h, None, None
        via, pole = min(opts, key=lambda o: (o[0], str(o[1])))
        return h, via, pole


def graf_jaringan(lines, poles, tol, cell=50.0):
    """Ruas & kunci tiang untuk Akses dari beberapa jaringan jalur (3.15.47, jaringan 1 PIC gabungan).

    lines: [[(x, y), ...]] garis jalur (meter); poles: [(kunci, (x, y))] tiang (meter); tol: jarak maksimum tiang ke
    ruas agar tiang dianggap di jalur itu. Setiap ruas dipotong di titik proyeksi tiang dan tiang disambung ke titik itu,
    sehingga jalur cluster berbeda yang memakai tiang yang sama (tiang bersama) tersambung lewat tiang tersebut.
    Simpul garis dikenali dari koordinatnya (dibulatkan 1 cm), jadi garis yang berbagi titik juga tersambung.
    -> (segs, pole_keys) untuk Akses(segs, pole_keys)."""
    raw = [(a, b) for ln in lines for a, b in zip(ln, ln[1:]) if a != b]
    grid = {}
    for i, (a, b) in enumerate(raw):
        for cx in range(int(min(a[0], b[0]) // cell), int(max(a[0], b[0]) // cell) + 1):
            for cy in range(int(min(a[1], b[1]) // cell), int(max(a[1], b[1]) // cell) + 1):
                grid.setdefault((cx, cy), []).append(i)
    cuts = [[] for _ in raw]
    links = []
    for k, p in poles:
        cx, cy = int(p[0] // cell), int(p[1] // cell)
        seen = set()
        for i in range(cx - 1, cx + 2):
            for j in range(cy - 1, cy + 2):
                for s in grid.get((i, j), ()):
                    if s in seen:
                        continue
                    seen.add(s)
                    d, t, q = _proj(p, raw[s][0], raw[s][1])
                    if d <= tol:
                        cuts[s].append(t)
                        links.append((k, p, q))

    def key(q):
        return ("V", round(q[0], 2), round(q[1], 2))
    segs = []
    for i, (a, b) in enumerate(raw):
        pts = [(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])) for t in sorted(set([0.0, 1.0] + cuts[i]))]
        for u, v in zip(pts, pts[1:]):
            if key(u) != key(v):
                segs.append((key(u), key(v), u, v))
    for k, p, q in links:
        segs.append((k, key(q), p, q))
    return segs, [k for k, _p in poles]
