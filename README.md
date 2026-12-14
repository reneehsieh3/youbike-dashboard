# YouBike 區域移動估計儀表板

資料科學程式設計 期末專題｜第（不知道）組
謝淇芮、彭宥瑄、余如雁、許涵瑜、田宜禾

用臺北市 YouBike 逐筆借還紀錄找出騎乘流向的規律，再以重力模型推估其他縣市行政區之間的流向。

## 執行
```
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

選用：要用 Mapbox 底圖，在 `.streamlit/secrets.toml` 寫入 `MAPBOX_TOKEN = "pk.…"`（此檔不上傳）。

## 資料夾結構

```
app.py                                   儀表板畫面（用Streamlit）
src/
  flow_model.py                          讀資料、行政區彙總、重力模型（資料路徑集中在 PATHS）
  build_od.py                            臺北逐筆紀錄 → 行政區起訖矩陣
  fetch_stations.py / clean_stations.py  下載與清理全臺 YouBike 站點
  fetch_rail.py                          下載軌道車站
data/
  raw/                                   原始資料（站點、軌道車站、人口、行政區界）
  processed/                             清理後資料（儀表板讀這裡）
youbike_double_north_hourly_summary.csv  臺北 115 年 9 月借還紀錄的站點×小時彙總
台北資料1213.ipynb                         臺北借還紀錄下載與彙總（Colab）
```

## 重現步驟

1. 站點：`python src/fetch_stations.py` → `python src/clean_stations.py`（需 TDX 金鑰，放在 `.env`）
2. 軌道車站：`python src/fetch_rail.py`
3. 臺北借還紀錄：執行 `台北資料1213.ipynb` 產生站點×小時彙總
4. 起訖矩陣（選用）：`python src/build_od.py 臺北9月原始檔.csv` → `data/processed/od_district.csv`
   產生後，儀表板的臺北流向改為真實資料，並自動校正重力模型的距離衰減參數 β。

## 資料來源

- 交通部 TDX：公共自行車站點、軌道車站
- 臺北市政府交通局：YouBike 2.0 租借紀錄（115 年 9 月）
- 內政部：鄉鎮市區人口（114 年底）、鄉鎮市區界線（TOWN_MOI_1140318）

以上皆依政府資料開放授權條款第 1 版使用。
