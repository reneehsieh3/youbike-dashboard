import io
import zipfile
from pathlib import Path
import pandas as pd
import requests

TAIPEI_TRIP_API = (
    "https://data.taipei/api/v1/dataset/"
    "1105750a-e8f5-4b89-9f7f-006493bb6de7?scope=resourceAquire&limit=100"
)

STATIONS_CSV = Path("data/processed/stations_cleaned.csv")
OUT_DIR = Path("data/processed")


def download_taipei_trips() -> pd.DataFrame:
    print("1. 正在向臺北市資料大平臺取得租借紀錄下載連結...")
    resp = requests.get(TAIPEI_TRIP_API, timeout=20)
    resp.raise_for_status()
    rows = resp.json()["result"]["results"]

    url_col = next(c for c in rows[0] if "url" in c.lower())
    target_row = rows[0]  
    file_url = target_row[url_col].strip()
    print(f"   下載資源：{target_row.get('項目', file_url)}")

    raw_bytes = requests.get(file_url, timeout=300).content

    if zipfile.is_zipfile(io.BytesIO(raw_bytes)):
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            csv_name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
            print(f"   解壓縮讀取：{csv_name}")
            raw_bytes = zf.read(csv_name)

    for enc in ["utf-8-sig", "utf-8", "big5", "cp950"]:
        try:
            df = pd.read_csv(
                io.BytesIO(raw_bytes),
                encoding=enc,
                usecols=[0, 1, 2, 3],
                names=["borrow_time", "borrow_station", "return_time", "return_station"],
                header=0,
            )
            print(f"   原始借還紀錄共 {len(df):,} 筆")
            return df
        except UnicodeDecodeError:
            continue
    raise ValueError("無法解析 CSV 編碼，請檢查下載檔案格式。")


def clean_and_build_od(df: pd.DataFrame) -> None:
    print("2. 清理異常租借紀錄（依企劃書規則：同站 <= 1 分鐘、或 > 24 小時）...")
    df["borrow_dt"] = pd.to_datetime(df["borrow_time"], errors="coerce")
    df["return_dt"] = pd.to_datetime(df["return_time"], errors="coerce")
    df = df.dropna(subset=["borrow_dt", "return_dt"]).copy()

    df = df.drop_duplicates()

    duration_sec = (df["return_dt"] - df["borrow_dt"]).dt.total_seconds()
    same_station = df["borrow_station"] == df["return_station"]

    invalid = (duration_sec < 0) | (duration_sec > 86400) | (same_station & (duration_sec <= 60))
    print(f"   剔除異常與重複後剩餘 {(~invalid).sum():,} 筆（異常比例：{invalid.mean():.2%}）")
    df = df[~invalid].copy()

    print("3. 對應站點座標與所屬行政區...")
    st = pd.read_csv(STATIONS_CSV)
    st["clean_name"] = (
        st["station_name"].astype(str).str.replace("YouBike2.0_", "", regex=False).str.strip()
    )
   
    lookup = st.drop_duplicates("clean_name").set_index("clean_name")[
        ["county", "town", "lon", "lat"]
    ]

    for side in ["borrow", "return"]:
        df[f"{side}_clean"] = (
            df[f"{side}_station"].astype(str).str.replace("YouBike2.0_", "", regex=False).str.strip()
        )

    df = df.join(lookup.add_prefix("o_"), on="borrow_clean")
    df = df.join(lookup.add_prefix("d_"), on="return_clean")

    miss = df["o_town"].isna() | df["d_town"].isna()
    print(f"   對應不到站點座標而剔除的比例：{miss.mean():.2%}")
    df = df[~miss].copy()

    df_tpe = df[(df["o_county"] == "臺北市") & (df["d_county"] == "臺北市")].copy()

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    od_district = (
        df_tpe.groupby(["o_town", "d_town"], as_index=False)
        .size()
        .rename(columns={"size": "trips"})
        .sort_values("trips", ascending=False)
    )
    od_district_path = OUT_DIR / "taipei_od_district.csv"
    od_district.to_csv(od_district_path, index=False, encoding="utf-8-sig")

    od_top100_routes = (
        df_tpe.groupby(
            ["borrow_clean", "o_town", "o_lon", "o_lat", "return_clean", "d_town", "d_lon", "d_lat"],
            as_index=False,
        )
        .size()
        .rename(columns={"size": "trips"})
        .sort_values("trips", ascending=False)
        .head(3000)
    )
    od_routes_path = OUT_DIR / "taipei_top100_routes.csv"
    od_top100_routes.to_csv(od_routes_path, index=False, encoding="utf-8-sig")

    print("\n✅ 全部完成！已產出兩份分析用檔案：")
    print(f"   1. 行政區起訖矩陣資料（圖④用）：{od_district_path}（共 {len(od_district)} 組區對）")
    print(f"   2. 前 100 大流向路線（圖⑤用）：{od_routes_path}（含起訖經緯度）")


if __name__ == "__main__":
    raw_df = download_taipei_trips()
    clean_and_build_od(raw_df)