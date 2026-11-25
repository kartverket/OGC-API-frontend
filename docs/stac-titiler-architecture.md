# STAC discovery and tile serving: POC and target architecture

Follow-up to [multi-band-coverage-qgis.md](multi-band-coverage-qgis.md). Serving multi-band terrain data as OGC API – Coverages was too slow, so we tried **STAC** for discovery and **TiTiler** for tiles.

## Two separate concepts

| Concern | Question it answers | Component |
|---------|---------------------|-----------|
| Search and discovery | Which data exists, where, and where are the files? | STAC API (metadata only, no pixels) |
| Tile serving | Give me a picture of this area, in this style | TiTiler (reads COGs, returns PNG tiles) |

They can be used independently or linked. In the current POC they are **not** linked: TiTiler renders `terrain.vrt`, which already holds all tiles, and does not read STAC.

## Current POC

```
COGs ──► nginx :8081 (range requests, CORS)
  │
  ├──► TiTiler :8000 ──► XYZ layers in QGIS   (reads terrain.vrt directly)
  │
  └──► build_items.py ──► items.geojson ──► pygeoapi /stac-api/search
```

Files:

| File | Purpose |
|------|---------|
| `pygeoapi/stac/build_items.py` | Scans `data/mosaic/{height,slope_aspect}/*.tif`, writes one STAC Item per tile with footprint, assets and `raster:bands` |
| `pygeoapi/data/stac/items.geojson` | Generated Items |
| `pygeoapi/pygeoapi-config.yml` | `terrengdata-stac` resource, type `stac-collection`, with a `GeoJSON` provider of type `feature` |
| `dev/docker-compose.yml` | Adds `stac-data` (nginx) and `titiler` (host port 8000 maps to container port 80) |
| `dev/stac-data.nginx.conf` | Static file server for the COGs |

### Why `type: feature`
pygeoapi's `/stac-api/search` only includes `stac-collection` resources that have a `feature` or `record` provider. The `stac` provider type only feeds the static `/stac` browser. The built-in `GeoJSON` provider passes `assets`, `stac_version` and `bbox` through unchanged. A database-backed provider would return columns as `properties` and lose the assets.

### pygeoapi `/stac-api` limitations (0.24.0)
- Supports `bbox`, `datetime`, `limit` and `offset` only. No `ids`, `collections`, `intersects` or CQL2.
- No `/collections` or `/items` endpoints, so QGIS's STAC plugin may reject it (untested).
- File-based and unindexed, so only suitable for a few hundred Items.

### Building the data

1. Put COGs in `data/mosaic/<product>/<tile>.tif`. Use real COGs with overviews.
2. Regenerate the items: `docker compose exec pygeoapi /venv/bin/python /pygeoapi/stac/build_items.py`.
3. Rebuild `terrain.vrt` for TiTiler. The intermediate VRTs must live next to the data (`height/mosaic.vrt`, `slope_aspect/mosaic.vrt`) so the paths are relative. Absolute or `/tmp` paths break in the TiTiler container, which sees the data at `/data` instead of `/pygeoapi/data`.
4. Update the `bbox` extents in the config.

### TiTiler usage

| Purpose | URL |
|---------|-----|
| Elevation | `http://localhost:8000/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=/data/mosaic/terrain.vrt&bidx=1&rescale=339,636&colormap_name=terrain` |
| Hillshade | same path with `&algorithm=hillshade&algorithm_params=%7B%22azimuth%22%3A315%2C%22angle_altitude%22%3A45%2C%22buffer%22%3A3%7D&buffer=3` instead of `rescale` and `colormap_name` |
| Slope / aspect | `bidx=2&rescale=0,90`, and `bidx=3&rescale=0,360&colormap_name=twilight` |

In QGIS, add them as XYZ layers. Put the hillshade above the coloured layer with blend mode **Multiply** and about 50% opacity. Find the `rescale` values from `/cog/statistics?url=...&bidx=1`.

### Pitfalls found
- TiTiler listens on port 80 inside the container, not 8000.
- A tile that is outside the data returns an ~855-byte transparent PNG, which looks like nothing is wrong.
- `/cog/bounds` does not exist in this TiTiler version. Use `/cog/info`.
- The VRT has no overviews, so zoomed-out tiles read full resolution.

## Target architecture (not built)

For a large dataset or standard STAC clients, use the **eoAPI** pattern: stac-fastapi and titiler-pgstac on one pgstac database.

```
COGs (files / object storage)
        ▲ range reads
        │
titiler-pgstac ───┐
                  ├──► Postgres + PostGIS + pgstac schema (Item metadata)
stac-fastapi-pgstac ┘
        ▲                         ▲
 QGIS STAC plugin /          QGIS XYZ layer /
 pystac-client / web UI      frontend map
```

- **Ingest:** write Items into pgstac (`pypgstac load` or the Transactions API) instead of `items.geojson`.
- **Search:** `stac-fastapi-pgstac` implements the full STAC API, including `/collections`, `/search`, CQL2, sort and Transactions. Filtering runs in SQL.
- **Tiles:** `titiler-pgstac` registers a search, then serves `/searches/{id}/tiles/...`. For each tile it finds the intersecting Items, reads only those COGs and mosaics them. No hand-made VRT is needed.

### Consumers

| Consumer | How they use it |
|----------|-----------------|
| Analyst (QGIS, Python) | Search with the STAC plugin or `pystac-client`, then read the COG assets directly. Gets raw values. |
| Map viewer (QGIS, web frontend) | XYZ layers from the tiler, styled server-side. |

A search-only deployment (no tiler) suits analysts who want raw data. It gives no styling, no quick visual overview, and no server-side processing such as hillshade. The frontend and QGIS visualisation need a tiler.

### Things to plan for
- Use a separate database for pgstac, or at least a separate schema, to keep it apart from app data and migrations.
- Define mosaic behaviour for overlapping tiles (`sortby`, pixel selection).
- Hillshade across tile edges needs the `buffer` parameter.
- COGs need overviews and, in production, object storage or a CDN instead of the dev nginx.
- For ~100 bands, put band metadata in `raster:bands` and select with `bidx` or `assets`.
- Check version compatibility between stac-fastapi-pgstac, titiler-pgstac and pgstac against the eoAPI docs.

## Alternatives considered

| Option | Notes |
|--------|-------|
| MapServer / GeoServer | WMS/WMTS/WCS standards, broadest GIS client support, heavier config. Safer if Norwegian SDI standards are required. |
| Pre-rendered tiles (MBTiles, GDAL2Tiles) | Fastest to serve, but fixed styling and no raw values. |
| Client-side COG rendering (`geotiff.js`, OpenLayers) | No tile server, good for web, but not usable from QGIS. |
| pygeoapi coverage / map | Tried first. Coverage was too slow, and `map` renders one fixed band. |

## Status
Working: STAC search through pygeoapi and TiTiler tiles in QGIS from `terrain.vrt`. Not tried: the QGIS STAC plugin against any server, and the pgstac stack.
