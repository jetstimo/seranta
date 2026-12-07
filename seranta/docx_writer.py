# -*- coding: utf-8 -*-
"""
Penulis .docx kecil tanpa pustaka tambahan (zipfile + XML) untuk laporan QC yang bisa langsung diedit di Word:
judul, subjudul, paragraf (tebal/miring/warna), tabel bergaris dengan baris kepala, gambar JPEG/PNG sebaris,
pemisah halaman, kepala dan kaki halaman dengan nomor halaman. Huruf: Calibri (tersedia di Word) dengan cadangan
Inter/Arial.

Part of Seranta - FTTH Design Assistant.
Copyright (C) 2026 Joseph Edward Timothy Siahaan. Licensed under GPL-3.0-or-later (see LICENSE).
"""
import os
import struct
import zipfile

EMU_PER_CM = 360000


def _x(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def _img_size(data):
    """(lebar, tinggi) piksel dari JPEG atau PNG."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        mk = data[i + 1]
        if mk in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        seg = struct.unpack(">H", data[i + 2:i + 4])[0]
        i += 2 + seg
    return 800, 500


class Doc(object):
    def __init__(self, title="", author=""):
        self.body = []
        self.media = []          # (name, bytes, ext)
        self.links = []          # URL tautan luar (Google Maps)
        self.title, self.author = title, author
        self.header_text = ""
        self.footer_text = ""
        self.margin = (1134, 1021, 1134, 1021)      # atas, kanan, bawah, kiri (twip)

    # ---- teks ----
    @staticmethod
    def _run(text, bold=False, italic=False, color=None, size=None, mono=False):
        rp = []
        if mono:
            rp.append('<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/>')
        if bold:
            rp.append("<w:b/>")
        if italic:
            rp.append("<w:i/>")
        if color:
            rp.append('<w:color w:val="%s"/>' % color.lstrip("#"))
        if size:
            rp.append('<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (int(size * 2), int(size * 2)))
        lines = str(text).split("\n")
        out = []
        for k, ln in enumerate(lines):
            if k:
                out.append("<w:r><w:br/></w:r>")
            out.append('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (
                ("<w:rPr>%s</w:rPr>" % "".join(rp)) if rp else "", _x(ln)))
        return "".join(out)

    def _hlink(self, text, url, size=None):
        """Tautan luar yang bisa di-Ctrl+klik di Word (3.15.30: koordinat temuan -> Google Maps)."""
        self.links.append(url)
        rp = '<w:color w:val="0043CE"/><w:u w:val="single"/>'
        if size:
            rp += '<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (int(size * 2), int(size * 2))
        return ('<w:hyperlink r:id="rIdLnk%d" w:history="1"><w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve">%s</w:t>'
                '</w:r></w:hyperlink>' % (len(self.links), rp, _x(text)))

    def _parts(self, parts, size=None):
        """parts [(teks, opsi)]; opsi 'link' = URL -> teks menjadi tautan."""
        out = []
        for t, o in parts:
            o = dict({"size": size} if size else {}, **o)
            url = o.pop("link", None)
            out.append(self._hlink(t, url, o.get("size")) if url else self._run(t, **o))
        return "".join(out)

    def para(self, parts, style=None, align=None, space_after=None, keep_next=False):
        """parts: str atau daftar (teks, dict(bold, italic, color, size, mono))."""
        if isinstance(parts, str):
            parts = [(parts, {})]
        ppr = []
        if style:
            ppr.append('<w:pStyle w:val="%s"/>' % style)
        if keep_next:
            ppr.append("<w:keepNext/>")
        if space_after is not None:
            ppr.append('<w:spacing w:after="%d"/>' % int(space_after))
        if align:
            ppr.append('<w:jc w:val="%s"/>' % align)
        runs = self._parts(parts)
        self.body.append("<w:p>%s%s</w:p>" % (("<w:pPr>%s</w:pPr>" % "".join(ppr)) if ppr else "", runs))

    def heading(self, text, level=1):
        self.para([(text, {})], style="Heading%d" % level, keep_next=True)

    def page_break(self):
        self.body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    # ---- tabel ----
    def table(self, rows, widths_cm=None, header=True, shade=None, font_size=9):
        """rows: [[sel,...]]; sel = str atau (str, dict run). shade: {(r,c): 'HEX'}."""
        ncol = max(len(r) for r in rows)
        widths = widths_cm or [16.0 / ncol] * ncol
        tw = int(sum(widths) * 567)
        grid = "".join('<w:gridCol w:w="%d"/>' % int(w * 567) for w in widths)
        trs = []
        for ri, r in enumerate(rows):
            tcs = []
            for ci in range(ncol):
                cell = r[ci] if ci < len(r) else ""
                txt, opt = (cell if isinstance(cell, tuple) else (cell, {}))
                opt = dict(opt)
                opt.setdefault("size", font_size)
                url = opt.pop("link", None)                  # 3.15.30: sel berisi tautan (mis. Google Maps)
                url_t = opt.pop("link_text", None)
                fill = None
                if header and ri == 0:
                    opt["bold"] = True
                    opt["color"] = "FFFFFF"
                    fill = "262626"
                fill = (shade or {}).get((ri, ci), fill)
                tcpr = '<w:tcW w:w="%d" w:type="dxa"/>%s' % (
                    int(widths[ci] * 567), ('<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % fill) if fill else "")
                isi = self._run(txt, **opt)
                if url:
                    isi += self._run("   ", size=opt["size"]) + self._hlink(url_t or url, url, opt["size"])
                tcs.append('<w:tc><w:tcPr>%s</w:tcPr><w:p><w:pPr><w:spacing w:after="0"/></w:pPr>%s</w:p></w:tc>'
                           % (tcpr, isi))
            trpr = "<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>" if header and ri == 0 else "<w:trPr><w:cantSplit/></w:trPr>"
            trs.append("<w:tr>%s%s</w:tr>" % (trpr, "".join(tcs)))
        b = '<w:%s w:val="single" w:sz="4" w:space="0" w:color="C6C6C6"/>'
        borders = "<w:tblBorders>%s</w:tblBorders>" % "".join(b % s for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
        self.body.append('<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/>%s<w:tblLayout w:type="fixed"/>'
                         '<w:tblCellMar><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar>'
                         '</w:tblPr><w:tblGrid>%s</w:tblGrid>%s</w:tbl>' % (tw, borders, grid, "".join(trs)))
        self.body.append('<w:p><w:pPr><w:spacing w:after="60"/></w:pPr></w:p>')

    # ---- potongan XML (untuk sel tabel berisi beberapa paragraf / gambar) ----
    def p_xml(self, parts, size=None, after=0, align=None):
        if isinstance(parts, str):
            parts = [(parts, {})]
        ppr = '<w:spacing w:after="%d" w:line="240" w:lineRule="auto"/>' % int(after)
        if align:
            ppr += '<w:jc w:val="%s"/>' % align
        return "<w:p><w:pPr>%s</w:pPr>%s</w:p>" % (ppr, self._parts(parts, size))

    def img_xml(self, data, width_cm):
        ext = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpeg"
        n = len(self.media) + 1
        name = "image%d.%s" % (n, "png" if ext == "png" else "jpg")
        self.media.append((name, data, ext))
        w, h = _img_size(data)
        cx = int(width_cm * EMU_PER_CM)
        cy = int(cx * h / float(w or 1))
        return ('<w:p><w:pPr><w:spacing w:after="0"/><w:jc w:val="center"/></w:pPr><w:r><w:drawing>'
                '<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="%d" cy="%d"/><wp:docPr id="%d" name="Gambar %d"/>'
                '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr>'
                '<pic:cNvPr id="%d" name="%s"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rIdImg%d"/>'
                '<a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
                '<a:ext cx="%d" cy="%d"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
                '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>' % (cx, cy, n, n, n, name, n, cx, cy))

    def grid(self, rows, widths_cm, head_fill="262626", fills=None):
        """rows: [[xml sel, ...]] (isi sel = potongan XML paragraf). Baris 0 = kepala. fills: {baris: 'HEX'}."""
        grid = "".join('<w:gridCol w:w="%d"/>' % int(w * 567) for w in widths_cm)
        trs = []
        for ri, r in enumerate(rows):
            fill = head_fill if ri == 0 else (fills or {}).get(ri)
            tcs = "".join('<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s<w:vAlign w:val="top"/></w:tcPr>%s</w:tc>' % (
                int(widths_cm[ci] * 567), ('<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % fill) if fill else "",
                cell or "<w:p/>") for ci, cell in enumerate(r))
            trs.append("<w:tr><w:trPr>%s<w:cantSplit/></w:trPr>%s</w:tr>" % ("<w:tblHeader/>" if ri == 0 else "", tcs))
        b = '<w:%s w:val="single" w:sz="4" w:space="0" w:color="C6C6C6"/>'
        borders = "<w:tblBorders>%s</w:tblBorders>" % "".join(b % s for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
        self.body.append('<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/>%s<w:tblLayout w:type="fixed"/>'
                         '<w:tblCellMar><w:top w:w="40" w:type="dxa"/><w:left w:w="70" w:type="dxa"/><w:bottom w:w="40" '
                         'w:type="dxa"/><w:right w:w="70" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>%s</w:tblGrid>%s'
                         '</w:tbl>' % (int(sum(widths_cm) * 567), borders, grid, "".join(trs)))

    # ---- gambar ----
    def image(self, data, width_cm=16.0, caption=None):
        ext = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpeg"
        n = len(self.media) + 1
        name = "image%d.%s" % (n, "png" if ext == "png" else "jpg")
        self.media.append((name, data, ext))
        w, h = _img_size(data)
        cx = int(width_cm * EMU_PER_CM)
        cy = int(cx * h / float(w or 1))
        rid = "rIdImg%d" % n
        self.body.append(
            '<w:p><w:pPr><w:keepNext/><w:spacing w:after="40"/></w:pPr><w:r><w:drawing>'
            '<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="%d" cy="%d"/><wp:docPr id="%d" name="Gambar %d"/>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr>'
            '<pic:cNvPr id="%d" name="%s"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="%s"/>'
            '<a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
            '<a:ext cx="%d" cy="%d"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
            '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>' % (cx, cy, n, n, n, name, rid, cx, cy))
        if caption:
            self.para([(caption, {"italic": True, "size": 8.5, "color": "525252"})], space_after=160)

    # ---- tulis ----
    def save(self, path):
        W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' \
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
        sect = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdHdr"/><w:footerReference w:type="default" r:id="rIdFtr"/>'
                '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="%d" w:right="%d" w:bottom="%d" w:left="%d" '
                'w:header="%d" w:footer="%d" w:gutter="0"/></w:sectPr>' % (
                    tuple(self.margin) + (min(567, self.margin[0] // 2), min(567, self.margin[2] // 2))))
        document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s><w:body>%s%s</w:body></w:document>'
                    % (W, "".join(self.body), sect))
        styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                  '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                  '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri" '
                  'w:eastAsia="Calibri"/><w:sz w:val="20"/><w:szCs w:val="20"/><w:color w:val="161616"/><w:lang w:val="id-ID"/>'
                  '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="100" w:line="264" w:lineRule="auto"/></w:pPr>'
                  '</w:pPrDefault></w:docDefaults>'
                  '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
                  '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:pPr>'
                  '<w:spacing w:after="120"/></w:pPr><w:rPr><w:b/><w:sz w:val="40"/><w:color w:val="161616"/></w:rPr></w:style>'
                  '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
                  '<w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="280" w:after="100"/><w:outlineLvl w:val="0"/>'
                  '<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="2" w:color="0F62FE"/></w:pBdr></w:pPr>'
                  '<w:rPr><w:b/><w:sz w:val="28"/><w:color w:val="161616"/></w:rPr></w:style>'
                  '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>'
                  '<w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="200" w:after="60"/><w:outlineLvl w:val="1"/>'
                  '</w:pPr><w:rPr><w:b/><w:sz w:val="23"/><w:color w:val="0F62FE"/></w:rPr></w:style>'
                  '</w:styles>')
        rels_doc = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
                    'Target="styles.xml"/>'
                    '<Relationship Id="rIdHdr" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" '
                    'Target="header1.xml"/>'
                    '<Relationship Id="rIdFtr" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" '
                    'Target="footer1.xml"/>']
        for i, (name, _d, _e) in enumerate(self.media, start=1):
            rels_doc.append('<Relationship Id="rIdImg%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                            'relationships/image" Target="media/%s"/>' % (i, name))
        for i, url in enumerate(self.links, start=1):
            rels_doc.append('<Relationship Id="rIdLnk%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                            'relationships/hyperlink" Target="%s" TargetMode="External"/>' % (i, _x(url)))
        rels_doc.append("</Relationships>")
        hdr = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr %s><w:p><w:pPr><w:jc w:val="right"/></w:pPr>%s</w:p>'
               '</w:hdr>' % (W, self._run(self.header_text, color="6F6F6F", size=8)))
        ftr = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr %s><w:p><w:pPr><w:tabs><w:tab w:val="right" '
               'w:pos="9864"/></w:tabs></w:pPr>%s<w:r><w:rPr><w:color w:val="6F6F6F"/><w:sz w:val="16"/></w:rPr><w:tab/>'
               '<w:t xml:space="preserve">Halaman </w:t></w:r><w:r><w:rPr><w:color w:val="6F6F6F"/><w:sz w:val="16"/></w:rPr>'
               '<w:fldChar w:fldCharType="begin"/></w:r><w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:instrText xml:space="preserve"> '
               'PAGE </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:rPr><w:color w:val="6F6F6F"/>'
               '<w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>'
               % (W, self._run(self.footer_text, color="6F6F6F", size=8)))
        ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>'
              '<Default Extension="jpg" ContentType="image/jpeg"/><Default Extension="png" ContentType="image/png"/>'
              '<Override PartName="/word/document.xml" '
              'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
              '<Override PartName="/word/styles.xml" '
              'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
              '<Override PartName="/word/header1.xml" '
              'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
              '<Override PartName="/word/footer1.xml" '
              'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
              '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
              '</Types>')
        root = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                'Target="word/document.xml"/><Relationship Id="rId2" '
                'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
                'Target="docProps/core.xml"/></Relationships>')
        core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties '
                'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>%s</dc:title><dc:creator>%s</dc:creator>'
                '</cp:coreProperties>' % (_x(self.title), _x(self.author)))
        tmp = path + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", ct)
            z.writestr("_rels/.rels", root)
            z.writestr("docProps/core.xml", core)
            z.writestr("word/document.xml", document)
            z.writestr("word/styles.xml", styles)
            z.writestr("word/header1.xml", hdr)
            z.writestr("word/footer1.xml", ftr)
            z.writestr("word/_rels/document.xml.rels", "".join(rels_doc))
            for name, data, _e in self.media:
                z.writestr("word/media/%s" % name, data)
        os.replace(tmp, path)
        return path


SEV_HEX = dict(zip(("ERROR", "WARNING", "UNVERIFIED", "INFO", "PASS", "CEK"), ("DA1E28", "BA4E00", "6F6F6F", "0043CE", "198038", "DA1E28")))
SEV_WORD = dict(zip(("ERROR", "WARNING", "UNVERIFIED", "INFO", "PASS", "CEK"), ("Wajib diperbaiki", "Perlu ditinjau", "Belum bisa dicek", "Catatan", "Lolos", "Perlu dicek")))
SEV_FILL = dict(zip(("ERROR", "WARNING", "UNVERIFIED", "INFO", "PASS", "CEK"), ("FFF1F1", "FFF2E8", "F4F4F4", "EDF5FF", "DEFBE6", "FFF1F1")))


def qc_report(path, title, subtitle, meta_rows, summary_rows, findings, images, footer="", max_findings=150):
    """Laporan QC Word standar Seranta.
    meta_rows: [(label, nilai)]; summary_rows: [(aturan/standar, tingkat, jumlah, keterangan)];
    findings: [dict(fid, sev, title, obj, arti, fix, value, limit, unit, lat, lon, dasar, source)];
    images: {fid: jpeg_bytes}."""
    d = Doc(title=title, author="Seranta")
    d.header_text = title
    d.footer_text = footer
    d.para([(title, {})], style="Title")
    d.para([(subtitle, {"color": "525252", "size": 11})], space_after=200)
    isi_rincian(d, meta_rows, summary_rows, findings, images, max_findings)
    return d.save(path)


def gmaps(lat, lon):
    """Tautan Google Maps untuk satu titik (dibuka di peramban / aplikasi Maps)."""
    return "https://www.google.com/maps/search/?api=1&query=%.6f,%.6f" % (lat, lon)


def isi_rincian(d, meta_rows, summary_rows, findings, images, max_findings=150):
    """Isi laporan QC lengkap (tabel keterangan, ringkasan per aturan, rincian tiap temuan + lokasi + peta) ke Doc d.
    Dipakai laporan Word standar dan (3.15.30) lampiran setelah ringkasan reject 1 halaman."""
    d.table([("Keterangan", "Nilai")] + [(k, str(v)) for k, v in meta_rows if v not in (None, "")], widths_cm=[5.0, 11.8])
    cnt = {}
    for f in findings:
        cnt[f["sev"]] = cnt.get(f["sev"], 0) + 1
    d.heading("Ringkasan", 1)
    d.para([("%d temuan: " % len(findings), {"bold": True}),
            (", ".join("%d %s" % (cnt[s], SEV_WORD[s].lower()) for s in ("ERROR", "WARNING", "UNVERIFIED", "INFO") if cnt.get(s))
             or "tidak ada temuan", {})])
    if summary_rows:
        sh = {}
        for i, r in enumerate(summary_rows, start=1):
            sh[(i, 1)] = SEV_FILL.get(r[1], "FFFFFF")
        d.table([("Aturan / standar", "Status", "Temuan", "Keterangan")] +
                [(a, (SEV_WORD.get(b, b), {"bold": True, "color": SEV_HEX.get(b, "161616")}), str(c), e) for a, b, c, e in summary_rows],
                widths_cm=[5.2, 3.0, 1.6, 7.0], shade=sh)
    d.para([("Cara memakai laporan ini: ", {"bold": True}),
            ("setiap temuan punya ID (mis. F-0001) yang sama dengan laporan HTML dan panel Navigator QC di QGIS. Gambar peta "
             "menyorot lokasi temuan dengan warna tingkatnya. Isi kolom catatan reviewer, lalu kirim dokumen ini bersama "
             "berkas desain.", {"color": "393939"})])
    d.page_break()
    d.heading("Rincian temuan", 1)
    for k, f in enumerate(findings[:max_findings]):
        sev = f["sev"]
        d.heading("%s  ·  %s" % (f["fid"], f.get("title") or ""), 2)
        val = ""
        if f.get("value") not in (None, ""):
            val = "%s%s" % (f["value"], (" " + f["unit"]) if f.get("unit") else "")
            if f.get("limit") not in (None, ""):
                val += "  (batas %s%s)" % (f["limit"], (" " + f["unit"]) if f.get("unit") else "")
        rows = [("Butir", "Isi"),
                ("Tingkat", (SEV_WORD.get(sev, sev), {"bold": True, "color": SEV_HEX.get(sev, "161616")})),
                ("Objek", f.get("obj") or "-"),
                ("Arti temuan", f.get("arti") or "-"),
                ("Yang perlu dilakukan", f.get("fix") or "-")]
        if val:
            rows.append(("Nilai", val))
        if f.get("lat") is not None:
            rows.append(("Lokasi (lat, lon)", ("%.6f, %.6f" % (f["lat"], f["lon"]),
                                               {"mono": True, "link": gmaps(f["lat"], f["lon"]),
                                                "link_text": "Buka di Google Maps"})))
        if f.get("dasar"):
            rows.append(("Dasar aturan", f["dasar"]))
        if f.get("source"):
            rows.append(("File sumber", (f["source"], {"mono": True})))
        rows.append(("Catatan reviewer", ""))
        d.table(rows, widths_cm=[4.2, 12.6], shade={(1, 1): SEV_FILL.get(sev, "FFFFFF")})
        img = images.get(f["fid"])
        if img:
            d.image(img, width_cm=15.5, caption="Gambar %s. Lokasi temuan disorot; skala batang di kiri bawah, utara ke atas." % f["fid"])
        if k < len(findings[:max_findings]) - 1 and (k + 1) % 2 == 0:
            d.page_break()
    if len(findings) > max_findings:
        # 3.15.2: sisanya tetap didaftar (tabel ringkas tanpa gambar), jadi Word memuat SEMUA temuan. Dulu hanya ditulis
        # 'daftar lengkap ada di laporan HTML', padahal HTML juga membatasi daftar per standar.
        rest = findings[max_findings:]
        d.heading("Temuan lain (%d, tanpa gambar)" % len(rest), 1)
        d.para([("Rincian bergambar di atas memuat %d temuan pertama (paling berat dulu). %d temuan berikut didaftar "
                 "ringkas; lokasi tiap titik ada di QC_TEMUAN.shp/.kmz dan panel Navigator QC." % (max_findings, len(rest)),
                 {"color": "393939"})])
        d.table([("ID", "Tingkat", "Temuan", "Keterangan")] +
                [(f["fid"], SEV_WORD.get(f["sev"], f["sev"]), f.get("title") or "", f.get("arti") or "-") for f in rest],
                widths_cm=[1.8, 2.8, 4.2, 8.0])


def _pendek(t, n):
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[:n - 1].rstrip(" ,;:") + "…"


def ringkasan_reject(path, cluster, status, remarks_text, meta_line, items, footer="", lampiran=None):
    """3.15.29: halaman 1 laporan Word untuk desainer/vendor: hanya alasan REJECT, tiap alasan spesifik dengan bukti.
    items: [dict(judul, rincian, bukti=[teks], aksi, img=bytes|None, n_lain, lat, lon)] urut sama dengan remarks.
    Bila tidak ada alasan reject, halaman 1 hanya menyatakan status.
    3.15.30 (arahan pengguna 7 Des 2026: 'yang membantu jangan hilang'): alasan berpeta diberi koordinat + tautan
    Google Maps; lampiran = dict(meta_rows, summary_rows, findings, images) -> mulai halaman 2 rincian lengkap seperti
    sebelum 3.15.29 (ringkasan per aturan, tiap temuan dengan lokasi lat/lon, tautan Maps dan gambar peta)."""
    d = Doc(title="Hasil QC - %s" % cluster, author="Seranta")
    _halaman_reject(d, cluster, status, remarks_text, meta_line, items, footer)
    if lampiran:
        d.page_break()
        d.para([("Lampiran: rincian QC untuk reviewer", {})], style="Title")
        d.para([("Halaman 1 cukup untuk desainer. Lampiran ini memuat semua temuan (juga yang bukan alasan reject) "
                 "dengan ID yang sama dengan laporan HTML, QC_TEMUAN.kmz dan Navigator QC; koordinat tiap temuan bisa "
                 "disalin atau dibuka di Google Maps.", {"color": "525252", "size": 9})], space_after=160)
        isi_rincian(d, lampiran.get("meta_rows") or [], lampiran.get("summary_rows") or [],
                    lampiran.get("findings") or [], lampiran.get("images") or {})
    return d.save(path)


def _halaman_reject(d, cluster, status, remarks_text, meta_line, items, footer=""):
    d.margin = (737, 737, 680, 737)               # 1,3 cm; isi 1 halaman A4
    d.footer_text = footer
    reject = status == "REJECT" and items
    col = "DA1E28" if reject else "198038"
    d.para([("HASIL QC SURVEI: %s" % ("REJECT" if reject else {"APPROVE": "APPROVE"}.get(status, status or "-")),
             {"bold": True, "color": col, "size": 15})], space_after=0)
    d.para([(cluster, {"bold": True, "size": 11})], space_after=0)
    d.para([(meta_line, {"color": "525252", "size": 8})], space_after=60)
    if not reject:
        d.para([("Tidak ada alasan reject. ", {"bold": True, "size": 10}),
                ("Data survei bisa dilanjutkan ke desain.", {"size": 10})], space_after=60)
        if remarks_text:
            d.para([("Remarks: ", {"bold": True, "size": 9}), (remarks_text, {"size": 9})])
        return
    n = len(items)
    padat = n > 6                                  # banyak alasan: teks & gambar dipadatkan agar tetap 1 halaman
    tampil = items[:9]
    d.para([("Remarks: ", {"bold": True, "size": 9}), (remarks_text or "-", {"size": 9})], space_after=40)
    d.para([("%d alasan reject. Perbaiki semuanya lalu kirim ulang; tiap alasan menyebut lokasi/baris yang salah dan "
             "buktinya." % n, {"size": 8.5, "color": "393939"})], space_after=60)
    rows = [[d.p_xml([("No", {"bold": True, "color": "FFFFFF"})], size=8.5),
             d.p_xml([("Alasan reject, bukti, dan perbaikan", {"bold": True, "color": "FFFFFF"})], size=8.5),
             d.p_xml([("Peta bukti", {"bold": True, "color": "FFFFFF"})], size=8.5, align="center")]]
    w_img = 3.7 if padat else 4.5
    fills = {}
    for k, it in enumerate(tampil, 1):
        sel = [d.p_xml([(it.get("judul") or "Alasan reject", {"bold": True, "color": "A2191F"})], size=9, after=20),
               d.p_xml(_pendek(it.get("rincian"), 190 if padat else 300), size=8, after=20)]
        bk = [b for b in (it.get("bukti") or []) if b][:1 if padat else 2]
        # bukti data tabel/berkas (tanpa peta) boleh lebih panjang: mis. keempat kolom header harus terbaca utuh
        lim_ = (150 if padat else 210) if it.get("img") else (300 if padat else 460)
        for b in bk:
            sel.append(d.p_xml([("Bukti: ", {"bold": True}), (_pendek(b, lim_), {})], size=8, after=10))
        n_lain = int(it.get("n_lain") or 0) + max(0, len([b for b in (it.get("bukti") or []) if b]) - len(bk))
        if n_lain:
            sel.append(d.p_xml([("+%d lokasi lain dengan masalah sama (daftar lengkap di HTML / QC_TEMUAN.kmz)"
                                 % n_lain, {"italic": True, "color": "525252"})], size=7.5, after=10))
        if it.get("img") and it.get("lat") is not None:
            sel.append(d.p_xml([("Lokasi: ", {"bold": True}),
                                ("%.6f, %.6f" % (it["lat"], it["lon"]), {"mono": True}), ("  ", {}),
                                ("Google Maps", {"link": gmaps(it["lat"], it["lon"])})], size=8, after=10))
        if it.get("aksi"):
            sel.append(d.p_xml([("Perbaikan: ", {"bold": True, "color": "0043CE"}),
                                (_pendek(it["aksi"], 140 if padat else 200), {"color": "0043CE"})], size=8))
        gb = d.img_xml(it["img"], w_img) if it.get("img") else d.p_xml([("tanpa peta (data tabel/berkas)",
                                                                          {"italic": True, "color": "8D8D8D"})],
                                                                        size=7.5, align="center")
        rows.append([d.p_xml([(str(k), {"bold": True})], size=9, align="center"), "".join(sel), gb])
        if k % 2 == 0:
            fills[k] = "F7F7F7"
    d.grid(rows, [0.7, 18.4 - 0.7 - (w_img + 0.25), w_img + 0.25], fills=fills)
    if n > len(tampil):
        d.para([("+%d alasan reject lain: lihat RINGKASAN_QC.html." % (n - len(tampil)), {"bold": True, "size": 8.5})])
