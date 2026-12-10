# RiverChart

**Live and historic river levels where the Ljubljanica meets the Sava, at Zalog (Ljubljana).**

ARSO's station pages only show a static 30-day picture. This dashboard has:

- the current water level, flow and water temperature, with the change over the last 24 hours and ARSO's own status (normal / high / flood stage)
- an **interactive chart**: zoom with the scroll wheel or a pinch, drag to pan, or jump to 2 days … 10 years … the whole record
- **groundwater** (the **Zalog** and **Hrastje** tabs): around Zalog, cellars flood from rising groundwater rather than from the river itself. Two charts:
  - **Zalog**: VOKA SNAGA's well P-1gl in Zalog, daily from 2015 to June 2026, with a reference line at its level on 6 November 2023. After that, a dashed **estimate** from the Hrastje well and the rivers
  - **Hrastje**: ARSO's nearest automatic well (~4 km west), daily since 1973 and live, with its record high and low and the normal range for the time of year
- **any combination, in any order**: the tabs (Level, Flow, Temp, Zalog, Hrastje, Rain) are toggles, so you can compare any pair or stack them all (**All**). Each panel has TradingView-style buttons to move it up or down or remove it, and the small number on a tab is its place. The panels share one time axis, so zooming, panning and the hover readout move together. The top panel sets the headline and "times above". The link keeps the order (`#m=level,zalog`)
- **rain** (the **Rain** tab): daily rain over the Ljubljanica and Sava catchments since 2014 as bars, with the next 3 days' forecast in a paler colour, so you can see what the rivers are answering to
- **decades of history** from ARSO's validated daily archive, which flows straight on into measured readings (every 10 minutes for the last day, hourly before that) recorded since this project started
- a **"normal for this time of year" band** behind each chart: the range of daily means that 80 % of past years had on that date (the 10th to 90th percentile, within a week either side). The hover readout and a label in each panel give the same range. The value scale follows the line, not the band, so short views stay detailed and the band may run past the panel's edge. Only for series with 5 or more years of history
- a **date picker**: jump to any day and see its level, flow and temperature in one line
- **times above a value**: type e.g. 250 cm and the chart marks every stretch above it in red, with a list of each time (dates, how long, peak). Tap one to jump there. For flow, ARSO's flood-stage values are offered as suggestions
- **past high water**: every event since 2006 with the Ljubljanica averaging 240 cm or more at Moste I, or Zalog groundwater within 0.4 m of the reference level, with each event's peaks. Tap one to open that month with everything stacked
- a data table and a CSV download for whatever range you are looking at
- **share as an image**: the share button next to the date puts the chart as shown, with a title and the time span, on a PNG. Phones open the share sheet; computers download it
- every nearby ARSO gauge, sorted by distance from Zalog
- **data status**: when each source last delivered (site update, the river station, Hrastje, the Zalog estimate, the rain forecast), with a ⚠ when one is later than usual, and the gaps of more than a week in the shown station's record since 2015
- **installable app**: on iPhone, Safari → Share → **Add to Home Screen**; on Android or desktop Chrome, **Install app**. It opens full screen, and without a network it shows the last data it saw (`site/sw.js`, `site/manifest.webmanifest`)
- light and dark mode that follows your device, with a manual override, and a dense chart-first layout on phones

## Phone alerts

Alerts, a Live Activity and widgets on an iPhone, through the free [Notify!](https://getnotifyapp.com) app. `scripts/alerts.py` runs after every data update:

| Level | When | How |
|---|---|---|
| Heads-up | Heavy rain forecast: 70 mm or more over 3 days on the Ljubljanica and Sava catchments; Ljubljanica at Moste I at 200 cm or more, or rising 40 cm or more in 6 h; groundwater at Hrastje rising 0.30 m or more in 3 days | notification |
| Warning | The Zalog groundwater estimate comes within 0.70 m of the reference level | Time Sensitive notification, and a Live Activity until it is over |
| Urgent | ARSO reports a flood stage on the Ljubljanica (Moste I) or the Sava (Šentjakob) | Time Sensitive notification and Live Activity |

Each alert is sent once. A rule clears only once the value is well back down (the river under 180 cm, the Zalog estimate more than 0.90 m below the reference), so a level hovering at the threshold does not keep pinging. The warning then sends an "All clear".

**Why these levels.** `scripts/backtest.py` replays the rules on the daily record for 2015–2026 ([report](docs/backtest.md)). In that time Zalog groundwater came near the reference level three times: December 2017, August 2023 and November 2023.
- **The Zalog estimate rule** would have warned for all three: 1 day, the same day and 7 days ahead. It had 4 false alarms in 11 years (a 0.5 m margin would have had 1, but the margin stays wide for the days the estimate has to go on the rivers alone).
- **The Ljubljanica above 200 cm** was also true every time, but it happens about 4 times a year, mostly with no high groundwater. So it is a heads-up, not a warning.
- **Warning time:** neither river rule gives much. High groundwater at Zalog follows the rivers within about a day.
- **A heavy rain forecast** (70 mm or more over 3 days) came 2–10 days before all three events. It also happens about twice a year with nothing after it, so it is a heads-up.

Re-run the backtest after changing a threshold: `cd scripts && python backtest.py --store ../store > ../docs/backtest.md`. The thresholds are at the top of `scripts/alerts.py`.

A notice also comes when ARSO sends no readings for 6 hours, and again when they are back; likewise when the website itself falls over 3 hours behind because GitHub Pages keeps failing to publish (a single failed publish is retried and fixes itself, so it sends nothing and no longer marks the run as failed). Two plain reminders come once each: when the Cloudflare timer's GitHub token expires in 14 days (and again at 3), and when ARSO's validated archive gains a new year (2025 is still missing). A Lock Screen widget and a Home Screen widget show the latest values all the time. Warnings and flood stages are Time Sensitive, so they get through Do Not Disturb (allow it under **Settings → Notifications → Notify! → Time Sensitive Notifications**). Heads-ups stay quiet.

Setup: in Notify!, copy the device's webhook address (it ends in `?token=...`) and add it under **Settings → Secrets and variables → Actions → New repository secret** as `NOTIFY_URL`. Optionally create a beacon in Notify! (expected every 60 minutes, grace 60 with the Cloudflare timer, 180 without) and add its ping address as `NOTIFY_BEACON_URL`. The app then alerts by itself if these updates stop. With these in place GitHub's own "Run failed" emails are not needed: turn them off under your GitHub **Settings → Notifications → System → Actions** (untick Email). Check it with **Actions → Update data and publish → Run workflow → Send a test notification**.

## Which gauge is closest to Zalog?

ARSO has no gauge on the Ljubljanica at Zalog itself. The useful ones are:

| Station | River | Distance from Zalog | Notes |
|---|---|---|---|
| **Šentjakob** (3570) | Sava | ~3 km | Just upstream of the confluence. A high Sava backs water up into the lower Ljubljanica, so it matters for Zalog too. |
| **Moste I** (5078) | Ljubljanica | ~5.7 km | The last Ljubljanica gauge before Zalog. This is the station behind ARSO's `H5078` page. |

Every station within 10 km of Zalog (plus Moste I) is recorded automatically.

### Groundwater

ARSO also runs about 140 automatic groundwater wells ([map and tables](https://www.arso.gov.si/vode/podatki/podzem_amp/)). The nearest to Zalog is **Hrastje (0341)** (`G85040`), about 4 km west on the same aquifer (Ljubljansko polje). It reports hourly, but ARSO usually sends the readings about once a day.

**Zalog (P-1gl)** is a piezometer of JP VOKA SNAGA, the Ljubljana water company, in Zalog. Its daily levels for 2015 to June 2026 come from the open dataset [Groundwater-Level Monitoring Data from the Ljubljansko Barje and Ljubljansko Polje Piezometer Networks](https://zenodo.org/records/21789430) (Bračič Železnik, Čenčur Curk, Torkar; CC BY 4.0), imported once by `scripts/voka.py`. It is not updated live. The reference line is this well's own level on a chosen day, 6 November 2023 (266.38 m; `REFERENCE_DATE` in `scripts/update.py`). The highest level since 2015 was 266.96 m on 6 August 2023.

**The Zalog estimate.** Since the well's data ends in June 2026, `scripts/estimate.py` estimates it. The Zalog well follows the Hrastje well on the same aquifer, plus a weighted mix of the Ljubljanica's flow at Moste I and the Sava's flow at Šentjakob, each averaged over a few days to a few months. That mix is fitted to the well's 2015–2026 record (least squares) on every run. On three years held back from the fit, the estimate is typically within about ±0.14 m, and each of the three high-water peaks within 0.2 m. Hrastje's readings often arrive a day late: until they do, a fit on the rivers alone carries on from the last Hrastje day (±0.22 m; it runs up to 0.5 m low at the sharpest peaks). On days when Moste I sends no Ljubljanica reading but the Sava and Hrastje do, a backup fit on those two fills in (±0.16 m, but up to 0.7 m high at the sharpest peaks, so it errs towards warning early). The status line and the chart's tooltip say which it is. It is not shown on days without the Sava. The chart draws it dashed, with a band of its typical error. If newer well data is ever imported, the fit uses it automatically.

**Rain.** `scripts/rain.py` gets daily rain from [Open-Meteo](https://open-meteo.com/) (CC BY 4.0) at five points: Vrhnika, Cerknica and Ljubljana for the Ljubljanica, and Bohinj and Kamnik for the Sava. It averages each catchment, then the two catchments together. The history since 2014 is imported once. After that, every run refreshes the last week and the forecast for the next 3 days. With a groundwater panel on top, the headline shows the forecast in its status lines.

Hrastje's water table is about 10 m higher than Zalog's, because the ground rises towards the city, so its levels cannot be compared with Zalog's. It is shown for its live trend (when it rises, Zalog rises too) and it feeds the Zalog estimate.

ARSO gives the level ("Nivo") in cm relative to the top of the well. The dashboard turns it into metres above sea level with the well's height from ARSO's [station sheet](https://meteo.arso.gov.si/uploads/probase/www/hidro/watercycle/text/sl/observation_sites/piezometers_wells/85040.pdf) (287.40 m), so it can be compared with any other height, for example a cellar floor. The record high (276.63 m, October 1973) and low (271.61 m, February 1989) come from the same sheet. ARSO's groundwater archive (`hidarhiv/pod_arhiv_tab.php`) gives its validated daily means from 1973 to the end of last year; they are imported once and the last 3 years re-checked daily. The months between the archive's end and live recording (January–September 2026) stay empty until ARSO validates 2026. The "Stations nearby" section on the dashboard lists everything else ARSO publishes, with distances worked out from ARSO's coordinates.

## How it works

Everything runs for free, on GitHub plus a small Cloudflare timer:

```
Cloudflare Worker (every 30 min) ──► GitHub Actions: "Update data and publish"
                                       scripts/update.py
                                         ├─ ARSO latest-readings XML, 1-day / 30-day tables
                                         ├─ ARSO groundwater well table (Hrastje)
                                         ├─ ARSO daily archive (hidarhiv)
                                         ├─ VOKA SNAGA Zalog well (Zenodo, imported once) + estimate
                                         └─ Open-Meteo rain history and forecast
                                       scripts/alerts.py  ──► Notify! (iPhone alerts, widgets)
                                       data branch  ──► GitHub Pages: https://bizmar.github.io/RiverChart/
```

| File | What it does |
|---|---|
| `scripts/update.py` | Merges new readings into plain CSV files on the `data` branch (rewritten as one commit each run, so the repository stays small). Also lists the past high-water events. |
| `scripts/arso.py` | Downloads and parses the ARSO sources. |
| `scripts/voka.py` | Reads VOKA SNAGA's Zalog well from its Zenodo spreadsheet. |
| `scripts/estimate.py` | Estimates the Zalog well from the Hrastje well and the rivers after its data ends. |
| `scripts/rain.py` | Rain over the two catchments from Open-Meteo. |
| `scripts/alerts.py` | Phone alerts, Live Activity and widgets (see above). |
| `scripts/backtest.py` | Replays the alert rules on 2015–2026 ([report](docs/backtest.md)). |
| `scripts/make_icons.js` | Rebuilds the app icons (`node scripts/make_icons.js site`). |
| `site/` | The static page (HTML, JavaScript, [Apache ECharts](https://echarts.apache.org/)). It reads the CSV files directly; `sw.js` keeps an offline copy. |
| `timer/` | The Cloudflare Worker that starts the update every 30 minutes ([setup](timer/README.md)). |

The Python scripts use only the standard library.

The first run back-fills each station: the last 30 days at 30-minute resolution, and the complete daily archive, year by year. Every day the last 3 archive years are re-checked, because ARSO validates and publishes them with a delay. When ARSO's archive site is down for maintenance, the check says so in the log and simply tries again the next day.

### Filling the 2025 gap from the Internet Archive

ARSO has not published its checked (validated) data for 2025 yet: its archive and its statistics files both end in December 2024. Until it does, some of that time can be recovered from the [Internet Archive](https://web.archive.org/), which saved copies of ARSO's 30-day and 1-day station tables now and then. Each copy holds that period's automatic readings.

To import them, run **Actions → Update data and publish → Run workflow** with *wayback* set to a start date (e.g. `2025`). The imported readings are ARSO's own measurements, like the live data, and are shown the same way. When ARSO publishes the checked year, its daily values take over automatically.

### Data layout

```
stations.json               all ARSO stations + latest reading, nearest first
<id>/meta.json              what is stored for a tracked station
<id>/daily.csv              date,level,flow,temp,src  (src a = ARSO archive, m = mean of live data)
<id>/live/YYYY-MM.csv       time (UTC),level,flow,temp  - measured readings, 10-60 min apart
G85040/...                  the groundwater well, same layout (level = ARSO's "Nivo", hourly)
VOKA-P-1gl/daily.csv        the Zalog well, daily, level in m above sea level (src v = VOKA SNAGA)
VOKA-P-1gl/estimate.csv     the Zalog well estimated (Hrastje and the rivers), for days after its data ends
rain/daily.csv              daily rain (mm), mean of the Ljubljanica and Sava catchments, since mid-2014
rain/forecast.csv           the same for today and the next 3 days
```

Units: level in cm (on the gauge's own scale, not above sea level), flow in m³/s, temperature in °C. Groundwater level in cm relative to the well top, as ARSO publishes it; `stations.json` also gives the latest value in metres above sea level.

## Data backups

The `data` branch only keeps its latest state. Every Monday the workflow saves a copy of it as an asset of the [data-backups](https://github.com/bizmar/RiverChart/releases/tag/data-backups) release, and keeps the newest 8. To make one now: **Actions → Update data and publish → Run workflow → Make a backup copy of the data now**.

To restore one: download the `.tar.gz`, unpack it into an empty folder, and push that folder as the `data` branch:

```
mkdir restore && tar -xzf riverchart-data-YYYY-MM-DD.tar.gz -C restore && cd restore
git init -b data && git add -A && git commit -m "Restore data" && git push --force https://github.com/bizmar/RiverChart.git data
```

The next run carries on from there.

## Setup (one-time)

1. **Settings → Pages → Build and deployment → Source: GitHub Actions**
2. **Actions → "Update data and publish" → Run workflow.** The first run downloads the archives and takes several minutes.
3. Open `https://bizmar.github.io/RiverChart/`.
4. For reliable 30-minute updates, set up the Cloudflare timer ([timer/README.md](timer/README.md)). On its own, GitHub's schedule often runs only every 3–8 hours. The fine-grained token it uses expires: renew it before then (Notify!'s optional beacon, above, warns you if updates stop). The 1-day table fills in anything a late run missed.

To change the home location, radius or tracked stations, edit the top of `scripts/update.py`.

## Working on it locally

```sh
python3 scripts/make_sample_data.py site/data     # fake data for offline work
python3 -m http.server -d site 8000               # open http://localhost:8000
python3 -m unittest discover tests                # parser and store tests
python3 scripts/update.py --store site/data       # real data from ARSO
```

### Checks

Every push to `main` and every pull request runs two free checks:
- **Checks** (`.github/workflows/checks.yml`): ruff lint (settings in `ruff.toml`) and the unit tests for the Python scripts, plus a syntax check of the site's JavaScript. To lint locally: `pip install ruff && ruff check scripts tests`.
- **CodeQL** (`.github/workflows/codeql.yml`): GitHub's code scanning for security bugs in Python and JavaScript. It also runs weekly. Findings show under **Security → Code scanning**.

Changes are pushed straight to `main`; a failed check emails the owner. The `main` ruleset (**Settings → Rules**) requires `python`, `site`, `analyze (python)` and `analyze (javascript-typescript)` on pull requests, with **Repository admin** on its bypass list so direct pushes go through.

## Privacy

No cookies, no ads, no tracking. The page loads only from its own site: the chart library ([Apache ECharts](https://echarts.apache.org/), Apache-2.0) is served from `site/vendor/` rather than a CDN. Two things are stored, both on the visitor's device only: the colour theme choice (`rc-theme` in `localStorage`), and the offline copy of the page and its data kept by the service worker. Open-Meteo is called by GitHub Actions, not by visitors' browsers. GitHub Pages, as the host, sees visitors' IP addresses like any web server does.

## Data and licence

- **River and Hrastje groundwater data:** the Slovenian Environment Agency, [ARSO](https://www.arso.gov.si/vode/podatki/). Credit ARSO as the source when you reuse it. Recent values are automatic measurements that ARSO has not validated yet.
- **Zalog groundwater (P-1gl):** JP VOKA SNAGA, via [Zenodo](https://zenodo.org/records/21789430), CC BY 4.0.
- **Rain:** [Open-Meteo](https://open-meteo.com/), CC BY 4.0.

Code: MIT licence.
