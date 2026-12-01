"""
Daily RDF Disposal Tracker: the A4 PDF report for all phases (format agreed with the user, 23-30 Nov 2026).

    1  Overall project overview   six tiles, phases at a glance, RDF disposal over time (log scale)
    2  Overview by phase          one table per phase: agency x operator against measured MSW
    3  RDF disposed per site      every site, by phase, then by operator
    4  Overview by operator       every operator across phases, a row per phase under it
    5  Disposals done on the day  every site that sent RDF on the report day
    6  Sites with no RDF yet      by agency, with each site's phase
    7  RDF yet to be disposed     by agency: every site below 8% of its measured MSW

Every page carries its own topic line under the masthead (section, then the phases / operators / agencies on
that page; "1 of 2" when two pages would otherwise read the same), so no two pages share a header.

Two percentages everywhere:
    RDF % of MSW       = RDF disposed x 100 / measured MSW
    % of RDF disposed  = RDF disposed x 100 / (8% of measured MSW), capped at 100% per site; a group adds the
                         capped site figures, so a site past 100% can't hide another site's shortfall.
The minimum-RDF setting (website only) is never printed; the chart's "needed" and "left" lines use 8%.
Font: TeX Gyre Pagella (a free Palatino; data/fonts, GUST font licence). Logos: static/rdf_report.
"""
from __future__ import annotations

import io
import math
import os
from dataclasses import dataclass
from datetime import date
from html import escape

from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import config
from data import rdf_master
from data.rdf_report import _deadline, day, fmt
from data.rdf_tracker import SiteDay, Tracker

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGO_AP = os.path.join(_ROOT, "static", "rdf_report", "ap-emblem.png")
LOGO_SAC = os.path.join(_ROOT, "static", "rdf_report", "sac-logo.png")
MIN_RDF = rdf_master.MIN_RDF
ORDER = ["p3", "p2", "p1x", "p1", "old"]


def _fonts() -> tuple[str, str]:
    try:
        if "Pagella" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("Pagella", os.path.join(_ROOT, "data", "fonts", "pagella-400.ttf")))
            pdfmetrics.registerFont(TTFont("Pagella-Bold", os.path.join(_ROOT, "data", "fonts", "pagella-700.ttf")))
        return "Pagella", "Pagella-Bold"
    except Exception:                       # font files missing: still produce the report
        return "Times-Roman", "Times-Bold"


F, FB = _fonts()
HEX = lambda h: colors.HexColor(h)   # noqa: E731
G9, G8, G7, G6 = HEX("#0B3D22"), HEX("#0E5230"), HEX("#0F7A3E"), HEX("#0FA14E")
I9, I7, I5, I3, I2, I1 = (HEX(c) for c in ("#121A14", "#33413A", "#5C6B62", "#9AA79F", "#CBD4CE", "#E8EDEA"))
RED = HEX("#C2402F")
ZEBRA = HEX("#F5F9F6")
BAND = HEX("#E4F2E9")
# Six tiles, one green family: (tint, accent bar)
TILES = [("#EEF7F1", "#0B3D22"), ("#E7F4EC", "#0F7A3E"), ("#DFF1E6", "#0FA14E"),
         ("#EAF3EE", "#2F6B4A"), ("#E2F3E8", "#17B45C"), ("#F0F7F2", "#57C97F")]


def _st(name, size, color=I9, bold=False, align=0, lead=1.25, **kw):
    return ParagraphStyle(name, fontName=FB if bold else F, fontSize=size, leading=size * lead, textColor=color,
                          alignment=align, **kw)


S = {"secno": _st("secno", 8, G7, True, lead=1.2), "sec": _st("sec", 16, G9, lead=1.15),
     "lede": _st("lede", 9, I5, lead=1.35), "grp": _st("grp", 10.5, G8, True),
     "th": _st("th", 7.6, I5, lead=1.15), "thr": _st("thr", 7.6, I5, align=2, lead=1.15),
     "td": _st("td", 8.4, I9), "tdr": _st("tdr", 8.4, I9, align=2), "tdb": _st("tdb", 8.4, I9, True),
     "tdbr": _st("tdbr", 8.4, I9, True, align=2), "tdg": _st("tdg", 8.4, G7, True, align=2),
     "sub": _st("sub", 8.4, I7, leftIndent=9), "mut": _st("mut", 8.4, I5),
     "kl": _st("kl", 8, I5, lead=1.2), "kv": _st("kv", 16.5, I9, lead=1.1), "kvg": _st("kvg", 16.5, G7, lead=1.1),
     "small": _st("small", 7.4, I5, lead=1.3), "total": _st("total", 9, I9, True)}


def P(text, style):
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), S[style])


def ordinal(d: date) -> str:
    n = d.day
    suf = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf} {d:%b %Y}"


def filename(d: date | None = None) -> str:
    """Daily_RDF_tracker_DD-MM-YYYY.pdf, dated the day it is downloaded (IST)."""
    return f"Daily_RDF_tracker_{(d or config.today_ist()).strftime('%d-%m-%Y')}.pdf"


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------

@dataclass
class Row:
    phase: str
    agency: str
    operator: str      # who runs the site; the agency itself when the sheet says so (or says nothing)
    site: str
    key: str
    aw: float          # measured MSW (MT): the sheet's "Awarded (MT)"
    today: float
    cum: float

    @property
    def op_label(self) -> str:
        return self.operator or self.agency


def rows_of(sites: list[SiteDay]) -> list[Row]:
    return [Row(s.phase, s.agency, s.operator or s.agency, s.site, (s.key or s.site).lower(), s.awarded, s.today, s.cum)
            for s in sites if s.phase in ORDER]


def tot(rs):
    return sum(r.aw for r in rs), sum(r.today for r in rs), sum(r.cum for r in rs)


def pct(c, a) -> str:
    return f"{c * 100 / a:.1f}%" if a > 0 else "—"


def rdf_v(rs) -> float | None:
    exp = sum(r.aw * MIN_RDF for r in rs)
    return sum(min(r.cum, r.aw * MIN_RDF) for r in rs) * 100 / exp if exp > 0 else None


def rdf(rs) -> str:
    v = rdf_v(rs)
    return "—" if v is None else f"{v:.0f}%"


def sites_n(rs) -> int:
    return len({r.key for r in rs})


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------

def _table(data, widths, extra=(), zebra_from=1, zebra_to=None, skip=(), repeat=1):
    """Table with a header rule, light row rules and alternate-row shading (rows in `skip` keep their own)."""
    n = len(data) if zebra_to is None else zebra_to
    st = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.4),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4), ("LEFTPADDING", (0, 0), (-1, -1), 4.5),
          ("RIGHTPADDING", (0, 0), (-1, -1), 4.5), ("LINEBELOW", (0, 0), (-1, 0), 0.8, I3)]
    k = 0
    for i in range(zebra_from, n):
        if i in skip:
            k = 0
            continue
        if k % 2 == 1:
            st.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
        k += 1
    t = Table(data, colWidths=widths, repeatRows=repeat, hAlign="LEFT")
    t.setStyle(TableStyle(st + list(extra)))
    return t


def M(p, kind: str, text: str):
    """Tag a flowable (or a table cell) so the page it lands on names it in the topic line."""
    p._mark = (kind, text)
    return p


def _section(no: int, title: str, lede: str = "") -> list:
    out = [M(P(f"SECTION {no}", "secno"), "sec", title), Spacer(1, 1.5), P(title, "sec"), Spacer(1, 4)]
    return out + ([P(lede, "lede"), Spacer(1, 8)] if lede else [Spacer(1, 4)])


def _tiles(W, items) -> Table:
    cells, k = [[], []], 0
    for i, (label, value, green) in enumerate(items):
        cells[i // 3].append([P(label, "kl"), Spacer(1, 4), P(value, "kvg" if green else "kv")])
    gap = 6
    t = Table(cells, colWidths=[(W - 2 * gap) / 3] * 3, rowHeights=[20 * mm, 20 * mm], hAlign="LEFT")
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 11),
          ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
          ("LINEAFTER", (0, 0), (1, -1), gap, colors.white), ("LINEBELOW", (0, 0), (-1, 0), gap, colors.white)]
    for i in range(6):
        c, r = i % 3, i // 3
        tint, accent = TILES[i]
        st += [("BACKGROUND", (c, r), (c, r), HEX(tint)), ("LINEBEFORE", (c, r), (c, r), 3, HEX(accent))]
    t.setStyle(TableStyle(st))
    return t


def _chart(series: list[tuple], width: float) -> Drawing:
    """RDF disposed each day, RDF needed each day to clear by the target, RDF left: one log axis."""
    Wd, Hd, L, R, T, B = width, 200, 46, 14, 20, 24
    d = Drawing(Wd, Hd)
    vals = [v for _, a, l, n in series for v in (a, l, n) if v > 0] or [1]
    lo = math.floor(math.log10(min(vals)))
    hi = max(lo + 1, math.ceil(math.log10(max(vals) * 1.15)))

    def y(v):
        return B + (math.log10(max(v, 10 ** lo)) - lo) / (hi - lo) * (Hd - T - B)

    n = len(series)

    def x(i):
        return L + (Wd - L - R) * (i + 0.5) / n

    for e in range(lo, hi + 1):
        v = 10 ** e
        d.add(Line(L, y(v), Wd - R, y(v), strokeColor=I1, strokeWidth=0.5))
        lab = (f"{v / 1e7:g} crore" if v >= 1e7 else f"{v / 1e5:g} lakh" if v >= 1e5 else f"{v:,.0f}")
        d.add(String(L - 5, y(v) - 2.5, lab, fontName=F, fontSize=7, fillColor=I5, textAnchor="end"))
    step = max(1, math.ceil(n / 9))
    for i, s in enumerate(series):
        if (n - 1 - i) % step == 0:
            d.add(String(x(i), 7, day(s[0]), fontName=FB if i == n - 1 else F, fontSize=7, fillColor=I7, textAnchor="middle"))
    for k, colr, w, dash in ((2, I9, 1.6, None), (3, RED, 1.2, [3, 2]), (1, G6, 1.7, None)):
        pl = PolyLine([c for i, s in enumerate(series) for c in (x(i), y(s[k]))], strokeColor=colr, strokeWidth=w)
        if dash:
            pl.strokeDashArray = dash
        d.add(pl)
        for i, s in enumerate(series):
            d.add(Circle(x(i), y(s[k]), 1.5, fillColor=colr, strokeColor=None))
    last = series[-1]
    labels = sorted(((last[1], G7, f"{fmt(last[1])} MT disposed"), (last[3], RED, f"{fmt(last[3])} MT a day needed"),
                     (last[2], I9, f"{fmt(last[2])} MT left")), key=lambda t: t[0])
    prev = -99
    for v, colr, lab in labels:
        yy = max(y(v) + 4, prev + 10)
        prev = yy
        d.add(String(x(n - 1) - 4, yy, lab, fontName=FB, fontSize=7, fillColor=colr, textAnchor="end"))
    d.add(String(L - 5, Hd - 9, "MT (log scale)", fontName=F, fontSize=7, fillColor=I5, textAnchor="end"))
    return d


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def build_pdf(hist: list[Tracker], b=None) -> bytes:
    b = b or rdf_master.book(hist)
    last = hist[-1]
    R = rows_of(rdf_master.rows_for_day(b, last))
    rep = last.date
    target = _deadline()
    phase_label = rdf_master.PHASE_LABEL

    series = []
    for t in hist:
        rs = rdf_master.rows_for_day(b, t)
        left = sum(max(0.0, s.awarded * MIN_RDF - s.cum) for s in rs)
        series.append((t.date, sum(s.today for s in rs), left, left / max(1, (target - t.date).days)))

    buf = io.BytesIO()
    marks: list[tuple[int, tuple]] = []          # (page, mark) in the order flowables were drawn

    class Doc(SimpleDocTemplate):
        def afterFlowable(self, f):
            if getattr(f, "_mark", None):
                marks.append((self.page, f._mark))
            for row in getattr(f, "_cellvalues", ()) or ():
                for c in row:                    # a cell is a flowable or a tuple of them
                    for x in (c if isinstance(c, (list, tuple)) else (c,)):
                        if getattr(x, "_mark", None):
                            marks.append((self.page, x._mark))

    doc = Doc(buf, pagesize=A4, leftMargin=13 * mm, rightMargin=13 * mm, topMargin=39 * mm,
                            bottomMargin=16 * mm, title=f"Daily RDF Disposal Tracker · {ordinal(rep)}",
                            author="Swachha Andhra Corporation", subject="Daily RDF disposal, all phases")
    W = doc.width

    def page(canvas, _doc):
        PW, PH = A4
        canvas.saveState()
        for path, xx in ((LOGO_AP, 13 * mm), (LOGO_SAC, PW - 13 * mm - 17 * mm)):
            if os.path.exists(path):
                canvas.drawImage(path, xx, PH - 27 * mm, 17 * mm, 17 * mm, preserveAspectRatio=True, mask="auto")
        canvas.setFillColor(G7)
        canvas.setFont(FB, 8.2)
        canvas.drawCentredString(PW / 2, PH - 14.5 * mm, "S W A C H H A   A N D H R A   C O R P O R A T I O N")
        canvas.setFillColor(I9)
        canvas.setFont(F, 15.5)
        canvas.drawCentredString(PW / 2, PH - 20.8 * mm, "Daily RDF Disposal Tracker")
        canvas.setFillColor(I5)
        canvas.setFont(F, 9)
        canvas.drawCentredString(PW / 2, PH - 25.4 * mm, f"Report as of {ordinal(rep)}")
        canvas.setStrokeColor(I2)
        canvas.setLineWidth(0.6)
        canvas.line(13 * mm, PH - 29.5 * mm, PW - 13 * mm, PH - 29.5 * mm)
        canvas.line(13 * mm, 12.5 * mm, PW - 13 * mm, 12.5 * mm)
        canvas.setFont(F, 7.4)
        canvas.drawString(13 * mm, 8.5 * mm, f"Target: all RDF cleared by {target.day} {target:%b %Y}")
        canvas.drawCentredString(PW / 2, 8.5 * mm, "Swachha Andhra Corporation")
        canvas.drawRightString(PW - 13 * mm, 8.5 * mm, f"Page {_doc.page}")
        canvas.restoreState()

    story: list = []
    D = f"Disposed\n{day(rep)} (MT)"
    H_MSW, H_CUM, H_PCT, H_RDF = "Measured MSW\n(MT)", "Cumulative\nRDF (MT)", "RDF %\nof MSW", "% of RDF\ndisposed"

    # 1 ---------------------------------------------------------------------
    aw, td, cm = tot(R)
    story += _section(1, "Overall project overview")
    story.append(_tiles(W, [("Measured MSW\n(MT)", fmt(aw), False), (f"RDF disposed\non {day(rep)} (MT)", fmt(td), True),
                            ("RDF disposed\nto date (MT)", fmt(cm), True), ("RDF %\nof measured MSW", pct(cm, aw), False),
                            ("% of RDF\ndisposed", rdf(R), True), ("Sites\n(unique)", str(sites_n(R)), False)]))
    story.append(Spacer(1, 13))
    head = [P("Phase", "th")] + [P(h, "thr") for h in ("Sites", H_MSW, D, H_CUM, H_PCT, H_RDF)]
    data = [head]
    for p in ORDER:
        rs = [r for r in R if r.phase == p]
        if not rs:
            continue
        a, t_, c = tot(rs)
        data.append([P(phase_label[p], "td"), P(sites_n(rs), "tdr"), P(fmt(a), "tdr"), P(fmt(t_), "tdbr" if t_ > 0 else "tdr"),
                     P(fmt(c), "tdr"), P(pct(c, a), "tdr"), P(rdf(rs), "tdg")])
    data.append([P("All phases", "tdb"), P(sites_n(R), "tdbr"), P(fmt(aw), "tdbr"), P(fmt(td), "tdbr"), P(fmt(cm), "tdbr"),
                 P(pct(cm, aw), "tdbr"), P(rdf(R), "tdg")])
    story.append(KeepTogether([P("By phase at a glance", "grp"), Spacer(1, 4),
                               _table(data, [W * f for f in (.2, .08, .17, .14, .16, .12, .13)],
                                      [("LINEABOVE", (0, -1), (-1, -1), 1, I7)], zebra_to=len(data) - 1)]))
    story.append(Spacer(1, 13))
    story.append(KeepTogether([P("RDF disposal over time", "grp"), Spacer(1, 2),
                               P("Green: RDF disposed each day.  Red, dashed: RDF needed each day to clear all RDF by "
                                 f"{target.day} {target:%b %Y}.  Black: RDF still left.", "small"),
                               Spacer(1, 4), _chart(series, W)]))
    story.append(PageBreak())

    # 2 ---------------------------------------------------------------------
    story += _section(2, "Overview by phase",
                      "How each operator is doing against the MSW measured at its sites, one table per phase. "
                      "Sorted by % of RDF disposed.")
    for p in ORDER:
        rs = [r for r in R if r.phase == p]
        if not rs:
            continue
        grp: dict = {}
        for r in rs:
            grp.setdefault(r.op_label, []).append(r)
        data = [[P("Operated by", "th")] + [P(h, "thr") for h in ("Sites", H_MSW, D, H_CUM, H_PCT, H_RDF)]]
        for op, xs in sorted(grp.items(), key=lambda kv: (-(rdf_v(kv[1]) or 0), kv[0].lower())):
            a, t_, c = tot(xs)
            data.append([P(op, "td"), P(sites_n(xs), "tdr"), P(fmt(a), "tdr"),
                         P(fmt(t_), "tdbr" if t_ > 0 else "tdr"), P(fmt(c), "tdr"), P(pct(c, a), "tdr"), P(rdf(xs), "tdg")])
        a, t_, c = tot(rs)
        data.append([P(f"{phase_label[p]} total", "tdb"), P(sites_n(rs), "tdbr"), P(fmt(a), "tdbr"), P(fmt(t_), "tdbr"),
                     P(fmt(c), "tdbr"), P(pct(c, a), "tdbr"), P(rdf(rs), "tdg")])
        story.append(KeepTogether([M(P(phase_label[p], "grp"), "ph", phase_label[p]), Spacer(1, 3),
                                   _table(data, [W * f for f in (.3, .07, .15, .12, .14, .11, .11)],
                                          [("LINEABOVE", (0, -1), (-1, -1), 1, I7)], zebra_to=len(data) - 1),
                                   Spacer(1, 11)]))
    story.append(PageBreak())

    # 3 ---------------------------------------------------------------------
    story += _section(3, "RDF disposed per site", "Every site, grouped by phase and then by operator.")
    for p in ORDER:
        rs = sorted([r for r in R if r.phase == p], key=lambda r: (r.operator.lower(), r.site.lower()))
        if not rs:
            continue
        data = [[P("Site", "th")] + [P(h, "thr") for h in (H_MSW, D, H_CUM, H_PCT, H_RDF)]]
        bands, cur = [], None
        for r in rs:
            if r.operator != cur:
                cur = r.operator
                xs = [x for x in rs if x.operator == cur]
                a, t_, c = tot(xs)
                bands.append(len(data))
                data.append([M(P(f"Operated by {cur} · {len(xs)} site{'s' if len(xs) != 1 else ''}", "tdb"), "sub", cur), P(fmt(a), "tdbr"),
                             P(fmt(t_), "tdbr"), P(fmt(c), "tdbr"), P(pct(c, a), "tdbr"), P(rdf(xs), "tdg")])
            data.append([P(r.site, "sub"), P(fmt(r.aw), "tdr"),
                         P(fmt(r.today), "tdbr" if r.today > 0 else "tdr"), P(fmt(r.cum), "tdr"), P(pct(r.cum, r.aw), "tdr"),
                         P(rdf([r]), "tdg")])
        story += [M(P(phase_label[p], "grp"), "ph", phase_label[p]), Spacer(1, 3),
                  _table(data, [W * f for f in (.38, .16, .13, .13, .1, .1)],
                         [("BACKGROUND", (0, i), (-1, i), BAND) for i in bands], skip=set(bands)),
                  Spacer(1, 11)]
    story.append(PageBreak())

    # 4 ---------------------------------------------------------------------
    story += _section(4, "Overview by operator",
                      "Each operator across all phases, with a row per phase under it.")
    ops: dict = {}
    for r in R:
        ops.setdefault(r.op_label, []).append(r)
    data = [[P("Operated by", "th")] + [P(h, "thr") for h in ("Sites", H_MSW, D, H_CUM, H_PCT, H_RDF)]]
    heads = []
    for op, xs in sorted(ops.items(), key=lambda kv: (-tot(kv[1])[2], kv[0].lower())):
        a, t_, c = tot(xs)
        heads.append(len(data))
        data.append([M(P(op, "tdb"), "sub", op), P(sites_n(xs), "tdbr"), P(fmt(a), "tdbr"),
                     P(fmt(t_), "tdbr"), P(fmt(c), "tdbr"), P(pct(c, a), "tdbr"), P(rdf(xs), "tdg")])
        for p in ORDER:
            ys = [x for x in xs if x.phase == p]
            if ys:
                a, t_, c = tot(ys)
                data.append([P(phase_label[p], "sub"), P(sites_n(ys), "tdr"), P(fmt(a), "tdr"),
                             P(fmt(t_), "tdbr" if t_ > 0 else "tdr"), P(fmt(c), "tdr"), P(pct(c, a), "tdr"), P(rdf(ys), "tdg")])
    story.append(_table(data, [W * f for f in (.3, .07, .15, .12, .14, .11, .11)],
                        [("BACKGROUND", (0, i), (-1, i), BAND) for i in heads] +
                        [("LINEABOVE", (0, i), (-1, i), 0.6, I3) for i in heads[1:]], skip=set(heads)))
    story.append(Spacer(1, 16))

    # 5 ---------------------------------------------------------------------
    sent = sorted([r for r in R if r.today > 0], key=lambda r: (ORDER.index(r.phase), -r.today))
    story += _section(5, f"Disposals done on {ordinal(rep)}", "Every site that sent RDF on the report day, all phases.")
    if sent:
        data = [[P(h, "th") for h in ("Phase", "Site", "Operated by")] + [P(h, "thr") for h in (D, H_CUM, H_PCT, H_RDF)]]
        for r in sent:
            data.append([P(phase_label[r.phase], "mut"), P(r.site, "td"), P(r.op_label, "mut"),
                         P(fmt(r.today), "tdbr"), P(fmt(r.cum), "tdr"), P(pct(r.cum, r.aw), "tdr"), P(rdf([r]), "tdg")])
        data.append([P(f"Total · {len(sent)} site{'s' if len(sent) != 1 else ''}", "tdb"), "", "",
                     P(fmt(sum(r.today for r in sent)), "tdbr"), "", "", ""])
        story.append(_table(data, [W * f for f in (.12, .22, .24, .12, .13, .08, .09)],
                            [("LINEABOVE", (0, -1), (-1, -1), 1, I7), ("SPAN", (0, -1), (2, -1))], zebra_to=len(data) - 1))
    else:
        story.append(P("No site sent RDF on the report day.", "mut"))
    story.append(Spacer(1, 16))

    # 6 ---------------------------------------------------------------------
    zero = [r for r in R if r.cum <= 0 and r.aw > 0]
    story += _section(6, "Sites with no RDF disposed yet",
                      "Every site whose cumulative RDF disposal is 0, by agency, with its phase.")
    by_ag: dict = {}
    for r in zero:
        by_ag.setdefault(r.agency, []).append(r)
    widths = [W * f for f in (.5, .25, .25)]
    head = [P("Site", "th"), P("Phase", "th"), P(H_MSW, "thr")]
    for ag in sorted(by_ag, key=lambda k: (-len(by_ag[k]), k.lower())):
        xs = sorted(by_ag[ag], key=lambda r: (ORDER.index(r.phase), r.site.lower()))
        data = [head] + [[P(r.site, "td"), P(phase_label[r.phase], "mut"), P(fmt(r.aw), "tdr")] for r in xs]
        data.append([P(f"{len(xs)} site{'s' if len(xs) != 1 else ''}", "tdb"), "", P(fmt(sum(r.aw for r in xs)), "tdbr")])
        title = M(P(f"{ag} · {len(xs)} site{'s' if len(xs) != 1 else ''} with no RDF yet", "grp"), "sub", ag)
        last_rule = [("LINEABOVE", (0, -1), (-1, -1), 0.8, I7)]
        if len(xs) <= 30:
            story.append(KeepTogether([title, Spacer(1, 3), _table(data, widths, last_rule, zebra_to=len(data) - 1), Spacer(1, 10)]))
        else:
            title.keepWithNext = True          # one table; its header repeats only on a new page
            story += [title, Spacer(1, 3), _table(data, widths, last_rule, zebra_to=len(data) - 1), Spacer(1, 10)]
    if zero:
        story.append(P(f"All agencies: {len(zero)} sites, {fmt(sum(r.aw for r in zero))} MT of measured MSW with no RDF "
                       "disposed yet.", "total"))
    else:
        story.append(P("Every site has disposed some RDF.", "mut"))

    # 7 ---------------------------------------------------------------------
    # "Yet to be disposed": the site has not yet disposed its 8% RDF share of measured MSW (% of RDF disposed < 100%).
    left = [r for r in R if r.aw > 0 and r.cum < r.aw * MIN_RDF]
    story.append(PageBreak())
    story += _section(7, "Sites where RDF is yet to be disposed",
                      "Every site that has not yet disposed 8% of its measured MSW as RDF, by agency.")
    by_ag = {}
    for r in left:
        by_ag.setdefault(r.agency, []).append(r)
    widths = [W * f for f in (.4, .2, .2, .2)]
    head = [P("Site", "th"), P("Phase", "th"), P(H_MSW, "thr"), P("RDF disposed\n(MT)", "thr")]
    for ag in sorted(by_ag, key=lambda k: (-len(by_ag[k]), k.lower())):
        xs = sorted(by_ag[ag], key=lambda r: (ORDER.index(r.phase), r.site.lower()))
        data = [head] + [[P(r.site, "td"), P(phase_label[r.phase], "mut"), P(fmt(r.aw), "tdr"),
                          P(fmt(r.cum), "tdr")] for r in xs]
        data.append([P(f"{len(xs)} site{'s' if len(xs) != 1 else ''}", "tdb"), "",
                     P(fmt(sum(r.aw for r in xs)), "tdbr"), P(fmt(sum(r.cum for r in xs)), "tdbr")])
        title = M(P(ag, "grp"), "sub", ag)
        last_rule = [("LINEABOVE", (0, -1), (-1, -1), 0.8, I7)]
        if len(xs) <= 30:
            story.append(KeepTogether([title, Spacer(1, 3), _table(data, widths, last_rule, zebra_to=len(data) - 1), Spacer(1, 10)]))
        else:
            title.keepWithNext = True          # one table; its header repeats only on a new page
            story += [title, Spacer(1, 3), _table(data, widths, last_rule, zebra_to=len(data) - 1), Spacer(1, 10)]
    if left:
        story.append(P(f"All agencies: {len(left)} sites, {fmt(sum(r.aw for r in left))} MT of measured MSW, "
                       f"{fmt(sum(r.cum for r in left))} MT of RDF disposed so far.", "total"))
    else:
        story.append(P("Every site has disposed its RDF.", "mut"))

    doc.build(story, onFirstPage=page, onLaterPages=page, canvasmaker=_topic_canvas(marks))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Page topics
# ---------------------------------------------------------------------------

def _join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def topics(marks: list[tuple[int, tuple]], pages: int) -> list[str]:
    """One topic per page: its section(s), then the phases and operators/agencies it shows. Unique per page."""
    out, cur = [], {"sec": "", "ph": "", "sub": ""}
    by_page: dict[int, list] = {}
    for pg, m in marks:
        by_page.setdefault(pg, []).append(m)
    for pg in range(1, pages + 1):
        ms = by_page.get(pg, [])
        secs: list[dict] = []
        if cur["sec"] and not (ms and ms[0][0] == "sec"):       # page continues the previous page's section
            secs.append({"t": cur["sec"], "ph": [cur["ph"]] if cur["ph"] else [], "sub": [cur["sub"]] if cur["sub"] else []})
        for kind, text in ms:
            if kind == "sec":
                cur = {"sec": text, "ph": "", "sub": ""}
                secs.append({"t": text, "ph": [], "sub": []})
                continue
            if not secs:
                secs.append({"t": cur["sec"], "ph": [], "sub": []})
            if kind == "ph":
                cur["ph"], cur["sub"] = text, ""
                if text not in secs[-1]["ph"]:
                    secs[-1]["ph"].append(text)
                secs[-1]["sub"] = []
            else:
                cur["sub"] = text
                if secs[-1]["sub"][-1:] != [text]:
                    secs[-1]["sub"].append(text)
        if not secs:
            out.append("")
        elif len(secs) == 1:
            x = secs[0]
            parts = [x["t"]] + ([_join(x["ph"])] if x["ph"] else [])
            if x["sub"] and len(x["ph"]) <= 1:          # operators only when the page holds a single phase
                parts.append(x["sub"][0] if len(x["sub"]) == 1 else f"{x['sub'][0]} to {x['sub'][-1]}")
            out.append("  ·  ".join(parts))
        else:
            out.append("  ·  ".join(x["t"] for x in secs))
    seen: dict[str, int] = {}
    for t in out:
        seen[t] = seen.get(t, 0) + 1
    k: dict[str, int] = {}
    for i, t in enumerate(out):
        if seen[t] > 1:
            k[t] = k.get(t, 0) + 1
            out[i] = f"{t}  ({k[t]} of {seen[t]})"
    return out


def _topic_canvas(marks):
    """A canvas that holds pages back until the end, so each page's topic can be worked out from the whole report."""
    class C(Canvas):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            names = topics(marks, len(self._pages))
            PW, PH = A4
            for i, st in enumerate(self._pages):
                self.__dict__.update(st)
                t = names[i]
                if t:
                    x0, x1, top = 13 * mm, PW - 13 * mm, PH - 29.5 * mm
                    self.setFillColor(HEX("#EEF6F1"))
                    self.rect(x0, top - 6.4 * mm, x1 - x0, 6.4 * mm, stroke=0, fill=1)
                    self.setFillColor(G7)
                    self.rect(x0, top - 6.4 * mm, 0.9 * mm, 6.4 * mm, stroke=0, fill=1)
                    size = 9.2
                    while size > 6.5 and pdfmetrics.stringWidth(t, FB, size) > x1 - x0 - 8 * mm:
                        size -= 0.2
                    self.setFont(FB, size)
                    self.setFillColor(I9)
                    self.drawString(x0 + 3.4 * mm, top - 4.3 * mm, t)
                super().showPage()
            super().save()
    return C
