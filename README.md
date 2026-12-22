# YouBike 區域移動估計儀表板

資料科學程式設計 期末專題｜
組員：謝淇芮、彭宥瑄、余如雁、許涵瑜、田宜禾

用臺北市 YouBike 逐筆借還紀錄找出騎乘流向的規律，再以重力模型推估其他縣市行政區之間的流向。
## 參考簡報
https://canva.link/z4ht46bw3yq9j1n

## 儀表板連結 （持續更新）
https://youbike-flow-estimation.streamlit.app/


## 如何在你的電腦上執行？（詳細說明版本）
1. 安裝 Python（只要做一次）

到 https://www.python.org/downloads/ 下載 Python 3.12，然後安裝：

Windows：安裝畫面最下面要勾選「Add python.exe to PATH」，再按 Install Now。這一步最常漏掉。
Mac：下載 .pkg 檔，一直按「繼續」就好。

2. 下載專案

到 GitHub 專案頁 https://github.com/reneehsieh3/youbike-dashboard，按綠色的 Code 按鈕，選 Download ZIP，下載後解壓縮到桌面。

3. 打開終端機，進到專案資料夾
Windows：打開解壓縮後的資料夾，在上方網址列輸入 cmd 再按 Enter，就會在這個資料夾開啟終端機。
Mac：打開「終端機」App，輸入 cd （cd 後面有一個空格），把資料夾拖進視窗，再按 Enter。

4. 安裝套件（只要做一次）

Windows 輸入：
```
py -m pip install -r requirements.txt
```
Mac 輸入：
```
python3 -m pip install -r requirements.txt
```
大約要等 1～3 分鐘，看到 Successfully installed 就完成了。

5. 執行儀表板

Windows：
```
py -m streamlit run app.py
```
Mac：
```
python3 -m streamlit run app.py
```
瀏覽器會自動打開儀表板。如果沒有自動打開，就手動開 http://localhost:8501。

要關掉時，在終端機按 Ctrl + C。下次要再開，只要重做第 3 步和第 5 步。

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

## 模型參考資料
https://metricgate.com/docs/zh-tw/spatial-interaction-model-gravity/
