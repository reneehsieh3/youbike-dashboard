"""頁面 1：站點與接駁現況（余如雁設計）

全臺 YouBike 2.0 站點分布、與軌道／公車的接駁距離、各行政區每萬人車柱數排行。
公車接駁模式需要 stations_cleaned.csv 含公車欄位（nearest_bus_dist_m 等），沒有時自動隱藏。
"""
import os

import pandas as pd
import plotly.express as px
import pydeck as pdk
import streamlit as st
from plotly.colors import sample_colorscale

st.title("🚲 全臺 YouBike 2.0 站點分布與軌道・公車雙網接駁分析")


@st.cache_data
def load_data(file_mtime: float):
    df_stations = pd.read_csv("data/processed/stations_cleaned.csv")
    df_stations = df_stations.dropna(subset=["lat", "lon", "total_docks"]).copy()
    df_stations["nearest_rail_dist_m"] = df_stations["nearest_rail_dist_m"].fillna(0)
    for c in ["nearest_bus_dist_m", "bus_stops_within_200m"]:
        if c in df_stations:
            df_stations[c] = df_stations[c].fillna(0)

    df_districts = pd.read_csv("data/processed/district_features.csv")
    df_districts = df_districts.dropna(subset=["docks_per_10k_pop"]).copy()

    df_rail = pd.read_csv("data/raw/rail_stations_raw.csv").dropna(subset=["lat", "lon"])
    return df_stations, df_districts, df_rail


df, df_dist, df_rail = load_data(os.path.getmtime("data/processed/district_features.csv"))
has_bus = "nearest_bus_dist_m" in df.columns

# 左側邊欄篩選器
st.sidebar.header("篩選與分析設定")
counties = ["全部縣市"] + sorted(df["county"].dropna().unique().tolist())
selected_county = st.sidebar.selectbox("1. 選擇縣市", counties)

modes = ["軌道接駁 (捷運/輕軌/臺鐵)"] + (["公車接駁 (市區公車/公路客運)"] if has_bus else [])
transit_mode = st.sidebar.radio("2. 選擇接駁分析模式", modes)
if not has_bus:
    st.sidebar.caption("公車接駁：公車站資料合併後開放")

show_rail_overlay = st.sidebar.checkbox("在地圖上標示軌道車站位置", value=True)

if selected_county != "全部縣市":
    filtered_df = df[df["county"] == selected_county].copy()
    filtered_dist = df_dist[df_dist["county"] == selected_county].copy()
    zoom_level = 11
else:
    filtered_df = df.copy()
    filtered_dist = df_dist.copy()
    zoom_level = 7

# 頂部關鍵指標卡片
cols = st.columns(4 if has_bus else 3)
cols[0].metric("總站點數", f"{len(filtered_df):,} 站")
cols[1].metric("總車柱數", f"{int(filtered_df['total_docks'].sum()):,} 柱")
cols[2].metric("平均距最近軌道站", f"{filtered_df['nearest_rail_dist_m'].mean():.0f} 公尺")
if has_bus:
    cols[3].metric("平均距最近公車站", f"{filtered_df['nearest_bus_dist_m'].mean():.0f} 公尺")

# 圖①：全臺／各縣市站點互動地圖
is_rail = transit_mode.startswith("軌道")
color_col = "nearest_rail_dist_m" if is_rail else "nearest_bus_dist_m"
color_range = [0, 1500] if is_rail else [0, 300]
mode_label = "軌道站距離" if is_rail else "公車站距離"

st.subheader(f"📍 {selected_county} YouBike 站點互動地圖（依{mode_label}著色）")
center_coords = {"lat": float(filtered_df["lat"].mean()), "lon": float(filtered_df["lon"].mean())}

# 底圖：有 Mapbox token 就用 Mapbox，沒有就用 Carto
try:
    mapbox_token = st.secrets.get("MAPBOX_TOKEN", "")
except Exception:            # 沒有 .streamlit/secrets.toml 時不要讓程式壞掉
    mapbox_token = ""
MAPBOX_STYLES = {"淺色": "mapbox://styles/mapbox/light-v11",
                 "深色": "mapbox://styles/mapbox/dark-v11",
                 "街道": "mapbox://styles/mapbox/streets-v12",
                 "衛星": "mapbox://styles/mapbox/satellite-streets-v12"}
CARTO_STYLES = {"淺色": "light", "深色": "dark", "街道": "road"}
basemap = st.sidebar.radio("地圖樣式", list(MAPBOX_STYLES if mapbox_token else CARTO_STYLES), horizontal=True)
if not mapbox_token:
    st.sidebar.caption("未設定 Mapbox token，使用 Carto 底圖")

# 站點顏色：Viridis_r，距離越近越黃、越遠越紫（沿用如雁的配色）
pts = filtered_df.copy()
norm = ((pts[color_col] - color_range[0]) / (color_range[1] - color_range[0])).clip(0, 1)
pts["color"] = [[int(float(v)) for v in c[4:-1].split(",")] + [200]
                for c in sample_colorscale("Viridis_r", norm.tolist())]
pts["r"] = 20 + 60 * (pts["total_docks"] / pts["total_docks"].max()) ** 0.5
tip = pts["station_name"] + "｜" + pts.get("county_town", pts["county"]).astype(str) \
      + "｜車柱 " + pts["total_docks"].astype(int).astype(str) \
      + "｜" + mode_label + " " + pts[color_col].round(0).astype(int).astype(str) + " 公尺"
if "nearest_rail_station" in pts:
    tip = tip + "｜最近軌道站 " + pts["nearest_rail_station"].fillna("").astype(str)
pts["tip"] = tip

layers = [pdk.Layer("ScatterplotLayer", pts, get_position="[lon, lat]", get_radius="r",
                    radius_min_pixels=2, radius_max_pixels=9, get_fill_color="color", pickable=True)]

# 疊加軌道車站圖層
if show_rail_overlay:
    lat_min, lat_max = filtered_df["lat"].min() - 0.05, filtered_df["lat"].max() + 0.05
    lon_min, lon_max = filtered_df["lon"].min() - 0.05, filtered_df["lon"].max() + 0.05
    rail_sub = df_rail[df_rail["lat"].between(lat_min, lat_max) & df_rail["lon"].between(lon_min, lon_max)].copy()
    rail_sub["tip"] = rail_sub["station_name"] + " (" + rail_sub["system_name"] + ")"
    layers.append(pdk.Layer("ScatterplotLayer", rail_sub, get_position="[lon, lat]", get_radius=60,
                            radius_min_pixels=3, radius_max_pixels=7, get_fill_color=[230, 57, 70, 220],
                            pickable=True))

view = pdk.ViewState(latitude=center_coords["lat"], longitude=center_coords["lon"], zoom=zoom_level)
if mapbox_token:
    deck = pdk.Deck(layers=layers, initial_view_state=view, tooltip={"text": "{tip}"},
                    map_provider="mapbox", map_style=MAPBOX_STYLES[basemap],
                    api_keys={"mapbox": mapbox_token})
else:
    deck = pdk.Deck(layers=layers, initial_view_state=view, tooltip={"text": "{tip}"},
                    map_provider="carto", map_style=CARTO_STYLES[basemap])
st.pydeck_chart(deck, height=560)
st.caption(f"顏色：{mode_label}（黃＝近、紫＝遠，{color_range[1]} 公尺以上同色）；圓點大小：車柱數。"
           + ("紅點：軌道車站。" if show_rail_overlay else ""))

st.divider()

# 下方雙欄排版：圖② 與 圖③
left_col, right_col = st.columns(2)

# 圖②：各行政區「每萬人車柱數」排行榜
with left_col:
    rank_title = "全臺前 15 名" if selected_county == "全部縣市" else f"{selected_county}各行政區"
    st.subheader(f"📊 {rank_title}：每萬人車柱數排行")
    top_dist = filtered_dist.sort_values("docks_per_10k_pop", ascending=False).head(15)
    bar_hover = {"population": ":,.0f", "station_count": True, "total_docks": True,
                 "stations_per_10k_pop": ":.2f", "docks_per_10k_pop": ":.2f",
                 "avg_rail_dist_m": ":.0f", "avg_bus_dist_m": ":.0f"}
    fig_bar = px.bar(
        top_dist, x="docks_per_10k_pop", y="county_town", orientation="h",
        color="docks_per_10k_pop", color_continuous_scale="Teal",
        hover_data={k: v for k, v in bar_hover.items() if k in top_dist.columns},
        labels={"county_town": "行政區", "docks_per_10k_pop": "每萬人車柱數",
                "stations_per_10k_pop": "每萬人站數", "population": "總人口數", "station_count": "站點數",
                "total_docks": "總車柱數", "avg_rail_dist_m": "平均距軌道(m)", "avg_bus_dist_m": "平均距公車(m)"},
        height=480,
    )
    fig_bar.update_layout(yaxis={"categoryorder": "total ascending"}, coloraxis_showscale=False,
                          margin={"r": 10, "t": 10, "l": 10, "b": 10})
    st.plotly_chart(fig_bar, width="stretch")

# 圖③：軌道／公車距離 vs. 車柱規模分析圖
with right_col:
    if is_rail:
        st.subheader("🚉 軌道距離區間 vs. 單站車柱規模")
        bins = [-1, 200, 500, 1000, float("inf")]
        band_labels = ["200m 以內 (出站即達)", "200–500m (步行 5 分鐘)", "500–1000m (社區接駁)", "1000m 以上 (非軌道區)"]
        filtered_df["dist_band"] = pd.cut(filtered_df["nearest_rail_dist_m"], bins=bins, labels=band_labels)
        x_label = "距離最近軌道站區間"
    else:
        st.subheader("🚌 公車距離區間 vs. 單站車柱規模")
        bins = [-1, 50, 150, 300, float("inf")]
        band_labels = ["50m 以內 (站牌旁無縫轉乘)", "50–150m (步行 2 分鐘)", "150–300m (鄰近街廓)", "300m 以上 (公車稀疏區)"]
        filtered_df["dist_band"] = pd.cut(filtered_df["nearest_bus_dist_m"], bins=bins, labels=band_labels)
        x_label = "距離最近公車站區間"

    fig_box = px.box(filtered_df, x="dist_band", y="total_docks", color="dist_band",
                     category_orders={"dist_band": band_labels},
                     labels={"dist_band": x_label, "total_docks": "單站總車柱數"}, height=480)
    fig_box.update_layout(showlegend=False, margin={"r": 10, "t": 10, "l": 10, "b": 10})
    st.plotly_chart(fig_box, width="stretch")
