# Project Disclaimer & Methodology Notice

## 1. Purpose & Nature of the Project

This repository is an **independent analytics portfolio project** created to demonstrate end-to-end technical and business-analysis skills across **Google BigQuery, SQL, Python, cost-sensitive ML threshold evaluation, automated data quality testing, and Looker Studio**—framed around typical e-commerce **Payment Risk Support** and **Business Analyst** workflows.

## 2. Synthetic Data & Methodology

**100% of the data in this project is synthetically generated.** No real customer records, payment instruments, disputes, or historical company transactions were collected or used.

* **Deterministic generation:** Produced by `python/01_generate_payment_data.py` with fixed random seed `42` (`50,000` customers, `250,000` transactions across `2025-10-01` – `2026-03-31`, `2,699` chargebacks, and `$29,704,226.93` simulated GMV).
* **Conceptual modeling:** Synthetic distributions, velocity-burst clusters, and scoring mechanics are modeled after publicly documented industry concepts in card-not-present payment risk, including:
  * Chargeback loss exposure measured in basis points (`bps`) of GMV
  * Economic trade-offs between fraud loss capture and false-positive customer friction
  * Short-window velocity burst patterns associated with card-testing and account-takeover attempts
  * Account-tenure and membership-tier risk gradients
  * Cost-sensitive threshold optimization subject to false-positive rate guardrails
* **Transparency on assumptions:** Business economics inputs (e.g., 25% gross margin assumption, \$15 fixed dispute fee, and 2.50% Prime false-positive guardrail) are illustrative modeling assumptions documented directly in `python/02_risk_model_evaluation.py` and `Executive_Summary.md`, **not** real company benchmarks.

## 3. No Access to Internal Data & No Affiliation

* The author has **no access** to any proprietary, confidential, or internal Amazon data, payment risk systems, production models, dispute policies, or operational metrics.
* This project is **not affiliated with, sponsored by, endorsed by, or connected to Amazon.com, Inc.** or any of its subsidiaries.
* References to terms such as *Amazon*, *Prime*, or *Business Analyst II* are used solely as contextual framing for an illustrative case study. All trademarks remain the property of their respective owners.

## 4. Intended Use & Limitations

This repository is provided strictly for **educational, demonstration, and portfolio review purposes**. Nothing in this codebase, notebook, SQL layer, or dashboard constitutes financial, legal, compliance, or production fraud-control advice. Real-world payment risk systems require live telemetry, calibrated production models, regulatory review, and domain-specific governance beyond the scope of a synthetic case study.
