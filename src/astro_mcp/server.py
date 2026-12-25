"""astro-mcp: astronomy data tools for AI agents (Model Context Protocol).

Run as an MCP stdio server:

    astro-mcp            # console script
    python -m astro_mcp  # equivalent
"""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from . import core

mcp = FastMCP("astro-mcp")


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
    Install the extra dependency with: pip install 'astro-mcp[orbit]'
    """
    return core.orbit_actions(ra_deg, dec_deg, distance_kpc, pmra_mas_yr,
                              pmdec_mas_yr, radial_velocity_km_s)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
