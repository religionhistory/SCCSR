"""
Step 3: give every DRH region a world region. Writes ../data_clean/region_data.csv and ../data_clean/region_detailed.csv.

Part 1, the world-region map: every piece of land gets one world region. Inputs in world_region_data/:
  - Natural Earth 10m admin-0 map units (v5.1.1), joined to countries.csv (country code -> world region) on
    ISO_A3_EH. Map units, not countries, so that e.g. French Guiana and Svalbard are separate from France and Norway;
    ISO_A3_EH, not ISO_A3, because ISO_A3 is -99 for France and Norway.
  - extra.csv: map units that countries.csv does not cover (keyed on GU_A3). Antarctica and Bouvet Island are
    deliberately left without a world region.
  - provinces.csv: provinces with a different world region from their country (Natural Earth 10m admin-1, keyed on
    ISO 3166-2), e.g. Kaliningrad. Each is cut out of its map unit and added as its own shape.
  Natural Earth (public domain) downloaded 2026-12-09 and 2026-12-14 from https://www.naturalearthdata.com/.

Part 2, the DRH regions. Rule, per region (its polygon in ../data_raw/region_data.csv):
  1. Fix the polygon where needed (see fix_geometry).
  2. area:          intersect it with the land of each world region and measure the land area per world region in an
                    equal-area projection (Equal Earth, EPSG:8857). The world region with the most land wins. Sea is
                    ignored, and so is land without a world region (Antarctica, Bouvet I.).
  3. nearest_land:  a polygon that touches no land takes the world region of the nearest land (small islands and
                    coastal sites, all within a few km of land).
  4. manual:        a region without a polygon takes its world region from world_region_data/manual.csv.
  5. none:          a region without a polygon and not in manual.csv gets no world region.
  Only regions used by an entry (entry_data.csv) or an answer (answerset.csv) are kept.

Outputs:
  region_data.csv      one row per region and region tag (as before), with world_region and world_region_share
                       (the share of the region's land in that world region; 1 for nearest_land)
  region_detailed.csv  one row per region: world_region, world_region_share, method, land_km2, the share of land in
                       each of the 10 world regions (share_africa, ...), geometry_fix, gis_region (as in the DRH) and
                       gis_region_fixed (with the fixes applied; the same as gis_region where nothing was fixed)
"""
import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.affinity import translate
from shapely.geometry import MultiPolygon, Polygon, box

DATA = "world_region_data"
EQUAL_AREA = "EPSG:8857"  # Equal Earth

# === Part 1: the world-region map =====================================================================================
# map units joined to countries.csv
units = gpd.read_file(f"{DATA}/ne_10m_admin_0_map_units.zip")
units = units[["NAME", "GU_A3", "ISO_A3_EH", "geometry"]].rename(columns={"NAME": "name"})
countries = pd.read_csv(f"{DATA}/countries.csv", encoding="utf-8-sig")  # the file starts with a BOM
countries = countries.rename(columns={"iso_a3": "ISO_A3_EH", "World.Region": "world_region"})
countries["world_region"] = countries["world_region"].str.strip()  # mixed line endings leave a "\r" on some rows
assert countries["ISO_A3_EH"].is_unique, "countries.csv lists a code twice"
land = units.merge(countries[["ISO_A3_EH", "world_region"]], on="ISO_A3_EH", how="left")
covered = set(land.loc[land["world_region"].notna(), "GU_A3"])

# map units that countries.csv does not cover
extra = pd.read_csv(f"{DATA}/extra.csv")
assert not set(extra["GU_A3"]) - set(land["GU_A3"]), "extra.csv has a code that is no map unit"
assert not set(extra["GU_A3"]) & covered, "extra.csv repeats a map unit that countries.csv already covers"
in_extra = land["GU_A3"].isin(extra["GU_A3"])
land.loc[in_extra, "world_region"] = land.loc[in_extra, "GU_A3"].map(extra.set_index("GU_A3")["world_region"])

# provinces with their own world region: cut out of their map unit
provinces = pd.read_csv(f"{DATA}/provinces.csv")
admin1 = gpd.read_file(f"{DATA}/ne_10m_admin_1_states_provinces.zip")
admin1 = admin1[admin1["iso_3166_2"].isin(provinces["iso_3166_2"])][["iso_3166_2", "name", "geometry"]].merge(
    provinces[["iso_3166_2", "world_region"]], on="iso_3166_2")
assert len(admin1) == len(provinces), "provinces.csv has a code that is no Natural Earth province"
pieces = []
for p in admin1.itertuples():
    hit = land[land.intersects(p.geometry)]
    hit = hit[hit.intersection(p.geometry).area > 0]
    assert len(hit) == 1, f"{p.name} ({p.iso_3166_2}) overlaps {len(hit)} map units"
    i = hit.index[0]
    piece = land.loc[[i]].copy()
    piece["geometry"] = piece.geometry.intersection(p.geometry)
    piece[["name", "world_region"]] = [p.name, p.world_region]
    land.loc[i, "geometry"] = land.loc[i, "geometry"].difference(p.geometry)
    pieces.append(piece)
land = pd.concat([land, *pieces], ignore_index=True)

missing = sorted(land.loc[land["world_region"].isna(), "name"])
assert missing == ["Antarctica", "Bouvet I."], f"unexpected land without a world region: {missing}"
land = land[land["world_region"].notna()].reset_index(drop=True)
land_ea = land.to_crs(EQUAL_AREA)
WORLD_REGIONS = sorted(land["world_region"].unique())
assert len(WORLD_REGIONS) == 10, WORLD_REGIONS


# === Part 2: the DRH regions ==========================================================================================
manual = pd.read_csv(f"{DATA}/manual.csv")
region_data = pd.read_csv("../data_raw/region_data.csv")
used = np.union1d(pd.read_csv("../data_clean/entry_data.csv", usecols=["region_id"])["region_id"].dropna(),
                  pd.read_csv("../data_clean/answerset.csv", usecols=["region_id"])["region_id"].dropna())
region_data = region_data[region_data["region_id"].isin(used)]
regions = region_data.drop_duplicates("region_id")[["region_id", "region_name", "gis_region"]]
assert region_data.groupby("region_id")["gis_region"].nunique().max() <= 1, "a region has two polygons"


def polygon_parts(g):
    """The polygons in g, as a list (make_valid and intersections can also return lines and points)."""
    parts = [p for p in shapely.get_parts(g) if isinstance(p, (Polygon, MultiPolygon))]
    return [q for p in parts for q in (p.geoms if isinstance(p, MultiPolygon) else [p])]


def short_way_round(polygon):
    """The polygon read the short way across the 180th meridian (longitudes 0..360) if its outline crosses it (an edge
    jumping more than 180 degrees of longitude) an even, non-zero number of times; otherwise None."""
    x = np.array(polygon.exterior.coords)[:, 0]
    crossings = int((np.abs(np.diff(x)) > 180).sum())
    if crossings == 0 or crossings % 2 == 1:
        return None
    shift = lambda ring: [(lon + 360 if lon < 0 else lon, lat) for lon, lat in ring.coords]
    return Polygon(shift(polygon.exterior), [shift(r) for r in polygon.interiors])


def fix_geometry(text):
    """
    Parse a WKT polygon and fix it. Returns (valid MultiPolygon within longitudes -180..180, list of fixes).
      crossed_180  a part whose outline crosses the 180th meridian an even number of times is read the short way
                   round (e.g. Fiji, Aleut, Chukchee: drawn in the DRH so that they span the globe the other way),
                   then the polygon is cut at the 180th meridian. Parts that never cross (wide polygons) or cross an
                   odd number of times (going round the globe, e.g. "The Globe") are kept as drawn.
      repaired     an invalid polygon (e.g. an outline crossing itself) is repaired with shapely's make_valid.
    Overlapping parts are merged, so land under two parts is counted once.
    """
    g = shapely.from_wkt(text)
    fixes = []
    parts = polygon_parts(g)
    shifted = [short_way_round(p) for p in parts]
    if any(s is not None for s in shifted):
        fixes.append("crossed_180")
        g = MultiPolygon([s if s is not None else p for p, s in zip(parts, shifted)])
    if not g.is_valid:
        fixes.append("repaired")
        g = shapely.make_valid(g)
    if "crossed_180" in fixes:  # cut at the 180th meridian; move the part east of it back to -180..
        east = g.intersection(box(-180, -90, 180, 90))
        west = translate(g.intersection(box(180, -90, 540, 90)), xoff=-360)
        g = MultiPolygon(polygon_parts(east) + polygon_parts(west))
    g = shapely.union_all(polygon_parts(g))
    g = g if isinstance(g, MultiPolygon) else MultiPolygon(polygon_parts(g))
    assert g.is_valid and not g.is_empty, text[:80]
    return g, fixes


rows = []
for r in regions.itertuples():
    row = {"region_id": r.region_id, "region_name": r.region_name, "gis_region": r.gis_region}
    if pd.isna(r.gis_region):
        m = manual.loc[manual["region_id"] == r.region_id, "world_region"]
        row |= {"method": "manual", "world_region": m.iloc[0]} if len(m) else {"method": "none"}
        rows.append(row)
        continue
    g, fixes = fix_geometry(r.gis_region)
    row["geometry_fix"] = "+".join(fixes) or "none"
    # full precision: rounding the coordinates can make a repaired polygon invalid again
    row["gis_region_fixed"] = shapely.to_wkt(g, rounding_precision=-1) if fixes else r.gis_region

    idx = land.sindex.query(g, predicate="intersects")
    pieces = gpd.GeoSeries(land.geometry.iloc[idx].intersection(g).values, crs=land.crs).to_crs(EQUAL_AREA)
    km2 = pd.Series(pieces.area.values / 1e6, index=land["world_region"].iloc[idx].values).groupby(level=0).sum()
    km2 = km2[km2 > 0]
    if len(km2):
        row |= {"method": "area", "land_km2": km2.sum()} | {f"km2_{k}": v for k, v in km2.items()}
    else:  # touches no land: the world region of the nearest land
        g_ea = gpd.GeoSeries([g], crs=land.crs).to_crs(EQUAL_AREA).iloc[0]
        nearest = land_ea["world_region"].iloc[land_ea.sindex.nearest(g_ea, return_all=False)[1][0]]
        row |= {"method": "nearest_land", "land_km2": 0.0, f"km2_{nearest}": 1.0}
    rows.append(row)

out = pd.DataFrame(rows)
has_land = out["method"].isin(["area", "nearest_land"])
km2 = out.reindex(columns=[f"km2_{k}" for k in WORLD_REGIONS]).fillna(0)
km2.columns = WORLD_REGIONS
shares = km2[has_land].div(km2[has_land].sum(axis=1), axis=0)
out.loc[has_land, "world_region"] = shares.idxmax(axis=1)
out.loc[has_land, "world_region_share"] = shares.max(axis=1).round(3)
share_cols = {k: "share_" + k.lower().replace("-", "_").replace(" ", "_") for k in WORLD_REGIONS}
for k, col in share_cols.items():
    out.loc[has_land, col] = shares[k].round(4)
out["land_km2"] = out["land_km2"].round(1)

# --- outputs -----------------------------------------------------------------------------------------------------------
region_data_clean = region_data.merge(out[["region_id", "world_region", "world_region_share"]], on="region_id")
region_data_clean = region_data_clean[[
    "region_id", "region_name", "region_description", "region_tag_id", "region_tag_name", "parent_tag_id", "path",
    "world_region", "world_region_share", "gis_region",
]].drop_duplicates().sort_values("region_id", kind="stable")
region_data_clean.to_csv("../data_clean/region_data.csv", index=False)

out[["region_id", "region_name", "world_region", "world_region_share", "method", "land_km2", *share_cols.values(),
     "geometry_fix", "gis_region", "gis_region_fixed"]].sort_values("region_id").to_csv(
    "../data_clean/region_detailed.csv", index=False)
print(f"world regions: {len(out)} regions", out["method"].value_counts().to_dict(),
      "| geometry fixes:", out["geometry_fix"].value_counts().to_dict())
