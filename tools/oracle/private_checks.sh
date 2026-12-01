#!/usr/bin/env bash
# Rebuild the private checks for a real list (Eric's): Scythebill's own output for it, in a
# private folder, for the tests marked `private`. Nothing derived from the list goes in the
# repository.
#
#   tools/oracle/private_checks.sh [list.bsxm] [out]
#
# list.bsxm defaults to $PIPIT_PRIVATE_BSXM, else ~/Projects/scythebill-birdlist/List-Eric.bsxm;
# out to ~/.cache/pipit-private. Needs tools/oracle/run.sh's work folder (Scythebill built,
# with its ui module: run run.sh once, or at least its build steps). At the end it prints
# the environment for the private tests:
#   PIPIT_PRIVATE_BSXM=... PIPIT_PRIVATE_EXPECTED=... (and the others) \
#       .venv/bin/python -m pytest -m private
set -euo pipefail
cd "$(dirname "$0")/../.."

LIST="$(realpath "${1:-${PIPIT_PRIVATE_BSXM:-$HOME/Projects/scythebill-birdlist/List-Eric.bsxm}}")"
OUT="${2:-$HOME/.cache/pipit-private}"
SCYTHEBILL="${PIPIT_SCYTHEBILL:-$HOME/Projects/scythebill-birdlist}"
WORK="${TMPDIR:-/tmp}/pipit-oracle"
PY=.venv/bin/python
FILES="$SCYTHEBILL/data/src/commonMain/composeResources/files"
AVILIST="$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml"
RESOURCES="$SCYTHEBILL/app/src/main/resources"
for needed in "$WORK/cp.txt" "$WORK/cp-ui.txt"; do
    [[ -e "$needed" ]] || { echo "no $needed: run tools/oracle/run.sh first" >&2; exit 1; }
done
PACK="$(ls "$WORK"/pack/pipit-pack-*.sqlite | sort -V | tail -1)"
CLASSPATH="$(cat "$WORK/cp.txt"):$WORK/src/model/target/classes"
UI_CLASSPATH="$WORK/oracle-classes:$(cat "$WORK/cp-ui.txt"):$WORK/src/model/target/classes"
UI_CLASSPATH="$UI_CLASSPATH:$WORK/src/ui/target/classes:$WORK/src/xml-parser/target/classes"
UI_CLASSPATH="$UI_CLASSPATH:$WORK/src/ui/src/main/resources:$WORK/src/model/src/main/resources"
export PATH="$WORK/bin:$PATH"

rm -rf "$OUT"
mkdir -p "$OUT"
chmod 700 "$OUT"
"$PY" -I tools/oracle/make_private_cases.py "$PACK" "$LIST" "$OUT"
mkdir -p "$WORK/oracle-classes"
javac -nowarn -d "$WORK/oracle-classes" -cp "$UI_CLASSPATH" tools/oracle/QueryOracle.java \
    tools/oracle/PrintOracle.java tools/oracle/StoredQueriesOracle.java tools/oracle/ImportOracle.java

echo "Scythebill's re-save of the list" >&2
java -cp "$CLASSPATH" tools/oracle/RoundTrip.java "$FILES/taxon.xml" "$AVILIST" "$RESOURCES" \
    "$LIST" "$OUT/expected.bsxm" >/dev/null 2>&1

print_oracle() {  # mode args...
    java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.panels.reports.PrintOracle \
        "$FILES/taxon.xml" "$AVILIST" "$RESOURCES" "$LIST" "$@" >/dev/null 2>"$OUT/$1.log"
}
for mode in print xlsx trip ebird csv; do
    echo "PrintOracle $mode" >&2
    print_oracle "$mode" "$OUT/$mode/cases.jsonl" "$OUT/$mode"
done
print_oracle checklists "$OUT/print/checklists.jsonl"

echo "Special reports" >&2
SPECIAL="$OUT/special"
for mode in family years timeline ticks lifers; do
    print_oracle "$mode" "$SPECIAL/$mode/cases.jsonl" "$SPECIAL/$mode"
done
java -cp "$UI_CLASSPATH:$RESOURCES" com.scythebill.birdlist.ui.panels.reports.PrintOracle \
    "$FILES/taxon.xml" "$AVILIST" "$RESOURCES" "$LIST" splits "$SPECIAL/splits/cases.jsonl" \
    "$SPECIAL/splits" >/dev/null 2>"$OUT/splits.log"
print_oracle status "$SPECIAL/status.jsonl"

echo "Stored queries" >&2
for ops in "$OUT"/stored/*.jsonl; do
    name="$(basename "$ops" .jsonl)"
    java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.panels.reports.StoredQueriesOracle \
        "$FILES/taxon.xml" "$AVILIST" "$RESOURCES" "$LIST" "$OUT/stored/$name.scythebill.bsxm" \
        "$ops" > "$OUT/stored/$name.restored.jsonl" 2>/dev/null
done

echo "Imports" >&2
"$PY" -I tools/oracle/my_data_from_list.py "$PACK" "$LIST" "$OUT/import/my_data.csv" >/dev/null
"$PY" -I tools/oracle/my_data_from_list.py "$PACK" "$LIST" "$OUT/import/life.csv" life >/dev/null
"$PY" -I tools/oracle/export_scythebill_csv.py "$PACK" "$LIST" "$OUT/import/scythebill.csv" \
    >/dev/null
cp "$OUT/ebird/everything.csv" "$OUT/import/record.csv"  # Scythebill's Save for eBird of it
mkdir -p "$OUT/import/out"
java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.imports.ImportOracle "$FILES/taxon.xml" \
    "$AVILIST" "$RESOURCES" tests/fixtures/bsxm/new_list.scythebill.bsxm "$OUT/import/cases.jsonl" "$OUT/import/out" \
    >/dev/null 2>"$OUT/import.log" || true

cat <<EOF

Done. Run the private tests with:
PIPIT_PRIVATE_BSXM="$LIST" PIPIT_PRIVATE_EXPECTED="$OUT/expected.bsxm" \\
PIPIT_PRIVATE_PRINT="$OUT/print" PIPIT_PRIVATE_XLSX="$OUT/xlsx" PIPIT_PRIVATE_TRIP="$OUT/trip" \\
PIPIT_PRIVATE_EBIRD="$OUT/ebird" PIPIT_PRIVATE_CSV="$OUT/csv" PIPIT_PRIVATE_STORED="$OUT/stored" \\
PIPIT_PRIVATE_IMPORT="$OUT/import" PIPIT_PRIVATE_SPECIAL="$OUT/special" \\
.venv/bin/python -m pytest -m private
EOF
