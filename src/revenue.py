"""Regulatory-credit revenue and purchase panels from SEC filings (Step 2).

Sources:
  - data/tesla_sec_data.xlsx -- hand-compiled Tesla 10-K revenue lines,
    2016-2024. Read and checked here, not trusted blindly: its 2018 non-ZEV
    cell (312.5) is a transposition of the filed 315.2 -- the filed ZEV and
    non-ZEV figures sum to the filed total (103.4 + 315.2 = 418.6); 312.5
    does not. Every workbook year is now matched to the filing reporting it.
  - Figures outside the workbook's range are entered below with the filing
    they come from.

Writes data/interim/credit_revenue.csv (sellers) and credit_purchases.csv
(buyers). USD millions unless the currency column says otherwise; fiscal =
calendar year for every firm here.

What the revenue line contains matters more than its level (Trap 2, extended):
Tesla's "automotive regulatory credits" pools every program it sells into --
federal GHG, CAFE, California and Section 177 ZEV, EU CO2 pooling (from 2019)
and China NEV credits -- and splits ZEV from the rest only for 2016-2018. So
for 2019+ the non-GHG remainder includes non-U.S. revenue, not just CAFE.
Rivian sells only in North America; its line is GHG + CAFE + ZEV.
"""
import os

import openpyxl
import pandas as pd

XLSX = "data/tesla_sec_data.xlsx"
OUT = "data/interim"

EDGAR = "https://www.sec.gov/Archives/edgar/data/"
TSLA_10K = {
    2013: EDGAR + "0001318605/000119312514069681/d668062d10k.htm",
    2015: EDGAR + "0001318605/000156459016013195/tsla-10k_20151231.htm",
    2017: EDGAR + "0001318605/000156459018002956/tsla-10k_20171231.htm",
    2018: EDGAR + "1318605/000156459019003165/tsla-10k_20181231.htm",
    2021: EDGAR + "1318605/000095017022000796/tsla-20211231.htm",
    2022: EDGAR + "1318605/000095017023001409/tsla-20221231.htm",
    2025: EDGAR + "1318605/000162828026003952/tsla-20251231.htm",
}
TSLA_10Q_2022Q1 = EDGAR + "1318605/000095017022006034/tsla-20220331.htm"
RIVN_10K = {
    2023: EDGAR + "1874178/000187417824000014/rivn-20231231.htm",
    2024: EDGAR + "1874178/000187417825000007/rivn-20241231.htm",
}
LCID_10K = {
    2024: EDGAR + "1811210/000162828025007725/lcid-20241231.htm",
    2025: EDGAR + "1811210/000162828026011053/lcid-20251231.htm",
}
FCA = {
    "6k_2019q1": EDGAR + "1605484/000160548419000036/exhibit991fcanv20190331int.htm",
    "20f_2019": EDGAR + "1605484/000160548420000011/fca20191231annualreportand.htm",
    "20f_2020": EDGAR + "1605484/000160548421000032/stellantis-20201231.htm",
    "h1_2025": EDGAR + "1605484/000160548425000059/stellantisnv20250630semi-a.htm",
}
GM_10K_2025 = EDGAR + "1467858/000146785826000013/gm-20251231.htm"
F_10K_2024 = EDGAR + "37996/000003799625000013/f-20241231.htm"

# (manufacturer, year, total, zev, nonzev, url, note) -- outside the workbook.
FILED = [
    ("Tesla", 2011, 2.7, None, None, TSLA_10K[2013], "ZEV split not disclosed"),
    ("Tesla", 2012, 40.5, None, None, TSLA_10K[2013], "ZEV split not disclosed"),
    ("Tesla", 2013, 194.4, None, None, TSLA_10K[2015], "ZEV split not disclosed"),
    ("Tesla", 2014, 216.3, None, None, TSLA_10K[2015], "ZEV split not disclosed"),
    ("Tesla", 2015, 168.7, None, None, TSLA_10K[2015], "ZEV split not disclosed"),
    ("Tesla", 2025, 1993.0, None, None, TSLA_10K[2025],
     "no split; OBBBA restricted programs mid-year"),
    ("Rivian", 2022, 0.0, None, None, RIVN_10K[2024], ""),
    ("Rivian", 2023, 73.0, None, None, RIVN_10K[2023], "GHG+CAFE+ZEV, North America only"),
    ("Rivian", 2024, 325.0, None, None, RIVN_10K[2024],
     "MD&A: credits earned MY2022-2023; revenue table shows 333"),
    # Rivian FY2025: the 10-K reports a decrease without a figure in the
    # sections read; left out rather than guessed. Not used by any estimate.
    ("Lucid", 2023, 1.3, None, None, LCID_10K[2024],
     "'not material'; derived as 2024 level less the reported $29.1M increase"),
    ("Lucid", 2024, 30.4, None, None, LCID_10K[2024], "ZEV+GHG+CAFE"),
    ("Lucid", 2025, 96.0, None, None, LCID_10K[2025], "ZEV+GHG+CAFE"),
]

# Workbook years and the filing that reports each.
WORKBOOK_SOURCE = {
    2016: TSLA_10K[2017], 2017: TSLA_10K[2018], 2018: TSLA_10K[2018],
    2019: TSLA_10K[2021], 2020: TSLA_10K[2021], 2021: TSLA_10K[2021],
    2022: TSLA_10K[2022], 2023: TSLA_10K[2025], 2024: TSLA_10K[2025],
}
WORKBOOK_NOTE = {
    2022: ("includes $288M 'additional consideration ... for credits sold "
           "previously' due to 'changes in regulation' (Q1 2022 10-Q)"),
}

# Buyer-side disclosures. None is a clean price observation -- each mixes
# programs, jurisdictions or vintages -- but together they bound how much the
# buyers paid and show what the contracts were indexed to.
# (firm, year, item, amount, currency, url, note)
PURCHASES = [
    ("Stellantis", 2019, "commitments_entered", 1800, "EUR", FCA["6k_2019q1"],
     "multi-year non-cancellable credit purchases, 'various jurisdictions', "
     "compliance years through 2023"),
    ("Stellantis", 2019, "commitments_outstanding_ye", 1200, "EUR", FCA["20f_2019"],
     "after fulfilment and 'reduction ... due to the CAFE civil fine rate'"),
    ("Stellantis", 2020, "commitments_outstanding_ye", 400, "EUR", FCA["20f_2020"], ""),
    ("Stellantis", 2025, "onerous_cafe_purchase_commitments", 504, "EUR", FCA["h1_2025"],
     "CAFE credit purchase commitments made onerous by OBBBA"),
    ("Stellantis", 2025, "impairment_purchased_credits", 609, "EUR", FCA["h1_2025"], ""),
    ("Stellantis", 2025, "cafe_provision_reversed", 844, "EUR", FCA["h1_2025"],
     "accrued CAFE penalties eliminated by OBBBA"),
    ("GM", 2023, "credits_purchased", 500, "USD", GM_10K_2025,
     "'to facilitate our compliance'; all programs"),
    ("GM", 2024, "credits_purchased", 2000, "USD", GM_10K_2025, ""),
    ("GM", 2025, "credits_purchased", 400, "USD", GM_10K_2025, ""),
    ("GM", 2025, "acquired_ghg_credits_at_risk", 1100, "USD", GM_10K_2025,
     "carrying value subject to impairment if EPA removes GHG rules"),
    ("Ford", 2024, "commitments_entered", 4300, "USD", F_10K_2024,
     "all jurisdictions; contingent on the rules surviving"),
    ("Ford", 2024, "credits_expensed", 200, "USD", F_10K_2024,
     "utilization for current compliance period"),
]
NONZEV_CORRECTION = {2018: (312.5, 315.2)}  # workbook value -> filed value


def tesla_workbook():
    ws = openpyxl.load_workbook(XLSX, data_only=True)["Sheet1"]
    rows = {r[0]: r[1:] for r in ws.iter_rows(values_only=True) if r[0]}
    years = rows["Revenues (millions of $)"]
    out = []
    for j, yr in enumerate(years):
        total = rows["Automotive regulatory credits"][j]
        zev = rows["-ZEV credits"][j]
        nonzev = rows["-nonZEV credits"][j]
        note = "ZEV split disclosed" if zev is not None else "no ZEV split after 2018"
        if yr in NONZEV_CORRECTION:
            bad, filed = NONZEV_CORRECTION[yr]
            assert abs(nonzev - bad) < 0.05, f"{yr}: workbook changed, recheck"
            nonzev = filed
            note += f"; non-ZEV corrected {bad} -> {filed} (filed)"
        if zev is not None:
            assert abs(zev + nonzev - total) < 0.05, f"{yr}: split does not sum"
        if yr in WORKBOOK_NOTE:
            note += "; " + WORKBOOK_NOTE[yr]
        out.append(("Tesla", yr, total, zev, nonzev, WORKBOOK_SOURCE[yr], note))
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    rows = tesla_workbook() + FILED
    df = pd.DataFrame(rows, columns=[
        "manufacturer", "fiscal_year", "total_regulatory_credit_revenue_musd",
        "zev_revenue_musd", "nonzev_revenue_musd", "source_filing_url",
        "disclosure_note"])
    df = df.sort_values(["manufacturer", "fiscal_year"]).round(1)
    assert not df.duplicated(["manufacturer", "fiscal_year"]).any()
    buy = pd.DataFrame(PURCHASES, columns=[
        "manufacturer", "fiscal_year", "item", "amount_millions", "currency",
        "source_filing_url", "note"])
    for d, name in [(df, "credit_revenue.csv"), (buy, "credit_purchases.csv")]:
        path = os.path.join(OUT, name)
        d.to_csv(path, index=False)
        print(f"  {path}  ({len(d)} rows)")


if __name__ == "__main__":
    main()
