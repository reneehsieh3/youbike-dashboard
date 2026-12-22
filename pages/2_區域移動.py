"""頁面 2：區域移動（最早版本的 app.py 搬過來）"""
import os

import numpy as np

import pandas as pd
import plotly.express as px
import pydeck as pdk
import streamlit as st

from src import flow_model as fm

# set_page_config 寫在 app.py（總入口），這裡不用再寫

# 之後可以做調整功能！
TOP_N = 60          # 地圖上畫前＿＿大流向
INTENSITY = 0.5     # 外縣市使用強度（相對臺北）
MIN_ARC = 10        # 每日少於 10 次的跨區流向不畫（避免把很少的移動畫得很明顯）
MAX_KM = 15         # 超過 15 公里的行政區之間視為不會騎 YouBike

# 讀資料 
WATCH = [fm.PATHS[k] for k in ["stations", "districts", "rail", "hourly", "od"]]

@st.cache_data
def load_all(file_mtimes: tuple):
    stations = fm.load_stations()
    rail = fm.load_rail(stations)
    hourly = fm.load_taipei_hourly(stations)
    real_od = fm.load_real_od()
    districts = fm.build_districts(stations, rail)
    beta = 0.6   # 要再想一下
    if real_od is not None:
        beta = fm.calibrate_beta(real_od[(real_od.o_county == "臺北市") & (real_od.d_county == "臺北市")],
                                 districts[districts.county == "臺北市"].reset_index(drop=True))
    return stations, rail, hourly, real_od, districts, beta


mtimes = tuple(os.path.getmtime(p) if p.exists() else 0 for p in WATCH)
stations, rail, hourly, real_od, districts, beta = load_all(mtimes)
counties = sorted(districts["county"].unique(), key=lambda c: (c != "臺北市", c))

#側邊控制欄
st.sidebar.title("控制面板")
county = st.sidebar.selectbox("檢視範圍", ["全臺"] + counties)

st.sidebar.subheader("圖層")
show_bike = st.sidebar.checkbox("YouBike 站點", True)
show_metro = st.sidebar.checkbox("捷運／輕軌站", True)
show_tra = st.sidebar.checkbox("臺鐵車站", False)
show_flow = st.sidebar.checkbox("區域移動（弧線）", county != "全臺", disabled=county == "全臺",
                                help="請先選擇一個縣市")

st.sidebar.subheader("底圖")
MAPBOX_STYLES = {"深色": "mapbox://styles/mapbox/dark-v11",
                 "街道": "mapbox://styles/mapbox/streets-v12",
                 "淺色": "mapbox://styles/mapbox/light-v11",
                 "衛星": "mapbox://styles/mapbox/satellite-streets-v12"}
try:
    mapbox_token = st.secrets.get("MAPBOX_TOKEN", "")
except Exception:            # 沒有 .streamlit/secrets.toml 時不要讓程式壞掉
    mapbox_token = ""
if mapbox_token:
    basemap = st.sidebar.radio("地圖樣式", list(MAPBOX_STYLES), horizontal=True)
else:
    basemap = None
    st.sidebar.caption("未設定 Mapbox token，使用 Carto 底圖")

# 計算區域移動
flows, kind = None, None
if county != "全臺":
    flows, kind = fm.estimate_flows(districts, county, hourly, real_od, beta, INTENSITY, max_km=MAX_KM)

# 標題與指標
st.title("全臺 YouBike 區域移動估計" if county == "全臺" else f"{county} YouBike 區域移動估計")
if county == "全臺":
    st.caption("全臺站點與軌道車站分布。選擇左側縣市可查看該縣市的區域移動。")
else:
    badge = {"真實（逐筆紀錄）": "🟢", "真實總量＋模型流向": "🟡", "模型推估": "🟠"}[kind]
    st.caption(f"{badge} 資料型態：**{kind}**")

sel_st = stations if county == "全臺" else stations[stations["county"] == county]
sel_rail = rail if county == "全臺" else rail[rail["county"] == county]
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("YouBike 站點", f"{len(sel_st):,}")
c2.metric("車柱數", f"{int(sel_st['total_docks'].sum()):,}")
c3.metric("軌道車站", f"{len(sel_rail):,}")
if flows is not None:
    total = flows["trips_day"].sum()
    intra = flows.loc[flows["o_town"] == flows["d_town"], "trips_day"].sum()
    c4.metric("每日騎乘量", f"{total:,.0f} 次")
    c5.metric("同區借還比例", f"{intra / total:.0%}", help="在同一個行政區借車、也在同一區還車的比例")
else:
    c4.metric("涵蓋縣市", f"{stations['county'].nunique()}")

# 地圖 
sel_st = sel_st.assign(tip=sel_st["name"] + "｜車柱 " + sel_st["total_docks"].astype(int).astype(str))
sel_rail = sel_rail.assign(tip=sel_rail["station_name"] + "（" + sel_rail["system_name"] + "）")

layers = []
if show_bike:
    layers.append(pdk.Layer("ScatterplotLayer", sel_st, get_position="[lon, lat]",
                            get_radius="total_docks * 3", radius_min_pixels=1.5,
                            get_fill_color=[255, 200, 0, 160], pickable=True))
for flag, k, color in [(show_metro, "捷運／輕軌", [0, 160, 255, 230]),
                       (show_tra, "臺鐵", [255, 80, 80, 230])]:
    if flag:
        layers.append(pdk.Layer("ScatterplotLayer", sel_rail[sel_rail["kind"] == k],
                                get_position="[lon, lat]", get_radius=120, radius_min_pixels=4,
                                get_fill_color=color, stroked=True, get_line_color=[255, 255, 255],
                                line_width_min_pixels=1, pickable=True))
if show_flow and flows is not None:
    # 同區借還：在行政區中心畫圓，越大＝同區騎乘越多
    same = flows[flows["o_town"] == flows["d_town"]].copy()
    same["r"] = 100 + 25 * np.sqrt(same["trips_day"])
    same["tip"] = (same["o_town"] + " 同區借還：" + same["trips_day"].round(0).astype(int).astype(str) + " 次/日")
    layers.append(pdk.Layer("ScatterplotLayer", same, get_position="[o_lon, o_lat]", get_radius="r",
                            get_fill_color=[255, 255, 255, 50], stroked=True,
                            get_line_color=[255, 255, 255, 180], line_width_min_pixels=1, pickable=True))

    # 跨區移動：只畫每日 MIN_ARC 次以上的，線寬依實際次數（不同縣市可以直接比較）
    arcs = flows[(flows["o_town"] != flows["d_town"]) & (flows["trips_day"] >= MIN_ARC)]
    arcs = arcs.nlargest(TOP_N, "trips_day").copy()
    arcs["w"] = (arcs["trips_day"] / 50).clip(1, 12)
    arcs["tip"] = (arcs["o_town"] + " → " + arcs["d_town"] + "："
                   + arcs["trips_day"].round(0).astype(int).astype(str) + " 次/日")
    layers.append(pdk.Layer("ArcLayer", arcs, get_source_position="[o_lon, o_lat]",
                            get_target_position="[d_lon, d_lat]", get_width="w",
                            get_source_color=[255, 140, 0, 200], get_target_color=[0, 220, 200, 200],
                            pickable=True))

view_src = sel_st if len(sel_st) else stations
view = pdk.ViewState(latitude=float(view_src["lat"].mean()), longitude=float(view_src["lon"].mean()),
                     zoom=6.8 if county == "全臺" else 10.5, pitch=35 if show_flow else 0)
tooltip = {"text": "{tip}"}

if mapbox_token:
    deck = pdk.Deck(layers=layers, initial_view_state=view, tooltip=tooltip,
                    map_provider="mapbox", map_style=MAPBOX_STYLES[basemap],
                    api_keys={"mapbox": mapbox_token})
else:
    deck = pdk.Deck(layers=layers, initial_view_state=view, tooltip=tooltip,
                    map_provider="carto", map_style="dark")
st.pydeck_chart(deck, height=560)
if show_flow and flows is not None and arcs.empty:
    st.info(f"{county}沒有每日 {MIN_ARC} 次以上的跨區移動，騎乘幾乎都在同一區內借還。")
st.caption("黃點：YouBike（大小＝車柱數）　藍點：捷運／輕軌　紅點：臺鐵　"
           f"白圈：同區借還（越大越多）　弧線：跨區移動，橘色起點 → 青色終點（只畫每日 {MIN_ARC} 次以上）")

# 全臺：各縣市排行
if county == "全臺":
    st.subheader("各縣市站點概況")
    summary = districts.groupby("county", as_index=False).agg(
        站點數=("n_stations", "sum"), 車柱數=("docks", "sum"), 人口=("population", "sum"))
    summary["每萬人車柱數"] = (summary["車柱數"] / summary["人口"] * 1e4).round(1)
    st.plotly_chart(px.bar(summary.sort_values("每萬人車柱數"), x="每萬人車柱數", y="county",
                           orientation="h", labels={"county": ""}, height=420), width="stretch")
    st.stop()

# 縣市：分頁 
tab1, tab2, tab3 = st.tabs(["區域移動矩陣", "時段型態", "模型說明"])

with tab1:
    mat = flows.pivot_table(index="o_town", columns="d_town", values="trips_day", aggfunc="sum").round(0)
    fig = px.imshow(mat, text_auto=".0f", color_continuous_scale="YlGnBu", aspect="auto",
                    labels={"x": "還車行政區", "y": "借車行政區", "color": "次/日"},
                    height=max(420, 26 * len(mat)))
    st.plotly_chart(fig, width="stretch")
    if kind != "真實（逐筆紀錄）":
        st.info("此矩陣的流向為模型推估。目前只有臺北市有真實起訖資料，模型的距離衰減參數 β 已用臺北真實資料校正。")

with tab2:
    if county == "臺北市":
        hm = hourly[hourly["county"] == county].pivot_table(index="town", columns="hour", values="net_day").round(1)
        st.plotly_chart(px.imshow(hm, color_continuous_scale="RdBu", color_continuous_midpoint=0, aspect="auto",
                                  labels={"x": "小時", "y": "", "color": "淨流量 次/日"}, height=460),
                        width="stretch")
        st.caption("真實資料：115 年 9 月逐筆借還紀錄。藍＝還車多於借車（車堆積），紅＝借車多於還車（缺車）。")
    else:
        prof = fm.hourly_profile(hourly)
        est = pd.DataFrame({"小時": range(24), "預估騎乘量": (prof * flows["trips_day"].sum()).round(0)})
        st.plotly_chart(px.bar(est, x="小時", y="預估騎乘量", height=380), width="stretch")
        st.caption("外縣市沒有逐時資料，套用臺北市的 24 小時騎乘分布估計。")

with tab3:
    st.markdown(f"""
- **模型**：雙重約束重力模型　T<sub>ij</sub> = A<sub>i</sub>O<sub>i</sub> · B<sub>j</sub>D<sub>j</sub> · e<sup>−β d<sub>ij</sub></sup>
- **O、D（各區借出、還入總量）**：臺北市用 9 月逐筆紀錄的真實數字；外縣市用車柱數 × 臺北每車柱每日騎乘
  （{fm.taipei_rate(districts, hourly):.2f} 次）× 使用強度 {INTENSITY} 估計。
- **d（距離）**：行政區中心（站點平均座標）間的直線距離；同區騎乘用站點到中心的平均距離。
- **β = {beta:.2f}**：{"已用臺北真實起訖資料校正（讓模型平均騎乘距離＝實際平均），所有縣市共用" if real_od is not None else "尚未校正，為預設值"}。
""", unsafe_allow_html=True)

    # 臺北有真實起訖資料時：比較「模型推估」與「真實」
    if county == "臺北市" and real_od is not None:
        st.markdown("#### 模型驗證：臺北真實流向 vs. 模型推估")
        model_f, _ = fm.estimate_flows(districts, county, hourly, None, beta, INTENSITY, max_km=MAX_KM)
        real_s = real_od[(real_od["o_county"] == county) & (real_od["d_county"] == county)] \
            .set_index(["o_town", "d_town"])["trips_day"]
        model_s = model_f.set_index(["o_town", "d_town"])["trips_day"]
        model_s = model_s * real_s.sum() / model_s.sum()        # 總量對齊後比較分配是否正確
        cmp = pd.concat([real_s.rename("真實"), model_s.rename("模型")], axis=1).fillna(0).reset_index()
        same = cmp["o_town"] == cmp["d_town"]
        cpc = 2 * np.minimum(cmp["真實"], cmp["模型"]).sum() / (cmp["真實"].sum() + cmp["模型"].sum())
        v1, v2, v3, v4 = st.columns(4)
        v1.metric("真實同區借還比例", f"{cmp.loc[same, '真實'].sum() / cmp['真實'].sum():.0%}")
        v2.metric("模型同區借還比例", f"{cmp.loc[same, '模型'].sum() / cmp['模型'].sum():.0%}")
        v3.metric("CPC（流向重疊比例）", f"{cpc:.0%}", help="模型與真實流向重疊的部分佔總量的比例，越接近 100% 越好")
        v4.metric("相關係數", f"{np.corrcoef(cmp['真實'], cmp['模型'])[0, 1]:.3f}")
        cmp["類型"] = np.where(same, "同區借還", "跨區移動")
        cmp["路線"] = cmp["o_town"] + " → " + cmp["d_town"]
        fig = px.scatter(cmp, x="真實", y="模型", color="類型", hover_name="路線", log_x=True, log_y=True,
                         labels={"真實": "真實每日騎乘（次，對數）", "模型": "模型推估每日騎乘（次，對數）"}, height=420)
        lo, hi = max(cmp[["真實", "模型"]].min().min(), 0.1), cmp[["真實", "模型"]].max().max()
        fig.add_shape(type="line", x0=lo, y0=lo, x1=hi, y1=hi, line=dict(dash="dash", color="gray"))
        st.plotly_chart(fig, width="stretch")
        st.caption("每個點是一組「起點區 → 終點區」。越靠近虛線，模型推估越接近真實。地圖與矩陣目前顯示的是真實資料。")
