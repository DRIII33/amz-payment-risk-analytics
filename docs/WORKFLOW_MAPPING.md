# Amazon Business Analyst II (AMZ9666.8) — Workflow Framework & Mappings

Maps the end-to-end **Payment Risk Support (VAR)** operating workflow, repository deliverables, and cross-functional stakeholder responsibilities to the public Amazon **Business Analyst II – AMZ9666.8 (Job ID: 10618127, Seattle, WA)** competencies.

## End-to-End Payment Risk Workflow Map

```mermaid
flowchart LR
  A["Upstream Signals\n(Orders, Auth, Device, Disputes)"] --> B["BigQuery Ingestion\ndriiiportfolio.payment_risk_dw"]
  B --> C{"DQ Gate (Hard-Stop)\n03_dq_audit_checks.sql\n8 checks = 0 violations"}
  C -- FAIL --> X["Sev-1 Alert & Halt\nRollback / Ticket DE"]
  C -- PASS --> D["Analytical Serving Layer\nWBR/MBR Views + Deep Dives"]
  D --> E["ML Scoring & Threshold Opt.\n02_risk_model_evaluation.py\nROC/PR + Prime LTV"]
  E --> F{"Governance Gate\nPrime FPR <= 2.5%?"}
  F -- "BREACH" --> G["Auto Rollback -> 0.500\nCOE Post-Mortem"]
  F -- "PASS" --> H["Canary Deploy -> 0.300\nStep-Up Burst Rules"]
  H --> I["Closed-Loop Feedback\nChargebacks & Drift Monitor"]
  I --> E
```

### Compact ASCII Flow Reference

```text
[Upstream Events] -> [BigQuery DW] -> [DQ Gate: 8 Checks] -> [WBR/MBR Views & Deep Dives]
                                              |                          |
                                        (fail -> Halt)                   v
[Closed-Loop Drift & Chargebacks] <- [Sev-1/2 Escalation] <- [ML Threshold Optimizer (0.300)]
```

## JD-to-Deliverable Traceability Matrix

| AMZ9666.8 BA II Competency Pillar | Exact Repository Artifact | Concrete Metric / Output |
| --- | --- | --- |
| **SQL & Warehouse Modeling** | `sql/01_ddl_schema.sql`, `python/03_load_to_bigquery.py` | Star schema (`dim_customers`, `fact_transactions`, `fact_chargebacks`, `threshold_simulation`), daily partitioning & clustering, explicit schema enforcement. |
| **Automate Daily/Weekly/Monthly Reports (WBR/MBR)** | `sql/02_wbr_kpi_views.sql`, `assets/dashboard_wbr_overview.png` | `vw_daily_wbr_kpis`, `vw_tenure_prime_risk`, `vw_category_risk_summary` feeding Looker Studio / Tableau. |
| **Ensure Data Accuracy & Completeness** | `sql/03_dq_audit_checks.sql`, `tests/test_payment_risk.py` | 8 hard-stop DQ checks (`0` violations verified locally) + 7 automated unit/integration tests (`OK`). |
| **Ad-Hoc Deep Dives & Data Mining** | `sql/04_executive_deep_dives.sql` | Reproducible `MAX(transaction_date)`-anchored Chargeback Leakage (Deep Dive 1) and 24h Rolling Velocity Bursts (`613` accounts flagged, Deep Dive 2). |
| **Statistical & ML Risk Management** | `python/01_generate_payment_data.py`, `python/02_risk_model_evaluation.py` | ROC-AUC `0.7908`, PR-AUC `0.1415`, Brier `0.0132`; Prime vs. Non-Prime FPR & LTV-at-risk simulation (`0.05..0.95`). |
| **Leadership Narrative & Actionable Guidance** | `Executive_Summary.md`, `docs/SOP_Risk_Operations.md` | Recommends `0.500 -> 0.300` (**+\$40,036.20** net impact, Prime FPR `0.301%`), backed by Sev-1/Sev-2 governance & instant rollback protocol. |

## Cross-Functional RACI Matrix

| Workflow Stage | Payment Risk Support / VAR (BA II) | Risk Science / ML | Data Engineering | Finance / Chargeback Recovery | Customer Experience / Prime |
| --- | :---: | :---: | :---: | :---: | :---: |
| Upstream Event Schema & Ingestion | C | C | **R/A** | I | I |
| Hard-Stop DQ Gate & WBR Serving Views | **R/A** | I | C | I | I |
| Velocity Burst Deep Dives & Alert Triage | **R/A** | C | I | C | I |
| ML Model Retraining & Calibration | C | **R/A** | C | I | I |
| Threshold Shift (`0.500 -> 0.300`) Sign-Off | **R** | C | I | **A** (margin tradeoff) | **C** (FPR guardrail) |
| Sev-1 Prime FPR Breach Rollback | **R** | C | I | I | **A** (CX protection) |
| Dispute Recovery Tracking & Chargeback Fees | C | I | I | **R/A** | I |

*Legend: **R** = Responsible, **A** = Accountable, **C** = Consulted, **I** = Informed.*
