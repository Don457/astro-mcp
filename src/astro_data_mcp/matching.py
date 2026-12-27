"""Offline ICRS matching with an explicit epoch and a conservative conflict policy."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
import math
from typing import Any

RAD_TO_ARCSEC = 3600 * 180 / math.pi
MAX_PAIRS = 50_000
MAX_CHECKS = 2_000_000


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{field} must be a finite number")
    return float(value)


def _position(row, epoch, target, label):
    ra, dec = (_number(row.get(key), f"{label}.{key}") for key in ("ra_deg", "dec_deg"))
    if not (0 <= ra < 360 and -90 <= dec <= 90):
        raise ValueError(f"{label}: RA must be in [0,360), Dec in [-90,90]")
    if epoch is None:
        return ra, dec
    origin = _number(row.get("ref_epoch", epoch), f"{label}.ref_epoch")
    if origin == target:
        return ra, dec
    # Gaia pmra is mu_alpha * cos(delta). Work in the tangent basis even at a pole.
    east, north = (_number(row.get(k), f"{label}.{k}") * (target-origin)
                   / (1000 * RAD_TO_ARCSEC) for k in ("pmra_mas_yr", "pmdec_mas_yr"))
    if math.hypot(east, north) > math.radians(1):
        raise ValueError(f"{label}: displacement exceeds the 1 degree approximation guard")
    a, d = math.radians(ra), math.radians(dec)
    xy = math.cos(d) - north * math.sin(d)
    z = math.sin(d) + north * math.cos(d)
    return (math.degrees(a + math.atan2(east, xy)) % 360,
            math.degrees(math.atan2(z, math.hypot(xy, east))))


def _separation(p, q):
    a, d = map(math.radians, p)
    b, e = map(math.radians, q)
    h = math.sin((d-e)/2)**2 + math.cos(d)*math.cos(e)*math.sin((a-b)/2)**2
    return 2 * RAD_TO_ARCSEC * math.asin(min(1., math.sqrt(h)))


def audit_crossmatch(catalog_a: list[dict[str, Any]], catalog_b: list[dict[str, Any]],
                     radius_arcsec: float = 1., epoch_a: float | None = None,
                     epoch_b: float | None = None, target_epoch: float | None = None,
                     max_candidates: int = 3) -> dict[str, Any]:
    """Accept only isolated 1-to-1 edges. Preserve competing candidates for review."""
    radius = _number(radius_arcsec, "radius_arcsec")
    if not 0 < radius <= 648000:
        raise ValueError("radius_arcsec must be in (0, 648000]")
    if type(max_candidates) is not int or not 1 <= max_candidates <= 20:
        raise ValueError("max_candidates must be an integer in [1,20]")
    epochs = epoch_a, epoch_b, target_epoch
    if any(v is not None for v in epochs):
        epoch_a, epoch_b, target_epoch = (_number(v, "epoch_a, epoch_b and target_epoch")
                                          for v in epochs)
    elif any("ref_epoch" in row for cat in (catalog_a, catalog_b) for row in cat):
        raise ValueError("Rows with ref_epoch require explicit epoch_a, epoch_b and target_epoch")
    a, b = [[_position(row, epoch, target_epoch, f"{name}[{i}]")
             for i, row in enumerate(cat)]
            for name, cat, epoch in (("a", catalog_a, epoch_a), ("b", catalog_b, epoch_b))]
    order = sorted(range(len(b)), key=lambda j: b[j][1])
    decs = [b[j][1] for j in order]
    degree = Counter()
    edges = []
    checks = pairs = 0
    tol = (radius + 1e-9) / 3600
    for p in a:
        lo = bisect_left(decs, p[1]-tol)
        hi = bisect_right(decs, p[1]+tol)
        checks += hi-lo
        if checks > MAX_CHECKS:
            raise ValueError("Too many comparisons. Reduce radius or tile with overlapping margins.")
        hits = []
        for j in order[lo:hi]:
            sep = _separation(p, b[j])
            if sep <= radius + 1e-9:
                hits.append((sep, j))
                degree[j] += 1
                pairs += 1
                if pairs > MAX_PAIRS:
                    raise ValueError("Too many candidate pairs. Narrow the search.")
        edges.append(sorted(hits))

    decisions = []
    counts = dict(unique=0, ambiguous=0, unmatched=0)
    for i, hits in enumerate(edges):
        status = "unmatched"
        if hits:
            status = "unique" if len(hits) == degree[hits[0][1]] == 1 else "ambiguous"
        counts[status] += 1
        candidates = []
        for sep, j in hits[:max_candidates]:
            raw = _separation((catalog_a[i]["ra_deg"], catalog_a[i]["dec_deg"]),
                              (catalog_b[j]["ra_deg"], catalog_b[j]["dec_deg"]))
            candidates.append(dict(b_index=j, separation_arcsec=round(sep, 7),
                                   raw_arcsec=round(raw, 7), competing_a=degree[j]-1))
        decisions.append(dict(a_index=i, status=status, candidate_count=len(hits),
                              truncated=len(hits)>max_candidates, candidates=candidates))
    return dict(policy="isolated-pairs-v1", radius_arcsec=radius,
                epochs_jyear=dict(a=epoch_a, b=epoch_b, target=target_epoch),
                counts=counts, b_without_candidates=len(b)-len(degree), decisions=decisions)
