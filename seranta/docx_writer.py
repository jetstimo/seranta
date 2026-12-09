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
import re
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
        self.page_numbers = True                    # 3.15.33: ringkasan 1 halaman tanpa 'Halaman 1'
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
        tmp = path + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in self.parts():
                z.writestr(name, data)
        os.replace(tmp, path)
        return path

    def parts(self):
        """[(nama bagian, isi)] paket .docx. 3.15.33: dipakai juga laporan gabungan (Word dirangkai di browser)."""
        W ='xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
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
        nomor = ('<w:r><w:rPr><w:color w:val="6F6F6F"/><w:sz w:val="16"/></w:rPr><w:tab/>'
                 '<w:t xml:space="preserve">Halaman </w:t></w:r><w:r><w:rPr><w:color w:val="6F6F6F"/><w:sz w:val="16"/></w:rPr>'
                 '<w:fldChar w:fldCharType="begin"/></w:r><w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:instrText xml:space="preserve"> '
                 'PAGE </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:rPr><w:color w:val="6F6F6F"/>'
                 '<w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>') \
            if self.page_numbers else ""
        ftr = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr %s><w:p><w:pPr><w:tabs><w:tab w:val="right" '
               'w:pos="9864"/></w:tabs></w:pPr>%s%s</w:p></w:ftr>'
               % (W, self._run(self.footer_text, color="6F6F6F", size=8) if self.footer_text else "", nomor))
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
                'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>%s</dc:title>%s'
                '</cp:coreProperties>' % (_x(self.title), ("<dc:creator>%s</dc:creator>" % _x(self.author))
                                          if self.author else ""))
        out = [("[Content_Types].xml", ct), ("_rels/.rels", root), ("docProps/core.xml", core),
               ("word/document.xml", document), ("word/styles.xml", styles), ("word/header1.xml", hdr),
               ("word/footer1.xml", ftr), ("word/_rels/document.xml.rels", "".join(rels_doc))]
        out += [("word/media/%s" % name, data) for name, data, _e in self.media]
        return out


SEV_HEX = dict(zip(("ERROR", "WARNING", "UNVERIFIED", "INFO", "PASS", "CEK"), ("DA1E28", "BA4E00", "6F6F6F", "0043CE", "198038", "DA1E28")))
SEV_WORD = dict(zip(("ERROR", "WARNING", "UNVERIFIED", "INFO", "PASS", "CEK"), ("Wajib diperbaiki", "Perlu ditinjau", "Belum bisa dicek", "Catatan", "Lolos", "Perlu dicek")))
SEV_FILL = dict(zip(("ERROR", "WARNING", "UNVERIFIED", "INFO", "PASS", "CEK"), ("FFF1F1", "FFF2E8", "F4F4F4", "EDF5FF", "DEFBE6", "FFF1F1")))


def qc_report(path, title, subtitle, meta_rows, summary_rows, findings, images, footer="", max_findings=150):
    """Laporan QC Word standar Seranta.
    meta_rows: [(label, nilai)]; summary_rows: [(aturan/standar, tingkat, jumlah, keterangan)];
    findings: [dict(fid, sev, title, obj, arti, fix, value, limit, unit, lat, lon, dasar, source)];
    images: {fid: jpeg_bytes}."""
    title, subtitle, footer = umum(title), umum(subtitle), umum(footer)
    d = Doc(title=title)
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
    d.table([("Keterangan", "Nilai")] + [(k, umum(v)) for k, v in meta_rows if v not in (None, "")], widths_cm=[5.0, 11.8])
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
                [(umum(a), (SEV_WORD.get(b, b), {"bold": True, "color": SEV_HEX.get(b, "161616")}), str(c), umum(e))
                 for a, b, c, e in summary_rows],
                widths_cm=[5.2, 3.0, 1.6, 7.0], shade=sh)
    # 3.15.33: teks umum (dokumen ini bisa diteruskan ke pihak lain; tanpa nama alat / berkas internal)
    d.para([("Cara membaca: ", {"bold": True}),
            ("setiap temuan diberi nomor (F-0001 dan seterusnya). Gambar peta menyorot lokasi temuan dengan warna "
             "tingkatnya; koordinat bisa disalin atau dibuka di Google Maps. Kolom catatan reviewer boleh diisi.",
             {"color": "393939"})])
    d.page_break()
    d.heading("Rincian temuan", 1)
    for k, f in enumerate(findings[:max_findings]):
        sev = f["sev"]
        d.heading("%s  ·  %s" % (f["fid"], umum(f.get("title") or "")), 2)
        val = ""
        if f.get("value") not in (None, ""):
            val = "%s%s" % (f["value"], (" " + f["unit"]) if f.get("unit") else "")
            if f.get("limit") not in (None, ""):
                val += "  (batas %s%s)" % (f["limit"], (" " + f["unit"]) if f.get("unit") else "")
        rows = [("Butir", "Isi"),
                ("Tingkat", (SEV_WORD.get(sev, sev), {"bold": True, "color": SEV_HEX.get(sev, "161616")})),
                ("Objek", f.get("obj") or "-"),
                ("Arti temuan", umum(f.get("arti")) or "-"),
                ("Yang perlu dilakukan", umum(f.get("fix")) or "-")]
        if val:
            rows.append(("Nilai", val))
        if f.get("lat") is not None:
            rows.append(("Lokasi (lat, lon)", ("%.6f, %.6f" % (f["lat"], f["lon"]),
                                               {"mono": True, "link": gmaps(f["lat"], f["lon"]),
                                                "link_text": "Buka di Google Maps"})))
        if f.get("dasar"):
            rows.append(("Dasar aturan", umum(f["dasar"])))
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
                 "ringkas beserta koordinatnya." % (max_findings, len(rest)), {"color": "393939"})])
        d.table([("ID", "Tingkat", "Temuan", "Keterangan")] +
                [(f["fid"], SEV_WORD.get(f["sev"], f["sev"]), umum(f.get("title") or ""),
                  umum(f.get("arti") or "-") + (" [%.6f, %.6f]" % (f["lat"], f["lon"]) if f.get("lat") is not None else ""))
                 for f in rest],
                widths_cm=[1.8, 2.8, 4.2, 8.0])


def _pendek(t, n):
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[:n - 1].rstrip(" ,;:") + "…"


# ---------------------------------------------------------------------------------------------------------------------
# 3.15.33 (arahan pengguna 9 Des 2026): Word yang diunduh = HANYA temuan reject, 1 halaman, bahasa umum.
# Dokumen ini diteruskan ke pihak lain, jadi tidak menyebut nama alat, versi, atau berkas kerja internal.
# ---------------------------------------------------------------------------------------------------------------------
_UMUM = [
    (r"\s*\((?:[^()]*?)(?:HTML|QC_TEMUAN|QC_GAMBAR|Navigator|RINGKASAN_QC)(?:[^()]*?)\)", ""),
    (r"\s*\b(?:[Dd]aftar lengkap|[Ll]ihat|[Bb]uka)\s+(?:di|ada di)?\s*(?:laporan\s+)?(?:HTML|RINGKASAN_QC\.html|QC_TEMUAN"
     r"[\w./]*|panel Navigator QC|Navigator QC)[^.;]*", ""),
    (r"\bStandar tambahan Seranta\b", "Standar tambahan"),
    (r"\s*\b(?:otomatis\s+)?oleh Seranta\b", ""),
    (r"\bSeranta\s+mengenali\b", "Sistem mengenali"),
    (r"\bjalankan Seranta\b", "periksa"),
    (r"\s*\bSeranta(?:\s+v?\d+(?:\.\d+)+)?\b", ""),
    (r"\bSimpul\s+v?\d+(?:\.\d+)+", ""),
    (r"\b(?:panel\s+)?Navigator QC\b", "daftar temuan"),
    (r"\bRINGKASAN_QC\.html\b", "laporan"),
    (r"\bQC_TEMUAN(?:\.shp|\.kmz|\.csv)?(?:/\.kmz)?\b", "daftar temuan"),
    (r"\bQC_GAMBAR\b", "gambar"),
    (r"\bdi QGIS\b", "di peta"),
    (r"\bQGIS\b", "peta"),
]
_UMUM_RX = [(re.compile(a), b) for a, b in _UMUM]


def umum(t):
    """Teks untuk Word/Excel yang diteruskan ke pihak lain: tanpa nama alat, versi, atau nama berkas kerja internal."""
    t = str(t if t is not None else "")
    for rx, rp in _UMUM_RX:
        t = rx.sub(rp, t)
    t = re.sub(r"[ \t]{2,}", " ", t).replace(" .", ".").replace(" ,", ",").strip()
    return re.sub(r"[;,:]+$", "", t).rstrip()


def _tanpa_id(t):
    """'F-0012: HP 34 berjarak ...' -> 'HP 34 berjarak ...' (nomor temuan hanya berarti di laporan internal)."""
    return re.sub(r"(?:^|(?<=[;,]\s))F-\d{4}:\s*", "", str(t or ""))


def nama_pendek(label, cid=""):
    """'BANDUNG BARAT_2296833509_KERTAJAYA_RW 01_174HP_RPS' -> 'KERTAJAYA RW 01' (nama cluster tanpa kota, ID, HP, vendor)."""
    t = str(label or "")
    if cid:
        t = t.replace(str(cid), " ")
    t = re.sub(r"(?<!\d)\d{9,12}(?!\d)", " ", t)
    t = re.sub(r"-\d{8}T\d{6}Z-\d+-\d+$", "", t.strip())
    t = re.sub(r"[_\s-]+\d+\s*HP(?![A-Za-z]).*$", "", t, flags=re.IGNORECASE)
    ps = [p.strip() for p in re.split(r"_+", t) if p.strip()]
    if len(ps) > 1 and re.match(r"^(KAB\.?\s*|KOTA\s+)?[A-Za-z .]+$", ps[0]):
        ps = ps[1:]
    t = " ".join(" ".join(ps).split())
    return _pendek(t, 30) if t else ""


_ST_JUDUL = {"REJECT": "Reject", "APPROVE DENGAN CATATAN": "Approve dengan catatan", "APPROVE": "Approve"}

# Perkiraan tinggi teks (Calibri): lebar rata-rata huruf ~0,019 cm per pt, tinggi baris ~1,25 x ukuran huruf.
_CPT = 0.0172
_LH = 0.0353 * 1.22
_HALAMAN_CM = 29.7 - 1.3 - 1.25           # A4 dikurangi margin atas/bawah ringkasan
_AMAN = 0.95                              # cadangan (perkiraan lebar huruf tidak persis)


def _baris(text, lebar_cm, sz):
    if not text:
        return 0
    cpl = max(10, int(lebar_cm / (sz * _CPT)))
    return sum(max(1, -(-len(p) // cpl)) for p in str(text).split("\n"))


def _tinggi(parts, lebar_cm):
    """parts: [(teks, ukuran pt)] -> tinggi cm (paragraf berurutan dalam satu sel / halaman)."""
    return sum(_baris(t, lebar_cm, sz) * sz * _LH + 0.04 for t, sz in parts if t)


# tingkat kepadatan halaman reject 1 cluster (dipilih yang paling lega yang masih muat 1 halaman)
_LV_CL = [dict(sj=9.5, st=8.5, lr=320, nb=2, lb=230, la=220, wi=4.6),
          dict(sj=9.0, st=8.0, lr=240, nb=2, lb=180, la=170, wi=4.2),
          dict(sj=8.5, st=7.5, lr=180, nb=1, lb=150, la=140, wi=3.6),
          dict(sj=8.0, st=7.0, lr=130, nb=1, lb=120, la=110, wi=3.1)]          # terkecil 7 pt: tetap terbaca dicetak


def ringkasan_reject(path, cluster, status, remarks_text, meta_line, items, footer="", lampiran=None, rincian_path=None):
    """Word untuk desainer/vendor: SATU HALAMAN, hanya alasan REJECT (sama persis dengan keputusan remarks), tiap alasan
    dengan bukti, lokasi (koordinat + Google Maps) dan peta kecil. items: [dict(judul, rincian, bukti=[teks], aksi,
    img=bytes|None, n_lain, lat, lon)].
    3.15.33 (arahan pengguna 9 Des 2026): yang diunduh hanya 1 halaman temuan reject dan berbahasa umum. Rincian semua
    temuan (dulu lampiran mulai halaman 2) ditulis ke berkas TERPISAH rincian_path, tidak dibuang."""
    d = Doc(title="Hasil review data survei - %s" % cluster)
    _halaman_reject(d, cluster, status, remarks_text, meta_line, items, footer)
    d.save(path)
    if lampiran and rincian_path:
        rincian_qc(rincian_path, cluster, lampiran)
    return path


def rincian_qc(path, cluster, lampiran):
    """Rincian semua temuan (ringkasan per aturan, tiap temuan dengan lokasi, tautan Maps, peta) - untuk reviewer."""
    d = Doc(title="Rincian temuan - %s" % cluster)
    d.header_text = "Rincian temuan - %s" % cluster
    d.para([("Rincian temuan", {})], style="Title")
    d.para([(cluster, {"color": "525252", "size": 11})], space_after=160)
    isi_rincian(d, lampiran.get("meta_rows") or [], lampiran.get("summary_rows") or [],
                lampiran.get("findings") or [], lampiran.get("images") or {})
    return d.save(path)


def _sel_reject(it, lv):
    """Isi teks satu alasan reject menurut tingkat kepadatan lv -> [(teks, ukuran, jenis)]."""
    out = [(umum(it.get("judul") or "Alasan reject"), lv["sj"], "judul")]
    r = umum(it.get("rincian"))
    if r and r.lower() != out[0][0].lower():
        out.append((_pendek(r, lv["lr"]), lv["st"], "rincian"))
    bk = [umum(_tanpa_id(b)) for b in (it.get("bukti") or []) if b]
    lb = lv["lb"] if it.get("img") else int(lv["lb"] * 1.6)     # bukti data tabel/berkas boleh lebih panjang
    for b in bk[:lv["nb"]]:
        out.append(("Bukti: " + _pendek(b, lb), lv["st"], "bukti"))
    n_lain = int(it.get("n_lain") or 0) + max(0, len(bk) - lv["nb"])
    if n_lain:
        out.append(("+%d titik/baris lain dengan masalah yang sama." % n_lain, lv["st"] - 0.5, "lain"))
    if it.get("lat") is not None:
        out.append(("Koordinat: %.6f, %.6f   Google Maps" % (it["lat"], it["lon"]), lv["st"], "lokasi"))
    if it.get("aksi"):
        out.append(("Perbaikan: " + _pendek(umum(it["aksi"]), lv["la"]), lv["st"], "aksi"))
    return out


def _halaman_reject(d, cluster, status, remarks_text, meta_line, items, footer=""):
    d.margin = (737, 737, 709, 737)               # 1,3 cm; isi 1 halaman A4
    d.footer_text = umum(footer)
    d.page_numbers = False
    remarks_text, meta_line = umum(remarks_text), umum(meta_line)
    remarks_text = re.sub(r"^(?:Reject|Approve dgn catatan|Approve dengan catatan)\s*:\s*", "", remarks_text)
    reject = status == "REJECT" and items
    col = "DA1E28" if reject else "198038"
    d.para([("HASIL REVIEW DATA SURVEI", {"bold": True, "size": 14}),
            ("   %s" % ("REJECT" if reject else _ST_JUDUL.get(status, status or "-").upper()),
             {"bold": True, "color": col, "size": 14})], space_after=0)
    d.para([(cluster, {"bold": True, "size": 11})], space_after=0)
    d.para([(meta_line, {"color": "525252", "size": 8})], space_after=80)
    if not reject:
        d.para([("Tidak ada temuan yang membuat data ini ditolak. ", {"bold": True, "size": 10}),
                ("Data survei bisa dilanjutkan ke tahap desain.", {"size": 10})], space_after=60)
        if remarks_text:
            d.para([("Catatan: ", {"bold": True, "size": 9}), (remarks_text, {"size": 9})])
        return
    n = len(items)
    pembuka = ("Data survei ini belum bisa diterima. Ada %d hal yang harus dibetulkan dulu; tiap poin menyebut lokasi atau "
               "baris data yang salah beserta buktinya. Setelah semua dibetulkan, kirim ulang datanya." % n) if n > 1 else (
        "Data survei ini belum bisa diterima karena 1 hal di bawah. Setelah dibetulkan, kirim ulang datanya.")
    W_TOTAL, W_NO = 18.4, 0.7
    kepala = (_tinggi([("HASIL REVIEW DATA SURVEI REJECT", 14), (cluster, 11), (meta_line, 8),
                       ("Ringkasan: " + (remarks_text or "-"), 9), (pembuka, 8.5)], W_TOTAL) + 0.45 + 0.35)

    def ukur(lv, k):
        w_txt = W_TOTAL - W_NO - (lv["wi"] + 0.25) - 0.25
        h = kepala
        for it in items[:k]:
            ht = _tinggi([(t, s) for t, s, _j in _sel_reject(it, lv)], w_txt) + 0.1
            hi = (lv["wi"] * 0.625 + 0.15) if it.get("img") else 0.5
            h += max(ht, hi)
        if k < n:
            h += _tinggi([("Juga harus dibetulkan: " + "; ".join(
                "%d) %s" % (j + 1, umum(x.get("judul"))) for j, x in enumerate(items[k:], k)), lv["st"])], W_TOTAL) + 0.1
        return h
    pilih = None
    for lv in _LV_CL:                               # semua alasan lengkap, sepadat yang perlu
        if ukur(lv, n) <= _HALAMAN_CM * _AMAN:
            pilih = (lv, n)
            break
    if pilih is None:                               # terlalu banyak alasan: yang terakhir diringkas satu baris
        lv = _LV_CL[-1]
        k = n
        while k > 1 and ukur(lv, k) > _HALAMAN_CM * _AMAN:
            k -= 1
        pilih = (lv, k)
    lv, k = pilih
    d.para([("Ringkasan: ", {"bold": True, "size": 9}), (remarks_text or "-", {"size": 9})], space_after=40)
    d.para([(pembuka, {"size": 8.5, "color": "393939"})], space_after=60)
    rows = [[d.p_xml([("No", {"bold": True, "color": "FFFFFF"})], size=8.5),
             d.p_xml([("Yang harus dibetulkan, bukti, dan cara membetulkan", {"bold": True, "color": "FFFFFF"})], size=8.5),
             d.p_xml([("Lokasi di peta", {"bold": True, "color": "FFFFFF"})], size=8.5, align="center")]]
    fills = {}
    for j, it in enumerate(items[:k], 1):
        sel = []
        for t, s, jenis in _sel_reject(it, lv):
            if jenis == "judul":
                sel.append(d.p_xml([(t, {"bold": True, "color": "A2191F"})], size=s, after=20))
            elif jenis == "bukti":
                sel.append(d.p_xml([("Bukti: ", {"bold": True}), (t[7:], {})], size=s, after=10))
            elif jenis == "lain":
                sel.append(d.p_xml([(t, {"italic": True, "color": "525252"})], size=s, after=10))
            elif jenis == "lokasi":
                sel.append(d.p_xml([("Koordinat: ", {"bold": True}), ("%.6f, %.6f" % (it["lat"], it["lon"]), {"mono": True}),
                                    ("   ", {}), ("Google Maps", {"link": gmaps(it["lat"], it["lon"])})], size=s, after=10))
            elif jenis == "aksi":
                sel.append(d.p_xml([("Perbaikan: ", {"bold": True, "color": "0043CE"}), (t[11:], {"color": "0043CE"})],
                                   size=s))
            else:
                sel.append(d.p_xml(t, size=s, after=20))
        gb = d.img_xml(it["img"], lv["wi"]) if it.get("img") else d.p_xml(
            [("bukti berupa isi data/berkas", {"italic": True, "color": "8D8D8D"})], size=7, align="center")
        rows.append([d.p_xml([(str(j), {"bold": True})], size=9, align="center"), "".join(sel), gb])
        if j % 2 == 0:
            fills[j] = "F7F7F7"
    d.grid(rows, [W_NO, W_TOTAL - W_NO - (lv["wi"] + 0.25), lv["wi"] + 0.25], fills=fills)
    if k < n:
        d.para([("Juga harus dibetulkan: ", {"bold": True, "size": lv["st"]}),
                ("; ".join("%d) %s" % (j + 1, umum(x.get("judul"))) for j, x in enumerate(items[k:], k)),
                 {"size": lv["st"]})], space_after=0)


# ---------------------------------------------------------------------------------------------------------------------
# Laporan gabungan (grup 1 PIC desain / batch): satu halaman per grup, temuan reject DIKELOMPOKKAN PER MASALAH sehingga
# satu masalah yang muncul di beberapa cluster tertulis sekali dengan bukti tiap cluster. Status / remarks tambahan bisa
# diubah reviewer di HTML, jadi dokumen memuat penanda yang diisi saat diunduh (isi_penanda di Python, fillDoc di JS):
#   {{ST:tok}}            status cluster
#   [[C:tok]]...[[/C:tok]] bukti cluster tok (dibuang bila status cluster itu bukan REJECT)
#   [[R:a|b]]...[[/R]]     baris masalah (dibuang bila semua clusternya bukan REJECT)
#   {{CATATAN:a|b}}        catatan reviewer untuk cluster a, b  ·  {{GNOTE}} catatan grup
# ---------------------------------------------------------------------------------------------------------------------
def tok(cid):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(cid or "?"))[:40]


_LV_GR = [dict(sj=9.0, st=8.0, le=260, nd=6), dict(sj=8.5, st=7.5, le=200, nd=5), dict(sj=8.0, st=7.0, le=150, nd=4),
          dict(sj=7.5, st=7.0, le=110, nd=3)]
_GW = (0.6, 4.2, 9.5, 4.1)                   # No | Masalah | Cluster dan bukti | Perbaikan (18,4 cm)


def _masalah(members):
    """Gabungkan alasan reject semua cluster REJECT menjadi daftar masalah unik (urut prioritas remarks).
    -> [dict(judul, aksi, ev=[(member, teks bukti)])]"""
    urut, by = [], {}
    maks = max([len(m.get("items") or []) for m in members] or [0])
    for pos in range(maks):
        for m in members:
            if m.get("status") != "REJECT":
                continue
            its = m.get("items") or []
            if pos >= len(its):
                continue
            it = its[pos]
            k = it.get("key") or umum(it.get("judul"))
            if k not in by:
                by[k] = {"judul": umum(it.get("judul") or "Alasan reject"), "aksi": umum(it.get("aksi")), "ev": []}
                urut.append(k)
            if not by[k]["aksi"] and it.get("aksi"):
                by[k]["aksi"] = umum(it["aksi"])
            r = umum(it.get("rincian"))
            b = [umum(_tanpa_id(x)) for x in (it.get("bukti") or []) if x]
            t = r if r and r.lower() != by[k]["judul"].lower() else ""
            if b and b[0] not in t:
                t = (t.rstrip(". ") + ". Bukti: " if t else "Bukti: ") + b[0]
            lain = int(it.get("n_lain") or 0) + max(0, len(b) - 1)
            ada = next((e for e in by[k]["ev"] if e[0] is m), None)
            if ada is not None:                       # cluster yang sama kena masalah yang sama dua kali: satu baris
                ada[2] += 1 + lain
            else:
                by[k]["ev"].append([m, t or by[k]["judul"], lain])
    pos_m = {id(m): i for i, m in enumerate(members)}
    out = [by[k] for k in urut]
    for p in out:
        p["ev"].sort(key=lambda e: pos_m.get(id(e[0]), 0))
    return out


def _label_m(m):
    nm = m.get("nama") or ""
    return ("%s %s" % (m["id"], nm)).strip() if nm and nm != m["id"] else m["id"]


def _halaman_grup(d, unit, lv_paksa=None):
    """Isi satu halaman grup ke d.body. unit = dict(judul, sub, members=[dict(id, nama, hp, status, items)]).
    Kembali (tingkat kepadatan, jumlah masalah tampil)."""
    ms = unit.get("members") or []
    probs = _masalah(ms)
    n_rej = sum(1 for m in ms if m.get("status") == "REJECT")
    banyak = len(ms) > 1
    judul = umum(unit.get("judul") or "")
    sub = umum(unit.get("sub") or "")
    if banyak:
        pembuka = ("Cluster-cluster ini dikerjakan sebagai satu paket desain, jadi direview bersama. Masalah yang sama di "
                   "beberapa cluster cukup ditulis sekali; kolom tengah menyebut cluster mana saja yang kena dan buktinya. "
                   "Mohon semua poin dibetulkan, lalu paket dikirim ulang sekaligus.")
    else:
        pembuka = ("Data survei cluster ini belum bisa diterima. Tiap poin menyebut lokasi atau baris data yang salah "
                   "beserta buktinya. Setelah semua dibetulkan, kirim ulang datanya.")
    if not probs:
        pembuka = ("Tidak ada temuan yang membuat data ditolak. Data survei bisa dilanjutkan ke tahap desain." if not n_rej
                   else "Status reject tanpa rincian alasan; lihat catatan reviewer di bawah.")
    w_ev = _GW[2] - 0.15
    kepala = _tinggi([("HASIL REVIEW DATA SURVEI", 14), (judul, 10.5), (sub, 8), (pembuka, 8.5)], 18.4) + 0.5
    if banyak:
        kepala += 0.62 + len(ms) * 0.42
    cad = 1.0                                         # ruang catatan reviewer yang diisi saat diunduh

    def ev_teks(p, lv):
        ev = p["ev"]
        out = [("%s: %s%s" % (_label_m(m), _pendek(t, lv["le"]), (" (+%d lainnya)" % n) if n else ""), m)
               for m, t, n in ev[:lv["nd"]]]
        sisa = [m.get("nama") or m["id"] for m, _t, _n in ev[lv["nd"]:]]
        return out, ("Juga di: " + ", ".join(sisa)) if sisa else ""

    def ukur(lv, k):
        h = kepala + cad + 0.45
        for p in probs[:k]:
            ev, sisa = ev_teks(p, lv)
            he = _tinggi([(t, lv["st"]) for t, _m in ev] + ([(sisa, lv["st"])] if sisa else []), w_ev)
            hj = _tinggi([(p["judul"], lv["sj"])], _GW[1] - 0.15)
            ha = _tinggi([(_pendek(p["aksi"], lv["le"]), lv["st"])], _GW[3] - 0.15)
            h += max(he, hj, ha) + 0.1
        if k < len(probs):
            h += _tinggi([("Juga harus dibetulkan: " + "; ".join(p["judul"] for p in probs[k:]), lv["st"])], 18.4)
        return h
    lv, k = (lv_paksa or _LV_GR[0]), len(probs)
    if lv_paksa is None:
        for lv in _LV_GR:
            if ukur(lv, k) <= _HALAMAN_CM * _AMAN:
                break
        else:
            lv = _LV_GR[-1]
            while k > 1 and ukur(lv, k) > _HALAMAN_CM * _AMAN:
                k -= 1
    ada_rej = bool(n_rej)
    d.para([("HASIL REVIEW DATA SURVEI", {"bold": True, "size": 14}),
            ("   {{UST:%s}}" % "|".join(tok(m["id"]) for m in ms) if ada_rej else "   APPROVE",
             {"bold": True, "color": "DA1E28" if ada_rej else "198038", "size": 14})], space_after=0)
    if judul:
        d.para([(judul, {"bold": True, "size": 10.5})], space_after=0)
    if sub:
        d.para([(sub, {"color": "525252", "size": 8})], space_after=60)
    d.para([(pembuka, {"size": 8.5, "color": "393939"})], space_after=60)
    no_of = {}
    for j, p in enumerate(probs[:k], 1):
        for e in p["ev"]:
            if str(j) not in no_of.setdefault(e[0]["id"], []):
                no_of[e[0]["id"]].append(str(j))
    if banyak:
        rows = [["Cluster", "HP", "Status", "Poin yang harus dibetulkan"]]
        for m in ms:
            rows.append([_label_m(m), "-" if m.get("hp") in (None, "") else str(m["hp"]), "{{ST:%s}}" % tok(m["id"]),
                         ("{{PN:%s:%s}}" % (tok(m["id"]), ", ".join(no_of[m["id"]]))) if no_of.get(m["id"]) else "-"])
        d.table([[(c, {"bold": True, "color": "FFFFFF"}) if ri == 0 else c for c in r] for ri, r in enumerate(rows)],
                widths_cm=[7.6, 1.4, 3.6, 5.8], header=True, font_size=8)
    if probs:
        hdr = ["No", "Masalah", "Cluster dan bukti" if banyak else "Bukti", "Cara membetulkan"]
        trs = ["<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>%s</w:tr>" % "".join(
            '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="262626"/></w:tcPr>%s'
            '</w:tc>' % (int(_GW[i] * 567), d.p_xml([(h, {"bold": True, "color": "FFFFFF"})], size=8)) for i, h in enumerate(hdr))]
        for j, p in enumerate(probs[:k], 1):
            ev, sisa = ev_teks(p, lv)
            ev_x = "".join("[[C:%s]]%s[[/C:%s]]" % (
                tok(m["id"]), d.p_xml([("%s: " % _label_m(m), {"bold": True}), (t[len(_label_m(m)) + 2:], {})],
                                      size=lv["st"], after=30), tok(m["id"])) if banyak else
                d.p_xml(t[len(_label_m(m)) + 2:], size=lv["st"], after=30) for t, m in ev)
            if sisa:
                ev_x += d.p_xml([(sisa, {"italic": True, "color": "525252"})], size=lv["st"])
            fill = ('<w:shd w:val="clear" w:color="auto" w:fill="F7F7F7"/>' if j % 2 == 0 else "")
            cells = [d.p_xml([(str(j), {"bold": True})], size=lv["sj"], align="center"),
                     d.p_xml([(p["judul"], {"bold": True, "color": "A2191F"})], size=lv["sj"]),
                     ev_x or "<w:p/>",
                     d.p_xml([(_pendek(p["aksi"], lv["le"]) or "-", {"color": "0043CE"})], size=lv["st"])]
            ids = "|".join(tok(e[0]["id"]) for e in p["ev"])
            trs.append("[[R:%s]]<w:tr><w:trPr><w:cantSplit/></w:trPr>%s</w:tr>[[/R]]" % (ids, "".join(
                '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>%s</w:tc>' % (int(_GW[i] * 567), fill, c)
                for i, c in enumerate(cells))))
        b = '<w:%s w:val="single" w:sz="4" w:space="0" w:color="C6C6C6"/>'
        d.body.append('<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:tblBorders>%s</w:tblBorders>'
                      '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="30" w:type="dxa"/><w:left w:w="70" '
                      'w:type="dxa"/><w:bottom w:w="30" w:type="dxa"/><w:right w:w="70" w:type="dxa"/></w:tblCellMar>'
                      '</w:tblPr><w:tblGrid>%s</w:tblGrid>%s</w:tbl>' % (
                          int(sum(_GW) * 567), "".join(b % s for s in ("top", "left", "bottom", "right", "insideH", "insideV")),
                          "".join('<w:gridCol w:w="%d"/>' % int(w * 567) for w in _GW), "".join(trs)))
        d.body.append('<w:p><w:pPr><w:spacing w:after="40"/></w:pPr></w:p>')
    if k < len(probs):
        d.para([("Juga harus dibetulkan: ", {"bold": True, "size": lv["st"]}),
                ("; ".join("%d) %s" % (j + 1, p["judul"]) for j, p in enumerate(probs[k:], k)), {"size": lv["st"]})],
               space_after=40)
    d.body.append("{{CATATAN:%s}}" % "|".join(tok(m["id"]) for m in ms))
    return lv, k


def dokumen_grup(units, judul_dok="Hasil review data survei"):
    """Dokumen Word gabungan: satu halaman per unit (grup 1 PIC atau cluster berdiri sendiri) yang punya reject.
    units: [dict(judul, sub, members)]. Bila tidak ada reject sama sekali: satu halaman berisi status semua cluster.
    -> Doc (berpenanda; isi dengan isi_penanda sebelum disimpan, atau rangkai di browser)."""
    d = Doc(title=judul_dok)
    d.margin = (737, 737, 709, 737)
    d.page_numbers = False
    pakai = [u for u in units if any(m.get("status") == "REJECT" for m in u.get("members") or [])]
    if not pakai:
        semua = [m for u in units for m in u.get("members") or []]
        pakai = [{"judul": judul_dok, "sub": "%d cluster, tidak ada yang reject" % len(semua), "members": semua}]
    for i, u in enumerate(pakai):
        if i:
            d.page_break()
        _halaman_grup(d, u)
        if i == 0:
            d.body.append("{{GNOTE}}")
    return d


def _p_static(parts, size):
    """Paragraf tanpa tautan (dipakai saat mengisi penanda, di luar objek Doc)."""
    return '<w:p><w:pPr><w:spacing w:after="20"/></w:pPr>%s</w:p>' % "".join(
        Doc._run(t, size=size, **o) for t, o in parts if t)


def isi_penanda(xml, status=None, catatan=None, gnote=""):
    """Isi penanda dokumen gabungan (sama dengan fillDoc di laporan_grup.JS). status {tok: status}, catatan {tok: teks}."""
    status, catatan = status or {}, catatan or {}

    def keep(t):
        return status.get(t, "REJECT") == "REJECT"
    xml = re.sub(r"\[\[R:([^\]]*)\]\](.*?)\[\[/R\]\]",
                 lambda m: m.group(2) if any(keep(t) for t in m.group(1).split("|")) else "", xml, flags=re.S)
    xml = re.sub(r"\[\[C:([^\]]*)\]\](.*?)\[\[/C:\1\]\]", lambda m: m.group(2) if keep(m.group(1)) else "", xml,
                 flags=re.S)
    xml = re.sub(r"\{\{ST:([^}]*)\}\}", lambda m: _x(_ST_JUDUL.get(status.get(m.group(1), "REJECT"),
                                                                   status.get(m.group(1), "-"))), xml)
    xml = re.sub(r"\{\{PN:([^:}]*):([^}]*)\}\}", lambda m: m.group(2) if keep(m.group(1)) else "-", xml)
    xml = re.sub(r"\{\{UST:([^}]*)\}\}", lambda m: "REJECT" if any(keep(t) for t in m.group(1).split("|")) else "APPROVE",
                 xml)

    def cat(m):
        ls = [(t, catatan.get(t, "").strip()) for t in m.group(1).split("|") if catatan.get(t, "").strip()]
        return "".join(_p_static([("Catatan reviewer (%s): " % t, {"bold": True}), (c, {})], 8) for t, c in ls)
    xml = re.sub(r"\{\{CATATAN:([^}]*)\}\}", cat, xml)
    g = [ln for ln in str(gnote or "").split("\n") if ln.strip()]
    xml = xml.replace("{{GNOTE}}", "".join(_p_static([("Catatan reviewer: " if i == 0 else "", {"bold": True}),
                                                          (ln, {})], 8) for i, ln in enumerate(g)))
    return xml


def tulis_grup(path, units, status=None, judul_dok="Hasil review data survei"):
    """Tulis dokumen gabungan ke berkas (status asli, tanpa isian reviewer)."""
    d = dokumen_grup(units, judul_dok)
    if status is None:
        status = {tok(m["id"]): m.get("status") or "-" for u in units for m in u.get("members") or []}
    parts = d.parts()
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts:
            if name == "word/document.xml":
                data = isi_penanda(data, status)
            z.writestr(name, data)
    os.replace(tmp, path)
    return path
