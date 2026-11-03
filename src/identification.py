"""Sharp bounds on bilateral GHG credit flows (manuscript appendix, Props. 1-2).

EPA released each manufacturer's NET traded tonnes by credit vintage; the
transaction tab was withheld. Per vintage, the bilateral flow matrix X is
set-identified on the transportation polytope with those margins, and each
cell's identified interval is the Frechet-Hoeffding pair

    lower = max(0, a_i + b_j - Y),   upper = min(a_i, b_j).

G = sum of lower bounds is the tonnage attributable to a named pair under
every feasible allocation; gamma = G / Y.

Disclosed transactions enter as known columns: when a buyer's disclosed
purchases reconcile exactly to its net position in a vintage, its column is
fixed, netted off the sellers' margins, and the bounds are recomputed on the
residual problem. Two buyers qualify: Mercedes (vintages 2010-2013) and Ford
(vintage 2023, whose Tesla purchase equals its EPA net position; its Rivian
purchase post-dates EPA's snapshot and is not in the margins).

    python src/identification.py          # closed form
    python src/identification.py --lp     # also solve every cell's LP pair

Inputs: data/interim/ghg_net_trades_by_vintage.csv,
ghg_transactions_disclosed.csv. Writes data/processed/ghg_identification_*.csv
and output/tables/tab_ident_vintage.tex.
"""
import os
import sys

import pandas as pd

INTERIM = "data/interim"
PROCESSED = "data/processed"
TABLES = "output/tables"

# Within-firm vintage reclassification, not a trade (see extract_epa.py).
VW_RECLASS = {("Volkswagen", 2009), ("Volkswagen", 2011)}
DISCLOSING_BUYERS = ("Mercedes", "Ford")


def margins():
    nt = pd.read_csv(os.path.join(INTERIM, "ghg_net_trades_by_vintage.csv"))
    keep = [(m, v) not in VW_RECLASS for m, v in zip(nt.manufacturer, nt.credit_vintage_my)]
    out = {}
    for v, g in nt[keep].groupby("credit_vintage_my"):
        a = {m: -n for m, n in zip(g.manufacturer, g.net_traded_tonnes) if n < 0}
        b = {m: n for m, n in zip(g.manufacturer, g.net_traded_tonnes) if n > 0}
        if a:
            assert sum(a.values()) == sum(b.values()), f"vintage {v} fails to clear"
            out[v] = (a, b)
    return out


def known_columns(margins_v, vintage):
    """Disclosed buyer columns that reconcile exactly to the EPA margin."""
    tx = pd.read_csv(os.path.join(INTERIM, "ghg_transactions_disclosed.csv"))
    a, b = margins_v
    cols = {}
    for buyer in DISCLOSING_BUYERS:
        t = tx[(tx.buyer == buyer) & (tx.credit_vintage_my == vintage)]
        # Keep only counterparties that are sellers in EPA's margins; a trade
        # absent from the snapshot (Rivian -> Ford) cannot be imposed on it.
        flows = t[t.seller.isin(a)].groupby("seller").quantity_tonnes.sum().to_dict()
        if flows and sum(flows.values()) == b.get(buyer):
            cols[buyer] = flows
    return cols


def frechet(a, b):
    Y = sum(a.values())
    return [{"seller": i, "buyer": j,
             "lower": max(0, ai + bj - Y), "upper": min(ai, bj)}
            for i, ai in a.items() for j, bj in b.items()]


def residual(a, b, cols):
    a, b = dict(a), dict(b)
    for buyer, flows in cols.items():
        for s, q in flows.items():
            assert a[s] >= q, f"{s} cannot have sold {q} to {buyer}"
            a[s] -= q
        del b[buyer]
    return {k: v for k, v in a.items() if v > 0}, b


def lp_bounds(a, b):
    """Solve min and max of every cell over the transportation polytope."""
    import numpy as np
    from scipy.optimize import linprog

    S, B = list(a), list(b)
    n = len(S) * len(B)
    A_eq, b_eq = [], []
    for i, s in enumerate(S):
        row = np.zeros(n); row[i * len(B):(i + 1) * len(B)] = 1
        A_eq.append(row); b_eq.append(a[s])
    for j, t in enumerate(B):
        row = np.zeros(n); row[j::len(B)] = 1
        A_eq.append(row); b_eq.append(b[t])
    out = {}
    for k in range(n):
        c = np.zeros(n); c[k] = 1
        lo = linprog(c, A_eq=A_eq, b_eq=b_eq, method="highs-ipm")
        hi = linprog(-c, A_eq=A_eq, b_eq=b_eq, method="highs-ipm")
        out[(S[k // len(B)], B[k % len(B)])] = (lo.fun, -hi.fun)
    return out


def main(check_lp=False):
    for d in (PROCESSED, TABLES):
        os.makedirs(d, exist_ok=True)
    by_v, cells, worst = [], [], 0.0
    for v, (a, b) in sorted(margins().items()):
        Y = sum(a.values())
        fc = frechet(a, b)
        G = sum(c["lower"] for c in fc)
        cells += [{"vintage": v, **c} for c in fc]
        if check_lp:
            lp = lp_bounds(a, b)
            for c in fc:
                lo, hi = lp[(c["seller"], c["buyer"])]
                worst = max(worst, abs(lo - c["lower"]), abs(hi - c["upper"]))
        row = {"vintage": v, "sellers": len(a), "buyers": len(b),
               "cells": len(a) * len(b), "gross_tonnes": Y,
               "G_margins": G, "gamma_margins": G / Y}
        # Impose disclosures cumulatively: Mercedes alone, then Mercedes + Ford.
        for label, buyers in [("mercedes", ("Mercedes",)), ("mercedes_ford", DISCLOSING_BUYERS)]:
            cols = {k: f for k, f in known_columns((a, b), v).items() if k in buyers}
            ra, rb = residual(a, b, cols)
            Gk = sum(sum(f.values()) for f in cols.values())
            Gk += sum(c["lower"] for c in frechet(ra, rb)) if ra and rb else 0
            row[f"G_{label}"] = Gk
            row[f"gamma_{label}"] = Gk / Y
        by_v.append(row)

    by_v, cells = pd.DataFrame(by_v), pd.DataFrame(cells)
    sides = pd.DataFrame(
        [{"vintage": v, "manufacturer": m, "side": side, "tonnes": t}
         for v, (a, b) in sorted(margins().items())
         for side, d in (("seller", a), ("buyer", b)) for m, t in d.items()]
    )
    print("writing identification tables:")
    for df, name in [(by_v, "ghg_identification_by_vintage.csv"),
                     (cells, "ghg_identification_cells.csv"),
                     (sides, "ghg_margins_by_vintage.csv")]:
        path = os.path.join(PROCESSED, name)
        df.to_csv(path, index=False)
        print(f"  {path}  ({len(df)} rows)")
    latex(by_v, os.path.join(TABLES, "tab_ident_vintage.tex"))

    tot = by_v[["gross_tonnes", "G_margins", "G_mercedes", "G_mercedes_ford"]].sum()
    print(f"\n  {len(cells)} cells; gamma: margins {tot.G_margins / tot.gross_tonnes:.1%}, "
          f"+Mercedes {tot.G_mercedes / tot.gross_tonnes:.1%}, "
          f"+Ford {tot.G_mercedes_ford / tot.gross_tonnes:.1%}")
    if check_lp:
        print(f"  largest |closed form - LP| over all cells: {worst:.3g} tonnes")


def latex(by_v, path):
    f = lambda x: f"{x / 1e6:.1f}"
    lines = [r"\begin{tabular}{lrrrrrrr}", r"\toprule",
             r"Vintage & $|\mathcal{S}^{v}|$ & $|\mathcal{B}^{v}|$ & Cells & $Y^{v}$ (Mt)"
             r" & $G^{v}$ (Mt) & $\gamma^{v}$ (\%) & $\gamma^{v}$, disclosed (\%) \\",
             r"\midrule"]
    for _, r in by_v.iterrows():
        lines.append(f"{r.vintage} & {r.sellers} & {r.buyers} & {r.cells} & {f(r.gross_tonnes)}"
                     f" & {f(r.G_margins)} & {100 * r.gamma_margins:.1f}"
                     f" & {100 * r.gamma_mercedes_ford:.1f} \\\\")
    t = by_v.sum(numeric_only=True)
    lines += [r"\midrule",
              f"All & & & {int(t.cells)} & {f(t.gross_tonnes)} & {f(t.G_margins)}"
              f" & {100 * t.G_margins / t.gross_tonnes:.1f}"
              f" & {100 * t.G_mercedes_ford / t.gross_tonnes:.1f} \\\\",
              r"\bottomrule", r"\end{tabular}"]
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"  {path}")


if __name__ == "__main__":
    main(check_lp="--lp" in sys.argv)
