# Day 8 — Chunking Strategy Comparison

Evaluated on 3 multi-page PDF manuals (`carevoice_opd_policy.pdf`, `opspilot_equipment_sop.pdf`, `hospital_billing_tpa_guide.pdf`) using `all-MiniLM-L6-v2` + `pgvector` cosine similarity.

## Summary Table

| Strategy  | Total Chunks | Avg Chunk Size (chars) | Avg Chunk Size (words) | Hit-Rate@1 |     Hit-Rate@3 |
| :-------- | -----------: | ---------------------: | ---------------------: | ---------: | -------------: |
| `fixed`   |           15 |                  396.8 |                   63.5 | 7/10 (70%) | **9/10 (90%)** |
| `heading` |           15 |                  336.0 |                   53.1 | 8/10 (80%) | **9/10 (90%)** |

## Per-Query Breakdown (Hit@3)

| ID   | Query                                                                    | Expected Source                  | Fixed | Heading |
| :--- | :----------------------------------------------------------------------- | :------------------------------- | :---: | :-----: |
| Q01  | What fee do I pay if I cancel my appointment 2 hours before the slot?    | `carevoice_opd_policy.pdf`       | PASS  |  PASS   |
| Q02  | What happens if my video consultation call disconnects halfway?          | `carevoice_opd_policy.pdf`       | PASS  |  PASS   |
| Q03  | How many days is a free specialist follow-up consultation valid?         | `carevoice_opd_policy.pdf`       | FAIL  |  FAIL   |
| Q04  | How fast must a biomedical engineer arrive when an ICU ventilator fails? | `opspilot_equipment_sop.pdf`     | PASS  |  PASS   |
| Q05  | What is the target resolution time for a Tier 2 MRI or autoclave outage? | `opspilot_equipment_sop.pdf`     | PASS  |  PASS   |
| Q06  | What safety steps are required during an MRI helium quench?              | `opspilot_equipment_sop.pdf`     | PASS  |  PASS   |
| Q07  | How often do blood-bank refrigerators need sensor recalibration?         | `opspilot_equipment_sop.pdf`     | PASS  |  PASS   |
| Q08  | How far in advance must I submit documents for planned cashless surgery? | `hospital_billing_tpa_guide.pdf` | PASS  |  PASS   |
| Q09  | What is the daily room tariff for a Private Deluxe room?                 | `hospital_billing_tpa_guide.pdf` | PASS  |  PASS   |
| Q10  | Which surgical package amount qualifies for zero-cost EMI?               | `hospital_billing_tpa_guide.pdf` | PASS  |  PASS   |

## Key Takeaways

- **Metadata readiness:** Every stored chunk preserves `source`, `page`, and `section`, enabling verifiable page-level citations in Day 9 RAG.
- **Tables & boundaries:** Heading-based chunking keeps section headings paired with their Markdown tables, whereas fixed-size windows can split tables or mix adjacent sections.
