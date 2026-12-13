import os
import time
import pandas as pd
import requests

# 1. 填入與剛剛相同的 TDX 金鑰（注意：上傳 GitHub 前務必刪除此處金鑰！）
CLIENT_ID = ""
CLIENT_SECRET = ""

TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
BASE_URL = "https://tdx.transportdata.tw/api/basic"

# 雙北與桃園捷運／輕軌系統代碼
METRO_SYSTEMS = {
    "TRTC": "臺北捷運",
    "NTMC": "新北捷運",
    "NTDLRT": "淡海輕軌",
    "NTALRT": "安坑輕軌",
    "TYMC": "桃園捷運",
}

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

def request_with_retry(url: str, headers: dict, label: str) -> list:
    while True:
        resp = requests.get(url, headers=headers, params={"$format": "JSON"}, timeout=15)
        if resp.status_code == 429:
            print(f"抓到 {label} 時達到 TDX 頻率上限，自動休息 65 秒後繼續...")
            time.sleep(65)
            continue
        resp.raise_for_status()
        return resp.json()

def parse_station(item: dict, system_code: str, system_name: str) -> dict:
    name_raw = item.get("StationName")
    station_name = name_raw.get("Zh_tw") if isinstance(name_raw, dict) else name_raw

    pos_obj = item.get("StationPosition") or {}
    addr_raw = item.get("StationAddress")
    address = addr_raw.get("Zh_tw") if isinstance(addr_raw, dict) else addr_raw

    return {
        "rail_system": system_code,
        "system_name": system_name,
        "station_uid": item.get("StationUID"),
        "station_id": item.get("StationID"),
        "station_name": station_name,
        "lon": pos_obj.get("PositionLon"),
        "lat": pos_obj.get("PositionLat"),
        "address": address,
    }

def fetch_all_rail_stations(token: str) -> pd.DataFrame:
    headers = {"authorization": f"Bearer {token}"}
    records = []

    # 1. 抓取捷運與輕軌車站
    for code, label in METRO_SYSTEMS.items():
        url = f"{BASE_URL}/v2/Rail/Metro/Station/{code}"
        data = request_with_retry(url, headers, label)
        for item in data:
            records.append(parse_station(item, code, label))
        print(f"已完成 {label} ({code})：取得 {len(data)} 站")
        time.sleep(2)

    # 2. 抓取全臺臺鐵車站
    tra_url = f"{BASE_URL}/v2/Rail/TRA/Station"
    tra_data = request_with_retry(tra_url, headers, "臺鐵")
    for item in tra_data:
        records.append(parse_station(item, "TRA", "臺鐵"))
    print(f"已完成 臺鐵 (TRA)：取得 {len(tra_data)} 站")

    return pd.DataFrame(records)

if __name__ == "__main__":
    token = get_access_token(CLIENT_ID, CLIENT_SECRET)
    df_rail = fetch_all_rail_stations(token)

    os.makedirs("data/raw", exist_ok=True)
    output_path = "data/raw/rail_stations_raw.csv"
    df_rail.to_csv(output_path, index=False, encoding="utf-8-sig")
    print(f"\n全部完成！共 {len(df_rail)} 筆軌道車站，已儲存至 {output_path}")