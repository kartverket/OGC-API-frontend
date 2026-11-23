"""Rasterio coverage provider with support for `scaleSize` (and `scale-size`).

GDAL's OGCAPI driver (and therefore QGIS) reads coverages in blocks by requesting
`bbox` plus `scaleSize=Lat(h),Long(w)` and expects a GeoTIFF with exactly that pixel
size covering exactly that bbox. pygeoapi's own coverage handler ignores `scaleSize`,
so this provider reads it from the current Flask request and resamples/reprojects
the source data onto the requested grid. Requests without `scaleSize` behave as in
the stock RasterioProvider.
"""

import logging
import re

import numpy as np
import rasterio
from flask import has_request_context, request
from pyproj import CRS
from pygeoapi.provider.base import ProviderQueryError
from pygeoapi.provider.rasterio_ import RasterioProvider
from rasterio.enums import Resampling
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds
from rasterio.warp import reproject

LOGGER = logging.getLogger(__name__)

MAX_DIMENSION = 4096
_AXIS_SIZE = re.compile(r'\s*([A-Za-z_]+)\s*\(\s*(\d+)\s*\)\s*')
_X_AXES = {'x', 'e', 'east', 'lon', 'long', 'longitude'}
_Y_AXES = {'y', 'n', 'north', 'lat', 'latitude'}


def _requested_size():
    """Return (width, height) from the scaleSize request parameter, or None."""
    if not has_request_context():
        return None

    raw = request.args.get('scaleSize') or request.args.get('scale-size')
    if not raw:
        return None

    width = height = None
    for axis, size in _AXIS_SIZE.findall(raw):
        axis = axis.lower()
        if axis in _X_AXES:
            width = int(size)
        elif axis in _Y_AXES:
            height = int(size)

    if not width or not height:
        raise ProviderQueryError('scaleSize must give a size for both axes')
    if width > MAX_DIMENSION or height > MAX_DIMENSION:
        raise ProviderQueryError(f'scaleSize is limited to {MAX_DIMENSION} pixels per axis')

    return width, height


def _to_crs(value):
    if isinstance(value, int):
        return CRS.from_epsg(value)
    return CRS.from_user_input(value)


_OGC_DATA_TYPES = {
    'uint8': 'unsignedByte',
    'int16': 'signedShort',
    'uint16': 'unsignedShort',
    'int32': 'signedInt',
    'uint32': 'unsignedInt',
    'float32': 'float32',
    'float64': 'float64',
}


def build_range_type(provider):
    """Build an OGC API - Coverages range type document for a rasterio provider.

    pygeoapi has no rangetype resource, and GDAL's OGCAPI driver falls back to a
    single Float32 band without one. GDAL applies the first field's data type to
    every band, so all fields advertise the common type that scaled responses use.
    """
    dtype = np.result_type(*provider._data.dtypes).name
    data_type = _OGC_DATA_TYPES.get(dtype, 'float64')

    return {
        'type': 'DataRecord',
        'field': [
            {
                'type': 'Quantity',
                'id': index,
                'name': field.get('title') or f'band_{index}',
                'definition': f'http://www.opengis.net/def/dataType/OGC/0/{data_type}',
                'encodingInfo': {'dataType': f'http://www.opengis.net/def/dataType/OGC/0/{data_type}'},
            }
            for index, field in provider.fields.items()
        ],
    }


class ScaledRasterioProvider(RasterioProvider):
    """RasterioProvider that resamples to the grid requested by `scaleSize`."""

    def get_fields(self):
        if not self._fields:
            super().get_fields()
            for index, description in zip(self._data.indexes, self._data.descriptions):
                if description:
                    self._fields[str(index)]['title'] = description
        return self._fields

    def query(
        self, properties=[], subsets={}, bbox=None, bbox_crs=4326, datetime_=None, format_='json', **kwargs
    ):
        size = _requested_size()
        if size is None or not bbox or format_ == 'json':
            return super().query(
                properties=properties,
                subsets=subsets,
                bbox=bbox,
                bbox_crs=bbox_crs,
                datetime_=datetime_,
                format_=format_,
                **kwargs,
            )

        return self._query_scaled(properties, bbox, bbox_crs, size)

    def _query_scaled(self, properties, bbox, bbox_crs, size):
        width, height = size
        minx, miny, maxx, maxy = bbox
        dst_crs = _to_crs(bbox_crs)
        dst_transform = from_bounds(minx, miny, maxx, maxy, width, height)

        indexes = [int(band) for band in properties] if properties else list(self._data.indexes)

        with rasterio.open(self.data) as src:
            # GeoTIFF has one data type for all bands, so mixed-type bands (e.g. float
            # height + integer slope/aspect) are promoted to a common type.
            dtype = np.result_type(*[src.dtypes[i - 1] for i in indexes]).name
            nodata = src.nodatavals[indexes[0] - 1]
            if nodata is None:
                nodata = np.nan if dtype.startswith('float') else 0

            out_image = np.full((len(indexes), height, width), nodata, dtype=dtype)
            for position, index in enumerate(indexes):
                reproject(
                    source=rasterio.band(src, index),
                    destination=out_image[position],
                    dst_transform=dst_transform,
                    dst_crs=dst_crs,
                    src_nodata=src.nodatavals[index - 1],
                    dst_nodata=nodata,
                    resampling=Resampling.bilinear,
                )

        profile = {
            'driver': 'GTiff',
            'dtype': dtype,
            'count': len(indexes),
            'width': width,
            'height': height,
            'crs': dst_crs,
            'transform': dst_transform,
            'nodata': nodata,
            'compress': 'deflate',
        }
        if dtype.startswith('float'):
            profile['predictor'] = 3

        with MemoryFile() as memfile:
            with memfile.open(**profile) as dest:
                dest.write(out_image)
            return memfile.read()
