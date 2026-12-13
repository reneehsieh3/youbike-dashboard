import os
import time
import pandas as pd
import requests

# 1. 填入你的 TDX 金鑰（注意：上傳 GitHub 前務必刪除此處金鑰！）
CLIENT_ID = ""
CLIENT_SECRET = ""

TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
BASE_URL = "https://tdx.transportdata.tw/api/basic"

CITIES = [
    "Taipei", "NewTaipei", "Taoyuan", "Taichung", "Tainan", "Kaohsiung",
    "Hsinchu", "HsinchuCounty", "MiaoliCounty", "ChanghuaCounty",
    "YunlinCounty", "Chiayi", "ChiayiCounty", "PingtungCounty",
    "HualienCounty", "TaitungCounty"
]

def get_access_token(client_id: str, client_secret: str) -> str:
    resp = requests.post(
        TOKEN_URL,
        headers={"content-type": "application/x-www-form-urlencoded"},
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]

def fetch_all_bike_stations(token: str, cities: list[str]) -> pd.DataFrame:
    headers = {"authorization": f"Bearer {token}"}
    records = []

    for city in cities:
        url = f"{BASE_URL}/v2/Bike/Station/City/{city}"
        while True:
            resp = requests.get(url, headers=headers, params={"$format": "JSON"}, timeout=15)
            if resp.status_code == 429:
                print(f"抓到 {city} 時達到 TDX 頻率上限，自動休息 65 秒後繼續...")
                time.sleep(65)
                continue
            resp.raise_for_status()
            data = resp.json()
            break

        for item in data:
            name_obj = item.get("StationName") or {}
            pos_obj = item.get("StationPosition") or {}
            addr_obj = item.get("StationAddress") or {}

            records.append({
                "city_en": city,
                "station_uid": item.get("StationUID"),
                "station_id": item.get("StationID"),
                "station_name": name_obj.get("Zh_tw"),
                "lon": pos_obj.get("PositionLon"),
                "lat": pos_obj.get("PositionLat"),
                "total_docks": item.get("BikesCapacity"),
                "service_type": item.get("ServiceType"),
                "address": addr_obj.get("Zh_tw"),
                "update_time": item.get("UpdateTime"),
            })

        print(f"已完成 {city}：取得 {len(data)} 站")
        time.sleep(2)

    return pd.DataFrame(records)

if __name__ == "__main__":
    token = get_access_token(CLIENT_ID, CLIENT_SECRET)
    df_stations = fetch_all_bike_stations(token, CITIES)

    os.makedirs("data/raw", exist_ok=True)
    output_path = "data/raw/bike_stations_raw.csv"
    df_stations.to_csv(output_path, index=False, encoding="utf-8-sig")
    print(f"\n全部完成！共 {len(df_stations)} 筆站點，已儲存至 {output_path}")