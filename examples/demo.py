"""Runnable demo for astro-data-mcp (Gaia/SIMBAD parts need network).

    python examples/demo.py
"""
from astro_data_mcp.core import catalog_crossmatch, gaia_cone_search, simbad_lookup


def main() -> None:
    # 1) Resolve a name with SIMBAD.
    m31 = simbad_lookup("M31")["objects"][0]
    print("M31:", m31)

    # 2) Bright Gaia stars near it.
    stars = gaia_cone_search(m31["ra_deg"], m31["dec_deg"],
                             radius_arcmin=10, max_mag=16, limit=5)
    print(f"{stars['count']} Gaia stars (G<16) within 10 arcmin of M31")
    for s in stars["stars"]:
        print("  G={g_mag}  parallax={parallax_mas} mas".format(**s))

    # 3) Cross-match two small catalogs (pure local computation).
    a = [{"ra_deg": 10.68, "dec_deg": 41.27, "id": "a1"},
         {"ra_deg": 30.0, "dec_deg": -10.0, "id": "a2"}]
    b = [{"ra_deg": 10.6801, "dec_deg": 41.2701, "id": "b1"}]
    out = catalog_crossmatch(a, b, radius_arcsec=2.0)
    print("crossmatch:", out["matched"], "matched,",
          out["matches"][0]["separation_arcsec"], "arcsec separation")


if __name__ == "__main__":
    main()
