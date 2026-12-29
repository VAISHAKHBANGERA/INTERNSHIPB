# Day 17 - TrustGuard Payment Risk & Anomaly Report

- **Dataset:** 200 synthetic hospital vendor payments (12 seeded fraud cases)
- **precision@10 (Rules only):** `1.00`
- **precision@10 (IsolationForest only):** `0.90`
- **precision@10 (Combined 0.55 Rules + 0.45 ML):** **`1.00`**

## Top 10 Flagged Payments

| Rank | Payment ID | Vendor                     | Amount (INR) | Rule |   ML |  Combined |           Ground Truth          | One-Line Reason                                                                                                                                        |
| ---: | :--------- | :------------------------- | -----------: | ---: | ---: | --------: | :-----------------------------: | :----------------------------------------------------------------------------------------------------------------------------------------------------- |
|    1 | `PAY-0194` | Precision Imaging Pune     |   380,000.00 | 0.95 | 1.00 | **0.973** |    Fraud (`bank_change_bec`)    | Bank account changed 0d ago; Exact round amount (Rs. 380,000); 8.8x vendor median; IsolationForest outlier=1.00 (off-hours (01:00))                    |
|    2 | `PAY-0196` | Coastal Lab Consumables    |   200,000.00 | 0.95 | 0.95 | **0.951** |   Fraud (`round_amount_spike`)  | Bank account changed 4d ago; Exact round amount (Rs. 200,000); 12.6x vendor median; IsolationForest outlier=0.95 (off-hours (02:00), weekend transfer) |
|    3 | `PAY-0193` | Southern BioMed Chennai    |   300,000.00 | 0.95 | 0.93 | **0.941** |    Fraud (`bank_change_bec`)    | Bank account changed 2d ago; Exact round amount (Rs. 300,000); 6.0x vendor median; IsolationForest outlier=0.93 (off-hours (23:00), weekend transfer)  |
|    4 | `PAY-0195` | Nitte ColdChain Systems    |   150,000.00 | 0.95 | 0.93 | **0.941** |   Fraud (`round_amount_spike`)  | Bank account changed 3d ago; Exact round amount (Rs. 150,000); 10.3x vendor median; IsolationForest outlier=0.93 (off-hours (23:00), weekend transfer) |
|    5 | `PAY-0192` | MedTech Supplies Bengaluru |   250,000.00 | 0.95 | 0.90 | **0.929** |    Fraud (`bank_change_bec`)    | Bank account changed 1d ago; Exact round amount (Rs. 250,000); 6.3x vendor median; IsolationForest outlier=0.90 (off-hours (22:00))                    |
|    6 | `PAY-0189` | Apex Diagnostics Mumbai    |    34,287.40 | 0.65 | 0.98 | **0.797** |   Fraud (`duplicate_payment`)   | Duplicate invoice_ref 'INV-2026-1006'; IsolationForest outlier=0.98                                                                                    |
|    7 | `PAY-0197` | Cauvery Surgical Devices   |    49,900.00 | 0.75 | 0.85 | **0.793** | Fraud (`threshold_structuring`) | Bank account changed 2d ago; Just below Rs. 50,000 approval threshold (Rs. 49,900); IsolationForest outlier=0.85 (off-hours (21:00))                   |
|    8 | `PAY-0191` | Southern BioMed Chennai    |    34,233.02 | 0.65 | 0.95 | **0.786** |   Fraud (`duplicate_payment`)   | Duplicate invoice_ref 'INV-2026-1041'; IsolationForest outlier=0.95                                                                                    |
|    9 | `PAY-0190` | Karavali Infusion Care     |    28,665.76 | 0.55 | 0.65 | **0.594** |   Fraud (`duplicate_payment`)   | Duplicate vendor+amount (Rs. 28,666) within 5.0h                                                                                                       |
|   10 | `PAY-0199` | Deccan Pharma Logistics    |   264,820.00 | 0.25 | 0.93 | **0.555** |   Fraud (`stealth_ml_outlier`)  | 10.3x vendor median; IsolationForest outlier=0.93 (off-hours (02:00), weekend transfer)                                                                |
