import re
from day15_docai.schemas import InvoiceData, ValidationReport

TOLERANCE = 0.50  # Allow minor Rs. 0.50 rounding variance
APPROVAL_THRESHOLD = 0.85
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def validate_invoice(invoice: InvoiceData) -> ValidationReport:
    """Validate line totals, subtotal, GST math, CBIC state rules, and grand total."""
    errors: list[str] = []

    # 1. Line item math: quantity * unit_price == line_total
    line_totals_ok = bool(invoice.line_items)
    if not invoice.line_items:
        errors.append("No line items extracted.")
    for idx, item in enumerate(invoice.line_items, 1):
        expected_line = round(item.quantity * item.unit_price, 2)
        if abs(expected_line - item.line_total) > TOLERANCE:
            line_totals_ok = False
            errors.append(
                f"Line {idx} ({item.description}): {item.quantity} x {item.unit_price} = "
                f"{expected_line:.2f}, extracted {item.line_total:.2f}"
            )

    # 2. Subtotal check: sum(line_totals) == taxable_value
    sum_lines = round(sum(i.line_total for i in invoice.line_items), 2)
    subtotal_ok = abs(sum_lines - invoice.taxable_value) <= TOLERANCE
    if not subtotal_ok:
        errors.append(
            f"Subtotal mismatch: sum(line_items)={sum_lines:.2f} vs taxable_value={invoice.taxable_value:.2f}"
        )

    # 3. GST amount check: (CGST + SGST + IGST) == taxable_value * rate / 100
    expected_tax = round(invoice.taxable_value * (invoice.gst_rate_pct / 100.0), 2)
    actual_tax = round(invoice.cgst + invoice.sgst + invoice.igst, 2)
    gst_math_ok = abs(actual_tax - expected_tax) <= TOLERANCE
    if not gst_math_ok:
        errors.append(
            f"GST math mismatch: {invoice.gst_rate_pct}% of {invoice.taxable_value:.2f} = "
            f"{expected_tax:.2f}, extracted total tax={actual_tax:.2f}"
        )

    # 4. CBIC State Rule check (first 2 digits of GSTIN)
    v_gstin = invoice.vendor_gstin.strip().upper()
    b_gstin = invoice.buyer_gstin.strip().upper()
    gst_state_rule_ok = True
    supply_type = "unknown"

    if not GSTIN_RE.match(v_gstin) or not GSTIN_RE.match(b_gstin):
        gst_state_rule_ok = False
        errors.append(f"Invalid GSTIN format: vendor='{v_gstin}', buyer='{b_gstin}'")
    else:
        if v_gstin[:2] == b_gstin[:2]:
            supply_type = "intra_state"
            half_tax = round(expected_tax / 2.0, 2)
            if invoice.igst > TOLERANCE:
                gst_state_rule_ok = False
                errors.append(f"Intra-state ({v_gstin[:2]}->{b_gstin[:2]}) should not charge IGST ({invoice.igst:.2f}).")
            if abs(invoice.cgst - half_tax) > TOLERANCE or abs(invoice.sgst - half_tax) > TOLERANCE:
                gst_state_rule_ok = False
                errors.append(
                    f"Intra-state split error: expected CGST=SGST={half_tax:.2f}, "
                    f"got CGST={invoice.cgst:.2f}, SGST={invoice.sgst:.2f}"
                )
        else:
            supply_type = "inter_state"
            if invoice.cgst > TOLERANCE or invoice.sgst > TOLERANCE:
                gst_state_rule_ok = False
                errors.append(
                    f"Inter-state ({v_gstin[:2]}->{b_gstin[:2]}) must charge IGST only, "
                    f"not CGST={invoice.cgst:.2f} / SGST={invoice.sgst:.2f}"
                )
            if abs(invoice.igst - expected_tax) > TOLERANCE:
                gst_state_rule_ok = False
                errors.append(
                    f"Inter-state IGST error: expected {expected_tax:.2f}, got {invoice.igst:.2f}"
                )

    # 5. Grand total check: taxable_value + taxes == grand_total
    expected_grand = round(invoice.taxable_value + actual_tax, 2)
    grand_total_ok = abs(expected_grand - invoice.grand_total) <= TOLERANCE
    if not grand_total_ok:
        errors.append(
            f"Grand total mismatch: {invoice.taxable_value:.2f} + {actual_tax:.2f} = "
            f"{expected_grand:.2f}, extracted {invoice.grand_total:.2f}"
        )

    # Composite confidence: 40% model self-confidence + 60% deterministic checks
    checks = [line_totals_ok, subtotal_ok, gst_math_ok, gst_state_rule_ok, grand_total_ok]
    validation_score = round(sum(checks) / len(checks), 4)
    blended = round(0.40 * invoice.model_confidence + 0.60 * validation_score, 4)

    # Hard guardrail: ANY deterministic failure caps confidence below threshold
    if errors:
        final_confidence = min(blended, 0.55)
        needs_approval = True
    else:
        final_confidence = blended
        needs_approval = final_confidence < APPROVAL_THRESHOLD

    return ValidationReport(
        line_totals_ok=line_totals_ok,
        subtotal_ok=subtotal_ok,
        gst_math_ok=gst_math_ok,
        gst_state_rule_ok=gst_state_rule_ok,
        grand_total_ok=grand_total_ok,
        supply_type=supply_type,
        errors=errors,
        model_confidence=round(invoice.model_confidence, 4),
        validation_score=validation_score,
        final_confidence=final_confidence,
        needs_approval=needs_approval,
    )
