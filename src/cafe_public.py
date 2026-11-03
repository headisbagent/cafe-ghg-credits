"""CAFE positions in gallons from the public NHTSA CAFE PIC extract, MY2012-2021.

Source (immutable): data/cafe_credits.xlsx, sheet 'All Data' -- a compiled
extract of the NHTSA CAFE Public Information Center (fleet performance,
standard, production, credits generated, remaining credit balance by
manufacturer x fleet x model year). The PIC stops at MY2021.

This is the part of the CAFE side that does NOT wait on the NHTSA FOIA:

  1. cafe_pic_positions.csv -- every fleet-year re-denominated in policy
     gallons, sigma = q * VMT * (1/s - 1/e), and gallons per mpg-basis credit,
     g = VMT / (10 s e). Convention 1: the conserved unit, not mpg.
  2. tesla_cafe_transfers.csv -- Tesla's CAFE credits transferred out, by
     vintage, in gallons. See tesla_transfers() for why generated-minus-balance
     identifies transfers for Tesla specifically, and why that is not Trap 1.
  3. cafe_penalty_ceiling.csv -- the civil penalty converted to a ceiling on
     the price of a CAFE gallon, for each deficit fleet-year.

Writes data/interim/. Nothing here edits the source file.
"""
import os

import openpyxl
import pandas as pd

SRC = "data/cafe_credits.xlsx"
OUT = "data/interim"

# Table 1 to 49 CFR 536.4(c). MY2017 onward is constant.
VMT = {
    2012: (177238, 208471), 2013: (177366, 208537), 2014: (178652, 209974),
    2015: (180497, 212040), 2016: (182134, 213954),
}
VMT_2017_ON = (195264, 225865)

# Civil penalty, $ per 0.1 mpg per vehicle, by model year. $5.50 through
# MY2018; $14 from MY2019 (2016 rule, reinstated by the 2d Cir. in Aug 2020
# after the 2019 freeze was vacated); $15 from MY2022 after the 2022
# inflation adjustment. OBBBA (July 2025) set it to zero for MY2022+ not yet
# assessed -- an ex-post change; credits sold before then were priced against
# the ex-ante rate used here.
PENALTY = {my: 5.50 for my in range(2012, 2019)}
PENALTY.update({2019: 14.0, 2020: 14.0, 2021: 14.0})
PENALTY.update({2022: 15.0, 2023: 15.0})

CANON = {
    "Tesla, Inc.": "Tesla",
    "Fiat Chrysler": "Stellantis",
    "General Motors": "GM",
    "Daimler": "Mercedes",
    "Volvo Car USA, LLC": "Volvo",
    "Karma Automotive LLC": "Karma",
}


def vmt(my, fleet):
    car, truck = VMT.get(my, VMT_2017_ON)
    return truck if fleet == "LT" else car


def pic_panel():
    """Tidy the PIC block layout to one row per manufacturer x fleet x MY."""
    ws = openpyxl.load_workbook(SRC, data_only=True)["All Data"]
    rows = list(ws.iter_rows(values_only=True))
    years = {i: int(h) for i, h in enumerate(rows[0]) if h and str(h).isdigit()}
    metric = {
        "FE Performance MPG": "e_mpg",
        "Avg. Fleet Standard (MPG)": "s_mpg",
        "Sales Production Volume": "production",
        "Credit Gen": "credits_generated",
        "Credit Balance": "credit_balance",
    }
    recs = {}
    mfr = fleet = None
    for r in rows[1:]:
        # Key on the name as filed and canonicalize afterwards: two filer
        # names can map to one firm (Karma), and keying on the canonical name
        # would interleave their metric rows.
        if r[0]:
            mfr = r[0].strip()
        if r[1]:
            fleet = r[1].strip()
        if r[2] not in metric:
            continue
        for i, my in years.items():
            if 2012 <= my <= 2021 and r[i] is not None:
                recs.setdefault((mfr, fleet, my), {})[metric[r[2]]] = r[i]
    df = pd.DataFrame(
        [{"manufacturer": CANON.get(m, m), "filer": m, "fleet": f,
          "model_year": y, **v}
         for (m, f, y), v in recs.items()]
    )
    df = df.dropna(subset=["e_mpg", "s_mpg", "production"])
    df = df[df["production"] > 0].copy()
    # The workbook's credit column must reproduce the statutory formula,
    # C = 10 (e - s) q, to rounding. A failure means a misread block.
    implied = 10 * (df.e_mpg - df.s_mpg) * df.production
    assert ((implied - df.credits_generated).abs() <= 0.06 * df.production).all()

    df["vmt_lifetime_mi"] = [vmt(y, f) for y, f in zip(df.model_year, df.fleet)]
    df["gallons_per_credit"] = df.vmt_lifetime_mi / (10 * df.s_mpg * df.e_mpg)
    df["sigma_gallons"] = (
        df.production * df.vmt_lifetime_mi * (1 / df.s_mpg - 1 / df.e_mpg)
    )
    return df.sort_values(["manufacturer", "fleet", "model_year"])


def tesla_transfers(df):
    """Tesla's CAFE credits transferred out = generated - remaining balance.

    Trap 1 says balance changes cannot be differenced to recover trades,
    because a balance change confounds earning, own use, banking, trading
    and expiration. For Tesla those confounds are absent by construction:
    every Tesla fleet is in surplus in every year (no own use, and no
    deficit fleet to transfer to), and MY2018-2021 credits cannot have
    expired before the PIC's last update (5-year life). Generated minus
    remaining balance is then exactly the quantity transferred to other
    manufacturers. For MY2016-2017 expiry cannot be ruled out, so those rows
    are flagged: there the difference is an UPPER bound on transfers.
    """
    t = df[df.manufacturer == "Tesla"].copy()
    assert (t.credits_generated > 0).all(), "Tesla fleet in deficit -- Trap 1 applies"
    t["credit_balance"] = t.credit_balance.fillna(0)
    t["credits_transferred"] = t.credits_generated - t.credit_balance
    t["gallons_transferred"] = t.credits_transferred * t.gallons_per_credit
    t["transfer_share"] = t.credits_transferred / t.credits_generated
    t["expiry_possible"] = t.model_year <= 2017
    cols = ["manufacturer", "fleet", "model_year", "production", "s_mpg", "e_mpg",
            "credits_generated", "credit_balance", "credits_transferred",
            "gallons_per_credit", "gallons_transferred", "transfer_share",
            "expiry_possible"]
    return t[cols]


def penalty_ceiling(df):
    """Penalty-implied ceiling on the price of a CAFE gallon, per deficit fleet.

    A buyer fleet u can pay the civil penalty P per 0.1-mpg-vehicle instead of
    buying. A purchased gallon covers 1/g_u of a buyer credit, so no buyer in
    fleet u pays more than P / g_u per gallon. Domestic passenger car fleets
    are included, though traded credits cannot cover the part of a shortfall
    below the domestic minimum standard (Trap 5); that portion has no credit
    demand, so including it can only raise the ceiling.

    Caveat stated rather than assumed away: several large manufacturers have a
    policy of never paying CAFE penalties, for whom P is not a binding outside
    option. The ceiling holds for buyers willing to pay the penalty.
    """
    d = df[df.credits_generated < 0].copy()
    d["penalty_per_credit"] = d.model_year.map(PENALTY)
    d["ceiling_usd_per_gallon"] = d.penalty_per_credit / d.gallons_per_credit
    d["deficit_gallons"] = -d.sigma_gallons
    return d[["manufacturer", "fleet", "model_year", "s_mpg", "e_mpg",
              "gallons_per_credit", "deficit_gallons", "penalty_per_credit",
              "ceiling_usd_per_gallon"]]


def write(df, name):
    path = os.path.join(OUT, name)
    df.to_csv(path, index=False)
    print(f"  {path}  ({len(df)} rows)")


def main():
    os.makedirs(OUT, exist_ok=True)
    panel = pic_panel()
    print("writing CAFE public panels:")
    write(panel, "cafe_pic_positions.csv")
    write(tesla_transfers(panel), "tesla_cafe_transfers.csv")
    ceil = penalty_ceiling(panel)
    write(ceil, "cafe_penalty_ceiling.csv")

    g = ceil.groupby("model_year").apply(
        lambda x: pd.Series({
            "wtd": (x.ceiling_usd_per_gallon * x.deficit_gallons).sum()
            / x.deficit_gallons.sum(),
            "max": x.ceiling_usd_per_gallon.max(),
        }), include_groups=False,
    )
    print("\n  penalty ceiling, $/gallon (deficit-weighted / max):")
    for my, r in g.iterrows():
        print(f"    MY{my}: {r.wtd:5.2f} / {r['max']:5.2f}")


if __name__ == "__main__":
    main()
