from pathlib import Path
import pymupdf

PDF_DIR = Path(__file__).parent / "pdfs"

CSS = """
<style>
  body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.4; color: #111; }
  h1 { font-size: 15pt; border-bottom: 1.5px solid #222; padding-bottom: 4pt; }
  h2 { font-size: 12pt; margin-top: 14pt; color: #1a365d; }
  table { border-collapse: collapse; width: 100%; margin: 8pt 0; }
  th, td { border: 1px solid #333; padding: 5pt; font-size: 9.5pt; text-align: left; }
  th { background-color: #edf2f7; }
</style>
"""

DOCS: dict[str, str] = {
    "carevoice_opd_policy.pdf": f"""
    <html><head>{CSS}</head><body>
      <h1>CareVoice Outpatient & Appointment Policy Manual</h1>

      <h2>1. Outpatient Department Operating Hours</h2>
      <p>Standard CareVoice outpatient clinics operate Monday through Saturday from 8:00 AM to 8:00 PM.
      Sunday clinics run limited general medicine and pediatric consultations from 9:00 AM to 1:00 PM.
      Walk-in patients are accommodated only for general medicine based on slot availability; all specialist
      consultations require prior online or desk booking.</p>

      <h2>2. Rescheduling and Cancellation Fee Schedule</h2>
      <p>Patients may reschedule or cancel appointments through the CareVoice portal or helpline.
      Refund eligibility depends on how many hours before the appointment the request is logged:</p>
      <table>
        <tr><th>Notice Window</th><th>Cancellation Fee</th><th>Refund Timeline</th></tr>
        <tr><td>More than 4 hours before slot</td><td>Rs. 0 (100% refund)</td><td>3 to 5 working days</td></tr>
        <tr><td>1 to 4 hours before slot</td><td>Rs. 150 admin fee</td><td>5 to 7 working days</td></tr>
        <tr><td>Less than 1 hour / No-show</td><td>No refund (100% forfeited)</td><td>Not applicable</td></tr>
      </table>

      <div style="page-break-before: always;"></div>

      <h2>3. Video Teleconsultation Protocol</h2>
      <p>Online teleconsultations are available for follow-up reviews, prescription renewals, and non-emergency
      specialist advice. Patients receive a secure meeting link via SMS and email 30 minutes before the slot.
      If the patient disconnects for more than 10 minutes, the doctor closes the session and offers one free
      same-day rebooking window.</p>

      <h2>4. Medical Records and Follow-Up Validity</h2>
      <p>Every paid specialist consultation includes one complimentary follow-up visit with the same doctor
      within 7 calendar days. Duplicate discharge summaries or historical medical records can be requested at
      the MRD desk with a government photo ID and are issued within 48 hours.</p>
    </body></html>
    """,
    "opspilot_equipment_sop.pdf": f"""
    <html><head>{CSS}</head><body>
      <h1>OpsPilot Biomedical Equipment Maintenance & Escalation SOP</h1>

      <h2>1. Critical Life-Support Outage Response</h2>
      <p>Any failure of ICU ventilators, ER defibrillators, anesthesia machines, or oxygen concentrators is
      classified as Severity-1 Critical. Ward nurses must immediately transfer the patient to a verified backup
      unit, tag the faulty device with a red Do-Not-Use lock, and trigger an emergency OpsPilot ticket.
      Biomedical engineers must arrive on-site within 15 minutes.</p>

      <h2>2. Equipment Escalation SLA Matrix</h2>
      <p>Response and resolution targets vary by equipment criticality tier:</p>
      <table>
        <tr><th>Tier</th><th>Covered Equipment</th><th>On-Site Response</th><th>Target Resolution</th></tr>
        <tr><td>Tier 1 (Critical)</td><td>ICU Ventilator, Defibrillator, Anesthesia</td><td>15 minutes</td><td>2 hours</td></tr>
        <tr><td>Tier 2 (High)</td><td>MRI Scanner, CT Scanner, Autoclave</td><td>1 hour</td><td>8 hours</td></tr>
        <tr><td>Tier 3 (Medium)</td><td>ECG Monitor, Ultrasound Probe, Infusion Pump</td><td>4 hours</td><td>24 hours</td></tr>
        <tr><td>Tier 4 (Low)</td><td>Label Printer, Barcode Scanner, Thermometer</td><td>24 hours</td><td>72 hours</td></tr>
      </table>

      <div style="page-break-before: always;"></div>

      <h2>3. MRI Quench and Magnet Safety Procedure</h2>
      <p>If an MRI scanner triggers a helium pressure warning or unexpected magnetic quench, immediately
      evacuate the scan room, verify the exhaust vent fan is running, and keep doors slightly ajar to prevent
      oxygen displacement. Never bring ferromagnetic oxygen cylinders, wheelchairs, or tools into Zone IV.</p>

      <h2>4. Preventive Maintenance and Calibration Intervals</h2>
      <p>All life-support units require preventive calibration every 90 days. Diagnostic imaging machines
      (MRI, CT, X-ray) undergo OEM preventive maintenance every 180 days, while blood-bank refrigerators
      require daily temperature log audits and sensor recalibration every 6 months.</p>
    </body></html>
    """,
    "hospital_billing_tpa_guide.pdf": f"""
    <html><head>{CSS}</head><body>
      <h1>Hospital Cashless TPA Insurance & Billing Policy</h1>

      <h2>1. Planned Cashless Admission Pre-Authorization</h2>
      <p>For planned surgeries or inpatient admissions using cashless health insurance, patients must submit
      the doctor's admission note, insurance e-card, Aadhaar or PAN KYC, and past diagnostic reports to the
      TPA insurance desk at least 48 hours before admission. Emergency admissions must initiate pre-authorization
      within 24 hours of arrival.</p>

      <h2>2. Room Category Eligibility and Proportionate Deductions</h2>
      <p>Choosing a room category higher than your insurance policy limit triggers proportionate deductions on
      doctor fees, nursing charges, and procedure bills:</p>
      <table>
        <tr><th>Room Category</th><th>Daily Tariff</th><th>Overnight Attendant</th><th>Policy Co-Pay Risk</th></tr>
        <tr><td>General Ward</td><td>Rs. 1,500</td><td>Not permitted</td><td>Low</td></tr>
        <tr><td>Semi-Private Twin</td><td>Rs. 3,800</td><td>1 pass included</td><td>Low if covered</td></tr>
        <tr><td>Private Deluxe</td><td>Rs. 7,500</td><td>1 pass included</td><td>Medium if cap is 5,000</td></tr>
        <tr><td>ICU Suite</td><td>Rs. 14,000</td><td>No overnight stay</td><td>Per ICU sub-limit</td></tr>
      </table>

      <div style="page-break-before: always;"></div>

      <h2>3. Non-Payable Consumables and Out-of-Pocket Items</h2>
      <p>Standard cashless policies exclude admission registration charges, attendant meals, gloves, masks,
      syringes, diapers, and cosmetic toiletries. These non-medical consumables are billed directly to the
      patient during final discharge settlement unless covered by a dedicated consumables rider.</p>

      <h2>4. Discharge Settlement, EMI, and Refund Timelines</h2>
      <p>Final TPA clearance and discharge billing typically take 2 to 4 hours after the treating consultant signs
      the discharge summary. Zero-cost EMI options are available through partner banks on surgical packages above
      Rs. 25,000. Excess admission deposits are refunded to the original payment method within 5 to 7 working days.</p>
    </body></html>
    """,
}


def main() -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    for filename, html in DOCS.items():
        out_path = PDF_DIR / filename
        story = pymupdf.Story(html=html)
        writer = pymupdf.DocumentWriter(str(out_path))
        mediabox = pymupdf.paper_rect("a4")
        where = mediabox + (40, 40, -40, -40)
        more = True
        while more:
            dev = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
        writer.close()
        print(f"Created {out_path}")


if __name__ == "__main__":
    main()