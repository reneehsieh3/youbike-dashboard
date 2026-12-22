"""預測模型分析：選一個模型、調整因子，看預測的站點使用量和實際差多少。

模型與因子定義在 src/models.py，新增因子後這個頁面會自動多一個勾選框。
"""
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from src import flow_model as fm
from src import models as md
from src import validation as va

st.set_page_config(page_title="預測模型分析", layout="wide")
st.title("預測模型分析")
st.caption("模型先用臺北 115 年 9 月的真實借出量校正，再套用到新竹市、臺中市，檢驗預測的站點使用量準不準。")

CITIES = ["臺北市", "臺中市", "新竹市"]
BASIC = "基本重力模型（車柱數＋距離）"
DC = "雙重約束模型（自選因子）"


@st.cache_data
def load():
    stations = fm.load_stations().drop_duplicates("name").set_index("name")
    fe = pd.read_csv(fm.PATHS["districts"])[["county", "town", "pop_density"]]
    stations = stations.join(fe.set_index(["county", "town"]), on=["county", "town"])
    by_county = {c: stations[stations["county"] == c] for c in CITIES}
    taipei = va.taipei_station_actual(stations.reset_index())
    by_county["臺北市"] = by_county["臺北市"].loc[by_county["臺北市"].index.isin(taipei.index)]
    hsinchu, hsinchu_df, period = va.load_hsinchu()
    return by_county, taipei, hsinchu, hsinchu_df, period


by_county, taipei_actual, hsinchu_actual, hsinchu_df, hsinchu_period = load()


@st.cache_data(show_spinner="模型計算中…")
def predict(kind, settings: tuple, intensity):
    settings = dict(settings)
    if kind == BASIC:
        fn = lambda s: md.basic_gravity(s, settings)  # noqa: E731
    else:
        fn = lambda s: md.doubly_constrained(s, settings)  # noqa: E731
    return md.run_model(fn, by_county, taipei_actual, intensity)


# ---------- 1. 選模型 ----------
kind = st.radio("選擇模型", [BASIC, DC], horizontal=True)

settings = {}
if kind == BASIC:
    st.caption(md.BASIC_DESCRIPTION)
    cols = st.columns(len(md.BASIC_PARAMS))
    for col, p in zip(cols, md.BASIC_PARAMS):
        settings[p["key"]] = col.slider(**{k: v for k, v in p.items() if k != "key"}, key=f"basic-{p['key']}")
else:
    st.caption("站點借出量＝車柱數 × 勾選因子的影響（因子 ^ 指數）。不勾任何因子＝只用車柱數。")
    for key, f in md.FACTORS.items():
        c1, c2 = st.columns([1, 2])
        on = c1.checkbox(f["label"], value=f["available"], disabled=not f["available"],
                         help=f["note"] or f["description"], key=f"use-{key}")
        if on and f["available"]:
            s = f["slider"]
            settings[key] = c2.slider(**{k: v for k, v in s.items() if k != "key"}, key=f"dc-{key}",
                                      help=f["description"])
        elif not f["available"]:
            c2.caption(f["note"])

with st.expander("共同設定"):
    c1, c2 = st.columns(2)
    intensity = c1.slider("外縣市使用強度（相對臺北）", 0.1, 1.5, 1.0, 0.05,
                          help="外縣市每個車柱的使用率是臺北的幾倍。1.0＝直接套用臺北的規律。")
    tc_actual = c2.number_input("臺中市實際每日借出量", 10000, 300000, va.TAICHUNG_DAILY, 1000,
                                help="預設 60,000：臺中市交通局統計平均每日約 6 萬多人次（聯合報 2026/7/17）")

pred = predict(kind, tuple(sorted(settings.items())), intensity)
base = predict(DC, (), intensity)   # 比較基準：只用車柱數

# ---------- 2. 準確度 ----------
city = "新竹市" if hsinchu_actual is not None else "臺北市"
actual = hsinchu_actual if city == "新竹市" else taipei_actual
m = va.metrics(pred[city], actual)
mb = va.metrics(base[city], actual)
tc = pred["臺中市"].sum() / tc_actual - 1
tcb = base["臺中市"].sum() / tc_actual - 1


def pp(v):
    return f"{v * 100:+.0f} 個百分點"


st.subheader("準確度")
st.caption("箭頭為與「只用車柱數」相比的變化；綠色＝更準。")
k1, k2, k3, k4 = st.columns(4)
k1.metric(f"{city}總量誤差", f"{m['總量誤差']:+.0%}",
          pp(abs(m["總量誤差"]) - abs(mb["總量誤差"])), delta_color="inverse",
          help="（預測總量 − 實際總量）÷ 實際總量，正＝高估、負＝低估")
k2.metric(f"{city}站點誤差", f"{m['站點誤差 WMAPE']:.0%}",
          pp(m["站點誤差 WMAPE"] - mb["站點誤差 WMAPE"]), delta_color="inverse",
          help="所有站點的誤差加總 ÷ 實際總量（WMAPE），越低越好")
k3.metric(f"{city}相關係數", f"{m['相關係數']:.2f}", f"{m['相關係數'] - mb['相關係數']:+.2f}",
          help="實際使用量越高的站，預測是否也越高；越接近 1 越好")
k4.metric("臺中市總量誤差", f"{tc:+.0%}", pp(abs(tc) - abs(tcb)), delta_color="inverse",
          help=f"臺中市全市預測 {pred['臺中市'].sum():,.0f} 次／日，實際 {tc_actual:,} 次／日")

# ---------- 3. 實際 vs. 預測 ----------
st.subheader(f"實際 vs. 預測：{city}各站點" + (f"（{hsinchu_period}）" if city == "新竹市" else ""))
sc = pd.concat([pred[city].rename("預測"), actual.rename("實際")], axis=1, join="inner")
if city == "新竹市":
    sc = sc.join(hsinchu_df.set_index("name")["town"].rename("行政區"))
else:
    sc = sc.join(by_county["臺北市"]["town"].rename("行政區"))
sc = sc.rename_axis("站名").reset_index()

left, right = st.columns([3, 2])
mx = float(np.nanmax(sc[["預測", "實際"]].to_numpy())) * 1.05
fig = px.scatter(sc, x="實際", y="預測", color="行政區", hover_name="站名", height=460,
                 labels={"實際": "實際每日借出（次）", "預測": "預測每日借出（次）"})
fig.add_shape(type="line", x0=0, y0=0, x1=mx, y1=mx, line=dict(dash="dash", color="gray"))
fig.update_xaxes(range=[0, mx])
fig.update_yaxes(range=[0, mx], scaleanchor="x", scaleratio=1)
left.plotly_chart(fig, width="stretch")
left.caption("每個點是一個站點。虛線＝預測完全正確；點在虛線上方＝高估，下方＝低估。")

town = sc.groupby("行政區")[["實際", "預測"]].sum().reset_index().melt("行政區", var_name="類型", value_name="每日使用量")
fig2 = px.bar(town, x="行政區", y="每日使用量", color="類型", barmode="group", text_auto=".0f", height=460,
              color_discrete_map={"實際": "#444444", "預測": "#1f77b4"},
              labels={"行政區": "", "每日使用量": "每日使用量（次）"})
right.plotly_chart(fig2, width="stretch")
right.caption("各行政區加總：灰色＝實際，藍色＝預測。")

if hsinchu_actual is None:
    st.info("尚無新竹市站點資料，目前顯示臺北市（校正用資料）。請把 https://data.gov.tw/dataset/67784 下載的 "
            "Excel 存成 `data/raw/hsinchu_usage.xlsx`，執行 `python src/build_hsinchu.py` 後重新整理。")
