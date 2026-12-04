"""엑셀(.xlsx) 읽기 — 표준 zipfile + XML 만 (2026-12-04).

레포에 openpyxl 이 없다. 값과 글자만 필요하므로 시트마다 행 리스트를 돌려준다. 일본 관청 파일은 공유 문자열에
후리가나(`rPh`)가 붙어 있어(「実数ジッスウ」) 본문 `t` 만 모은다. 순수 — 바이트를 받는다.
"""
import io
import re
import zipfile
import xml.etree.ElementTree as ET

_M = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
_R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def _shared(z):
    if 'xl/sharedStrings.xml' not in z.namelist():
        return []
    out = []
    for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall(f'{_M}si'):
        parts = [t.text or '' for t in si.findall(f'{_M}t')]
        parts += [t.text or '' for r in si.findall(f'{_M}r') for t in r.findall(f'{_M}t')]
        out.append(''.join(parts))
    return out


def _col(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def _sheet_paths(z):
    wb = ET.fromstring(z.read('xl/workbook.xml'))
    rels = {}
    if 'xl/_rels/workbook.xml.rels' in z.namelist():
        for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels')):
            target = r.get('Target') or ''
            rels[r.get('Id')] = target.lstrip('/') if target.startswith('/') else 'xl/' + target
    out = []
    for i, s in enumerate(wb.find(f'{_M}sheets'), 1):
        out.append((s.get('name'), rels.get(s.get(f'{_R}id')) or f'xl/worksheets/sheet{i}.xml'))
    return out


def read(raw):
    """{시트 이름: [[칸 글자, ...], ...]} — 빈 칸은 '', 행은 엑셀 순서(빈 행은 건너뛴다)."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    ss = _shared(z)
    out = {}
    for name, path in _sheet_paths(z):
        if path not in z.namelist():
            continue
        rows = {}
        for c in ET.fromstring(z.read(path)).iter(f'{_M}c'):
            m = re.match(r'([A-Z]+)(\d+)$', c.get('r') or '')
            if not m:
                continue
            v, t = c.find(f'{_M}v'), c.get('t')
            if v is None:
                inline = c.find(f'{_M}is')
                if inline is None:
                    continue
                val = ''.join(x.text or '' for x in inline.iter(f'{_M}t'))
            else:
                val = ss[int(v.text)] if t == 's' else (v.text or '')
            rows.setdefault(int(m.group(2)), {})[_col(m.group(1))] = val
        out[name] = [[r.get(i, '') for i in range(1, max(r) + 1)] for _, r in sorted(rows.items())]
    return out


def build(sheets):
    """시험용 — {시트: [[칸, ...], ...]} 를 최소 xlsx 바이트로(공유 문자열 + 인라인 없음)."""
    buf = io.BytesIO()
    strings, index = [], {}

    def sid(s):
        if s not in index:
            index[s] = len(strings)
            strings.append(s)
        return index[s]

    def letters(n):
        s = ''
        while n:
            n, r = divmod(n - 1, 26)
            s = chr(65 + r) + s
        return s

    sheet_xml = []
    for rows in sheets.values():
        body = []
        for ri, row in enumerate(rows, 1):
            cells = []
            for ci, v in enumerate(row, 1):
                if v == '' or v is None:
                    continue
                ref = f'{letters(ci)}{ri}'
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    cells.append(f'<c r="{ref}"><v>{v}</v></c>')
                else:
                    cells.append(f'<c r="{ref}" t="s"><v>{sid(str(v))}</v></c>')
            body.append(f'<row r="{ri}">{"".join(cells)}</row>')
        sheet_xml.append(f'<worksheet xmlns="{_M[1:-1]}"><sheetData>{"".join(body)}</sheetData></worksheet>')

    def esc(s):
        return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

    with zipfile.ZipFile(buf, 'w') as z:
        names = ''.join(f'<sheet name="{esc(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1))
        z.writestr('xl/workbook.xml', f'<workbook xmlns="{_M[1:-1]}" xmlns:r="{_R[1:-1]}"><sheets>{names}</sheets></workbook>')
        rels = ''.join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
        z.writestr('xl/_rels/workbook.xml.rels', f'<Relationships>{rels}</Relationships>')
        for i, x in enumerate(sheet_xml, 1):
            z.writestr(f'xl/worksheets/sheet{i}.xml', x)
        sis = ''.join(f'<si><t>{esc(s)}</t></si>' for s in strings)
        z.writestr('xl/sharedStrings.xml', f'<sst xmlns="{_M[1:-1]}">{sis}</sst>')
    return buf.getvalue()
