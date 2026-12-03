import os
import sys
import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from sentence_transformers import SentenceTransformer

load_dotenv()

BASELINE_MODEL = "all-MiniLM-L6-v2"
MULTILINGUAL_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"

# 24 chunks (>20 so top-20 -> top-5 reranking exercises real candidate filtering)
# Includes exact equipment model numbers & policy codes to test BM25 vs dense search
CHUNKS: list[dict[str, object]] = [
    # --- CareVoice OPD Policy ---
    {"source": "carevoice_opd_policy.pdf", "page": 1, "section": "1. OPD Operating Hours",
     "content": "CareVoice outpatient clinics operate Monday to Saturday from 8:00 AM to 8:00 PM. Sunday OPD runs 9:00 AM to 1:00 PM for general medicine and pediatrics only."},
    {"source": "carevoice_opd_policy.pdf", "page": 1, "section": "2. Walk-In Consultation Rules",
     "content": "Walk-in patients without bookings are seen only for general medicine based on doctor availability. All cardiology, neurology, and orthopedic specialist visits require advance booking."},
    {"source": "carevoice_opd_policy.pdf", "page": 1, "section": "3. Cancellation Fee Schedule",
     "content": "Policy Code OPD-CXL-02: Canceling more than 4 hours ahead gets a 100% refund. Canceling 1 to 4 hours before the slot incurs a Rs. 150 admin fee. Under 1 hour or no-show receives no refund."},
    {"source": "carevoice_opd_policy.pdf", "page": 2, "section": "4. Video Teleconsultation Disconnects",
     "content": "Online teleconsultations send a secure link 30 minutes before the slot. If a patient disconnects for more than 10 minutes, the doctor closes the session and offers one free same-day rebooking."},
    {"source": "carevoice_opd_policy.pdf", "page": 2, "section": "5. Specialist Follow-Up Validity",
     "content": "Every paid specialist consultation includes one complimentary follow-up visit with the same doctor within 7 calendar days of the original visit."},
    {"source": "carevoice_opd_policy.pdf", "page": 2, "section": "6. Duplicate Medical Records (MRD)",
     "content": "Duplicate discharge summaries or past medical records can be requested at the MRD counter with government photo ID and are issued within 48 hours."},
    {"source": "carevoice_opd_policy.pdf", "page": 3, "section": "7. Lab Fasting Preparation",
     "content": "Patients scheduled for a lipid profile or fasting blood glucose test must fast for 10 to 12 hours prior to sample collection. Plain drinking water is permitted."},
    {"source": "carevoice_opd_policy.pdf", "page": 3, "section": "8. Home Phlebotomy Collection",
     "content": "Home blood sample collection is available between 6:30 AM and 11:30 AM within a 15 km radius of the hospital. Routine CBC and sugar reports upload within 6 to 8 hours."},

    # --- OpsPilot Biomedical Equipment SOP ---
    {"source": "opspilot_equipment_sop.pdf", "page": 1, "section": "1. ICU Ventilator PB-980 Outage",
     "content": "Puritan Bennett PB-980 ICU ventilator failures are Tier-1 Critical. Immediately switch the patient to the backup unit, apply a red Do-Not-Use lock, and dispatch a biomedical engineer within 15 minutes."},
    {"source": "opspilot_equipment_sop.pdf", "page": 1, "section": "2. Defibrillator ZOLL-R3 Battery Fault",
     "content": "If a ZOLL-R3 ER defibrillator shows code ERR-BAT-09 or fails its morning 30-joule self-test, swap the SurePower pack immediately and log a Tier-1 ticket with a 2-hour resolution SLA."},
    {"source": "opspilot_equipment_sop.pdf", "page": 1, "section": "3. Anesthesia Machine GE-Aisys Leak",
     "content": "Any oxygen or sevoflurane vaporizer leak on a GE-Aisys CS2 anesthesia workstation requires halting OT induction immediately and calling the on-duty gas pipeline technician."},
    {"source": "opspilot_equipment_sop.pdf", "page": 2, "section": "4. MRI Scanner SIGNA-3T Quench Safety",
     "content": "During a GE SIGNA-3T MRI helium pressure alarm or magnetic quench, immediately evacuate the scan room, verify the exhaust vent fan is running, and keep doors slightly ajar to prevent oxygen displacement."},
    {"source": "opspilot_equipment_sop.pdf", "page": 2, "section": "5. Autoclave TUTT-3870 Sterilization Failure",
     "content": "Tier-2 High SLA: If a Tuttnauer TUTT-3870 steam autoclave aborts with error E-14 (chamber vacuum failure), quarantine the entire instrument tray batch and target repair within 8 hours."},
    {"source": "opspilot_equipment_sop.pdf", "page": 2, "section": "6. Blood Bank Refrigerator BBR-400 Alarm",
     "content": "Blood bank refrigerator model BBR-400 must remain between 2C and 6C. If temperature exceeds 8C, transfer blood bags to backup unit BBR-401 within 10 minutes; sensors require recalibration every 6 months."},
    {"source": "opspilot_equipment_sop.pdf", "page": 3, "section": "7. Infusion Pump BBRAUN-SP5 Air Alarm",
     "content": "For repeated false air-in-line alarms on B. Braun BBRAUN-SP5 infusion pumps, inspect the ultrasonic bubble sensor for dried saline residue and clean gently with 70% isopropyl wipes."},
    {"source": "opspilot_equipment_sop.pdf", "page": 3, "section": "8. Preventive Calibration Schedule",
     "content": "Life-support equipment (ventilators, defibrillators, anesthesia) requires preventive calibration every 90 days. Diagnostic imaging systems (MRI, CT, X-ray) require OEM servicing every 180 days."},

    # --- Hospital Billing & TPA Guide ---
    {"source": "hospital_billing_tpa_guide.pdf", "page": 1, "section": "1. Planned Cashless Pre-Authorization",
     "content": "Form TPA-48H: For planned cashless surgery, submit the admission note, insurance e-card, and Aadhaar/PAN KYC at the TPA desk at least 48 hours before admission. Emergency cases get 24 hours."},
    {"source": "hospital_billing_tpa_guide.pdf", "page": 1, "section": "2. Room Category Tariffs",
     "content": "Inpatient daily room tariffs: General Ward Rs. 1,500 (no attendant), Semi-Private Twin Rs. 3,800 (1 attendant pass), Private Deluxe Rs. 7,500 (1 attendant pass), and ICU Suite Rs. 14,000 (no overnight stay)."},
    {"source": "hospital_billing_tpa_guide.pdf", "page": 1, "section": "3. Proportionate Room-Rent Deductions",
     "content": "Selecting a room category higher than your insurance policy's room-rent cap triggers proportionate deductions across doctor consultation fees, nursing charges, and surgical procedure bills."},
    {"source": "hospital_billing_tpa_guide.pdf", "page": 2, "section": "4. Non-Payable Consumables",
     "content": "Standard cashless policies exclude registration fees, attendant meals, gloves, masks, syringes, diapers, and toiletries. Patients pay these at discharge unless covered by a consumables rider."},
    {"source": "hospital_billing_tpa_guide.pdf", "page": 2, "section": "5. Discharge Clearance Timeline",
     "content": "Final TPA insurance approval, pharmacy returns, and billing settlement typically take 2 to 4 hours after the treating doctor signs the discharge summary."},
    {"source": "hospital_billing_tpa_guide.pdf", "page": 2, "section": "6. Zero-Cost EMI & Deposit Refunds",
     "content": "Zero-cost EMI plans via partner banks apply to surgical packages above Rs. 25,000. Excess admission deposits are refunded to the original payment method within 5 to 7 working days."},
    {"source": "hospital_billing_tpa_guide.pdf", "page": 3, "section": "7. Itemized Tax & Reimbursement Bills",
     "content": "Stamped itemized invoices for income tax or reimbursement claims can be collected at the billing counter or downloaded as signed PDFs from Billing History in the CareVoice app."},
    {"source": "hospital_billing_tpa_guide.pdf", "page": 3, "section": "8. Visiting Hours & ICU Child Policy",
     "content": "General ward visiting hours are 11:00 AM to 1:00 PM and 5:00 PM to 7:00 PM. For infection control, children under 12 years old are not permitted inside ICU or surgical recovery wards."},
]


def get_db_url() -> str:
    url = os.getenv("VECTOR_DATABASE_URL")
    if not url:
        sys.exit("Error: VECTOR_DATABASE_URL is missing from your .env file.")
    return url


def main() -> None:
    texts = [f"[{c['source']} | {c['section']}] {c['content']}" for c in CHUNKS]

    print(f"Encoding {len(CHUNKS)} chunks with baseline model ({BASELINE_MODEL})...")
    en_model = SentenceTransformer(BASELINE_MODEL)
    en_embs = en_model.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    print(f"Encoding {len(CHUNKS)} chunks with multilingual model ({MULTILINGUAL_MODEL})...")
    multi_model = SentenceTransformer(MULTILINGUAL_MODEL)
    multi_embs = multi_model.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    with psycopg.connect(get_db_url()) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        conn.commit()
        register_vector(conn)

        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS retrieval_chunks;")
            cur.execute(
                """
                CREATE TABLE retrieval_chunks (
                    id SERIAL PRIMARY KEY,
                    source TEXT NOT NULL,
                    page INTEGER NOT NULL,
                    section TEXT NOT NULL,
                    content TEXT NOT NULL,
                    embedding_en VECTOR(384) NOT NULL,
                    embedding_multi VECTOR(384) NOT NULL
                );
                """
            )
            for chunk, e_en, e_multi in zip(CHUNKS, en_embs, multi_embs):
                cur.execute(
                    """
                    INSERT INTO retrieval_chunks
                        (source, page, section, content, embedding_en, embedding_multi)
                    VALUES (%s, %s, %s, %s, %s, %s);
                    """,
                    (chunk["source"], chunk["page"], chunk["section"], chunk["content"], e_en, e_multi),
                )
            cur.execute(
                """
                CREATE INDEX idx_retrieval_chunks_en
                ON retrieval_chunks USING hnsw (embedding_en vector_cosine_ops);
                """
            )
            cur.execute(
                """
                CREATE INDEX idx_retrieval_chunks_multi
                ON retrieval_chunks USING hnsw (embedding_multi vector_cosine_ops);
                """
            )
        conn.commit()

    print(f"Stored {len(CHUNKS)} chunks with baseline + multilingual vectors in 'retrieval_chunks'.")


if __name__ == "__main__":
    main()
