import json
import os
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta

SESSIONS = ["0900", "1130", "1200", "1700"]
OUTPUT_PATH = "data/bnm_rates.json"
MYT = timezone(timedelta(hours=8))

# Atur awal bulan & tahun data historis yang ingin ditarik
BACKFILL_START_YEAR = 2025
BACKFILL_START_MONTH = 1

# 12 mata uang utama untuk tarikan historis (agar cepat & aman dari limit API BNM)
HISTORICAL_CURRENCIES = [
    "USD", "SGD", "EUR", "IDR", "GBP", "JPY",
    "AUD", "CNY", "THB", "HKD", "CHF", "CAD"
]


def fetch_json(url, retries=3):
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.BNM.API.v1+json",
            "User-Agent": "GLM-BNM-Rate-Fetcher/2.0",
        },
    )
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise
        except Exception:
            if attempt < retries - 1:
                time.sleep(1.5)
                continue
            raise


def fetch_month_currency(session, currency, year, month):
    url = (
        f"https://api.bnm.gov.my/public/exchange-rate/"
        f"{currency}/year/{year}/month/{month}?session={session}&quote=rm"
    )
    payload = fetch_json(url)
    data = payload.get("data") or {}
    if isinstance(data, list) and data:
        data = data[0]
    unit = data.get("unit", 1)
    rates = data.get("rate", [])
    if isinstance(rates, dict):
        rates = [rates]
    return session, currency, unit, rates


def generate_months(start_year, start_month, end_year, end_month):
    months = []
    y, m = start_year, start_month
    while (y, m) <= (end_year, end_month):
        months.append((y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return months


def main():
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    now_myt = datetime.now(MYT)

    if os.path.exists(OUTPUT_PATH):
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            store = json.load(f)
    else:
        store = {}

    store.setdefault("sessions", {s: {} for s in SESSIONS})
    store.setdefault("backfilled_months", [])

    # 1. Tarik data historis untuk bulan yang belum pernah ditarik
    target_months = generate_months(
        BACKFILL_START_YEAR, BACKFILL_START_MONTH, now_myt.year, now_myt.month
    )
    current_ym = f"{now_myt.year}-{now_myt.month:02d}"
    missing_months = [
        (y, m) for (y, m) in target_months
        if f"{y}-{m:02d}" not in store["backfilled_months"]
    ]

    if missing_months:
        print(f"Menarik data historis untuk {len(missing_months)} bulan...")
        tasks = [
            (s, c, y, m)
            for (y, m) in missing_months
            for s in SESSIONS
            for c in HISTORICAL_CURRENCIES
        ]
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                executor.submit(fetch_month_currency, s, c, y, m): (s, c, y, m)
                for (s, c, y, m) in tasks
            }
            for fut in as_completed(futures):
                s, c, y, m = futures[fut]
                try:
                    session, code, unit, rates = fut.result()
                    store["sessions"].setdefault(session, {})
                    for r in rates:
                        date_str = r.get("date")
                        if not date_str:
                            continue
                        store["sessions"][session].setdefault(date_str, {})
                        store["sessions"][session][date_str][code] = {
                            "unit": unit,
                            "buying": r.get("buying_rate"),
                            "selling": r.get("selling_rate"),
                            "middle": r.get("middle_rate"),
                        }
                except Exception as e:
                    print(f"Lewati {s} {c} {y}-{m:02d}: {e}")

        # Tandai bulan lampau sebagai selesai agar run harian berikutnya cepat
        for (y, m) in missing_months:
            ym = f"{y}-{m:02d}"
            if ym != current_ym and ym not in store["backfilled_months"]:
                store["backfilled_months"].append(ym)
        store["backfilled_months"].sort()

    # 2. Tarik data hari kerja terbaru untuk semua mata uang (27 mata uang)
    for session in SESSIONS:
        store["sessions"].setdefault(session, {})
        try:
            url = f"https://api.bnm.gov.my/public/exchange-rate?session={session}&quote=rm"
            payload = fetch_json(url)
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
            print(f"Berhasil menarik data terbaru sesi {session} ({len(items)} mata uang)")
        except Exception as e:
            print(f"Gagal menarik data terbaru sesi {session}: {e}")

    store["updated_at"] = now_myt.strftime("%Y-%m-%d %H:%M:%S MYT")

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=2, sort_keys=True)
    print(f"Selesai. Total bulan historis tersimpan: {len(store['backfilled_months'])}")


if __name__ == "__main__":
    main()
