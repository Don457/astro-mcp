"""Core astronomy helpers for astro-mcp.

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
USER_AGENT = "astro-mcp/0.1 (+https://github.com/Don457/astro-mcp)"


def _fetch_csv(url: str, params: dict[str, str], timeout: float = 60.0) -> list[dict[str, str]]:
    """POST a TAP sync query and parse the CSV response into row dicts."""
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    # TAP error responses are VOTable XML, not CSV.
    if text.lstrip().startswith("<"):
        raise RuntimeError(f"TAP query failed: {text[:500]}")
    return list(csv.DictReader(io.StringIO(text)))


def _to_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- Gaia ----
GAIA_COLUMNS = (
    "source_id, ra, dec, parallax, parallax_error, pmra, pmdec, "
    "phot_g_mean_mag, bp_rp, radial_velocity"
)


def build_gaia_cone_adql(ra_deg: float, dec_deg: float, radius_deg: float,
                         max_mag: float | None = None, limit: int = 100) -> str:
    """Build an ADQL cone-search query against Gaia DR3."""
    if not (0.0 <= ra_deg < 360.0):
        raise ValueError("ra_deg must be in [0, 360)")
    if not (-90.0 <= dec_deg <= 90.0):
        raise ValueError("dec_deg must be in [-90, 90]")
    if not (0.0 < radius_deg <= 5.0):
        raise ValueError("radius_deg must be in (0, 5]")
    limit = max(1, min(int(limit), 5000))
    where = [
        "CONTAINS(POINT('ICRS', ra, dec), "
        f"CIRCLE('ICRS', {ra_deg:.8f}, {dec_deg:.8f}, {radius_deg:.8f})) = 1"
    ]
    if max_mag is not None:
        where.append(f"phot_g_mean_mag < {float(max_mag):.3f}")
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
    if not text.isdigit() or int(text) <= 0:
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
    safe = name.replace("'", "''").strip()
    if not safe:
        raise ValueError("name must not be empty")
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
    """
    if radius_arcsec <= 0:
        raise ValueError("radius_arcsec must be positive")
    for label, cat in (("catalog_a", catalog_a), ("catalog_b", catalog_b)):
        for i, row in enumerate(cat):
            if "ra_deg" not in row or "dec_deg" not in row:
                raise ValueError(f"{label}[{i}] missing ra_deg/dec_deg")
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
    if distance_kpc <= 0:
        raise ValueError("distance_kpc must be positive")
    try:
        from galpy.actionAngle import actionAngleStaeckel
        from galpy.orbit import Orbit
        from galpy.potential import MWPotential2014, evaluatePotentials
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "galpy is not installed; install with: pip install 'astro-mcp[orbit]'"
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
    z = float(redshift)
    if not (0.0 <= z <= 20.0):
        raise ValueError("redshift must be in [0, 20]")
    if h0 <= 0:
        raise ValueError("h0 must be positive")
    if not (0.0 < omega_m <= 1.0):
        raise ValueError("omega_m must be in (0, 1]")
    ode = (1.0 - omega_m) if omega_lambda is None else float(omega_lambda)
    if ode < 0:
        raise ValueError("omega_lambda must be non-negative")
    omega_k = 1.0 - omega_m - ode

    def e_of_z(zz: float) -> float:
        return math.sqrt(omega_m * (1 + zz) ** 3
                         + omega_k * (1 + zz) ** 2
                         + ode * (1 + zz) ** (3 * (1 + w)))

    hubble_distance_mpc = C_KM_S / h0
    # 1/H0 in Gyr: (Mpc in km) / (H0 km/s/Mpc) / (seconds per Gyr)
    hubble_time_gyr = 977.7922216807897 / h0
    integral = _adaptive_simpson(lambda zz: 1.0 / e_of_z(zz), 0.0, z)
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
