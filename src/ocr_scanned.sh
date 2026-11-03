#!/bin/sh
# OCR the image-only PDFs in the second EPA FOIA production.
#
# Six of the 85 files carry no text layer. macOS Vision handles them; no
# third-party OCR is needed. Language correction is disabled in ocr.swift --
# these are financial tables and autocorrect mangles digits.
#
#   sh src/ocr_scanned.sh          # writes data/interim/ocr/*.txt
#
# The three .doc files are converted with textutil in the same pass.
set -e
RAW=data/epa_foia_update
OUT=data/interim/ocr
BIN="${TMPDIR:-/tmp}/ocr_vision"
mkdir -p "$OUT"
swiftc -O -o "$BIN" src/ocr.swift

for f in \
  "130675 11-12-13 EPA GHG and CAFE Final Report (12MY)" \
  "2013 Model Year Report_Lotus Cars Ltd" \
  "2013MY Annual Part 86 Report_v2" \
  "2014 MY Annual Part 86 Report_Lotus Cars Ltd" \
  "2015MY Annual Part 86 Report_Lotus Cars Ltd" \
  "HG142a 2017 Final CAFE import car public updated credits"
do
  "$BIN" "$RAW/$f.pdf" > "$OUT/$f.txt"
  echo "  $OUT/$f.txt"
done

for f in "$RAW"/*.doc; do
  b=$(basename "$f" .doc)
  textutil -convert txt -stdout "$f" > "$OUT/$b.txt"
  echo "  $OUT/$b.txt"
done
