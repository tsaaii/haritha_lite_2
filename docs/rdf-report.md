# RDF disposal report — advitiaum.com/rdf

The daily RDF disposal report for Swachha Andhra Corporation, built from the Claude Design
handoff ("RDF Disposal Report").

**Open it:** `https://advitiaum.com/rdf`. Enter the 5-digit report PIN and answer the security
question. `/RDF` and the old `/rdf_report/` both lead here, and so does `https://rdf.advitiaum.com/`
once that subdomain is mapped (step 4 below).

**Tabs**

| Tab | What it shows |
| --- | --- |
| **Overview** | One-line status, headline tiles, site-group counts (each click opens that list in Sites), daily disposal by agency (stacked bars), the "Disposed so far" chart, top 5 quick wins, long haul and stalled sites, and the WhatsApp summary |
| **Agencies** | % done per agency against where it should be today (a straight line from the first day on file to 100% on the deadline), the projected finish date per agency at its 7-day pace, and the agency table. Click an agency to see its sites |
| **Sites** | Filter chips (All, Active, Stalled, Quick wins, Long haul, Cleared, and each agency), search, a sortable table with status tags, and a site × day activity heatmap |
| **Date range** | Pick From/To (or Last 7 / 14 days / Everything) to see each agency's MT disposed, MT/day, days with dispatch, sites that moved, and the balance at the start and end |
| **Report** | The printable sheet: exactly what the PDF contains. Ctrl/Cmd+P prints this tab from anywhere |

## Phases and the master sheet

The dashboard covers every phase: **All phases · Phase 3 · Phase 2 · Phase 1 – 15% · Phase 1 · Old**
(the pills above the tabs; `?phase=all|p3|p2|p1x|p1|old`). Each phase has the same tabs, charts and
PDF. Sites are never added together across phases; *All phases* lists every row and sums the totals.

It is built on one **master sheet** (the "true copy"), made by `data/rdf_master.py` from:

1. **The daily tracker** (gear icon, as before). Its figures always win.
2. **The phase sheet**, `data/rdf_master/phase_sheet.csv`: every site of every phase with its target and
   RDF disposed. A newer copy can be uploaded from the gear panel (*Replace phase sheet*); it is kept at
   `RDF_TRACKER_DIR/master/phase_sheet.csv` and wins over the shipped one.

How they are joined:
- A tracker row is matched to its phase-sheet row by **awarded quantity** (= `target_mt`, within 1 MT),
  then agency, then site name. The rows the data can't settle were decided with you and are written in
  `OVERRIDES` / `EXCLUDE` in `data/rdf_master.py` (Gudivada 40,000 → Phase 2; Machilipatnam 69,077 split
  into Phase 1 + Phase 1 – 15% by award; Pedana → Avinash Agencies; Salur and Kadapa 34,999.74 → Phase 3;
  Nandyal 15% excluded; and so on).
- **Coastline Projects before Phase 3 is Tharuni Associates.**
- **Each phase lists only the sites in the daily upload.** Its other sites (in the phase sheet, or with a
  blank Balance in the master-format upload) are not listed anywhere on the dashboard or in the PDF;
  their final figure is added to *Disposed to date* and shown as one **Other sites (n)** line under
  *By agency*, so the agency rows still add up. They never count toward *Left*, *Done* or *Sites*.
  The phase pills count listed sites. *Download master CSV* still has every row.
- **Sites** counts unique dumpsites: spelling variants merge (`SITE_ALIASES`), Gudur(N)/(K) and
  Atmakur(N)/(K) stay apart, every Donthali row is Nellore Donthali.
- A tracker row that matches nothing goes to a **Needs a phase** pill and is listed in the gear panel;
  pick its phase with the pencil.

**Daily upload in the master-sheet format (from 19 Nov 2026).** The gear icon accepts this CSV as well
as the old daily tracker:

```
Phase,Agency,Site,Awarded (MT),Disposed on 18 Nov (MT),Cumulative disposed (MT),Balance (MT)
Phase 3,Avinash Agencies,Pedana,46410.41,0.00,98.88,1350.00
Phase 3,Geron Engineering,Dhone,20812.42,0.00,0.00,
```

- The **day** is read from the `Disposed on <day> <Mon> [<year>]` header (year = this year if left out).
  **Change it every day**: a file with an old date replaces that day. The upload message says which day
  each file was filed under.
- **Phase**: Phase 3, Phase 2, Phase 1 – 15%, Phase 1 or Old. **Blank Balance** = not in the daily tracker.
- The file is taken as it is (no matching, no Coastline rule). Each row keeps its site's id from the
  earlier days by phase + agency + site name (closest awarded when a name repeats), so the charts carry on.
  Renaming a site in the file starts a new line for it; use the pencil to rename instead.
- Easiest routine: **Download master CSV**, update the day's figures and the `Disposed on` date, upload.

**Download master CSV** (gear panel) gives the master sheet for the latest day: Phase, Agency, Site,
Awarded, Disposed today, Cumulative, Balance. A copy is also saved to `RDF_TRACKER_DIR/master/master.csv`
after every upload or edit.

**Quick edit:** the pencil on a row in the Sites tab. *Today*, *To date* and *Left* change the latest
report day only, and uploading that day's sheet again replaces them; *Site name*, *Agency* and *Phase*
apply to every day. Every edit is logged in `RDF_TRACKER_DIR/master/edits.json` and listed under
*Recent edits* in the gear panel with an **Undo** button.

**Details window:** click a **site** name (Sites tab, Overview lists) to see it in every phase, every
agency one below the other (e.g. Nellore Donthali: Zigma, Raghu Ram and PR Constructions in Phase 3, plus
Zigma's Phase 2, Phase 1 – 15% and Phase 1 work), with Awarded, RDF disposed and **% of awarded**
(= RDF disposed × 100 ÷ awarded), and a total. Click an **agency** name for all its sites grouped by phase,
or the button after the phase pills for the whole phase grouped by agency (*Totals by phase* on All phases).
A summary by group sits on top; names inside the window open their own details (← goes back). It uses the
full master sheet for the latest day, so it includes sites that the phase lists don't show.

PDF names include the phase: `Daily_RDF_tracker_Phase-3_DD-MM-YYYY.pdf`, `Daily_RDF_tracker_All-phases_….pdf`.
The WhatsApp summary always covers all phases.

**Site groups** (set in `data/rdf_dashboard.py`, adjustable with environment variables):
- **Active**: sent RDF in the last 3 calendar days (`RDF_ACTIVE_DAYS`).
- **Stalled**: RDF left, but nothing sent for 7 or more days, or never (`RDF_STALLED_DAYS`).
- **Quick win**: 1,000 MT or less left (`RDF_QUICK_MT`).
- **Long haul**: at its last-7-day pace (`RDF_SITE_PACE_DAYS`), RDF is still left on the deadline.
- **Slowing**: sent something 3–6 days ago. **Cleared**: nothing left.

Pace and range figures are differences of the *cumulative* column, so a missing day never skews them.

**Daily use: one step.** Click the **gear icon**, then pick or drop the day's tracker CSV.
That single action does everything:
1. The sheet is checked, then stored under its "as on" date.
2. The report on screen updates in place: figures, graph (one more point) and tables.
3. The **WhatsApp summary** above the report updates, e.g.
   `1. Saurashtra sent RDF from Kurnool and Yemmiganur sites.`. Use **Copy** and paste it into
   WhatsApp, or **Open in WhatsApp**, which opens a new message with the text filled in.
4. The export-ready A4 PDF downloads as `Daily_RDF_tracker_DD-MM-YYYY.pdf`. The date is the
   sheet's own date, so `Daily_RDF_tracker-14-10-2026.csv` gives `Daily_RDF_tracker_14-10-2026.pdf`.

If a file isn't a tracker, the panel stays open and says why, and nothing changes.
**Save as PDF** downloads the same PDF again at any time.

| Piece | File |
| --- | --- |
| Routes, PIN + captcha sign-in, upload / gist API | `views/rdf_report.py` (registered in `main.py`) |
| CSV parsing + storage (local or GCS) + CLI | `data/rdf_tracker.py` |
| Report sheet figures, chart (SVG + shared marks), WhatsApp gist | `data/rdf_report.py` |
| Dashboard tabs: site groups, agency progress, projections, heatmap, date range | `data/rdf_dashboard.py` |
| Master sheet: phases, matching rules, views, quick edits | `data/rdf_master.py`, `data/rdf_master/phase_sheet.csv` |
| Daily RDF Disposal Tracker PDF (A4, all phases, ReportLab, Pagella) | `data/rdf_tracker_pdf.py`, `data/fonts/` |
| Page / sheet partial / PIN page / styles / gear panel | `templates/rdf_report/`, `static/rdf_report/` |
| **Hardcoded history** (one sheet per day, deployed with the code) | `data/rdf_history/` |
| Tests | `tests/test_rdf_report.py` (`python -m unittest tests.test_rdf_report -v`) |

## How the data works

- **Two sources, one graph.** The graphs and tables are built from:
  1. **Built-in history** in `data/rdf_history/`, one CSV per day (now 1–13 Oct). This ships with
     the code, so it shows up on every deploy and needs no bucket setup.
  2. **Uploads** from the gear icon, stored in the bucket. Each upload adds one point to the graphs.

  If an upload has the same "as on" date as a built-in day, the upload wins. Removing that upload
  brings the built-in day back. In the gear panel, built-in days are labelled "built-in history"
  and have no Remove button.
- **Hardcoding more history**: put the sheets in `data/rdf_history/`, then commit and deploy:
  ```bash
  python -m data.rdf_tracker add-history ~/Downloads/Daily_RDF_tracker-*.csv   # files them as YYYY-MM-DD.csv
  git add data/rdf_history && git commit -m "RDF: add history" && gcloud app deploy app.yaml --quiet
  ```
  Uploading the same sheets from the gear icon also works, and needs no deploy.

- **Storage**: `RDF_TRACKER_DIR` (app.yaml) is `gs://advitia-weighbridge-data/rdf_report`. It holds:
  ```
  trackers/2026-10-13.csv      one file per day, named by the sheet's "as on Dt" date
  uploads/<time>_<file name>   every upload exactly as received (audit trail)
  ```
- **Which day a sheet belongs to**: the date in the `as on Dt: DD.MM.YYYY` header. A file named
  `Daily_RDF_tracker-14-10-2026.csv` reports **13 Oct**. If you upload a corrected sheet for a
  date that is already on file, it replaces that day. The gear panel says "replaced that day".
- **Figures** come straight from the latest sheet. *Today* is the "RDF disposed as on" column,
  *To date* is the "Cumulative RDF disposed" column, and *Left* is the "Balance RDF to be
  disposed" column. Nothing is estimated.
- **Graph**: one point per day on file: MT disposed each day (green), MT a day needed to clear
  by the deadline (red dashed), and MT left (dark).
- **Removing a day**: gear icon › Remove. The report updates in place. The raw upload stays in `uploads/`.
- **PDF**: generated on the server from the same figures and chart geometry as the page. It is
  ink-light like the design (colour only in text and lines) and has page numbers. The PDF uses
  Times because the Palatino files are not shipped, so its typeface differs slightly from the page.
- **WhatsApp summary**: lists every agency with RDF disposed on the report day, in alphabetical
  order, with its sites in alphabetical order. A site appears once even if the sheet splits it
  (`Kurnool 3.0 (Package 4)` and `Kurnool 2.0 (Additional Qty)` both become "Kurnool"; `Tirupati #26`
  becomes "Tirupati"). Agency short names are in `AGENCY_SHORT` in `data/rdf_report.py`. Site
  spellings come from the sheet.
- Every page load lists `trackers/` and re-reads only the files that changed, so an upload
  shows up immediately on every App Engine instance.

Settings (app.yaml `env_variables`, all optional): `RDF_DEADLINE` (default `2026-11-15`),
`RDF_PACE_DAYS` (3), `RDF_RECLAIM_COUNT` (10), and `RDF_EXTRA_AGENCIES` ("PR Constructions").
`RDF_EXTRA_AGENCIES` lists agencies that are shown before they appear in a tracker.

## Deploy on Google Cloud (App Engine, same app as advitiaum.com)

Run these from the repo root. You need `gcloud` signed in as a project owner.

```bash
# 0. Point gcloud at the project that serves advitiaum.com
gcloud config set project <PROJECT_ID>
gcloud app describe --format='value(defaultHostname)'     # sanity check

# 1. Let the app write to the bucket (it already reads sites_master.csv from it)
gcloud storage buckets add-iam-policy-binding gs://advitia-weighbridge-data \
  --member="serviceAccount:<PROJECT_ID>@appspot.gserviceaccount.com" \
  --role="roles/storage.objectAdmin"

# 2. Deploy (the same command as the rest of the site), then open https://advitiaum.com/rdf
gcloud app deploy app.yaml --quiet

# 3. Optional: also serve it at rdf.advitiaum.com. App Engine issues and renews the HTTPS certificate itself.
gcloud app domain-mappings create rdf.advitiaum.com --certificate-management=AUTOMATIC
#    The command prints a DNS record. At your DNS provider for advitiaum.com, add:
#        Type CNAME   Name rdf   Value ghs.googlehosted.com.
#    Then wait for the certificate (usually 15–60 min):
gcloud app domain-mappings describe rdf.advitiaum.com     # sslSettings shows the certificate id once ready
```

If step 3 says the domain is not verified, run `gcloud domains verify advitiaum.com`, follow the
Search Console steps, and run step 3 again. If advitiaum.com is already mapped to this app, it
is already verified.

### Changing the PIN

The RDF report now shares one PIN with `/sac` and `/reports`: see [sac.md](sac.md#pins).
Signing in on any of the three signs you in to all of them, and logging out of one logs out of all.

## Run locally

```bash
source .venv/bin/activate
python main.py                              # http://localhost:8080/rdf
```

## Security notes

- There is one shared PIN, and anyone who has it can upload or remove days. Sign-in needs the PIN
  *and* a math captcha. Wrong PINs share the main login's lockout: 5 tries per IP, then 15 minutes
  blocked. Only the PIN's hash is in this public repo, but a 5-digit PIN can be recovered from its hash
  offline, so treat it as a light gate, not a secret.
- After sign-in, access is held in the Flask session cookie, which is signed with `SECRET_KEY`.
  **`SECRET_KEY` is committed in `app.yaml` in this public repo.** Anyone who reads it can forge
  a session and skip the PIN, and the same applies to the main `/login`. Rotate it and keep it
  out of git. For example, move `SECRET_KEY` into a git-ignored `secrets.yaml` that contains an
  `env_variables:` block, and add `includes: [secrets.yaml]` to app.yaml.
