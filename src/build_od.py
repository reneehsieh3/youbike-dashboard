import io
import sys
import zipfile
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.flow_model import PATHS  
API = "https://data.taipei/api/v1/dataset/1105750a-e8f5-4b89-9f7f-006493bb6de7?scope=resourceAquire&limit=100"


def read_raw(path: str | None) -> pd.DataFrame:
    if path:
        raw = Path(path).read_bytes()
    else:
        rows = requests.get(API, timeout=20).json()["result"]["results"]
        url_col = next(c for c in rows[0] if "url" in c.lower())
        print("下載：", rows[0])
        raw = requests.get(rows[0][url_col].strip(), timeout=300).content
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            raw = z.read(next(n for n in z.namelist() if n.lower().endswith(".csv")))
    for enc in ["utf-8-sig", "big5", "cp950"]:
        try:
            return pd.read_csv(io.BytesIO(raw), encoding=enc,
                               usecols=[0, 1, 2, 3], names=["borrow_time", "borrow_station",
                                                            "return_time", "return_station"], header=0)
        except UnicodeDecodeError:
            continue
    raise ValueError("讀不到原始檔")


def main():
    df = read_raw(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"原始筆數：{len(df):,}")

    st = pd.read_csv(PATHS["stations"])
    st["name"] = st["station_name"].astype(str).str.replace("YouBike2.0_", "", regex=False).str.strip()
    lookup = st.drop_duplicates("name").set_index("name")[["county", "town"]]

    for side in ["borrow", "return"]:
        df[side + "_station"] = df[side + "_station"].astype(str).str.replace("YouBike2.0_", "", regex=False).str.strip()
    df = df.join(lookup.add_prefix("o_"), on="borrow_station").join(lookup.add_prefix("d_"), on="return_station")
    miss = df["o_town"].isna() | df["d_town"].isna()
    print(f"對應不到行政區而剔除：{miss.mean():.2%}")
    df = df[~miss]

    od = df.groupby(["o_county", "o_town", "d_county", "d_town"]).size().reset_index(name="trips")
    od.to_csv(PATHS["od"], index=False, encoding="utf-8-sig")
    cross = od[od["d_county"] != od["o_county"]]["trips"].sum()
    print(f"完成：{len(od)} 組行政區配對，跨縣市騎乘 {cross:,} 筆 → data/processed/od_district.csv")


if __name__ == "__main__":
    main()
