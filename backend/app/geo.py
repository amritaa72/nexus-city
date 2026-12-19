"""Projection helpers: metric UTM for analysis, WGS84 lon/lat for GeoJSON."""
from __future__ import annotations

from pyproj import Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform

from .config import GEO_CRS, METRIC_CRS

_to_geo = Transformer.from_crs(METRIC_CRS, GEO_CRS, always_xy=True)
_to_metric = Transformer.from_crs(GEO_CRS, METRIC_CRS, always_xy=True)


def to_geo(geom):
    return transform(_to_geo.transform, geom)


def to_metric(geom):
    return transform(_to_metric.transform, geom)


def xy_to_lonlat(x: float, y: float) -> tuple[float, float]:
    return _to_geo.transform(x, y)


def lonlat_to_xy(lon: float, lat: float) -> tuple[float, float]:
    return _to_metric.transform(lon, lat)


def geo_mapping(metric_geom, ndigits: int = 6) -> dict:
    """GeoJSON geometry (lon, lat order) for a metric geometry, rounded."""
    g = mapping(to_geo(metric_geom))
    return _round(g, ndigits)


def _round(obj, nd):
    if isinstance(obj, float):
        return round(obj, nd)
    if isinstance(obj, (list, tuple)):
        return [_round(v, nd) for v in obj]
    if isinstance(obj, dict):
        return {k: _round(v, nd) for k, v in obj.items()}
    return obj


def metric_shape(geojson_geom: dict):
    return to_metric(shape(geojson_geom))
