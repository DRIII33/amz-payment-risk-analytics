# Standard Operating Procedure — Payment Risk Operations (VAR)

**Document Owner:** Payment Risk Support / Verification & Risk Analytics (VAR)  
**Scope:** Automated ML scoring thresholds, Prime false-positive guardrails, data quality gates, and incident rollback governance for `driiiportfolio.payment_risk_dw`.

## 1. Severity Tiers & Escalation Triggers

| Severity | Trigger Condition | SLA to Acknowledge | Immediate Action |
| --- | --- | --- | --- |
| **Sev-1 (Customer & Revenue Critical)** | Prime False Positive Rate (`fp_rate_prime_pct`) **> 2.50%** for 2 consecutive hours, OR any Critical DQ check returns `violation_count > 0` during WBR run, OR approval rate drops > 3.0 pp vs. 7-day rolling baseline. | **15 minutes** | Page on-call VAR Ops & Risk Science. Execute automatic rollback to last known-good threshold (`0.500`). Halt automated WBR publication. |
| **Sev-2 (Risk Exposure / Drift)** | Non-Prime FPR **> 5.00%**, OR `>= 25%` WoW spike in `tx_count_24h >= 4` velocity burst alerts, OR ROC-AUC drops below `0.72` / Brier rises above `0.020`. | **2 hours** | Open investigation ticket, run `sql/04_executive_deep_dives.sql`, evaluate targeted category/payment-method step-up rules without broad threshold tightening. |
| **Sev-3 (Monitoring / Backlog)** | Single-day chargeback recovery rate dips below `15%`, OR minor dashboard latency (`> 30 min` behind SLA). | **Next business day** | Review in weekly WBR/MBR queue; coordinate with Finance / Chargeback Recovery team. |

## 2. Hard-Stop Data Quality Gate (`sql/03_dq_audit_checks.sql`)

Before publishing `vw_daily_wbr_kpis`, `vw_tenure_prime_risk`, or `vw_category_risk_summary` to Looker Studio / Tableau:

1. Execute all **8 Critical DQ Checks**: `DUP_TX_PK`, `ORPHAN_TX_CUSTOMER_FK`, `ORPHAN_CB_TX_FK`, `NEGATIVE_OR_ZERO_AMOUNT`, `ML_RISK_SCORE_OUT_OF_RANGE`, `NULL_CRITICAL_FIELDS`, `FUTURE_CHARGEBACK_DATES`, and `CHARGEBACK_BEFORE_TX_DATE`.
2. **Pass Criteria:** Every row returns `violation_count = 0` (`status = 'PASS'`).
3. **Failure Handling:** Any row with `FAIL_HARD_STOP` blocks downstream BI refresh and triggers a Sev-1 data-engineering ticket with sample violating keys.

## 3. Threshold Change & Rollback Protocol

- **Baseline Safe Harbor:** `0.500` (verified Prime FPR `0.062%`, Net Impact **\$44,957.43**).
- **Recommended Target Policy:** `0.300` (verified Prime FPR `0.301%`, Net Impact **\$84,993.63**, Prime LTV at Risk **\$557,548.40**).
- **Rollout Gate:** All threshold shifts require: (a) offline evaluation via `python/02_risk_model_evaluation.py` confirming `prime_sev1_breach = False`, (b) Finance sign-off on margin-loss tradeoff, and (c) 14-day canary monitoring.
- **Instant Rollback:** If Prime FPR breaches `2.50%` during canary or production, revert to `0.500` immediately, preserve snapshot tables for post-mortem root-cause analysis (COE — Correction of Errors), and require a dual review before re-enabling.
