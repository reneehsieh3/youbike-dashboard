import os
import time
import pandas as pd
import requests

# 請填入你們的 TDX API 金鑰（若原本有放在 .env 也可以直接保留讀取方式）
CLIENT_ID = os.getenv("TDX_CLIENT_ID", "yujuyen1211-3d7f4bc2-69f1-4598")
CLIENT_SECRET = os.getenv("TDX_CLIENT_SECRET", "11adb99a-29d4-4b84-9ea0-4a57fc1a7d5b")

# 全臺捷運與輕軌系統代碼對照表
METRO_SYSTEMS = {
    "TRTC": "臺北捷運",
    "NTMC": "新北捷運",
    "NTDLRT": "淡海輕軌",
    "NTALRT": "安坑輕軌",
    "TYMC": "桃園機場捷運",
    "TMRT": "臺中捷運",
    "KRTC": "高雄捷運",
    "KLRT": "高雄輕軌",
}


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
        resp = requests.get(url, headers=headers, timeout=30)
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

    # 1. 抓取全臺捷運與輕軌（含台中捷運 TMRT、高雄捷運 KRTC、高雄輕軌 KLRT）
    for code, sys_name in METRO_SYSTEMS.items():
        url = f"https://tdx.transportdata.tw/api/basic/v2/Rail/Metro/Station/{code}?$format=JSON"
        data = fetch_json_with_retry(url, headers)
        for item in data:
            pos = item.get("StationPosition", {})
            records.append({
                "station_uid": item.get("StationUID"),
                "station_name": item.get("StationName", {}).get("Zh_tw"),
                "system_name": sys_name,
                "lon": pos.get("PositionLon"),
                "lat": pos.get("PositionLat"),
            })
        print(f"   已抓取 {sys_name} ({code})：{len(data)} 站")
        time.sleep(0.4)

    # 2. 抓取臺灣鐵路 (TRA)
    tra_url = "https://tdx.transportdata.tw/api/basic/v2/Rail/TRA/Station?$format=JSON"
    tra_data = fetch_json_with_retry(tra_url, headers)
    for item in tra_data:
        pos = item.get("StationPosition", {})
        records.append({
            "station_uid": item.get("StationUID"),
            "station_name": item.get("StationName", {}).get("Zh_tw"),
            "system_name": "臺灣鐵路",
            "lon": pos.get("PositionLon"),
            "lat": pos.get("PositionLat"),
        })
    print(f"   已抓取 臺灣鐵路 (TRA)：{len(tra_data)} 站")
    time.sleep(0.4)

    # 3. 抓取臺灣高鐵 (THSR)
    thsr_url = "https://tdx.transportdata.tw/api/basic/v2/Rail/THSR/Station?$format=JSON"
    thsr_data = fetch_json_with_retry(thsr_url, headers)
    for item in thsr_data:
        pos = item.get("StationPosition", {})
        records.append({
            "station_uid": item.get("StationUID"),
            "station_name": item.get("StationName", {}).get("Zh_tw"),
            "system_name": "臺灣高鐵",
            "lon": pos.get("PositionLon"),
            "lat": pos.get("PositionLat"),
        })
    print(f"   已抓取 臺灣高鐵 (THSR)：{len(thsr_data)} 站")

    df = pd.DataFrame(records).dropna(subset=["station_name", "lon", "lat"])
    df = df[df["lon"].between(119.0, 123.0) & df["lat"].between(21.5, 25.5)]
    df = df.drop_duplicates(subset=["station_uid"])

    os.makedirs("data/raw", exist_ok=True)
    df.to_csv("data/raw/rail_stations_raw.csv", index=False, encoding="utf-8-sig")
    print(f"\n✅ 全臺軌道車站更新完成！共 {len(df)} 站，已儲存至 data/raw/rail_stations_raw.csv")


if __name__ == "__main__":
    main()