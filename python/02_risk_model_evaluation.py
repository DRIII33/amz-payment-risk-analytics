"""
02_risk_model_evaluation.py
---------------------------
Evaluates the calibrated payment risk scoring model across thresholds 0.05..0.95,
computes Prime vs. Non-Prime False Positive Rates (Sev-1 guardrail: Prime FPR > 2.5%),
quantifies LTV-at-risk, exports `data/threshold_simulation.csv` and
`data/threshold_summary.json`, and generates portfolio visuals:
- `assets/threshold_profit_curve.png`
- `assets/dashboard_wbr_overview.png`

Pure NumPy/Pandas/SciPy implementation (zero scikit-learn requirement).
"""

from __future__ import annotations

import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick

DATA_DIR = Path("data")
ASSETS_DIR = Path("assets")

# Business economics assumptions (explicitly documented in Executive_Summary.md)
GROSS_MARGIN_PCT = 0.25          # Lost margin on falsely declined legitimate order
CHARGEBACK_FEE_USD = 15.0        # Fixed network/processor dispute fee per fraud tx
PRIME_FPR_SEV1_LIMIT_PCT = 2.50  # From docs/SOP_Risk_Operations.md


def compute_roc_auc(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Exact Mann-Whitney U ROC-AUC without external ML libraries."""
    y_true = np.asarray(y_true, dtype=bool)
    pos = y_true.sum()
    neg = len(y_true) - pos
    if pos == 0 or neg == 0:
        return 0.5
    order = np.argsort(y_score, kind="mergesort")
    ranks = np.empty_like(order, dtype=np.float64)
    sorted_scores = y_score[order]
    # Average ranks for ties
    n = len(sorted_scores)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and sorted_scores[j + 1] == sorted_scores[i]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        ranks[order[i : j + 1]] = avg_rank
        i = j + 1
    rank_sum_pos = ranks[y_true].sum()
    return float((rank_sum_pos - pos * (pos + 1) / 2.0) / (pos * neg))


def compute_pr_auc(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Step-wise Average Precision (PR-AUC)."""
    y_true = np.asarray(y_true, dtype=bool)
    total_pos = y_true.sum()
    if total_pos == 0:
        return 0.0
    order = np.argsort(-y_score, kind="mergesort")
    y_sorted = y_true[order]
    tp = np.cumsum(y_sorted)
    ranks = np.arange(1, len(y_sorted) + 1)
    precision = tp / ranks
    # Average precision at positive instances
    return float(precision[y_sorted].sum() / total_pos)


def evaluate_thresholds(df: pd.DataFrame) -> pd.DataFrame:
    y_true = df["is_fraud_label"].to_numpy(dtype=bool)
    scores = df["ml_risk_score"].to_numpy(dtype=np.float64)
    amounts = df["amount_usd"].to_numpy(dtype=np.float64)
    is_prime = df["is_prime_member"].to_numpy(dtype=bool)
    ltv = df["historical_ltv_usd"].to_numpy(dtype=np.float64)

    legit_mask = ~y_true
    prime_legit = legit_mask & is_prime
    non_prime_legit = legit_mask & (~is_prime)
    n_prime_legit = int(prime_legit.sum())
    n_non_prime_legit = int(non_prime_legit.sum())
    total_legit = int(legit_mask.sum())
    total_fraud = int(y_true.sum())

    # Baseline: approving all transactions incurs all fraud losses + fees
    baseline_fraud_loss = float((amounts[y_true] + CHARGEBACK_FEE_USD).sum())

    thresholds = np.round(np.arange(0.05, 0.951, 0.025), 3)
    rows = []

    for th in thresholds:
        blocked = scores >= th
        tp = int((blocked & y_true).sum())
        fp = int((blocked & legit_mask).sum())
        fn = int(((~blocked) & y_true).sum())
        tn = int(((~blocked) & legit_mask).sum())

        fp_prime = int((blocked & prime_legit).sum())
        fp_non_prime = int((blocked & non_prime_legit).sum())

        fraud_saved_usd = float((amounts[blocked & y_true] + CHARGEBACK_FEE_USD).sum())
        fraud_loss_missed_usd = float((amounts[(~blocked) & y_true] + CHARGEBACK_FEE_USD).sum())
        legit_gmv_blocked_usd = float(amounts[blocked & legit_mask].sum())
        margin_lost_usd = legit_gmv_blocked_usd * GROSS_MARGIN_PCT

        # Net economic value vs. no-model baseline
        net_profit_impact_usd = fraud_saved_usd - margin_lost_usd

        # LTV-at-risk (BUG 4 fix: Prime vs Non-Prime customer lifetime exposure)
        prime_ltv_at_risk_usd = float(ltv[blocked & prime_legit].sum())
        non_prime_ltv_at_risk_usd = float(ltv[blocked & non_prime_legit].sum())

        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / total_fraud if total_fraud else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        fpr_overall = (fp / total_legit * 100.0) if total_legit else 0.0
        fpr_prime = (fp_prime / n_prime_legit * 100.0) if n_prime_legit else 0.0
        fpr_non_prime = (fp_non_prime / n_non_prime_legit * 100.0) if n_non_prime_legit else 0.0

        rows.append(
            {
                "threshold": float(th),
                "true_positives": tp,
                "false_positives": fp,
                "false_negatives": fn,
                "true_negatives": tn,
                "block_rate_pct": round(float(blocked.mean() * 100.0), 3),
                "precision_pct": round(precision * 100.0, 2),
                "recall_pct": round(recall * 100.0, 2),
                "f1_score": round(f1, 4),
                "fp_rate_overall_pct": round(fpr_overall, 3),
                "fp_rate_prime_pct": round(fpr_prime, 3),
                "fp_rate_non_prime_pct": round(fpr_non_prime, 3),
                "prime_sev1_breach": bool(fpr_prime > PRIME_FPR_SEV1_LIMIT_PCT),
                "fraud_saved_usd": round(fraud_saved_usd, 2),
                "fraud_loss_missed_usd": round(fraud_loss_missed_usd, 2),
                "legit_gmv_blocked_usd": round(legit_gmv_blocked_usd, 2),
                "margin_lost_usd": round(margin_lost_usd, 2),
                "net_profit_impact_usd": round(net_profit_impact_usd, 2),
                "prime_ltv_at_risk_usd": round(prime_ltv_at_risk_usd, 2),
                "non_prime_ltv_at_risk_usd": round(non_prime_ltv_at_risk_usd, 2),
                "baseline_fraud_loss_usd": round(baseline_fraud_loss, 2),
            }
        )

    return pd.DataFrame(rows)


def plot_threshold_profit_curve(sim: pd.DataFrame, opt_unconstrained: pd.Series, opt_safe: pd.Series) -> None:
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.spines.top": False, "axes.spines.right": False})
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), dpi=160)
    fig.patch.set_facecolor("#FFFFFF")

    # Panel 1: Net Profit Impact vs. Threshold
    ax1.plot(sim["threshold"], sim["net_profit_impact_usd"] / 1e3, color="#111827", linewidth=2.4, label="Net Profit Impact")
    ax1.plot(sim["threshold"], sim["fraud_saved_usd"] / 1e3, color="#008052", linewidth=1.6, linestyle="--", label="Fraud Loss Saved")
    ax1.plot(sim["threshold"], -sim["margin_lost_usd"] / 1e3, color="#C52824", linewidth=1.6, linestyle=":", label="Margin Lost (FP)")
    ax1.axhline(0, color="#9CA3AF", linewidth=0.9)
    ax1.axvline(opt_unconstrained["threshold"], color="#6B7280", linestyle="--", linewidth=1.1, label=f"Max Profit ({opt_unconstrained['threshold']:.3f})")
    ax1.axvline(opt_safe["threshold"], color="#2563EB", linestyle="-.", linewidth=1.4, label=f"Sev-1 Safe Opt ({opt_safe['threshold']:.3f})")
    ax1.set_title("Economic Impact by Decision Threshold", fontsize=12, fontweight="bold", pad=10)
    ax1.set_xlabel("ML Risk Score Threshold")
    ax1.set_ylabel("USD ($ Thousands)")
    ax1.yaxis.set_major_formatter(mtick.StrMethodFormatter("${x:,.0f}k"))
    ax1.grid(axis="y", alpha=0.25)
    ax1.legend(frameon=False, fontsize=8.2, loc="best")

    # Panel 2: Prime vs. Non-Prime False Positive Rate & Sev-1 Guardrail
    ax2.plot(sim["threshold"], sim["fp_rate_prime_pct"], color="#2563EB", linewidth=2.3, label="Prime FPR (%)")
    ax2.plot(sim["threshold"], sim["fp_rate_non_prime_pct"], color="#F59E0B", linewidth=2.1, linestyle="--", label="Non-Prime FPR (%)")
    ax2.axhline(PRIME_FPR_SEV1_LIMIT_PCT, color="#C52824", linewidth=1.6, linestyle="--", label=f"Sev-1 Guardrail ({PRIME_FPR_SEV1_LIMIT_PCT:.1f}%)")
    ax2.fill_between(
        sim["threshold"],
        PRIME_FPR_SEV1_LIMIT_PCT,
        ax2.get_ylim()[1] if ax2.get_ylim()[1] > PRIME_FPR_SEV1_LIMIT_PCT else 15,
        color="#FEE2E2",
        alpha=0.35,
        label="Sev-1 Breach Zone",
    )
    ax2.set_ylim(0, min(25, max(8.0, float(sim["fp_rate_non_prime_pct"].max()) * 0.45)))
    ax2.set_title("Prime vs. Non-Prime False Positive Rate", fontsize=12, fontweight="bold", pad=10)
    ax2.set_xlabel("ML Risk Score Threshold")
    ax2.set_ylabel("False Positive Rate (%)")
    ax2.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax2.grid(axis="y", alpha=0.25)
    ax2.legend(frameon=False, fontsize=8.2, loc="upper right")

    fig.suptitle("Amazon Payment Risk Support — Threshold Optimizer & Prime Sev-1 Guardrail", fontsize=13.5, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(ASSETS_DIR / "threshold_profit_curve.png", bbox_inches="tight", dpi=160)
    plt.close(fig)


def plot_wbr_overview(df: pd.DataFrame) -> None:
    """Generates a 2x2 executive WBR overview visual (`assets/dashboard_wbr_overview.png`)."""
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(2, 2, figsize=(13, 8.2), dpi=160)
    fig.patch.set_facecolor("#FFFFFF")

    # 1. Weekly fraud rate trend
    dt = pd.to_datetime(df["transaction_date"])
    weekly = df.assign(week=dt.dt.to_period("W").dt.start_time).groupby("week", as_index=False).agg(
        tx_count=("transaction_id", "count"),
        fraud_rate=("is_fraud_label", "mean"),
        burst_share=("is_velocity_burst", "mean"),
    )
    ax = axes[0, 0]
    ax.plot(weekly["week"], weekly["fraud_rate"] * 100, color="#111827", linewidth=2.1)
    ax.set_title("Weekly Fraud Rate (%)", fontsize=11, fontweight="bold")
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=1))
    ax.tick_params(axis="x", rotation=25, labelsize=8)
    ax.grid(axis="y", alpha=0.25)

    # 2. Fraud rate by product category
    cat = df.groupby("product_category", as_index=False).agg(
        fraud_rate=("is_fraud_label", "mean"),
        gmv=("amount_usd", "sum"),
    ).sort_values("fraud_rate", ascending=True)
    ax = axes[0, 1]
    colors = ["#2563EB" if c in ("gift_card", "electronics") else "#6B7280" for c in cat["product_category"]]
    ax.barh(cat["product_category"], cat["fraud_rate"] * 100, color=colors)
    ax.set_title("Fraud Rate by Product Category", fontsize=11, fontweight="bold")
    ax.xaxis.set_major_formatter(mtick.PercentFormatter(decimals=1))
    ax.grid(axis="x", alpha=0.25)

    # 3. Prime vs Non-Prime fraud rate by account tier
    tier = df.groupby(["account_tier", "is_prime_member"], as_index=False)["is_fraud_label"].mean()
    tier_order = ["NEW_ACCOUNT", "DEVELOPING", "ESTABLISHED"]
    prime_vals = [float(tier[(tier["account_tier"] == t) & (tier["is_prime_member"])]["is_fraud_label"].iloc[0]) * 100 for t in tier_order]
    non_vals = [float(tier[(tier["account_tier"] == t) & (~tier["is_prime_member"])]["is_fraud_label"].iloc[0]) * 100 for t in tier_order]
    x = np.arange(len(tier_order))
    w = 0.36
    ax = axes[1, 0]
    ax.bar(x - w / 2, prime_vals, width=w, color="#2563EB", label="Prime")
    ax.bar(x + w / 2, non_vals, width=w, color="#9CA3AF", label="Non-Prime")
    ax.set_xticks(x)
    ax.set_xticklabels(["New (<30d)", "Developing (30–179d)", "Established (180d+)"])
    ax.set_title("Fraud Rate by Tenure Tier & Prime Status", fontsize=11, fontweight="bold")
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=1))
    ax.legend(frameon=False, fontsize=8.5)
    ax.grid(axis="y", alpha=0.25)

    # 4. Velocity burst vs organic fraud rate
    burst_stats = df.groupby("is_velocity_burst", as_index=False).agg(
        fraud_rate=("is_fraud_label", "mean"),
        tx_count=("transaction_id", "count"),
    )
    labels = ["Organic Traffic", "ATO / Velocity Burst"]
    vals = [
        float(burst_stats.loc[~burst_stats["is_velocity_burst"], "fraud_rate"].iloc[0]) * 100,
        float(burst_stats.loc[burst_stats["is_velocity_burst"], "fraud_rate"].iloc[0]) * 100,
    ]
    ax = axes[1, 1]
    bars = ax.bar(labels, vals, color=["#6B7280", "#C52824"], width=0.55)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.4, f"{v:.1f}%", ha="center", va="bottom", fontsize=9.5, fontweight="bold")
    ax.set_title("Fraud Rate: Organic vs. Injected Velocity Bursts", fontsize=11, fontweight="bold")
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax.set_ylim(0, max(vals) * 1.25)
    ax.grid(axis="y", alpha=0.25)

    fig.suptitle("Amazon Payment Risk Support — WBR Executive Overview (250k Transactions)", fontsize=14, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(ASSETS_DIR / "dashboard_wbr_overview.png", bbox_inches="tight", dpi=160)
    plt.close(fig)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    customers = pd.read_csv(DATA_DIR / "dim_customers.csv")
    transactions = pd.read_csv(DATA_DIR / "fact_transactions.csv")

    merged = transactions.merge(
        customers[["customer_id", "is_prime_member", "historical_ltv_usd", "account_tier", "tenure_days"]],
        on="customer_id",
        how="left",
    )

    y_true = merged["is_fraud_label"].to_numpy(dtype=bool)
    y_score = merged["ml_risk_score"].to_numpy(dtype=np.float64)

    roc_auc = compute_roc_auc(y_true, y_score)
    pr_auc = compute_pr_auc(y_true, y_score)
    brier_score = float(np.mean((y_score - y_true.astype(np.float64)) ** 2))

    sim = evaluate_thresholds(merged)
    sim.to_csv(DATA_DIR / "threshold_simulation.csv", index=False)

    opt_unconstrained = sim.loc[sim["net_profit_impact_usd"].idxmax()]
    safe_candidates = sim.loc[~sim["prime_sev1_breach"]]
    opt_safe = safe_candidates.loc[safe_candidates["net_profit_impact_usd"].idxmax()] if len(safe_candidates) else opt_unconstrained
    baseline_row = sim.loc[(sim["threshold"] - 0.50).abs().idxmin()]

    summary = {
        "model_metrics": {
            "roc_auc": round(roc_auc, 4),
            "pr_auc": round(pr_auc, 4),
            "brier_score": round(brier_score, 4),
            "total_transactions": int(len(merged)),
            "total_fraud_transactions": int(y_true.sum()),
            "overall_fraud_rate_pct": round(float(y_true.mean() * 100.0), 3),
        },
        "economics_assumptions": {
            "gross_margin_pct": GROSS_MARGIN_PCT,
            "chargeback_fee_usd": CHARGEBACK_FEE_USD,
            "prime_fpr_sev1_limit_pct": PRIME_FPR_SEV1_LIMIT_PCT,
        },
        "baseline_0_50": baseline_row.to_dict(),
        "optimal_unconstrained": opt_unconstrained.to_dict(),
        "optimal_prime_safe": opt_safe.to_dict(),
    }

    with open(DATA_DIR / "threshold_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    plot_threshold_profit_curve(sim, opt_unconstrained, opt_safe)
    plot_wbr_overview(merged)

    print(f"ROC-AUC: {roc_auc:.4f} | PR-AUC: {pr_auc:.4f} | Brier: {brier_score:.4f}")
    print(
        f"Unconstrained Optimal Threshold: {opt_unconstrained['threshold']:.3f} | "
        f"Net Impact: ${opt_unconstrained['net_profit_impact_usd']:,.2f} | "
        f"Prime FPR: {opt_unconstrained['fp_rate_prime_pct']:.3f}% "
        f"(Sev-1 breach={opt_unconstrained['prime_sev1_breach']})"
    )
    print(
        f"Prime-Safe Optimal Threshold:    {opt_safe['threshold']:.3f} | "
        f"Net Impact: ${opt_safe['net_profit_impact_usd']:,.2f} | "
        f"Prime FPR: {opt_safe['fp_rate_prime_pct']:.3f}% | "
        f"Prime LTV at Risk: ${opt_safe['prime_ltv_at_risk_usd']:,.2f}"
    )


if __name__ == "__main__":
    main()
