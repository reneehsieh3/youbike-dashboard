"""預測模型：估計「每個站點每天被借出幾次」。

為什麼比較站點借出量？
臺中、新竹沒有「從哪站騎到哪站」的資料，只有使用量，所以能驗證的是模型估計的使用量準不準。

兩種模型：
1. 基本重力模型：用車柱數和站點間的距離估計（周邊站點越多、越近，借出量越大）
2. 雙重約束模型：借出量＝車柱數 × 各個勾選因子的影響；因子定義在下面的 FACTORS

共同流程（run_model() 自動處理）：
1. 模型只算出每個站點的「相對大小」
2. 用臺北的真實借出量自動校正比例 k，讓臺北總量剛好對上
3. 外縣市再乘上「使用強度」（外縣市使用率相對於臺北）

新增因子：照最下面的範例，用 @factor(...) 加一個函式，儀表板就會多一個勾選框。
"""
import numpy as np
import pandas as pd

from src.flow_model import haversine_km


def param(key, label, min_value, max_value, default, step):
    """定義一個可以在儀表板上用滑桿調整的參數。"""
    return dict(key=key, label=label, min_value=min_value, max_value=max_value, value=default, step=step)


# ================== 模型 1：基本重力模型 ==================
BASIC_PARAMS = [
    param("alpha", "α：起點站車柱數的影響", 0.0, 2.0, 1.0, 0.1),
    param("beta", "β：周邊站點車柱數的影響", 0.0, 2.0, 1.0, 0.1),
    param("gamma", "γ：距離衰減（越大越不騎遠）", 0.5, 3.0, 1.5, 0.1),
]
BASIC_DESCRIPTION = ("T_ij = k × M_i^α × M_j^β ÷ d_ij^γ，M 為車柱數、d 為站點間距離。"
                     "站點 i 的借出量＝它騎往所有站點的總和，所以周邊站點越多、越近，預測借出量越大。")


def basic_gravity(st, p):
    m = st["total_docks"].to_numpy(dtype=float)
    lat, lon = st["lat"].to_numpy(), st["lon"].to_numpy()
    d = haversine_km(lat[:, None], lon[:, None], lat[None, :], lon[None, :])
    d = np.maximum(d, 0.2)                 # 0.2 公里以內視為 0.2，避免除以 0
    np.fill_diagonal(d, np.inf)            # 不算自己騎回自己
    reach = (m[None, :] ** p["beta"] * d ** -p["gamma"]).sum(axis=1)
    return pd.Series(m ** p["alpha"] * reach, index=st.index)


# ================== 模型 2：雙重約束模型的因子 ==================
FACTORS = {}


def factor(key, label, slider, description, available=True, note=""):
    """登記一個因子。函式回傳每個站點的數值 x，模型會乘上 x^(指數)。"""
    def deco(fn):
        FACTORS[key] = dict(fn=fn, label=label, slider=slider, description=description,
                            available=available, note=note)
        return fn
    return deco


@factor("rail", "離最近軌道站的距離",
        param("rail", "軌道距離的指數（負值＝越靠近車站越多人借）", -1.0, 0.0, -0.29, 0.01),
        "臺北校正結果：−0.29，距離變 2 倍，使用量少約 18%。")
def rail_distance(st):
    d = st["nearest_rail_dist_m"]
    return d.fillna(d.median()).clip(lower=50)


@factor("density", "行政區人口密度",
        param("density", "人口密度的指數（正值＝越密集越多人借）", 0.0, 1.0, 0.46, 0.01),
        "臺北校正結果：0.46，人口密度變 2 倍，使用量多約 38%。")
def population_density(st):
    d = st["pop_density"]
    return d.fillna(d.median()).clip(lower=1)


# 公車站因子：公車站資料尚未涵蓋新竹市，先不開放。資料補齊、算出每站的 bus_count 後再取消註解。
# @factor("bus", "周邊公車站數量",
#         param("bus", "公車站數量的指數", 0.0, 1.0, 0.2, 0.01),
#         "站點周圍公車站越多，轉乘需求越高。")
# def bus_stops(st):
#     return st["bus_count"] + 1


# ---------- 新增因子：複製上面任何一段，改名字、滑桿和計算方式 ----------
# @factor("school", "500 公尺內學校數", param("school", "學校數的指數", 0.0, 1.0, 0.2, 0.01), "說明")
# def school_count(st):
#     return st["school_count"] + 1


def doubly_constrained(st, exponents: dict):
    """雙重約束模型的站點借出量：車柱數 × Π(因子 ^ 指數)。exponents 只放有勾選的因子。"""
    out = st["total_docks"].astype(float)
    for key, power in exponents.items():
        out = out * FACTORS[key]["fn"](st) ** power
    return out


# ================== 共同流程 ==================
def run_model(fn, stations_by_county, taipei_actual, intensity):
    """用臺北校正比例後，回傳各縣市每個站點的每日借出量預測。fn(st) 回傳相對大小。"""
    tp = stations_by_county["臺北市"]
    raw_tp = fn(tp)
    k = taipei_actual.reindex(tp.index).sum() / raw_tp.sum()
    out = {}
    for county, st in stations_by_county.items():
        pred = (raw_tp if county == "臺北市" else fn(st)) * k
        out[county] = pred * (1 if county == "臺北市" else intensity)
    return out
