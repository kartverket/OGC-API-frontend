"""Generate STAC Items (as a GeoJSON FeatureCollection) from the mosaic tiles.

One Item per tile name, with one asset per product directory (height,
slope_aspect). Run inside the pygeoapi container:

    /venv/bin/python /pygeoapi/stac/build_items.py
"""

import argparse
import json
from pathlib import Path

import rasterio
from rasterio.warp import transform_bounds

PRODUCTS = ("height", "slope_aspect")
COLLECTION = "terrengdata-stac"
DATETIME = "2024-01-01T00:00:00Z"


def asset_for(path: Path, href: str) -> dict:
    with rasterio.open(path) as ds:
        bands = [
            {
                "name": ds.descriptions[i] or f"band_{i + 1}",
                "data_type": ds.dtypes[i],
                "nodata": ds.nodatavals[i],
            }
            for i in range(ds.count)
        ]
        return {
            "href": href,
            "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "roles": ["data"],
            "proj:code": ds.crs.to_string(),
            "proj:shape": [ds.height, ds.width],
            "proj:transform": list(ds.transform)[:6],
            "raster:bands": bands,
        }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/pygeoapi/data/mosaic")
    parser.add_argument("--base-url", default="http://localhost:8081/mosaic")
    parser.add_argument("--out", default="/pygeoapi/data/stac/items.geojson")
    args = parser.parse_args()

    root = Path(args.root)
    names = sorted({p.stem for d in PRODUCTS for p in (root / d).glob("*.tif")})

    features = []
    for name in names:
        assets = {}
        bbox = None
        for product in PRODUCTS:
            path = root / product / f"{name}.tif"
            if not path.exists():
                continue
            assets[product] = asset_for(path, f"{args.base_url}/{product}/{name}.tif")
            if bbox is None:
                with rasterio.open(path) as ds:
                    bbox = list(transform_bounds(ds.crs, "EPSG:4326", *ds.bounds))

        west, south, east, north = bbox
        features.append(
            {
                "type": "Feature",
                "stac_version": "1.0.0",
                "stac_extensions": [
                    "https://stac-extensions.github.io/projection/v2.0.0/schema.json",
                    "https://stac-extensions.github.io/raster/v1.1.0/schema.json",
                ],
                "id": name,
                "collection": COLLECTION,
                "bbox": bbox,
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [west, south],
                            [east, south],
                            [east, north],
                            [west, north],
                            [west, south],
                        ]
                    ],
                },
                "properties": {"datetime": DATETIME},
                "assets": assets,
                "links": [],
            }
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"type": "FeatureCollection", "features": features}, indent=2))
    print(f"Wrote {len(features)} items to {out}")


if __name__ == "__main__":
    main()
