from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).parent
PAYMENTS_CSV = BASE_DIR / "payments.csv"

VENDORS = [
    ("V01", "MedTech Supplies Bengaluru", 32000.0, "HDFC-4410"),
    ("V02", "Apex Diagnostics Mumbai", 24000.0, "ICIC-7721"),
    ("V03", "Cauvery Surgical Devices", 18500.0, "SBIN-9032"),
    ("V04", "Southern BioMed Chennai", 41000.0, "AXIS-5540"),
    ("V05", "Nitte ColdChain Systems", 15000.0, "CNRB-2188"),
    ("V06", "Deccan Pharma Logistics", 28000.0, "HDFC-6634"),
    ("V07", "Malnad Sterile Care", 19500.0, "KOTK-3301"),
    ("V08", "Precision Imaging Pune", 46000.0, "ICIC-8815"),
    ("V09", "Coastal Lab Consumables", 14000.0, "SBIN-1190"),
    ("V10", "Karavali Infusion Care", 22000.0, "CNRB-7402"),
]


def generate_dataset(seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start_dt = datetime(2026, 11, 1, 9, 0, 0)
    rows: list[dict] = []

    # 1. Generate 188 normal hospital vendor payments (weekday business hours, realistic variance)
    for i in range(1, 189):
        vid, vname, base_amt, bank_acct = VENDORS[int(rng.integers(0, len(VENDORS)))]
        day_offset = int(rng.integers(0, 38))
        dt = start_dt + timedelta(days=day_offset)
        # Keep most normal payments on Mon-Fri, 09:00-18:00
        while dt.weekday() >= 5:
            dt += timedelta(days=1)
        hour = int(rng.integers(9, 18))
        minute = int(rng.integers(0, 60))
        ts = dt.replace(hour=hour, minute=minute)

        # Normal invoice amount with realistic non-round paise/rupees
        amount = round(float(base_amt * rng.uniform(0.65, 1.45)) + float(rng.integers(13, 97)), 2)
        bank_changed_days = int(rng.integers(90, 720))

        rows.append(
            {
                "payment_id": f"PAY-{i:04d}",
                "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "vendor_id": vid,
                "vendor_name": vname,
                "invoice_ref": f"INV-2026-{1000 + i}",
                "amount_inr": amount,
                "bank_account": bank_acct,
                "bank_account_changed_days_ago": bank_changed_days,
                "is_fraud": 0,
                "fraud_pattern": "legitimate",
            }
        )

    # Add 2 realistic false-positive traps (legitimate AMC round bill + legitimate urgent weekend order)
    rows[10]["amount_inr"] = 50000.00  # Legitimate quarterly AMC round fee
    rows[25]["amount_inr"] = 100000.00  # Legitimate annual calibration contract

    # 2. Seed 12 realistic fraud transactions across 4 patterns
    seeded_fraud = [
        # Pattern A: Duplicate invoice / rapid duplicate payout (3 cases)
        {
            "payment_id": "PAY-0189",
            "timestamp": (datetime.strptime(rows[5]["timestamp"], "%Y-%m-%d %H:%M:%S") + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"),
            "vendor_id": rows[5]["vendor_id"],
            "vendor_name": rows[5]["vendor_name"],
            "invoice_ref": rows[5]["invoice_ref"],  # Exact duplicate invoice_ref
            "amount_inr": rows[5]["amount_inr"],
            "bank_account": rows[5]["bank_account"],
            "bank_account_changed_days_ago": rows[5]["bank_account_changed_days_ago"],
            "is_fraud": 1,
            "fraud_pattern": "duplicate_payment",
        },
        {
            "payment_id": "PAY-0190",
            "timestamp": (datetime.strptime(rows[20]["timestamp"], "%Y-%m-%d %H:%M:%S") + timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S"),
            "vendor_id": rows[20]["vendor_id"],
            "vendor_name": rows[20]["vendor_name"],
            "invoice_ref": rows[20]["invoice_ref"] + "-R",  # Disguised ref, same vendor+amount
            "amount_inr": rows[20]["amount_inr"],
            "bank_account": rows[20]["bank_account"],
            "bank_account_changed_days_ago": rows[20]["bank_account_changed_days_ago"],
            "is_fraud": 1,
            "fraud_pattern": "duplicate_payment",
        },
        {
            "payment_id": "PAY-0191",
            "timestamp": (datetime.strptime(rows[40]["timestamp"], "%Y-%m-%d %H:%M:%S") + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),
            "vendor_id": rows[40]["vendor_id"],
            "vendor_name": rows[40]["vendor_name"],
            "invoice_ref": rows[40]["invoice_ref"],
            "amount_inr": rows[40]["amount_inr"],
            "bank_account": rows[40]["bank_account"],
            "bank_account_changed_days_ago": rows[40]["bank_account_changed_days_ago"],
            "is_fraud": 1,
            "fraud_pattern": "duplicate_payment",
        },
        # Pattern B: Sudden bank account change + BEC / high payout (3 cases)
        {
            "payment_id": "PAY-0192",
            "timestamp": "2026-11-18 22:40:00",
            "vendor_id": "V01",
            "vendor_name": "MedTech Supplies Bengaluru",
            "invoice_ref": "INV-2026-9901",
            "amount_inr": 250000.00,
            "bank_account": "YESB-9912",
            "bank_account_changed_days_ago": 1,
            "is_fraud": 1,
            "fraud_pattern": "bank_change_bec",
        },
        {
            "payment_id": "PAY-0193",
            "timestamp": "2026-11-22 23:15:00",
            "vendor_id": "V04",
            "vendor_name": "Southern BioMed Chennai",
            "invoice_ref": "INV-2026-9902",
            "amount_inr": 300000.00,
            "bank_account": "IDFC-8841",
            "bank_account_changed_days_ago": 2,
            "is_fraud": 1,
            "fraud_pattern": "bank_change_bec",
        },
        {
            "payment_id": "PAY-0194",
            "timestamp": "2026-11-27 01:30:00",
            "vendor_id": "V08",
            "vendor_name": "Precision Imaging Pune",
            "invoice_ref": "INV-2026-9903",
            "amount_inr": 380000.00,
            "bank_account": "INDB-5519",
            "bank_account_changed_days_ago": 0,
            "is_fraud": 1,
            "fraud_pattern": "bank_change_bec",
        },
        # Pattern C: Round amounts & approval-threshold structuring (3 cases)
        {
            "payment_id": "PAY-0195",
            "timestamp": "2026-11-15 23:50:00",
            "vendor_id": "V05",
            "vendor_name": "Nitte ColdChain Systems",
            "invoice_ref": "INV-2026-9904",
            "amount_inr": 150000.00,
            "bank_account": "CNRB-2188",
            "bank_account_changed_days_ago": 3,
            "is_fraud": 1,
            "fraud_pattern": "round_amount_spike",
        },
        {
            "payment_id": "PAY-0196",
            "timestamp": "2026-11-29 02:10:00",
            "vendor_id": "V09",
            "vendor_name": "Coastal Lab Consumables",
            "invoice_ref": "INV-2026-9905",
            "amount_inr": 200000.00,
            "bank_account": "SBIN-1190",
            "bank_account_changed_days_ago": 4,
            "is_fraud": 1,
            "fraud_pattern": "round_amount_spike",
        },
        {
            "payment_id": "PAY-0197",
            "timestamp": "2026-12-03 21:45:00",
            "vendor_id": "V03",
            "vendor_name": "Cauvery Surgical Devices",
            "invoice_ref": "INV-2026-9906",
            "amount_inr": 49900.00,  # Just below Rs. 50,000 CFO approval limit
            "bank_account": "SBIN-9032",
            "bank_account_changed_days_ago": 2,
            "is_fraud": 1,
            "fraud_pattern": "threshold_structuring",
        },
        # Pattern D: Stealth behavioral outliers (no exact duplicate or bank change; caught by Isolation Forest!)
        {
            "payment_id": "PAY-0198",
            "timestamp": "2026-11-29 03:20:00",  # Sunday 3:20 AM
            "vendor_id": "V02",
            "vendor_name": "Apex Diagnostics Mumbai",
            "invoice_ref": "INV-2026-9907",
            "amount_inr": 218450.00,  # ~9x vendor median, non-round
            "bank_account": "ICIC-7721",
            "bank_account_changed_days_ago": 180,
            "is_fraud": 1,
            "fraud_pattern": "stealth_ml_outlier",
        },
        {
            "payment_id": "PAY-0199",
            "timestamp": "2026-12-06 02:45:00",  # Sunday 2:45 AM
            "vendor_id": "V06",
            "vendor_name": "Deccan Pharma Logistics",
            "invoice_ref": "INV-2026-9908",
            "amount_inr": 264820.00,  # ~9.5x vendor median, non-round
            "bank_account": "HDFC-6634",
            "bank_account_changed_days_ago": 240,
            "is_fraud": 1,
            "fraud_pattern": "stealth_ml_outlier",
        },
        {
            "payment_id": "PAY-0200",
            "timestamp": "2026-11-21 04:05:00",  # Saturday 4:05 AM
            "vendor_id": "V10",
            "vendor_name": "Karavali Infusion Care",
            "invoice_ref": "INV-2026-9909",
            "amount_inr": 194310.00,  # ~8.8x vendor median, non-round
            "bank_account": "CNRB-7402",
            "bank_account_changed_days_ago": 310,
            "is_fraud": 1,
            "fraud_pattern": "stealth_ml_outlier",
        },
    ]

    rows.extend(seeded_fraud)
    df = pd.DataFrame(rows).sort_values("timestamp").reset_index(drop=True)
    return df


def main() -> None:
    df = generate_dataset()
    df.to_csv(PAYMENTS_CSV, index=False)

    print(f"Generated {len(df)} synthetic payments -> {PAYMENTS_CSV}")
    print("\n=== Step 1: Seeded Fraud Pattern Breakdown ===")
    print(df["fraud_pattern"].value_counts().to_string())
    print("\nAmount summary (Legitimate vs Fraud):")
    print(df.groupby("is_fraud")["amount_inr"].agg(["count", "mean", "median", "max"]).round(2).to_string())


if __name__ == "__main__":
    main()
