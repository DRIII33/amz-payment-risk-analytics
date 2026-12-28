# Amazon Payment Risk Support (VAR) — Analytics & Decisioning Portfolio

---

#### **Business Analyst II:** **Daniel Rodriguez III**

#### **Date:** December 28, 2026
---

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/drive/1lVNjgvZfWrf8XQu-qXzqSRpVLk2QnSA8)

End-to-end payment risk analytics warehouse, automated data quality gate, calibrated ML threshold optimizer, and Weekly Business Review (WBR) reporting suite tailored for **Amazon Business Analyst II – AMZ9666.8 (Seattle, WA)**.

* **Cloud Warehouse:** Google BigQuery (`driiiportfolio.payment_risk_dw`)
* **Live Looker Studio Dashboard:** `[Looker Studio Live Link]` *(replace with public Viewer URL)*
* **LinkedIn MP4 Walkthrough:** `[LinkedIn / MP4 Walkthrough Link]` *(add post URL or `assets/looker_wbr_walkthrough.mp4` if < 50 MB)*
* **Colab Walkthrough:** [Open in Google Colab](https://colab.research.google.com/drive/1lVNjgvZfWrf8XQu-qXzqSRpVLk2QnSA8)

## Key Verified Metrics (Seed `42`, `2025-10-01` – `2026-03-31`)

| Metric | Baseline (`0.500`) | Optimal (`0.300`) | Delta |
|---|---:|---:|---:|
| Gross GMV (250,000 tx, 50,000 customers) | $29,704,226.93 | $29,704,226.93 | — |
| Overall Fraud Rate (3,496 fraud tx) | 1.398% | 1.398% | — |
| Net Economic Impact vs. No-Model | $44,957.43 | $84,993.63 | +$40,036.20 (+89.1%) |
| Fraud Loss Saved | $76,074.03 | $175,056.87 | +$98,982.84 |
| Margin Lost (False Positives, 25% GM) | $31,116.60 | $90,063.24 | +$58,946.64 |
| Recall / Precision | 6.95% / 33.66% | 17.33% / 29.11% | +10.38 pp recall |
| Prime FPR (Sev-1 Guardrail: `<= 2.50%`) | 0.062% | 0.301% | Pass (8× below limit) |
| Prime LTV at Risk | $111,455.98 | $557,548.40 | Monitored via SOP |

* **Model Quality:** ROC-AUC **0.7908**, PR-AUC **0.1415** (10.1× lift over 1.3984% base rate), Brier score **0.0132**.
* **Chargebacks & Velocity Bursts:** 2,699 chargebacks (**$483,739.48** net loss; 608 horizon-clamped `<= 2026-03-31`). 1,350 injected Card-Testing / ATO clusters (7,986 tx) exhibit **19.25%** fraud vs. **0.81%** organic (**23.8× lift**), surfacing **613 flagged accounts** (`>= 4` tx in 24h).
* **Data Integrity:** **`7/7`** automated unit tests passing + **`8/8`** hard-stop BigQuery DQ checks returning `0` violations (`PASS`).

## Portfolio Visuals

![WBR Executive Overview](assets/dashboard_wbr_overview.png)

![Threshold Profit Curve and Prime Guardrail](assets/threshold_profit_curve.png)

## Repository Structure

```text
amz-payment-risk-analytics/
├── assets/
│   ├── dashboard_wbr_overview.png       # 2x2 WBR visual (add looker_wbr_dashboard.png / MP4 link)
│   └── threshold_profit_curve.png       # Profit curve + Prime vs. Non-Prime Sev-1 guardrail
├── data/
│   ├── generation_metadata.json         # Deterministic seed & dataset horizon summary
│   ├── threshold_simulation.csv         # Tracked threshold curve (0.05..0.95) for Looker Studio
│   └── threshold_summary.json           # Tracked ROC/PR/Brier & optimal cutoff metrics
├── docs/
│   ├── SOP_Risk_Operations.md           # Sev-1 / Sev-2 escalation, Prime guardrail, rollback SOP
│   └── WORKFLOW_MAPPING.md              # End-to-end workflow map, JD traceability matrix, RACI
├── notebooks/
│   └── amz_payment_risk_colab.ipynb     # Executive-ready Colab pipeline (run all)
├── python/
│   ├── 01_generate_payment_data.py      # Deterministic 250k tx generator w/ ATO velocity bursts
│   ├── 02_risk_model_evaluation.py      # Threshold optimizer, Prime FPR & LTV-at-risk, charts
│   └── 03_load_to_bigquery.py           # Typed DataFrame BigQuery loader (Sandbox-safe default)
├── sql/
│   ├── 01_ddl_schema.sql                # BigQuery DDL w/ clustering & threshold_simulation table
│   ├── 02_wbr_kpi_views.sql             # 3 WBR views (includes prime_legit_tx in daily KPIs)
│   ├── 03_dq_audit_checks.sql           # 8 hard-stop DQ checks (0 violations required)
│   └── 04_executive_deep_dives.sql      # MAX(transaction_date)-anchored Deep Dives 1 & 2
└── tests/
    └── test_payment_risk.py             # 7 automated data/model/asset integrity tests
```

## Quickstart (Local or Google Colab)

```bash
pip install -r requirements.txt
python3 python/01_generate_payment_data.py
python3 python/02_risk_model_evaluation.py
python3 -m unittest discover -s tests -v

# Load into BigQuery Sandbox (defaults to unpartitioned clustered tables to avoid 60-day purge):
python3 python/03_load_to_bigquery.py --project driiiportfolio --dataset payment_risk_dw

# Optional on billed GCP projects without 60-day Sandbox expiration:
python3 python/03_load_to_bigquery.py --project driiiportfolio --dataset payment_risk_dw --enable-partitioning
```

## Audit & Reproducibility Notes (`AUD-01..04`)

* **AUD-01 (Horizon Clamping):** `chargeback_date` values past `2026-03-31` are clamped and flagged via `is_horizon_clamped = TRUE` (608 rows).
* **AUD-02 (UTC Timestamps):** `transaction_ts` uses ISO-8601 UTC (`YYYY-MM-DD HH:MM:SS+00:00`) for strict BigQuery `TIMESTAMP` ingestion.
* **AUD-03 (Score Calibration):** `ml_risk_score` is derived from latent risk covariates plus independent Gaussian noise (no post-event leakage).
* **AUD-04 (BigQuery Sandbox):** `03_load_to_bigquery.py` defaults to `partition: None` (clustering preserved) so historical dates are not silently purged by Sandbox's 60-day `DAY`-partition expiration; hard-stop assertions enforce `job.output_rows == len(df)`.
