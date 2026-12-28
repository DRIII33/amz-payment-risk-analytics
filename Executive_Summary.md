# Executive Summary — Payment Risk Threshold & Velocity Defense

**Role Target:** Business Analyst II – AMZ9666.8, Payment Risk Support (VAR) | Seattle, WA  
**Warehouse:** `driiiportfolio.payment_risk_dw` | **Dataset Horizon:** `2025-10-01` to `2026-03-31` (Seed `42`)


---

**Business Analyst II:** **Daniel Rodriguez III**

**Date:** December 28, 2026

---


## Headline Recommendation

Lower the automated payment-block score threshold from **`0.500`** to **`0.300`**, paired with targeted 24-hour velocity-burst review rules on `gift_card` and `electronics` orders. Across 250,000 simulated transactions (**\$29.70M** GMV), this shift captures an additional **+\$40,036.20 (+89.1%)** in net economic value over the current baseline while keeping the Prime false-positive rate at **0.301%** — more than **8× below** the **2.50%** Sev-1 guardrail.

## Core Analytical Evidence

### 1. Threshold Economics (Assumptions: 25% Gross Margin, \$15 Dispute Fee)

- **No-Model Baseline:** Unmitigated fraud losses + processor fees total **\$754,422.61** (3,496 fraud events, 1.398% overall rate).
- **Current Threshold (`0.500`):** Blocks 0.289% of volume, saves **\$76,074.03** in fraud loss, sacrifices **\$31,116.60** in margin on falsely declined legitimate orders, and yields **\$44,957.43** net value (Prime FPR `0.062%`, Prime LTV at risk **\$111,455.98**).
- **Optimal Threshold (`0.300`):** Blocks 0.833% of volume, saves **\$175,056.87** in fraud loss, sacrifices **\$90,063.24** in margin, and yields **\$84,993.63** net value (recall lifts from **6.95% → 17.33%**, Prime FPR `0.301%`, Prime LTV at risk **\$557,548.40**).
- **Decision Threshold Warning:** Lowering aggressively below `0.15` would erode net value via false-positive margin loss and escalate Prime customer friction before reaching optimal profit.

### 2. Customer Segment Risk Concentration (`vw_tenure_prime_risk`)

| Account Tier | Prime | Transactions | Fraud Rate | Avg. Customer LTV |
| --- | :---: | ---: | ---: | ---: |
| `NEW_ACCOUNT` (<30d) | No | 297 | **5.724%** | \$183.49 |
| `DEVELOPING` (30–179d) | No | 10,658 | **4.053%** | \$267.31 |
| `ESTABLISHED` (180d+) | No | 94,840 | 1.997% | \$546.32 |
| `NEW_ACCOUNT` (<30d) | Yes | 415 | 1.687% | \$548.06 |
| `DEVELOPING` (30–179d) | Yes | 14,438 | 1.558% | \$763.52 |
| `ESTABLISHED` (180d+) | Yes | 129,352 | **0.712%** | \$1,552.77 |

Non-Prime accounts under 180 days drive sharply elevated fraud incidence (4.05%–5.72%), whereas Established Prime members carry **8× lower** fraud risk and **8.5× higher** average LTV (\$1,552.77 vs. \$183.49).

### 3. Chargeback Leakage & 24h Velocity Alerts (Last 30 Days)

- **Chargeback Leakage (Deep Dive 1, anchored to `2026-03-31`):** `UNAUTHORIZED_TX` leads net loss (**\$65,771.20** across 351 disputes), followed by `FRIENDLY_FRAUD` (**\$29,991.62**), `CARD_TESTING_ATO` (**\$26,542.35**), and `ITEM_NOT_RECEIVED` (**\$19,669.78**).
- **24-Hour Velocity Bursts (Deep Dive 2):** `RANGE BETWEEN 86400 PRECEDING AND CURRENT ROW` surfaces **613 flagged accounts** with `>= 4` transactions in 24 hours (peaking at **9 tx / 24h**). Burst transactions overall show **19.25%** fraud vs. **0.81%** organic (**23.8× lift**).

## Recommended Next Actions

1. **Stage `0.300` as a Shadow/Canary Policy:** Monitor 14 days of Prime FPR (`<= 2.50%`), dispute lag, and step-up authentication conversion before full rollout.
2. **Deploy Tiered Step-Up Rules:** Route `>= 4 tx/24h` bursts on `gift_card` and `electronics` to OTP/3DS verification rather than hard declines for Established Prime accounts.
3. **Automate Hard-Stop DQ Gate:** Run `sql/03_dq_audit_checks.sql` prior to every WBR publication; halt dashboards if any check returns `violation_count > 0`.
