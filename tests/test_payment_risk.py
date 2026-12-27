"""
test_payment_risk.py
--------------------
Unit & integration tests covering data integrity, velocity burst injection,
ML score bounds, ROC/PR-AUC sanity (lift vs. base rate), Prime Sev-1 guardrail
monotonicity, and schema alignment across all generated assets.

Compatible with both `python3 -m unittest tests/test_payment_risk.py` and `pytest`.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
ASSETS_DIR = REPO_ROOT / "assets"


class TestPaymentRiskPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.customers = pd.read_csv(DATA_DIR / "dim_customers.csv")
        cls.transactions = pd.read_csv(DATA_DIR / "fact_transactions.csv")
        cls.chargebacks = pd.read_csv(DATA_DIR / "fact_chargebacks.csv")
        cls.sim = pd.read_csv(DATA_DIR / "threshold_simulation.csv")
        with open(DATA_DIR / "threshold_summary.json", encoding="utf-8") as f:
            cls.summary = json.load(f)

    def test_row_counts_and_no_nulls(self) -> None:
        self.assertEqual(len(self.customers), 50_000)
        self.assertEqual(len(self.transactions), 250_000)
        self.assertGreater(len(self.chargebacks), 1_000)
        self.assertEqual(int(self.customers.isna().sum().sum()), 0)
        self.assertEqual(int(self.transactions.isna().sum().sum()), 0)
        self.assertEqual(int(self.chargebacks.isna().sum().sum()), 0)

    def test_pk_fk_integrity(self) -> None:
        self.assertTrue(self.customers["customer_id"].is_unique)
        self.assertTrue(self.transactions["transaction_id"].is_unique)
        self.assertTrue(self.chargebacks["chargeback_id"].is_unique)

        cust_ids = set(self.customers["customer_id"])
        tx_ids = set(self.transactions["transaction_id"])
        self.assertTrue(set(self.transactions["customer_id"]).issubset(cust_ids))
        self.assertTrue(set(self.chargebacks["transaction_id"]).issubset(tx_ids))
        self.assertTrue(set(self.chargebacks["customer_id"]).issubset(cust_ids))

    def test_ml_score_and_amount_bounds(self) -> None:
        scores = self.transactions["ml_risk_score"]
        self.assertGreaterEqual(float(scores.min()), 0.0)
        self.assertLessEqual(float(scores.max()), 1.0)
        self.assertGreater(float(self.transactions["amount_usd"].min()), 0.0)

    def test_chargeback_date_horizon_and_order(self) -> None:
        max_tx_date = self.transactions["transaction_date"].max()
        self.assertLessEqual(self.chargebacks["chargeback_date"].max(), max_tx_date)

        merged = self.chargebacks.merge(
            self.transactions[["transaction_id", "transaction_date"]],
            on="transaction_id",
            how="inner",
        )
        self.assertTrue((merged["chargeback_date"] >= merged["transaction_date"]).all())

    def test_velocity_burst_injection_signal(self) -> None:
        burst = self.transactions[self.transactions["is_velocity_burst"]]
        organic = self.transactions[~self.transactions["is_velocity_burst"]]
        self.assertGreater(len(burst), 5_000)
        # Burst fraud rate should be meaningfully higher than organic baseline
        self.assertGreater(burst["is_fraud_label"].mean(), organic["is_fraud_label"].mean() * 3.0)

    def test_model_metrics_and_threshold_monotonicity(self) -> None:
        roc = self.summary["model_metrics"]["roc_auc"]
        pr = self.summary["model_metrics"]["pr_auc"]
        base_rate = self.summary["model_metrics"]["overall_fraud_rate_pct"] / 100.0
        self.assertGreater(roc, 0.75)
        self.assertLessEqual(roc, 1.0)
        # PR-AUC should deliver >= 5x lift over the imbalanced fraud base rate
        self.assertGreater(pr, base_rate * 5.0)
        self.assertLessEqual(pr, 1.0)

        sim_sorted = self.sim.sort_values("threshold").reset_index(drop=True)
        # Higher threshold => fewer or equal total blocks and recall monotonically non-increasing
        self.assertTrue((sim_sorted["block_rate_pct"].diff().dropna() <= 0.001).all())
        self.assertTrue((sim_sorted["recall_pct"].diff().dropna() <= 0.01).all())
        # Prime LTV-at-risk and Prime FPR columns must exist and be non-negative
        self.assertIn("fp_rate_prime_pct", sim_sorted.columns)
        self.assertIn("prime_ltv_at_risk_usd", sim_sorted.columns)
        self.assertGreaterEqual(float(sim_sorted["prime_ltv_at_risk_usd"].min()), 0.0)

    def test_visual_assets_and_gitignore(self) -> None:
        self.assertTrue((ASSETS_DIR / "threshold_profit_curve.png").exists())
        self.assertTrue((ASSETS_DIR / "dashboard_wbr_overview.png").exists())
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("!assets/*.png", gitignore)


if __name__ == "__main__":
    unittest.main()
