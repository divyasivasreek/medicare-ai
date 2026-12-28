"""Interpret thyroid test values against reference ranges.

Outputs educational, non-diagnostic explanations. Clinical stage is only
reported when the report itself contains enough information to establish it,
which for standard thyroid panels it usually does not.
"""

# Typical adult reference ranges used ONLY when the report does not state its own.
# Laboratories differ, so the report's own ranges always take priority.
DEFAULT_RANGES = {
    "TSH": (0.4, 4.0, "mIU/L"),
    "Free T4": (0.8, 1.8, "ng/dL"),
    "Total T4": (5.0, 12.0, "µg/dL"),
    "Free T3": (2.3, 4.2, "pg/mL"),
    "Total T3": (80.0, 200.0, "ng/dL"),
}

EXPLANATIONS = {
    "TSH": "TSH is the signal from the brain that tells the thyroid how much hormone to make.",
    "Free T4": "Free T4 is the active thyroid hormone available to the body.",
    "Total T4": "Total T4 measures all thyroxine in the blood, bound and unbound.",
    "Free T3": "Free T3 is the most active thyroid hormone available to the body.",
    "Total T3": "Total T3 measures all triiodothyronine in the blood.",
    "Anti-TPO Antibodies": "These antibodies can point to an autoimmune thyroid condition.",
    "Anti-Thyroglobulin": "These antibodies can point to an autoimmune thyroid condition.",
}


def classify(value, low, high):
    if low is None or high is None:
        return "Unknown (no reference range found)"
    if value < low:
        return "Below range"
    if value > high:
        return "Above range"
    return "Within range"


def analyze(results):
    """Add status, reference info and a plain-English explanation to each result."""
    analysed = []
    for r in results:
        low, high, unit = r["ref_low"], r["ref_high"], r["unit"]
        source = "Report"
        if low is None and r["name"] in DEFAULT_RANGES:
            low, high, default_unit = DEFAULT_RANGES[r["name"]]
            unit = unit or default_unit
            source = "Typical adult range (report did not state one)"
        status = classify(r["value"], low, high)
        analysed.append(
            {
                **r,
                "ref_low": low,
                "ref_high": high,
                "unit": unit,
                "status": status,
                "range_source": source,
                "explanation": EXPLANATIONS.get(r["name"], ""),
            }
        )
    return analysed


def _status(analysed, name):
    for a in analysed:
        if a["name"] == name:
            return a["status"]
    return None


def possible_conditions(analysed):
    """Map the TSH / free hormone pattern to possible (not confirmed) conditions."""
    tsh = _status(analysed, "TSH")
    ft4 = _status(analysed, "Free T4") or _status(analysed, "Total T4")
    ft3 = _status(analysed, "Free T3") or _status(analysed, "Total T3")
    conditions = []

    if tsh == "Above range" and ft4 == "Below range":
        conditions.append(
            "Pattern consistent with **primary hypothyroidism** (underactive thyroid): "
            "TSH is high and thyroid hormone is low."
        )
    elif tsh == "Above range" and ft4 == "Within range":
        conditions.append(
            "Pattern consistent with **possible subclinical hypothyroidism**: TSH is mildly "
            "high while thyroid hormone is still within range. Doctors usually repeat the test."
        )
    elif tsh == "Below range" and (ft4 == "Above range" or ft3 == "Above range"):
        conditions.append(
            "Pattern consistent with **hyperthyroidism** (overactive thyroid): TSH is low "
            "and thyroid hormone is high."
        )
    elif tsh == "Below range" and ft4 == "Within range":
        conditions.append(
            "Pattern consistent with **possible subclinical hyperthyroidism**: TSH is low "
            "while thyroid hormone is still within range."
        )
    elif tsh == "Within range" and ft4 in ("Within range", None):
        conditions.append(
            "The core thyroid values in this report are within the reference ranges."
        )

    if any(a["name"].startswith("Anti-") and a["status"] == "Above range" for a in analysed):
        conditions.append(
            "Raised thyroid antibodies may suggest an autoimmune cause, such as Hashimoto's "
            "thyroiditis or Graves' disease. A doctor should interpret this."
        )

    if not conditions:
        conditions.append(
            "The available values do not clearly point to one condition. Please discuss with a doctor."
        )
    return conditions


def clinical_stage(analysed):
    """Stage is not determined from a standard thyroid panel. Be explicit about that."""
    return (
        "Not determined. A clinical stage needs a doctor's assessment with the full medical "
        "history, symptoms, examination and, where relevant, imaging. This report alone does not "
        "establish one."
    )


def missing_information(analysed, patient):
    found = {a["name"] for a in analysed}
    missing = []
    if "TSH" not in found:
        missing.append("TSH (the first-line screening test)")
    if "Free T4" not in found and "Total T4" not in found:
        missing.append("Free T4 or total T4")
    if not any(a["name"].startswith("Anti-") for a in analysed):
        missing.append("Thyroid antibodies (anti-TPO), if the cause is unclear")
    if not patient.get("gender"):
        missing.append("Gender (optional), which can matter for reference ranges in pregnancy")
    missing.append("Symptoms, medicines and medical history, which a doctor needs for interpretation")
    return missing


def next_steps(analysed):
    steps = [
        "Share this report and the summary with a qualified doctor or endocrinologist.",
        "Keep a record of symptoms, such as tiredness, weight change, heart rate, or mood changes.",
        "Do not start, stop, or change any medicine without speaking to your doctor.",
    ]
    if any(a["status"] != "Within range" and a["status"] != "Unknown (no reference range found)" for a in analysed):
        steps.insert(1, "Ask your doctor whether the out-of-range results need repeat testing.")
    return steps


def treatment_information(analysed):
    """Educational treatment overview. Decisions always belong to a doctor."""
    text = []
    conds = " ".join(possible_conditions(analysed))
    if "hypothyroidism" in conds.lower() and "hyperthyroidism" not in conds.lower():
        text.append(
            "Hypothyroidism is commonly managed with thyroid hormone replacement, usually "
            "levothyroxine, with regular blood tests to adjust the dose. A doctor decides "
            "whether and how to treat."
        )
    if "hyperthyroidism" in conds.lower() and "hypothyroidism" not in conds.lower():
        text.append(
            "Hyperthyroidism management options include antithyroid medicines, radioactive "
            "iodine therapy, and in some cases surgery or beta-blockers to control symptoms. "
            "A specialist chooses the approach based on the patient's situation."
        )
    if not text:
        text.append(
            "No specific treatment category is indicated by this report. Treatment, if any, "
            "is decided by a doctor after a full assessment."
        )
    return text
