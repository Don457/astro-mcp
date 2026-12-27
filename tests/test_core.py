"""Tests for astro_data_mcp.core. Network is mocked; no live queries."""
import pytest

from astro_data_mcp import core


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


# ------------------------------------------------------- gaia source id
def test_gaia_source_adql():
    adql = core.build_gaia_source_adql("5853498713190525696")
    assert "WHERE source_id = 5853498713190525696" in adql
    assert core.build_gaia_source_adql(123).endswith("source_id = 123")
    for bad in ("", "abc", "12.5", "-3", "0", "1 OR 1=1"):
        with pytest.raises(ValueError):
            core.build_gaia_source_adql(bad)


def test_gaia_source_lookup_mocked(monkeypatch):
    def fake_fetch(url, params, timeout=60.0):
        assert url == core.ESA_TAP_SYNC
        assert "source_id = 123" in params["QUERY"]
        import csv, io
        return list(csv.DictReader(io.StringIO(GAIA_CSV)))[:1]

    monkeypatch.setattr(core, "_fetch_csv", fake_fetch)
    out = core.gaia_source_lookup("123")
    assert out["found"] is True
    assert out["star"]["source_id"] == "123"
    assert out["star"]["g_mag"] == pytest.approx(15.4)


def test_gaia_source_lookup_not_found(monkeypatch):
    monkeypatch.setattr(core, "_fetch_csv", lambda *a, **k: [])
    out = core.gaia_source_lookup(999)
    assert out["found"] is False and out["star"] is None


# ------------------------------------------------------------ cosmology
def test_redshift_distance_zero():
    out = core.redshift_distance(0.0)
    assert out["comoving_los_mpc"] == 0.0
    assert out["luminosity_distance_mpc"] == 0.0
    assert out["lookback_time_gyr"] == 0.0
    assert out["distance_modulus_mag"] is None
    assert out["omega_k"] == pytest.approx(0.0)


def test_redshift_distance_z1_planck_like():
    # Planck-like cosmology: z=1 -> comoving ~3.4 Gpc, lookback ~7.9 Gyr.
    out = core.redshift_distance(1.0)
    assert out["comoving_los_mpc"] == pytest.approx(3400, rel=0.03)
    assert out["luminosity_distance_mpc"] == pytest.approx(
        2 * out["comoving_transverse_mpc"], rel=1e-9)
    assert out["angular_diameter_distance_mpc"] == pytest.approx(
        out["comoving_transverse_mpc"] / 2, rel=1e-9)
    assert out["lookback_time_gyr"] == pytest.approx(7.9, rel=0.03)
    assert out["distance_modulus_mag"] == pytest.approx(44.16, abs=0.1)
    assert out["kpc_per_arcsec"] == pytest.approx(8.2, rel=0.05)


def test_redshift_distance_low_z_hubble_law():
    # At low z, luminosity distance ~ cz/H0 (within a few per cent).
    out = core.redshift_distance(0.01, h0=70.0)
    assert out["luminosity_distance_mpc"] == pytest.approx(
        299792.458 * 0.01 / 70.0, rel=0.02)


def test_redshift_distance_custom_cosmology():
    eds = core.redshift_distance(1.0, omega_m=1.0, omega_lambda=0.0)
    lcdm = core.redshift_distance(1.0)
    # Einstein-de Sitter distances are smaller than LambdaCDM at z=1.
    assert eds["comoving_los_mpc"] < lcdm["comoving_los_mpc"]
    assert eds["omega_k"] == pytest.approx(0.0)
    # Analytic EdS comoving distance: 2 c/H0 (1 - 1/sqrt(1+z)).
    import math
    expect = 2 * 299792.458 / 67.4 * (1 - 1 / math.sqrt(2))
    assert eds["comoving_los_mpc"] == pytest.approx(expect, rel=1e-6)


def test_redshift_distance_validation():
    for kwargs in ({"redshift": -0.1}, {"redshift": 21},
                   {"redshift": 1, "h0": 0},
                   {"redshift": 1, "omega_m": 0},
                   {"redshift": 1, "omega_lambda": -0.5}):
        with pytest.raises(ValueError):
            core.redshift_distance(**kwargs)


# --------------------------------------------------------------- VizieR
def test_vizier_adql_basic():
    adql = core.build_vizier_cone_adql("II/246/out", 10.68, 41.27, 0.25)
    assert 'FROM "II/246/out"' in adql
    assert "POINT('ICRS', RAJ2000, DEJ2000)" in adql
    assert "CIRCLE('ICRS', 10.68000000, 41.27000000, 0.25000000)" in adql
    assert "TOP 100" in adql


def test_vizier_adql_custom_columns_and_clamp():
    adql = core.build_vizier_cone_adql("I/355/gaiadr3", 0, 0, 1.0,
                                       limit=99999, ra_column="RA_ICRS",
                                       dec_column="DE_ICRS")
    assert "TOP 5000" in adql
    assert "RA_ICRS" in adql and "DE_ICRS" in adql


@pytest.mark.parametrize("catalog", ["", "II/246/out; DROP TABLE x",
                                     'a"b', "has space", "../etc"])
def test_vizier_adql_bad_catalog(catalog):
    with pytest.raises(ValueError):
        core.build_vizier_cone_adql(catalog, 0, 0, 1.0)


def test_vizier_adql_bad_column_and_position():
    with pytest.raises(ValueError):
        core.build_vizier_cone_adql("II/246/out", 0, 0, 1.0,
                                    ra_column="RA); DROP")
    with pytest.raises(ValueError):
        core.build_vizier_cone_adql("II/246/out", 360, 0, 1.0)
    with pytest.raises(ValueError):
        core.build_vizier_cone_adql("II/246/out", 0, 0, 6.0)


VIZIER_CSV = (
    "RAJ2000,DEJ2000,Jmag,Name\n"
    "10.6801,41.2701,14.2,src1\n"
    "10.6900,41.2800,,src2\n"
)


def test_vizier_search_mocked(monkeypatch):
    seen = {}

    def fake_fetch(url, params, timeout=60.0):
        seen["url"], seen["params"] = url, params
        import csv, io
        return list(csv.DictReader(io.StringIO(VIZIER_CSV)))

    monkeypatch.setattr(core, "_fetch_csv", fake_fetch)
    out = core.vizier_catalog_search("II/246/out", 10.68, 41.27,
                                     radius_arcmin=15, limit=10)
    assert seen["url"] == core.VIZIER_TAP_SYNC
    assert out["catalog"] == "II/246/out" and out["count"] == 2
    assert out["rows"][0]["Jmag"] == pytest.approx(14.2)
    assert out["rows"][0]["Name"] == "src1"
    assert out["rows"][1]["Jmag"] is None


# ----------------------------------------------------------- coordinates
def test_coord_galactic_centre_and_pole():
    gc = core.coordinate_convert(266.405, -28.936)
    assert gc["lon_deg"] == pytest.approx(0.0, abs=0.01)
    assert gc["lat_deg"] == pytest.approx(0.0, abs=0.01)
    ngp = core.coordinate_convert(192.859508, 27.128336)
    assert ngp["lat_deg"] == pytest.approx(90.0, abs=0.01)


def test_coord_galactic_to_equatorial_sexagesimal():
    out = core.coordinate_convert(0.0, 0.0, "galactic", "equatorial")
    assert out["lon_deg"] == pytest.approx(266.405, abs=0.01)
    assert out["lat_deg"] == pytest.approx(-28.936, abs=0.01)
    assert out["ra_hms"].startswith("17h45m")
    assert out["dec_dms"].startswith("-28d56m")


def test_coord_ecliptic_reference_points():
    vernal = core.coordinate_convert(0.0, 0.0, "equatorial", "ecliptic")
    assert vernal["lon_deg"] == pytest.approx(0.0, abs=1e-9)
    assert vernal["lat_deg"] == pytest.approx(0.0, abs=1e-9)
    solstice = core.coordinate_convert(90.0, 23.4392911,
                                       "equatorial", "ecliptic")
    assert solstice["lon_deg"] == pytest.approx(90.0, abs=1e-6)
    assert solstice["lat_deg"] == pytest.approx(0.0, abs=1e-6)
    back = core.coordinate_convert(90.0, 0.0, "ecliptic", "equatorial")
    assert back["lat_deg"] == pytest.approx(23.4392911, abs=1e-6)


@pytest.mark.parametrize("src,dst", [("equatorial", "galactic"),
                                     ("galactic", "ecliptic"),
                                     ("ecliptic", "equatorial")])
def test_coord_roundtrip(src, dst):
    fwd = core.coordinate_convert(123.4, -45.6, src, dst)
    back = core.coordinate_convert(fwd["lon_deg"], fwd["lat_deg"], dst, src)
    assert back["lon_deg"] == pytest.approx(123.4, abs=1e-9)
    assert back["lat_deg"] == pytest.approx(-45.6, abs=1e-9)


def test_coord_aliases_and_validation():
    out = core.coordinate_convert(10.0, 20.0, "ICRS", "gal")
    assert out["from_frame"] == "equatorial" and out["to_frame"] == "galactic"
    same = core.coordinate_convert(370.0, 10.0, "equatorial", "equatorial")
    assert same["lon_deg"] == pytest.approx(10.0)
    with pytest.raises(ValueError):
        core.coordinate_convert(0, 0, "horizontal", "galactic")
    with pytest.raises(ValueError):
        core.coordinate_convert(0, 91, "equatorial", "galactic")
