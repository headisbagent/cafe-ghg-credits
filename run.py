"""Run the pipeline from the project root, stage by stage.

    python run.py                      # analysis + figures (from data/interim)
    python run.py extract              # rebuild data/interim from the raw FOIA files
    python run.py extract analysis figures

The OCR step for the six image-only FOIA PDFs is macOS-only and run on its
own (sh src/ocr_scanned.sh); its text output is not read by later stages.
"""
import subprocess
import sys

STAGES = {
    "extract": ["src/extract_epa.py", "src/extract_foia_update.py"],
    "analysis": ["src/revenue.py", "src/cafe_public.py", "src/identification.py",
                 "src/ghg_prices.py", "src/welfare.py"],
    "figures": ["-m", "viz"],
}


def run(stage):
    steps = STAGES[stage]
    cmds = [[sys.executable, *steps]] if steps[0] == "-m" else [[sys.executable, p] for p in steps]
    for cmd in cmds:
        print(f"\n$ {' '.join(cmd[1:])}", flush=True)
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    for stage in sys.argv[1:] or ["analysis", "figures"]:
        if stage not in STAGES:
            sys.exit(f"unknown stage {stage!r}; choose from {', '.join(STAGES)}")
        run(stage)
