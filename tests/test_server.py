"""The MCP server must register exactly the six documented tools."""
import asyncio

from astro_mcp.server import mcp


def test_tools_registered():
    tools = asyncio.run(mcp.list_tools())
    names = sorted(t.name for t in tools)
    assert names == ["catalog_crossmatch", "gaia_cone_search",
                     "gaia_source_lookup", "orbit_actions",
                     "redshift_distance", "simbad_lookup"]
    for t in tools:
        assert t.description and len(t.description) > 20
