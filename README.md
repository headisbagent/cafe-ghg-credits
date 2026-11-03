# Vehicle GHG and CAFE credit trading

Code for an empirical estimate of the value of compliance-credit trading under
the U.S. light-duty GHG (EPA, 40 CFR Part 86) and CAFE (NHTSA, 49 CFR Part 536)
programs.

- **Phase 1** recovers credit prices from disclosed revenues and traded
  quantities, as bounds.
- **Phase 2** turns those bounds into a range of welfare and per-vehicle
  affordability effects, relative to a world without inter-manufacturer
  trading.

This repository holds code only. Data, manuscript drafts and generated outputs
live alongside it in the project folder and are excluded by `.gitignore`.

## Layout

| Path | What it does |
|---|---|
| `src/extract_epa.py` | EPA FOIA workbook → positions, balances, net trades by vintage, expiries |
| `src/extract_foia_update.py` | Manufacturer end-of-year reports → the 19 transactions disclosed with named counterparties |
| `src/ocr.swift`, `src/ocr_scanned.sh` | macOS Vision OCR for six image-only FOIA PDFs |
| `src/revenue.py` | SEC-sourced credit revenue (Tesla, Rivian, Lucid) and buyer purchase disclosures (FCA/Stellantis, GM, Ford), each row with its filing URL |
| `src/cafe_public.py` | Public NHTSA CAFE PIC data → positions in gallons, Tesla's CAFE transfers, penalty-implied price ceilings |
| `src/identification.py` | Sharp (Fréchet–Hoeffding) bounds on bilateral flows; `--lp` re-solves every cell as a linear program |
| `src/ghg_prices.py` | Phase 1: GHG price bounds, CAFE-share (κ) scenarios, cross-checks |
| `src/welfare.py` | Phase 2: gains from trade, emissions offset, per-vehicle magnitudes |
| `viz/` | Figures. Reads analysis outputs only; computes no estimates |
| `run.py` | Runs the stages in order |

## Running

From the project root:

```sh
pip install -r requirements.txt
python run.py                   # analysis + figures, starting from data/interim
python run.py extract           # first rebuild data/interim from the raw FOIA files
python -m viz price_bounds      # a single figure
```

Every script resolves paths relative to the project root.

## Data expected (not in the repository)

| Path | Contents |
|---|---|
| `data/epa/` | First EPA FOIA production: aggregate workbook (`.xlsm`) and redacted tab PDFs |
| `data/epa_foia_update/` | Second EPA FOIA production: manufacturer end-of-model-year reports |
| `data/tesla_sec_data.xlsx` | Tesla 10-K revenue lines, 2016–2024 |
| `data/cafe_credits.xlsx` | NHTSA CAFE PIC extract, MY2007–2021 |
| `data/carb_credit_transfers.xlsx` | CARB ZEV credit transfers by year |

Outputs are written to `data/interim/`, `data/processed/`, `output/tables/`
(booktabs LaTeX) and `output/figures/` (PDF and PNG).

## Conventions

- Credits are denominated in the conserved physical unit: tonnes CO₂ for GHG,
  policy gallons for CAFE. Never mpg.
- Quantities are *program* tonnes and *policy* gallons, meaning regulatory
  VMT and compliance values, not real-world use.
- Credit balances are never differenced to infer trades. The one exception is
  documented in `cafe_public.py`: a seller with no deficit fleet and no
  possible expiry.
- Raw source files are never edited.
