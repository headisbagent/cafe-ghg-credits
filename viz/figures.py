"""Paper figures, one function each. Reads data/processed and data/interim.

    python -m viz                 # every figure
    python -m viz price_bounds    # one or more by name

Writes output/figures/<name>.pdf and .png. Nothing here computes an estimate:
if a number on a figure is not in an analysis output, it belongs in src/.
"""
import os

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from viz import style as s

PROCESSED = "data/processed"
INTERIM = "data/interim"


def read(name, where=PROCESSED):
    return pd.read_csv(os.path.join(where, name))


def price_bounds():
    """Identified set, scenarios and cross-checks for the GHG price, $/tonne."""
    b = read("ghg_price_bounds.csv").set_index("window")
    x = read("ghg_price_crosschecks.csv").set_index("source")
    k = read("ghg_price_kappa_calibration.csv").set_index("window")

    tesla = [
        ("EV era (central)", "EV era: 2019-24 sales"),
        ("EV era, lag 0", "EV era, same-year pairing"),
        ("2019-21 sales", "2019-21 sales"),
        ("2022-24 sales", "2022-24 sales"),
        ("Pre-EV era", "Pre-EV era: 2016-18 sales"),
        ("Pre-EV era, lag 0", "Pre-EV era, same-year pairing"),
    ]
    other = [
        ("FCA commitments (buyer)", "FCA purchase commitments, 2019-20"),
        ("Lucid (seller, U.S.)", "Lucid revenue, 2023-24"),
        ("Rivian (seller, U.S.)", "Rivian revenue, 2023-24"),
    ]
    n = len(tesla) + len(other) + 1
    fig, ax = plt.subplots(figsize=(s.FULL, 3.9))
    ax.grid(axis="y", visible=False)
    y = n - 1
    labels = []
    for key, lbl in tesla:
        r = b.loc[key]
        ax.plot([0, r.p_A], [y, y], color=s.OTHER, lw=1, zorder=1)
        ax.plot([r.p_C1, r["p_C0.25"]], [y, y], color=s.BLUE, lw=5,
                solid_capstyle="butt", alpha=0.45, zorder=2)
        ax.plot([r.p_A, r.p_A], [y - 0.22, y + 0.22], color=s.INK_2, lw=1, zorder=3)
        s.dot(ax, r.p_B, y, s.BLUE)
        labels.append((y, lbl))
        y -= 1
    ev = k.loc["EV era (central)"]
    ax.plot([ev.p_at_kappa_hi, ev.p_at_kappa_lo], [y, y], color=s.BLUE, lw=5,
            solid_capstyle="butt", zorder=2)
    labels.append((y, rf"EV era, $\kappa$ from 2022 repricing ({ev.kappa_lo:.2f}-{ev.kappa_hi:.2f})"))
    y -= 1
    for key, lbl in other:
        r = x.loc[key]
        ax.plot([0, r.p_hi], [y, y], color=s.OTHER, lw=1, zorder=1)
        ax.plot([r.p_lo, r.p_hi], [y, y], color=s.ORANGE, lw=2, zorder=2)
        for e in (r.p_lo, r.p_hi):
            ax.plot([e, e], [y - 0.18, y + 0.18], color=s.ORANGE, lw=1.5, zorder=2)
        labels.append((y, lbl))
        y -= 1
    ax.axhline(len(other) - 0.5, color=s.GRID, lw=0.6)
    ax.set_yticks([p for p, _ in labels], [t for _, t in labels])
    ax.set_xlim(0, 125)
    ax.set_ylim(-0.7, n - 0.3)
    ax.set_xlabel(r"\$ per tonne CO$_2$ (nominal)")
    ax.set_title("GHG credit price: bounds, CAFE-share scenarios and cross-checks")

    from matplotlib.lines import Line2D
    handles = [
        Line2D([], [], color=s.OTHER, lw=1, label="Identified set (0 to bound A)"),
        Line2D([], [], color=s.INK_2, lw=0, marker="|", markersize=8, label="Bound A: all revenue"),
        Line2D([], [], color=s.BLUE, lw=0, marker="o", markeredgecolor=s.SURFACE,
               label="Bound B: less documented EU"),
        Line2D([], [], color=s.BLUE, lw=5, alpha=0.45, label=r"CAFE at $\kappa$ = 1/4 to 1 of penalty"),
        Line2D([], [], color=s.ORANGE, lw=2, label="Upper-bound range, other source"),
    ]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.35, -0.13),
              ncol=3, fontsize=7.5)
    s.save(fig, "price_bounds")


def price_annual():
    """Single-year revenue/tonne ratios: why the estimator pools years."""
    a = read("ghg_price_annual.csv")
    b = read("ghg_price_bounds.csv").set_index("window")
    fig, ax = plt.subplots(figsize=(s.HALF + 0.6, 2.6))
    for lag, color, lbl in [(1, s.BLUE, "vintage t-1"), (0, s.ORANGE, "vintage t")]:
        d = a[a.lag == lag]
        ax.plot(d.revenue_year, d.p_A, color=color, solid_capstyle="round", label=lbl)
        s.dot(ax, d.revenue_year, d.p_A, color)
        ax.annotate(lbl, (d.revenue_year.iloc[-1], d.p_A.iloc[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=7.5, color=s.INK_2)
    pooled = b.loc["EV era (central)"].p_A
    ax.axhline(pooled, color=s.MUTED, lw=0.8, zorder=0)
    ax.annotate(f"2019-24 pooled: ${pooled:.0f}", (2016, pooled), xytext=(0, 4),
                textcoords="offset points", fontsize=7.5, color=s.INK_2)
    ax.set_xlim(2015.6, 2025.6)
    ax.set_ylim(0, None)
    ax.set_ylabel(r"Bound A, \$ per tonne")
    ax.set_title("Single-year ratios: revenue in t over tonnes of ...")
    ax.legend(loc="upper left", fontsize=7.5)
    s.save(fig, "price_annual")


def market_structure():
    """Who supplied and who bought, by credit vintage."""
    m = read("ghg_margins_by_vintage.csv")
    fig, axes = plt.subplots(1, 2, figsize=(s.FULL, 2.7), sharey=True)
    panels = [("seller", "Tesla", s.BLUE, "Supply: tonnes sold", "Other sellers"),
              ("buyer", "Stellantis", s.ORANGE, "Demand: tonnes bought", "Other buyers")]
    for ax, (side, firm, color, title, rest) in zip(axes, panels):
        d = m[m.side == side].assign(
            who=lambda t: np.where(t.manufacturer == firm, firm, rest))
        p = d.pivot_table(index="vintage", columns="who", values="tonnes",
                          aggfunc="sum").fillna(0) / 1e6
        ax.bar(p.index, p[firm], width=0.62, color=color, edgecolor=s.SURFACE,
               linewidth=1, label=firm, zorder=2)
        ax.bar(p.index, p[rest], bottom=p[firm], width=0.62, color=s.OTHER,
               edgecolor=s.SURFACE, linewidth=1, label=rest, zorder=2)
        ax.grid(axis="x", visible=False)
        ax.set_title(title)
        ax.set_xticks(p.index[::2])
        ax.legend(loc="upper left", fontsize=7.5)
    axes[0].set_ylabel("Mt CO$_2$, by credit vintage")
    s.save(fig, "market_structure")


def identification():
    """Share of turnover attributable to a named pair, before/after disclosures."""
    d = read("ghg_identification_by_vintage.csv")
    fig, ax = plt.subplots(figsize=(s.FULL, 2.5))
    ax.grid(axis="x", visible=False)
    for _, r in d.iterrows():
        if r.gamma_mercedes_ford > r.gamma_margins:
            ax.plot([r.vintage] * 2, [100 * r.gamma_margins, 100 * r.gamma_mercedes_ford],
                    color=s.BASELINE, lw=1.5, zorder=1)
    s.dot(ax, d.vintage, 100 * d.gamma_margins, s.BLUE_LIGHT, label="Released margins only")
    s.dot(ax, d.vintage, 100 * d.gamma_mercedes_ford, s.BLUE_DARK,
          label="With disclosed transactions")
    tot = d[["gross_tonnes", "G_margins", "G_mercedes_ford"]].sum()
    ax.set_title(f"Turnover attributable to a named buyer-seller pair: "
                 f"{100 * tot.G_margins / tot.gross_tonnes:.1f}% from margins, "
                 f"{100 * tot.G_mercedes_ford / tot.gross_tonnes:.1f}% with disclosures")
    ax.set_ylim(-4, 104)
    ax.set_ylabel(r"$\gamma^v$, % of vintage turnover")
    ax.set_xticks(d.vintage)
    ax.legend(loc="lower right", fontsize=7.5)
    s.save(fig, "identification")


def welfare():
    """Floor / central / high, per era; net rows subtract the extra emissions."""
    w = read("welfare_scenarios.csv")
    cases = {"floor": ("low", 1.0), "central": ("mid", 1.5), "high": ("high", 2.0)}
    rows = [("transfer_busd", "Payments, buyers to sellers"),
            ("gft_busd", "Compliance-cost savings"),
            ("net_busd_scc51", "Net of extra CO$_2$ at \\$51/t"),
            ("net_busd_scc190", "Net of extra CO$_2$ at \\$190/t")]
    eras = list(dict.fromkeys(w.era))
    fig, axes = plt.subplots(1, len(eras), figsize=(s.FULL, 2.4), sharex=True, sharey=True)
    for ax, era in zip(axes, eras):
        e = w[w.era == era]
        pick = {c: e[(e.price_case == p) & (e.psi_B == psi)].iloc[0]
                for c, (p, psi) in cases.items()}
        ax.grid(axis="y", visible=False)
        ax.axvline(0, color=s.MUTED, lw=0.8, zorder=1)
        for i, (col, _) in enumerate(rows):
            y = len(rows) - 1 - i
            ax.plot([pick["floor"][col], pick["high"][col]], [y, y], color=s.BLUE,
                    lw=5, alpha=0.35, solid_capstyle="butt", zorder=2)
            s.dot(ax, pick["central"][col], y, s.BLUE)
        r = pick["central"]
        ax.set_title(f"{era}: {r.tonnes_mt:.0f} Mt traded")
        ax.set_xlabel("$ billion (nominal)")
    axes[0].set_yticks(range(len(rows)), [t for _, t in rows][::-1])
    from matplotlib.lines import Line2D
    axes[-1].legend(handles=[
        Line2D([], [], color=s.BLUE, lw=5, alpha=0.35, label="Floor to high case"),
        Line2D([], [], color=s.BLUE, lw=0, marker="o", markeredgecolor=s.SURFACE,
               label="Central case")], loc="upper left", fontsize=7.5)
    s.save(fig, "welfare")


def affordability():
    """Credit outlay (buyers) and revenue (EV makers) per vehicle, MY2018-23."""
    b = read("affordability_buyers.csv").head(8)
    sl = read("affordability_sellers.csv")
    sl = sl[sl.manufacturer.isin(["Tesla", "Lucid", "Rivian"])]
    fig, axes = plt.subplots(1, 2, figsize=(s.FULL, 2.6),
                             gridspec_kw={"width_ratios": [1.15, 1]})
    for ax, d, title in [(axes[0], b, "Net buyers: credit outlay per vehicle"),
                         (axes[1], sl, "EV makers: GHG credit revenue per vehicle")]:
        d = d.iloc[::-1]
        ys = np.arange(len(d))
        ax.grid(axis="y", visible=False)
        ax.hlines(ys, d.usd_per_vehicle_low, d.usd_per_vehicle_high, color=s.BLUE,
                  lw=5, alpha=0.35, zorder=2)
        s.dot(ax, d.usd_per_vehicle_mid, ys, s.BLUE)
        ax.set_yticks(ys, d.manufacturer)
        ax.set_xlim(0, None)
        ax.set_title(title)
        ax.set_xlabel("$ per vehicle (low-high price, dot = mid)")
    s.save(fig, "affordability")


def cafe_supply():
    """Tesla's CAFE transfers against the industry's CAFE deficit, in gallons."""
    p = read("cafe_pic_positions.csv", INTERIM)
    t = read("tesla_cafe_transfers.csv", INTERIM)
    yrs = list(range(2016, 2022))
    deficit = (-p[p.sigma_gallons < 0].groupby("model_year").sigma_gallons.sum()).reindex(yrs) / 1e9
    tesla = t.groupby("model_year").gallons_transferred.sum().reindex(yrs) / 1e9
    fig, ax = plt.subplots(figsize=(s.HALF + 0.6, 2.6))
    ax.grid(axis="x", visible=False)
    w = 0.36
    ax.bar(np.array(yrs) - w / 2, deficit, w, color=s.OTHER, edgecolor=s.SURFACE,
           label="Industry CAFE deficit", zorder=2)
    ax.bar(np.array(yrs) + w / 2, tesla, w, color=s.BLUE, edgecolor=s.SURFACE,
           label="Tesla CAFE transfers", zorder=2)
    for yr in (2018, 2021):
        ax.annotate(f"{tesla[yr] / deficit[yr]:.0%}", (yr + w / 2, tesla[yr]),
                    xytext=(0, 3), textcoords="offset points", ha="center",
                    fontsize=7.5, color=s.INK_2)
    ax.set_ylim(0, 5.6)
    ax.set_ylabel("Billion policy gallons")
    ax.set_title("CAFE: Tesla supply vs. industry deficit")
    ax.legend(loc="upper left", ncol=2, fontsize=7.5)
    s.save(fig, "cafe_supply")


FIGURES = {f.__name__: f for f in (price_bounds, price_annual, market_structure,
                                   identification, welfare, affordability, cafe_supply)}


def main(names=()):
    s.apply()
    print("writing figures:")
    for name in names or FIGURES:
        FIGURES[name]()
