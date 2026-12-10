"""Tests for the Zalog groundwater estimate. Run: python -m unittest discover tests"""

import math
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import estimate  # noqa: E402


def days(n, start="2015-01-01"):
    a = date.fromisoformat(start)
    return [(a + timedelta(days=i)).isoformat() for i in range(n)]


class EstimateTests(unittest.TestCase):
    def test_solve(self):
        self.assertEqual([round(v, 9) for v in estimate.solve([[0, 2], [3, 1]], [4, 5])], [1, 2])

    def test_fit_recovers_known_coefficients(self):
        xs = [[1.0, i, (i * 7) % 11] for i in range(50)]
        ys = [3 + 0.5 * a - 2 * b for _, a, b in xs]
        self.assertEqual([round(c, 6) for c in estimate.fit(xs, ys)], [3, 0.5, -2])

    def test_interpolated_bridges_gaps_only_between_known_days(self):
        d = days(6)
        self.assertEqual(estimate.interpolated({d[1]: 10.0, d[4]: 40.0}, d), {d[1]: 10.0, d[2]: 20.0, d[3]: 30.0, d[4]: 40.0})

    def test_estimate_skips_days_without_river_readings(self):
        span = days(8 * 365)
        lj = {d: 50 + 40 * math.sin(i / 58) for i, d in enumerate(span)}
        sava = {d: 200 + 150 * math.cos(i / 41) for i, d in enumerate(span) if not span[-40] <= d < span[-20]}
        well = {d: 263 + 0.01 * lj[d] for d in span[200:-60]}
        r = estimate.estimate(well, lj, sava, today=span[-1])
        shown = [d for d, _ in r["days"]]
        self.assertEqual(shown, span[-60:-40] + span[-20:])

    def test_smoothed_carries_over_gaps(self):
        d = days(4)
        out = estimate.smoothed({d[0]: 0.0, d[1]: 10.0}, d, 2)
        self.assertEqual(out, {d[0]: 0.0, d[1]: 5.0, d[2]: 5.0, d[3]: 5.0})  # a gap holds the average

    def test_estimate_follows_the_rivers_after_the_well_ends(self):
        # Synthetic rivers with a yearly cycle and floods; the well is a known mix of them.
        span = days(8 * 365)
        lj = {d: 50 + 40 * math.sin(i / 58) + (200 if i % 97 < 3 else 0) for i, d in enumerate(span)}
        sava = {d: 200 + 150 * math.cos(i / 41) for i, d in enumerate(span)}
        rows = estimate.feature_rows({"L": lj, "S": sava}, span)
        truth = {d: 263 + 0.004 * x[2] + 0.003 * x[4] + 0.002 * x[7] for d, x in rows.items()}
        well_end = span[-60]
        well = {d: v for d, v in truth.items() if d <= well_end and d >= span[estimate.WARMUP_DAYS]}

        r = estimate.estimate(well, lj, sava, today=span[-1])
        self.assertEqual(r["days"][0][0], span[-59])
        self.assertEqual(r["days"][-1][0], span[-1])
        self.assertEqual(len(r["days"]), 59)
        self.assertLess(r["rmse"], 0.02)
        for d, v in r["days"]:
            self.assertAlmostEqual(v, truth[d], delta=0.02)

    def test_too_little_well_data(self):
        span = days(400)
        lj = {d: 50.0 + i % 9 for i, d in enumerate(span)}
        self.assertIsNone(estimate.estimate({span[-1]: 263.0}, lj, lj, span[-1]))
        self.assertIsNone(estimate.estimate({}, lj, lj, span[-1]))



class HrastjeTests(unittest.TestCase):
    def setUp(self):
        span = days(8 * 365)
        self.span = span
        self.lj = {d: 50 + 40 * math.sin(i / 58) for i, d in enumerate(span)}
        self.sava = {d: 200 + 150 * math.cos(i / 41) + 60 * math.sin(i / 9.3) + (i * 37) % 23 for i, d in enumerate(span)}
        # Groundwater with its own slow swing the rivers do not explain; Zalog follows it 10 m lower.
        self.h = {d: 274 + 0.5 * math.sin(i / 300) + 0.002 * self.lj[d] for i, d in enumerate(span)}
        self.well = {d: self.h[d] - 10 for d in span[200:-60]}

    def test_hrastje_makes_the_estimate_closer(self):
        rivers = estimate.estimate(self.well, self.lj, self.sava, today=self.span[-1])
        both = estimate.estimate(self.well, self.lj, self.sava, today=self.span[-1], hrastje=self.h)
        self.assertLess(both["hrastje"]["rmse"], rivers["rmse"] / 3)
        self.assertEqual(both["rmse"], both["hrastje"]["rmse"])
        self.assertEqual(both["hrastje"]["days"], 60)
        truth = self.h[self.span[-1]] - 10
        self.assertLess(abs(both["days"][-1][1] - truth), 0.02)

    def test_after_hrastje_ends_the_correction_fades(self):
        h = {d: v for d, v in self.h.items() if d <= self.span[-31]}
        r = estimate.estimate(self.well, self.lj, self.sava, today=self.span[-1], hrastje=h)
        rivers = dict(estimate.estimate(self.well, self.lj, self.sava, today=self.span[-1])["days"])
        est = dict(r["days"])
        gap = lambda d: abs(est[d] - rivers[d])  # noqa: E731
        self.assertEqual(r["hrastje"]["last"], self.span[-31])
        self.assertGreater(gap(self.span[-30]), gap(self.span[-1]) * 10)  # no jump, then back to the rivers
        self.assertEqual(r["rmse"], r["rmse_rivers"])  # the newest day no longer leans on Hrastje

    def test_backup_fills_days_without_the_ljubljanica(self):
        lj = {d: v for d, v in self.lj.items() if not self.span[-20] <= d < self.span[-10]}
        r = estimate.estimate(self.well, lj, self.sava, today=self.span[-1], hrastje=self.h)
        est, src = dict(r["days"]), r["sources"]
        self.assertEqual([d for d in self.span[-20:-10] if src.get(d) == "s"], self.span[-20:-10])
        self.assertEqual(src[self.span[-1]], "h")
        truth = self.h[self.span[-15]] - 10
        self.assertLess(abs(est[self.span[-15]] - truth), 0.05)
        self.assertEqual(r["backup"]["days"], 10)

    def test_no_backup_without_the_sava(self):
        lj = {d: v for d, v in self.lj.items() if d < self.span[-20]}
        sava = {d: v for d, v in self.sava.items() if d < self.span[-20]}
        r = estimate.estimate(self.well, lj, sava, today=self.span[-1], hrastje=self.h)
        self.assertEqual(r["days"][-1][0], self.span[-21])

    def test_short_hrastje_record_is_ignored(self):
        h = {d: v for d, v in self.h.items() if d >= self.span[-400]}
        r = estimate.estimate(self.well, self.lj, self.sava, today=self.span[-1], hrastje=h)
        self.assertIsNone(r["hrastje"])


if __name__ == "__main__":
    unittest.main()
