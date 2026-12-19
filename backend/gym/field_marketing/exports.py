"""خروجی‌های بازاریابانِ میدانی: اکسلِ چندبرگه (بی‌بستهٔ بیرونی، با zipfile)، PDF با WeasyPrint (فونتِ وزیرمتنِ سرور) و QR با segno.

همه فقط بایت می‌سازند؛ ویوها پاسخِ دانلود را با نامِ فایل می‌دهند. هیچ فایلی روی دیسک نمی‌ماند.
"""
import io
import zipfile
from datetime import date, datetime
from decimal import Decimal
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.template.loader import render_to_string

_XML_BAD = {c: None for c in list(range(0, 9)) + [11, 12] + list(range(14, 32))}
_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def _col(n):
    """شمارهٔ ستون (از ۰) ⇒ حرفِ اکسل (A، B، …، AA)."""
    s, n = '', n + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell_text(v):
    """مقدار ⇒ متنِ چاپی: تاریخ ⇒ جلالی با رقمِ لاتین، بولی ⇒ بله/خیر، None ⇒ ''."""
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'بله' if v else 'خیر'
    if isinstance(v, (date, datetime)):
        from accounting import jalali
        return jalali.fmt_datetime(v) if isinstance(v, datetime) else jalali.fmt(v)
    return v


def _sheet_xml(headers, rows):
    """XML ِ یک برگه: سطرِ اول پررنگ و ثابت، نمای راست‌به‌چپ، عدد عدد و بقیه متنِ درون‌خطی."""
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="%s">' % _NS,
           '<sheetViews><sheetView rightToLeft="1" workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
           '</sheetView></sheetViews><sheetData>']
    for i, values in enumerate([headers] + [list(r) for r in rows], start=1):
        cells = []
        for j, v in enumerate(values):
            v = _cell_text(v)
            ref = '%s%d' % (_col(j), i)
            style = ' s="1"' if i == 1 else ''
            if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool):
                cells.append('<c r="%s"%s><v>%s</v></c>' % (ref, style, v))
            elif v != '':
                cells.append('<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (
                    ref, style, escape(str(v).translate(_XML_BAD))))
        out.append('<row r="%d">%s</row>' % (i, ''.join(cells)))
    out.append('</sheetData></worksheet>')
    return ''.join(out)


def xlsx(sheets):
    """sheets: فهرستِ (نامِ برگه، سرستون‌ها، سطرها) ⇒ بایت‌های یک فایلِ .xlsx ِ معتبر."""
    names, seen = [], set()
    for k, (name, _, _) in enumerate(sheets, start=1):
        nm = (str(name) or 'Sheet%d' % k)[:31]
        for ch in '[]:*?/\\':
            nm = nm.replace(ch, ' ')
        while nm in seen:
            nm = (nm[:28] + ' %d' % k)[:31]
        seen.add(nm)
        names.append(nm)
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
    ct += ['<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
           % k for k in range(1, len(sheets) + 1)]
    ct.append('</Types>')
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="%s" xmlns:r="%s"><sheets>%s</sheets></workbook>' % (
        _NS, _REL, ''.join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(n), k, k) for k, n in enumerate(names, start=1))))
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    rels += ['<Relationship Id="rId%d" Type="%s/worksheet" Target="worksheets/sheet%d.xml"/>' % (k, _REL, k) for k in range(1, len(sheets) + 1)]
    rels.append('<Relationship Id="rId%d" Type="%s/styles" Target="styles.xml"/></Relationships>' % (len(sheets) + 1, _REL))
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="%s">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>' % _NS)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', ''.join(ct))
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                                  'package/2006/relationships"><Relationship Id="rId1" Type="%s/officeDocument" Target="xl/workbook.xml"/>'
                                  '</Relationships>' % _REL)
        z.writestr('xl/workbook.xml', wb)
        z.writestr('xl/_rels/workbook.xml.rels', ''.join(rels))
        z.writestr('xl/styles.xml', styles)
        for k, (_, headers, rows) in enumerate(sheets, start=1):
            z.writestr('xl/worksheets/sheet%d.xml' % k, _sheet_xml(headers, rows))
    return buf.getvalue()


def pdf_from_template(template, context):
    """قالبِ HTML را با WeasyPrint به PDF تبدیل می‌کند (هیچ نشانیِ بیرونی خوانده نمی‌شود). خروجی: بایت یا None اگر WeasyPrint نبود/خطا داد."""
    html = render_to_string(template, context)
    try:
        from weasyprint import HTML
    except (ImportError, OSError):
        return None
    try:
        return HTML(string=html, base_url='/nonexistent/').write_pdf()
    except Exception:
        import logging
        logging.getLogger('field_marketing').exception('field_marketing: ساختِ PDF نشد')
        return None


def download(content, filename, content_type):
    """پاسخِ دانلود با نامِ فایلِ لاتین (نامِ فارسی در هدر مشکلِ مرورگرها را دارد)."""
    resp = HttpResponse(content, content_type=content_type)
    resp['Content-Disposition'] = 'attachment; filename="%s"' % filename
    resp['Cache-Control'] = 'private, no-store'
    return resp


XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def qr_bytes(url, kind='png', scale=10):
    """QR ِ یک نشانی با segno ⇒ بایت‌های PNG یا SVG (سطحِ تصحیحِ خطای M، حاشیهٔ ۳)."""
    import segno
    q = segno.make(url, error='m', micro=False)
    buf = io.BytesIO()
    if kind == 'svg':
        q.save(buf, kind='svg', scale=scale, border=3, xmldecl=False, svgns=True, nl=False, dark='#163F75')
    else:
        q.save(buf, kind='png', scale=scale, border=3, dark='#163F75')
    return buf.getvalue()


def data_uri(raw, mime):
    """بایت ⇒ نشانیِ data: (برای جاسازیِ QR و لوگو در PDF بی‌خواندنِ فایلِ بیرونی)."""
    import base64
    return 'data:%s;base64,%s' % (mime, base64.b64encode(raw).decode('ascii'))


def logo_data_uri():
    """لوگوی چغر (pdf_generator/assets/chegher_logo.png) به‌صورتِ data: یا '' اگر نبود."""
    import os
    from django.conf import settings
    path = os.path.join(settings.BASE_DIR, 'pdf_generator', 'assets', 'chegher_logo.png')
    try:
        with open(path, 'rb') as fh:
            return data_uri(fh.read(), 'image/png')
    except OSError:
        return ''
