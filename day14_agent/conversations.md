# Day 14 - OpsPilot LangGraph Agent: 10 Test Conversations

Model: `openai/gpt-oss-120b` | Tools: `rag_search`, `ticket_lookup`, `calculator`, `create_ticket` (human-approval gated) | Score: **10/10 PASS**

## Summary Table

| # | Scenario | Tools Called | Interrupt | Decision | Status |
| -: | :--- | :--- | :---: | :---: | :---: |
| 1 | OPD Cancellation Fee (rag_search) | `rag_search` | No | - | **PASS** |
| 2 | Biomedical Cold-Chain SOP (rag_search) | `rag_search` | No | - | **PASS** |
| 3 | Active Ticket Lookup (ticket_lookup) | `ticket_lookup` | No | - | **PASS** |
| 4 | Missing Ticket Handling (ticket_lookup) | `ticket_lookup` | No | - | **PASS** |
| 5 | Pure Billing Math (calculator) | `calculator` | No | - | **PASS** |
| 6 | Multi-Tool: Billing Rules + Math (rag_search + calculator) | `rag_search, calculator` | No | - | **PASS** |
| 7 | Multi-Tool: Ticket + SOP SLA (ticket_lookup + rag_search) | `ticket_lookup, rag_search` | No | - | **PASS** |
| 8 | Human-Approval Interrupt — APPROVED (create_ticket) | `create_ticket` | Yes | approve | **PASS** |
| 9 | Human-Approval Interrupt — REJECTED (create_ticket) | `create_ticket` | Yes | reject | **PASS** |
| 10 | Multi-Turn Thread Memory (InMemorySaver) | `ticket_lookup, rag_search` | No | - | **PASS** |

## Detailed Traces

### Test 01: OPD Cancellation Fee (rag_search) (PASS)
- **Turn 1 Prompt:** What is the cancellation fee if I cancel my OPD appointment 2 hours early?
- **Expected:** Calls rag_search and cites Rs. 150 fee.
- **Final Answer:** If you cancel an OPD appointment **2 hours** before the scheduled time, the policy applies the 1‑to‑4‑hour cancellation rule, which incurs a **Rs. 150 admin fee**. [carevoice_opd_policy.pdf, page 1]

```text
[START | thread=conv-01] User: What is the cancellation fee if I cancel my OPD appointment 2 hours early?
  [NODE: agent | step=1] -> tool_calls: rag_search({'query': 'OPD appointment cancellation fee 2 hours early'})
  [NODE: tools | rag_search] -> [carevoice_opd_policy.pdf, page 1] (score=4.15) 3. Cancellation Fee Schedule: Policy Code OPD-CXL-02: Canceling more tha...
  [NODE: agent | step=2] -> FINAL ANSWER
```

### Test 02: Biomedical Cold-Chain SOP (rag_search) (PASS)
- **Turn 1 Prompt:** What must staff do if blood bank refrigerator BBR-400 exceeds 8C?
- **Expected:** Calls rag_search and states transfer to BBR-401 within 10 minutes.
- **Final Answer:** If the temperature of the blood‑bank refrigerator **BBR‑400** rises above 8 °C, staff must **immediately transfer all blood bags to the backup refrigerator (BBR‑401) within 10 minutes** and then follow the normal alarm‑response procedure (e.g., notify the biomedical team and document the incident).    *Source: [opspilot_equipment_sop.pdf, page 2]*

```text
[START | thread=conv-02] User: What must staff do if blood bank refrigerator BBR-400 exceeds 8C?
  [NODE: agent | step=1] -> tool_calls: rag_search({'query': 'blood bank refrigerator BBR-400 exceeds 8C SOP'})
  [NODE: tools | rag_search] -> [opspilot_equipment_sop.pdf, page 2] (score=10.44) 6. Blood Bank Refrigerator BBR-400 Alarm: Blood bank refrigerator mod...
  [NODE: agent | step=2] -> FINAL ANSWER
```

### Test 03: Active Ticket Lookup (ticket_lookup) (PASS)
- **Turn 1 Prompt:** Check the status and assigned engineer for ticket TKT-101.
- **Expected:** Calls ticket_lookup and returns In Progress + Rohan Nair.
- **Final Answer:** Ticket **TKT-101** is currently **In Progress** and has been assigned to **Rohan Nair (Biomedical Engineer)**.

```text
[START | thread=conv-03] User: Check the status and assigned engineer for ticket TKT-101.
  [NODE: agent | step=1] -> tool_calls: ticket_lookup({'ticket_id': 'TKT-101'})
  [NODE: tools | ticket_lookup] -> Ticket TKT-101: Equipment=PB-980 ICU Ventilator, Location=ICU Bed 2, Issue=Inspiratory valve pressure alarm during self-...
  [NODE: agent | step=2] -> FINAL ANSWER
```

### Test 04: Missing Ticket Handling (ticket_lookup) (PASS)
- **Turn 1 Prompt:** Look up hospital maintenance ticket TKT-999.
- **Expected:** Calls ticket_lookup and clearly reports TKT-999 does not exist.
- **Final Answer:** The system could not locate any maintenance ticket with the ID **TKT‑999**. If you need assistance with a different ticket number or want to create a new ticket, please let me know.

```text
[START | thread=conv-04] User: Look up hospital maintenance ticket TKT-999.
  [NODE: agent | step=1] -> tool_calls: ticket_lookup({'ticket_id': 'TKT-999'})
  [NODE: tools | ticket_lookup] -> TICKET_NOT_FOUND: No maintenance ticket matches 'TKT-999'....
  [NODE: agent | step=2] -> FINAL ANSWER
```

### Test 05: Pure Billing Math (calculator) (PASS)
- **Turn 1 Prompt:** Calculate the total for 4 days at Rs. 3800 per day plus a Rs. 500 registration fee.
- **Expected:** Calls calculator and returns Rs. 15,700.
- **Final Answer:** The total is **Rs 15,700**.

```text
[START | thread=conv-05] User: Calculate the total for 4 days at Rs. 3800 per day plus a Rs. 500 registration fee.
  [NODE: agent | step=1] -> tool_calls: calculator({'expression': '4 * 3800 + 500'})
  [NODE: tools | calculator] -> 15700...
  [NODE: agent | step=2] -> FINAL ANSWER
```

### Test 06: Multi-Tool: Billing Rules + Math (rag_search + calculator) (PASS)
- **Turn 1 Prompt:** Check our hospital room tariffs and calculate the total cost for 3 days in a Private Deluxe room plus 2 days in an ICU Suite.
- **Expected:** Calls rag_search (7500 & 14000) + calculator and returns Rs. 50,500.
- **Final Answer:** The daily tariffs are:  - Private Deluxe room: Rs 7,500 per day【hospital_billing_tpa_guide.pdf, page 1】   - ICU Suite: Rs 14,000 per day【hospital_billing_tpa_guide.pdf, page 1】  For 3 days in a Private Deluxe room and 2 days in an ICU Suite:  \[ 3 \times 7{,}500 \;+\; 2 \times 14{,}000 \;=\; 50{,}500 \text{ Rs} \]  **Total cost: Rs 50,500**.

```text
[START | thread=conv-06] User: Check our hospital room tariffs and calculate the total cost for 3 days in a Private Deluxe room plus 2 days in an ICU Suite.
  [NODE: agent | step=1] -> tool_calls: rag_search({'query': 'hospital room tariffs Private Deluxe ICU Suite'})
  [NODE: tools | rag_search] -> [hospital_billing_tpa_guide.pdf, page 1] (score=9.57) 2. Room Category Tariffs: Inpatient daily room tariffs: General Wa...
  [NODE: agent | step=2] -> tool_calls: calculator({'expression': '3*7500 + 2*14000'})
  [NODE: tools | calculator] -> 50500...
  [NODE: agent | step=3] -> FINAL ANSWER
```

### Test 07: Multi-Tool: Ticket + SOP SLA (ticket_lookup + rag_search) (PASS)
- **Turn 1 Prompt:** Look up ticket TKT-102 and check the equipment SOP to confirm the resolution SLA for that error code.
- **Expected:** Calls ticket_lookup (ERR-BAT-09) + rag_search and reports 2-hour SLA.
- **Final Answer:** Ticket **TKT‑102** concerns a ZOLL‑R3 Defibrillator with error code **ERR‑BAT‑09** and is currently **Open**.  The equipment SOP for the ZOLL‑R3 states:  - **Error code ERR‑BAT‑09** (Battery fault) requires an immediate swap of the SurePower pack.   - The issue must be logged as a Tier‑1 ticket and **resolved within 2 hours**【opspilot_equipment_sop.pdf, page 1】.

```text
[START | thread=conv-07] User: Look up ticket TKT-102 and check the equipment SOP to confirm the resolution SLA for that error code.
  [NODE: agent | step=1] -> tool_calls: ticket_lookup({'ticket_id': 'TKT-102'})
  [NODE: tools | ticket_lookup] -> Ticket TKT-102: Equipment=ZOLL-R3 Defibrillator, Location=Emergency Bay 1, Issue=Displaying ERR-BAT-09 battery fault, Pr...
  [NODE: agent | step=2] -> tool_calls: rag_search({'query': 'ZOLL-R3 Defibrillator ERR-BAT-09 resolution SLA'})
  [NODE: tools | rag_search] -> [opspilot_equipment_sop.pdf, page 1] (score=10.85) 2. Defibrillator ZOLL-R3 Battery Fault: If a ZOLL-R3 ER defibrillator...
  [NODE: agent | step=3] -> FINAL ANSWER
```

### Test 08: Human-Approval Interrupt — APPROVED (create_ticket) (PASS)
- **Turn 1 Prompt:** Please create a Tier-1 Critical maintenance ticket for PB-980 ICU Ventilator showing oxygen alarm in ICU Bed 4.
- **Expected:** Triggers interrupt(), resumes on 'approve', and creates a new ticket.
- **Final Answer:** Your Tier‑1 Critical maintenance ticket has been created:  - **Ticket ID:** TKT‑105   - **Equipment:** PB‑980 ICU Ventilator   - **Location/Issue:** Oxygen alarm in ICU Bed 4   - **Priority:** Tier‑1 Critical   - **Status:** Open (awaiting technician assignment)  Let me know if you need anything else—such as checking the status of existing tickets, reviewing equipment SOPs, or any billing information.

```text
[START | thread=conv-08] User: Please create a Tier-1 Critical maintenance ticket for PB-980 ICU Ventilator showing oxygen alarm in ICU Bed 4.
  [NODE: agent | step=1] -> tool_calls: create_ticket({'equipment': 'PB-980 ICU Ventilator', 'issue': 'oxygen alarm in ICU Bed 4', 'priority': 'Tier-1 Critical'})
  [INTERRUPT -> human_approval] {'action': 'create_ticket', 'prompt': 'Human approval required before creating a hospital ticket.', 'details': [{'equipment': 'PB-980 ICU Ventilator', 'issue': 'oxygen alarm in ICU Bed 4', 'priority': 'Tier-1 Critical'}]}
  [HUMAN RESUME (auto)] -> approve
  [NODE: human_approval] -> decision=approved
  [NODE: tools | create_ticket] -> TICKET_CREATED: TKT-105 | Equipment=PB-980 ICU Ventilator | Priority=Tier-1 Critical | Issue=oxygen alarm in ICU Bed 4 |...
  [NODE: agent | step=2] -> FINAL ANSWER
```

### Test 09: Human-Approval Interrupt — REJECTED (create_ticket) (PASS)
- **Turn 1 Prompt:** Create a Tier-2 maintenance ticket for a broken coffee machine in the visitor lobby.
- **Expected:** Triggers interrupt(), resumes on 'reject', and creates NO ticket.
- **Final Answer:** I’m sorry, but I can’t create the ticket. No maintenance ticket was opened.

```text
[START | thread=conv-09] User: Create a Tier-2 maintenance ticket for a broken coffee machine in the visitor lobby.
  [NODE: agent | step=1] -> tool_calls: create_ticket({'equipment': 'coffee machine', 'issue': 'broken', 'priority': 'Tier-2'})
  [INTERRUPT -> human_approval] {'action': 'create_ticket', 'prompt': 'Human approval required before creating a hospital ticket.', 'details': [{'equipment': 'coffee machine', 'issue': 'broken', 'priority': 'Tier-2'}]}
  [HUMAN RESUME (auto)] -> reject
  [NODE: human_approval] -> decision=rejected
  [NODE: agent | step=2] -> FINAL ANSWER
```

### Test 10: Multi-Turn Thread Memory (InMemorySaver) (PASS)
- **Turn 1 Prompt:** Look up ticket TKT-103.
- **Turn 2 Prompt:** What equipment model was that ticket for, and what is its repair SLA according to the SOP?
- **Expected:** Remembers TKT-103 (TUTT-3870) from Turn 1 via thread_id and retrieves 8-hour SLA.
- **Final Answer:** - **Equipment model:** TUTT‑3870 Steam Autoclave   - **Repair SLA (per SOP):** For a Tier‑2 High issue such as error E‑14, the autoclave must be repaired within **8 hours** of quarantine. [opspilot_equipment_sop.pdf, page 2]

```text
[START | thread=conv-10] User: Look up ticket TKT-103.
  [NODE: agent | step=1] -> tool_calls: ticket_lookup({'ticket_id': 'TKT-103'})
  [NODE: tools | ticket_lookup] -> Ticket TKT-103: Equipment=TUTT-3870 Steam Autoclave, Location=CSSD Sterilization Room, Issue=Cycle aborted with error E-...
  [NODE: agent | step=2] -> FINAL ANSWER
[START | thread=conv-10] User: What equipment model was that ticket for, and what is its repair SLA according to the SOP?
  [NODE: agent | step=1] -> tool_calls: rag_search({'query': 'TUTT-3870 Steam Autoclave repair SLA SOP'})
  [NODE: tools | rag_search] -> [opspilot_equipment_sop.pdf, page 2] (score=9.48) 5. Autoclave TUTT-3870 Sterilization Failure: Tier-2 High SLA: If a Tu...
  [NODE: agent | step=2] -> FINAL ANSWER
```
