"""Core astronomy helpers for astro-data-mcp.

Pure, testable functions. Network access is isolated in ``_fetch_csv``
so tests can mock it.
"""
from __future__ import annotations

import csv
import io
import math
import urllib.parse
import urllib.request
from typing import Any

ESA_TAP_SYNC = "https://gea.esac.esa.int/tap-server/tap/sync"
SIMBAD_TAP_SYNC = "https://simbad.cds.unistra.fr/simbad/sim-tap/sync"
USER_AGENT = "astro-data-mcp/0.3.0 (+https://github.com/Don457/astro-mcp)"


def _fetch_csv(url: str, params: dict[str, str], timeout: float = 60.0) -> list[dict[str, str]]:
    """POST a TAP sync query and parse the CSV response into row dicts."""
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        # utf-8-sig also strips a BOM, which would otherwise corrupt
        # the first CSV column name.
        text = resp.read().decode("utf-8-sig", errors="replace")
    # TAP error responses are VOTable XML, not CSV.
    if text.lstrip().startswith("<"):
        raise RuntimeError(f"TAP query failed: {text[:500]}")
    return list(csv.DictReader(io.StringIO(text)))


def _to_float(value: Any) -> float | None:
    try:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        result = float(value)
    except (TypeError, ValueError):
        return None
    # "NaN"/"inf" cells become None: non-finite floats are not valid
    # JSON numbers and would break MCP clients downstream.
    return result if math.isfinite(result) else None


def _require_finite(name: str, value: Any) -> float:
    """Return value as a float, rejecting bools and NaN/inf.

    NaN comparisons are always False, so range checks written as
    ``if value <= 0`` silently let NaN through; check explicitly.
    """
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a finite number") from None
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


# ---------------------------------------------------------------- Gaia ----
def _validate_cone(ra_deg, dec_deg, radius_deg):
    """Validate cone-search geometry, returning floats.

    Plain range comparisons silently accept bools (True == 1 degree)
    and raise TypeError for None; route through _require_finite so
    every bad input is a ValueError with the field named.
    """
    ra = _require_finite("ra_deg", ra_deg)
    dec = _require_finite("dec_deg", dec_deg)
    radius = _require_finite("radius_deg", radius_deg)
    if not (0.0 <= ra < 360.0):
        raise ValueError("ra_deg must be in [0, 360)")
    if not (-90.0 <= dec <= 90.0):
        raise ValueError("dec_deg must be in [-90, 90]")
    if not (0.0 < radius <= 5.0):
        raise ValueError("radius_deg must be in (0, 5]")
    return ra, dec, radius


GAIA_COLUMNS = (
    "source_id, ra, dec, parallax, parallax_error, pmra, pmdec, "
    "phot_g_mean_mag, bp_rp, radial_velocity"
)


def build_gaia_cone_adql(ra_deg: float, dec_deg: float, radius_deg: float,
                         max_mag: float | None = None, limit: int = 100) -> str:
    """Build an ADQL cone-search query against Gaia DR3."""
    ra_deg, dec_deg, radius_deg = _validate_cone(ra_deg, dec_deg, radius_deg)
    limit = max(1, min(int(limit), 5000))
    where = [
        "CONTAINS(POINT('ICRS', ra, dec), "
        f"CIRCLE('ICRS', {ra_deg:.8f}, {dec_deg:.8f}, {radius_deg:.8f})) = 1"
    ]
    if max_mag is not None:
        where.append(f"phot_g_mean_mag < {_require_finite('max_mag', max_mag):.3f}")
    return (
        f"SELECT TOP {limit} {GAIA_COLUMNS} FROM gaiadr3.gaia_source "
        f"WHERE {' AND '.join(where)} ORDER BY phot_g_mean_mag ASC"
    )


def _gaia_star(r: dict[str, str]) -> dict[str, Any]:
    return {
        "source_id": r.get("source_id"),
        "ra_deg": _to_float(r.get("ra")),
        "dec_deg": _to_float(r.get("dec")),
        "parallax_mas": _to_float(r.get("parallax")),
        "parallax_error_mas": _to_float(r.get("parallax_error")),
        "pmra_mas_yr": _to_float(r.get("pmra")),
        "pmdec_mas_yr": _to_float(r.get("pmdec")),
        "g_mag": _to_float(r.get("phot_g_mean_mag")),
        "bp_rp": _to_float(r.get("bp_rp")),
        "radial_velocity_km_s": _to_float(r.get("radial_velocity")),
    }


def gaia_cone_search(ra_deg: float, dec_deg: float, radius_arcmin: float = 10.0,
                     max_mag: float | None = None, limit: int = 100) -> dict[str, Any]:
    """Cone-search Gaia DR3 around (ra, dec). Returns rows as dicts."""
    adql = build_gaia_cone_adql(ra_deg, dec_deg, radius_arcmin / 60.0, max_mag, limit)
    rows = _fetch_csv(ESA_TAP_SYNC, {
        "REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": adql,
    })
    stars = [_gaia_star(r) for r in rows]
    return {"count": len(stars), "stars": stars, "adql": adql}


def build_gaia_source_adql(source_id: int | str) -> str:
    """Build an ADQL query for one Gaia DR3 source by source_id.

    Accepts a string because Gaia source_ids exceed the exact-integer
    range of JSON numbers in many MCP clients.
    """
    text = str(source_id).strip()
    # ASCII digits only: str.isdigit() also accepts e.g. superscripts,
    # which int() then rejects with a confusing message.
    if not text.isascii() or not text.isdigit() or int(text) <= 0:
        raise ValueError("source_id must be a positive integer")
    return (f"SELECT {GAIA_COLUMNS} FROM gaiadr3.gaia_source "
            f"WHERE source_id = {int(text)}")


def gaia_source_lookup(source_id: int | str) -> dict[str, Any]:
    """Look up one Gaia DR3 source by its source_id."""
    adql = build_gaia_source_adql(source_id)
    rows = _fetch_csv(ESA_TAP_SYNC, {
        "REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": adql,
    })
    star = _gaia_star(rows[0]) if rows else None
    return {"found": star is not None, "star": star, "adql": adql}


# -------------------------------------------------------------- SIMBAD ----
def build_simbad_adql(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("name must be a string")
    safe = name.replace("'", "''").strip()
    if not safe:
        raise ValueError("name must not be empty")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in safe):
        raise ValueError("name must not contain control characters")
    return (
        "SELECT TOP 5 main_id, ra, dec, otype, sp_type, rvz_radvel, "
        "plx_value, galdim_majaxis FROM basic "
        f"WHERE main_id = '{safe}' OR oid IN "
        f"(SELECT oidref FROM ident WHERE id = '{safe}')"
    )


def simbad_lookup(name: str) -> dict[str, Any]:
    """Resolve an object name (e.g. 'M31', 'NGC 6397') via SIMBAD."""
    adql = build_simbad_adql(name)
    rows = _fetch_csv(SIMBAD_TAP_SYNC, {
        "REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": adql,
    })
    objects = [{
        "main_id": r.get("main_id"),
        "ra_deg": _to_float(r.get("ra")),
        "dec_deg": _to_float(r.get("dec")),
        "object_type": r.get("otype"),
        "spectral_type": r.get("sp_type") or None,
        "radial_velocity_km_s": _to_float(r.get("rvz_radvel")),
        "parallax_mas": _to_float(r.get("plx_value")),
        # Selected in the ADQL but previously dropped on the floor.
        "major_axis_arcmin": _to_float(r.get("galdim_majaxis")),
    } for r in rows]
    return {"query": name, "count": len(objects), "objects": objects}


# ---------------------------------------------------------- crossmatch ----
def _angular_sep_arcsec(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    """Haversine angular separation in arcseconds."""
    r = math.radians
    dra, ddec = r(ra2 - ra1), r(dec2 - dec1)
    a = (math.sin(ddec / 2) ** 2
         + math.cos(r(dec1)) * math.cos(r(dec2)) * math.sin(dra / 2) ** 2)
    return math.degrees(2 * math.asin(min(1.0, math.sqrt(a)))) * 3600.0


def catalog_crossmatch(catalog_a: list[dict[str, Any]],
                       catalog_b: list[dict[str, Any]],
                       radius_arcsec: float = 1.0) -> dict[str, Any]:
    """Nearest-neighbour cross-match of two catalogs.

    Each entry needs ``ra_deg`` and ``dec_deg``; extra fields are kept.
    Returns matched pairs (with separation) and unmatched counts.
    Uses a declination-sorted sweep, fine for catalogs up to ~100k rows.

    Matching is greedy in catalog_a order: each a entry takes its
    nearest still-unmatched b entry within the radius, so when two a
    entries compete for one b entry the earlier a entry wins even if
    the later one is closer. Sort catalog_a first if that matters.
    """
    radius_arcsec = _require_finite("radius_arcsec", radius_arcsec)
    if radius_arcsec <= 0:
        raise ValueError("radius_arcsec must be positive")
    for label, cat in (("catalog_a", catalog_a), ("catalog_b", catalog_b)):
        for i, row in enumerate(cat):
            if "ra_deg" not in row or "dec_deg" not in row:
                raise ValueError(f"{label}[{i}] missing ra_deg/dec_deg")
            _require_finite(f"{label}[{i}].ra_deg", row["ra_deg"])
            dec = _require_finite(f"{label}[{i}].dec_deg", row["dec_deg"])
            if not (-90.0 <= dec <= 90.0):
                raise ValueError(f"{label}[{i}].dec_deg must be in [-90, 90]")
    b_sorted = sorted(range(len(catalog_b)),
                      key=lambda j: catalog_b[j]["dec_deg"])
    b_decs = [catalog_b[j]["dec_deg"] for j in b_sorted]
    import bisect
    tol_deg = radius_arcsec / 3600.0
    matches, used_b = [], set()
    for i, a in enumerate(catalog_a):
        lo = bisect.bisect_left(b_decs, a["dec_deg"] - tol_deg)
        hi = bisect.bisect_right(b_decs, a["dec_deg"] + tol_deg)
        best_j, best_sep = None, None
        for k in range(lo, hi):
            j = b_sorted[k]
            if j in used_b:
                continue
            sep = _angular_sep_arcsec(a["ra_deg"], a["dec_deg"],
                                      catalog_b[j]["ra_deg"],
                                      catalog_b[j]["dec_deg"])
            if sep <= radius_arcsec and (best_sep is None or sep < best_sep):
                best_j, best_sep = j, sep
        if best_j is not None:
            used_b.add(best_j)
            matches.append({"a_index": i, "b_index": best_j,
                            "separation_arcsec": round(best_sep, 4),
                            "a": a, "b": catalog_b[best_j]})
    return {
        "matched": len(matches),
        "unmatched_a": len(catalog_a) - len(matches),
        "unmatched_b": len(catalog_b) - len(used_b),
        "radius_arcsec": radius_arcsec,
        "matches": matches,
    }


# --------------------------------------------------------------- orbit ----
def orbit_actions(ra_deg: float, dec_deg: float, distance_kpc: float,
                  pmra_mas_yr: float, pmdec_mas_yr: float,
                  radial_velocity_km_s: float) -> dict[str, Any]:
    """Galactic orbit actions/energy for one star (requires galpy).

    Uses the MWPotential2014 potential and Staeckel action estimation.
    Actions are returned in kpc km/s, energy in (km/s)^2.
    """
    if not (0.0 <= _require_finite("ra_deg", ra_deg) < 360.0):
        raise ValueError("ra_deg must be in [0, 360)")
    if not (-90.0 <= _require_finite("dec_deg", dec_deg) <= 90.0):
        raise ValueError("dec_deg must be in [-90, 90]")
    if _require_finite("distance_kpc", distance_kpc) <= 0:
        raise ValueError("distance_kpc must be positive")
    _require_finite("pmra_mas_yr", pmra_mas_yr)
    _require_finite("pmdec_mas_yr", pmdec_mas_yr)
    _require_finite("radial_velocity_km_s", radial_velocity_km_s)
    try:
        from galpy.actionAngle import actionAngleStaeckel
        from galpy.orbit import Orbit
        from galpy.potential import MWPotential2014, evaluatePotentials
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "galpy is not installed; install with: pip install 'astro-data-mcp[orbit]'"
        ) from exc
    import astropy.units as u
    from astropy.coordinates import SkyCoord

    coord = SkyCoord(ra=ra_deg * u.deg, dec=dec_deg * u.deg,
                     distance=distance_kpc * u.kpc,
                     pm_ra_cosdec=pmra_mas_yr * u.mas / u.yr,
                     pm_dec=pmdec_mas_yr * u.mas / u.yr,
                     radial_velocity=radial_velocity_km_s * u.km / u.s)
    gal = coord.galactic
    orb = Orbit([gal.l.deg * u.deg, gal.b.deg * u.deg,
                 distance_kpc * u.kpc,
                 gal.pm_l_cosb.to(u.mas / u.yr),
                 gal.pm_b.to(u.mas / u.yr),
                 gal.radial_velocity.to(u.km / u.s)],
                lb=True, ro=8.0, vo=220.0)
    aas = actionAngleStaeckel(pot=MWPotential2014, delta=0.45, c=True)
    jr, lz, jz = (float(v[0]) if hasattr(v, "__len__") else float(v)
                  for v in aas.actionsFreqsAngles(orb)[0:3])
    # galpy returns actions in internal units (ro*vo); convert to kpc km/s.
    scale = 8.0 * 220.0
    # Integrate ~2 Gyr so eccentricity / turning points are available.
    import numpy as np
    orb.integrate(np.linspace(0, 2.0, 2001) / 0.9778, MWPotential2014)
    return {
        "potential": "MWPotential2014",
        "jr_kpc_km_s": jr * scale,
        "lz_kpc_km_s": lz * scale,
        "jz_kpc_km_s": jz * scale,
        # With physical units set, galpy energy is already in (km/s)^2.
        "energy_km2_s2": float(orb.E(pot=MWPotential2014)),
        "eccentricity": float(orb.e(pot=MWPotential2014)),
        "zmax_kpc": float(orb.zmax(pot=MWPotential2014)),
        "rperi_kpc": float(orb.rperi(pot=MWPotential2014)),
        "rap_kpc": float(orb.rap(pot=MWPotential2014)),
    }


# ------------------------------------------------------------ cosmology ----
C_KM_S = 299792.458


def _adaptive_simpson(f, a: float, b: float, eps: float = 1e-10,
                      max_depth: int = 20) -> float:
    """Adaptive Simpson integration of f over [a, b]."""
    def simpson(fa: float, fb: float, fm: float, lo: float, hi: float) -> float:
        return (hi - lo) / 6.0 * (fa + 4.0 * fm + fb)

    def recurse(lo: float, hi: float, fa: float, fb: float, fm: float,
                whole: float, tol: float, depth: int) -> float:
        mid = 0.5 * (lo + hi)
        lm, rm = 0.5 * (lo + mid), 0.5 * (mid + hi)
        flm, frm = f(lm), f(rm)
        left = simpson(fa, fm, flm, lo, mid)
        right = simpson(fm, fb, frm, mid, hi)
        delta = left + right - whole
        if depth <= 0 or abs(delta) <= 15.0 * tol:
            return left + right + delta / 15.0
        return (recurse(lo, mid, fa, fm, flm, left, tol / 2, depth - 1)
                + recurse(mid, hi, fm, fb, frm, right, tol / 2, depth - 1))

    if a == b:
        return 0.0
    fa, fb = f(a), f(b)
    fm = f(0.5 * (a + b))
    return recurse(a, b, fa, fb, fm, simpson(fa, fb, fm, a, b), eps, max_depth)


def redshift_distance(redshift: float, h0: float = 67.4,
                      omega_m: float = 0.315,
                      omega_lambda: float | None = None,
                      w: float = -1.0) -> dict[str, Any]:
    """Cosmological distances and lookback time for a redshift.

    Defaults are Planck-like (H0=67.4 km/s/Mpc, Omega_m=0.315, flat).
    Pass omega_lambda explicitly for a non-flat model; w is the
    dark-energy equation-of-state parameter. Radiation is neglected,
    which is negligible for z << 1000.
    """
    z = _require_finite("redshift", redshift)
    if not (0.0 <= z <= 20.0):
        raise ValueError("redshift must be in [0, 20]")
    h0 = _require_finite("h0", h0)
    if h0 <= 0:
        raise ValueError("h0 must be positive")
    omega_m = _require_finite("omega_m", omega_m)
    if not (0.0 < omega_m <= 1.0):
        raise ValueError("omega_m must be in (0, 1]")
    ode = (1.0 - omega_m) if omega_lambda is None else _require_finite(
        "omega_lambda", omega_lambda)
    if ode < 0:
        raise ValueError("omega_lambda must be non-negative")
    w = _require_finite("w", w)
    omega_k = 1.0 - omega_m - ode

    def e_of_z(zz: float) -> float:
        return math.sqrt(omega_m * (1 + zz) ** 3
                         + omega_k * (1 + zz) ** 2
                         + ode * (1 + zz) ** (3 * (1 + w)))

    hubble_distance_mpc = C_KM_S / h0
    # 1/H0 in Gyr: (Mpc in km) / (H0 km/s/Mpc) / (seconds per Gyr)
    hubble_time_gyr = 977.7922216807897 / h0
    try:
        integral = _adaptive_simpson(lambda zz: 1.0 / e_of_z(zz), 0.0, z)
    except ValueError:
        # e.g. a strongly closed model where E(z)^2 goes negative.
        raise ValueError(
            "cosmology parameters give E(z)^2 < 0 in [0, redshift]"
        ) from None
    line_of_sight_mpc = hubble_distance_mpc * integral
    if abs(omega_k) < 1e-9:
        transverse_mpc = line_of_sight_mpc
    elif omega_k > 0:
        root = math.sqrt(omega_k)
        transverse_mpc = (hubble_distance_mpc / root
                          * math.sinh(root * integral))
    else:
        root = math.sqrt(-omega_k)
        transverse_mpc = (hubble_distance_mpc / root
                          * math.sin(root * integral))
    luminosity_mpc = (1 + z) * transverse_mpc
    angular_mpc = transverse_mpc / (1 + z)
    lookback_gyr = hubble_time_gyr * _adaptive_simpson(
        lambda zz: 1.0 / ((1 + zz) * e_of_z(zz)), 0.0, z)
    return {
        "redshift": z,
        "h0_km_s_mpc": h0,
        "omega_m": omega_m,
        "omega_lambda": ode,
        "omega_k": omega_k,
        "w": w,
        "comoving_los_mpc": line_of_sight_mpc,
        "comoving_transverse_mpc": transverse_mpc,
        "luminosity_distance_mpc": luminosity_mpc,
        "angular_diameter_distance_mpc": angular_mpc,
        "distance_modulus_mag": (5 * math.log10(luminosity_mpc) + 25
                                 if luminosity_mpc > 0 else None),
        "lookback_time_gyr": lookback_gyr,
        "kpc_per_arcsec": angular_mpc * 1000.0 / 206264.80624709636,
    }


# --------------------------------------------------------------- VizieR ----
VIZIER_TAP_SYNC = "https://tapvizier.cds.unistra.fr/TAPVizieR/tap/sync"

import re as _re

_CATALOG_RE = _re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./+-]*$")
_COLUMN_RE = _re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def build_vizier_cone_adql(catalog: str, ra_deg: float, dec_deg: float,
                           radius_deg: float, limit: int = 100,
                           ra_column: str = "RAJ2000",
                           dec_column: str = "DEJ2000") -> str:
    """Build an ADQL cone-search query against a VizieR catalog table.

    ``catalog`` is the VizieR table identifier, e.g. ``"I/355/gaiadr3"``
    (Gaia DR3), ``"II/246/out"`` (2MASS PSC) or ``"V/50/catalog"``
    (Bright Star Catalogue). Most VizieR tables name their J2000
    position columns RAJ2000/DEJ2000; pass ra_column/dec_column when a
    table uses different names (check the catalog page on VizieR).
    """
    if not isinstance(catalog, str) or not _CATALOG_RE.match(catalog.strip()):
        raise ValueError("catalog must be a VizieR table id like 'I/355/gaiadr3'")
    catalog = catalog.strip()
    for col in (ra_column, dec_column):
        if not isinstance(col, str) or not _COLUMN_RE.match(col):
            raise ValueError(f"invalid column name: {col!r}")
    ra_deg, dec_deg, radius_deg = _validate_cone(ra_deg, dec_deg, radius_deg)
    limit = max(1, min(int(limit), 5000))
    return (
        f'SELECT TOP {limit} * FROM "{catalog}" '
        f"WHERE CONTAINS(POINT('ICRS', {ra_column}, {dec_column}), "
        f"CIRCLE('ICRS', {ra_deg:.8f}, {dec_deg:.8f}, {radius_deg:.8f})) = 1"
    )


def vizier_catalog_search(catalog: str, ra_deg: float, dec_deg: float,
                          radius_arcmin: float = 10.0, limit: int = 100,
                          ra_column: str = "RAJ2000",
                          dec_column: str = "DEJ2000") -> dict[str, Any]:
    """Cone-search any VizieR catalog table around a sky position.

    Returns rows with numeric cells converted to floats; column names
    are whatever the catalog defines. Anonymous TAP, no account needed.
    """
    adql = build_vizier_cone_adql(catalog, ra_deg, dec_deg,
                                  radius_arcmin / 60.0, limit,
                                  ra_column, dec_column)
    rows = _fetch_csv(VIZIER_TAP_SYNC, {
        "REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": adql,
    })
    converted = []
    for row in rows:
        out: dict[str, Any] = {}
        for key, value in row.items():
            num = _to_float(value)
            if num is not None:
                out[key] = num
            elif value is None or not str(value).strip():
                out[key] = None
            elif str(value).strip().lower() in (
                    "nan", "+nan", "-nan", "inf", "+inf", "-inf",
                    "infinity", "+infinity", "-infinity"):
                out[key] = None  # non-finite marker, not a real string
            else:
                out[key] = value
        converted.append(out)
    return {"catalog": catalog, "count": len(converted),
            "rows": converted, "adql": adql}


# ----------------------------------------------------------- coordinates ----
# J2000 equatorial -> Galactic rotation matrix (Hipparcos / ESA 1997,
# as used by astropy's Galactic frame).
_EQ_TO_GAL = (
    (-0.0548755604162154, -0.8734370902348850, -0.4838350155487132),
    (0.4941094278755837, -0.4448296299600112, 0.7469822444972189),
    (-0.8676661490190047, -0.1980763734312015, 0.4559837761750669),
)
# Mean obliquity of the ecliptic at J2000, degrees.
_OBLIQUITY_DEG = 23.43929111111111

_FRAME_ALIASES = {
    "equatorial": "equatorial", "icrs": "equatorial", "fk5": "equatorial",
    "j2000": "equatorial", "ra_dec": "equatorial",
    "galactic": "galactic", "gal": "galactic", "lb": "galactic",
    "ecliptic": "ecliptic", "ecl": "ecliptic",
}


def _lonlat_to_vec(lon_deg: float, lat_deg: float) -> tuple[float, float, float]:
    lon, lat = math.radians(lon_deg), math.radians(lat_deg)
    return (math.cos(lat) * math.cos(lon),
            math.cos(lat) * math.sin(lon),
            math.sin(lat))


def _vec_to_lonlat(vec: tuple[float, float, float]) -> tuple[float, float]:
    x, y, z = vec
    norm = math.sqrt(x * x + y * y + z * z)
    lat = math.degrees(math.asin(max(-1.0, min(1.0, z / norm))))
    lon = math.degrees(math.atan2(y, x)) % 360.0
    return lon, lat


def _mat_vec(matrix, vec):
    return tuple(sum(row[i] * vec[i] for i in range(3)) for row in matrix)


def _transpose(matrix):
    return tuple(tuple(matrix[j][i] for j in range(3)) for i in range(3))


def _to_equatorial_vec(frame: str, lon_deg: float, lat_deg: float):
    vec = _lonlat_to_vec(lon_deg, lat_deg)
    if frame == "equatorial":
        return vec
    if frame == "galactic":
        return _mat_vec(_transpose(_EQ_TO_GAL), vec)
    eps = math.radians(_OBLIQUITY_DEG)  # ecliptic -> equatorial: Rx(-eps)
    x, y, z = vec
    return (x, math.cos(eps) * y - math.sin(eps) * z,
            math.sin(eps) * y + math.cos(eps) * z)


def _from_equatorial_vec(frame: str, vec):
    if frame == "equatorial":
        return vec
    if frame == "galactic":
        return _mat_vec(_EQ_TO_GAL, vec)
    eps = math.radians(_OBLIQUITY_DEG)  # equatorial -> ecliptic: Rx(+eps)
    x, y, z = vec
    return (x, math.cos(eps) * y + math.sin(eps) * z,
            -math.sin(eps) * y + math.cos(eps) * z)


def _format_hms(ra_deg: float) -> str:
    # Round to the displayed precision first so 59.999s carries into
    # the minutes instead of printing as "60.00s".
    total_seconds = round((ra_deg % 360.0) / 15.0 * 3600.0, 2) % 86400.0
    h = int(total_seconds // 3600)
    m = int((total_seconds - 3600 * h) // 60)
    s = total_seconds - 3600 * h - 60 * m
    return f"{h:02d}h{m:02d}m{s:05.2f}s"


def _format_dms(dec_deg: float) -> str:
    sign = "-" if dec_deg < 0 else "+"
    total_arcsec = round(abs(dec_deg) * 3600.0, 1)
    d = int(total_arcsec // 3600)
    m = int((total_arcsec - 3600 * d) // 60)
    s = total_arcsec - 3600 * d - 60 * m
    return f"{sign}{d:02d}d{m:02d}m{s:04.1f}s"


def coordinate_convert(lon_deg: float, lat_deg: float,
                       from_frame: str = "equatorial",
                       to_frame: str = "galactic") -> dict[str, Any]:
    """Convert a sky position between equatorial, Galactic and ecliptic.

    Pure local math (J2000 frames; Galactic via the standard Hipparcos
    rotation matrix, ecliptic via the J2000 mean obliquity). No astropy
    needed. Longitude is (RA, l, ecliptic longitude) and latitude is
    (Dec, b, ecliptic latitude), all in degrees.
    """
    src = _FRAME_ALIASES.get(str(from_frame).strip().lower())
    dst = _FRAME_ALIASES.get(str(to_frame).strip().lower())
    if src is None or dst is None:
        raise ValueError(
            "frames must be one of: equatorial (icrs/fk5), galactic, ecliptic")
    lat_deg = _require_finite("lat_deg", lat_deg)
    if not (-90.0 <= lat_deg <= 90.0):
        raise ValueError("lat_deg must be in [-90, 90]")
    lon_in = _require_finite("lon_deg", lon_deg) % 360.0
    vec = _from_equatorial_vec(dst, _to_equatorial_vec(src, lon_in, lat_deg))
    lon_out, lat_out = _vec_to_lonlat(vec)
    result: dict[str, Any] = {
        "from_frame": src,
        "to_frame": dst,
        "input_lon_deg": lon_in,
        "input_lat_deg": float(lat_deg),
        "lon_deg": lon_out,
        "lat_deg": lat_out,
    }
    if dst == "equatorial":
        result["ra_hms"] = _format_hms(lon_out)
        result["dec_dms"] = _format_dms(lat_out)
    return result
