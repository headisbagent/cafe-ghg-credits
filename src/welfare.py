"""Phase 2, preliminary: range of welfare and affordability effects of GHG trading.

Counterfactual (analysis plan Step 7): every manufacturer meets its own GHG
standard unaided; standards unchanged. Per tonne traded, write

    buyers' avoided compliance cost  = psi_B * p,  psi_B >= 1
    sellers' cost of the tonnes sold = psi_S * p,  0 <= psi_S <= 1

Both inequalities are revealed preference -- a buyer that bought at p could
not abate those tonnes for less than p; a seller that sold could produce them
for no more than p. Gains from trade are GFT = p * Y * (psi_B - psi_S).
With linear marginal abatement cost, psi_B = (1 + lambda) / 2 where lambda is
the buyers' autarky MAC relative to p; psi_S = 1/2 is a seller MAC rising
linearly from zero to p; psi_S = 0 is a pure byproduct -- credits an EV maker
generates selling the vehicles it would sell anyway.

The byproduct case changes what the counterfactual delivers. Without trade,
byproduct credits go unused while buyers still abate, so the no-trade world
has LOWER emissions, by theta * Y program tonnes (theta = byproduct share of
supply). At a fixed standard, trading is a cost saving bought with higher
emissions, and the net welfare effect depends on the value of the tonnes
(Trap 4 sits here: Tesla's multiplier tonnes are non-additional by
construction). phi converts program tonnes of foregone buyer abatement to
real-world tonnes (convention 3).

All money is nominal; nothing here is discounted.

Inputs: data/interim/ghg_net_trades_by_vintage.csv, ghg_positions.csv;
data/processed/ghg_price_bounds.csv (from ghg_prices.py).
Writes data/processed/welfare_*.csv, affordability_*.csv and output/tables/.
"""
import os

import pandas as pd

INTERIM = "data/interim"
PROCESSED = "data/processed"
TABLES = "output/tables"

# 40 CFR 86.1865 lifetime VMT for GHG credits
VMT = {"Car": 195264, "Truck": 225865}

ERAS = {
    # vintages, seller cost share psi_S, byproduct share theta
    "Pre-EV (2010-17)": (range(2010, 2018), 0.5, 0.5),
    "EV (2018-23)": (range(2018, 2024), 0.0, 1.0),
}
PSI_B = (1.0, 1.5, 2.0)  # lambda = 1, 2, 3
PHI = {"lo": 0.8, "mid": 1.0, "hi": 1.25}
SCC = (51.0, 190.0)  # IWG 2021 interim (3%), EPA 2023 (2%); $2020/t

# Volkswagen's -141,895 (MY2009) / +141,895 (MY2011) is a within-firm vintage
# reclassification, not a trade (see extract_epa.py); dropped from turnover.
VW_RECLASS = {("Volkswagen", 2009), ("Volkswagen", 2011)}


def price_anchors():
    """Low / mid / high price per era, read from the Phase 1 output.

    EV era: low = CAFE at its full penalty ceiling (kappa = 1), mid = kappa =
    1/2 (inside FCA's buyer-side 35-69 band), high = the assumption-free
    upper bound A. All central window (lag 1).
    Pre-EV era: Tesla is under 10% of supply, so its revenue prices these
    vintages only under the single-price assumption across sellers and years.
    low = lag-0 kappa = 1 (near zero -- consistent with ~100 Mt of early
    credits expiring unused); mid = lag-0 bound A; high = lag-1 bound A.
    """
    b = pd.read_csv(os.path.join(PROCESSED, "ghg_price_bounds.csv")).set_index("window")
    ev, pre0, pre1 = b.loc["EV era (central)"], b.loc["Pre-EV era, lag 0"], b.loc["Pre-EV era"]
    return {
        "EV (2018-23)": {"low": ev.p_C1, "mid": ev["p_C0.5"], "high": ev.p_A},
        "Pre-EV (2010-17)": {"low": pre0.p_C1, "mid": pre0.p_A, "high": pre1.p_A},
    }


def net_trades():
    nt = pd.read_csv(os.path.join(INTERIM, "ghg_net_trades_by_vintage.csv"))
    keep = [(m, v) not in VW_RECLASS for m, v in zip(nt.manufacturer, nt.credit_vintage_my)]
    return nt[keep]


def turnover(nt):
    """Gross tonnes traded per vintage: the buyer-side margin sum, Y^v."""
    y = nt[nt.net_traded_tonnes > 0].groupby("credit_vintage_my").net_traded_tonnes.sum()
    s = -nt[nt.net_traded_tonnes < 0].groupby("credit_vintage_my").net_traded_tonnes.sum()
    assert (y - s).abs().max() == 0, "a vintage fails to clear"
    return y


def production():
    pos = pd.read_csv(os.path.join(INTERIM, "ghg_positions.csv"))
    pos = pos[(pos.standards_category != "EARLY") & (pos.production > 0)].copy()
    pos["lifetime_vmt"] = pos.fleet_category.map(VMT)
    pos["co2_x_q"] = pos.fleet_avg_cree_gpm * pos.production
    pos["vmt_x_q"] = pos.lifetime_vmt * pos.production
    return pos


def scenarios(y_by_vintage, anchors):
    rows = []
    for era, (vints, psi_s, theta) in ERAS.items():
        Y = y_by_vintage.reindex(list(vints)).fillna(0).sum()
        for plabel, p in anchors[era].items():
            for psi_b in PSI_B:
                gft = p * Y * (psi_b - psi_s)
                r = {"era": era, "tonnes_mt": Y / 1e6, "price_case": plabel,
                     "price_usd_t": p, "psi_B": psi_b, "psi_S": psi_s,
                     "transfer_busd": p * Y / 1e9, "gft_busd": gft / 1e9}
                for k, phi in PHI.items():
                    r[f"extra_emissions_mt_{k}"] = theta * phi * Y / 1e6
                for scc in SCC:
                    r[f"net_busd_scc{scc:g}"] = (gft - scc * theta * PHI["mid"] * Y) / 1e9
                rows.append(r)
    return pd.DataFrame(rows)


def affordability(nt, pos, anchors):
    """Per-vehicle magnitudes, EV era (vintages and model years 2018-2023).

    Net buyers: credits bought per vehicle; the outlay at each price; and the
    autarky gap -- the extra fleet-average g/mi each would have had to cut to
    replace those purchases. Sellers: GHG revenue per vehicle sold, the
    implicit per-vehicle subsidy that trading delivers to EV buyers or makers.
    Incidence is not identified; figures are pre-pass-through magnitudes.
    """
    vints = ERAS["EV (2018-23)"][0]
    p = anchors["EV (2018-23)"]
    era = nt[nt.credit_vintage_my.isin(vints)].groupby("manufacturer").net_traded_tonnes.sum()
    q = pos[pos.model_year.isin(vints)].groupby("manufacturer")[
        ["production", "co2_x_q", "vmt_x_q"]].sum()
    df = q.join(era.rename("net_tonnes"), how="inner")
    df["tonnes_per_vehicle"] = df.net_tonnes.abs() / df.production
    for k, v in p.items():
        df[f"usd_per_vehicle_{k}"] = df.tonnes_per_vehicle * v
    df["autarky_gap_gpm"] = df.net_tonnes * 1e6 / df.vmt_x_q
    df["fleet_co2_gpm"] = df.co2_x_q / df.production
    df["autarky_gap_pct"] = 100 * df.autarky_gap_gpm / df.fleet_co2_gpm
    cols = ["production", "net_tonnes", "tonnes_per_vehicle",
            *[f"usd_per_vehicle_{k}" for k in p], "autarky_gap_gpm", "autarky_gap_pct"]
    buyers = df[df.net_tonnes > 0].sort_values("net_tonnes", ascending=False)[cols]
    sellers = df[df.net_tonnes < 0].sort_values("net_tonnes")[cols[:-2]]

    total_q = pos[pos.model_year.isin(vints)].production.sum()
    return buyers, sellers, total_q


def latex_welfare(sc, total_q_ev, path):
    """Floor / central / high cases per era, plus the emissions offset."""
    cases = [("Floor", "low", 1.0), ("Central", "mid", 1.5), ("High", "high", 2.0)]
    f = lambda x: f"{x:,.1f}".replace("-", "$-$")
    lines = [r"\begin{tabular}{llrrrrrr}", r"\toprule",
             r"Era & Case & \$/t & Transfer & Gains from trade"
             r" & \multicolumn{3}{c}{Net of extra emissions at SCC} \\",
             r"\cmidrule(lr){6-8}",
             r" & & & (\$bn) & (\$bn) & \$0 & \$51 & \$190 \\", r"\midrule"]
    for era in ERAS:
        e = sc[sc.era == era]
        Y = e.tonnes_mt.iloc[0]
        lines.append(rf"\multicolumn{{8}}{{l}}{{\emph{{{era}: {Y:.0f} Mt traded, "
                     rf"{e.extra_emissions_mt_mid.iloc[0]:.0f} Mt extra emissions "
                     r"($\phi=1$)}} \\")
        for name, pc, psi in cases:
            r = e[(e.price_case == pc) & (e.psi_B == psi)].iloc[0]
            lines.append(f" & {name} & {r.price_usd_t:.0f} & {f(r.transfer_busd)}"
                         f" & {f(r.gft_busd)} & {f(r.gft_busd)} & {f(r.net_busd_scc51)}"
                         f" & {f(r.net_busd_scc190)} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"  {path}")


def latex_afford(buyers, sellers, path, n=8):
    f0 = lambda x: f"{x:,.0f}"
    lines = [r"\begin{tabular}{lrrrrrr}", r"\toprule",
             r" & Credits & \multicolumn{3}{c}{\$ per vehicle at price case}"
             r" & \multicolumn{2}{c}{Autarky gap} \\",
             r"\cmidrule(lr){3-5}\cmidrule(lr){6-7}",
             r"Manufacturer & t/vehicle & Low & Mid & High & g/mi & \% \\",
             r"\midrule", r"\multicolumn{7}{l}{\emph{Net buyers (outlay)}} \\"]
    for m, r in buyers.head(n).iterrows():
        lines.append(f"{m} & {r.tonnes_per_vehicle:.1f} & {f0(r.usd_per_vehicle_low)}"
                     f" & {f0(r.usd_per_vehicle_mid)} & {f0(r.usd_per_vehicle_high)}"
                     f" & {r.autarky_gap_gpm:.1f} & {r.autarky_gap_pct:.1f} \\\\")
    lines.append(r"\multicolumn{7}{l}{\emph{Net sellers (revenue)}} \\")
    for m, r in sellers.head(4).iterrows():
        lines.append(f"{m} & {r.tonnes_per_vehicle:.1f} & {f0(r.usd_per_vehicle_low)}"
                     f" & {f0(r.usd_per_vehicle_mid)} & {f0(r.usd_per_vehicle_high)}"
                     r" & & \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"  {path}")


def main():
    for d in (PROCESSED, TABLES):
        os.makedirs(d, exist_ok=True)
    nt = net_trades()
    y = turnover(nt)
    anchors = price_anchors()
    pos = production()
    sc = scenarios(y, anchors)
    buyers, sellers, total_q_ev = affordability(nt, pos, anchors)

    print("writing welfare scenarios:")
    for df, name in [(sc, "welfare_scenarios.csv"),
                     (buyers.reset_index(), "affordability_buyers.csv"),
                     (sellers.reset_index(), "affordability_sellers.csv")]:
        path = os.path.join(PROCESSED, name)
        df.to_csv(path, index=False)
        print(f"  {path}  ({len(df)} rows)")
    latex_welfare(sc, total_q_ev, os.path.join(TABLES, "tab_welfare.tex"))
    latex_afford(buyers, sellers, os.path.join(TABLES, "tab_affordability.tex"))

    pd.set_option("display.width", 220)
    print("\nprice anchors ($/t):", {k: {c: round(v, 1) for c, v in d.items()}
                                     for k, d in anchors.items()})
    show = sc[["era", "tonnes_mt", "price_case", "price_usd_t", "psi_B", "transfer_busd",
               "gft_busd", "extra_emissions_mt_mid", "net_busd_scc51", "net_busd_scc190"]]
    print(show.round(1).to_string(index=False))
    ev = sc[(sc.era == "EV (2018-23)")]
    print(f"\nEV-era new vehicles (MY2018-23): {total_q_ev/1e6:.1f}M")
    for pc, psi in [("low", 1.0), ("mid", 1.5), ("high", 2.0)]:
        g = ev[(ev.price_case == pc) & (ev.psi_B == psi)].gft_busd.iloc[0]
        print(f"  GFT per new vehicle, {pc}/psi_B={psi}: ${g*1e9/total_q_ev:,.0f}")
    print("\nbuyers:\n", buyers.round(1).head(10).to_string())
    print("\nsellers:\n", sellers.round(1).to_string())


if __name__ == "__main__":
    main()
