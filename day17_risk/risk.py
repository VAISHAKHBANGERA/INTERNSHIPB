from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from day17_risk.generate_payments import PAYMENTS_CSV, generate_dataset

BASE_DIR = Path(__file__).parent
SCORED_CSV = BASE_DIR / "scored_payments.csv"
TOP10_MD = BASE_DIR / "top10_alerts.md"

RULE_WEIGHT = 0.55
ML_WEIGHT = 0.45


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute observable payment features (strictly no label leakage)."""
    out = df.copy()
    out["ts"] = pd.to_datetime(out["timestamp"])
    out = out.sort_values("ts").reset_index(drop=True)

    # Time features
    out["hour_of_day"] = out["ts"].dt.hour
    out["is_weekend"] = (out["ts"].dt.weekday >= 5).astype(int)
    out["is_off_hours"] = ((out["hour_of_day"] < 7) | (out["hour_of_day"] >= 21)).astype(int)

    # Vendor baseline ratio (robust median so outliers don't distort baseline)
    vendor_median = out.groupby("vendor_id")["amount_inr"].transform("median")
    out["amount_to_vendor_median"] = (out["amount_inr"] / vendor_median.clip(lower=1.0)).round(2)

    # Duplicate checks: (a) duplicate invoice_ref, (b) same vendor + exact amount within 48 hours
    out["is_dup_invoice_ref"] = out.duplicated(subset=["invoice_ref"], keep="first").astype(int)

    prev_ts = out.groupby(["vendor_id", "amount_inr"])["ts"].shift(1)
    hours_diff = (out["ts"] - prev_ts).dt.total_seconds() / 3600.0
    out["hours_since_same_vendor_amt"] = hours_diff.fillna(9999.0).round(2)
    out["is_rapid_duplicate"] = (out["hours_since_same_vendor_amt"] <= 48.0).astype(int)

    # Bank account recently changed (<= 7 days)
    out["is_recent_bank_change"] = (out["bank_account_changed_days_ago"] <= 7).astype(int)

    # Round amounts (exact multiples of Rs. 10,000 >= 50k) or structuring just under Rs. 50,000
    out["is_round_amount"] = (
        (out["amount_inr"] >= 50000.0) & (out["amount_inr"] % 10000.0 == 0)
    ).astype(int)
    out["is_near_threshold"] = (
        (out["amount_inr"] >= 49000.0) & (out["amount_inr"] < 50000.0)
    ).astype(int)

    return out


def compute_rule_scores(df: pd.DataFrame) -> pd.DataFrame:
    """Step 2: Deterministic fraud rules producing rule_score [0..1] and triggered rule reasons."""
    rule_scores: list[float] = []
    rule_reasons: list[list[str]] = []

    for row in df.itertuples(index=False):
        score = 0.0
        reasons: list[str] = []

        # Rule 1: Duplicate invoice ref or rapid duplicate vendor+amount (<= 48h)
        if row.is_dup_invoice_ref == 1:
            score += 0.65
            reasons.append(f"Duplicate invoice_ref '{row.invoice_ref}'")
        elif row.is_rapid_duplicate == 1:
            score += 0.55
            reasons.append(
                f"Duplicate vendor+amount (Rs. {row.amount_inr:,.0f}) within {row.hours_since_same_vendor_amt:.1f}h"
            )

        # Rule 2: Recent bank account change (<= 7 days)
        if row.is_recent_bank_change == 1:
            score += 0.45
            reasons.append(f"Bank account changed {row.bank_account_changed_days_ago}d ago")

        # Rule 3: Suspicious round amount or approval-threshold structuring
        if row.is_round_amount == 1:
            score += 0.25
            reasons.append(f"Exact round amount (Rs. {row.amount_inr:,.0f})")
        elif row.is_near_threshold == 1:
            score += 0.30
            reasons.append(f"Just below Rs. 50,000 approval threshold (Rs. {row.amount_inr:,.0f})")

        # Supporting context rule: extreme amount spike vs vendor median
        if row.amount_to_vendor_median >= 4.0:
            score += 0.25
            reasons.append(f"{row.amount_to_vendor_median:.1f}x vendor median")

        rule_scores.append(round(min(score, 1.0), 4))
        rule_reasons.append(reasons)

    out = df.copy()
    out["rule_score"] = rule_scores
    out["rule_reasons"] = rule_reasons
    return out


def compute_isolation_forest_scores(df: pd.DataFrame) -> pd.DataFrame:
    """Step 3: Unsupervised Isolation Forest anomaly score normalized to [0..1]."""
    feature_cols = [
        "amount_inr",
        "amount_to_vendor_median",
        "hour_of_day",
        "is_weekend",
        "is_off_hours",
        "bank_account_changed_days_ago",
        "is_dup_invoice_ref",
        "is_rapid_duplicate",
        "is_round_amount",
    ]
    X = StandardScaler().fit_transform(df[feature_cols].astype(float))

    iso = IsolationForest(
        n_estimators=200,
        contamination=0.06,  # Expected ~6% anomalous payments
        random_state=42,
    )
    iso.fit(X)

    # Higher decision_function = more normal -> negate so higher = more anomalous
    raw_anomaly = -iso.decision_function(X)
    min_v, max_v = float(raw_anomaly.min()), float(raw_anomaly.max())
    ml_norm = (raw_anomaly - min_v) / (max_v - min_v) if max_v > min_v else np.zeros_like(raw_anomaly)

    out = df.copy()
    out["ml_score"] = np.round(ml_norm, 4)
    return out


def build_one_line_reason(row: pd.Series) -> str:
    """Step 5: Human-readable one-line explanation combining rules + ML outlier drivers."""
    parts = list(row["rule_reasons"])

    ml_notes: list[str] = []
    if row["is_off_hours"] == 1:
        ml_notes.append(f"off-hours ({int(row['hour_of_day']):02d}:00)")
    if row["is_weekend"] == 1:
        ml_notes.append("weekend transfer")
    if row["amount_to_vendor_median"] >= 3.0 and not any("vendor median" in p for p in parts):
        ml_notes.append(f"{row['amount_to_vendor_median']:.1f}x vendor median")

    if row["ml_score"] >= 0.65:
        detail = f" ({', '.join(ml_notes)})" if ml_notes else ""
        parts.append(f"IsolationForest outlier={row['ml_score']:.2f}{detail}")

    if not parts:
        return f"Elevated anomaly score (ML={row['ml_score']:.2f}, {row['amount_to_vendor_median']:.1f}x median)"
    return "; ".join(parts)


def precision_at_k(df: pd.DataFrame, score_col: str, k: int = 10) -> float:
    top_k = df.sort_values(score_col, ascending=False).head(k)
    return float(top_k["is_fraud"].sum() / k)


def _format_md_table(headers: list[str], alignments: list[str], rows: list[list[str]]) -> list[str]:
    """Render a cleanly padded Markdown table with vertical pipe alignment."""
    safe_rows = [[c.replace("|", "/") for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in safe_rows), 3) for i, h in enumerate(headers)]

    def pad(text: str, width: int, align: str) -> str:
        if align == "right":
            return text.rjust(width)
        if align == "center":
            return text.center(width)
        return text.ljust(width)

    def sep_cell(width: int, align: str) -> str:
        if align == "right":
            return "-" * (width - 1) + ":"
        if align == "center":
            return ":" + "-" * (width - 2) + ":"
        return ":" + "-" * (width - 1)

    header_line = "| " + " | ".join(pad(h, widths[i], alignments[i]) for i, h in enumerate(headers)) + " |"
    sep_line = "| " + " | ".join(sep_cell(widths[i], alignments[i]) for i in range(len(headers))) + " |"
    body_lines = [
        "| " + " | ".join(pad(r[i], widths[i], alignments[i]) for i in range(len(headers))) + " |"
        for r in safe_rows
    ]
    return [header_line, sep_line, *body_lines]


def main() -> None:
    if not PAYMENTS_CSV.exists():
        df_raw = generate_dataset()
        df_raw.to_csv(PAYMENTS_CSV, index=False)
    else:
        df_raw = pd.read_csv(PAYMENTS_CSV)

    # Run Steps 2-4
    df = engineer_features(df_raw)
    df = compute_rule_scores(df)
    df = compute_isolation_forest_scores(df)
    df["combined_score"] = (RULE_WEIGHT * df["rule_score"] + ML_WEIGHT * df["ml_score"]).round(4)
    df["reason"] = df.apply(build_one_line_reason, axis=1)

    scored = df.sort_values("combined_score", ascending=False).reset_index(drop=True)
    scored["risk_rank"] = scored.index + 1

    # Save full scored table
    export_cols = [
        "risk_rank",
        "payment_id",
        "timestamp",
        "vendor_name",
        "invoice_ref",
        "amount_inr",
        "rule_score",
        "ml_score",
        "combined_score",
        "is_fraud",
        "fraud_pattern",
        "reason",
    ]
    scored[export_cols].to_csv(SCORED_CSV, index=False)

    # Step 5: Compute precision@10 across all 3 methods
    p10_rules = precision_at_k(scored, "rule_score", k=10)
    p10_ml = precision_at_k(scored, "ml_score", k=10)
    p10_combined = precision_at_k(scored, "combined_score", k=10)

    top10 = scored.head(10)

    print("=" * 95)
    print("TRUSTGUARD PAYMENT RISK SCORER — TOP 10 FLAGGED TRANSACTIONS")
    print("=" * 95)
    for row in top10.itertuples(index=False):
        tag = "TRUE FRAUD" if row.is_fraud == 1 else "FALSE POS "
        print(
            f"#{row.risk_rank:02d} | {row.payment_id} | Rs.{row.amount_inr:>10,.2f} | "
            f"comb={row.combined_score:.3f} (rule={row.rule_score:.2f}, ml={row.ml_score:.2f}) | "
            f"[{tag}] | {row.reason}"
        )

    print("\n" + "=" * 95)
    print(f"precision@10 (Rules only)          : {p10_rules:.2f} ({int(p10_rules * 10)}/10)")
    print(f"precision@10 (IsolationForest only): {p10_ml:.2f} ({int(p10_ml * 10)}/10)")
    print(f"precision@10 (Combined Rules + ML) : {p10_combined:.2f} ({int(p10_combined * 10)}/10)")
    print(f"Full scored table saved to         : {SCORED_CSV}")
    print("=" * 95)

    # Also save a clean Demo Friday markdown summary with aligned columns
    table_rows = []
    for row in top10.itertuples(index=False):
        gt = f"Fraud (`{row.fraud_pattern}`)" if row.is_fraud == 1 else "False Positive"
        table_rows.append([
            str(row.risk_rank),
            f"`{row.payment_id}`",
            row.vendor_name,
            f"{row.amount_inr:,.2f}",
            f"{row.rule_score:.2f}",
            f"{row.ml_score:.2f}",
            f"**{row.combined_score:.3f}**",
            gt,
            row.reason,
        ])

    top10_table = _format_md_table(
        headers=["Rank", "Payment ID", "Vendor", "Amount (INR)", "Rule", "ML", "Combined", "Ground Truth", "One-Line Reason"],
        alignments=["right", "left", "left", "right", "right", "right", "right", "center", "left"],
        rows=table_rows,
    )

    md_lines = [
        "# Day 17 - TrustGuard Payment Risk & Anomaly Report",
        "",
        f"- **Dataset:** {len(scored)} synthetic hospital vendor payments ({int(scored['is_fraud'].sum())} seeded fraud cases)",
        f"- **precision@10 (Rules only):** `{p10_rules:.2f}`",
        f"- **precision@10 (IsolationForest only):** `{p10_ml:.2f}`",
        f"- **precision@10 (Combined 0.55 Rules + 0.45 ML):** **`{p10_combined:.2f}`**",
        "",
        "## Top 10 Flagged Payments",
        "",
        *top10_table,
    ]

    TOP10_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"Demo Friday summary saved to       : {TOP10_MD}")


if __name__ == "__main__":
    main()
