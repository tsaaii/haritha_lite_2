"""RDF disposal report (/rdf): PIN + captcha sign-in, upload, figures, gist, PDF.

Runs against temp folders (built-in history from data/rdf_history + an empty upload store), so it is offline.

    python -m unittest tests.test_rdf_report -v
"""
from __future__ import annotations

import csv
from datetime import date, timedelta
import glob
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("SECRET_KEY", "test-secret")
TMP = tempfile.mkdtemp(prefix="rdf-test-")
os.environ["RDF_TRACKER_DIR"] = TMP
from werkzeug.security import generate_password_hash  # noqa: E402
os.environ["SAC_PIN_HASH"] = generate_password_hash("2468")   # test PIN, overrides the built-in one
# No pin.yaml: the shared PIN book (pins.py) uses the built-in PIN (here the test one above).
NO_PIN_FILE = os.path.join(TMP, "no-pin.yaml")

import captcha  # noqa: E402
import pins  # noqa: E402
import config  # noqa: E402
from data import rdf_master, rdf_report, rdf_tracker  # noqa: E402
from main import app  # noqa: E402

HIST = os.path.join(TMP, "_history")
# Other test modules may have imported data.rdf_tracker first; point it at the temp folders either way.
rdf_tracker.TRACKER_DIR = os.path.join(TMP, "store")
rdf_tracker.HISTORY_DIR = HIST
SEED = sorted(glob.glob(os.path.join(ROOT, "data", "rdf_history", "*.csv")))
XRW = {"X-Requested-With": "rdf-report"}


def reset_store(drop_last: bool = True):
    """Built-in history = the shipped days (minus the last, which tests upload); no uploads yet."""
    shutil.rmtree(TMP, ignore_errors=True)
    os.makedirs(os.path.join(TMP, "store", "trackers"))
    os.makedirs(HIST)
    for p in SEED[:-1] if drop_last else SEED:
        shutil.copy(p, HIST)


def answer(client) -> str:
    with client.session_transaction() as s:
        return str(s[captcha._CAPTCHA_ANSWER_KEY])


def sign_in(client, pin="2468", base="http://localhost", next_url="/rdf/"):
    client.get("/rdf/", base_url=base)                    # renders the captcha
    with client.session_transaction(base_url=base) as s:
        a, n = str(s[captcha._CAPTCHA_ANSWER_KEY]), s[captcha._CAPTCHA_NONCE_KEY]
    return client.post("/rdf/login", base_url=base,
                       data={"pin": pin, "captcha_answer": a, "captcha_nonce": n, "next": next_url})


class Base(unittest.TestCase):
    def setUp(self):
        reset_store()
        captcha._failures.clear()
        os.environ["PIN_FILE"] = NO_PIN_FILE
        pins.invalidate()
        self.c = app.test_client()


class SignIn(Base):
    def test_page_shows_pin_and_captcha(self):
        r = self.c.get("/rdf/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'name="pin"', r.data)
        self.assertIn(b'name="captcha_answer"', r.data)

    def test_paths_redirect_to_rdf(self):
        for p in ("/rdf", "/RDF", "/RDF/", "/rdf_report", "/rdf_report/"):
            r = self.c.get(p)
            self.assertEqual(r.status_code, 301, p)
            self.assertTrue(r.location.endswith("/rdf/"), p)

    def test_right_pin_and_captcha(self):
        r = sign_in(self.c)
        self.assertEqual((r.status_code, r.location), (302, "/rdf/"))
        r = self.c.get("/rdf/")
        self.assertIn(b"Daily RDF Disposal Tracker", r.data)
        self.assertIn(b"12 Oct 2026", r.data)

    def test_wrong_captcha_never_checks_pin(self):
        self.c.get("/rdf/")
        with self.c.session_transaction() as s:
            n = s[captcha._CAPTCHA_NONCE_KEY]
        r = self.c.post("/rdf/login", data={"pin": "2468", "captcha_answer": "99999", "captcha_nonce": n})
        self.assertEqual(r.status_code, 400)
        self.assertIn(b"security check", r.data)
        self.assertEqual(self.c.get("/rdf/api/trackers").status_code, 401)

    def test_wrong_pin_then_lockout(self):
        r = sign_in(self.c, pin="1111")
        self.assertEqual(r.status_code, 401)
        self.assertIn(b"Incorrect PIN", r.data)
        for _ in range(captcha.MAX_FAILURES):
            r = sign_in(self.c, pin="1111")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(sign_in(self.c).status_code, 429)   # right PIN still blocked

    def test_builtin_pin_is_a_hash(self):
        self.assertTrue(pins.BUILTIN_PIN_HASH.startswith("scrypt:"))

    def test_apis_need_sign_in(self):
        self.assertEqual(self.c.get("/rdf/api/gist").status_code, 401)
        self.assertEqual(self.c.post("/rdf/api/upload", headers=XRW).status_code, 401)
        self.assertEqual(self.c.get("/rdf/report.pdf").status_code, 302)

    def test_rdf_subdomain_root(self):
        base = "https://rdf.advitiaum.com"
        self.assertIn(b'name="pin"', self.c.get("/", base_url=base).data)
        r = sign_in(self.c, base=base, next_url="/")
        self.assertEqual(r.location, "/")
        self.assertIn(b"Save as PDF", self.c.get("/", base_url=base).data)


class Upload(Base):
    def setUp(self):
        super().setUp()
        sign_in(self.c)

    def upload(self, path, name=None, headers=XRW):
        with open(path, "rb") as f:
            return self.c.post("/rdf/api/upload", headers=headers, content_type="multipart/form-data",
                               data={"files": (io.BytesIO(f.read()), name or os.path.basename(path))})

    def test_upload_updates_sheet_gist_and_pdf_link(self):
        j = self.upload(SEED[-1], "Daily_RDF_tracker-14-10-2026.csv").get_json()
        self.assertTrue(j["ok"])
        self.assertEqual(j["results"][0]["date"], "2026-10-13")
        self.assertIn("13 Oct 2026", j["sheet_html"])
        self.assertIn("/rdf/report.pdf", j["sheet_html"])                     # Report tab shows the PDF
        # named for the day it is downloaded (IST), not the sheet's date
        self.assertEqual(j["pdf_name"], f"Daily_RDF_tracker_{config.today_ist():%d-%m-%Y}.pdf")
        # Coastline's work before Phase 3 (Eluru, Machilipatnam) is Tharuni's (user rule, 19 Nov 2026).
        self.assertIn("2. Tharuni sent RDF from Eluru, Kadapa, Kakinada, Machilipatnam, Srikakulam and Vizianagaram sites.", j["gist"])

    def test_pdf_download(self):
        self.upload(SEED[-1])
        r = self.c.get("/rdf/report.pdf")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/pdf")
        self.assertTrue(r.data.startswith(b"%PDF-"))
        self.assertIn(f'attachment; filename="Daily_RDF_tracker_{config.today_ist():%d-%m-%Y}.pdf"', r.headers["Content-Disposition"])
        r = self.c.get("/rdf/report.pdf?phase=p3")
        r = self.c.get("/rdf/report.pdf?inline=1")                             # one report for all phases
        self.assertTrue(r.headers["Content-Disposition"].startswith("inline;"))

    def test_not_a_tracker(self):
        bad = os.path.join(TMP, "store", "bad.csv")
        with open(bad, "w") as f:
            f.write("a,b\n1,2\n")
        j = self.upload(bad).get_json()
        self.assertFalse(j["ok"])
        self.assertIn("Agency", j["results"][0]["error"])

    def test_upload_needs_page_header(self):
        self.assertEqual(self.upload(SEED[-1], headers={}).status_code, 400)

    def test_same_day_replaces(self):
        self.assertFalse(self.upload(SEED[-1]).get_json()["results"][0]["replaced"])
        j = self.upload(SEED[-1], "again.csv").get_json()
        self.assertTrue(j["results"][0]["replaced"])
        self.assertEqual(len(self.c.get("/rdf/api/trackers").get_json()["days"]), len(SEED))


class History(Base):
    """Hardcoded history is always on the graph; uploads add days and win on the same date."""

    def setUp(self):
        super().setUp()
        sign_in(self.c)

    def days(self):
        return {d["date"]: d for d in self.c.get("/rdf/api/trackers").get_json()["days"]}

    def test_builtin_history_shows_with_empty_store(self):
        d = self.days()
        self.assertEqual(len(d), len(SEED) - 1)
        self.assertTrue(all(x["builtin"] for x in d.values()))
        page = self.c.get("/rdf/").data
        self.assertIn(b"1 Oct to 12 Oct", page)          # chart range covers the whole history

    def test_upload_adds_a_point(self):
        with open(SEED[-1], "rb") as f:
            self.c.post("/rdf/api/upload", headers=XRW, content_type="multipart/form-data",
                        data={"files": (io.BytesIO(f.read()), "Daily_RDF_tracker-14-10-2026.csv")})
        d = self.days()
        self.assertEqual(len(d), len(SEED))
        self.assertFalse(d["2026-10-13"]["builtin"])
        self.assertIn(b"1 Oct to 13 Oct", self.c.get("/rdf/").data)
        self.assertEqual(len(rdf_report.build(rdf_tracker.history())["chart_marks"]) > 0, True)

    def test_upload_overrides_builtin_day_and_remove_restores_it(self):
        with open(SEED[5], "rb") as f:
            raw = f.read().replace(b"Tharuni associates", b"Tharuni Associates", 1)
        j = self.c.post("/rdf/api/upload", headers=XRW, content_type="multipart/form-data",
                        data={"files": (io.BytesIO(raw), "fix.csv")}).get_json()
        day = j["results"][0]["date"]
        self.assertTrue(j["results"][0]["replaced"])
        self.assertTrue(self.days()[day]["overrides_builtin"])
        r = self.c.post("/rdf/api/delete", headers=XRW, json={"date": day}).get_json()
        self.assertTrue(r["ok"])
        self.assertTrue(self.days()[day]["builtin"])     # built-in sheet is back

    def test_builtin_day_cannot_be_removed(self):
        day = next(iter(self.days()))
        r = self.c.post("/rdf/api/delete", headers=XRW, json={"date": day})
        self.assertEqual(r.status_code, 400)
        self.assertIn(day, self.days())


class Gist(unittest.TestCase):
    def tracker(self, rows):
        return rdf_tracker.Tracker(date=__import__("datetime").date(2026, 11, 3), sheet_date=None,
                                   sites=tuple(rdf_tracker.SiteDay(a, s, t, 0, 0) for a, s, t in rows))

    def test_format_like_whatsapp_example(self):
        t = self.tracker([
            ("Zigma Global", "Ananthapur", 50), ("Tharuni associates", "Proddatur - Site2 (Small)", 10),
            ("Saurashtra Enviro", "Yemmiganur", 5), ("Tharuni associates", "Kadapa 3.1", 20),
            ("Saurashtra Enviro", "Kurnool 3.0 (Package 4)", 9), ("Tharuni associates", "Jaggaiahpeta", 3),
            ("Saurashtra Enviro", "Kurnool 2.0 (Additional Qty)", 4), ("Coastline Projects", "Eluru #15", 0),
        ])
        self.assertEqual(rdf_report.gist(t), "\n".join([
            "1. Saurashtra sent RDF from Kurnool and Yemmiganur sites.",
            "2. Tharuni sent RDF from Jaggaiahpeta, Kadapa and Proddatur sites.",
            "3. Zigma sent RDF from Ananthapur site.",
        ]))

    def test_nobody_sent(self):
        self.assertEqual(rdf_report.gist(self.tracker([("Zigma Global", "Puttur", 0)])), "No agency sent RDF on 3 Nov.")

    def test_short_names(self):
        self.assertEqual(rdf_report.site_short("Nellore(Donthali)-Phase-2"), "Nellore")
        self.assertEqual(rdf_report.site_short("Nandyal 15 % (Allagadda, Nandikotkur)"), "Nandyal")
        self.assertEqual(rdf_report.site_short("Tirupati #26"), "Tirupati")
        self.assertEqual(rdf_report.agency_short("Raghu Ram Hume Pipes"), "Raghu Ram")
        self.assertEqual(rdf_report.agency_short("New Agency Pvt Ltd"), "New Agency")


class Parse(unittest.TestCase):
    def test_seed_figures_match_design_session(self):
        reset_store(drop_last=False)
        h = {t.date.isoformat(): t for t in rdf_tracker.history()}
        t = h["2026-10-11"]
        self.assertAlmostEqual(sum(s.today for s in t.sites), 832.55, places=2)
        self.assertAlmostEqual(sum(s.cum for s in t.sites), 148179.41, places=2)
        self.assertAlmostEqual(sum(s.bal for s in t.sites), 234415.32, places=2)
        self.assertEqual(t.sheet_date.isoformat(), "2026-10-12")
        self.assertEqual(len(h), 12)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class Dashboard(Base):
    """Tabs: site lists, agency progress, projected finish, date range."""

    def setUp(self):
        super().setUp()
        reset_store(drop_last=False)
        from data import rdf_dashboard
        self.D = rdf_dashboard
        self.hist = rdf_tracker.history()
        self.d = rdf_dashboard.build(self.hist)

    def test_site_lists_follow_agreed_rules(self):
        c = self.d["counts"]
        self.assertEqual(c["sites"], 63)
        self.assertEqual((c["active"], c["stalled"], c["quick"], c["cleared"]), (14, 31, 15, 12))
        for s in self.d["sites"]:
            f = s["filters"].split()
            if "quick" in f:
                self.assertLessEqual(s["bal_v"], 1000)
                self.assertGreater(s["bal_v"], 0)
            if "cleared" in f:
                self.assertLessEqual(s["bal_v"], 0)
        self.assertEqual([x["site"] for x in self.d["top"]["quick"]][:2], ["Atmakur", "Salur"])

    def test_stalled_means_nothing_for_7_days(self):
        from datetime import date
        series = self.D._series(self.hist)
        rep = self.hist[-1].date
        for s in self.d["sites"]:
            if "stalled" in s["filters"].split():
                ss = next(v for v in series.values() if v.site == s["site"] and agency_short_ok(v.agency, s["agency"]))
                last = ss.last_dispatch()
                self.assertTrue(last is None or (rep - last).days >= 7, s["site"])
        self.assertIsInstance(rep, date)

    def test_agency_progress_and_finish(self):
        ag = {a["short"]: a for a in self.d["agencies"]}
        self.assertEqual(ag["Tharuni"]["pct"], "48%")
        self.assertTrue(ag["Tharuni"]["behind"])
        self.assertEqual(ag["Card Box"]["finish"], "31 Oct 2026")
        self.assertFalse(ag["Card Box"]["late"])
        self.assertEqual(ag["Iway"]["finish"], "no recent dispatch")
        self.assertIn("<svg", self.d["stack_chart"])
        self.assertIn("<svg", self.d["finish_chart"])
        self.assertIn("<svg", self.d["heatmap"])

    def test_date_range_uses_cumulative_difference(self):
        from datetime import date
        g = self.D.date_range(self.hist, date(2026, 10, 7), date(2026, 10, 13))
        self.assertTrue(g["ok"])
        self.assertEqual(g["total"], "7,993.51")              # cum 13 Oct − cum 6 Oct
        self.assertEqual(g["baseline"], "6 Oct 2026")
        tharuni = next(r for r in g["rows"] if r["short"] == "Tharuni")
        self.assertEqual(tharuni["disposed"], "3,868.18")
        g = self.D.date_range(self.hist, date(2026, 10, 1), date(2026, 10, 13))
        self.assertEqual(g["total"], "13,709.96")             # from the first day, its own disposal included
        self.assertFalse(self.D.date_range(self.hist, date(2027, 1, 1), date(2027, 1, 5))["ok"])

    def test_page_and_range_api(self):
        sign_in(self.c)
        page = self.c.get("/rdf/").data
        for label in (b'data-tab="overview"', b'data-tab="agencies"', b'data-tab="sites"', b'data-tab="range"',
                      b'data-tab="report"', b"Quick wins", b"Long haul", b"Stalled", b"Projected finish per agency",
                      b"Site activity", b"Daily disposal by agency", b"WhatsApp summary"):
            self.assertIn(label, page)
        j = self.c.get("/rdf/api/range?from=2026-10-07&to=2026-10-13").get_json()
        self.assertTrue(j["ok"])
        self.assertIn("7,993.51", j["html"])
        self.assertEqual(self.c.get("/rdf/api/range?from=x&to=y").status_code, 400)

    def test_upload_returns_dashboard(self):
        reset_store()
        sign_in(self.c)
        with open(SEED[-1], "rb") as f:
            j = self.c.post("/rdf/api/upload", headers=XRW, content_type="multipart/form-data",
                            data={"files": (io.BytesIO(f.read()), "Daily_RDF_tracker-14-10-2026.csv")}).get_json()
        self.assertIn('data-panel="sites"', j["dash_html"])
        self.assertEqual(j["range"]["max"], "2026-10-13")


def agency_short_ok(full: str, short: str) -> bool:
    return rdf_report.agency_short(full) == short


class LogChartTests(unittest.TestCase):
    """'Disposed so far': MT a day on a log left axis, MT left on a linear right axis."""

    def test_axes(self):
        from datetime import date
        P = rdf_report.Point
        pts = [P(date(2026, 10, 1), 800, 0, 238000), P(date(2026, 10, 2), 0, 0, 237200),
               P(date(2026, 10, 3), 1500, 0, 246000)]
        marks = rdf_report.chart_marks(pts, date(2026, 10, 15))   # ~20k/day needed, as in early Nov
        texts = [m for m in marks if m[0] == "text"]
        left = [m[3] for m in texts if m[5] == "end" and m[1] < 54]
        right = [m[3] for m in texts if m[5] == "start" and m[1] > 580 and m[3] != "MT left"]
        self.assertEqual(left, ["100", "1k", "10k", "100k"])
        self.assertEqual(right, ["0", "100k", "200k", "300k"])
        H, T, B = rdf_report.CHART_H, 22, 34
        green = [yy for _, yy in [m for m in marks if m[0] == "path"][1][1]]
        self.assertAlmostEqual(green[1], H - B)                        # a 0 day sits on the bottom line
        y1k, y10k = (T + (1 - e / 3) * (H - T - B) for e in (1, 2))
        self.assertTrue(y10k < green[2] < y1k)                         # 1,500 between the 1k and 10k lines
        black = [yy for _, yy in [m for m in marks if m[0] == "path"][2][1]]
        self.assertAlmostEqual(black[2], T + (1 - 246000 / 300000) * (H - T - B))   # linear right axis


NOV = os.path.join(ROOT, "tests", "fixtures", "Daily_RDF_tracker-18-11-2026.csv")


def cols(header):
    """Column index by meaning in a downloaded master CSV."""
    h = [c.lower() for c in header]
    f = lambda *k: next(i for i, c in enumerate(h) if any(c.startswith(x) for x in k))
    return {"phase": f("phase"), "agency": f("agency"), "site": next(i for i, c in enumerate(h) if c == "site"),
            "today": f("disposed on"), "cum": f("cumulative disposed")}


class Master(unittest.TestCase):
    """The true copy: 17 Nov tracker + phase sheet, as approved by the user (RDF_master.csv, 19 Nov)."""

    @classmethod
    def setUpClass(cls):
        reset_store()
        with open(NOV, "rb") as f:
            cls.t = rdf_tracker.parse(f.read(), os.path.basename(NOV))
        cls.hist = []
        for p in SEED:
            with open(p, "rb") as f:
                cls.hist.append(rdf_tracker.parse(f.read(), os.path.basename(p)))
        cls.hist.append(cls.t)
        cls.b = rdf_master.book(cls.hist, items=[])
        cls.rows = rdf_master.rows_for_day(cls.b, cls.t)

    def by(self, **kw):
        return [s for s in self.rows if all(getattr(s, k) == v for k, v in kw.items())]

    def test_counts_and_totals_per_phase(self):
        want = {  # phase: (rows, tracked, unique sites, cumulative, balance)
            "p3": (55, 46, 51, 144658.80, 150715.16), "p2": (24, 5, 24, 106207.54, 52730.43),
            "p1x": (48, 3, 48, 19945.02, 2184.71), "p1": (95, 9, 94, 329658.29, 22493.89),
            "old": (71, 1, 70, 480137.30, 807.10)}
        for ph, (n, tr, uq, cum, bal) in want.items():
            rs = self.by(phase=ph)
            self.assertEqual(len(rs), n, ph)
            self.assertEqual(sum(s.tracked for s in rs), tr, ph)
            self.assertEqual(rdf_report.unique_sites(rs), uq, ph)
            self.assertAlmostEqual(sum(s.cum for s in rs), cum, places=1, msg=ph)
            self.assertAlmostEqual(sum(s.bal for s in rs if s.tracked), bal, places=1, msg=ph)
        self.assertEqual(len(self.rows), 293)
        self.assertEqual(rdf_report.unique_sites(self.rows), 132)
        self.assertFalse(self.by(phase="un"))

    def test_user_decisions(self):
        self.assertFalse([s for s in self.rows if "nandyal 15" in s.src.lower()])           # excluded
        machi = [s for s in self.rows if s.tracked and s.site == "Machilipatnam" and s.phase in ("p1", "p1x")]
        self.assertEqual(sorted(round(s.awarded) for s in machi), [27216, 41861])            # split by award
        self.assertTrue(all(s.agency == "Tharuni Associates" for s in machi))
        self.assertFalse([s for s in self.rows if s.agency == "Coastline Projects" and s.phase != "p3"])
        self.assertTrue(self.by(phase="p3", agency="Coastline Projects"))
        self.assertEqual(self.by(site="Pedana", phase="p3")[0].agency, "Avinash Agencies")
        self.assertEqual({s.phase for s in self.rows if s.src in ("Salur", "Kadapa") and s.tracked}, {"p3"})
        self.assertEqual(self.by(site="Yemmiganur 15%")[0].key, "Yemmiganur")
        self.assertEqual(len(self.by(site="Nellore Donthali", phase="p3")), 3)           # one site, 3 agencies
        self.assertEqual({s.site for s in self.rows if s.site.startswith("Gudur")}, {"Gudur(N)", "Gudur(K)"})
        amal = [s for s in self.rows if s.site == "Amalapuram" and s.tracked]
        self.assertEqual([s.phase for s in amal], ["old"])
        old = self.by(phase="old", tracked=False)[0]
        self.assertEqual((old.today, old.bal), (0.0, 0.0))

    def test_history_days_match_the_same_way(self):
        # Every built-in October sheet places all its rows (none needs a phase).
        for t in self.hist[:-1]:
            self.assertFalse([s for s in rdf_master.rows_for_day(self.b, t) if s.phase == "un"], t.date)

    def test_views_keep_phases_apart(self):
        p3 = rdf_master.view(self.hist, "p3", self.b)
        self.assertEqual({s.phase for t in p3 for s in t.sites}, {"p3"})
        allv = rdf_master.view(self.hist, "all", self.b)
        self.assertTrue(all(" · " in s.site for s in allv[-1].sites))       # All view names say the phase
        r = rdf_report.build(rdf_master.view(self.hist, "old", self.b), "Old", [])
        self.assertEqual(r["k"]["sites"], 70)
        self.assertEqual(r["phase_label"], "Old")

    def test_master_csv(self):
        rows = list(csv.reader(io.StringIO(rdf_master.master_csv(self.hist, self.b).decode())))
        self.assertEqual(rows[0][:4], ["Phase", "Agency", "Operated by", "Site"])
        self.assertEqual(len(rows) - 1, 293)
        self.assertEqual(rows[1][0], "Phase 3")                               # phases newest first
        self.assertEqual(rows[-1][0], "Old")


class PhasesAndEdits(Base):
    def setUp(self):
        super().setUp()
        sign_in(self.c)
        with open(NOV, "rb") as f:
            self.c.post("/rdf/api/upload", headers=XRW, data={"files": (io.BytesIO(f.read()), os.path.basename(NOV))},
                        content_type="multipart/form-data")

    def sid(self, site, phase):
        hist = rdf_tracker.history()
        return next(s for s in rdf_master.rows_for_day(rdf_master.book(hist), hist[-1])
                    if s.site == site and s.phase == phase)

    def test_phase_switcher_and_views(self):
        page = self.c.get("/rdf/").data.decode()
        for label in ("All phases", "Phase 3", "Phase 2", "Phase 1 – 15%", "Phase 1", "Old"):
            self.assertIn(label, page)
        self.assertIn("<title>RDF disposal dashboard · All phases", page)
        p3 = self.c.get("/rdf/?phase=p3").data.decode()
        self.assertIn("<title>RDF disposal dashboard · Phase 3", p3)
        self.assertIn('aria-current="page">Phase 3', p3)
        old = self.c.get("/rdf/?phase=old").data.decode()
        # Only the sites in the daily upload are listed; the rest is one "Other sites" total.
        self.assertNotIn("Not tracked", old)
        self.assertNotIn("not tracked", old.lower())
        self.assertIn("Other sites", old)
        self.assertIn("4,80,137.30", old)                      # Old's to-date total still includes them
        self.assertIn("Amalapuram", old)
        self.assertNotIn(">Tanuku<", old)                       # a phase-sheet-only Old site: not listed
        r = self.c.get("/rdf/api/range?from=2026-10-01&to=2026-11-17&phase=p2")
        self.assertTrue(r.get_json()["ok"])

    def test_edit_undo_and_later_upload_wins(self):
        s = self.sid("Kurnool Joharapuram", "p3")
        r = self.c.post("/rdf/api/edit", headers=XRW, json={"sid": s.sid, "changes": {"cum": "5000"}, "phase": "p3"})
        self.assertTrue(r.get_json()["ok"], r.get_json())
        self.assertEqual(self.sid("Kurnool Joharapuram", "p3").cum, 5000.0)
        edits = self.c.get("/rdf/api/edits").get_json()["edits"]
        self.assertEqual(edits[0]["field"], "To date")
        r = self.c.post("/rdf/api/undo", headers=XRW, json={"id": edits[0]["id"]})
        self.assertTrue(r.get_json()["ok"])
        self.assertEqual(self.sid("Kurnool Joharapuram", "p3").cum, s.cum)
        # edit again, then upload the same day's sheet: the sheet wins
        self.c.post("/rdf/api/edit", headers=XRW, json={"sid": s.sid, "changes": {"cum": "5000"}})
        import time
        time.sleep(1.1)
        with open(NOV, "rb") as f:
            self.c.post("/rdf/api/upload", headers=XRW, data={"files": (io.BytesIO(f.read()), "again.csv")},
                        content_type="multipart/form-data")
        self.assertEqual(self.sid("Kurnool Joharapuram", "p3").cum, s.cum)

    def test_identity_edit_moves_phase_on_every_day(self):
        s = self.sid("Salur", "p3")
        r = self.c.post("/rdf/api/edit", headers=XRW, json={"sid": s.sid, "changes": {"phase": "p2", "site": "Salur Old dump"}})
        self.assertTrue(r.get_json()["ok"])
        hist = rdf_tracker.history()
        v = rdf_master.view(hist, "p2")
        self.assertTrue(all(any(x.sid == s.sid and x.site.startswith("Salur Old dump") for x in t.sites)
                            for t in v if any(y.sid == s.sid for y in t.sites)))

    def test_untracked_rows_only_edit_to_date(self):
        s = next(x for x in rdf_master.rows_for_day(rdf_master.book(rdf_tracker.history()), rdf_tracker.history()[-1])
                 if not x.tracked)
        r = self.c.post("/rdf/api/edit", headers=XRW, json={"sid": s.sid, "changes": {"today": "10"}})
        self.assertEqual(r.status_code, 400)
        r = self.c.post("/rdf/api/edit", headers=XRW, json={"sid": s.sid, "changes": {"cum": "123.45"}})
        self.assertTrue(r.get_json()["ok"])

    def test_master_download_and_bad_phase_sheet(self):
        r = self.c.get("/rdf/api/master.csv")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data.decode().strip().splitlines()), 294)
        r = self.c.post("/rdf/api/phase-sheet", headers=XRW, data={"file": (io.BytesIO(b"a,b\n1,2\n"), "x.csv")},
                        content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.c.post("/rdf/api/edit", json={}).status_code, 400)       # no X-Requested-With


class MasterFormatUpload(Base):
    """From 19 Nov 2026 the daily upload is the master sheet (same columns as Download master CSV)."""

    def setUp(self):
        super().setUp()
        sign_in(self.c)
        with open(NOV, "rb") as f:
            self.post(f.read(), os.path.basename(NOV))

    def post(self, raw, name):
        return self.c.post("/rdf/api/upload", headers=XRW, data={"files": (io.BytesIO(raw), name)},
                           content_type="multipart/form-data").get_json()

    def master(self, day="18 Nov"):
        txt = self.c.get("/rdf/api/master.csv").data.decode()
        return txt.replace("Disposed on 17 Nov 2026", "Disposed on " + day)

    def test_master_day_continues_every_site(self):
        txt = self.master()
        rows = list(csv.reader(io.StringIO(txt)))
        c = cols(rows[0])
        i = next(n for n, r in enumerate(rows) if r[c["site"]] == "Kurnool Joharapuram")
        rows[i][c["today"]], rows[i][c["cum"]] = "100.00", f"{float(rows[i][c['cum']]) + 100:.2f}"   # sent 100 MT
        buf = io.StringIO()
        csv.writer(buf).writerows(rows)
        j = self.post(buf.getvalue().encode(), "RDF_master_18-11-2026.csv")
        self.assertTrue(j["ok"], j)
        self.assertEqual((j["results"][0]["date"], j["results"][0]["kind"]), ("2026-11-18", "master sheet"))
        hist = rdf_tracker.history()
        b = rdf_master.book(hist)
        d17 = {s.sid: s for s in rdf_master.rows_for_day(b, hist[-2])}
        d18 = {s.sid: s for s in rdf_master.rows_for_day(b, hist[-1])}
        self.assertEqual(set(d17), set(d18))                                     # same 293 sites, same ids
        joh = next(s for s in d18.values() if s.site == "Kurnool Joharapuram")
        self.assertEqual(joh.today, 100.0)
        self.assertAlmostEqual(joh.cum - d17[joh.sid].cum, 100.0, places=2)
        self.assertIn("Kurnool Joharapuram", j["gist"])
        page = self.c.get("/rdf/?phase=p3").data.decode()
        self.assertIn("18 Nov 2026", page)

    def test_errors_are_clear(self):
        j = self.post(b"Phase,Agency,Site,Awarded (MT),Disposed on 18 Nov (MT),Cumulative disposed (MT),Balance (MT)\n"
                      b"Phase 9,X,Y,1,0,0,0\n", "x.csv")
        self.assertFalse(j["ok"])
        self.assertIn("Unknown phase", j["results"][0]["error"])
        j = self.post(b"Phase,Agency,Site,Awarded (MT),Disposed (MT),Cumulative disposed (MT),Balance (MT)\n"
                      b"Phase 3,X,Y,1,0,0,0\n", "x.csv")
        self.assertFalse(j["ok"])
        self.assertIn("missing", j["results"][0]["error"])

    def test_old_tracker_still_accepted_and_year_is_inferred(self):
        t = rdf_tracker.parse(self.master("30 Dec").encode(), "x.csv")
        today = config.today_ist()
        self.assertEqual(t.date.year, today.year if date(today.year, 12, 30) <= today + timedelta(days=7) else today.year - 1)
        with open(SEED[-1], "rb") as f:
            self.assertTrue(self.post(f.read(), "Daily_RDF_tracker-14-10-2026.csv")["ok"])


class Details(Base):
    """Click a site / agency / phase: every phase, every agency, with totals and % of awarded."""

    def setUp(self):
        super().setUp()
        sign_in(self.c)
        with open(NOV, "rb") as f:
            self.c.post("/rdf/api/upload", headers=XRW, data={"files": (io.BytesIO(f.read()), os.path.basename(NOV))},
                        content_type="multipart/form-data")

    def get(self, kind, key):
        return self.c.get("/rdf/api/detail", query_string={"kind": kind, "key": key})

    def test_site_across_phases_and_agencies(self):
        hist = rdf_tracker.history()
        x = rdf_master.detail(hist, "site", "nellore donthali")
        rows = x["groups"][0]["rows"]
        self.assertEqual({r["phase"] for r in rows}, {"Phase 3", "Phase 2", "Phase 1", "Phase 1 – 15%"})
        self.assertEqual({r["agency"] for r in rows if r["phase"] == "Phase 3"},
                         {"Zigma Global", "Raghu Ram Hume Pipes", "PR Constructions"})
        self.assertAlmostEqual(x["total"]["awarded"], sum(r["awarded"] for r in rows), places=2)
        self.assertAlmostEqual(x["total"]["cum"], sum(r["cum"] for r in rows), places=2)
        self.assertAlmostEqual(x["total"]["pct"], x["total"]["cum"] * 100 / x["total"]["awarded"], places=6)
        j = self.get("site", "Nellore Donthali").get_json()
        self.assertTrue(j["ok"])
        self.assertIn("% of awarded", j["html"])
        self.assertIn("PR Constructions", j["html"])

    def test_agency_grouped_by_phase_and_phase_by_agency(self):
        hist = rdf_tracker.history()
        a = rdf_master.detail(hist, "agency", "Avinash Agencies")
        self.assertEqual([g["label"] for g in a["groups"]], ["Phase 3", "Old"])
        self.assertAlmostEqual(a["total"]["cum"], sum(g["sub"]["cum"] for g in a["groups"]), places=2)
        p = rdf_master.detail(hist, "phase", "p2")
        self.assertTrue(all(r["phase"] == "Phase 2" for g in p["groups"] for r in g["rows"]))
        self.assertAlmostEqual(p["total"]["cum"], 106207.54, places=1)
        allp = rdf_master.detail(hist, "phase", "all")
        self.assertEqual([g["label"] for g in allp["groups"]], ["Phase 3", "Phase 2", "Phase 1 – 15%", "Phase 1", "Old"])
        self.assertAlmostEqual(allp["total"]["cum"], 1080606.95, places=1)
        self.assertEqual(self.get("agency", "Nobody").status_code, 404)
        self.assertEqual(self.get("phase", "p3").status_code, 200)

    def test_names_are_clickable(self):
        page = self.c.get("/rdf/?phase=p3").data.decode()
        self.assertIn('data-detail="site" data-key="nellore donthali"', page)
        self.assertIn('data-detail="agency" data-key="Zigma Global"', page)
        self.assertIn('data-detail="phase" data-key="p3"', page)


class AgencyPhaseRows(Base):
    """Report/PDF layout of 23 Nov 2026: Phase column in By agency, other phases' disposals of the day
    listed after By site, no text under By site, no Source line, logo in the footer."""

    def setUp(self):
        super().setUp()
        sign_in(self.c)
        with open(NOV, "rb") as f:
            self.post(f.read(), os.path.basename(NOV))
        rows = list(csv.reader(io.StringIO(self.master())))
        # Tharuni also sends 42.72 MT from a Phase 1 site it still has a balance at
        c = cols(rows[0])
        i = next(n for n, r in enumerate(rows) if r[c["phase"]] == "Phase 1" and r[c["agency"]] == "Tharuni Associates"
                 and r[c["site"]] == "Eluru")
        self.p1_site = rows[i][c["site"]]
        rows[i][c["today"]], rows[i][c["cum"]] = "42.72", f"{float(rows[i][c['cum']]) + 42.72:.2f}"
        buf = io.StringIO()
        csv.writer(buf).writerows(rows)
        self.assertTrue(self.post(buf.getvalue().encode(), "RDF_master_18-11-2026.csv")["ok"])

    post = MasterFormatUpload.post
    master = MasterFormatUpload.master

    def report(self, phase):
        from views.rdf_report import _report
        return _report(phase)[0]

    def test_phase_column_and_other_phase_disposals(self):
        r = self.report("p3")
        th = [a for a in r["ag_rows"] if a["name"] == "Tharuni Associates"]
        self.assertEqual([a["phase"] for a in th], ["Phase 3", "Phase 1"])     # option A: a row per phase
        self.assertEqual(th[1]["today"], "42.72")
        self.assertTrue(th[1]["extra"])
        names = [o["name"] for o in r["other_today"]]
        self.assertIn("Disposals done today under Phase 1", names)
        p1 = next(o for o in r["other_today"] if o["name"].endswith("Phase 1"))
        mine = next(x for x in p1["sites"] if x["agency"] == "Tharuni Associates")
        self.assertEqual((mine["site"], mine["today"]), (self.p1_site, "42.72"))
        # this phase's figures don't include the other phases
        p3_today = sum(float(a["today"].replace(",", "")) for a in r["ag_rows"] if not a.get("extra"))
        self.assertAlmostEqual(p3_today, float(r["k"]["today"].replace(",", "")), places=2)
        allr = self.report("all")
        self.assertEqual(allr["other_today"], [])
        self.assertIn("Phase 1", next(a for a in allr["ag_rows"] if a["name"] == "Tharuni Associates")["phase"])

    def test_sheet_and_pdf_layout(self):
        page = self.c.get("/rdf/?phase=p3").data.decode()
        self.assertIn('class="pdfview__frame"', page)                         # Report tab = the PDF
        for logo in ("sac-logo.png", "ap-emblem.png"):
            self.assertEqual(self.c.get("/static/rdf_report/" + logo).status_code, 200)
        pdf = self.c.get("/rdf/report.pdf?phase=p3")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.data.startswith(b"%PDF-"))
        self.assertIn(b"/Subtype /Image", pdf.data)                        # the logo is embedded


class RealDay22Nov(Base):
    """The user's 22 Nov master sheet (ALL_PHASE_RDF - 2311.csv): Zigma and Saurashtra sent RDF only from
    earlier phases' sites; the Phase 3 report must show it under them (option A, 23 Nov 2026)."""

    def setUp(self):
        super().setUp()
        sign_in(self.c)
        with open(os.path.join(ROOT, "tests", "fixtures", "ALL_PHASE_RDF_-_2311.csv"), "rb") as f:
            j = self.c.post("/rdf/api/upload", headers=XRW, content_type="multipart/form-data",
                            data={"files": (io.BytesIO(f.read()), "ALL_PHASE_RDF_-_2311.csv")}).get_json()
        self.assertTrue(j["ok"], j)
        self.assertEqual(j["results"][0]["date"][5:], "11-22")

    def test_phase3_by_agency_rows(self):
        from views.rdf_report import _report
        r = _report("p3")[0]
        rows = [(a["name"], a["phase"], a["today"]) for a in r["ag_rows"]]
        self.assertIn(("Zigma Global", "Phase 3", "0.00"), rows)
        self.assertIn(("Zigma Global", "Phase 1", "406.43"), rows)                 # 365.95 + 40.48
        self.assertIn(("Saurashtra Enviro", "Phase 2", "166.66"), rows)
        self.assertIn(("Saurashtra Enviro", "Phase 1 – 15%", "38.50"), rows)
        self.assertIn(("Tharuni Associates", "Phase 3", "1,170.90"), rows)
        self.assertIn(("Tharuni Associates", "Phase 1", "104.58"), rows)          # 85.09 + 19.49
        z = next(a for a in r["ag_rows"] if a["name"] == "Zigma Global" and a["phase"] == "Phase 3")
        self.assertNotEqual(z["status"], "Nothing today")
        self.assertEqual(r["k"]["today"], "1,260.16")         # Phase 3 only: 55.39 + 33.87 + 1,170.90
        self.assertEqual(self.c.get("/rdf/report.pdf?phase=p3").status_code, 200)


ALL2211 = os.path.join(ROOT, "tests", "fixtures", "ALL_PHASE_RDF_-_2311.csv")


class DailyOnly(Base):
    """From 29 Nov 2026 the sheet has no Cumulative: the app keeps the running total (user, 30 Nov 2026)."""

    def setUp(self):
        super().setUp()
        sign_in(self.c)
        with open(ALL2211, "rb") as f:
            self.base = list(csv.reader(io.StringIO(f.read().decode("utf-8-sig"))))
        self.assertTrue(self.up(self.sheet("22 Nov 2026", {}, cum=True))["ok"])          # starting point

    def up(self, text, name="day.csv"):
        return self.c.post("/rdf/api/upload", headers=XRW, content_type="multipart/form-data",
                           data={"files": (io.BytesIO(text.encode()), name)}).get_json()

    def sheet(self, day, sent, cum=False, ids=False, cum_override=None, rename=None):
        """The 22 Nov sites in the new layout; `sent` = {(phase, site): MT disposed that day}."""
        buf = io.StringIO()
        w = csv.writer(buf)
        head = ["Phase", "Agency", "Operated by"] + (["Site ID"] if ids else []) + ["Site", "Awarded (MT)", f"Disposed on {day} (MT)"]
        w.writerow(head + (["Cumulative disposed (MT)"] if cum else []))
        for n, r in enumerate(self.base[1:]):
            ph, ag, site, aw, _today, c = r[0], r[1], r[2], r[3], r[4], r[5]
            if rename and (ph, site) == rename[0]:
                site = rename[1]
            op = "Green Ops Pvt Ltd" if (ph, r[2]) == ("Phase 3", "Rajahmundry") else ag
            line = [ph, ag, op] + ([f"S{n:03d}"] if ids else []) + [site, aw, f"{sent.get((ph, r[2]), 0):.2f}"]
            if cum:
                line.append(cum_override.get((ph, r[2]), c) if cum_override else c)
            w.writerow(line)
        return buf.getvalue()

    def row(self, phase, site, agency="Tharuni Associates"):
        hist = rdf_tracker.history()
        return next(s for s in rdf_master.rows_for_day(rdf_master.book(hist), hist[-1])
                    if s.phase == phase and s.agency == agency and s.site == site)

    def test_running_total_and_corrections(self):
        base = self.row("p3", "Rajahmundry").cum                                          # 7,121.17 on 22 Nov
        self.assertAlmostEqual(base, 7121.17, places=2)
        j = self.up(self.sheet("23 Nov 2026", {("Phase 3", "Rajahmundry"): 100}))
        self.assertTrue(j["ok"], j)
        self.assertEqual(j["results"][0]["date"], "2026-11-23")
        self.assertAlmostEqual(self.row("p3", "Rajahmundry").cum, base + 100, places=2)
        self.up(self.sheet("24 Nov 2026", {("Phase 3", "Rajahmundry"): 50}))
        self.assertAlmostEqual(self.row("p3", "Rajahmundry").cum, base + 150, places=2)
        # 23 Nov was really 120: re-upload that day; 24 Nov follows
        self.up(self.sheet("23 Nov 2026", {("Phase 3", "Rajahmundry"): 120}))
        self.assertAlmostEqual(self.row("p3", "Rajahmundry").cum, base + 170, places=2)
        r = self.row("p3", "Rajahmundry")
        self.assertEqual(r.operator, "Green Ops Pvt Ltd")
        self.assertEqual(self.row("p3", "Adoni").operator, "")                            # same as agency
        # every other site carried forward unchanged
        self.assertAlmostEqual(self.row("p1", "Kadapa").cum, 37090.29, places=2)

    def test_missing_day_warning(self):
        self.up(self.sheet("23 Nov 2026", {}))
        j = self.up(self.sheet("26 Nov 2026", {}))
        notes = " ".join(j["results"][0].get("notes", []))
        self.assertIn("24 Nov", notes)
        self.assertIn("25 Nov", notes)

    def test_cumulative_in_a_later_sheet_is_only_compared(self):
        self.up(self.sheet("23 Nov 2026", {("Phase 3", "Rajahmundry"): 100}))
        j = self.up(self.sheet("24 Nov 2026", {}, cum=True, cum_override={("Phase 3", "Rajahmundry"): "9999"}))
        self.assertIn("differs", " ".join(j["results"][0]["notes"]))
        self.assertAlmostEqual(self.row("p3", "Rajahmundry").cum, 7221.17, places=2)    # the app's figure is kept
        rows = list(csv.reader(io.StringIO(self.c.get("/rdf/api/master.csv?date=2026-11-24").data.decode())))
        self.assertIn("Cumulative in your sheet (MT)", rows[0])
        raj = next(r for r in rows if r[0] == "Phase 3" and r[3] == "Rajahmundry")
        self.assertEqual(raj[-2:], ["9999.00", f"{9999 - 7221.17:.2f}"])
        self.assertEqual(raj[2], "Green Ops Pvt Ltd")
        # as-of download for an earlier day
        old = list(csv.reader(io.StringIO(self.c.get("/rdf/api/master.csv?date=2026-11-23").data.decode())))
        self.assertIn("Disposed on 23 Nov 2026 (MT)", old[0])
        self.assertNotIn("Cumulative in your sheet (MT)", old[0])

    def test_site_id_keeps_a_renamed_site(self):
        self.up(self.sheet("23 Nov 2026", {("Phase 3", "Rajahmundry"): 100}, ids=True))
        self.up(self.sheet("24 Nov 2026", {("Phase 3", "Rajahmundry"): 10}, ids=True,
                           rename=(("Phase 3", "Rajahmundry"), "Rajamahendravaram")))
        self.assertAlmostEqual(self.row("p3", "Rajamahendravaram").cum, 7121.17 + 110, places=2)


class TrackerPdf(Base):
    """Daily RDF Disposal Tracker PDF (data/rdf_tracker_pdf.py), on the user's 22 Nov sheet."""

    def setUp(self):
        super().setUp()
        sign_in(self.c)
        with open(ALL2211, "rb") as f:
            self.c.post("/rdf/api/upload", headers=XRW, content_type="multipart/form-data",
                        data={"files": (io.BytesIO(f.read()), "ALL_PHASE_RDF_-_2311.csv")})

    def test_figures(self):
        from data import rdf_tracker_pdf as T
        hist = rdf_tracker.history()
        R = T.rows_of(rdf_master.rows_for_day(rdf_master.book(hist), hist[-1]))
        aw, td, cm = T.tot(R)
        self.assertAlmostEqual(td, 1976.33, places=2)
        self.assertEqual(T.pct(cm, aw), "7.3%")
        self.assertEqual(T.rdf(R), "58%")                                    # capped per site, then added
        tenali = [r for r in R if r.site == "Tenali" and r.phase == "p3"]
        self.assertEqual(T.rdf(tenali), "100%")                                # 385% uncapped
        self.assertEqual(T.ordinal(hist[-1].date), "22nd Nov 2026")
        self.assertEqual(T.filename(date(2026, 11, 30)), "Daily_RDF_tracker_30-11-2026.pdf")
        zero = [r for r in R if r.cum <= 0 and r.aw > 0]
        self.assertEqual(len(zero), 92)
        left = [r for r in R if r.aw > 0 and r.cum < r.aw * T.MIN_RDF]      # section 7: below 8% of MSW
        self.assertEqual(len(left), 193)
        self.assertTrue(all(r.cum < r.aw * 0.08 for r in left))

    def test_pdf(self):
        r = self.c.get("/rdf/report.pdf")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data.startswith(b"%PDF-"))
        self.assertIn(b"Pagella", r.data)                                     # Palatino-style font embedded
        self.assertGreaterEqual(r.data.count(b"/Subtype /Image"), 2)           # both logos

    def test_page_topics_unique(self):
        from data import rdf_tracker_pdf as T
        got = []
        orig = T.topics
        T.topics = lambda m, n: got.extend(orig(m, n)) or got[-n:]
        try:
            T.build_pdf(rdf_tracker.history())
        finally:
            T.topics = orig
        self.assertGreater(len(got), 10)
        self.assertTrue(all(got))
        self.assertEqual(len(set(got)), len(got))                              # no two pages share a header
        self.assertEqual(got[0], "Overall project overview")
        self.assertTrue(any(t.startswith("RDF disposed per site  ·  Phase 3") for t in got))

    def test_topics_logic(self):
        from data.rdf_tracker_pdf import topics
        m = [(1, ("sec", "A")), (2, ("sec", "B")), (2, ("sub", "X")), (3, ("sub", "Y")), (4, ("sub", "Y"))]
        self.assertEqual(topics(m, 5), ["A", "B  ·  X", "B  ·  X to Y", "B  ·  Y  (1 of 2)", "B  ·  Y  (2 of 2)"])
