"""astro-data-mcp: astronomy data tools for AI agents."""
from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("astro-data-mcp")
except PackageNotFoundError:  # running from a source checkout
    __version__ = "0.3.0"
