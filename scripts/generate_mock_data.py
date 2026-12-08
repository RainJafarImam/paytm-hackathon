from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import re

from faker import Faker

IST = timezone(timedelta(hours=5, minutes=30))

UPI_HANDLES = [
    "okaxis",
    "okicici",
    "okhdfcbank",
    "oksbi",
    "paytm",
    "ybl",
    "ibl",
]

CATEGORIES: list[tuple[str, list[str], tuple[int, int]]] = [
    (
        "Groceries & Kirana",
        ["BigBasket", "Blinkit", "Zepto", "DMart Ready", "Reliance Fresh"],
        (65, 3500),
    ),
    (
        "Food & Dining",
        ["Swiggy", "Zomato", "Chai Point", "Haldiram's", "Third Wave Coffee"],
        (40, 2200),
    ),
    (
        "Transport & Fuel",
        ["Uber India", "Ola Cabs", "Rapido", "IndianOil Fuel", "HPCL Petrol Pump"],
        (35, 4500),
    ),
    (
        "Utilities & Recharge",
        ["Jio Prepaid", "Airtel Postpaid", "BESCOM Electricity", "Tata Power", "Mahanagar Gas"],
        (149, 6800),
    ),
    (
        "Healthcare & Pharmacy",
        ["Apollo Pharmacy", "PharmEasy", "1mg", "MedPlus"],
        (90, 4200),
    ),
    (
        "E-Commerce",
        ["Flipkart", "Amazon India", "Myntra", "Nykaa", "Meesho"],
        (199, 12500),
    ),
    (
        "Entertainment",
        ["BookMyShow", "PVR INOX", "JioCinema", "Spotify India"],
        (119, 1800),
    ),
    (
        "Travel",
        ["IRCTC", "MakeMyTrip", "IndiGo", "redBus"],
        (250, 14500),
    ),
]

STATUS_CHOICES = ["SUCCESS", "PENDING", "FAILED"]
STATUS_WEIGHTS = [0.84, 0.08, 0.08]


def _slugify_upi(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", ".", name.lower()).strip(".")
    return cleaned[:20] or "user"


def generate_transactions(count: int = 50, seed: int = 42) -> list[dict[str, object]]:
    fake = Faker("en_IN")
    Faker.seed(seed)
    rng = random.Random(seed)

    now = datetime.now(IST).replace(microsecond=0)
    transactions: list[dict[str, object]] = []

    for index in range(1, count + 1):
        category, known_merchants, (min_amt, max_amt) = rng.choice(CATEGORIES)
        if rng.random() < 0.7:
            merchant_name = rng.choice(known_merchants)
        else:
            merchant_name = f"{fake.last_name()} {rng.choice(['Stores', 'Mart', 'Enterprises', 'Traders', 'Cafe'])}"

        payer_name = fake.first_name()
        upi_prefix = f"{_slugify_upi(payer_name)}{rng.randint(10, 999)}"
        upi_id = f"{upi_prefix}@{rng.choice(UPI_HANDLES)}"

        tx_time = now - timedelta(
            days=rng.randint(0, 14),
            hours=rng.randint(0, 23),
            minutes=rng.randint(0, 59),
            seconds=rng.randint(0, 59),
        )
        amount_inr = round(rng.uniform(min_amt, max_amt), 2)
        status = rng.choices(STATUS_CHOICES, weights=STATUS_WEIGHTS, k=1)[0]

        transactions.append(
            {
                "transaction_id": f"UPI{tx_time.strftime('%Y%m%d')}{index:04d}{rng.randint(100, 999)}",
                "timestamp": tx_time.isoformat(),
                "upi_id": upi_id,
                "merchant_name": merchant_name,
                "amount_inr": amount_inr,
                "category": category,
                "status": status,
            }
        )

    transactions.sort(key=lambda tx: str(tx["timestamp"]), reverse=True)
    return transactions


def main() -> None:
    output_path = Path(__file__).resolve().parent / "sample_transactions.json"
    transactions = generate_transactions(count=50)
    output_path.write_text(json.dumps(transactions, indent=2), encoding="utf-8")
    print(f"Generated {len(transactions)} transactions at {output_path}")


if __name__ == "__main__":
    main()
