"""Phase 1, interim: bounds on the GHG credit price without NHTSA data.

Revenue-based estimator (methods eq. ghg-estimators), p = R^GHG / y, applied
to Tesla over multi-year windows. Three problems are handled explicitly:

1. Timing. EPA reports traded tonnes by credit VINTAGE; revenue is booked in
   the CALENDAR year control transfers. The disclosed transfers show vintage-v
   credits changing hands one to several years after v. Annual ratios are
   therefore noise; the headline uses multi-year windows that pair revenue
   years t with vintages t - L, with L = 1 central and L = 0 as sensitivity.

2. The bundle (Trap 2, extended). R^GHG is never observed. Tesla's revenue
   line also carries CAFE, ZEV, EU pooling and China NEV credits. Each column
   of the output removes a different set of those components:

     A    all non-ZEV revenue -> GHG             assumption-free upper bound
     B    A less documented EU pooling receipts  tighter, still an upper bound
     C_k  A less EU (documented, high end), CA   scenarios indexed by kappa
          ZEV at its $5,000/credit penalty, and
          Tesla's CAFE gallons at kappa x the
          civil-penalty ceiling per gallon
     D    C_0.5 less a further 25% of 2021+      undocumented non-U.S. scenario
          revenue as EU/China

   kappa is the CAFE price as a share of its penalty ceiling. kappa = 1 is the
   most CAFE can have been worth to buyers willing to pay penalties; with
   Tesla supplying a fifth to two-fifths of all CAFE deficit gallons, the
   clearing price was plausibly well below that. A and B are bounds; C and D
   are NOT: undocumented non-U.S. revenue can push the GHG share lower still,
   and for firms that never pay CAFE penalties the penalty is not a ceiling.
   The strict lower bound remains zero.

3. Stacking (Trap 3). Every row is a price of TRADED credits, itself an upper
   bound on industry-average marginal compliance cost. Rows A and B stack a
   second upper bound on top of that one.

Independent cross-checks: Rivian and Lucid (seller side, essentially U.S.
only), FCA's disclosed purchase commitments (buyer side), and a calibration of
kappa from Tesla's 2022 repricing of previously sold credits.

Inputs: data/interim/ (credit_revenue, ghg_net_trades_by_vintage,
tesla_cafe_transfers, cafe_penalty_ceiling, ghg_positions) and
data/carb_credit_transfers.xlsx.
Writes data/processed/ghg_price_*.csv and output/tables/tab_ghg_price_bounds.tex.
"""
import os

import openpyxl
import pandas as pd

INTERIM = "data/interim"
PROCESSED = "data/processed"
TABLES = "output/tables"
CARB = "data/carb_credit_transfers.xlsx"

# Documented EU pooling payments by FCA, the only EU receipts that can be
# dated. 2019: EUR 120M ("the cost of buying those credits was EUR 120 million
# this year", FCA via Gardner Business Media, 2019). 2020: "costs of credits
# in 2020 of around 300 million for Europe, most of which were Tesla" (FCA
# CFO, CNBC 2021-03-03). Row B takes half of the 2020 figure as Tesla's
# ("most" > half); row C takes all of it.
EURUSD = {2019: 1.1195, 2020: 1.1422}  # ECB annual average reference rates
EU_DOC_LO = {2019: 120 * EURUSD[2019], 2020: 150 * EURUSD[2020]}
EU_DOC_HI = {2019: 120 * EURUSD[2019], 2020: 300 * EURUSD[2020]}

CA_ZEV_PENALTY = 5000.0  # $/credit, H&SC 43211 via 13 CCR 1962.2
NONUS_SHARE_D = 0.25
KAPPAS = (0.25, 0.5, 1.0)
CAFE_PENALTY_STEP = 15 / 14  # MY2022+ penalty relative to MY2019-21

# FCA (buyer side). Q1 2019: multi-year non-cancellable agreements to buy
# regulatory credits "in various jurisdictions", total commitments EUR 1.8bn,
# for compliance years through 2023 (6-K, Q1 2019). Remaining commitments
# EUR 0.4bn at 31 Dec 2020 (20-F FY2020); the 2019 step-down to EUR 1.2bn was
# partly "due to the CAFE civil fine rate" -- the U.S. contracts were indexed
# to the CAFE penalty.
FCA_COMMIT_EUR = 1800.0
FCA_REMAIN_2020_EUR = 400.0
FCA_EU_2019_20_EUR = 120.0 + 300.0
FCA_FX = 1.13

# Tesla, Q1 2022 10-Q: "changes in regulation which entitled us to additional
# consideration of $288 million in revenue for credits sold previously".
# NHTSA's final rule restoring the $14 CAFE penalty for MY2019-2021 (from the
# $5.50 freeze) issued the same quarter, and FCA's filings show U.S. credit
# contracts indexed to the penalty rate. Tesla does not name the regulation;
# the calibration below is conditional on that reading.
TSLA_REPRICING_MUSD = 288.0
PENALTY_OLD, PENALTY_NEW = 5.50, 14.0

WINDOWS = [
    # label, revenue years, lag
    ("EV era (central)", range(2019, 2025), 1),
    ("EV era, lag 0", range(2018, 2024), 0),
    ("2019-21 sales", range(2019, 2022), 1),
    ("2022-24 sales", range(2022, 2025), 1),
    ("Pre-EV era", range(2016, 2019), 1),
    ("Pre-EV era, lag 0", range(2016, 2019), 0),
]


def ca_zev_transfers(transferor):
    """California ZEV credits transferred out, by CARB report year.

    The workbook stacks one block per year: a year row, a header row naming
    the transferees, then one row per (vehicle type, transferor).
    """
    ws = openpyxl.load_workbook(CARB, data_only=True)["Sheet1"]
    out, year = {}, None
    for r in ws.iter_rows(values_only=True):
        if isinstance(r[0], int) and r[1] is None:
            year = r[0]
            out.setdefault(year, 0)
        elif r[1] == transferor:
            out[year] += sum(v for v in r[2:] if isinstance(v, (int, float)))
    return out


def tesla_tonnes():
    nt = pd.read_csv(os.path.join(INTERIM, "ghg_net_trades_by_vintage.csv"))
    t = nt[nt.manufacturer == "Tesla"].set_index("credit_vintage_my")
    assert (t.net_traded_tonnes <= 0).all(), "Tesla is a pure seller"
    return (-t.net_traded_tonnes).to_dict()


def tesla_cafe_ceiling_value():
    """Value of Tesla's transferred CAFE gallons at the penalty ceiling, by vintage.

    MY2012-2021 from the PIC. MY2022-2023 are extrapolated (the PIC ends at
    MY2021): MY2021 gallons transferred per vehicle, by fleet, times EPA
    production. Ceiling = MY2021 ceiling scaled to the $15 penalty.
    """
    tr = pd.read_csv(os.path.join(INTERIM, "tesla_cafe_transfers.csv"))
    ce = pd.read_csv(os.path.join(INTERIM, "cafe_penalty_ceiling.csv"))
    ce["w"] = ce.ceiling_usd_per_gallon * ce.deficit_gallons
    g = ce.groupby("model_year")
    ceil = pd.DataFrame({
        "wtd": g.w.sum() / g.deficit_gallons.sum(),
        "max": g.ceiling_usd_per_gallon.max(),
    })
    gal = tr.groupby("model_year").gallons_transferred.sum()

    pos = pd.read_csv(os.path.join(INTERIM, "ghg_positions.csv"))
    prod = (pos[pos.manufacturer == "Tesla"]
            .groupby(["model_year", "fleet_category"]).production.sum().unstack())
    per_veh = (tr[tr.model_year == 2021].set_index("fleet")
               .eval("gallons_transferred / production"))
    for my in (2022, 2023):
        gal[my] = (prod.loc[my, "Car"] * per_veh["DP"]
                   + prod.loc[my, "Truck"] * per_veh["LT"])
        ceil.loc[my] = ceil.loc[2021] * CAFE_PENALTY_STEP
    out = pd.DataFrame({"gallons": gal}).join(ceil)
    out["value_wtd_musd"] = out.gallons * out.wtd / 1e6
    out["value_max_musd"] = out.gallons * out["max"] / 1e6
    out["extrapolated"] = out.index > 2021
    return out


def tesla_components():
    """Per revenue year: total, and each non-GHG component under rows A-D."""
    rev = pd.read_csv(os.path.join(INTERIM, "credit_revenue.csv"))
    rev = rev[rev.manufacturer == "Tesla"].set_index("fiscal_year")
    zev_ca = ca_zev_transfers("Tesla")
    # CARB's 2022 block is absent from the workbook. Fill with the larger
    # neighbour so row C over- rather than under-deducts.
    zev_ca.setdefault(2022, max(zev_ca.get(2021, 0), zev_ca.get(2023, 0)))
    c = pd.DataFrame(index=rev.index)
    c["total"] = rev.total_regulatory_credit_revenue_musd
    c["zev_disclosed"] = rev.zev_revenue_musd.fillna(0)
    c["zev_ceiling"] = [
        rev.zev_revenue_musd[y] if pd.notna(rev.zev_revenue_musd[y])
        else zev_ca.get(y, 0) * CA_ZEV_PENALTY / 1e6
        for y in c.index
    ]
    c["eu_doc_lo"] = pd.Series(EU_DOC_LO).reindex(c.index).fillna(0)
    c["eu_doc_hi"] = pd.Series(EU_DOC_HI).reindex(c.index).fillna(0)
    c["nonus_extra"] = [NONUS_SHARE_D * c.total[y] if y >= 2021 else 0
                        for y in c.index]
    return c


def window_estimate(comp, tonnes, cafe, years, lag, kappas=KAPPAS):
    years = [y for y in years if y in comp.index]
    vint = [y - lag for y in years]
    assert all(v in tonnes for v in vint), f"missing vintage in {vint}"
    w = comp.loc[years].sum()
    y = sum(tonnes[v] for v in vint)
    cafe_wtd = cafe.loc[vint, "value_wtd_musd"].sum()
    cafe_max = cafe.loc[vint, "value_max_musd"].sum()
    r = {
        "revenue_years": f"{years[0]}-{years[-1]}",
        "vintages": f"{vint[0]}-{vint[-1]}",
        "lag": lag,
        "revenue_musd": w.total,
        "tonnes_mt": y / 1e6,
        "cafe_ceiling_musd": cafe_wtd,
        "cafe_extrapolated": bool(cafe.loc[vint, "extrapolated"].any()),
    }
    A = w.total - w.zev_disclosed
    B = A - w.eu_doc_lo
    base = w.total - w.zev_ceiling - w.eu_doc_hi
    est = {"A": A, "B": B}
    for k in kappas:
        est[f"C{k:g}"] = base - k * cafe_wtd
    est["D"] = base - 0.5 * cafe_wtd - w.nonus_extra
    # Every deficit fleet's ceiling at the single highest one: the extreme.
    est["C1_maxceiling"] = base - cafe_max
    for k, v in est.items():
        r[f"p_{k}"] = max(v, 0) * 1e6 / y
    return r


def seller_check(firm, years, tonnes_lo, tonnes_hi):
    """Upper bound from a second seller: all its credit revenue over GHG tonnes.

    Only the upper bound is informative for these firms: at the penalty
    ceiling their CAFE gallons, or their CA ZEV transfers at $5,000/credit,
    alone would absorb nearly all of their revenue.
    """
    rev = pd.read_csv(os.path.join(INTERIM, "credit_revenue.csv"))
    R = rev[(rev.manufacturer == firm)
            & rev.fiscal_year.isin(years)].total_regulatory_credit_revenue_musd.sum()
    return {
        "source": f"{firm} (seller, U.S.)",
        "revenue_years": f"{years[0]}-{years[-1]}",
        "revenue_musd": R,
        "tonnes_lo_mt": tonnes_lo / 1e6,
        "tonnes_hi_mt": tonnes_hi / 1e6,
        "p_hi": R * 1e6 / tonnes_lo,
        "p_lo": R * 1e6 / tonnes_hi,
    }


def other_sellers():
    """Rivian and Lucid, over 2023-24 -- the years their vintages 2022-23 sold.

    Rivian's 2024 revenue is, per its MD&A, for MY2022-2023 credits. Its
    tonnes: the MY2022 net sale in EPA's compilation plus MY2023 -- at least
    the 1.97 Mt Ford reports buying (absent from EPA's snapshot), at most all
    Rivian earned for MY2023. Lucid: every tonne it had sold by EPA's snapshot.
    """
    nt = pd.read_csv(os.path.join(INTERIM, "ghg_net_trades_by_vintage.csv"))
    pos = pd.read_csv(os.path.join(INTERIM, "ghg_positions.csv"))
    sold = lambda m, v: -nt[(nt.manufacturer == m)
                            & nt.credit_vintage_my.isin(v)].net_traded_tonnes.sum()
    r_2022 = sold("Rivian", [2022])
    r_2023 = pos[(pos.manufacturer == "Rivian")
                 & (pos.model_year == 2023)].total_credits_tonnes.sum()
    rivian_to_ford = 1968396
    lucid = sold("Lucid", [2022, 2023])
    return [
        seller_check("Rivian", [2023, 2024], r_2022 + rivian_to_ford, r_2022 + r_2023),
        seller_check("Lucid", [2023, 2024], lucid, lucid),
    ]


def kappa_from_repricing(comp, tonnes, cafe):
    """Calibrate kappa from Tesla's $288M repricing in Q1 2022.

    If Tesla's CAFE contracts paid kappa x the penalty ceiling, restoring the
    penalty from $5.50 to $14 raises what is owed on every previously sold
    MY2019-2021 gallon by kappa x (8.50/14) x ceiling_14. Previously sold
    gallons: at most MY2019-2021, at least MY2019-2020 (MY2021 credits may not
    yet have been sold). Solving 288 = kappa x that sum gives kappa at the two
    ends. If only some contracts were indexed, the true kappa is HIGHER, so
    the implied GHG price is an upper bound under this reading.
    """
    step = (PENALTY_NEW - PENALTY_OLD) / PENALTY_NEW
    owed = cafe.gallons * cafe.wtd * step / 1e6  # $M per unit kappa
    k_lo = TSLA_REPRICING_MUSD / owed.loc[[2019, 2020, 2021]].sum()
    k_hi = TSLA_REPRICING_MUSD / owed.loc[[2019, 2020]].sum()
    rows = []
    for lbl, yrs, lag in WINDOWS[:4]:
        r = window_estimate(comp, tonnes, cafe, yrs, lag, kappas=(k_lo, k_hi))
        rows.append({"window": lbl, "kappa_lo": k_lo, "kappa_hi": k_hi,
                     "p_at_kappa_lo": r[f"p_C{k_lo:g}"], "p_at_kappa_hi": r[f"p_C{k_hi:g}"]})
    return pd.DataFrame(rows)


def fca_check():
    """Buyer-side cross-check from FCA's disclosed purchase commitments.

    Fulfilled 2019-2020 <= EUR 1.8bn committed - EUR 0.4bn remaining. U.S.
    spending is that less the documented EU payments (if the commitments
    include the EU pool) or all of it (if not). Tonnes: Stellantis' MY2018 and
    MY2019 purchases (trades of those vintages most plausibly executed in
    2019-20) and, at the other end, MY2018-2020. Conditional on no new
    agreements during 2020; CAFE purchases sit inside the numerator, so this
    is again an upper bound on the GHG price.
    """
    nt = pd.read_csv(os.path.join(INTERIM, "ghg_net_trades_by_vintage.csv"))
    s = nt[nt.manufacturer == "Stellantis"].set_index("credit_vintage_my").net_traded_tonnes
    spend_hi = (FCA_COMMIT_EUR - FCA_REMAIN_2020_EUR) * FCA_FX
    spend_lo = spend_hi - FCA_EU_2019_20_EUR * FCA_FX
    y_lo, y_hi = s[[2018, 2019]].sum(), s[[2018, 2019, 2020]].sum()
    return {
        "source": "FCA commitments (buyer)",
        "revenue_years": "2019-2020",
        "revenue_musd": spend_hi,
        "tonnes_lo_mt": y_lo / 1e6,
        "tonnes_hi_mt": y_hi / 1e6,
        "p_hi": spend_hi * 1e6 / y_lo,
        "p_lo": spend_lo * 1e6 / y_hi,
    }


def annual(comp, tonnes, cafe):
    rows = []
    for lag in (0, 1):
        for yr in range(2016, 2025):
            if yr - lag in tonnes:
                r = window_estimate(comp, tonnes, cafe, [yr], lag)
                rows.append({"revenue_year": yr, **{k: r[k] for k in
                             ("lag", "tonnes_mt", "revenue_musd", "p_A", "p_B", "p_C0.5")}})
    return pd.DataFrame(rows)


def latex(bounds, checks, kcal, path):
    fmt = lambda x: f"{x:,.0f}"
    kcols = [f"p_C{k:g}" for k in KAPPAS]
    n = 6 + len(kcols)
    lines = [
        r"\begin{tabular}{ll" + "r" * (n - 2) + "}",
        r"\toprule",
        r" & & & & \multicolumn{2}{c}{Upper bounds}"
        rf" & \multicolumn{{{len(kcols)}}}{{c}}{{CAFE at $\kappa\times$ ceiling}} \\",
        rf"\cmidrule(lr){{5-6}}\cmidrule(lr){{7-{n}}}",
        r"Window & Revenue yrs / vintages & Revenue (\$M) & Tonnes (Mt) & A & B & "
        + " & ".join(rf"$\kappa={k:g}$" for k in KAPPAS) + r" \\",
        r"\midrule",
        rf"\multicolumn{{{n}}}{{l}}{{\emph{{Tesla (seller)}}}} \\",
    ]
    for _, r in bounds.iterrows():
        dag = r"$^{\dagger}$" if r.cafe_extrapolated else ""
        lines.append(
            f"{r.window} & {r.revenue_years} / {r.vintages} & {fmt(r.revenue_musd)}"
            f" & {r.tonnes_mt:.1f} & {fmt(r.p_A)} & {fmt(r.p_B)} & "
            + " & ".join(f"{fmt(r[c])}{dag}" for c in kcols) + r" \\"
        )
    lines += [r"\midrule",
              rf"\multicolumn{{{n}}}{{l}}{{\emph{{Cross-checks (upper bounds)}}}} \\"]
    for c in checks:
        lines.append(
            f"{c['source']} & {c['revenue_years']} & {fmt(c['revenue_musd'])}"
            f" & {c['tonnes_lo_mt']:.1f}--{c['tonnes_hi_mt']:.1f}"
            f" & \\multicolumn{{2}}{{c}}{{{fmt(c['p_lo'])}--{fmt(c['p_hi'])}}}"
            + " &" * len(kcols) + r" \\"
        )
    ev = kcal.set_index("window").loc["EV era (central)"]
    lines.append(
        rf"Tesla 2022 repricing, $\kappa={ev.kappa_lo:.2f}$--${ev.kappa_hi:.2f}$"
        rf" & 2019-2024 / 2018-2023 & & & \multicolumn{{2}}{{c}}"
        rf"{{{fmt(ev.p_at_kappa_hi)}--{fmt(ev.p_at_kappa_lo)}}}"
        + " &" * len(kcols) + r" \\"
    )
    lines += [r"\bottomrule", r"\end{tabular}"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"  {path}")


def main():
    for d in (PROCESSED, TABLES):
        os.makedirs(d, exist_ok=True)
    tonnes = tesla_tonnes()
    cafe = tesla_cafe_ceiling_value()
    comp = tesla_components()

    bounds = pd.DataFrame(
        [{"window": lbl, **window_estimate(comp, tonnes, cafe, yrs, lag)}
         for lbl, yrs, lag in WINDOWS]
    )
    checks = other_sellers() + [fca_check()]
    kcal = kappa_from_repricing(comp, tonnes, cafe)

    print("writing GHG price estimates:")
    for df, name in [(bounds, "ghg_price_bounds.csv"),
                     (pd.DataFrame(checks), "ghg_price_crosschecks.csv"),
                     (kcal, "ghg_price_kappa_calibration.csv"),
                     (annual(comp, tonnes, cafe), "ghg_price_annual.csv"),
                     (cafe.reset_index(names="vintage"), "tesla_cafe_ceiling_value.csv"),
                     (comp.reset_index(names="revenue_year"), "tesla_revenue_components.csv")]:
        path = os.path.join(PROCESSED, name)
        df.to_csv(path, index=False)
        print(f"  {path}  ({len(df)} rows)")
    latex(bounds, checks, kcal, os.path.join(TABLES, "tab_ghg_price_bounds.tex"))

    pd.set_option("display.width", 200)
    print()
    print(bounds[["window", "vintages", "revenue_musd", "tonnes_mt", "cafe_ceiling_musd",
                  "p_A", "p_B", *[f"p_C{k:g}" for k in KAPPAS], "p_D", "p_C1_maxceiling"]]
          .round(1).to_string(index=False))
    print()
    print(pd.DataFrame(checks).round(1).to_string(index=False))
    print()
    print(kcal.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
