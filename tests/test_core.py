"""Tests for astro_mcp.core. Network is mocked; no live queries."""
import pytest

from astro_mcp import core


# ------------------------------------------------------------ ADQL build
def test_gaia_adql_basic():
    adql = core.build_gaia_cone_adql(10.68, 41.27, 0.5)
    assert "gaiadr3.gaia_source" in adql
    assert "CIRCLE('ICRS', 10.68000000, 41.27000000, 0.50000000)" in adql
    assert "TOP 100" in adql


def test_gaia_adql_mag_limit_and_clamp():
    adql = core.build_gaia_cone_adql(0.0, 0.0, 1.0, max_mag=15.0, limit=99999)
    assert "phot_g_mean_mag < 15.000" in adql
    assert "TOP 5000" in adql


@pytest.mark.parametrize("ra,dec,r", [(-1, 0, 1), (360, 0, 1), (0, 91, 1),
                                      (0, 0, 0), (0, 0, 6)])
def test_gaia_adql_invalid(ra, dec, r):
    with pytest.raises(ValueError):
        core.build_gaia_cone_adql(ra, dec, r)


def test_simbad_adql_escapes_quotes():
    adql = core.build_simbad_adql("O'Brien")
    assert "O''Brien" in adql
    with pytest.raises(ValueError):
        core.build_simbad_adql("   ")


# --------------------------------------------------------- mocked queries
GAIA_CSV = (
    "source_id,ra,dec,parallax,parallax_error,pmra,pmdec,"
    "phot_g_mean_mag,bp_rp,radial_velocity\n"
    "123,10.6801,41.2701,0.05,0.02,-1.2,0.3,15.4,1.1,-300.0\n"
    "124,10.6900,41.2800,,,,,17.2,,\n"
)


def test_gaia_cone_search_mocked(monkeypatch):
    seen = {}

    def fake_fetch(url, params, timeout=60.0):
        seen["url"], seen["params"] = url, params
        import csv, io
        return list(csv.DictReader(io.StringIO(GAIA_CSV)))

    monkeypatch.setattr(core, "_fetch_csv", fake_fetch)
    out = core.gaia_cone_search(10.68, 41.27, radius_arcmin=30, limit=10)
    assert seen["url"] == core.ESA_TAP_SYNC
    assert out["count"] == 2
    first = out["stars"][0]
    assert first["source_id"] == "123"
    assert first["g_mag"] == pytest.approx(15.4)
    assert first["radial_velocity_km_s"] == pytest.approx(-300.0)
    assert out["stars"][1]["parallax_mas"] is None  # empty cell -> None


SIMBAD_CSV = (
    "main_id,ra,dec,otype,sp_type,rvz_radvel,plx_value,galdim_majaxis\n"
    "M  31,10.684708,41.26875,G,, -300.0,,190.0\n"
)


def test_simbad_lookup_mocked(monkeypatch):
    def fake_fetch(url, params, timeout=60.0):
        assert url == core.SIMBAD_TAP_SYNC
        import csv, io
        return list(csv.DictReader(io.StringIO(SIMBAD_CSV)))

    monkeypatch.setattr(core, "_fetch_csv", fake_fetch)
    out = core.simbad_lookup("M31")
    assert out["count"] == 1
    obj = out["objects"][0]
    assert obj["main_id"] == "M  31"
    assert obj["ra_deg"] == pytest.approx(10.684708)
    assert obj["object_type"] == "G"


# ------------------------------------------------------------ crossmatch
def test_crossmatch_basic():
    a = [{"ra_deg": 10.0, "dec_deg": 20.0, "id": "a1"},
         {"ra_deg": 30.0, "dec_deg": -10.0, "id": "a2"}]
    b = [{"ra_deg": 10.0 + 0.5 / 3600, "dec_deg": 20.0, "id": "b1"},
         {"ra_deg": 80.0, "dec_deg": 0.0, "id": "b2"}]
    out = core.catalog_crossmatch(a, b, radius_arcsec=1.0)
    assert out["matched"] == 1
    assert out["unmatched_a"] == 1 and out["unmatched_b"] == 1
    m = out["matches"][0]
    assert m["a"]["id"] == "a1" and m["b"]["id"] == "b1"
    # 0.5 arcsec in RA at dec=20 -> ~0.47 arcsec on sky
    assert 0.4 < m["separation_arcsec"] < 0.55


def test_crossmatch_nearest_and_unique():
    a = [{"ra_deg": 10.0, "dec_deg": 0.0}, {"ra_deg": 10.0, "dec_deg": 0.0}]
    b = [{"ra_deg": 10.0 + 0.2 / 3600, "dec_deg": 0.0},
         {"ra_deg": 10.0 + 0.8 / 3600, "dec_deg": 0.0}]
    out = core.catalog_crossmatch(a, b, radius_arcsec=1.0)
    assert out["matched"] == 2
    seps = sorted(m["separation_arcsec"] for m in out["matches"])
    assert seps[0] == pytest.approx(0.2, abs=0.01)


def test_crossmatch_validation():
    with pytest.raises(ValueError):
        core.catalog_crossmatch([{"ra_deg": 1.0}], [], 1.0)
    with pytest.raises(ValueError):
        core.catalog_crossmatch([], [], 0.0)
    out = core.catalog_crossmatch([], [], 1.0)
    assert out["matched"] == 0


def test_angular_sep():
    assert core._angular_sep_arcsec(0, 0, 0, 1 / 3600) == pytest.approx(1.0, abs=1e-6)
    assert core._angular_sep_arcsec(0, 0, 180, 0) == pytest.approx(648000, rel=1e-9)


# ----------------------------------------------------------------- orbit
def test_orbit_actions_requires_positive_distance():
    with pytest.raises(ValueError):
        core.orbit_actions(0, 0, -1, 0, 0, 0)


def test_orbit_actions_sun_like():
    pytest.importorskip("galpy")
    pytest.importorskip("astropy")
    # A star near the Sun on a near-circular orbit: Lz should be large
    # and positive (prograde), Jr/Jz small, energy negative (bound).
    out = core.orbit_actions(ra_deg=266.4, dec_deg=-29.0, distance_kpc=0.1,
                             pmra_mas_yr=-2.0, pmdec_mas_yr=-5.0,
                             radial_velocity_km_s=0.0)
    assert out["potential"] == "MWPotential2014"
    assert out["lz_kpc_km_s"] > 1000
    assert out["energy_km2_s2"] < 0
    assert 0 <= out["eccentricity"] < 0.5
    assert out["rperi_kpc"] < out["rap_kpc"]
