"""Offline tests. The published TGAS / 2MASS example is credited in README."""
import math
import random
import unittest

from astro_data_mcp.matching import audit_crossmatch as match


def star(ra, dec=0., **kwargs):
    return dict(ra_deg=ra, dec_deg=dec, **kwargs)


class TestMatching(unittest.TestCase):
    def test_astropy_example(self):
        # https://docs.astropy.org/en/stable/coordinates/apply_space_motion.html
        a = [star(66.44280212823296, -69.99366255906372,
                  pmra_mas_yr=144.91354358297048, pmdec_mas_yr=5.445648092997134)]
        b = [star(x, y) for x, y in zip(
            [66.421970, 66.433522, 66.420565, 66.485069, 66.467929, 66.440815, 66.440454],
            [-70.003723, -69.990768, -69.992256, -69.994881, -69.994926, -69.993614, -69.990837])]
        self.assertEqual(match(a, b)["counts"]["unmatched"], 1)
        out = match(a, b, 1., 2015., 1998.810406173287, 1998.810406173287)
        self.assertEqual(out["counts"]["unique"], 1)
        candidate = out["decisions"][0]["candidates"][0]
        self.assertEqual(candidate["b_index"], 5)
        self.assertAlmostEqual(candidate["separation_arcsec"], .2818, delta=.0001)
        self.assertGreater(candidate["raw_arcsec"], 2.)

    def test_contested_match(self):
        a = [star(1), star(1.0001)]
        for rows in (a, a[::-1]):
            result = match(rows, [star(1)])
            self.assertEqual(result["counts"]["ambiguous"], 2)
            self.assertEqual(result["decisions"][0]["candidates"][0]["competing_a"], 1)

    def test_hidden_competitor(self):
        rows = match([star(0), star(.0004)], [star(0), star(.0002)],
                     max_candidates=1)["decisions"]
        self.assertTrue(rows[0]["truncated"])
        self.assertEqual(rows[0]["candidate_count"], 2)
        self.assertEqual(rows[1]["status"], "ambiguous")

    def test_wrap_pole_boundary(self):
        for a, b in [(star(359.9999), star(.0001)), (star(90, 90), star(270, 90)),
                     (star(0), star(0, 1/3600))]:
            self.assertEqual(match([a], [b])["counts"]["unique"], 1)

    def test_missing_motion(self):
        with self.assertRaisesRegex(ValueError, "pmra"):
            match([star(0)], [], 1, 2016, 2000, 2000)

    def test_reference_epoch_override(self):
        a = [star(0, ref_epoch=2000)]
        self.assertEqual(match(a, [star(0)], 1, 2016, 2000, 2000)["counts"]["unique"], 1)
        with self.assertRaises(ValueError):
            match(a, [])

    def test_invalid(self):
        for value in (math.inf, math.nan, -2, 360, True, "10"):
            with self.assertRaises(ValueError):
                match([star(value)], [])
        for kwargs in ({"max_candidates": 0}, {"radius_arcsec": 0}, {"epoch_a": 2015}):
            with self.assertRaises(ValueError):
                match([], [], **kwargs)

    def test_empty(self):
        self.assertEqual(match([], [star(0)])["b_without_candidates"], 1)
        self.assertEqual(match([star(0)], [])["counts"]["unmatched"], 1)

    def test_against_unit_vector_oracle(self):
        rng = random.Random(43)
        def sample():
            return [star(rng.uniform(0, .002), rng.uniform(-.001,.001)) for _ in range(30)]
        def xyz(row):
            a, d = map(math.radians, (row["ra_deg"], row["dec_deg"]))
            return math.cos(a)*math.cos(d), math.sin(a)*math.cos(d), math.sin(d)
        a, b = sample(), sample()
        limit = 2*math.sin(math.radians(1/3600)/2)
        for row in match(a, b)["decisions"]:
            count = sum(math.dist(xyz(a[row["a_index"]]), xyz(q)) <= limit for q in b)
            self.assertEqual(count, row["candidate_count"])


    def test_optional_astropy_reference(self):
        try:
            import numpy as np
            from astropy.coordinates import SkyCoord
            from astropy.time import Time
            import astropy.units as u
        except ImportError:
            self.skipTest("Install Astropy for the independent propagation check")
        rng = np.random.default_rng(56)
        ra, dec, x, y = [rng.uniform(l, h, 1000) for l, h in [(0, 360), (-89.999, 89.999), (-1000, 1000), (-1000, 1000)]]
        a = SkyCoord(ra * u.deg, dec * u.deg, pm_ra_cosdec=x * u.mas / u.yr, pm_dec=y * u.mas / u.yr, distance=100 * u.pc, radial_velocity=0 * u.km / u.s, obstime=Time(2016.0, format='jyear', scale='tcb'))
        b = a.apply_space_motion(Time(2000.0, format='jyear', scale='tcb'))
        aa = [dict(ra_deg=float(r), dec_deg=float(d), pmra_mas_yr=float(i), pmdec_mas_yr=float(j)) for r, d, i, j in zip(ra, dec, x, y)]
        bb = [dict(ra_deg=float(c.ra.deg), dec_deg=float(c.dec.deg)) for c in b]
        result = match(aa, bb, 1, 2016, 2000, 2000)
        self.assertEqual(result["counts"]["unique"], 1000)
        for row in result["decisions"]:
            self.assertEqual(row["a_index"], row["candidates"][0]["b_index"])
            self.assertLess(row["candidates"][0]["separation_arcsec"], .0001)


if __name__ == "__main__":
    unittest.main()
