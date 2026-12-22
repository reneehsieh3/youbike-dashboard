from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent          
DATA = ROOT / "data"
PATHS = {
    "stations": DATA / "processed" / "stations_cleaned.csv",
    "districts": DATA / "processed" / "district_features.csv",
    "rail": DATA / "raw" / "rail_stations_raw.csv",
    "hourly": ROOT / "youbike_double_north_hourly_summary.csv",
    "od": DATA / "processed" / "taipei_od_district.csv",   # 臺北行政區起訖矩陣（fetch_taipei_od.py 產生）
    "bus": DATA / "processed" / "bus_stops.csv",           
}
DAYS_IN_MONTH = 30 


def clean_name(s: pd.Series) -> pd.Series:
    return s.astype(str).str.replace("YouBike2.0_", "", regex=False).str.strip()


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(a))


# 讀資料
def load_stations() -> pd.DataFrame:
    st = pd.read_csv(PATHS["stations"]).dropna(subset=["lat", "lon", "total_docks"])
    st["name"] = clean_name(st["station_name"])
    return st


def load_rail(stations: pd.DataFrame) -> pd.DataFrame:
    rail = pd.read_csv(PATHS["rail"]).dropna(subset=["lat", "lon"])
    rail["kind"] = np.where(rail["system_name"].eq("臺鐵"), "臺鐵", "捷運／輕軌")
    s_lat, s_lon = stations["lat"].to_numpy(), stations["lon"].to_numpy()
    county, town = [], []
    for la, lo in zip(rail["lat"], rail["lon"]):
        d = haversine_km(la, lo, s_lat, s_lon)
        i = int(np.argmin(d))
        ok = d[i] <= 2
        county.append(stations["county"].iat[i] if ok else None)
        town.append(stations["town"].iat[i] if ok else None)
    rail["county"], rail["town"] = county, town
    return rail


def load_bus() -> pd.DataFrame | None:
    """選用：執行 src/fetch_bus_stops.py 後才會有 data/bus_stops.csv。"""
    p = PATHS["bus"]
    return pd.read_csv(p) if p.exists() else None


def load_taipei_hourly(stations: pd.DataFrame) -> pd.DataFrame:
    """站點×小時的借出／還入（9 月加總）→ 行政區×小時，換算成每日平均。"""
    h = pd.read_csv(PATHS["hourly"])
    lookup = stations.drop_duplicates("name").set_index("name")[["county", "town"]]
    h = h.join(lookup, on="station_name")
    h = h.dropna(subset=["town"])
    g = h.groupby(["county", "town", "hour"], as_index=False)[["out_cnt", "in_cnt"]].sum()
    g[["out_day", "in_day"]] = g[["out_cnt", "in_cnt"]] / DAYS_IN_MONTH
    g["net_day"] = g["in_day"] - g["out_day"]
    return g


def load_real_od() -> pd.DataFrame | None:
    """臺北真實行政區起訖矩陣（一個月加總），換算成每日平均；沒有檔案時回傳 None。"""
    p = PATHS["od"]
    if not p.exists():
        return None
    od = pd.read_csv(p, encoding="utf-8-sig")
    for c in ["o_county", "d_county"]:          # 只有臺北市內的資料時沒有縣市欄位
        if c not in od.columns:
            od[c] = "臺北市"
    od["trips_day"] = od["trips"] / DAYS_IN_MONTH
    return od


# 行政區表 
def build_districts(stations: pd.DataFrame, rail: pd.DataFrame) -> pd.DataFrame:
    g = stations.groupby(["county", "town"])
    d = g.agg(lat=("lat", "mean"), lon=("lon", "mean"),
              docks=("total_docks", "sum"), n_stations=("name", "size")).reset_index()
    st = stations.merge(d[["county", "town", "lat", "lon"]], on=["county", "town"], suffixes=("", "_c"))
    st["r"] = haversine_km(st["lat"], st["lon"], st["lat_c"], st["lon_c"])
    spread = st.groupby(["county", "town"])["r"].mean().rename("spread_km")
    d = d.join(spread, on=["county", "town"])
    d["spread_km"] = d["spread_km"].clip(lower=0.3)

    rc = rail.dropna(subset=["town"]).groupby(["county", "town"]).size().rename("n_rail")
    d = d.join(rc, on=["county", "town"]).fillna({"n_rail": 0})

    fe = pd.read_csv(PATHS["districts"])[["county", "town", "population", "pop_density"]]
    return d.merge(fe, on=["county", "town"], how="left")


def taipei_rate(districts: pd.DataFrame, hourly: pd.DataFrame) -> float:
    """臺北每一個車柱、每天平均被借出幾次。"""
    tp = hourly[hourly["county"] == "臺北市"]
    docks = districts.loc[districts["county"] == "臺北市", "docks"].sum()
    return tp["out_day"].sum() / docks


def hourly_profile(hourly: pd.DataFrame) -> pd.Series:
    """臺北全市借出量的 24 小時分布（加總為 1），套用到沒有資料的縣市。"""
    p = hourly[hourly["county"] == "臺北市"].groupby("hour")["out_day"].sum()
    return (p / p.sum()).reindex(range(24), fill_value=0)


# 雙重約束重力模型!!!!!!
def gravity(origins: np.ndarray, dests: np.ndarray, dist: np.ndarray, beta: float,
            iters: int = 200, max_km: float | None = None) -> np.ndarray:
    """T_ij = A_i O_i B_j D_j exp(-beta d_ij)，以 Furness 疊代讓列和＝O、行和＝D。
    max_km：超過這個距離的行政區之間視為不會騎（YouBike 是短程交通工具）。"""
    f = np.exp(-beta * dist)
    if max_km is not None:
        f = np.where(dist > max_km, 0.0, f)
    dests = dests * origins.sum() / max(dests.sum(), 1e-9)
    b = np.ones(len(dests))
    for _ in range(iters):
        a = 1 / np.maximum(f @ (b * dests), 1e-12)
        b = 1 / np.maximum(f.T @ (a * origins), 1e-12)
    return (a * origins)[:, None] * (b * dests)[None, :] * f


def distance_matrix(d: pd.DataFrame) -> np.ndarray:
    lat, lon = d["lat"].to_numpy(), d["lon"].to_numpy()
    m = haversine_km(lat[:, None], lon[:, None], lat[None, :], lon[None, :])
    np.fill_diagonal(m, d["spread_km"].to_numpy())
    return m


def calibrate_beta(od: pd.DataFrame, d: pd.DataFrame) -> float:
    idx = {t: i for i, t in enumerate(d["town"])}
    m = distance_matrix(d)
    od = od[od["o_town"].isin(idx) & od["d_town"].isin(idx)]
    obs = np.zeros_like(m)
    obs[od["o_town"].map(idx), od["d_town"].map(idx)] = od["trips_day"]
    target = (obs * m).sum() / obs.sum()
    lo, hi = 0.01, 5.0
    for _ in range(40):
        mid = (lo + hi) / 2
        t = gravity(obs.sum(1), obs.sum(0), m, mid)
        if (t * m).sum() / t.sum() > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def estimate_flows(districts: pd.DataFrame, county: str, hourly: pd.DataFrame,
                   real_od: pd.DataFrame | None, beta: float, intensity: float,
                   rail_weight: float = 0.0, growth: float = 0.0, years: int = 0,
                   extra_docks: dict | None = None, max_km: float = 15.0) -> tuple[pd.DataFrame, str]:
    d = districts[districts["county"] == county].reset_index(drop=True).copy()
    extra_docks = extra_docks or {}
    rate = taipei_rate(districts, hourly)
    scale = (1 + growth) ** years

    if county == "臺北市":
        tot = hourly[hourly["county"] == county].groupby("town")[["out_day", "in_day"]].sum()
        O = d["town"].map(tot["out_day"]).fillna(0).to_numpy()
        D = d["town"].map(tot["in_day"]).fillna(0).to_numpy()
        kind = "真實總量＋模型流向"
    else:
        O = d["docks"].to_numpy() * rate * intensity
        D = O.copy()
        kind = "模型推估"
    O, D = np.array(O, dtype=float), np.array(D, dtype=float)

    # 情境：新增車柱（以臺北每車柱騎乘次數換算新增的借還量）
    for town, add in extra_docks.items():
        i = d.index[d["town"] == town]
        add_trips = add * rate * (1 if county == "臺北市" else intensity)
        O[i] += add_trips
        D[i] += add_trips

    if rail_weight > 0:
        D = D * (1 + rail_weight * d["n_rail"].to_numpy() / max(d["n_rail"].max(), 1))

    O, D = O * scale, D * scale
    m = distance_matrix(d)
    T = gravity(O, D, m, beta, max_km=max_km)

    towns = d["town"].to_numpy()
    flows = pd.DataFrame({"o_town": np.repeat(towns, len(towns)), "d_town": np.tile(towns, len(towns)),
                          "trips_day": T.ravel()})

    if county == "臺北市" and real_od is not None and years == 0 and not extra_docks:
        flows = real_od[(real_od["o_county"] == county) & (real_od["d_county"] == county)][
            ["o_town", "d_town", "trips_day"]]
        kind = "真實（逐筆紀錄）"

    c = d.set_index("town")[["lat", "lon"]]
    flows = flows.join(c.add_prefix("o_"), on="o_town").join(c.add_prefix("d_"), on="d_town")
    flows["dist_km"] = haversine_km(flows["o_lat"], flows["o_lon"], flows["d_lat"], flows["d_lon"])
    return flows, kind


def apply_hour(flows: pd.DataFrame, county: str, hour: int | None, hourly: pd.DataFrame) -> pd.DataFrame:
    """把每日流量換成某一小時的流量：臺北用各起點行政區自己的時段分布，其他縣市用臺北全市分布。"""
    if hour is None:
        return flows
    f = flows.copy()
    if county == "臺北市":
        tp = hourly[hourly["county"] == county]
        share = tp.pivot_table(index="town", columns="hour", values="out_day", aggfunc="sum").fillna(0)
        share = share.div(share.sum(1), axis=0)
        f["trips_day"] *= f["o_town"].map(share.get(hour, pd.Series(dtype=float))).fillna(0)
    else:
        f["trips_day"] *= hourly_profile(hourly)[hour]
    return f
