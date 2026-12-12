"""Generate clearly labeled teaching data; values are not observed canteen sales."""
import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 42
ITEMS = [
    ("Veggie Bowl", 36), ("Chicken Wrap", 42), ("Pasta", 31),
    ("Samosa", 26), ("Fruit Cup", 22), ("Lentil Soup", 18),
    ("Paneer Roll", 29), ("Brownie", 24), ("Iced Tea", 38),
]


def generate(path: Path | None = None) -> Path:
    random.seed(SEED)
    output = path or Path(__file__).resolve().parents[1] / "data" / "synthetic_logs.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    start = date(2026, 1, 5)
    fields = ["service_date", "meal_slot", "item_id", "units_prepared", "units_sold",
              "leftover_units", "price_band", "event_flag", "day_type", "stockout_flag",
              "stockout_time", "disposal_units", "notes", "data_origin"]
    with output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for day in range(42):
            current = start + timedelta(days=day)
            weekday_effect = [1.0, 1.08, 1.1, 1.05, 1.18, 0.83, 0.72][current.weekday()]
            event = day in (12, 27, 35)
            for item_id, (_, baseline) in enumerate(ITEMS, 1):
                surprise = 1.9 if day in (8, 29) and item_id in (2, 8) else 1.0
                weather = 1.25 if item_id == 9 and day % 7 in (1, 2) else 1.0
                demand = max(4, round(baseline * weekday_effect * (1.24 if event else 1) *
                                      weather * surprise * random.uniform(0.82, 1.18)))
                stockout = day in (10, 23) and item_id in (1, 2, 9)
                prepared = max(3, round(demand * (0.67 if stockout else random.uniform(0.88, 1.12))))
                sold = min(prepared, demand)
                unsold = prepared - sold
                disposal = round(unsold * 0.25)
                leftover = unsold - disposal
                writer.writerow({
                    "service_date": current.isoformat(), "meal_slot": "lunch", "item_id": item_id,
                    "units_prepared": prepared, "units_sold": sold, "leftover_units": leftover,
                    "price_band": "regular", "event_flag": str(event).lower(),
                    "day_type": "weekend" if current.weekday() >= 5 else "weekday",
                    "stockout_flag": str(stockout).lower(),
                    "stockout_time": "12:20" if stockout else "", "disposal_units": disposal,
                    "notes": "Synthetic teaching example; demand may be censored." if stockout else "",
                    "data_origin": "synthetic",
                })
    return output


if __name__ == "__main__":
    print(generate())
