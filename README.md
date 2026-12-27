# astro-data-mcp

<!-- mcp-name: io.github.Don457/astro-data-mcp -->

> **Give your AI agent real astronomy data: Gaia, SIMBAD and VizieR queries plus Galactic orbit actions — no API keys, no accounts.**

**Astronomy data tools for AI agents** — a [Model Context Protocol](https://modelcontextprotocol.io)
server that lets any MCP-compatible AI assistant query real astronomical
catalogs and compute Galactic orbits, in plain language.

## Copy this to your AI to install

Paste this into Claude Code, Cursor, Codex or any coding agent:

```text
Install the astro-data-mcp MCP server from PyPI and add it to my MCP
configuration as a stdio server named "astro".
Steps: pip install astro-data-mcp
(use "astro-data-mcp[orbit]" if galpy is available), then configure the
command "astro-data-mcp" with no arguments and no environment variables.
Verify by listing its tools; there should be 8, including
gaia_cone_search and simbad_lookup.
```

Ask your agent things like:

> "Find the 20 brightest Gaia stars within 10 arcminutes of M31."
> "Look up NGC 6397 in SIMBAD and compute its orbit actions."
> "Cross-match these two star lists within 1 arcsecond."

## Tools

| Tool | What it does | Data source |
|---|---|---|
| `gaia_cone_search` | Cone-search stars around a sky position: positions, parallaxes, proper motions, G magnitude, BP−RP colour, radial velocities | Gaia DR3 (ESA TAP, anonymous) |
| `simbad_lookup` | Resolve an object name (`M31`, `NGC 6397`, `HD 12345`) to coordinates, type, spectral type, radial velocity, parallax | SIMBAD (CDS TAP) |
| `catalog_crossmatch` | Nearest-neighbour cross-match of two catalogs by position, with separations | local computation |
| `orbit_actions` | Galactic orbit actions (Jr, Lz, Jz), energy, eccentricity, pericentre/apocentre for one star | [galpy](https://github.com/jobovy/galpy) `MWPotential2014` (optional) |
| `gaia_source_lookup` | Look up one Gaia DR3 source by `source_id` (pass it as a string; the 19-digit ids overflow JSON numbers) | Gaia DR3 (ESA TAP, anonymous) |
| `redshift_distance` | Redshift → comoving/luminosity/angular-diameter distances, distance modulus, lookback time, kpc/arcsec; H0, Omega_m, Omega_Lambda and w are adjustable | local computation (Planck-like defaults) |
| `vizier_catalog_search` | Cone-search any VizieR catalog table by its identifier (e.g. `II/246/out` 2MASS, `I/355/gaiadr3`); returns the catalog's own columns | VizieR (CDS TAP, anonymous) |
| `coordinate_convert` | Convert a position between equatorial (ICRS), Galactic and ecliptic frames (J2000), with sexagesimal RA/Dec when the target is equatorial | local computation |

No API keys. No accounts. Gaia, SIMBAD and VizieR queries use the public
anonymous TAP services.

## Install

```bash
pip install astro-data-mcp            # core tools
pip install "astro-data-mcp[orbit]"  # + orbit_actions
```

From source:

```bash
git clone https://github.com/Don457/astro-mcp.git
cd astro-mcp
pip install -e ".[orbit,dev]"
```

## Use with an MCP client

Add to your client's MCP configuration (Claude Desktop, Cursor, etc.):

```json
{
  "mcpServers": {
    "astro": {
      "command": "astro-data-mcp"
    }
  }
}
```

Or run it directly to check it starts:

```bash
astro-data-mcp          # stdio MCP server; Ctrl-C to stop
python -m astro_data_mcp
```

## Use as a Python library

```python
from astro_data_mcp.core import gaia_cone_search, simbad_lookup, catalog_crossmatch

m31 = simbad_lookup("M31")["objects"][0]
stars = gaia_cone_search(m31["ra_deg"], m31["dec_deg"],
                         radius_arcmin=10, max_mag=16, limit=20)
print(stars["count"], "stars; brightest G =", stars["stars"][0]["g_mag"])

match = catalog_crossmatch(
    [{"ra_deg": 10.68, "dec_deg": 41.27, "id": "a1"}],
    [{"ra_deg": 10.6801, "dec_deg": 41.2701, "id": "b1"}],
    radius_arcsec=2.0,
)
print(match["matched"], match["matches"][0]["separation_arcsec"], "arcsec")
```

See [`examples/demo.py`](examples/demo.py) for a runnable demo
(network needed for the Gaia/SIMBAD parts).

## Notes and limits

- Gaia cone radius is capped at 5 degrees and results at 5000 rows
  (brightest first) to stay friendly to the anonymous TAP service.
  For bulk work, use the ESA Gaia Archive directly.
- `orbit_actions` uses the static `MWPotential2014` potential and
  Staeckel action estimation; treat actions as approximate, especially
  for eccentric or distant orbits.
- Proper motions follow the Gaia convention: `pmra` already includes
  the cos(dec) factor.

## FAQ

**A query returned `count: 0`. Is something broken?**
Probably not — an empty cone (or a `max_mag` brighter than anything in
it) returns `{"count": 0, "stars": []}`. Widen the radius or drop
`max_mag` and try again. A `ValueError` instead means an argument was
out of range (RA outside [0, 360), Dec outside [-90, 90], radius over
300 arcminutes, or a NaN/infinite value).

**Why is `source_id` a string?**
Gaia DR3 source ids are 19-digit integers, beyond the exact-integer
range of JSON numbers in many MCP clients. Passing one as a number can
silently round it to a different star, so `gaia_source_lookup` takes
the id quoted, e.g. `"5853498713190525696"`.

**Two catalog entries compete for the same match. Who wins?**
`catalog_crossmatch` is greedy in `catalog_a` order: each entry takes
its nearest still-unmatched `catalog_b` entry within the radius, so
the earlier entry wins even if a later one is closer. Sort
`catalog_a` (e.g. brightest first) if priority matters. The radius
boundary is inclusive, and matching works across the RA 0/360 wrap
and near the poles.

**`orbit_actions` says galpy is not installed.**
It is an optional extra: `pip install "astro-data-mcp[orbit]"`. The
other seven tools need no extra dependencies.

**Can I query a catalog that is not Gaia/SIMBAD?**
Yes — `vizier_catalog_search` cone-searches any VizieR table by its
identifier (e.g. `II/246/out` for 2MASS). If a table's position
columns are not `RAJ2000`/`DEJ2000`, pass `ra_column`/`dec_column`
(check the catalog page on VizieR for the names).

## Development

```bash
pip install -e ".[orbit,dev]"
python -m pytest tests/ -q   # network is mocked in tests
```

## License

MIT — see [LICENSE](LICENSE).

## 中文说明

**astro-data-mcp** 是一个给 AI 智能体用的天文数据工具（MCP 服务器），
让支持 MCP 的 AI 助手能用自然语言查询真实天文星表、计算银河系轨道。

八个工具：

- `gaia_cone_search`：在天球某位置周围锥形搜索 Gaia DR3 恒星，
  返回位置、视差、自行、G 星等、BP−RP 颜色、径向速度（ESA 公开 TAP，免账号免密钥）。
- `simbad_lookup`：按名字查天体（如 `M31`、`NGC 6397`），
  返回坐标、类型、光谱型、径向速度、视差（SIMBAD）。
- `catalog_crossmatch`：两个星表按位置交叉匹配（最近邻），返回匹配对与角距。
- `orbit_actions`：给一颗星算银河系轨道作用量（Jr、Lz、Jz）、能量、
  偏心率、近心/远心距（基于 galpy 的 MWPotential2014，可选依赖）。
- `gaia_source_lookup`：按 `source_id` 查一颗 Gaia DR3 源
  （id 是 19 位整数，请用字符串传，避免 JSON 数字精度丢失）。
- `redshift_distance`：红移换算共动/光度/角直径距离、距离模数、
  回望时间、kpc/角秒；H0、Omega_m、Omega_Lambda、w 可调
  （默认 Planck 类参数）。
- `vizier_catalog_search`：按 VizieR 星表编号锥形搜索任意星表
  （如 `II/246/out` 是 2MASS、`I/355/gaiadr3` 是 Gaia DR3），
  返回该星表自己的列（CDS 公开 TAP，免账号）。
- `coordinate_convert`：赤道（ICRS）/银道/黄道坐标互转（J2000，
  纯本地计算）；转到赤道系时附带六十进制 RA/Dec 字符串。

安装：

```bash
pip install astro-data-mcp            # 核心工具
pip install "astro-data-mcp[orbit]"  # 加上轨道计算
```

在 MCP 客户端（如 Claude Desktop、Cursor）的配置里加入：

```json
{
  "mcpServers": {
    "astro": {
      "command": "astro-data-mcp"
    }
  }
}
```

也可以当普通 Python 库用，见上方英文示例和 `examples/demo.py`。

注意：Gaia 搜索半径上限 5 度、结果上限 5000 行（按亮度排序），
大批量工作请直接用 ESA Gaia Archive；轨道作用量基于静态势模型，
是近似值。许可证：MIT。

常见问题：

- 查询返回 `count: 0` 多半不是故障，只是锥内没有符合条件的星，
  放大半径或去掉 `max_mag` 再试；报 `ValueError` 才是参数越界
  （RA 不在 [0, 360)、Dec 不在 [-90, 90]、半径超过 300 角分，
  或传了 NaN/无穷）。
- `source_id` 请用字符串传：19 位整数超出许多 MCP 客户端 JSON
  数字的精确范围，用数字传可能被悄悄四舍五入成另一颗星。
- `catalog_crossmatch` 按 `catalog_a` 顺序贪心匹配：两个条目抢
  同一个匹配时靠前的赢，哪怕靠后的更近；介意的话先把
  `catalog_a` 排好序（如按亮度）。半径边界含等号，RA 0/360
  环绕和极区附近都能正确匹配。
- `orbit_actions` 需要可选依赖：
  `pip install "astro-data-mcp[orbit]"`，其余七个工具不需要。
