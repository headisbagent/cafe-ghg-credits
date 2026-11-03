"""Extract analysis panels from the EPA FOIA response (2026-EPA-0669).

Source (immutable): data/epa/
  - "...Values_DEC.xlsm"                     -- released workbook, 32 tabs
  - "...tabcredit trades_Redacted.pdf"       -- trade tab, rows withheld Ex. 4 CBI
  - "...tabFnE_Redacted.pdf"                 -- forfeited & expired, released
  - "...TabOld_Redacted.pdf"                 -- stale pivot, no data

Writes tidy CSVs to data/interim/. Nothing here edits the source files.

Units: tonnes CO2 (EPA writes "Mg"; 1 t = 1 Mg). Positions are *program*
tonnes -- regulatory VMT and compliance CO2, not real-world. See CLAUDE.md
convention 3.
"""
import csv
import os
import re

import openpyxl

RAW = "data/epa"
OUT = "data/interim"
XLSM = os.path.join(
    RAW,
    "GHG Data updated after 2023MY Reporting Period (10_3_2024)_TR ACH - v2 - Values_DEC.xlsm",
)
FNE_PDF = os.path.join(
    RAW,
    "GHG Data updated after 2023MY Reporting Period (10_3_2024)_TR ACH - v2 - "
    "Values_DECtabFnE_Redacted.pdf",
)
TRADES_PDF = os.path.join(
    RAW,
    "GHG Data updated after 2023MY Reporting Period (10_3_2024)_TR ACH - v2 - "
    "Values_DECtabcredit trades_Redacted.pdf",
)

# The workbook carries the same firm under several legal names across tabs.
CANON = {
    "BYD": "BYD Motors",
    "Karma Automotive LLC": "Karma",
    "Rivian Automotive LLC": "Rivian",
    "Pagani Automobili S.p.A.": "Pagani",
    "Pagani S.p.A.": "Pagani",
    "Maserati North America, Inc.": "Maserati",
    "Koenigsegg Automotive AB": "Koenigsegg",
    "RUF Automobile GmbH": "RUF",
    "Bugatti Rimac LLC": "Bugatti Rimac",
    "FCA US LLC": "Stellantis",
}


def canon(name):
    return CANON.get(str(name).strip(), str(name).strip())


def write(rows, fieldnames, name):
    path = os.path.join(OUT, name)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print(f"  {path}  ({len(rows)} rows)")
    return path


def positions(wb):
    """One row per manufacturer x model year x standards category x fleet.

    'Total Credits (Mg)' is Phi_i: the earned position, component credits
    included. 'Fleet Credits (Mg)' is the 2-cycle tailpipe part alone --
    the difference is the Trap 4 flexibility wedge.
    """
    rows = []
    for r in wb["Generated Credits-Deficits"].iter_rows(min_row=2, values_only=True):
        if not isinstance(r[0], int) or not r[1]:
            continue  # blank rows and the two provenance notes parked in col A
        rows.append(
            {
                "manufacturer": canon(r[1]),
                "mfr_code": r[2],
                "model_year": r[0],
                "standards_category": r[3],
                "fleet_category": r[4],
                "ghg_standard_gpm": r[6],
                "fleet_avg_cree_gpm": r[7],
                "production": r[8],
                "fleet_credits_tonnes": r[9],
                "ac_efficiency_tonnes": r[10],
                "ac_leakage_tonnes": r[11],
                "offcycle_tonnes": r[12],
                "adv_tech_tonnes": r[13],
                "ch4_debits_tonnes": r[14],
                "n2o_debits_tonnes": r[15],
                "total_credits_tonnes": r[16],
            }
        )
    return write(
        rows,
        list(rows[0].keys()),
        "ghg_positions.csv",
    )


def balances(wb):
    """Lifetime credit account per manufacturer, as of the MY2023 reconciliation."""
    rows = list(wb["Qlik I - credit balances"].iter_rows(values_only=True))
    hdr = rows[0]
    out = []
    for r in rows[1:]:
        if not r[0]:
            continue
        out.append(
            {
                "manufacturer": canon(r[0]),
                "early_earned_2009_2011_tonnes": r[1],
                "net_earned_2012_2022_tonnes": r[2],
                "net_earned_2023_tonnes": r[3],
                "expired_tonnes": r[4],
                "forfeited_tonnes": r[5],
                "net_purchased_or_sold_tonnes": r[6],
                "final_2023_balance_tonnes": r[7],
            }
        )
    assert hdr[6].startswith("Credits Purchased or Sold")
    assert sum(r["net_purchased_or_sold_tonnes"] or 0 for r in out) == 0, \
        "net trades must sum to zero across firms"
    return write(out, list(out[0].keys()), "ghg_credit_balances.csv")


def net_trades_by_vintage(wb):
    """Net tonnes traded, manufacturer x credit vintage. Positive = net buyer.

    This is the closest surviving substitute for the withheld transaction
    records. It is a NET position, not a transaction list: it names no
    counterparty, carries no transfer date, and nets a firm's purchases
    against its sales within a vintage. Gross bilateral flows are not
    recoverable from it -- see Trap 1.
    """
    rows = list(wb["Qlik I - credit balances"].iter_rows(values_only=True))
    hdr = rows[0]
    cols = [
        (i, int(re.search(r"MY (\d{4}) Credit Transactions", str(h)).group(1)))
        for i, h in enumerate(hdr)
        if h and re.match(r"MY \d{4} Credit Transactions", str(h))
    ]  # the "MY 2010-2016" column is a subtotal and is deliberately excluded
    out = []
    for r in rows[1:]:
        if not r[0]:
            continue
        for i, vintage in cols:
            if r[i]:
                out.append(
                    {
                        "manufacturer": canon(r[0]),
                        "credit_vintage_my": vintage,
                        "net_traded_tonnes": r[i],
                    }
                )
    by_vintage = {}
    for r in out:
        by_vintage.setdefault(r["credit_vintage_my"], 0)
        by_vintage[r["credit_vintage_my"]] += r["net_traded_tonnes"]
    assert sum(by_vintage.values()) == 0, "net trades must sum to zero overall"
    # Every vintage clears except a single Volkswagen entry booked -141,895 in
    # MY2009 and +141,895 in MY2011 -- a within-firm vintage reclassification
    # riding in the transaction column, not a trade. Left as-is; it is the only
    # non-clearing vintage and it cancels within the firm.
    residual = {k: v for k, v in by_vintage.items() if v}
    assert residual == {2009: -141895, 2011: 141895}, f"unexpected residual: {residual}"
    return write(out, list(out[0].keys()), "ghg_net_trades_by_vintage.csv")


def expired_forfeited():
    """Parsed from the FnE PDF -- released in full, unlike the trades tab."""
    from pypdf import PdfReader

    text = PdfReader(FNE_PDF).pages[0].extract_text()
    pat = re.compile(r"^(\d{4})\s+(.+?)\s+([\d,]+)\s*(Expired)?\s*(.*)$")
    out = []
    for line in text.splitlines():
        m = pat.match(line.strip())
        if not m:
            continue
        out.append(
            {
                "model_year": int(m.group(1)),
                "manufacturer": canon(m.group(2)),
                "credits_deducted_tonnes": int(m.group(3).replace(",", "")),
                "deduction_type": m.group(4) or "Forfeited",
                "comment": m.group(5).strip(),
            }
        )
    return write(out, list(out[0].keys()), "ghg_expired_forfeited.csv")


def market_totals(wb):
    """Fleet-wide aggregates by model year and fleet, from the 'Qlik H' tab."""
    rows = list(wb["Qlik H - by year"].iter_rows(values_only=True))
    hdr = list(rows[0])
    idx = {h: i for i, h in enumerate(hdr)}
    out = []
    for r in rows[1:]:
        if not isinstance(r[0], int):
            continue
        out.append(
            {
                "model_year": r[0],
                "fleet_category": r[1],
                "two_cycle_co2_gpm": r[idx["2-cycle Tailpipe CO2 (g/mi)"]],
                "performance_gpm": r[idx["Performance Value (g/mi)"]],
                "standard_gpm": r[idx["GHG Standard (g/mi)"]],
                "production": r[idx["Production"]],
                "credits_generated_tonnes": r[idx["Credits Generated (Mg)"]],
            }
        )
    return write(out, list(out[0].keys()), "ghg_market_totals.csv")


def release_audit():
    """Answers analysis-plan Step 0 against the ten requested items."""
    from pypdf import PdfReader

    trades_text = PdfReader(TRADES_PDF).pages[0].extract_text()
    total = re.search(r"([\d,]{9,})", trades_text)
    rows = [
        # item, requested, status, where, note
        (1, "Credit balances by mfr / averaging set / vintage", "Released",
         "Qlik I - credit balances; Aggregated Credit Balances", ""),
        (2, "Cross-manufacturer transaction records", "Withheld",
         "tabcredit trades PDF -- all rows Ex. 4 C.B.I.",
         f"Column header released; only the column total survives: "
         f"{total.group(1) if total else 'n/a'} tonnes."),
        (3, "Intra-manufacturer transfers between averaging sets", "Not released",
         "-", "No car/truck transfer field anywhere in the workbook."),
        (4, "Footprint-adjusted CO2 target curves", "Released (realized, not curve)",
         "Generated Credits-Deficits: GHG Standard (g/mi)",
         "Fleet-average realized target by mfr-fleet-MY, not the footprint curve itself."),
        (5, "Achieved fleet-average CO2 by averaging set", "Released",
         "Generated Credits-Deficits: Fleet Avg CREE (g/mi)", ""),
        (6, "Component credits (A/C, off-cycle, adv-tech, N2O/CH4)", "Released, disaggregated",
         "Generated Credits-Deficits; OC Disag; OC nonmenu Disag; Refrig Prod",
         "Off-cycle broken out by technology and by production volume."),
        (7, "Earned / used / carried forward / expired", "Released",
         "Qlik I - credit balances", "Expiry resolved by vintage."),
        (8, "Deficits and how resolved", "Partial",
         "Qlik I: MY2022/MY2023 deficits remaining",
         "Open deficits only; the resolution path is not itemized."),
        (9, "Small-volume and TLAAS alternative standards", "Released",
         "SVM standards; Credit Details (TLAAS columns)", ""),
        (10, "Enforcement actions", "Not released", "-", ""),
    ]
    out = [
        {
            "item": i,
            "requested": req,
            "status": st,
            "location": loc,
            "note": note,
        }
        for i, req, st, loc, note in rows
    ]
    return write(out, list(out[0].keys()), "foia_release_audit.csv")


def main():
    os.makedirs(OUT, exist_ok=True)
    wb = openpyxl.load_workbook(XLSM, read_only=True, data_only=True)
    print("writing panels:")
    positions(wb)
    balances(wb)
    net_trades_by_vintage(wb)
    market_totals(wb)
    expired_forfeited()
    release_audit()


if __name__ == "__main__":
    main()
