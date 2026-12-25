"""The MCP server must register exactly the four documented tools."""
import asyncio

from astro_mcp.server import mcp


def test_tools_registered():
    tools = asyncio.run(mcp.list_tools())
    names = sorted(t.name for t in tools)
    assert names == ["catalog_crossmatch", "gaia_cone_search",
                     "orbit_actions", "simbad_lookup"]
    for t in tools:
        assert t.description and len(t.description) > 20
