"""
Every RDF sheet ever uploaded, in one Excel workbook, to find and fix wrong uploads.

The website keeps two copies of each upload in RDF_TRACKER_DIR (see data/rdf_tracker.py):
    trackers/<day>.csv                 the one sheet the app uses for that day (a new upload for the same day replaces it)
    uploads/<yyyymmdd-hhmmss>_<name>   every upload exactly as sent, never overwritten
So a day that was overwritten by a sheet with the wrong date can still be recovered from uploads/.

Run it in Cloud Shell from the repo folder:
    python3 tools/rdf_uploads_report.py gs://advitia-weighbridge-data/rdf_report
or on a folder you already copied down with `gsutil -m cp -r gs://.../rdf_report .`:
    python3 tools/rdf_uploads_report.py ./rdf_report

It writes RDF_uploads_<today>.xlsx with:
    Uploads        one row per upload: when, file name, the day the sheet says, whether the app uses it now,
                   and warnings (date far from the upload time, file name date differs, same figures as another day)
    Daily matrix   every site down the side, every day across: RDF disposed that day, from the sheets in use
    one tab per upload ("28 Nov", "28 Nov (2)" for a later upload of the same day): all sites of that sheet
Only Python's standard library is needed.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import zipfile
from datetime import date, datetime
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from data import rdf_tracker  # noqa: E402

PHASE = {"p3": "Phase 3", "p2": "Phase 2", "p1x": "Phase 1 – 15%", "p1": "Phase 1", "old": "Old", "": ""}
_STAMP = re.compile(r"^(\d{8})-(\d{6})_(.*)$")


def fetch(src: str) -> str:
    """A local folder holding uploads/ and trackers/ (copies them down first when src is gs://)."""
    if not src.startswith("gs://"):
        return src
    out = tempfile.mkdtemp(prefix="rdf_")
    for sub in ("uploads", "trackers"):
        os.makedirs(os.path.join(out, sub))
        subprocess.run(["gsutil", "-m", "-q", "cp", src.rstrip("/") + f"/{sub}/*", os.path.join(out, sub)], check=False)
    return out


def dlabel(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def load(folder: str) -> list[dict]:
    up_dir, tr_dir = os.path.join(folder, "uploads"), os.path.join(folder, "trackers")
    in_use = {}
    if os.path.isdir(tr_dir):
        for n in os.listdir(tr_dir):
            with open(os.path.join(tr_dir, n), "rb") as f:
                in_use[n.removesuffix(".csv")] = f.read()
    rows = []
    for n in sorted(os.listdir(up_dir)) if os.path.isdir(up_dir) else []:
        with open(os.path.join(up_dir, n), "rb") as f:
            raw = f.read()
        m = _STAMP.match(n)
        when = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S") if m else None
        name = m.group(3) if m else n
        r = {"file": n, "name": name, "when": when, "raw": raw, "t": None, "error": ""}
        try:
            r["t"] = rdf_tracker.parse(raw, name)
        except rdf_tracker.TrackerError as e:
            r["error"] = str(e)
        rows.append(r)

    # Which upload is the one in use for its day, and what replaced the others
    last: dict[date, dict] = {}
    for r in rows:
        if r["t"]:
            last[r["t"].date] = r
    sigs: dict[tuple, list[date]] = {}
    for r in rows:
        t = r["t"]
        if not t:
            continue
        cur = in_use.get(t.date.isoformat())
        if cur == r["raw"]:
            r["status"] = "In use"
        elif last[t.date] is r:
            r["status"] = "Not in use (day deleted, or replaced outside this list)"
        else:
            nxt = last[t.date]
            r["status"] = f"Replaced by the upload of {nxt['when']:%d %b %H:%M}" if nxt["when"] else "Replaced"
        sig = tuple(sorted((s.site.lower(), round(s.today, 2)) for s in t.sites if s.today))
        if sig:
            sigs.setdefault(sig, []).append(t.date)
        r["sig"] = sig

    for r in rows:
        t, warn = r["t"], []
        if not t:
            r["status"], r["warn"] = "Not read", r["error"]
            continue
        if r["when"]:
            gap = (r["when"].date() - t.date).days
            if gap < 0 or gap > 7:
                warn.append(f"sheet says {dlabel(t.date)} but was uploaded on {r['when']:%d %b} - check the date")
        fm = re.search(r"(\d{1,2})[-.](\d{1,2})[-.](\d{4})", r["name"])
        if fm:
            try:
                fd = date(int(fm.group(3)), int(fm.group(2)), int(fm.group(1)))
                # the old daily tracker is named by its sheet date (the day after); the master sheet by its own day
                if fd not in ({t.date, t.sheet_date} if t.kind == "tracker" else {t.date}):
                    warn.insert(0, f"file name says {dlabel(fd)} but the sheet says {dlabel(t.date)}")
            except ValueError:
                pass
        same = sorted({d for d in sigs.get(r.get("sig"), []) if d != t.date})
        if same:
            warn.append("same 'disposed' figures as " + ", ".join(dlabel(d) for d in same))
        r["warn"] = "; ".join(warn)
    return rows


# ---------------------------------------------------------------------------
# A small .xlsx writer (standard library only)
# ---------------------------------------------------------------------------

def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, m = divmod(i - 1, 26)
        s = chr(65 + m) + s
    return s


def _sheet_xml(rows: list[list], widths: list[int]) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
           'state="frozen"/></sheetView></sheetViews><cols>']
    out += [f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths)]
    out.append("</cols><sheetData>")
    for ri, row in enumerate(rows, 1):
        out.append(f'<row r="{ri}">')
        for ci, v in enumerate(row):
            ref, st = f"{_col(ci)}{ri}", ' s="1"' if ri == 1 else (' s="2"' if isinstance(v, float) else "")
            if v is None or v == "":
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(f'<c r="{ref}"{st}><v>{v}</v></c>')
            else:
                out.append(f'<c r="{ref}"{st} t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>')
        out.append("</row>")
    out.append(f'</sheetData><autoFilter ref="A1:{_col(max(len(rows[0]) - 1, 0))}{max(len(rows), 1)}"/></worksheet>')
    return "".join(out)


def write_xlsx(path: str, sheets: list[tuple[str, list[list], list[int]]]) -> None:
    names, used = [], set()
    for title, _, _ in sheets:
        t = re.sub(r"[\[\]:*?/\\]", "-", title)[:31]
        base, k = t, 2
        while t.lower() in used:
            t = f"{base[:26]} ({k})"
            k += 1
        used.add(t.lower())
        names.append(t)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(1, len(sheets) + 1)) + "</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, len(sheets) + 1))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                   '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
                   '<fill><patternFill patternType="solid"><fgColor rgb="FFE4F2E9"/></patternFill></fill></fills>'
                   '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
                   '<cellXfs count="3"><xf/><xf fontId="1" fillId="2" applyFont="1" applyFill="1"/>'
                   '<xf numFmtId="4" applyNumberFormat="1"/></cellXfs>'
                   '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
        for i, (_, rows, widths) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(rows, widths))


# ---------------------------------------------------------------------------

def build(rows: list[dict]) -> list[tuple[str, list[list], list[int]]]:
    up = [["Uploaded at (IST)", "File name", "Day in the sheet", "Sites", "Disposed that day (MT)", "Has cumulative",
           "Status", "Check"]]
    for r in rows:
        t = r["t"]
        up.append([f"{r['when']:%d %b %Y %H:%M}" if r["when"] else "", r["name"], dlabel(t.date) if t else "",
                   len(t.sites) if t else "", round(sum(s.today for s in t.sites), 2) if t else "",
                   ("Yes" if t.has_cum else "No") if t else "", r["status"], r["warn"]])
    sheets = [("Uploads", up, [18, 40, 15, 7, 20, 14, 42, 70])]

    used = sorted((r for r in rows if r.get("status") == "In use"), key=lambda r: r["t"].date)
    days = [r["t"].date for r in used]
    keys, info = [], {}
    for r in used:
        for s in r["t"].sites:
            k = (s.phase, s.agency.lower(), (s.operator or "").lower(), s.site.lower())
            if k not in info:
                keys.append(k)
                info[k] = [PHASE.get(s.phase, s.phase), s.agency, s.operator or s.agency, s.site, s.awarded]
    order = list(PHASE)
    keys.sort(key=lambda k: (order.index(k[0]) if k[0] in order else 9, k[1], k[3]))
    m = [["Phase", "Agency", "Operated by", "Site", "Measured MSW (MT)"] + [dlabel(d) for d in days] + ["Total (MT)"]]
    for k in keys:
        vals = []
        for r in used:
            v = sum(s.today for s in r["t"].sites
                    if (s.phase, s.agency.lower(), (s.operator or "").lower(), s.site.lower()) == k)
            vals.append(round(v, 2))
        m.append(info[k] + vals + [round(sum(vals), 2)])
    m.append(["Total", "", "", "", ""] + [round(sum(s.today for s in r["t"].sites), 2) for r in used]
             + [round(sum(sum(s.today for s in r["t"].sites) for r in used), 2)])
    sheets.append(("Daily matrix", m, [14, 26, 26, 28, 16] + [12] * len(days) + [14]))

    seen: dict[date, int] = {}
    for r in sorted((r for r in rows if r["t"]), key=lambda r: (r["t"].date, r["when"] or datetime.min)):
        t = r["t"]
        seen[t.date] = seen.get(t.date, 0) + 1
        title = f"{t.date.day} {t.date:%b}" + (f" ({seen[t.date]})" if seen[t.date] > 1 else "")
        head = ["Phase", "Agency", "Operated by", "Site", "Measured MSW (MT)", f"Disposed on {dlabel(t.date)} (MT)"]
        head += ["Cumulative in sheet (MT)"] if t.has_cum else []
        data = [head]
        for s in t.sites:
            row = [PHASE.get(s.phase, s.phase), s.agency, s.operator or s.agency, s.site, s.awarded, s.today]
            data.append(row + ([s.cum] if t.has_cum else []))
        sheets.append((title, data, [14, 26, 26, 28, 16, 20, 20]))
    return sheets


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 1
    rows = load(fetch(argv[1]))
    if not rows:
        print("No uploads found. Check the path: it should hold the uploads/ and trackers/ folders.")
        return 1
    out = argv[2] if len(argv) > 2 else f"RDF_uploads_{date.today():%d-%m-%Y}.xlsx"
    write_xlsx(out, build(rows))
    flagged = [r for r in rows if r["warn"]]
    print(f"{len(rows)} uploads, {sum(1 for r in rows if r.get('status') == 'In use')} in use, "
          f"{len(flagged)} to check. Wrote {out}")
    for r in flagged:
        print(f"  {r['name']}: {r['warn']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
