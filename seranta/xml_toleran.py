# -*- coding: utf-8 -*-
"""3.15.34: KML dengan awalan namespace yang tidak dideklarasikan.

Ekspor Google Earth Pro kadang menyisakan elemen seperti '<ns2:link rel="app" ...>' tanpa 'xmlns:ns2' di kepala
berkas (biasanya bila folder disalin dari KMZ lain). Parser XML menolaknya ('unbound prefix') sehingga seluruh cluster
gagal diproses dan tidak muncul di laporan (BANCARKEMBAR RW 08, 9 Des 2026).

Perbaikan: awalan yang belum dideklarasikan ditambahkan ke elemen root dengan namespace pengganti. Elemen itu tetap
ada tetapi bukan elemen KML, jadi isi survei (HP, tiang, jalur, boundary) terbaca sama persis. Hanya dipakai bila
parser gagal karena 'unbound prefix'; berkas yang sah tidak disentuh."""
import io
import re
try:  # defusedxml bila terpasang; bila tidak, ElementTree standar (expat >= 2.4.1 menolak entity expansion,
    # entity eksternal tidak pernah diunduh). Data yang dibaca: KMZ milik pengguna sendiri.
    import defusedxml.ElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET  # nosec B405

_PAKAI = re.compile(rb"</?([A-Za-z_][\w.\-]*):[A-Za-z_]|\s([A-Za-z_][\w.\-]*):[A-Za-z_][\w.\-]*\s*=")
_DEKL = re.compile(rb"xmlns:([A-Za-z_][\w.\-]*)\s*=")
_ROOT = re.compile(rb"<(?![?!])[A-Za-z_][\w.:\-]*")


def perbaiki(data):
    """-> (data yang sudah diberi deklarasi, [awalan yang ditambahkan]). Tanpa awalan hilang -> data asli, []."""
    used = {m.group(1) or m.group(2) for m in _PAKAI.finditer(data)}
    used -= {b"xml", b"xmlns", None}
    miss = sorted(used - set(_DEKL.findall(data)))
    m = _ROOT.search(data)
    if not miss or not m:
        return data, []
    add = b"".join(b' xmlns:%s="urn:tanpa-deklarasi:%s"' % (p, p) for p in miss)
    return data[:m.end()] + add + data[m.end():], [p.decode("ascii", "replace") for p in miss]


def _unbound(e):
    return "unbound prefix" in str(e)


def fromstring(data):
    """ET.fromstring yang tahan awalan namespace tidak dideklarasikan."""
    try:
        return ET.fromstring(data)  # nosec B314
    except ET.ParseError as e:
        if not _unbound(e):
            raise
        data2, miss = perbaiki(data)
        if not miss:
            raise
        return ET.fromstring(data2)  # nosec B314


def stream_bersih(src):
    """Untuk iterparse ulang setelah 'unbound prefix': baca seluruh sumber lalu kembalikan BytesIO yang sudah diberi
    deklarasi (dipakai hanya pada berkas yang gagal, bukan pada setiap berkas besar)."""
    data = src.read() if hasattr(src, "read") else open(src, "rb").read()
    return io.BytesIO(perbaiki(data)[0])


is_unbound = _unbound
