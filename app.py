import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="全臺 YouBike 站點分析儀表板", layout="wide")
st.title("🚲 全臺 YouBike 2.0 站點分布與軌道・公車雙網接駁分析")


@st.cache_data
def load_data(file_mtime: float):
    df_stations = pd.read_csv("data/processed/stations_cleaned.csv")
    df_stations = df_stations.dropna(subset=["lat", "lon", "total_docks"]).copy()
    df_stations["nearest_rail_dist_m"] = df_stations["nearest_rail_dist_m"].fillna(0)
    df_stations["nearest_bus_dist_m"] = df_stations["nearest_bus_dist_m"].fillna(0)
    df_stations["bus_stops_within_200m"] = df_stations["bus_stops_within_200m"].fillna(0)

    df_districts = pd.read_csv("data/processed/district_features.csv")
    df_districts = df_districts.dropna(subset=["docks_per_10k_pop"]).copy()

    df_rail = pd.read_csv("data/raw/rail_stations_raw.csv").dropna(subset=["lat", "lon"])
    return df_stations, df_districts, df_rail


df, df_dist, df_rail = load_data(os.path.getmtime("data/processed/district_features.csv"))

# 左側邊欄篩選器
st.sidebar.header("篩選與分析設定")
counties = ["全部縣市"] + sorted(df["county"].dropna().unique().tolist())
selected_county = st.sidebar.selectbox("1. 選擇縣市", counties)

transit_mode = st.sidebar.radio(
    "2. 選擇接駁分析模式",
    ["軌道接駁 (捷運/輕軌/臺鐵/高鐵)", "公車接駁 (市區公車/公路客運)"],
)

show_rail_overlay = st.sidebar.checkbox("在地圖上標示軌道車站位置", value=True)

if selected_county != "全部縣市":
    filtered_df = df[df["county"] == selected_county].copy()
    filtered_dist = df_dist[df_dist["county"] == selected_county].copy()
    zoom_level = 11
else:
    filtered_df = df.copy()
    filtered_dist = df_dist.copy()
    zoom_level = 7

# 頂部 4 張關鍵指標卡片
col1, col2, col3, col4 = st.columns(4)
col1.metric("總站點數", f"{len(filtered_df):,} 站")
col2.metric("總車柱數", f"{int(filtered_df['total_docks'].sum()):,} 柱")
col3.metric("平均距最近軌道站", f"{filtered_df['nearest_rail_dist_m'].mean():.0f} 公尺")
col4.metric("平均距最近公車站", f"{filtered_df['nearest_bus_dist_m'].mean():.0f} 公尺")

# 圖①：全臺／各縣市站點互動地圖
is_rail = transit_mode.startswith("軌道")
color_col = "nearest_rail_dist_m" if is_rail else "nearest_bus_dist_m"
color_range = [0, 1500] if is_rail else [0, 300]
mode_label = "軌道站距離" if is_rail else "公車站距離"

st.subheader(f"📍 {selected_county} YouBike 站點互動地圖（依{mode_label}著色）")
center_coords = {
    "lat": float(filtered_df["lat"].mean()),
    "lon": float(filtered_df["lon"].mean()),
}

fig_map = px.scatter_map(
    filtered_df,
    lat="lat",
    lon="lon",
    color=color_col,
    size="total_docks",
    size_max=14,
    color_continuous_scale="Viridis_r",
    range_color=color_range,
    hover_name="station_name",
    hover_data={
        "county_town": True,
        "total_docks": True,
        "nearest_rail_station": True,
        "nearest_rail_system": True,
        "nearest_rail_dist_m": True,
        "bus_stop_name": True,
        "nearest_bus_dist_m": True,
        "bus_stops_within_200m": True,
        "lat": False,
        "lon": False,
    },
    labels={
        "county_town": "行政區",
        "total_docks": "總車柱數",
        "nearest_rail_station": "最近軌道站",
        "nearest_rail_system": "軌道系統",
        "nearest_rail_dist_m": "距軌道站(公尺)",
        "bus_stop_name": "最近公車站牌",
        "nearest_bus_dist_m": "距公車站(公尺)",
        "bus_stops_within_200m": "200m內公車站數",
    },
    center=center_coords,
    zoom=zoom_level,
    height=560,
)

# 疊加軌道車站圖層（讓臺中、高雄等地的捷運與輕軌站點清楚呈現）
if show_rail_overlay:
    lat_min, lat_max = filtered_df["lat"].min() - 0.05, filtered_df["lat"].max() + 0.05
    lon_min, lon_max = filtered_df["lon"].min() - 0.05, filtered_df["lon"].max() + 0.05
    rail_sub = df_rail[
        df_rail["lat"].between(lat_min, lat_max) & df_rail["lon"].between(lon_min, lon_max)
    ]
    fig_map.add_trace(
        go.Scattermap(
            lat=rail_sub["lat"],
            lon=rail_sub["lon"],
            mode="markers",
            marker=dict(size=8, color="#E63946", opacity=0.85),
            text=rail_sub["station_name"] + " (" + rail_sub["system_name"] + ")",
            hoverinfo="text",
            name="軌道車站 (捷運/輕軌/臺鐵/高鐵)",
        )
    )

fig_map.update_layout(map_style="open-street-map", margin={"r": 0, "t": 0, "l": 0, "b": 0})
st.plotly_chart(fig_map, width="stretch")

st.divider()

# 下方雙欄排版：圖② 與 圖③
left_col, right_col = st.columns(2)

# 圖②：各行政區「每萬人車柱數」排行榜
with left_col:
    rank_title = "全臺前 15 名" if selected_county == "全部縣市" else f"{selected_county}各行政區"
    st.subheader(f"📊 {rank_title}：每萬人車柱數排行")

    top_dist = filtered_dist.sort_values("docks_per_10k_pop", ascending=False).head(15)
    fig_bar = px.bar(
        top_dist,
        x="docks_per_10k_pop",
        y="county_town",
        orientation="h",
        color="docks_per_10k_pop",
        color_continuous_scale="Teal",
        hover_data={
            "population": ":,.0f",
            "station_count": True,
            "total_docks": True,
            "stations_per_10k_pop": True,
            "docks_per_10k_pop": ":.2f",
            "avg_rail_dist_m": True,
            "avg_bus_dist_m": True,
        },
        labels={
            "county_town": "行政區",
            "docks_per_10k_pop": "每萬人車柱數",
            "stations_per_10k_pop": "每萬人站數",
            "population": "總人口數",
            "station_count": "站點數",
            "total_docks": "總車柱數",
            "avg_rail_dist_m": "平均距軌道(m)",
            "avg_bus_dist_m": "平均距公車(m)",
        },
        height=480,
    )
    fig_bar.update_layout(
        yaxis={"categoryorder": "total ascending"},
        coloraxis_showscale=False,
        margin={"r": 10, "t": 10, "l": 10, "b": 10},
    )
    st.plotly_chart(fig_bar, width="stretch")

# 圖③：軌道／公車距離 vs. 車柱規模分析圖
with right_col:
    if is_rail:
        st.subheader("🚉 軌道距離區間 vs. 單站車柱規模")
        bins = [-1, 200, 500, 1000, float("inf")]
        band_labels = [
            "200m 以內 (出站即達)",
            "200–500m (步行 5 分鐘)",
            "500–1000m (社區接駁)",
            "1000m 以上 (非軌道區)",
        ]
        filtered_df["dist_band"] = pd.cut(
            filtered_df["nearest_rail_dist_m"], bins=bins, labels=band_labels
        )
        x_label = "距離最近軌道站區間"
    else:
        st.subheader("🚌 公車距離區間 vs. 單站車柱規模")
        bins = [-1, 50, 150, 300, float("inf")]
        band_labels = [
            "50m 以內 (站牌旁無縫轉乘)",
            "50–150m (步行 2 分鐘)",
            "150–300m (鄰近街廓)",
            "300m 以上 (公車稀疏區)",
        ]
        filtered_df["dist_band"] = pd.cut(
            filtered_df["nearest_bus_dist_m"], bins=bins, labels=band_labels
        )
        x_label = "距離最近公車站區間"

    fig_box = px.box(
        filtered_df,
        x="dist_band",
        y="total_docks",
        color="dist_band",
        category_orders={"dist_band": band_labels},
        labels={
            "dist_band": x_label,
            "total_docks": "單站總車柱數",
        },
        height=480,
    )
    fig_box.update_layout(
        showlegend=False,
        margin={"r": 10, "t": 10, "l": 10, "b": 10},
    )
    st.plotly_chart(fig_box, width="stretch")