# Multi-band terrain coverage in QGIS via OGC API – Coverages

Experiment: serve a large multi-band raster (terrain `z_m`, `slope_deg`, `aspect_deg`; eventually ~100 bands) through pygeoapi and view it live in QGIS using GDAL's `OGCAPI:` driver.

**Outcome:** It works functionally (3 distinct bands in QGIS), but rendering is too slow for practical use. This document records the approach, the findings and the alternatives.

## Setup

| Part | Location |
|------|----------|
| Collection `terrengdata-hoyde` | `pygeoapi/pygeoapi-config.yml` |
| Custom coverage provider | `pygeoapi/rasterio_scaled.py` (`ScaledRasterioProvider`) |
| Rangetype endpoint and link hook | `pygeoapi/entrypoint.py` |
| Data | `pygeoapi/data/mosaic/` |

Data layout:

- `height/` – six 640×480 Float32 COG tiles (`z_m`, nodata -9999, EPSG:25833, 10 m grid) plus `mosaic.vrt`.
- `slope_aspect/` – six Int16 COG tiles (`slope_deg`, `aspect_deg`) plus `mosaic.vrt`.
- `terrain.vrt` – stacks the two mosaics into one 3-band VRT; this is what the provider serves.

A GeoTIFF has one dtype for all bands, so differing dtypes are kept in separate tiles and combined by a VRT.

QGIS connection: `OGCAPI:http://localhost:5001/collections/terrengdata-hoyde` with `API=COVERAGE`.

## Findings

### pygeoapi 0.24.0 limitations
- The `map` provider (MapScript) only reads raster natively for `.tif`/`.shp`; a `.vrt` is sent to the OGR vector driver. Use `tileindex: true` with a shapefile of tile footprints for mosaics.
- `/map` renders one fixed band and cannot select bands per request. Colour consistency across tiles needs a fixed `DATARANGE` style instead of the provider's default `SCALE=AUTO`.
- The data CRS comes from `options.projection`, not `storage_crs`. With no bbox, a world CRS84 bbox is transformed to `storage_crs`, which yields an invalid extent (`setExtent(): Given map extent is invalid`).
- The coverage API ignores `scaleSize` and does not pass unknown query params to the provider.
- There is no `/coverage/rangetype` or domainset endpoint.

### GDAL `OGCAPI:` driver behaviour (coverage mode)
- Builds a WMS-style dataset with 256×256 blocks, requesting `bbox=...&scaleSize=Lat(h),Long(w)` in EPSG:4326. Without `scaleSize` support, reads fail with `IReadBlock failed`.
- Band count and data type come only from the range type (`rangeType` in the collection JSON, or a link with rel `http://www.opengis.net/def/rel/ogc/1.0/coverage-rangetype`). Without it GDAL assumes one Float32 band, so QGIS showed only the height band.
- The first field's `dataType` is applied to all bands. Band names are never set, so QGIS shows "Band N".
- Responses are cached in `~/.cache/gdalwmscache` (keyed by URL). After the response shape changed, QGIS showed three identical bands until the cache was cleared. Use `CACHE=NO` when testing.
- The driver is experimental.

## Implementation

1. **`ScaledRasterioProvider`** – honours `scaleSize`/`scale-size` (max 4096 px per axis). Reprojects and resamples each band onto the requested grid, using a common promoted dtype and per-band nodata, and returns a DEFLATE GeoTIFF. Band descriptions become field titles.
2. **Rangetype endpoint** – `/collections/<id>/coverage/rangetype`, plus an `after_request` hook that adds the `coverage-rangetype` link to the collection JSON, for collections using the scaled provider.
3. **Packaging** – `rasterio_scaled.py` is COPYed in the Dockerfile and bind-mounted in `dev/docker-compose.yml`. Changes to `entrypoint.py` need `docker compose up -d --build`.

Verification: `GET .../coverage?f=GTiff&bbox=23.6,68.9,23.7,68.95&scaleSize=Lat(128),Long(256)` returns 3 Float32 bands.

## Why it is slow

- A single 256×256 block takes about 0.1 s server side. QGIS requests many blocks per view, and every request returns all bands, even those not displayed.
- Per-block cost: reading three source bands, warping from EPSG:25833 to EPSG:4326, and encoding a GeoTIFF.
- pygeoapi runs one gevent worker (`WSGI_WORKERS=1`), and warping is CPU-bound, so requests are serialised. `WSGI_WORKERS=4` was suggested but not applied.
- At ~100 bands a 256×256 Float32 block is about 26 MB uncompressed, which makes the approach worse, not better.
- GDAL's driver does no band subsetting.
- Bilinear resampling is applied to all bands, which is wrong for circular or categorical data such as aspect (nearest would be needed).

## Alternatives

| Option | Notes |
|--------|-------|
| Serve COGs directly (`/vsicurl/`, or a static file server) | QGIS reads only the needed windows, overviews and bands natively. Likely the fastest and simplest; no reprojection on the server. |
| WMS/WCS (MapServer, GeoServer) | Per-band rendering and band selection (`RangeSubset`), mature caching. |
| Tile/`map` server with per-band styles | Pre-rendered single-band views; cheap, but no raw values. |
| Keep this approach, optimise | More workers, band subsetting (`properties`), cache pre-reprojected EPSG:4326 overviews, nearest resampling for aspect. |

## Other notes
- `package-lock.json` was changed by running `npm install` with npm 10 (drops `libc` fields). Restore it and use Node 26 / npm 11, matching the Dockerfile.
- The Docker image does not include `data/mosaic/`; mount it in production.
- The `terrengdata-hoyde` description and keywords still mention only `z_m`.
