import os
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="全臺 YouBike 站點分析儀表板", layout="wide")
st.title("🚲 全臺 YouBike 2.0 站點分布與軌道接駁分析")


@st.cache_data
def load_data(file_mtime: float):
    df_stations = pd.read_csv("data/processed/stations_cleaned.csv")
    df_stations = df_stations.dropna(subset=["lat", "lon", "total_docks"]).copy()
    df_stations["nearest_rail_dist_m"] = df_stations["nearest_rail_dist_m"].fillna(0)

    df_districts = pd.read_csv("data/processed/district_features.csv")
    df_districts = df_districts.dropna(subset=["docks_per_10k_pop"]).copy()
    return df_stations, df_districts


df, df_dist = load_data(os.path.getmtime("data/processed/district_features.csv"))

# 左側邊欄：縣市篩選器
st.sidebar.header("篩選條件")
counties = ["全部縣市"] + sorted(df["county"].dropna().unique().tolist())
selected_county = st.sidebar.selectbox("選擇縣市", counties)

if selected_county != "全部縣市":
    filtered_df = df[df["county"] == selected_county].copy()
    filtered_dist = df_dist[df_dist["county"] == selected_county].copy()
    zoom_level = 11
else:
    filtered_df = df.copy()
    filtered_dist = df_dist.copy()
    zoom_level = 7

# 頂部關鍵指標卡片
col1, col2, col3 = st.columns(3)
col1.metric("總站點數", f"{len(filtered_df):,} 站")
col2.metric("總車柱數", f"{int(filtered_df['total_docks'].sum()):,} 柱")
col3.metric("平均距最近軌道站", f"{filtered_df['nearest_rail_dist_m'].mean():.0f} 公尺")

# 圖①：全臺／各縣市站點互動地圖
st.subheader(f"📍 {selected_county} YouBike 站點互動地圖")
center_coords = {
    "lat": float(filtered_df["lat"].mean()),
    "lon": float(filtered_df["lon"].mean()),
}

fig_map = px.scatter_map(
    filtered_df,
    lat="lat",
    lon="lon",
    color="nearest_rail_dist_m",
    size="total_docks",
    size_max=14,
    color_continuous_scale="Viridis_r",
    range_color=[0, 1500],
    hover_name="station_name",
    hover_data={
        "county_town": True,
        "total_docks": True,
        "nearest_rail_station": True,
        "nearest_rail_system": True,
        "nearest_rail_dist_m": True,
        "lat": False,
        "lon": False,
    },
    labels={
        "county_town": "行政區",
        "total_docks": "總車柱數",
        "nearest_rail_station": "最近軌道站",
        "nearest_rail_system": "軌道系統",
        "nearest_rail_dist_m": "距軌道站(公尺)",
    },
    center=center_coords,
    zoom=zoom_level,
    height=560,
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
        },
        labels={
            "county_town": "行政區",
            "docks_per_10k_pop": "每萬人車柱數",
            "stations_per_10k_pop": "每萬人站數",
            "population": "總人口數",
            "station_count": "站點數",
            "total_docks": "總車柱數",
        },
        height=480,
    )
    fig_bar.update_layout(
        yaxis={"categoryorder": "total ascending"},
        coloraxis_showscale=False,
        margin={"r": 10, "t": 10, "l": 10, "b": 10},
    )
    st.plotly_chart(fig_bar, width="stretch")

# 圖③：軌道距離 vs. 車柱規模分析圖
with right_col:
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

    fig_box = px.box(
        filtered_df,
        x="dist_band",
        y="total_docks",
        color="dist_band",
        category_orders={"dist_band": band_labels},
        labels={
            "dist_band": "距離最近軌道站區間",
            "total_docks": "單站總車柱數",
        },
        height=480,
    )
    fig_box.update_layout(
        showlegend=False,
        margin={"r": 10, "t": 10, "l": 10, "b": 10},
    )
    st.plotly_chart(fig_box, width="stretch")