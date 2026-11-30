import json
import os
import urllib.request
from datetime import datetime, timezone, timedelta

SESSIONS = ["0900", "1130", "1200", "1700"]
OUTPUT_PATH = "data/bnm_rates.json"
MYT = timezone(timedelta(hours=8))


def fetch_session(session):
    url = f"https://api.bnm.gov.my/public/exchange-rate?session={session}&quote=rm"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.BNM.API.v1+json",
            "User-Agent": "GLM-BNM-Rate-Fetcher/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)

    # Muat data lama jika sudah ada agar riwayat harian tersimpan
    if os.path.exists(OUTPUT_PATH):
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            store = json.load(f)
    else:
        store = {"updated_at": "", "sessions": {s: {} for s in SESSIONS}}

    if "sessions" not in store:
        store["sessions"] = {s: {} for s in SESSIONS}

    for session in SESSIONS:
        store["sessions"].setdefault(session, {})
        try:
            payload = fetch_session(session)
            items = payload.get("data", [])
            for item in items:
                code = item.get("currency_code")
                unit = item.get("unit", 1)
                rate = item.get("rate", {})
                date_str = rate.get("date")
                if not code or not date_str:
                    continue

                store["sessions"][session].setdefault(date_str, {})
                store["sessions"][session][date_str][code] = {
                    "unit": unit,
                    "buying": rate.get("buying_rate"),
                    "selling": rate.get("selling_rate"),
                    "middle": rate.get("middle_rate"),
                }
            print(f"Berhasil menarik sesi {session} ({len(items)} mata uang)")
        except Exception as e:
            print(f"Gagal menarik sesi {session}: {e}")

    store["updated_at"] = datetime.now(MYT).strftime("%Y-%m-%d %H:%M:%S MYT")

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=2, sort_keys=True)
    print(f"Data tersimpan di {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
