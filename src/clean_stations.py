import glob
import os
import re
import geopandas as gpd
import pandas as pd


def normalize_tw_name(text: str) -> str:
    """移除所有空白與隱藏換行符號，並統一將 '台' 轉為 '臺'"""
    if pd.isna(text):
        return ""
    cleaned = re.sub(r"\s+", "", str(text))
    return cleaned.replace("台", "臺")


def load_population_data(csv_path: str) -> pd.DataFrame:
    """自動相容單欄（區域別/site_id）與雙欄（縣市名稱+鄉鎮市區名稱）的政府人口 CSV"""
    raw = None
    for enc in ["utf-8-sig", "utf-8", "cp950", "big5"]:
        try:
            raw = pd.read_csv(csv_path, header=None, encoding=enc, dtype=str)
            break
        except UnicodeDecodeError:
            continue

    if raw is None:
        raise ValueError("無法讀取 population_raw.csv，請確認檔案為 CSV 格式")

    header_idx = 0
    keywords = ["site_id", "區域別", "COUNTY", "TOWN", "縣市", "鄉鎮", "人口"]
    for i in range(min(10, len(raw))):
        row_str = " ".join(raw.iloc[i].fillna("").tolist())
        if any(k in row_str for k in keywords):
            header_idx = i
            break

    df = raw.iloc[header_idx + 1 :].copy()
    cols = [re.sub(r"\s+", "", str(c)) for c in raw.iloc[header_idx].tolist()]
    df.columns = cols

    if "site_id" in cols:
        site_series = df["site_id"].apply(normalize_tw_name)
    elif any("區域" in c for c in cols):
        site_col = [c for c in cols if "區域" in c][0]
        site_series = df[site_col].apply(normalize_tw_name)
    else:
        county_candidates = [
            c for c in cols
            if ("代碼" not in c and "ID" not in c) and (c == "COUNTY" or "縣市" in c)
        ]
        town_candidates = [
            c for c in cols
            if ("代碼" not in c and "ID" not in c) and (c == "TOWN" or "鄉鎮" in c or "區名" in c)
        ]
        if not county_candidates or not town_candidates:
            raise KeyError(f"無法辨識行政區欄位，目前偵測到的欄位為：{cols}")

        county_s = df[county_candidates[0]].apply(normalize_tw_name)
        town_s = df[town_candidates[0]].apply(normalize_tw_name)
        site_series = pd.Series(
            [t if (c and t.startswith(c)) else (c + t) for c, t in zip(county_s, town_s)],
            index=df.index,
        )

    pop_candidates = [c for c in cols if c in ("people_total", "P_CNT") or "人口數" in c or "總人口" in c]
    dens_candidates = [c for c in cols if c in ("population_density", "P_DEN") or "密度" in c]
    if not pop_candidates:
        raise KeyError(f"無法辨識人口數欄位，目前偵測到的欄位為：{cols}")

    pop_col = pop_candidates[0]
    dens_col = dens_candidates[0] if dens_candidates else pop_col

    out = pd.DataFrame({
        "county_town": site_series,
        "population": pd.to_numeric(df[pop_col].astype(str).str.replace(",", "").str.strip(), errors="coerce"),
        "pop_density": pd.to_numeric(df[dens_col].astype(str).str.replace(",", "").str.strip(), errors="coerce"),
    })

    out = out[(out["county_town"] != "") & out["population"].notna()].drop_duplicates(subset=["county_town"])
    return out


def main():
    print("1. 讀取原始 YouBike 站點資料...")
    df_bike = pd.read_csv("data/raw/bike_stations_raw.csv")
    raw_count = len(df_bike)

    df_bike = df_bike.drop_duplicates(subset=["station_uid"])
    df_bike = df_bike[pd.to_numeric(df_bike["service_type"], errors="coerce") == 2]
    df_bike = df_bike[
        df_bike["lon"].between(119.0, 123.0)
        & df_bike["lat"].between(21.5, 25.5)
        & (pd.to_numeric(df_bike["total_docks"], errors="coerce") > 0)
    ].copy()
    print(f"   原始 {raw_count} 筆 -> 清理後保留 {len(df_bike)} 筆營運中 YouBike 2.0 站點")

    gdf_bike = gpd.GeoDataFrame(
        df_bike,
        geometry=gpd.points_from_xy(df_bike["lon"], df_bike["lat"]),
        crs="EPSG:4326",
    )

    print("2. 套疊內政部鄉鎮市區界線圖，標註縣市與行政區...")
    shp_files = glob.glob("data/raw/town_shp/*.shp")
    if not shp_files:
        raise FileNotFoundError("找不到 data/raw/town_shp/ 底下的 .shp 檔案，請確認已解壓縮放入！")

    # 自動挑選檔案最大的全臺鄉鎮市區界線圖（避開單一鄉鎮小檔案）
    target_shp = max(shp_files, key=os.path.getsize)
    print(f"   使用地圖界線檔：{os.path.basename(target_shp)}")

    gdf_town = gpd.read_file(target_shp)
    if gdf_town.crs is None:
        crs_guess = "EPSG:3826" if gdf_town.total_bounds[0] > 1000 else "EPSG:4326"
        gdf_town = gdf_town.set_crs(crs_guess)
    gdf_town = gdf_town.to_crs("EPSG:4326")

    county_col = [c for c in gdf_town.columns if c.upper() == "COUNTYNAME"][0]
    town_col = [c for c in gdf_town.columns if c.upper() == "TOWNNAME"][0]
    gdf_town = gdf_town[[county_col, town_col, "geometry"]].copy()

    gdf_joined = gpd.sjoin(gdf_bike, gdf_town, how="left", predicate="within")
    gdf_joined = gdf_joined.drop(columns=["index_right"]).drop_duplicates(subset=["station_uid"])
    gdf_joined["county"] = gdf_joined[county_col].apply(normalize_tw_name)
    gdf_joined["town"] = gdf_joined[town_col].apply(normalize_tw_name)
    gdf_joined["county_town"] = gdf_joined["county"] + gdf_joined["town"]

    print("3. 計算每個站點距離最近捷運／輕軌／臺鐵車站的公尺數...")
    df_rail = pd.read_csv("data/raw/rail_stations_raw.csv").dropna(subset=["lon", "lat"])
    gdf_rail = gpd.GeoDataFrame(
        df_rail[["station_name", "system_name"]],
        geometry=gpd.points_from_xy(df_rail["lon"], df_rail["lat"]),
        crs="EPSG:4326",
    )

    bike_3826 = gdf_joined.to_crs("EPSG:3826")
    rail_3826 = gdf_rail.to_crs("EPSG:3826")

    bike_with_rail = gpd.sjoin_nearest(
        bike_3826,
        rail_3826,
        how="left",
        distance_col="nearest_rail_dist_m",
    )
    bike_with_rail = bike_with_rail.drop_duplicates(subset=["station_uid"]).copy()
    bike_with_rail["nearest_rail_dist_m"] = bike_with_rail["nearest_rail_dist_m"].round(1)

    stations_cleaned = pd.DataFrame(bike_with_rail.drop(columns=["geometry", "index_right", county_col, town_col]))
    stations_cleaned = stations_cleaned.rename(
        columns={
            "station_name_left": "station_name",
            "station_name_right": "nearest_rail_station",
            "system_name": "nearest_rail_system",
        }
    )

    print("4. 合併行政區人口統計，計算每萬人站數與每萬人車柱數...")
    df_pop = load_population_data("data/raw/population_raw.csv")
    print(f"   成功讀取人口資料：{len(df_pop)} 筆（範例：{df_pop['county_town'].head(3).tolist()}）")

    district_agg = (
        stations_cleaned[stations_cleaned["county_town"] != ""]
        .groupby(["county", "town", "county_town"], as_index=False)
        .agg(
            station_count=("station_uid", "count"),
            total_docks=("total_docks", "sum"),
            avg_rail_dist_m=("nearest_rail_dist_m", "mean"),
        )
    )
    district_agg["avg_rail_dist_m"] = district_agg["avg_rail_dist_m"].round(1)

    district_features = pd.merge(district_agg, df_pop, on="county_town", how="left")
    district_features["stations_per_10k_pop"] = (
        district_features["station_count"] / district_features["population"] * 10000
    ).round(2)
    district_features["docks_per_10k_pop"] = (
        district_features["total_docks"] / district_features["population"] * 10000
    ).round(2)

    matched = district_features["population"].notna().sum()
    print(f"   成功對應人口統計的行政區：{matched} / {len(district_features)} 區")

    os.makedirs("data/processed", exist_ok=True)
    stations_out = "data/processed/stations_cleaned.csv"
    district_out = "data/processed/district_features.csv"

    stations_cleaned.to_csv(stations_out, index=False, encoding="utf-8-sig")
    district_features.to_csv(district_out, index=False, encoding="utf-8-sig")

    print("\n✅ 步驟 2 重新產出完成！")


if __name__ == "__main__":
    main()