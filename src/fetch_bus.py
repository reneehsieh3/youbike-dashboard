import os
import time
import pandas as pd
import requests

# 請填入你們的 TDX API 金鑰
CLIENT_ID = os.getenv("TDX_CLIENT_ID", "yujuyen1211-3d7f4bc2-69f1-4598")
CLIENT_SECRET = os.getenv("TDX_CLIENT_SECRET", "11adb99a-29d4-4b84-9ea0-4a57fc1a7d5b")

TDX_CITIES = [
    "Taipei", "NewTaipei", "Taoyuan", "Taichung", "Tainan", "Kaohsiung",
    "Keelung", "Hsinchu", "HsinchuCounty", "MiaoliCounty", "ChanghuaCounty",
    "NantouCounty", "YunlinCounty", "ChiayiCounty", "Chiayi", "PingtungCounty",
    "YilanCounty", "HualienCounty", "TaitungCounty", "KinmenCounty",
    "PenghuCounty", "LienchiangCounty",
]


def get_tdx_token(client_id: str, client_secret: str) -> str:
    url = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
    headers = {"content-type": "application/x-www-form-urlencoded"}
    data = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }
    resp = requests.post(url, headers=headers, data=data, timeout=30)
    resp.raise_for_status()
    return resp.json()["access_token"]


def fetch_json_with_retry(url: str, headers: dict) -> list:
    for attempt in range(3):
        resp = requests.get(url, headers=headers, timeout=45)
        if resp.status_code == 429:
            print("   觸發 TDX 頻率限制，等待 3 秒後重試...")
            time.sleep(3)
            continue
        resp.raise_for_status()
        return resp.json()
    return []


def main():
    print("取得 TDX Access Token...")
    token = get_tdx_token(CLIENT_ID, CLIENT_SECRET)
    headers = {"authorization": f"Bearer {token}"}
    records = []

    # 1. 抓取全臺 22 縣市市區公車站牌
    for city in TDX_CITIES:
        url = f"https://tdx.transportdata.tw/api/basic/v2/Bus/Stop/City/{city}?$format=JSON"
        data = fetch_json_with_retry(url, headers)
        for item in data:
            pos = item.get("StopPosition", {})
            records.append({
                "stop_uid": item.get("StopUID"),
                "station_id": item.get("StationID") or item.get("StopID"),
                "bus_stop_name": item.get("StopName", {}).get("Zh_tw"),
                "city": city,
                "lon": pos.get("PositionLon"),
                "lat": pos.get("PositionLat"),
            })
        print(f"   已抓取 {city} 公車站牌：{len(data)} 筆")
        time.sleep(0.5)

    # 2. 抓取公路客運站牌 (InterCity)
    intercity_url = "https://tdx.transportdata.tw/api/basic/v2/Bus/Stop/InterCity?$format=JSON"
    intercity_data = fetch_json_with_retry(intercity_url, headers)
    for item in intercity_data:
        pos = item.get("StopPosition", {})
        records.append({
            "stop_uid": item.get("StopUID"),
            "station_id": item.get("StationID") or item.get("StopID"),
            "bus_stop_name": item.get("StopName", {}).get("Zh_tw"),
            "city": "InterCity",
            "lon": pos.get("PositionLon"),
            "lat": pos.get("PositionLat"),
        })
    print(f"   已抓取 公路客運 (InterCity) 站牌：{len(intercity_data)} 筆")

    df = pd.DataFrame(records).dropna(subset=["bus_stop_name", "lon", "lat"])
    df = df[df["lon"].between(119.0, 123.0) & df["lat"].between(21.5, 25.5)].copy()

    # 依站位代碼與約略座標（約11公尺內）整併同站名雙向站牌，避免重複計算
    df["lon_round"] = df["lon"].round(4)
    df["lat_round"] = df["lat"].round(4)
    df = df.drop_duplicates(subset=["bus_stop_name", "lon_round", "lat_round"]).drop(
        columns=["lon_round", "lat_round"]
    )

    os.makedirs("data/raw", exist_ok=True)
    df.to_csv("data/raw/bus_stations_raw.csv", index=False, encoding="utf-8-sig")
    print(f"\n✅ 全臺公車站牌抓取完成！去重後共 {len(df):,} 個獨立公車站位，已儲存至 data/raw/bus_stations_raw.csv")


if __name__ == "__main__":
    main()