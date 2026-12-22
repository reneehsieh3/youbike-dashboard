"""驗證用的實際資料與誤差指標。"""
import numpy as np
import pandas as pd

from src.flow_model import PATHS, DAYS_IN_MONTH, clean_name

# 臺中市：交通局統計（聯合報 2026/7/17 報導）平均每日約 6 萬多人次租借
TAICHUNG_DAILY = 60000

# 新竹市各站每日使用筆數：政府資料開放平臺 https://data.gov.tw/dataset/67784
# 原始檔放在 data/raw/hsinchu_usage.xlsx，執行 src/build_hsinchu.py 產生下面這個檔案
HSINCHU_FILE = PATHS["stations"].parent / "hsinchu_station_daily.csv"


def taipei_station_actual(stations: pd.DataFrame) -> pd.Series:
    """臺北各站每日平均借出次數（9 月彙總 ÷ 30 天），索引為站名。"""
    h = pd.read_csv(PATHS["hourly"])
    s = h.groupby("station_name")["out_cnt"].sum() / DAYS_IN_MONTH
    tp = set(stations.loc[stations["county"] == "臺北市", "name"])
    return s[s.index.isin(tp)]


def load_hsinchu():
    """回傳（各站每日平均使用量 Series、站點明細 DataFrame、月份）；沒有檔案時回傳 (None, None, None)。"""
    if not HSINCHU_FILE.exists():
        return None, None, None
    df = pd.read_csv(HSINCHU_FILE, dtype={"所屬年月": str, "station_id": str})
    df["name"] = clean_name(df["station_name"])
    month = df["所屬年月"].iloc[0]
    return df.set_index("name")["每日平均"], df, f"{int(month[:4]) - 1911} 年 {int(month[4:])} 月"


def metrics(pred: pd.Series, actual: pd.Series | None, actual_total: float | None = None) -> dict:
    """總量誤差、站點加權誤差（WMAPE）與相關係數。"""
    out = {}
    if actual is not None:
        both = pd.concat([pred.rename("p"), actual.rename("a")], axis=1, join="inner").dropna()
        out["比對站數"] = len(both)
        out["總量誤差"] = both["p"].sum() / both["a"].sum() - 1
        out["站點誤差 WMAPE"] = (both["p"] - both["a"]).abs().sum() / both["a"].sum()
        out["相關係數"] = np.corrcoef(both["p"], both["a"])[0, 1] if len(both) > 2 else np.nan
    elif actual_total is not None:
        out["總量誤差"] = pred.sum() / actual_total - 1
    return out
