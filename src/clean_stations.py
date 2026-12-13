import glob
import os
import geopandas as gpd
import pandas as pd


def normalize_tw_name(text: str) -> str:
    """統一將 '台' 轉為 '臺' 並去除空白，避免行政區比對失敗"""
    if pd.isna(text):
        return ""
    return str(text).replace(" ", "").replace(" ", "").replace("台", "臺").strip()


def load_population_data(csv_path: str) -> pd.DataFrame:
    """讀取內政部各鄉鎮市區人口密度 CSV（自動偵測表頭列）"""
    for enc in ["utf-8-sig", "utf-8", "cp950"]:
        try:
            raw = pd.read_csv(csv_path, header=None, encoding=enc, dtype=str)
            break
        except UnicodeDecodeError:
            continue

    # 尋找包含 site_id 或 區域別 的那一列作為正式欄位名稱
    header_idx = 0
    for i in range(min(5, len(raw))):
        row_str = " ".join(raw.iloc[i].fillna("").tolist())
        if "site_id" in row_str or "區域別" in row_str:
            header_idx = i
            break

    df = raw.iloc[header_idx + 1 :].copy()
    df.columns = raw.iloc[header_idx].str.strip().tolist()

    # 對應欄位名稱（支援英文代碼或中文表頭）
    site_col = "site_id" if "site_id" in df.columns else [c for c in df.columns if "區域" in c][0]
    pop_col = "people_total" if "people_total" in df.columns else [c for c in df.columns if "人口數" in c][0]
    dens_col = "population_density" if "population_density" in df.columns else [c for c in df.columns if "密度" in c][0]

    df = df[[site_col, pop_col, dens_col]].copy()
    df.columns = ["county_town", "population", "pop_density"]

    # 清理數值與過濾非行政區說明列
    df["county_town"] = df["county_town"].apply(normalize_tw_name)
    df["population"] = pd.to_numeric(df["population"].str.replace(",", ""), errors="coerce")
    df["pop_density"] = pd.to_numeric(df["pop_density"].str.replace(",", ""), errors="coerce")
    df = df.dropna(subset=["population"]).drop_duplicates(subset=["county_town"])

    return df


def main():
    print("1. 讀取原始 YouBike 站點資料...")
    df_bike = pd.read_csv("data/raw/bike_stations_raw.csv")
    raw_count = len(df_bike)

    # 去除重複站點、保留 YouBike 2.0、過濾異常經緯度與無效車柱
    df_bike = df_bike.drop_duplicates(subset=["station_uid"])
    df_bike = df_bike[pd.to_numeric(df_bike["service_type"], errors="coerce") == 2]
    df_bike = df_bike[
        df_bike["lon"].between(119.0, 123.0)
        & df_bike["lat"].between(21.5, 25.5)
        & (pd.to_numeric(df_bike["total_docks"], errors="coerce") > 0)
    ].copy()
    print(f"   原始 {raw_count} 筆 -> 清理後保留 {len(df_bike)} 筆營運中 YouBike 2.0 站點")

    # 轉為空間資料格式 (WGS84 / EPSG:4326)
    gdf_bike = gpd.GeoDataFrame(
        df_bike,
        geometry=gpd.points_from_xy(df_bike["lon"], df_bike["lat"]),
        crs="EPSG:4326",
    )

    print("2. 套疊內政部鄉鎮市區界線圖，標註縣市與行政區...")
    shp_files = glob.glob("data/raw/town_shp/*.shp")
    if not shp_files:
        raise FileNotFoundError("找不到 data/raw/town_shp/ 底下的 .shp 檔案，請確認已解壓縮放入！")

    gdf_town = gpd.read_file(shp_files[0]).to_crs("EPSG:4326")
    gdf_town = gdf_town[["COUNTYNAME", "TOWNNAME", "geometry"]].copy()

    gdf_joined = gpd.sjoin(gdf_bike, gdf_town, how="left", predicate="within")
    gdf_joined = gdf_joined.drop(columns=["index_right"]).drop_duplicates(subset=["station_uid"])
    gdf_joined["county"] = gdf_joined["COUNTYNAME"].apply(normalize_tw_name)
    gdf_joined["town"] = gdf_joined["TOWNNAME"].apply(normalize_tw_name)
    gdf_joined["county_town"] = gdf_joined["county"] + gdf_joined["town"]

    print("3. 計算每個站點距離最近捷運／輕軌／臺鐵車站的公尺數...")
    df_rail = pd.read_csv("data/raw/rail_stations_raw.csv").dropna(subset=["lon", "lat"])
    gdf_rail = gpd.GeoDataFrame(
        df_rail[["station_name", "system_name"]],
        geometry=gpd.points_from_xy(df_rail["lon"], df_rail["lat"]),
        crs="EPSG:4326",
    )

    # 轉換為臺灣二度分帶座標 (EPSG:3826)，單位為「公尺」
    bike_3826 = gdf_joined.to_crs("EPSG:3826")
    rail_3826 = gdf_rail.to_crs("EPSG:3826")

    bike_with_rail = gpd.sjoin_nearest(
        bike_3826,
        rail_3826,
        how="left",
        distance_col="nearest_rail_dist_m",
    )
    # 若多座車站距離完全相同，只保留一筆
    bike_with_rail = bike_with_rail.drop_duplicates(subset=["station_uid"]).copy()
    bike_with_rail["nearest_rail_dist_m"] = bike_with_rail["nearest_rail_dist_m"].round(1)

    # 整理最終站點主表欄位
    stations_cleaned = pd.DataFrame(bike_with_rail.drop(columns=["geometry", "index_right", "COUNTYNAME", "TOWNNAME"]))
    stations_cleaned = stations_cleaned.rename(
        columns={
            "station_name_left": "station_name",
            "station_name_right": "nearest_rail_station",
            "system_name": "nearest_rail_system",
        }
    )

    print("4. 合併行政區人口統計，計算每萬人站數與每萬人車柱數...")
    df_pop = load_population_data("data/raw/population_raw.csv")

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

    # 匯出兩張乾淨主表
    os.makedirs("data/processed", exist_ok=True)
    stations_out = "data/processed/stations_cleaned.csv"
    district_out = "data/processed/district_features.csv"

    stations_cleaned.to_csv(stations_out, index=False, encoding="utf-8-sig")
    district_features.to_csv(district_out, index=False, encoding="utf-8-sig")

    print("\n✅ 步驟 2 全部完成！已產出兩份乾淨資料表：")
    print(f"   1. {stations_out}（共 {len(stations_cleaned)} 站）")
    print(f"   2. {district_out}（共 {len(district_features)} 個行政區）")


if __name__ == "__main__":
    main()