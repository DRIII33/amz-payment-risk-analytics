"""
01_generate_payment_data.py
---------------------------
Deterministic synthetic data generator for the Amazon Payment Risk Support (VAR)
analytics warehouse (`driiiportfolio.payment_risk_dw`).

Key fixes baked in:
- BUG 2: Creates `data/` and `assets/` directories automatically.
- BUG 5: Injects realistic Card-Testing / Account Takeover (ATO) velocity bursts
  (clustered rapid-fire transactions within 24h targeting gift_card & electronics).
- AUD-01: Clamps `chargeback_date <= END_DATE` (explicit simulation horizon).
- AUD-02: Formats `transaction_ts` as UTC ISO-8601 for BigQuery TIMESTAMP compatibility.
- AUD-03: Generates calibrated `ml_risk_score` in [0.0001, 0.9999] with zero target
  date leakage (noise-calibrated signal independent of post-event chargeback resolution).
"""

from __future__ import annotations

import json
from pathlib import Path
import numpy as np
import pandas as pd

SEED = 42
N_CUSTOMERS = 50_000
N_TRANSACTIONS = 250_000
START_DATE = pd.Timestamp("2025-10-01 00:00:00", tz="UTC")
END_DATE = pd.Timestamp("2026-03-31 23:59:59", tz="UTC")

DATA_DIR = Path("data")
ASSETS_DIR = Path("assets")


def make_dirs() -> None:
    """BUG 2 fix: guarantee output directories exist on fresh clones or Colab."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)


def generate_customers(rng: np.random.Generator) -> pd.DataFrame:
    customer_ids = np.array([f"CUST-{i:06d}" for i in range(1, N_CUSTOMERS + 1)])
    is_prime = rng.random(N_CUSTOMERS) < 0.58

    # Account tenure (days prior to END_DATE), skewed realistically
    tenure_days = np.clip(
        rng.gamma(shape=2.2, scale=280, size=N_CUSTOMERS).astype(int),
        1,
        3650,
    )
    signup_dates = (END_DATE.normalize() - pd.to_timedelta(tenure_days, unit="D")).date

    # Historical LTV higher for Prime members and longer tenure
    base_ltv = np.where(
        is_prime,
        rng.lognormal(mean=7.15, sigma=0.72, size=N_CUSTOMERS),
        rng.lognormal(mean=6.05, sigma=0.78, size=N_CUSTOMERS),
    )
    tenure_factor = np.clip(0.35 + (tenure_days / 730.0) * 0.65, 0.35, 1.8)
    historical_ltv_usd = np.round(np.clip(base_ltv * tenure_factor, 25.0, 25_000.0), 2)

    regions = rng.choice(
        ["NA-WEST", "NA-EAST", "NA-CENTRAL", "NA-SOUTH", "INTL-CROSS"],
        size=N_CUSTOMERS,
        p=[0.24, 0.28, 0.20, 0.18, 0.10],
    )
    payment_risk_tier = np.where(
        tenure_days < 30,
        "NEW_ACCOUNT",
        np.where(tenure_days < 180, "DEVELOPING", "ESTABLISHED"),
    )

    return pd.DataFrame(
        {
            "customer_id": customer_ids,
            "signup_date": signup_dates,
            "tenure_days": tenure_days,
            "is_prime_member": is_prime,
            "historical_ltv_usd": historical_ltv_usd,
            "region": regions,
            "account_tier": payment_risk_tier,
        }
    )


def generate_transactions(
    rng: np.random.Generator, customers: pd.DataFrame
) -> tuple[pd.DataFrame, dict]:
    total_seconds = int((END_DATE - START_DATE).total_seconds())

    # Reserve ~3.2% of transactions for coordinated Card-Testing / ATO velocity bursts
    n_burst_events = 1_350
    burst_sizes = rng.integers(4, 9, size=n_burst_events)  # 4 to 8 tx per burst
    n_burst_tx = int(burst_sizes.sum())
    n_organic_tx = N_TRANSACTIONS - n_burst_tx

    # 1. Organic baseline traffic
    org_cust_idx = rng.integers(0, N_CUSTOMERS, size=n_organic_tx)
    org_offsets = rng.integers(0, total_seconds - 86_400, size=n_organic_tx)
    org_categories = rng.choice(
        ["electronics", "gift_card", "apparel", "home_goods", "grocery", "digital_media"],
        size=n_organic_tx,
        p=[0.18, 0.08, 0.22, 0.20, 0.18, 0.14],
    )
    org_is_burst = np.zeros(n_organic_tx, dtype=bool)
    org_burst_id = np.full(n_organic_tx, "NONE", dtype=object)

    # 2. Injected Card-Testing / ATO Velocity Bursts (BUG 5 fix)
    burst_cust_pool = rng.choice(N_CUSTOMERS, size=n_burst_events, replace=False)
    # Bias burst windows slightly toward the latest 30 days so recent monitoring surfaces them
    recent_mask = rng.random(n_burst_events) < 0.45
    burst_start_offsets = np.where(
        recent_mask,
        rng.integers(total_seconds - 30 * 86_400, total_seconds - 86_400, size=n_burst_events),
        rng.integers(0, total_seconds - 30 * 86_400, size=n_burst_events),
    )

    b_cust_idx = np.repeat(burst_cust_pool, burst_sizes)
    b_start = np.repeat(burst_start_offsets, burst_sizes)
    # Rapid-fire spacing inside 1 to 18 hours (all well within 24h / 86400s window)
    intra_jitter = rng.integers(15, 18 * 3_600, size=n_burst_tx)
    b_offsets = np.clip(b_start + intra_jitter, 0, total_seconds - 1)
    b_categories = rng.choice(
        ["gift_card", "electronics", "digital_media", "apparel"],
        size=n_burst_tx,
        p=[0.46, 0.34, 0.14, 0.06],
    )
    b_is_burst = np.ones(n_burst_tx, dtype=bool)
    b_burst_id = np.repeat(
        np.array([f"BURST-{i:04d}" for i in range(1, n_burst_events + 1)]),
        burst_sizes,
    )

    # Combine & sort chronologically
    cust_idx = np.concatenate([org_cust_idx, b_cust_idx])
    offsets = np.concatenate([org_offsets, b_offsets])
    categories = np.concatenate([org_categories, b_categories])
    is_burst = np.concatenate([org_is_burst, b_is_burst])
    burst_ids = np.concatenate([org_burst_id, b_burst_id])

    order = np.argsort(offsets, kind="mergesort")
    cust_idx = cust_idx[order]
    offsets = offsets[order]
    categories = categories[order]
    is_burst = is_burst[order]
    burst_ids = burst_ids[order]

    tx_ts = START_DATE + pd.to_timedelta(offsets, unit="s")
    tx_ids = np.array([f"TX-{i:07d}" for i in range(1, N_TRANSACTIONS + 1)])

    # Transaction amounts by category (elevated high-value exposure on electronics & gift cards)
    cat_mu = {
        "electronics": 5.35,
        "gift_card": 4.95,
        "apparel": 4.10,
        "home_goods": 4.35,
        "grocery": 3.85,
        "digital_media": 3.20,
    }
    mu_arr = np.array([cat_mu[c] for c in categories])
    amounts = np.round(np.clip(rng.lognormal(mean=mu_arr, sigma=0.72), 5.0, 4_500.0), 2)

    payment_methods = rng.choice(
        ["credit_card", "debit_card", "gift_card_balance", "bnpl"],
        size=N_TRANSACTIONS,
        p=[0.54, 0.24, 0.14, 0.08],
    )
    devices = rng.choice(
        ["mobile_app", "desktop_web", "mobile_web"],
        size=N_TRANSACTIONS,
        p=[0.52, 0.30, 0.18],
    )

    # Customer risk covariates
    cust_is_prime = customers["is_prime_member"].to_numpy()[cust_idx]
    cust_tenure = customers["tenure_days"].to_numpy()[cust_idx]
    cust_id_arr = customers["customer_id"].to_numpy()[cust_idx]

    # True latent fraud log-odds (realistic class imbalance ~2.1-2.6% overall)
    logit = (
        -4.95
        + np.where(is_burst, 2.85, 0.0)
        + np.where(categories == "gift_card", 1.15, 0.0)
        + np.where(categories == "electronics", 0.70, 0.0)
        + np.where(cust_tenure < 30, 1.35, np.where(cust_tenure < 180, 0.45, -0.35))
        + np.where(cust_is_prime, -0.75, 0.35)
        + np.where(amounts > 500, 0.85, np.where(amounts > 250, 0.35, 0.0))
        + np.where(payment_methods == "gift_card_balance", 0.65, 0.0)
    )
    true_prob = 1.0 / (1.0 + np.exp(-logit))
    is_fraud = rng.random(N_TRANSACTIONS) < true_prob

    # Calibrated ML risk score (AUD-03: derived from noisy covariates, NOT label itself)
    score_logit = logit + rng.normal(0.0, 0.92, size=N_TRANSACTIONS)
    ml_risk_score = np.round(np.clip(1.0 / (1.0 + np.exp(-score_logit)), 0.0001, 0.9999), 6)

    # Decision outcome under baseline production threshold = 0.50
    baseline_threshold = 0.50
    action_taken = np.where(ml_risk_score >= baseline_threshold, "BLOCKED", "APPROVED")

    # Format timestamps cleanly as UTC ISO-8601 strings (AUD-02)
    tx_ts_str = tx_ts.strftime("%Y-%m-%d %H:%M:%S+00:00")
    tx_date_str = tx_ts.strftime("%Y-%m-%d")

    df_tx = pd.DataFrame(
        {
            "transaction_id": tx_ids,
            "customer_id": cust_id_arr,
            "transaction_ts": tx_ts_str,
            "transaction_date": tx_date_str,
            "amount_usd": amounts,
            "product_category": categories,
            "payment_method": payment_methods,
            "device_type": devices,
            "is_velocity_burst": is_burst,
            "burst_id": burst_ids,
            "ml_risk_score": ml_risk_score,
            "is_fraud_label": is_fraud,
            "baseline_action": action_taken,
        }
    )

    meta = {
        "n_burst_events": n_burst_events,
        "n_burst_transactions": n_burst_tx,
        "burst_fraud_rate_pct": round(float(is_fraud[is_burst].mean() * 100), 2),
        "organic_fraud_rate_pct": round(float(is_fraud[~is_burst].mean() * 100), 2),
        "baseline_threshold": baseline_threshold,
    }
    return df_tx, meta


def generate_chargebacks(
    rng: np.random.Generator, df_tx: pd.DataFrame
) -> pd.DataFrame:
    """Only fraudulent transactions that slip through approval or trigger disputes generate chargebacks."""
    fraud_mask = df_tx["is_fraud_label"].to_numpy()
    cb_candidates = df_tx.loc[fraud_mask].copy()

    # 78% of true fraud cases convert to formal chargebacks within 3-45 days (AUD-01 clamped)
    reported_mask = rng.random(len(cb_candidates)) < 0.78
    cb_candidates = cb_candidates.loc[reported_mask].copy().reset_index(drop=True)

    lag_days = rng.integers(3, 46, size=len(cb_candidates))
    tx_dates = pd.to_datetime(cb_candidates["transaction_date"], utc=True)
    raw_cb_dates = tx_dates + pd.to_timedelta(lag_days, unit="D")
    end_norm = END_DATE.normalize()
    clamped_cb_dates = raw_cb_dates.where(raw_cb_dates <= end_norm, end_norm)
    was_clamped = (raw_cb_dates > end_norm).sum()

    reason_codes = rng.choice(
        ["UNAUTHORIZED_TX", "FRIENDLY_FRAUD", "ITEM_NOT_RECEIVED", "CARD_TESTING_ATO"],
        size=len(cb_candidates),
        p=[0.46, 0.22, 0.14, 0.18],
    )
    recovery_status = rng.choice(
        ["UNRECOVERED", "RECOVERED", "PENDING_DISPUTE"],
        size=len(cb_candidates),
        p=[0.68, 0.20, 0.12],
    )
    # Chargeback fee + disputed amount
    disputed_amt = cb_candidates["amount_usd"].to_numpy()
    recovered_amt = np.where(
        recovery_status == "RECOVERED",
        np.round(disputed_amt * rng.uniform(0.70, 1.00, size=len(cb_candidates)), 2),
        0.0,
    )
    fee_usd = np.full(len(cb_candidates), 15.0)
    net_loss_usd = np.round(disputed_amt + fee_usd - recovered_amt, 2)

    df_cb = pd.DataFrame(
        {
            "chargeback_id": [f"CB-{i:06d}" for i in range(1, len(cb_candidates) + 1)],
            "transaction_id": cb_candidates["transaction_id"].to_numpy(),
            "customer_id": cb_candidates["customer_id"].to_numpy(),
            "chargeback_date": clamped_cb_dates.dt.strftime("%Y-%m-%d"),
            "reason_code": reason_codes,
            "recovery_status": recovery_status,
            "disputed_amount_usd": disputed_amt,
            "recovered_amount_usd": recovered_amt,
            "chargeback_fee_usd": fee_usd,
            "net_loss_usd": net_loss_usd,
            "is_horizon_clamped": (raw_cb_dates > end_norm).to_numpy(),
        }
    )
    df_cb.attrs["horizon_clamped_count"] = int(was_clamped)
    return df_cb


def main() -> None:
    make_dirs()
    rng = np.random.default_rng(SEED)

    customers = generate_customers(rng)
    transactions, burst_meta = generate_transactions(rng, customers)
    chargebacks = generate_chargebacks(rng, transactions)

    customers.to_csv(DATA_DIR / "dim_customers.csv", index=False)
    transactions.to_csv(DATA_DIR / "fact_transactions.csv", index=False)
    chargebacks.to_csv(DATA_DIR / "fact_chargebacks.csv", index=False)

    print(f"Generated dim_customers.csv:     {len(customers):>10,} rows")
    print(f"Generated fact_transactions.csv: {len(transactions):>10,} rows")
    print(f"Generated fact_chargebacks.csv:  {len(chargebacks):>10,} rows")
    print(
        f"Velocity bursts injected: {burst_meta['n_burst_events']:,} clusters "
        f"({burst_meta['n_burst_transactions']:,} tx | "
        f"burst fraud {burst_meta['burst_fraud_rate_pct']:.2f}% vs "
        f"organic {burst_meta['organic_fraud_rate_pct']:.2f}%)"
    )
    print(
        f"Overall fraud rate: {transactions['is_fraud_label'].mean()*100:.2f}% | "
        f"Horizon-clamped chargebacks (<= {END_DATE.date()}): "
        f"{chargebacks.attrs['horizon_clamped_count']:,}"
    )

    with open(DATA_DIR / "generation_metadata.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "seed": SEED,
                "n_customers": len(customers),
                "n_transactions": len(transactions),
                "n_chargebacks": len(chargebacks),
                "start_date": str(START_DATE.date()),
                "end_date": str(END_DATE.date()),
                "overall_fraud_rate_pct": round(float(transactions["is_fraud_label"].mean() * 100), 3),
                "horizon_clamped_chargebacks": chargebacks.attrs["horizon_clamped_count"],
                "gross_merchandise_value_usd": round(float(transactions["amount_usd"].sum()), 2),
                "total_chargeback_net_loss_usd": round(float(chargebacks["net_loss_usd"].sum()), 2),
                **burst_meta,
            },
            f,
            indent=2,
        )


if __name__ == "__main__":
    main()
