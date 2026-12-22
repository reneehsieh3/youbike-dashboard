import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.flow_model import PATHS  # noqa: E402

RAW = PATHS["stations"].parent.parent / "raw" / "hsinchu_usage.xlsx"
OUT = PATHS["stations"].parent / "hsinchu_station_daily.csv"


def main():
    df = pd.read_excel(RAW, dtype=str)
    month = sys.argv[1] if len(sys.argv) > 1 else df["所屬年月"].max()
    df = df[df["所屬年月"] == month].copy()
    print(f"月份：{month}，站點數：{len(df)}")

    # 每日使用筆數：「停運」「未啟用」「-」視為當天沒有營運，不列入平均
    day_cols = [c for c in df.columns if c.startswith("日期")]
    days = df[day_cols].apply(lambda s: pd.to_numeric(s.str.replace(",", ""), errors="coerce"))
    df["營運天數"] = days.notna().sum(axis=1)
    df["每日平均"] = days.mean(axis=1)          # 只平均有營運的日子
    df = df[df["營運天數"] > 0]

    # 用站點編號對應到站點資料，取得行政區與座標
    st = pd.read_csv(PATHS["stations"], dtype={"station_id": str})
    st = st[st["county"] == "新竹市"][["station_id", "station_name", "town", "lat", "lon", "total_docks"]]
    out = df.merge(st, left_on="場站編號", right_on="station_id", how="left")
    miss = out["town"].isna()
    if miss.any():
        print(f"對應不到站點資料而剔除：{miss.sum()} 站", out.loc[miss, "場站名稱"].tolist())
    out = out[~miss]

    out = out[["所屬年月", "station_id", "station_name", "town", "lat", "lon", "total_docks", "營運天數", "每日平均"]]
    out.to_csv(OUT, index=False, encoding="utf-8-sig")

    summary = out.groupby("town").agg(站數=("station_id", "size"), 每日借用總量=("每日平均", "sum"),
                                      每站每日平均=("每日平均", "mean")).round(1)
    print(summary.to_string())
    print(f"→ {OUT.relative_to(PATHS['stations'].parent.parent.parent)}")


if __name__ == "__main__":
    main()
