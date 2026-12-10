#!/usr/bin/env python3
"""Fetch the latest ARSO river data for stations around Zalog and add it to the data store.

The store is a plain folder of CSV/JSON files that the dashboard reads directly:

    stations.json              every ARSO station with its latest reading, sorted by distance
    <id>/meta.json             what is stored for a tracked station
    <id>/daily.csv             one row per day (validated archive + daily means of live data)
    <id>/live/<YYYY-MM>.csv    measured readings (10-60 min apart), times in UTC
    G<id>/...                  the same for the groundwater well (level = ARSO's "Nivo", cm below the well top)
    VOKA-<id>/daily.csv        VOKA SNAGA's daily groundwater levels at Zalog (m above sea level), imported once
    VOKA-<id>/estimate.csv     the Zalog well estimated from the rivers, for the days after its data ends
    rain/daily.csv, forecast.csv  daily rain over the Ljubljanica and Sava catchments (Open-Meteo)

Run regularly (GitHub Actions does it every 30 minutes):

    python scripts/update.py --store store

New stations are back-filled automatically (30-day table + full daily archive).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import arso
import estimate
import rain
import voka

# The rivers the Zalog estimate is made from: Ljubljanica at Moste I and Sava at Šentjakob.
ESTIMATE_FROM = {"L": "5078", "S": "3570"}

# Zalog, Ljubljana - where the Ljubljanica flows into the Sava.
HOME = {"name": "Zalog", "lat": 46.0700, "lon": 14.6150}
# A reference day: the Zalog well's level that day is drawn on its chart as a reference line.
REFERENCE_DATE = "2023-11-06"
# Stations within this distance get their full history stored.
RADIUS_KM = 10
# Always tracked, whatever the radius: Ljubljanica at Moste I, the last gauge before Zalog.
ALWAYS_TRACK = {"5078"}
DEFAULT_STATION = "5078"

# The nearest automatic groundwater well: around Zalog, high groundwater (not the river) is what floods cellars.
# Its fixed facts come from ARSO's station sheet:
# https://meteo.arso.gov.si/uploads/probase/www/hidro/watercycle/text/sl/observation_sites/piezometers_wells/85040.pdf
GROUNDWATER = {
    "id": "G85040",
    "name": "Hrastje (0341)",
    "aquifer": "Ljubljansko polje",
    "lat": 46.06951,
    "lon": 14.56205,
    "datum": 287.40,  # m above sea level of the well top ("kota 0"); ARSO's "Nivo" is in cm relative to it
    "surface": 287.00,  # ground level at the well
    "record_high": {"value": 276.63, "date": "1973-10-02"},
    "record_low": {"value": 271.61, "date": "1989-02-24"},
}

# Groundwater at Zalog itself: JP VOKA SNAGA's piezometer P-1gl, daily since 2015.
# Hrastje, 4 km west, sits about 10 m higher. A fixed release on Zenodo (CC BY 4.0), imported once.
ZALOG_WELL = {
    "id": "VOKA-P-1gl",
    "name": "Zalog (P-1gl)",
    "operator": "JP VOKA SNAGA",
    "lat": 46.06993,
    "lon": 14.62638,
    "well_top": 268.21,
    "source": "https://zenodo.org/records/21789430",
    "license": "CC BY 4.0",
    "member": "data/ljpolje/ljpolje_P-1gl_groundwater-level_2015-2026.xlsx",
}

DIGITS = {"level": 1, "flow": 3, "temp": 1}


# --------------------------------------------------------------------------- helpers

def distance_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def fmt(value: float | None, field: str, digits: dict = DIGITS) -> str:
    if value is None:
        return ""
    s = f"{value:.{digits[field]}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def parse_iso(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)


def read_table(path: Path) -> dict[str, dict[str, str]]:
    """Read a CSV keyed by its first column."""
    if not path.exists():
        return {}
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        key = reader.fieldnames[0]
        return {row[key]: row for row in reader}


def write_table(path: Path, columns: list[str], rows: dict[str, dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for k in sorted(rows):
            w.writerow(rows[k])
    tmp.replace(path)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")


# --------------------------------------------------------------------------- store

LIVE_COLUMNS = ["time", "level", "flow", "temp"]
DAILY_COLUMNS = ["date", "level", "flow", "temp", "src"]  # src: a = ARSO archive, m = mean of live data, v = VOKA SNAGA


class StationStore:
    def __init__(self, root: Path, station_id: str, digits: dict = DIGITS):
        self.id = station_id
        self.dir = root / station_id
        self.digits = digits
        self._months: dict[str, dict] = {}
        self.touched_months: set[str] = set()
        self.touched_days: set[date] = set()

    # live -----------------------------------------------------------------
    def month(self, key: str) -> dict[str, dict[str, str]]:
        if key not in self._months:
            self._months[key] = read_table(self.dir / "live" / f"{key}.csv")
        return self._months[key]

    def add_live(self, readings: list[tuple[datetime, dict]]) -> int:
        added = 0
        for t, values in readings:
            key = iso(t)
            month = self.month(key[:7])
            is_new = key not in month
            row = month.setdefault(key, {"time": key})
            changed = is_new or any(row.get(f) != fmt(v, f, self.digits) for f, v in values.items())
            for f, v in values.items():
                row[f] = fmt(v, f, self.digits)
            if changed:
                added += 1
                self.touched_months.add(key[:7])
                self.touched_days.add(t.astimezone(arso.LOCAL_TZ).date())
        return added

    def last_reading(self) -> datetime | None:
        months = self.live_months()
        if not months:
            return None
        times = list(self.month(months[-1]))
        return parse_iso(max(times)) if times else None

    def live_months(self) -> list[str]:
        d = self.dir / "live"
        return sorted(p.stem for p in d.glob("*.csv")) if d.exists() else []

    # daily ----------------------------------------------------------------
    def daily(self) -> dict[str, dict[str, str]]:
        if not hasattr(self, "_daily"):
            self._daily = read_table(self.dir / "daily.csv")
        return self._daily

    def add_archive(self, rows: list[tuple[date, dict]], src: str = "a") -> None:
        daily = self.daily()
        for d, values in rows:
            daily[d.isoformat()] = {"date": d.isoformat(), "src": src, **{f: fmt(v, f, self.digits) for f, v in values.items()}}

    def recompute_daily_means(self) -> None:
        """Turn live readings into daily means for days the archive does not cover yet."""
        daily = self.daily()
        for day in sorted(self.touched_days):
            key = day.isoformat()
            if daily.get(key, {}).get("src") == "a":
                continue
            start = datetime(day.year, day.month, day.day, tzinfo=arso.LOCAL_TZ).astimezone(timezone.utc)
            end = (datetime(day.year, day.month, day.day, tzinfo=arso.LOCAL_TZ) + timedelta(days=1)).astimezone(timezone.utc)
            sums, counts = defaultdict(float), defaultdict(int)
            for month_key in {iso(start)[:7], iso(end)[:7]}:
                for k, row in self.month(month_key).items():
                    if iso(start) <= k < iso(end):
                        for f in arso.FIELDS:
                            if row.get(f):
                                sums[f] += float(row[f])
                                counts[f] += 1
            if counts:
                daily[key] = {"date": key, "src": "m", **{f: fmt(sums[f] / counts[f], f, self.digits) for f in counts}}

    # save -----------------------------------------------------------------
    def save(self, station: dict) -> None:
        for key in self.touched_months:
            write_table(self.dir / "live" / f"{key}.csv", LIVE_COLUMNS, self._months[key])
        if hasattr(self, "_daily"):
            write_table(self.dir / "daily.csv", DAILY_COLUMNS, self._daily)
        daily = sorted(self.daily())
        archive_days = [k for k, r in self.daily().items() if r.get("src") == "a"]
        write_json(self.dir / "meta.json", {
            "id": self.id,
            "river": station["river"],
            "place": station["place"],
            "live_months": self.live_months(),
            "daily_from": daily[0] if daily else None,
            "daily_to": daily[-1] if daily else None,
            "archive_to": max(archive_days) if archive_days else None,
            "updated": iso(datetime.now(timezone.utc)),
        })


# --------------------------------------------------------------------------- jobs

def backfill_archive(store: StationStore, station: dict, years: int | None, log, debug: bool = False) -> None:
    """Pull the validated daily archive, newest year first.

    years=None walks back until the record runs out; otherwise only the last N years.
    """
    this_year = datetime.now().year
    found, empty_streak, year = False, 0, this_year
    while year >= 1900:
        try:
            rows = arso.fetch_archive_year(station["river"], station["id"], year, log if debug else None)
        except arso.ArchiveUnavailable as e:
            # Not "no data for this year": try again on a later run.
            log(f"    archive: {e}; will try again on a later run")
            return
        except Exception as e:  # noqa: BLE001 - keep going, the archive is a bonus
            log(f"    archive {year}: {e}")
            rows = []
        if rows:
            store.add_archive(rows)
            found, empty_streak = True, 0
            log(f"    archive {year}: {len(rows)} days")
        else:
            empty_streak += 1
        year -= 1
        if years is not None and year <= this_year - years:
            break
        if (found and empty_streak >= 3) or (not found and empty_streak >= 8):
            break
        time.sleep(0.5)


def import_wayback(store: StationStore, station: dict, since: str, log) -> None:
    """Add readings from the Internet Archive's copies of the station's ARSO tables."""
    try:
        captures = arso.wayback_captures(station["id"], since)
    except Exception as e:  # noqa: BLE001 - a bonus source; never fail the run over it
        log(f"    internet archive: could not list copies ({e})")
        return
    log(f"    internet archive: {len(captures)} saved copies since {since}")
    for ts, url in captures:
        try:
            rows = arso.fetch_wayback_table(ts, url)
        except Exception as e:  # noqa: BLE001
            log(f"      {ts}: failed ({e})")
            continue
        added = store.add_live(rows)
        span = f"{rows[-1][0]:%Y-%m-%d} .. {rows[0][0]:%Y-%m-%d}" if rows else "empty"
        log(f"      {ts}: {len(rows)} readings ({span}), {added} new")
        time.sleep(1)  # be gentle with the Internet Archive


def groundwater_metres(level_cm: float) -> float:
    """ARSO's "Nivo" (cm relative to the well top) as metres above sea level."""
    return round(GROUNDWATER["datum"] + level_cm / 100, 2)


def groundwater_archive(store: StationStore, mode: str, log, debug: bool = False) -> None:
    """Add the well's validated daily means from ARSO's groundwater archive (back to 1973).

    mode: "missing" = only while the store has none yet, "recent" = the last 3 years again, "full" = all of it.
    """
    gw = GROUNDWATER
    has_archive = any(r.get("src") == "a" for r in store.daily().values())
    if mode == "missing" and has_archive:
        return
    this_year = datetime.now().year
    first = this_year - 3 if mode == "recent" and has_archive else 1950
    try:
        rows = arso.fetch_groundwater_archive(gw["aquifer"], gw["id"].lstrip("G"), first, this_year,
                                              log if debug else None)
    except Exception as e:  # noqa: BLE001 - a bonus; try again on a later run
        log(f"    archive: {e}; will try again on a later run")
        return
    # The archive gives metres above sea level; the store keeps ARSO's live unit, cm relative to the well top.
    store.add_archive([(d, {**v, "level": (v["level"] - gw["datum"]) * 100} if "level" in v else v)
                       for d, v in rows])
    log(f"    archive {first}-{this_year}: {len(rows)} days" + (f", {rows[0][0]} .. {rows[-1][0]}" if rows else ""))


def update_groundwater(root: Path, log, archive: str = "missing", debug: bool = False) -> dict:
    """Store the well's hourly readings and return its entry for stations.json. Never fails the run."""
    gw = GROUNDWATER
    log(f"{gw['id']} groundwater - {gw['name']}")
    store = StationStore(root, gw["id"])
    groundwater_archive(store, archive, log, debug)
    # ARSO sends the well's readings in batches, often a day late, so the 7-day table is the normal run.
    last = store.last_reading()
    days = 7 if last and datetime.now(timezone.utc) - last < timedelta(days=5) else 30
    try:
        table = arso.fetch_groundwater_table(gw["id"], days)
        log(f"    {days}-day table: {len(table)} readings")
        log(f"    {store.add_live(table)} new/changed readings")
    except Exception as e:  # noqa: BLE001 - the river data matters more; keep going
        log(f"    {days}-day table failed: {e}")
    store.recompute_daily_means()
    store.save({"river": "Groundwater", "place": gw["name"]})

    latest = store.last_reading()
    row = store.month(iso(latest)[:7])[iso(latest)] if latest else {}
    return {
        **{k: gw[k] for k in ("id", "name", "aquifer", "lat", "lon", "datum", "surface", "record_high", "record_low")},
        "dist_km": round(distance_km(HOME["lat"], HOME["lon"], gw["lat"], gw["lon"]), 2),
        "time": iso(latest) if latest else None,
        "level": groundwater_metres(float(row["level"])) if row.get("level") else None,
        "temp": float(row["temp"]) if row.get("temp") else None,
    }


def zalog_well(root: Path, log) -> dict | None:
    """Import VOKA SNAGA's Zalog well once, and return its entry for stations.json."""
    w = ZALOG_WELL
    store = StationStore(root, w["id"], digits={**DIGITS, "level": 2})
    if not (store.dir / "daily.csv").exists():
        log(f"{w['id']} groundwater - {w['name']}: importing from {w['source']}")
        try:
            rows = voka.fetch_well(w["member"])
        except Exception as e:  # noqa: BLE001 - try again on the next run
            log(f"    import failed: {e}")
            return None
        log(f"    {len(rows)} days, {rows[0][0]} .. {rows[-1][0]}" if rows else "    no rows")
        if not rows:
            return None
        store.add_archive([(d, {"level": v}) for d, v in rows], src="v")
        store.save({"river": "Groundwater", "place": w["name"]})
    days = [(k, float(r["level"])) for k, r in sorted(store.daily().items()) if r.get("level")]
    if not days:
        return None
    hi, lo = max(days, key=lambda x: x[1]), min(days, key=lambda x: x[1])
    ref = store.daily().get(REFERENCE_DATE, {}).get("level")
    return {
        **{k: w[k] for k in ("id", "name", "operator", "lat", "lon", "well_top", "source", "license")},
        "dist_km": round(distance_km(HOME["lat"], HOME["lon"], w["lat"], w["lon"]), 2),
        "first": days[0][0],
        "last": {"date": days[-1][0], "value": days[-1][1]},
        "highest": {"date": hi[0], "value": hi[1]},
        "lowest": {"date": lo[0], "value": lo[1]},
        "reference": {"date": REFERENCE_DATE, "value": float(ref)} if ref else None,
        "estimate": zalog_estimate(root, store, dict(days), log),
    }


def daily_values(root: Path, station_id: str, field: str) -> dict[str, float]:
    rows = read_table(root / station_id / "daily.csv")
    return {d: float(r[field]) for d, r in rows.items() if r.get(field)}


def zalog_estimate(root: Path, store: StationStore, well: dict[str, float], log) -> dict | None:
    """Estimate the Zalog well from the rivers for the days after its data ends; write estimate.csv."""
    today = datetime.now(timezone.utc).date().isoformat()
    try:
        flows = {k: daily_values(root, sid, "flow") for k, sid in ESTIMATE_FROM.items()}
        hrastje = {d: groundwater_metres(v) for d, v in daily_values(root, GROUNDWATER["id"], "level").items()}
        result = estimate.estimate(well, flows["L"], flows["S"], today, hrastje)
    except Exception as e:  # noqa: BLE001 - an estimate is a nice-to-have; never fail the run
        log(f"    estimate failed: {e}")
        result = None
    path = store.dir / "estimate.csv"
    if not result or not result["days"]:
        path.unlink(missing_ok=True)
        return None
    src = result["sources"]
    write_table(path, ["date", "level", "src"], {d: {"date": d, "level": f"{v:.2f}", "src": src[d]} for d, v in result["days"]})
    last = result["days"][-1]
    h = result["hrastje"]
    log(f"    estimate: {len(result['days'])} days, now {last[1]:.2f} m (error about ±{result['rmse']:.2f} m)"
        + (f"; {h['days']} days with Hrastje (±{h['rmse']:.2f} m), the last {h['last']}" if h else "; rivers only"))
    return {
        "from": [ESTIMATE_FROM["L"], ESTIMATE_FROM["S"]] + ([GROUNDWATER["id"]] if h and h["days"] else []),
        "hrastje": h,
        "backup": result["backup"],
        "rmse_rivers": result["rmse_rivers"],
        "first": result["days"][0][0],
        "last": {"date": last[0], "value": last[1], "src": src[last[0]]},
        "rmse": result["rmse"],
        "fit": result["fit"],
    }


# Past high water, listed on the site: days when the Ljubljanica at Moste I averaged at least EVENT_CM,
# or the Zalog well was within EVENT_BELOW_REF_M of the reference level. Days up to 5 apart are one event.
EVENT_CM = 240
EVENT_BELOW_REF_M = 0.40


def past_events(root: Path, zalog: dict | None) -> list[dict]:
    """High-water events since the record began, newest first, with the peak of each series."""
    lj = {d: float(r["level"]) for d, r in read_table(root / DEFAULT_STATION / "daily.csv").items() if r.get("level")}
    sava = {d: float(r["flow"]) for d, r in read_table(root / "3570" / "daily.csv").items() if r.get("flow")}
    well = {d: float(r["level"]) for d, r in read_table(root / ZALOG_WELL["id"] / "daily.csv").items() if r.get("level")}
    ref = (zalog or {}).get("reference") or {}
    days = sorted({d for d, v in lj.items() if v >= EVENT_CM}
                  | ({d for d, v in well.items() if v >= ref["value"] - EVENT_BELOW_REF_M} if ref else set()))
    runs: list[list[str]] = []
    for d in days:
        if runs and (date.fromisoformat(d) - date.fromisoformat(runs[-1][1])).days <= 5:
            runs[-1][1] = d
        else:
            runs.append([d, d])

    def peak(series: dict[str, float], a: str, b: str, pad: int = 2) -> dict | None:
        lo = (date.fromisoformat(a) - timedelta(days=pad)).isoformat()
        hi = (date.fromisoformat(b) + timedelta(days=pad)).isoformat()
        vals = [(v, d) for d, v in series.items() if lo <= d <= hi]
        return {"value": max(vals)[0], "date": max(vals)[1]} if vals else None

    out = []
    for a, b in reversed(runs):
        ev = {"start": a, "end": b, "ljubljanica": peak(lj, a, b), "sava_flow": peak(sava, a, b), "zalog": peak(well, a, b)}
        ev["peak"] = (ev["zalog"] or ev["ljubljanica"])["date"]
        out.append(ev)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", type=Path, default=Path("store"), help="data folder (default: ./store)")
    ap.add_argument("--archive", choices=["missing", "recent", "full"], default="missing",
                    help="daily archive: only for new stations (default), re-check last 3 years, or everything")
    ap.add_argument("--wayback", metavar="SINCE",
                    help="also import the Internet Archive's saved copies of ARSO's station tables since SINCE "
                         "(YYYY or YYYYMMDD), to fill gaps before live recording began")
    ap.add_argument("--debug", action="store_true", help="print samples of the raw ARSO responses")
    args = ap.parse_args()
    log = lambda *a: print(*a, flush=True)  # noqa: E731

    raw = arso.fetch(arso.XML_URL)
    if args.debug:
        log("--- XML sample ---\n" + arso.decode(raw)[:1500] + "\n---")
    stations = arso.parse_latest_xml(raw)
    if not stations:
        log("No stations in the ARSO XML - format change?")
        return 1
    log(f"{len(stations)} stations in the latest ARSO data")

    for st in stations:
        st["dist_km"] = (
            round(distance_km(HOME["lat"], HOME["lon"], st["lat"], st["lon"]), 2)
            if st["lat"] is not None and st["lon"] is not None else None
        )
        st["tracked"] = st["id"] in ALWAYS_TRACK or (st["dist_km"] is not None and st["dist_km"] <= RADIUS_KM)
    stations.sort(key=lambda s: (s["dist_km"] is None, s["dist_km"] or 0))

    failures = 0
    for st in (s for s in stations if s["tracked"]):
        log(f"{st['id']} {st['river']} - {st['place']} ({st['dist_km']} km)")
        store = StationStore(args.store, st["id"])
        needs_archive = not (store.dir / "daily.csv").exists()

        readings = []
        if st["time"] and st["values"]:
            readings.append((st["time"], st["values"]))
        # The 1-day table covers a normal run; after a gap (or for a new station) take 30 days.
        last = store.last_reading()
        days = 1 if last and datetime.now(timezone.utc) - last < timedelta(hours=20) else 30
        try:
            table = arso.fetch_station_table(st["id"], days)
            if args.debug and table:
                log(f"    table sample: {table[0]} ... {table[-1]}")
            readings += table
            log(f"    {days}-day table: {len(table)} readings")
        except Exception as e:  # noqa: BLE001
            failures += 1
            log(f"    {days}-day table failed: {e}")
        log(f"    {store.add_live(readings)} new/changed readings")

        if args.wayback:
            import_wayback(store, st, args.wayback, log)

        if needs_archive or args.archive != "missing":
            backfill_archive(store, st, {"missing": None, "full": None, "recent": 3}[args.archive], log, args.debug)
        store.recompute_daily_means()
        store.save(st)

    groundwater = update_groundwater(args.store, log, args.archive, args.debug)
    zalog = zalog_well(args.store, log)
    rainfall = rain.update(args.store, log, datetime.now(ZoneInfo("Europe/Ljubljana")).date())

    write_json(args.store / "stations.json", {
        "generated": iso(datetime.now(timezone.utc)),
        "home": HOME,
        "default": DEFAULT_STATION,
        "radius_km": RADIUS_KM,
        "events": past_events(args.store, zalog),
        "groundwater": groundwater,
        "groundwater_zalog": zalog,
        "rain": rainfall,
        "stations": [
            {
                "id": s["id"],
                "river": s["river"],
                "place": s["place"],
                "lat": s["lat"],
                "lon": s["lon"],
                "dist_km": s["dist_km"],
                "tracked": s["tracked"],
                "time": iso(s["time"]) if s["time"] else None,
                **{f: s["values"].get(f) for f in arso.FIELDS},
                **s["classes"],
                **({"thresholds": s["thresholds"]} if s["thresholds"] else {}),
            }
            for s in stations
        ],
    })
    tracked = sum(s["tracked"] for s in stations)
    log(f"Done: {tracked} tracked stations, {failures} table failures")
    # Fail only if every station table failed (ARSO down or format changed).
    return 1 if tracked and failures == tracked else 0


if __name__ == "__main__":
    sys.exit(main())
