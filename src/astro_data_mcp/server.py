"""astro-data-mcp: astronomy data tools for AI agents (Model Context Protocol).

Run as an MCP stdio server:

    astro-data-mcp            # console script
    python -m astro_data_mcp  # equivalent
"""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from . import core
from .matching import audit_crossmatch as _audit

mcp = FastMCP("astro-data-mcp")


@mcp.tool()
def gaia_cone_search(ra_deg: float, dec_deg: float, radius_arcmin: float = 10.0,
                     max_mag: float | None = None, limit: int = 100) -> dict[str, Any]:
    """Search Gaia DR3 stars in a cone around a sky position.

    Args:
        ra_deg: Right ascension in degrees (ICRS, 0-360).
        dec_deg: Declination in degrees (ICRS, -90 to 90).
        radius_arcmin: Search radius in arcminutes (max 300).
        max_mag: Optional faint limit on Gaia G magnitude.
        limit: Maximum number of stars to return (brightest first, max 5000).

    Returns star positions, parallaxes, proper motions, G magnitude,
    BP-RP colour and radial velocity where available.
    """
    return core.gaia_cone_search(ra_deg, dec_deg, radius_arcmin, max_mag, limit)


@mcp.tool()
def simbad_lookup(name: str) -> dict[str, Any]:
    """Look up an astronomical object by name in SIMBAD.

    Args:
        name: Object name or identifier, e.g. "M31", "NGC 6397", "HD 12345".

    Returns coordinates, object type, spectral type, radial velocity
    and parallax where available.
    """
    return core.simbad_lookup(name)


@mcp.tool()
def catalog_crossmatch(catalog_a: list[dict[str, Any]],
                       catalog_b: list[dict[str, Any]],
                       radius_arcsec: float = 1.0) -> dict[str, Any]:
    """Cross-match two star catalogs by sky position (nearest neighbour).

    Args:
        catalog_a: List of entries, each with ra_deg and dec_deg
            (extra fields are preserved in the output).
        catalog_b: Second catalog, same format.
        radius_arcsec: Match radius in arcseconds.

    Returns matched pairs with separations plus unmatched counts.
    Each catalog_b entry is matched at most once.
    """
    return core.catalog_crossmatch(catalog_a, catalog_b, radius_arcsec)


@mcp.tool()
def audit_crossmatch(catalog_a: list[dict[str, Any]], catalog_b: list[dict[str, Any]],
                     radius_arcsec: float = 1.0, epoch_a: float | None = None,
                     epoch_b: float | None = None, target_epoch: float | None = None,
                     max_candidates: int = 3) -> dict[str, Any]:
    """Audit isolated and competing ICRS matches without assigning contested stars.

    Supply ra_deg and dec_deg in each row. For epoch correction give all three
    Julian years. Per-row ref_epoch overrides the catalog year. Moving rows
    require pmra_mas_yr (including cos Dec) and pmdec_mas_yr. Omit all years
    only for aligned data without ref_epoch. Returns zero-based row indices,
    raw and propagated separations, counts and ambiguity flags. max_candidates
    (1-20) limits output per A row only. Unique is geometric, not confirmation.
    """
    return _audit(catalog_a, catalog_b, radius_arcsec, epoch_a, epoch_b,
                  target_epoch, max_candidates)


@mcp.tool()
def orbit_actions(ra_deg: float, dec_deg: float, distance_kpc: float,
                  pmra_mas_yr: float, pmdec_mas_yr: float,
                  radial_velocity_km_s: float) -> dict[str, Any]:
    """Compute Galactic orbit actions and energy for one star (needs galpy).

    Args:
        ra_deg, dec_deg: ICRS position in degrees.
        distance_kpc: Heliocentric distance in kiloparsecs.
        pmra_mas_yr, pmdec_mas_yr: Proper motions in mas/yr
            (pmra already includes the cos(dec) factor, as in Gaia).
        radial_velocity_km_s: Heliocentric radial velocity in km/s.

    Returns Jr, Lz, Jz (kpc km/s), energy, eccentricity, zmax,
    pericentre and apocentre in the MWPotential2014 potential.
    Install the extra dependency with: pip install 'astro-data-mcp[orbit]'
    """
    return core.orbit_actions(ra_deg, dec_deg, distance_kpc, pmra_mas_yr,
                              pmdec_mas_yr, radial_velocity_km_s)


@mcp.tool()
def gaia_source_lookup(source_id: str) -> dict[str, Any]:
    """Look up one Gaia DR3 source by its source_id.

    Args:
        source_id: Gaia DR3 source_id as a string (these 19-digit ids
            exceed the exact-integer range of JSON numbers, so pass
            them quoted), e.g. "5853498713190525696".

    Returns found flag plus the star's position, parallax, proper
    motions, G magnitude, BP-RP colour and radial velocity.
    """
    return core.gaia_source_lookup(source_id)


@mcp.tool()
def redshift_distance(redshift: float, h0: float = 67.4,
                      omega_m: float = 0.315,
                      omega_lambda: float | None = None,
                      w: float = -1.0) -> dict[str, Any]:
    """Convert a redshift to cosmological distances and lookback time.

    Args:
        redshift: Cosmological redshift z (0 to 20).
        h0: Hubble constant in km/s/Mpc (default 67.4).
        omega_m: Matter density parameter (default 0.315).
        omega_lambda: Dark-energy density; omit for a flat universe.
        w: Dark-energy equation-of-state parameter (default -1).

    Returns comoving, luminosity and angular-diameter distances in
    Mpc, distance modulus, lookback time in Gyr and kpc per arcsec.
    """
    return core.redshift_distance(redshift, h0, omega_m, omega_lambda, w)


@mcp.tool()
def vizier_catalog_search(catalog: str, ra_deg: float, dec_deg: float,
                          radius_arcmin: float = 10.0, limit: int = 100,
                          ra_column: str = "RAJ2000",
                          dec_column: str = "DEJ2000") -> dict[str, Any]:
    """Cone-search any VizieR catalog table around a sky position.

    Args:
        catalog: VizieR table identifier, e.g. "I/355/gaiadr3" (Gaia DR3),
            "II/246/out" (2MASS Point Source Catalog), "V/50/catalog"
            (Bright Star Catalogue).
        ra_deg, dec_deg: ICRS position in degrees.
        radius_arcmin: Search radius in arcminutes (max 300).
        limit: Maximum rows to return (max 5000).
        ra_column, dec_column: Position column names in that table;
            most VizieR tables use RAJ2000/DEJ2000 (the defaults).

    Returns rows with the catalog's own columns; numeric cells are
    converted to floats. Anonymous TAP, no account needed.
    """
    return core.vizier_catalog_search(catalog, ra_deg, dec_deg,
                                      radius_arcmin, limit,
                                      ra_column, dec_column)


@mcp.tool()
def coordinate_convert(lon_deg: float, lat_deg: float,
                       from_frame: str = "equatorial",
                       to_frame: str = "galactic") -> dict[str, Any]:
    """Convert a sky position between equatorial, Galactic and ecliptic.

    Args:
        lon_deg: Longitude in degrees: RA (equatorial), l (Galactic)
            or ecliptic longitude, depending on from_frame.
        lat_deg: Latitude in degrees: Dec, b or ecliptic latitude.
        from_frame: "equatorial" (aliases icrs/fk5), "galactic"
            or "ecliptic".
        to_frame: Target frame, same choices.

    J2000 frames, computed locally (no network, no astropy needed).
    When the target is equatorial, sexagesimal RA/Dec strings are
    included as ra_hms/dec_dms.
    """
    return core.coordinate_convert(lon_deg, lat_deg, from_frame, to_frame)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
