"""Extract disclosed credit transactions from the second EPA FOIA production.

Source (immutable): data/epa_foia_update/ -- 85 manufacturer-submitted
end-of-model-year reports (40 CFR 600.512 / Part 86), MY2012-MY2024.

Unlike the first production (EPA's own aggregate workbook, where the trade tab
was withheld in full under Exemption 4), these are the manufacturers' OWN
filings. Three of them carry a Banking & Trading Summary Table in which the
counterparty is named in the clear:

  * Mercedes-Benz  -- GHG, 15 transactions, vintages MY2010-MY2013, dated
  * Ford           -- GHG,  2 transactions, vintage MY2023, dated
  * Mazda          -- CAFE, 2 transactions, vintage MY2012, dated

Everything else in the release is position/component-credit detail, intra-firm
transfers, or (for Tesla) a cover letter whose spreadsheet was withheld as CBI.

Writes data/interim/. Nothing here edits the source files.
"""
import csv
import os
import re
import warnings

warnings.filterwarnings("ignore")

RAW = "data/epa_foia_update"
OUT = "data/interim"

# Legal names as they appear in the filings -> the identifier used in
# ghg_net_trades_by_vintage.csv (see extract_epa.py CANON).
COUNTERPARTY = {
    "Tesla Motors, Inc.": "Tesla",
    "American Honda Motor Co., Inc.": "Honda",
    "Nissan North America, Inc.": "Nissan",
    "Toyota Motor North America, Inc.": "Toyota",
    "Rivian": "Rivian",
    "Tesla": "Tesla",
    "Ford Motor Company": "Ford",
    "Jaguar Land Rover": "Jaguar Land Rover",
}

# The Mercedes filings restate the full cumulative history each year, so the
# latest report is the authoritative one. PC and LDT carry identical tables.
MERCEDES_SRC = "Final MY20 PC GHG-CAFE Cover Letter and Attachments_signed.pdf"
FORD_SRC = "2024 MY FMC LD ABT GHG Rpt Upd 20 FEB 2026.xlsx"
MAZDA_SRC = "FOI_18TKX_COMMON_GHGCAFE_FIN_R00.pdf"


def pdf_text(name):
    from pypdf import PdfReader

    return "\n".join(
        (p.extract_text() or "") for p in PdfReader(os.path.join(RAW, name)).pages
    )


def mercedes():
    """Banking & Trading Summary rows: date, vintage, quantity, counterparty.

    Two dates appear per row. Column A ('Date of Transaction') and a date
    repeated at the head of the free-text comment. They agree except on the
    three Tesla rows, where all three comments read 7/18/13 while column A
    holds 4/4/2012, 10/15/2012 and 1/7/2013 -- i.e. column A is the date the
    credits were booked to the vintage, not the date they changed hands. Both
    are kept; `transfer_date` uses the comment date where the two disagree.
    """
    t = pdf_text(MERCEDES_SRC)
    pat = re.compile(
        r"(\d{1,2}/\d{1,2}/\d{4})\s+(\d{4})\s+Transfer[^A-Za-z]*?"
        r"(\d{1,2}/\d{1,2}/\d{2})\s+Purchased\s+([\d,]+)\s+MY(\d{2})\s+credits?\s+from\s+"
        r"([A-Z][A-Za-z\.\,\-& ]+?(?:Inc\.|Company))"
    )
    rows = []
    for m in pat.finditer(t):
        booked, vintage, comment_date, qty, my2, seller = m.groups()
        assert 2000 + int(my2) == int(vintage), f"vintage mismatch: {m.group(0)[:60]}"
        mm, dd, yy = comment_date.split("/")
        rows.append(
            {
                "program": "GHG",
                "seller": COUNTERPARTY[seller.strip()],
                "buyer": "Mercedes",
                "credit_vintage_my": int(vintage),
                "quantity_tonnes": int(qty.replace(",", "")),
                "transfer_date": f"20{yy}-{int(mm):02d}-{int(dd):02d}",
                "booked_date": "-".join(
                    [booked.split("/")[2], f"{int(booked.split('/')[0]):02d}",
                     f"{int(booked.split('/')[1]):02d}"]
                ),
                "source_file": MERCEDES_SRC,
            }
        )
    assert len(rows) == 15, f"expected 15 Mercedes rows, got {len(rows)}"
    return rows


def ford():
    """Ford's AB&T sheet marks inter-manufacturer trades with a 'Trade' row."""
    import openpyxl

    ws = openpyxl.load_workbook(
        os.path.join(RAW, FORD_SRC), data_only=True
    )["AB&T"]
    # Fixed column positions: A date, B vintage, C row type, O quantity,
    # Q comment. Compacting out the blanks misaligns them -- one Trade row
    # carries a trailing whitespace cell.
    DATE, VINTAGE, KIND, QTY, NOTE = 0, 1, 2, 14, 16
    rows = []
    for r in ws.iter_rows(values_only=True):
        if len(r) <= NOTE or str(r[KIND]).strip() != "Trade":
            continue
        m = re.search(r"Purchased from (\w+)", str(r[NOTE]))
        assert m, f"unparsed Ford trade note: {r[NOTE]!r}"
        rows.append(
            {
                "program": "GHG",
                "seller": COUNTERPARTY[m.group(1)],
                "buyer": "Ford",
                "credit_vintage_my": int(r[VINTAGE]),
                "quantity_tonnes": int(r[QTY]),
                "transfer_date": str(r[DATE])[:10],
                "booked_date": str(r[DATE])[:10],
                "source_file": FORD_SRC,
            }
        )
    assert len(rows) == 2, f"expected 2 Ford rows, got {len(rows)}"
    return rows


def mazda():
    """Mazda's table is CAFE, not GHG -- credits are mpg-basis, not tonnes.

    Kept in a separate file so the two denominations are never summed. The
    first row's transaction date reads 8/1/2003, a decade before the MY2012
    credits existed; recorded verbatim and flagged rather than silently fixed.
    """
    t = pdf_text(MAZDA_SRC)
    # The counterparty name wraps across a line break in the source layout
    # ("Traded to Ford Motor\nCompany PC."), so \s must be allowed inside it.
    pat = re.compile(
        r"(\d{1,2}/\d{1,2}/\d{4})\s+(\d{4})\s+Traded\s+(\S+)"
        r"[^A-Za-z]*?([\d,]+)\s+[\d,]+\s*Traded to\s+([A-Za-z\.\s]+?)\s+(PC|LT)\."
    )
    rows = []
    for m in pat.finditer(t):
        date, vintage, fleet, qty, buyer, buyer_fleet = m.groups()
        mo, dy, yr = date.split("/")
        suspect = int(yr) < int(vintage)
        rows.append(
            {
                "program": "CAFE",
                "seller": "Mazda",
                "buyer": COUNTERPARTY[re.sub(r"\s+", " ", buyer).strip()],
                "credit_vintage_my": int(vintage),
                "quantity_credits_mpg_basis": int(qty.replace(",", "")),
                "seller_fleet": fleet,
                "buyer_fleet": buyer_fleet,
                "transfer_date": f"{yr}-{int(mo):02d}-{int(dy):02d}",
                "date_suspect": suspect,
                "source_file": MAZDA_SRC,
            }
        )
    assert len(rows) == 2, f"expected 2 Mazda rows, got {len(rows)}"
    return rows


def write(rows, name, fieldnames=None):
    path = os.path.join(OUT, name)
    fieldnames = fieldnames or list(rows[0].keys())
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print(f"  {path}  ({len(rows)} rows)")


def main():
    os.makedirs(OUT, exist_ok=True)
    print("writing disclosed transactions:")
    ghg = mercedes() + ford()
    ghg.sort(key=lambda r: (r["credit_vintage_my"], r["transfer_date"]))
    write(ghg, "ghg_transactions_disclosed.csv")
    write(mazda(), "cafe_transactions_disclosed.csv")

    tot = sum(r["quantity_tonnes"] for r in ghg)
    print(f"\n  GHG: {len(ghg)} transactions, {tot:,} tonnes, "
          f"vintages {min(r['credit_vintage_my'] for r in ghg)}-"
          f"{max(r['credit_vintage_my'] for r in ghg)}")


if __name__ == "__main__":
    main()
