"""Boundary and regression tests. Network is mocked; no live queries."""
import math
import re
from pathlib import Path

import pytest

from astro_data_mcp import core

NAN = float("nan")
INF = float("inf")


# ------------------------------------------------------- empty results
def test_gaia_cone_search_empty_result(monkeypatch):
    monkeypatch.setattr(core, "_fetch_csv", lambda *a, **k: [])
    out = core.gaia_cone_search(10.0, 20.0, radius_arcmin=5)
    assert out["count"] == 0 and out["stars"] == []
    assert "gaiadr3.gaia_source" in out["adql"]


def test_simbad_lookup_empty_result(monkeypatch):
    monkeypatch.setattr(core, "_fetch_csv", lambda *a, **k: [])
    out = core.simbad_lookup("No Such Object XYZ")
    assert out["count"] == 0 and out["objects"] == []


def test_vizier_search_empty_and_nonfinite_cells(monkeypatch):
    rows = [{"RAJ2000": "10.0", "DEJ2000": "20.0", "Jmag": "NaN",
             "Hmag": "inf", "Name": "src"}]
    monkeypatch.setattr(core, "_fetch_csv", lambda *a, **k: rows)
    out = core.vizier_catalog_search("II/246/out", 10.0, 20.0)
    assert out["rows"][0]["Jmag"] is None
    assert out["rows"][0]["Hmag"] is None
    assert out["rows"][0]["Name"] == "src"
    monkeypatch.setattr(core, "_fetch_csv", lambda *a, **k: [])
    assert core.vizier_catalog_search("II/246/out", 10.0, 20.0)["count"] == 0


# ------------------------------------------------- radius / coordinate caps
def test_gaia_radius_arcmin_cap():
    # 300 arcmin == the 5-degree cap: allowed. Anything above: rejected
    # before any network call.
    adql = core.build_gaia_cone_adql(0.0, 0.0, 300 / 60.0)
    assert "5.00000000" in adql
    with pytest.raises(ValueError):
        core.gaia_cone_search(0.0, 0.0, radius_arcmin=301)
    with pytest.raises(ValueError):
        core.gaia_cone_search(0.0, 0.0, radius_arcmin=0)
    with pytest.raises(ValueError):
        core.gaia_cone_search(0.0, 0.0, radius_arcmin=-10)


@pytest.mark.parametrize("ra,dec", [(0.0, 90.0), (0.0, -90.0),
                                    (359.999999, 0.0), (0.0, 0.0)])
def test_gaia_coordinate_extremes_ok(ra, dec):
    assert "CIRCLE" in core.build_gaia_cone_adql(ra, dec, 0.1)


@pytest.mark.parametrize("ra,dec", [(360.0, 0.0), (-0.1, 0.0),
                                    (0.0, 90.0001), (0.0, -90.0001),
                                    (NAN, 0.0), (0.0, NAN), (INF, 0.0)])
def test_gaia_coordinate_out_of_bounds(ra, dec):
    with pytest.raises(ValueError):
        core.build_gaia_cone_adql(ra, dec, 0.1)


def test_gaia_limit_clamped_below_one():
    assert "TOP 1 " in core.build_gaia_cone_adql(0, 0, 1, limit=0)
    assert "TOP 1 " in core.build_gaia_cone_adql(0, 0, 1, limit=-50)


@pytest.mark.parametrize("bad_mag", [NAN, INF, -INF])
def test_gaia_max_mag_must_be_finite(bad_mag):
    # Regression: NaN used to be formatted straight into the ADQL.
    with pytest.raises(ValueError):
        core.build_gaia_cone_adql(0, 0, 1, max_mag=bad_mag)


def test_gaia_source_id_rejects_non_ascii_digits():
    with pytest.raises(ValueError):
        core.build_gaia_source_adql("²")  # isdigit() is True for this
    assert core.build_gaia_source_adql(" 00123 ").endswith("source_id = 123")


def test_simbad_name_control_characters():
    with pytest.raises(ValueError):
        core.build_simbad_adql("M31\nOR 1=1")


# ------------------------------------------------------------ crossmatch
def test_crossmatch_no_matches_at_all():
    a = [{"ra_deg": 10.0, "dec_deg": 20.0}, {"ra_deg": 11.0, "dec_deg": 21.0}]
    b = [{"ra_deg": 100.0, "dec_deg": -30.0}]
    out = core.catalog_crossmatch(a, b, radius_arcsec=5.0)
    assert out["matched"] == 0 and out["matches"] == []
    assert out["unmatched_a"] == 2 and out["unmatched_b"] == 1


def test_crossmatch_one_side_empty():
    out = core.catalog_crossmatch([{"ra_deg": 1.0, "dec_deg": 2.0}], [], 1.0)
    assert out["matched"] == 0 and out["unmatched_a"] == 1
    out = core.catalog_crossmatch([], [{"ra_deg": 1.0, "dec_deg": 2.0}], 1.0)
    assert out["matched"] == 0 and out["unmatched_b"] == 1


def test_crossmatch_greedy_earlier_a_wins_competition():
    # Both a entries are within radius of the single b entry; the
    # earlier (farther) a entry wins because matching is greedy in
    # catalog_a order. Pinned here so the behaviour is explicit.
    b = [{"ra_deg": 10.0, "dec_deg": 0.0, "id": "b"}]
    a = [{"ra_deg": 10.0 + 0.9 / 3600, "dec_deg": 0.0, "id": "far-first"},
         {"ra_deg": 10.0 + 0.1 / 3600, "dec_deg": 0.0, "id": "near-second"}]
    out = core.catalog_crossmatch(a, b, radius_arcsec=1.0)
    assert out["matched"] == 1
    assert out["matches"][0]["a"]["id"] == "far-first"
    assert out["unmatched_a"] == 1


def test_crossmatch_tolerance_boundary_is_inclusive():
    a = [{"ra_deg": 10.0, "dec_deg": 20.0}]
    b = [{"ra_deg": 10.0, "dec_deg": 20.0 + 2.0 / 3600}]
    exact_sep = core._angular_sep_arcsec(10.0, 20.0, 10.0, 20.0 + 2.0 / 3600)
    assert core.catalog_crossmatch(a, b, exact_sep)["matched"] == 1
    assert core.catalog_crossmatch(a, b, exact_sep * 0.999)["matched"] == 0


def test_crossmatch_across_ra_wrap():
    # 359.9999 and 0.0001 are 0.72 arcsec apart at dec=0, not ~360 deg.
    a = [{"ra_deg": 359.9999, "dec_deg": 0.0}]
    b = [{"ra_deg": 0.0001, "dec_deg": 0.0}]
    out = core.catalog_crossmatch(a, b, radius_arcsec=1.0)
    assert out["matched"] == 1
    assert out["matches"][0]["separation_arcsec"] == pytest.approx(0.72, abs=0.01)


def test_crossmatch_near_pole():
    # Opposite RAs but both 0.36 arcsec from the pole: separation 0.72".
    a = [{"ra_deg": 0.0, "dec_deg": 89.9999}]
    b = [{"ra_deg": 180.0, "dec_deg": 89.9999}]
    out = core.catalog_crossmatch(a, b, radius_arcsec=1.0)
    assert out["matched"] == 1


@pytest.mark.parametrize("radius", [NAN, INF, -1.0])
def test_crossmatch_radius_must_be_finite_positive(radius):
    with pytest.raises(ValueError):
        core.catalog_crossmatch([], [], radius)


@pytest.mark.parametrize("row", [{"ra_deg": NAN, "dec_deg": 0.0},
                                 {"ra_deg": 0.0, "dec_deg": INF},
                                 {"ra_deg": 0.0, "dec_deg": 91.0},
                                 {"ra_deg": None, "dec_deg": 0.0},
                                 {"ra_deg": True, "dec_deg": 0.0}])
def test_crossmatch_rejects_bad_coordinates(row):
    with pytest.raises(ValueError):
        core.catalog_crossmatch([row], [], 1.0)
    with pytest.raises(ValueError):
        core.catalog_crossmatch([], [row], 1.0)


# ---------------------------------------------- non-finite input handling
@pytest.mark.parametrize("lon,lat", [(NAN, 0.0), (INF, 0.0), (0.0, NAN)])
def test_coordinate_convert_rejects_nonfinite(lon, lat):
    with pytest.raises(ValueError):
        core.coordinate_convert(lon, lat)


@pytest.mark.parametrize("kwargs", [{"redshift": NAN},
                                    {"redshift": 1, "h0": NAN},
                                    {"redshift": 1, "h0": INF},
                                    {"redshift": 1, "omega_lambda": NAN},
                                    {"redshift": 1, "w": INF}])
def test_redshift_distance_rejects_nonfinite(kwargs):
    with pytest.raises(ValueError):
        core.redshift_distance(**kwargs)


def test_orbit_actions_validates_before_galpy():
    # Validation happens before the optional galpy import, so these
    # raise ValueError even where galpy is not installed.
    for args in [(360.0, 0.0, 1.0, 0.0, 0.0, 0.0),
                 (0.0, 91.0, 1.0, 0.0, 0.0, 0.0),
                 (0.0, 0.0, NAN, 0.0, 0.0, 0.0),
                 (0.0, 0.0, 1.0, INF, 0.0, 0.0)]:
        with pytest.raises(ValueError):
            core.orbit_actions(*args)


def test_to_float_nonfinite_cells_become_none():
    assert core._to_float("NaN") is None
    assert core._to_float("inf") is None
    assert core._to_float("  ") is None
    assert core._to_float(" -1.5 ") == pytest.approx(-1.5)


# ------------------------------------------------------- sexagesimal carry
def test_sexagesimal_rounding_carries():
    # Regression: these used to print "23h59m60.00s" / "+28d59m60.0s".
    assert core._format_hms(359.9999999) == "00h00m00.00s"
    assert core._format_dms(28.9999999) == "+29d00m00.0s"
    assert core._format_dms(-28.9999999) == "-29d00m00.0s"
    out = core.coordinate_convert(359.9999999, 0.0, "equatorial", "equatorial")
    assert "60" not in out["ra_hms"].split("m")[1]


# ---------------------------------------------------------------- version
def test_version_matches_pyproject():
    import astro_data_mcp
    pyproject = (Path(__file__).resolve().parent.parent / "pyproject.toml")
    declared = re.search(r'^version = "([^"]+)"',
                         pyproject.read_text(encoding="utf-8"), re.M).group(1)
    assert astro_data_mcp.__version__ == declared
    assert declared in core.USER_AGENT


# ------------------------------------------- cone input types / SIMBAD axis
@pytest.mark.parametrize("ra,dec,radius", [(True, 0.0, 0.1), (0.0, False, 0.1),
                                           (0.0, 0.0, True), (None, 0.0, 0.1),
                                           (0.0, 0.0, None)])
def test_cone_rejects_bool_and_none(ra, dec, radius):
    # bool is an int subclass: True used to pass as 1 degree silently.
    with pytest.raises(ValueError):
        core.build_gaia_cone_adql(ra, dec, radius)
    with pytest.raises(ValueError):
        core.build_vizier_cone_adql("II/246/out", ra, dec, radius)


def test_vizier_rejects_non_string_catalog_and_columns():
    with pytest.raises(ValueError):
        core.build_vizier_cone_adql(None, 0, 0, 1.0)
    with pytest.raises(ValueError):
        core.build_vizier_cone_adql("II/246/out", 0, 0, 1.0, ra_column=None)


def test_simbad_name_type_and_del_character():
    with pytest.raises(ValueError):
        core.build_simbad_adql(None)
    with pytest.raises(ValueError):
        core.build_simbad_adql("M31\x7f")


def test_simbad_lookup_returns_major_axis(monkeypatch):
    rows = [{"main_id": "M  31", "ra": "10.68", "dec": "41.27",
             "otype": "G", "sp_type": "", "rvz_radvel": "-300.0",
             "plx_value": "", "galdim_majaxis": "190.0"}]
    monkeypatch.setattr(core, "_fetch_csv", lambda *a, **k: rows)
    obj = core.simbad_lookup("M31")["objects"][0]
    assert obj["major_axis_arcmin"] == pytest.approx(190.0)
    assert obj["parallax_mas"] is None
