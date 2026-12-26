import json
from pathlib import Path
import fitz  # PyMuPDF

BASE_DIR = Path(__file__).parent
INVOICES_DIR = BASE_DIR / "invoices"
GROUND_TRUTH_PATH = BASE_DIR / "ground_truth.json"

BUYER_NAME = "CareVoice Hospitals Pvt Ltd"
BUYER_GSTIN = "29AABCC1234F1Z5"  # 29 = Karnataka

# 15 realistic hospital procurement & tender invoices:
# - INV-001 to INV-012: Clean intra-state (29->29 CGST+SGST) & inter-state (XX->29 IGST)
# - INV-013: Deliberate vendor GST math error (printed Rs. 500 less tax than 18%)
# - INV-014: Deliberate CBIC state-rule error (Maharashtra->Karnataka billed as CGST+SGST instead of IGST)
# - INV-015: Rasterized image-only scanned/handwritten-style invoice (no text layer)
INVOICE_SPECS = [
    ("INV-001", "2026-11-02", "MedTech Supplies Bengaluru", "29AAACM1111A1Z1", 12.0, [
        ("PB-980 Ventilator Flow Sensor", "9019", 2, 4500.0),
        ("Disposable Breathing Circuit", "9018", 10, 650.0),
    ], None),
    ("INV-002", "2026-11-04", "Apex Diagnostics Mumbai", "27AABCA2222B1Z2", 18.0, [
        ("Automated CBC Hematology Reagent Kit", "3822", 5, 3200.0),
        ("Glucose Strip Calibration Pack", "3822", 4, 1250.0),
    ], None),
    ("INV-003", "2026-11-05", "Cauvery Surgical Devices", "29AACCC3333C1Z3", 5.0, [
        ("Sterile Nitrile Surgical Gloves Box", "4015", 20, 420.0),
        ("3-Ply Surgical Face Masks Pack", "6307", 30, 180.0),
    ], None),
    ("INV-004", "2026-11-07", "Southern BioMed Chennai", "33AADCS4444D1Z4", 18.0, [
        ("ZOLL-R3 SurePower Battery Pack", "8507", 2, 18500.0),
        ("Adult Defibrillator Pads Set", "9018", 6, 2200.0),
    ], None),
    ("INV-005", "2026-11-09", "Nitte ColdChain Systems", "29AAECN5555E1Z5", 18.0, [
        ("BBR-400 Digital Temp Probe Recalibration", "9987", 2, 3500.0),
        ("Blood Bank Chart Recorder Paper Roll", "4823", 12, 250.0),
    ], None),
    ("INV-006", "2026-11-11", "Deccan Pharma Logistics Hyderabad", "36AAFFD6666F1Z6", 12.0, [
        ("0.9% Normal Saline 500ml Case", "3004", 25, 480.0),
        ("IV Cannula 20G Sterile Box", "9018", 15, 640.0),
    ], None),
    ("INV-007", "2026-11-12", "Malnad Sterile Care", "29AAGCM7777G1Z7", 18.0, [
        ("TUTT-3870 Autoclave Door Gasket", "4016", 2, 4800.0),
        ("Steam Sterilization Indicator Tape", "3822", 20, 310.0),
    ], None),
    ("INV-008", "2026-11-14", "Precision Imaging Pune", "27AAHCP8888H1Z8", 18.0, [
        ("GE SIGNA-3T Helium Vent Sensor AMC", "9987", 1, 24000.0),
        ("MRI-Safe Acoustic Earplugs Pack", "3926", 10, 450.0),
    ], None),
    ("INV-009", "2026-11-16", "Coastal Lab Consumables Udupi", "29AAICC9999I1Z9", 12.0, [
        ("EDTA Vacutainer Tubes Pack of 100", "9018", 18, 550.0),
        ("Alcohol Prep Swabs 70% Box", "3005", 25, 160.0),
    ], None),
    ("INV-010", "2026-11-18", "Zenith Anesthesia Tech Chennai", "33AAJCZ1010J1Z1", 12.0, [
        ("GE-Aisys CS2 Sevoflurane Vaporizer Seal", "9018", 2, 6200.0),
        ("CO2 Soda Lime Absorbent Canister", "3824", 8, 1150.0),
    ], None),
    ("INV-011", "2026-11-20", "Karavali Infusion Care", "29AAKCK2020K1Z2", 12.0, [
        ("BBRAUN-SP5 Ultrasonic Sensor Cleaning Kit", "3402", 5, 1400.0),
        ("Precision Infusion Tubing Set", "9018", 40, 225.0),
    ], None),
    ("INV-012", "2026-11-22", "Indus Hospital Linen Delhi", "07AALCI3030L1Z3", 5.0, [
        ("ICU Cotton Bedsheet Set", "6302", 30, 680.0),
        ("Patient Gown Reusable Blue", "6211", 40, 390.0),
    ], None),
    ("INV-013", "2026-11-24", "Shree Ganesh BioMed Mangalore", "29AAMCS4040M1Z4", 18.0, [
        ("Patient Monitor SpO2 Finger Sensor", "9018", 5, 3000.0),
        ("ECG 5-Lead Reusable Cable Set", "9018", 4, 2500.0),
    ], "gst_math_error"),
    ("INV-014", "2026-11-26", "Western MedEquip Mumbai", "27AANCW5050N1Z5", 12.0, [
        ("ICU Bed Motorized Actuator Replacement", "8412", 2, 11000.0),
        ("Bedside Oxygen Flowmeter Unit", "9019", 4, 2000.0),
    ], "interstate_wrong_tax_type"),
    ("INV-015", "2026-11-28", "Local Hardware & Ward Repair Udupi", "29AAOCL6060O1Z6", 18.0, [
        ("Emergency Ward Stretcher Wheel Repair", "9987", 3, 1200.0),
        ("Handwritten Urgent Gas Clamp Service", "9987", 2, 900.0),
    ], "scanned_image_only"),
]


def build_invoice_record(spec: tuple) -> tuple[dict, str | None]:
    inv_no, inv_date, vendor, v_gstin, rate, raw_items, anomaly = spec
    items = []
    taxable = 0.0
    for desc, hsn, qty, price in raw_items:
        lt = round(qty * price, 2)
        taxable += lt
        items.append({
            "description": desc,
            "hsn_sac": hsn,
            "quantity": float(qty),
            "unit_price": float(price),
            "line_total": lt,
        })
    taxable = round(taxable, 2)
    expected_tax = round(taxable * (rate / 100.0), 2)
    intra_state = v_gstin[:2] == BUYER_GSTIN[:2]

    if anomaly == "gst_math_error":
        # Deliberate vendor mistake: under-billed CGST & SGST by Rs. 250 each (total Rs. 500 short)
        cgst = round(expected_tax / 2 - 250.0, 2)
        sgst = round(expected_tax / 2 - 250.0, 2)
        igst = 0.0
    elif anomaly == "interstate_wrong_tax_type":
        # Deliberate CBIC violation: inter-state invoice (27 -> 29) billed as CGST+SGST instead of IGST
        cgst = round(expected_tax / 2, 2)
        sgst = round(expected_tax / 2, 2)
        igst = 0.0
    elif intra_state:
        cgst = round(expected_tax / 2, 2)
        sgst = round(expected_tax / 2, 2)
        igst = 0.0
    else:
        cgst = 0.0
        sgst = 0.0
        igst = expected_tax

    grand_total = round(taxable + cgst + sgst + igst, 2)
    record = {
        "invoice_number": inv_no,
        "invoice_date": inv_date,
        "vendor_name": vendor,
        "vendor_gstin": v_gstin,
        "buyer_name": BUYER_NAME,
        "buyer_gstin": BUYER_GSTIN,
        "line_items": items,
        "taxable_value": taxable,
        "gst_rate_pct": rate,
        "cgst": cgst,
        "sgst": sgst,
        "igst": igst,
        "grand_total": grand_total,
        "anomaly_tag": anomaly or "clean",
    }
    return record, anomaly


def render_invoice_pdf(record: dict, out_path: Path, scanned_only: bool = False) -> None:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)

    lines = [
        "TAX INVOICE (GST)",
        "=" * 64,
        f"Invoice Number : {record['invoice_number']}       Invoice Date : {record['invoice_date']}",
        "",
        f"Supplier Name  : {record['vendor_name']}",
        f"Supplier GSTIN : {record['vendor_gstin']}",
        f"Buyer Name     : {record['buyer_name']}",
        f"Buyer GSTIN    : {record['buyer_gstin']}",
        "-" * 64,
        f"{'Description':<38} {'HSN':<6} {'Qty':>4} {'Rate':>8} {'Total':>9}",
        "-" * 64,
    ]
    for item in record["line_items"]:
        lines.append(
            f"{item['description'][:37]:<38} {item['hsn_sac']:<6} "
            f"{int(item['quantity']):>4} {item['unit_price']:>8.2f} {item['line_total']:>9.2f}"
        )

    lines.extend([
        "-" * 64,
        f"Taxable Value (Subtotal) : Rs. {record['taxable_value']:.2f}",
        f"Applicable GST Rate      : {record['gst_rate_pct']:.1f}%",
        f"CGST                     : Rs. {record['cgst']:.2f}",
        f"SGST                     : Rs. {record['sgst']:.2f}",
        f"IGST                     : Rs. {record['igst']:.2f}",
        "=" * 64,
        f"GRAND TOTAL PAYABLE      : Rs. {record['grand_total']:.2f}",
    ])
    if scanned_only:
        lines.append("[HANDWRITTEN NOTE: Scanned counter slip — verify totals manually]")

    y = 55
    for idx, line in enumerate(lines):
        size = 14 if idx == 0 else 9.5
        page.insert_text(fitz.Point(40, y), line, fontsize=size, fontname="cour")
        y += 22 if idx == 0 else 16

    if scanned_only:
        # Convert page to a low-DPI raster image PDF (zero selectable text layer)
        pix = page.get_pixmap(dpi=85)
        img_doc = fitz.open()
        img_page = img_doc.new_page(width=595, height=842)
        img_page.insert_image(img_page.rect, stream=pix.tobytes("png"))
        img_doc.save(out_path)
        img_doc.close()
        doc.close()
    else:
        doc.save(out_path)
        doc.close()


def main() -> None:
    INVOICES_DIR.mkdir(parents=True, exist_ok=True)
    ground_truth: dict[str, dict] = {}

    for spec in INVOICE_SPECS:
        record, anomaly = build_invoice_record(spec)
        pdf_path = INVOICES_DIR / f"{record['invoice_number']}.pdf"
        render_invoice_pdf(record, pdf_path, scanned_only=(anomaly == "scanned_image_only"))
        ground_truth[record["invoice_number"]] = record
        print(
            f"Generated {pdf_path.name} | {record['vendor_name']:<34} | "
            f"Total=Rs.{record['grand_total']:>9.2f} | tag={record['anomaly_tag']}"
        )

    GROUND_TRUTH_PATH.write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")
    print(f"\nSaved 15 sample PDFs to {INVOICES_DIR} and ground truth to {GROUND_TRUTH_PATH}")


if __name__ == "__main__":
    main()
