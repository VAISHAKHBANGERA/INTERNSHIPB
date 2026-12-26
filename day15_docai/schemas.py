from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str = Field(..., description="Item or service description")
    hsn_sac: str = Field(default="", description="HSN or SAC code")
    quantity: float = Field(..., ge=0)
    unit_price: float = Field(..., ge=0)
    line_total: float = Field(..., ge=0)


class InvoiceData(BaseModel):
    invoice_number: str = Field(..., description="Unique invoice ID, e.g. INV-001")
    invoice_date: str = Field(..., description="Invoice date in YYYY-MM-DD format")
    vendor_name: str = Field(..., description="Supplier legal name")
    vendor_gstin: str = Field(..., description="15-character supplier GSTIN")
    buyer_name: str = Field(..., description="Buyer legal name")
    buyer_gstin: str = Field(..., description="15-character buyer GSTIN")
    line_items: list[LineItem] = Field(default_factory=list)
    taxable_value: float = Field(..., ge=0, description="Pre-tax subtotal")
    gst_rate_pct: float = Field(..., ge=0, le=28, description="Total GST rate %, e.g. 5, 12, 18")
    cgst: float = Field(default=0.0, ge=0)
    sgst: float = Field(default=0.0, ge=0)
    igst: float = Field(default=0.0, ge=0)
    grand_total: float = Field(..., ge=0, description="Final payable amount including GST")
    model_confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="LLM self-reported extraction confidence (0.0 to 1.0)",
    )


class ValidationReport(BaseModel):
    line_totals_ok: bool
    subtotal_ok: bool
    gst_math_ok: bool
    gst_state_rule_ok: bool
    grand_total_ok: bool
    supply_type: str  # "intra_state" | "inter_state" | "unknown"
    errors: list[str] = Field(default_factory=list)
    model_confidence: float
    validation_score: float
    final_confidence: float
    needs_approval: bool
