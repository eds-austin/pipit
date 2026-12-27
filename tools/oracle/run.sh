#!/usr/bin/env bash
# Regenerate the Scythebill oracle fixtures (tests/fixtures/oracle) after a taxonomy update.
#
#   tools/oracle/run.sh [scythebill checkout] [work dir]
#
# Builds Scythebill's model module from a scratch copy of the checkout (the checkout itself
# is never modified, and the copy leaves out .git, the taxonomy archive and any .bsxm), runs
# Oracle.java against the bundled taxonomies, and summarizes the output into fixtures.
#
# Needs: a Java 17+ runtime with the jdk.compiler module, and network access the first time
# (Maven and Scythebill's dependencies are downloaded into the work dir, not ~/.m2).
set -euo pipefail
cd "$(dirname "$0")/../.."

SCYTHEBILL="${1:-$HOME/Projects/scythebill-birdlist}"
WORK="${2:-${TMPDIR:-/tmp}/pipit-oracle}"
MAVEN_VERSION=3.9.11
PY=.venv/bin/python
mkdir -p "$WORK/bin"

if [[ ! -x "$WORK/apache-maven-$MAVEN_VERSION/bin/mvn" ]]; then
    base="https://archive.apache.org/dist/maven/maven-3/$MAVEN_VERSION/binaries"
    curl -fsSL "$base/apache-maven-$MAVEN_VERSION-bin.tar.gz" -o "$WORK/maven.tgz"
    curl -fsSL "$base/apache-maven-$MAVEN_VERSION-bin.tar.gz.sha512" -o "$WORK/maven.sha512"
    (cd "$WORK" && echo "$(cut -d' ' -f1 maven.sha512)  maven.tgz" | sha512sum -c - && tar xzf maven.tgz)
fi

# A javac stand-in for JDK runtimes without the launcher binary (-J options go to the JVM).
cat > "$WORK/bin/javac" <<'EOF'
#!/bin/bash
jvm=(); args=()
for a in "$@"; do case "$a" in -J*) jvm+=("${a#-J}");; *) args+=("$a");; esac; done
exec java --add-modules ALL-SYSTEM "${jvm[@]}" -m jdk.compiler/com.sun.tools.javac.Main "${args[@]}"
EOF
chmod +x "$WORK/bin/javac"

rsync -a --delete --exclude /taxonomy --exclude /mobile --exclude /www --exclude /packaging \
    --exclude .git --exclude '*.bsxm' "$SCYTHEBILL/" "$WORK/src/"
# Runtime-only JDKs lack ct.sym (needed by --release) and newer javac warns more (-Werror).
sed -i -e 's#<release>[0-9]*</release>#<source>17</source><target>17</target>#' \
    -e 's#<arg>-Werror</arg>##' "$WORK/src/pom.xml"
# f2eac8416 doesn't compile: BirdTrackImporter, which nothing here uses, lacks a closing bracket.
# Only that exact mistake is mended, so this does nothing once Scythebill has fixed it.
"$PY" -I - "$WORK/src/ui/src/main/java/com/scythebill/birdlist/ui/imports/BirdTrackImporter.java" \
    <<'PYEOF'
import sys
from pathlib import Path
path = Path(sys.argv[1])
broken = "            latitudeExtractor,\n            longitudeExtractor));\n"
text = path.read_text(encoding="utf-8")
if text.count(broken) == 1 and "appendingLatitudeAndLongitude" in text:
    path.write_text(text.replace(broken, broken.replace("));", ")));")), encoding="utf-8")
PYEOF

export PATH="$WORK/bin:$PATH"
export JAVA_HOME="${JAVA_HOME:-$(dirname "$(dirname "$(readlink -f "$(command -v java)")")")}"
(cd "$WORK/src" && "$WORK/apache-maven-$MAVEN_VERSION/bin/mvn" -B -q \
    -Dmaven.repo.local="$WORK/m2" -pl model -am -DskipTests \
    compile dependency:build-classpath -Dmdep.outputFile="$WORK/cp.txt")
CLASSPATH="$(cat "$WORK/cp.txt"):$WORK/src/model/target/classes"
# The ui module too: for the harnesses compiled into its packages, and for Gson (the list's
# preferences, which EditVisit.java and ObserverOps.java write).
(cd "$WORK/src" && "$WORK/apache-maven-$MAVEN_VERSION/bin/mvn" -B -q \
    -Dmaven.repo.local="$WORK/m2" -pl ui -am -DskipTests \
    compile dependency:build-classpath -Dmdep.outputFile="$WORK/cp-ui.txt")
UI_CLASSPATH="$WORK/oracle-classes:$(cat "$WORK/cp-ui.txt"):$WORK/src/model/target/classes"
UI_CLASSPATH="$UI_CLASSPATH:$WORK/src/ui/target/classes:$WORK/src/xml-parser/target/classes"
UI_CLASSPATH="$UI_CLASSPATH:$WORK/src/ui/src/main/resources:$WORK/src/model/src/main/resources"
mkdir -p "$WORK/oracle-classes"

FIXTURES=tests/fixtures/oracle
rm -f "$WORK"/pack/pipit-pack-*.sqlite
"$PY" -m pipit_taxonomy.packbuild.cli --scythebill "$SCYTHEBILL" --out "$WORK/pack" \
    --revision 4 >/dev/null
PACK="$(ls "$WORK"/pack/pipit-pack-*.sqlite)"
"$PY" -I tools/oracle/make_corpus.py "$SCYTHEBILL" "$FIXTURES/corpus.txt"
FILES="$SCYTHEBILL/data/src/commonMain/composeResources/files"
java -cp "$CLASSPATH" tools/oracle/Oracle.java "$FILES/taxon.xml" \
    "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" "$FIXTURES/corpus.txt" \
    "$FILES/multilingual" "$WORK/out"
"$PY" -I tools/oracle/summarize.py "$WORK/out" "$PACK" "$FIXTURES"

# .bsxm round-trip expectations: Scythebill's own load-upgrade-save (RoundTrip.java).
round_trip() {
    java -cp "$CLASSPATH" tools/oracle/RoundTrip.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$1" "$2"
}
BSXM=tests/fixtures/bsxm
round_trip "$BSXM/edge_cases.bsxm" "$BSXM/edge_cases.expected.bsxm"
round_trip "$BSXM/edge_cases.expected.bsxm" "$BSXM/edge_cases.expected2.bsxm"
round_trip "$SCYTHEBILL/mobile/app/src/androidDeviceTest/assets/large_sample.bsxm" "$WORK/large_sample.bsxm"
gzip -9 -n -c "$WORK/large_sample.bsxm" > "$BSXM/large_sample.scythebill.bsxm.gz"
java -cp "$CLASSPATH" tools/oracle/NewList.java "$FILES/taxon.xml" "$BSXM/new_list.scythebill.bsxm"

# eBird's late-2026 places: a list using every one the three upgrades for them change.
"$PY" -I tools/oracle/make_places_2026_fixture.py
round_trip "$BSXM/places_2026.bsxm" "$BSXM/places_2026.scythebill.bsxm"

# Photo links another app changed in a Pipit list, exported by Pipit (pipit.photo_links).
"$PY" -I tools/oracle/make_photo_links_fixture.py "$PACK" "$WORK/photo_links.bsxm"
round_trip "$WORK/photo_links.bsxm" "$BSXM/photo_links.scythebill.bsxm"

# Taxonomy upgrades: lists in Clements 2025, 2022 and 2015 (make_upgrade_fixtures.py), loaded,
# upgraded and saved by Scythebill, with the upgrade's notes (warnings and sp.).
"$PY" -I tools/oracle/make_upgrade_fixtures.py "$PACK"
for year in 2025 2022 2015; do
    gunzip -c "$BSXM/upgrade_$year.bsxm.gz" > "$WORK/upgrade_$year.bsxm"
    java -cp "$CLASSPATH" tools/oracle/RoundTrip.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$WORK/upgrade_$year.bsxm" \
        "$WORK/upgrade_$year.scythebill.bsxm" "$BSXM/upgrade_$year.notes.txt"
    gzip -9 -n -c "$WORK/upgrade_$year.scythebill.bsxm" > "$BSXM/upgrade_$year.scythebill.bsxm.gz"
done
# After the upgrade (ResolveOracle.java): the notice's lists, checklist resolution accepted,
# then some sp. resolved by hand, then Resolve splits in AviList. The notice and the AviList
# groups as text; the saved lists as size and SHA-256.
for year in 2025 2022 2015; do
    java -cp "$CLASSPATH" tools/oracle/ResolveOracle.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$WORK/upgrade_$year.bsxm" "$WORK/resolve_$year"
    cp "$WORK/resolve_$year.notice.txt" "$BSXM/upgrade_$year.resolve.txt"
    cp "$WORK/resolve_$year.avilist.txt" "$BSXM/upgrade_$year.resolve_avilist.txt"
done
"$PY" -I - "$WORK" "$BSXM/upgrade_resolve.json" <<'PYEOF'
import hashlib, json, sys
from pathlib import Path
work, target = Path(sys.argv[1]), Path(sys.argv[2])
out = {}
for year in ("2025", "2022", "2015"):
    for kind in ("resolved", "manual", "avilist"):
        data = (work / f"resolve_{year}.{kind}.bsxm").read_bytes()
        out[f"{year}.{kind}"] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
target.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
PYEOF
# Your own list, if you want the private test to require Scythebill's exact output:
#   round_trip ~/path/List.bsxm "$WORK/private.expected.bsxm"
#   PIPIT_PRIVATE_BSXM=~/path/List.bsxm PIPIT_PRIVATE_EXPECTED="$WORK/private.expected.bsxm" \
#       .venv/bin/python -m pytest -m private

# Location operations (LocationOps.java) on a fixture of custom places, visits and a trip.
"$PY" -I tools/oracle/make_locations_fixture.py "$PACK" "$BSXM/locations.bsxm"
location_ops() {
    local name="$1"; shift
    java -cp "$CLASSPATH" tools/oracle/LocationOps.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/locations.bsxm" \
        "$BSXM/locations.$name.scythebill.bsxm" "$@"
}
location_ops reassign
location_ops delete delete:lighth
location_ops merge merge:lakmer:bayare
location_ops move move:bayare1:_usst_califo
location_ops merge_recursive merge:coast:poirey

# Editing an existing visit (EditVisit.java: SingleLocationEdit snapshot, edit, apply).
"$PY" -I tools/oracle/make_visits_fixture.py "$BSXM/visits.bsxm"
edit_visit() {
    local name="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/EditVisit.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/visits.bsxm" \
        "$BSXM/visits.$name.scythebill.bsxm" "$@"
}
edit_visit unchanged clements lakmer 2026-08-08 08:00
edit_visit unchanged_avilist avilist lakmer 2026-08-08 08:00
edit_visit edit clements lakmer 2026-08-08 08:00 count:spAnaspla:7 remove:spArdeaalb \
    add:spEgretthu:2 heard:spOxyurjam "comments:Calm, then windy"
edit_visit edit_avilist avilist lakmer 2026-08-08 08:00 count:spAnaspla:7 add:spEgretthu:2
edit_visit add_time clements muiwoo 2026-09-09 06:30 add:spAnasrub:1
edit_visit remove_all clements _scyco_GB-ENG-KEN 2026-06-06 - remove:spAnaspla  # Kent becomes built-in on load
# Picking a subspecies (the Subspecies box): a loaded sighting, and a new one made domestic.
edit_visit subspecies clements lakmer 2026-08-08 08:00 ssp:spAnaspla:sspAnasplacon \
    "add:spAnasrub:2" "ssp:spArdeaalb:grArdeaalbegr"
edit_visit subspecies_avilist avilist muiwoo 2026-09-09 06:30 add:spAnaspla:4 \
    "ssp:spAnaspla:sspAnasplaf."
# The same with mammals (a list's own taxonomy): edited from the birds, and in the mammals.
"$PY" -I tools/oracle/make_visits_mammals_fixture.py "$BSXM/visits_mammals.bsxm"
edit_mammals() {
    local name="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/EditVisit.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/visits_mammals.bsxm" \
        "$BSXM/visits_mammals.$name.scythebill.bsxm" "$@"
}
edit_mammals birds clements lakmer 2026-08-08 08:00
edit_mammals birds_avilist avilist lakmer 2026-08-08 08:00 count:spAnaspla:7
edit_mammals unchanged test-mammals lakmer 2026-08-08 08:00
edit_mammals edit test-mammals lakmer 2026-08-08 08:00 remove:spPanonc add:spPanspe:1 \
    count:spPanleo:3 heard:spPantig "comments:Big cats"
edit_mammals only test-mammals muiwoo 2026-10-10 07:00 add:spPantig:2 remove:spPanspe
edit_mammals new test-mammals bayare 2026-11-11 09:15 add:spPanleo:4 add:spPanonc:1

# Trips (TripOps.java: TripsBrowsePanel.deleteTrips and TripInfoBrowsePanel.save).
"$PY" -I tools/oracle/make_trips_fixture.py "$BSXM/trips.bsxm"
# Entering a new trip (EditVisit.java in trip mode: SingleLocationEdit with setTrip).
enter_trip() {
    local name="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/EditVisit.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/trips.bsxm" \
        "$BSXM/trips.enter_$name.scythebill.bsxm" "$@"
}
enter_trip new clements lakmer 2026-09-01 trip:2026-09-05 "name:Lake Merritt week" \
    "notes:Two walks a day" add:spAnaspla:3 add:spArdeaalb:x add:spEgretthu:~12 heard:spArdeaalb
enter_trip no_name avilist bayare 2025-05 trip:2025-06 add:spAnasrub:2
enter_trip id_taken clements coast 2026-08-01 trip:2026-08-02 name:Coast add:spButeo1jam:1
enter_trip timed clements poirey 2026-10-01 trip:2026-10-03 "name:Point Reyes weekend" \
    time:06:15 add:spAnaspla:2
# Editing a recorded trip: the "new" trip just entered (a trip list only), loaded and saved.
edit_trip() {
    local name="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/EditVisit.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/trips.enter_new.scythebill.bsxm" \
        "$BSXM/trips.edit_$name.scythebill.bsxm" "$@"
}
edit_trip unchanged clements lakmer 2026-09-01 trip:2026-09-05
edit_trip unchanged_avilist avilist lakmer 2026-09-01 trip:2026-09-05
edit_trip edit clements lakmer 2026-09-01 trip:2026-09-05 count:spAnaspla:5 remove:spEgretthu \
    add:spAnasrub:2 "name:Merritt week" notes:
edit_trip remove_all clements lakmer 2026-09-01 trip:2026-09-05 remove:spAnaspla \
    remove:spArdeaalb remove:spEgretthu
edit_trip add_time clements lakmer 2026-09-01 trip:2026-09-05 time:07:30
# The timed trip, its start time changed and removed.
edit_timed_trip() {
    local name="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/EditVisit.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/trips.enter_timed.scythebill.bsxm" \
        "$BSXM/trips.edit_$name.scythebill.bsxm" "$@"
}
edit_timed_trip change_time clements poirey 2026-10-01 trip:2026-10-03 time:17:05
edit_timed_trip clear_time clements poirey 2026-10-01 trip:2026-10-03 time:-
# Who on the Enter screen (EditVisit.java "who:") on a list with observers.
"$PY" -I tools/oracle/make_observers_entry_fixture.py "$BSXM/visits.bsxm" \
    "$BSXM/observers_entry.bsxm"
who() {
    local name="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/EditVisit.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/observers_entry.bsxm" \
        "$BSXM/observers_entry.$name.scythebill.bsxm" "$@"
}
who new clements poirey 2026-10-01 07:00 add:spAnaspla:2
who new_changed clements poirey 2026-10-01 07:00 who:cyd,ann add:spAnaspla:2 add:spEgretthu:1
who edit_unchanged clements lakmer 2026-08-08 08:00
who edit_changed clements lakmer 2026-08-08 08:00 who:ann,cyd add:spEgretthu:1
who trip clements poirey 2026-11-01 trip:2026-11-03 name:Weekend who:ben,cyd add:spAnaspla:1
# Each bird's own observers: Who changed after a bird is on the list (shown() keeps its
# observers in order and adds the new ones after), changed twice before the list is shown
# again (one change), and birds given their own observers in their details.
who who_after_add clements poirey 2026-10-01 07:00 add:spAnaspla:2 who:ann,ben shown \
    add:spEgretthu:1
who who_twice clements poirey 2026-10-01 07:00 add:spAnaspla:2 who:ann who:ann,ben shown
who bird_users clements poirey 2026-10-01 07:00 add:spAnaspla:2 add:spEgretthu:1 \
    users:spEgretthu:cyd,ann users:spAnaspla: who:ben,cyd shown
who edit_bird_users clements lakmer 2026-08-08 08:00 users:spOxyurjam:cyd,ann \
    users:spOxyurfer:ben
trip_ops() {
    local name="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/TripOps.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/trips.bsxm" \
        "$BSXM/trips.$name.scythebill.bsxm" "$@"
}
trip_ops delete_coast delete:coast
trip_ops delete_spring delete:spring
trip_ops delete_oneday delete:oneday
trip_ops delete_span delete:span
trip_ops edit "edit:coast:name=Oregon coast|start=2026-06-30|end=2026-07-09|notes=Fog, then sun"
trip_ops move edit:coast:loc=bayare1
trip_ops clear_notes "edit:coast:notes="
trip_ops create "create:Lake Merritt week:start=2026-09-01|end=2026-09-05|loc=lakmer|notes=Ducks"
trip_ops create_bare "create:Coast:start=2025-05|end=2025-06"  # its ID taken: coast1
# Trips from recorded visits (Locations screen; Trips screen for automatic ones).
trip_ops convert_details convert:lakmer/2026-01-01/08:00      # comments become notes
trip_ops convert_bare convert:lighth/2026-02-02/-             # no details, no time
trip_ops convert_in_trip convert:coast/2026-07-04/-           # a visit inside a trip's dates
trip_ops group "group:muiwoo/2026-05-05/-,lakmer/2026-01-01/08:00,yaqbay/2026-04-04/07:00"
trip_ops group_far "group:_scyco_GB-ENG-KEN/2026-06-06/-,lakmer/2026-01-01/08:00"  # no common place
trip_ops auto auto:
trip_ops auto_excluding auto:bayare
trip_ops auto_twice auto: auto:                               # nothing more the second time
# Merge trips (TripUtils.mergeTrips), the merged ones then deleted, as Pipit merges them.
trip_ops merge_two merge:coast,oneday           # earlier start without a time; no common place
trip_ops merge_dates merge:spring,span          # partial dates, no places
trip_ops merge_three merge:oneday,span,coast    # the start from the second, the end the third
trip_ops merge_same "create:Coast week:start=2026-08-01|end=2026-08-02|loc=coast|notes=More fog" \
    merge:coast,coawee                          # the name once, a start time kept, one place

# Inferred trips (the same operations on inferred trips): the first edit saves one, "Not a trip"
# hides its days, and merging. On inference.bsxm, which make_inference_fixture.py also makes below.
"$PY" -I tools/oracle/make_inference_fixture.py
mkdir -p "$FIXTURES/inferred_trips"
inferred_trips() {
    local name="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/TripOps.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/inference.bsxm" \
        "$WORK/inferred.$name.bsxm" "$@"
    gzip -9 -n -c "$WORK/inferred.$name.bsxm" > "$FIXTURES/inferred_trips/$name.bsxm.gz"
}
inferred_trips edit_notes "edit:~inferred-2019-10-30:notes=Hot"        # its name gets the date
inferred_trips edit_name "edit:~inferred-2019-10-30:name=Borneo"       # a typed name doesn't
inferred_trips edit_all "edit:~inferred-2018-07-06:name=Ruby|start=2018-07-05|end=2018-07-14|loc=ruby|notes=Dry"
inferred_trips edit_new_year "edit:~inferred-2019-12-09:notes=Cold"    # 2019-2020 in its name
inferred_trips edit_one_day "edit:~inferred-2013-07-28:notes=Two stops"  # a day, and no place
inferred_trips edit_twice "edit:~inferred-2017-02-24:notes=A" "edit:~inferred-2017-09-24:notes=B"
inferred_trips hide "hide:~inferred-2019-10-30"
inferred_trips hide_two "hide:~inferred-2019-10-30" "hide:~inferred-2009-08-14"
inferred_trips show_one "hide:~inferred-2009-08-14,~inferred-2010-07-18" \
    show:2009-08-14,2009-08-20,2009-08-22
inferred_trips show_all "hide:~inferred-2015-06-16" show:2015-06-16,2015-06-17
inferred_trips merge_two "merge:~inferred-2018-07-06,~inferred-2018-05-21"
inferred_trips merge_same "merge:~inferred-2017-02-24,~inferred-2017-09-24"  # the name, and ID, once
inferred_trips merge_saved "merge:~inferred-2018-02-27,attached"       # its sightings move
inferred_trips merge_saved_first "merge:borneo,~inferred-2009-08-14,spring"
inferred_trips merge_no_place "merge:~inferred-2013-07-28,~inferred-2013-08-23"

# The list's own taxonomies (TaxonomyOps.java: TaxonomyManagementPanel.removeTaxonomy, and
# deleting one sighting as the Species screen does).
"$PY" -I tools/oracle/make_taxonomies_fixture.py "$BSXM/taxonomies.bsxm"
taxonomy_ops() {
    local name="$1"; shift
    java -cp "$CLASSPATH" tools/oracle/TaxonomyOps.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/taxonomies.bsxm" \
        "$BSXM/taxonomies.$name.scythebill.bsxm" "$@"
}
taxonomy_ops unchanged none
taxonomy_ops delete delete:test-mammals
taxonomy_ops remove_sighting removeSighting:spPanspe

# Custom checklists (ChecklistOps.java: EditChecklistPanel and removeChecklist).
"$PY" -I tools/oracle/make_checklists_fixture.py "$PACK" "$BSXM/checklists.bsxm"
checklist_ops() {
    local name="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/ChecklistOps.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/checklists.bsxm" \
        "$BSXM/checklists.$name.scythebill.bsxm" "$@"
}
checklist_ops unchanged clements edit:bayare
checklist_ops unchanged_avilist avilist edit:bayare
checklist_ops edit clements "edit:bayare:status=spStrutcam=endemic;remove=spCasuacas;add=spArdeaalb;status=spStrutmol=native"
checklist_ops small clements "edit:poirey:add=spEgretthu;add=spAnaspla"
checklist_ops delete clements delete:bayare  # (Kent's list goes on load: Kent becomes built-in)
# A new checklist from your sightings (CreateChecklistPanel.yourSightings), then its editor's OK.
"$PY" -I tools/oracle/make_checklist_sightings_fixture.py "$BSXM/checklist_sightings.bsxm"
from_sightings() {
    local input="$1" name="$2"; shift 2
    java -cp "$UI_CLASSPATH" tools/oracle/ChecklistOps.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/$input.bsxm" \
        "$BSXM/$input.$name.scythebill.bsxm" "$@"
}
from_sightings checklist_sightings bayare clements sightings:bayare edit:bayare
from_sightings checklist_sightings bayare_avilist avilist sightings:bayare edit:bayare
from_sightings checklist_sightings lakmer clements sightings:lakmer edit:lakmer
from_sightings checklist_sightings califo clements sightings:_usst_califo edit:_usst_califo
from_sightings checklist_sightings edited clements sightings:bayare \
    "edit:bayare:remove=spEgretthu;status=spAnaspla=endemic"
# A new checklist from pasted text (CreateChecklistFromTextPanel: Start, Try harder, Add more)
# and from eBird's species codes (EBirdSpeciesListApi), each then its editor's OK.
TEXT=tests/fixtures/checklist_text
checklist_ops text_oregon clements "text:yaqbay:type=$TEXT/oregon.txt,click,click" edit:yaqbay
checklist_ops text_old_names clements "text:yaqbay:type=$TEXT/old_names.txt,click,click" edit:yaqbay
checklist_ops text_oregon_once clements "text:yaqbay:type=$TEXT/oregon.txt,click" edit:yaqbay
checklist_ops text_oregon_more clements \
    "text:yaqbay:type=$TEXT/oregon.txt,click,type=$TEXT/oregon_more.txt,click,click" edit:yaqbay
checklist_ops text_oregon_avilist avilist "text:yaqbay:type=$TEXT/oregon.txt,click,click" edit:yaqbay
checklist_ops text_custom clements delete:poirey "text:poirey:type=$TEXT/ratites.txt,click,click" \
    edit:poirey  # the Bay Area's list above it
checklist_ops text_one_species clements "text:lighth:type=$TEXT/egret.txt,click" edit:lighth
EBIRD=cangoo+brant+snogoo+rosgoo+mallar3+greegr+wesgul+gryjay+stejay+bkcchi+ostric2+orejun+wrenti
checklist_ops ebird_oregon clements "ebird:yaqbay:$EBIRD+nosuch" edit:yaqbay
checklist_ops ebird_california clements "ebird:muiwoo:$EBIRD+cowscj1+emu1" edit:muiwoo

# Queries (QueryOracle.java: Scythebill's own headless stored-query path, as its Reports
# screen counts). Needs the ui module too (UI_CLASSPATH, above); the harness is compiled into
# its reports package.
javac -nowarn -d "$WORK/oracle-classes" -cp "$UI_CLASSPATH" tools/oracle/QueryOracle.java
"$PY" -I tools/oracle/make_queries_fixture.py "$PACK" "$WORK/large_sample.bsxm" "$BSXM/queries.bsxm"
query_oracle() {  # list display depth queries out
    java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.panels.reports.QueryOracle \
        "$FILES/taxon.xml" "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$1" "$2" "$3" "$4" > "$5"
}
for config in "clements species" "avilist species" "clements subspecies" "avilist group"; do
    set -- $config
    query_oracle "$BSXM/queries.bsxm" "$1" "$2" "$FIXTURES/queries.txt" \
        "$FIXTURES/queries.$1.$2.jsonl"
done
query_oracle "$BSXM/visits.bsxm" clements species "$FIXTURES/regions.txt" \
    "$FIXTURES/regions.clements.species.jsonl"
# The same queries in a list's own taxonomy (made-up mammals added to the queries list).
# Checklists from your sightings on the large list (from_sightings is defined above).
from_sightings queries sightings_wa clements sightings:wa edit:wa
from_sightings queries sightings_unst clements sightings:unst edit:unst
from_sightings queries sightings_sit4 avilist sightings:sit4 edit:sit4
# Ranking species for entering by where and when you've seen them (ScorerOps.java:
# LocationTaxonScorer as Enter sightings and the checklist editor set it up). Scythebill fails
# on the Bay Area's checklist in AviList (an entry that doesn't map), so AviList's cases are
# outside it.
"$PY" -I tools/oracle/make_scorer_fixture.py "$BSXM/scorer.bsxm"
scorer_ops() {
    local input="$1"; shift
    java -cp "$UI_CLASSPATH" tools/oracle/ScorerOps.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/$input.bsxm" \
        "$BSXM/$input.scores_$1.scythebill.txt" "$@"
    gzip -9 -n -f "$BSXM/$input.scores_$1.scythebill.txt"
}
scorer_ops scorer clements lakmer:1 lakmer:7 lakmer:- lakmer:6 bayare:6 poirey:12 lighth:3 \
    _usst_califo:10 yaqbay:1 muiwoo:8 editor:lakmer editor:lighth new:_ct_canada:CA-AB:5
scorer_ops scorer avilist muiwoo:1 muiwoo:- _usst_califo:12 yaqbay:6 editor:muiwoo \
    new:_ct_canada:CA-AB:-
scorer_ops queries clements sit:5 sit20:11 tra5:- _usst_califo:2
scorer_ops queries avilist sit:5 tra5:1
"$PY" -I tools/oracle/make_mammals_fixture.py "$BSXM/queries.bsxm" "$BSXM/queries_mammals.bsxm"
for depth in species subspecies; do
    query_oracle "$BSXM/queries_mammals.bsxm" test-mammals-q "$depth" \
        "$FIXTURES/queries_mammals.txt" "$FIXTURES/queries_mammals.test-mammals-q.$depth.jsonl"
done

# Stored queries (StoredQueriesOracle.java: StoredQueries and ReportPreferencesManager).
javac -nowarn -d "$WORK/oracle-classes" -cp "$UI_CLASSPATH" tools/oracle/QueryOracle.java \
    tools/oracle/StoredQueriesOracle.java
"$PY" -I tools/oracle/make_stored_queries_fixture.py "$BSXM/visits.bsxm" "$BSXM/stored_queries.bsxm"
STORED_OPS=tests/fixtures/oracle/stored_queries
stored_queries() {  # list name: ops in $STORED_OPS/name.jsonl, restored queries to name.txt
    java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.panels.reports.StoredQueriesOracle \
        "$FILES/taxon.xml" "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$1" "$BSXM/stored_queries.$2.scythebill.bsxm" \
        "$STORED_OPS/$2.jsonl" > "$STORED_OPS/$2.restored.jsonl"
}
for name in unchanged add replace ticks remove rename move all; do
    stored_queries "$BSXM/stored_queries.bsxm" "$name"
done
stored_queries "$BSXM/visits.bsxm" first

# Observers (ObserverOps.java: Preferences > Observers, through Scythebill's UserSet).
observers() {  # list name op...
    local list="$1" name="$2"; shift 2
    java -cp "$UI_CLASSPATH" tools/oracle/ObserverOps.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/$list" "$WORK/observers.$name.bsxm" "$@"
    if [[ "$name" != suggest ]]; then
        cp "$WORK/observers.$name.bsxm" "$BSXM/observers.$name.scythebill.bsxm"
    fi
}
observers visits.bsxm on_all "on:Mara Quinn|MQ:all"
observers visits.bsxm on_none "on:Mara Quinn|MQ:none"
observers new_list.scythebill.bsxm on_empty "on:Theo Park|:all"
observers stored_queries.bsxm on_prefs "on:Mara Quinn|MQ:all"
observers checklist_sightings.bsxm add "add:Ann Lee|AL" "add:Ana Lewis|AnLe" "add:|XY" \
    "add:  Theo   Park |"
observers checklist_sightings.bsxm edit "edit:ben:Ben Carter|BC" "edit:ann:Ann|AN"
"$PY" -I tools/oracle/make_observers_delete_fixture.py "$BSXM/observers_entry.bsxm" \
    "$BSXM/observers_delete.bsxm"
observers observers_delete.bsxm delete_cy_drop delete:cyd:drop
observers observers_delete.bsxm delete_cy_leave delete:cyd:leave
observers observers_delete.bsxm delete_ann_drop delete:ann:drop
observers observers_delete.bsxm delete_ann_leave delete:ann:leave
observers observers_delete.bsxm delete_all "delete:ann:leave" "delete:ben:drop" "delete:cyd:drop"
observers observers_delete.bsxm off off
observers checklist_sightings.bsxm off_no_prefs off
observers checklist_sightings.bsxm suggest "suggest:Ann Brook" "suggest:Ben Clark" \
    "suggest:Mara Quinn" "suggest:a b c d e f g" "suggest:Ann,Brook" "suggest:Ann Brook|ann" \
    "suggest:" "suggest:   " "suggest:Al" "suggest:Ab/Cd Ef" "suggest:A B" \
    "suggest:  Theo   Park " "suggest:Éva Ödön" "suggest:a b c d e  f" \
    > "$FIXTURES/observers.suggest.tsv"

# Printed reports and checklists (PrintOracle.java: HtmlOutput as PrintAction sets it up, and
# Checklists.getChecklist). The pages are megabytes, so only their size and SHA-256 are kept.
javac -nowarn -d "$WORK/oracle-classes" -cp "$UI_CLASSPATH" tools/oracle/QueryOracle.java \
    tools/oracle/PrintOracle.java
PRINT=tests/fixtures/oracle/print
mkdir -p "$PRINT"
"$PY" -I tools/oracle/make_print_cases.py "$FIXTURES/queries.txt" "$PRINT/cases.jsonl"
print_oracle() {  # list mode args...
    java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.panels.reports.PrintOracle \
        "$FILES/taxon.xml" "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$@"
}
rm -rf "$WORK/print"
print_oracle "$BSXM/queries.bsxm" print "$PRINT/cases.jsonl" "$WORK/print"
"$PY" -I tools/oracle/summarize_pages.py "$PRINT/cases.jsonl" "$WORK/print" > "$PRINT/pages.jsonl"
print_oracle "$BSXM/queries.bsxm" checklists "$PRINT/checklists.queries.jsonl"
# The same in a list's own taxonomy (the made-up mammals), with its checklists.
"$PY" -I tools/oracle/make_print_cases.py "$FIXTURES/queries_mammals.txt" \
    "$PRINT/cases.mammals.jsonl" test-mammals-q
rm -rf "$WORK/print_mammals"
print_oracle "$BSXM/queries_mammals.bsxm" print "$PRINT/cases.mammals.jsonl" "$WORK/print_mammals"
"$PY" -I tools/oracle/summarize_pages.py "$PRINT/cases.mammals.jsonl" "$WORK/print_mammals" \
    > "$PRINT/pages.mammals.jsonl"
print_oracle "$BSXM/queries_mammals.bsxm" checklists "$PRINT/checklists.queries_mammals.jsonl"

# Spreadsheets (PrintOracle.java's xlsx mode: ReportXlsOutput as SaveAsXlsAction sets it up).
# Pipit writes them with openpyxl, so only each workbook's content snapshot is kept.
XLSX=tests/fixtures/oracle/xlsx
mkdir -p "$XLSX"
"$PY" -I tools/oracle/make_xlsx_cases.py "$FIXTURES/queries.txt" "$XLSX/cases.jsonl"
rm -rf "$WORK/xlsx"
print_oracle "$BSXM/queries.bsxm" xlsx "$XLSX/cases.jsonl" "$WORK/xlsx"
"$PY" -I -W ignore tools/oracle/summarize_xlsx.py "$XLSX/cases.jsonl" "$WORK/xlsx" > "$XLSX/sheets.jsonl"
"$PY" -I tools/oracle/make_xlsx_cases.py "$FIXTURES/queries_mammals.txt" \
    "$XLSX/cases.mammals.jsonl" test-mammals-q
rm -rf "$WORK/xlsx_mammals"
print_oracle "$BSXM/queries_mammals.bsxm" xlsx "$XLSX/cases.mammals.jsonl" "$WORK/xlsx_mammals"
"$PY" -I -W ignore tools/oracle/summarize_xlsx.py "$XLSX/cases.mammals.jsonl" \
    "$WORK/xlsx_mammals" > "$XLSX/sheets.mammals.jsonl"

# Trip reports (PrintOracle.java's trip mode: TripReportDocOutput as SaveAsTripReportAction
# sets it up) on a made-up Costa Rica trip; the HTML and text copies by size and SHA-256.
TRIP=tests/fixtures/oracle/trip_report
mkdir -p "$TRIP"
"$PY" -I tools/oracle/make_trip_report_fixture.py "$BSXM/trip_report.bsxm"
"$PY" -I tools/oracle/make_trip_report_cases.py "$TRIP/cases.jsonl"
rm -rf "$WORK/trip"
print_oracle "$BSXM/trip_report.bsxm" trip "$TRIP/cases.jsonl" "$WORK/trip"
"$PY" -I tools/oracle/summarize_pages.py "$TRIP/cases.jsonl" "$WORK/trip" > "$TRIP/html.jsonl"
"$PY" -I tools/oracle/summarize_pages.py "$TRIP/cases.jsonl" "$WORK/trip" txt > "$TRIP/text.jsonl"
"$PY" -I tools/oracle/summarize_docx.py "$TRIP/cases.jsonl" "$WORK/trip" > "$TRIP/docx.jsonl"
# The same in a list's own taxonomy (the mammals of queries_mammals.bsxm).
"$PY" -I tools/oracle/make_trip_report_cases.py "$TRIP/cases.mammals.jsonl" test-mammals-q
rm -rf "$WORK/trip_mammals"
print_oracle "$BSXM/queries_mammals.bsxm" trip "$TRIP/cases.mammals.jsonl" "$WORK/trip_mammals"
"$PY" -I tools/oracle/summarize_pages.py "$TRIP/cases.mammals.jsonl" "$WORK/trip_mammals" \
    > "$TRIP/html.mammals.jsonl"
"$PY" -I tools/oracle/summarize_pages.py "$TRIP/cases.mammals.jsonl" "$WORK/trip_mammals" txt \
    > "$TRIP/text.mammals.jsonl"
"$PY" -I tools/oracle/summarize_docx.py "$TRIP/cases.mammals.jsonl" "$WORK/trip_mammals" \
    > "$TRIP/docx.mammals.jsonl"

# Family reports (PrintOracle.java's family mode: FamilyReportPanel's computation with default
# preferences) on the same trip: each order's, family's and genus's seen and possible species.
FAMILY=tests/fixtures/oracle/family
mkdir -p "$FAMILY"
"$PY" -I tools/oracle/make_family_cases.py "$FAMILY/cases.jsonl"
find "$FAMILY" -name '*.json' -delete
print_oracle "$BSXM/trip_report.bsxm" family "$FAMILY/cases.jsonl" "$FAMILY"

# The checklist status report (PrintOracle.java's status mode: ChecklistStatusReportPanel for
# each status, in both taxonomies) on the trip with custom checklists and far-off species.
STATUS=tests/fixtures/oracle/checklist_status
mkdir -p "$STATUS"
"$PY" -I tools/oracle/make_checklist_status_fixture.py
print_oracle "$BSXM/checklist_status.bsxm" status "$STATUS/expected.jsonl"
# The report's Change to a possible alternative (ChangeSightings.java: changeSelectedSightingsTo,
# then save): a species' two sightings (one an sp. of its subspecies), a subspecies, a trip's
# sighting, an AviList species (stored as Clements), and a mammal in the list's own taxonomy.
change_sightings() {
    local name="$1" list="$2"; shift 2
    java -cp "$UI_CLASSPATH" tools/oracle/ChangeSightings.java "$FILES/taxon.xml" \
        "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$BSXM/$list.bsxm" "$WORK/change_$name.bsxm" "$@"
    gzip -9 -n -c "$WORK/change_$name.bsxm" > "$STATUS/change_$name.scythebill.bsxm.gz"
}
change_sightings species checklist_status clements spStrutmol 86,92
change_sightings subspecies checklist_status clements spFratecor 91
change_sightings trip checklist_status clements spCairimos 82
change_sightings avilist checklist_status avilist spRamosvio 95
change_sightings mammals queries_mammals test-mammals-q sp0022 6001

# Splits and lumps (PrintOracle.java's splits mode: SplitsAndLumpsProcessor for every version
# each taxonomy offers; it reads the report-*.csv tables from the app's resources).
SPLITS=tests/fixtures/oracle/splits
mkdir -p "$SPLITS"
"$PY" -I tools/oracle/make_splits_cases.py "$SPLITS/cases.jsonl"
java -cp "$UI_CLASSPATH:$SCYTHEBILL/app/src/main/resources" \
    com.scythebill.birdlist.ui.panels.reports.PrintOracle \
    "$FILES/taxon.xml" "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
    "$SCYTHEBILL/app/src/main/resources" "$BSXM/queries.bsxm" splits "$SPLITS/cases.jsonl" "$SPLITS"

# The year comparison (PrintOracle.java's years mode: YearComparisonProcessor with the panel's
# year range), gzipped (each case lists every species' years).
YEARS=tests/fixtures/oracle/years
mkdir -p "$YEARS"
"$PY" -I tools/oracle/make_years_cases.py "$YEARS/cases.jsonl"
find "$YEARS" -name '*.json.gz' -delete
print_oracle "$BSXM/queries.bsxm" years "$YEARS/cases.jsonl" "$YEARS"
for f in "$YEARS"/*.json; do gzip -9 -n -f "$f"; done
# Its Save as spreadsheet, whole years and halves: only the content snapshots are kept.
"$PY" -I -W ignore tools/oracle/summarize_xlsx.py --styles "$YEARS/cases.jsonl" "$YEARS" \
    .xlsx .split.xlsx > "$YEARS/sheets.jsonl"
rm -f "$YEARS"/*.xlsx

# The year comparison's suggested places (PrintOracle.java's patches mode: PatchSuggestions'
# visit counts and suggestions) on lists of every shape.
PATCHES=tests/fixtures/oracle/patches
mkdir -p "$PATCHES"
for list in queries queries_mammals trip_report ticks checklist_status checklist_sightings \
        visits trips locations edge_cases scorer stored_queries taxonomies observers_entry; do
    print_oracle "$BSXM/$list.bsxm" patches "$PATCHES/$list.json"
done

# The species info pop-up (PrintOracle.java's describe mode: SpeciesInfoDescriber's plain
# text for every 40th species of Clements, AviList and the list's mammals), gzipped.
DESCRIBE=tests/fixtures/oracle/describe
mkdir -p "$DESCRIBE"
print_oracle "$BSXM/queries_mammals.bsxm" describe "$DESCRIBE/queries_mammals.json"
gzip -9 -n -f "$DESCRIBE/queries_mammals.json"

# The timeline (PrintOracle.java's timeline mode: TimelineData for the query), gzipped.
TIMELINE=tests/fixtures/oracle/timeline
mkdir -p "$TIMELINE"
"$PY" -I tools/oracle/make_timeline_cases.py "$TIMELINE"
find "$TIMELINE" -name '*.json.gz' -delete
for name in queries trip_report; do
    print_oracle "$BSXM/$name.bsxm" timeline "$TIMELINE/cases.$name.jsonl" "$TIMELINE"
done
for f in "$TIMELINE"/*.json; do gzip -9 -n -f "$f"; done

# Trip inference (InferenceOracle.java: SightingDays and TripInference, per case of settings).
"$PY" -I tools/oracle/make_inference_fixture.py
java -cp "$UI_CLASSPATH" tools/oracle/InferenceOracle.java "$FILES/taxon.xml" \
    "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
    "$SCYTHEBILL/app/src/main/resources" "$BSXM/inference.bsxm" \
    "$FIXTURES/inference/cases.json" "$WORK/inference.json"
gzip -9 -n -c "$WORK/inference.json" > "$FIXTURES/inference/results.json.gz"

# Saving home areas and the local distance (HomeAreasOracle.java: TripInferencePreferences).
java -cp "$UI_CLASSPATH" tools/oracle/HomeAreasOracle.java "$FIXTURES/home_areas/cases.json" \
    "$FIXTURES/home_areas/results.json"

# Map boundaries (MapOracle.java: MapBoundaries' countries, states, UK countries and US counties).
mkdir -p "$FIXTURES/maps"
java -cp "$UI_CLASSPATH" tools/oracle/MapOracle.java "$WORK/boundaries.json"
gzip -9 -n -c "$WORK/boundaries.json" > "$FIXTURES/maps/boundaries.json.gz"

# Codes at coordinates (LookupOracle.java: MapData.getISOCode). For a wider check, give
# make_lookup_points.py more edge points (60000 makes 156,000 points in all).
"$PY" -I tools/oracle/make_lookup_points.py "$PACK" \
    "$SCYTHEBILL/model/src/test/java/com/scythebill/birdlist/model/mapdata/MapDataTest.java" \
    "$WORK/lookup.tsv"
java -cp "$CLASSPATH" tools/oracle/LookupOracle.java "$WORK/lookup.tsv" "$WORK/lookup.out.tsv"
gzip -9 -n -c "$WORK/lookup.out.tsv" > "$FIXTURES/maps/lookup.tsv.gz"

# The nearest places to an unplaced location (NearestOracle.java: ClosestLocations).
"$PY" -I tools/oracle/make_nearest_cases.py "$WORK/nearest.tsv"
java -cp "$CLASSPATH" tools/oracle/NearestOracle.java "$WORK/nearest.tsv" \
    "$FIXTURES/nearest/nearest.tsv"

# Total ticks (PrintOracle.java's ticks mode: TotalTicksProcessor per country, state and
# county, and TotalTicksPanel's list order), gzipped.
TICKS=tests/fixtures/oracle/ticks
mkdir -p "$TICKS"
"$PY" -I tools/oracle/make_ticks_fixture.py
"$PY" -I tools/oracle/make_ticks_cases.py "$TICKS"
find "$TICKS" -name '*.json.gz' -delete
for name in queries trip_report ticks; do
    print_oracle "$BSXM/$name.bsxm" ticks "$TICKS/cases.$name.jsonl" "$TICKS"
done
for f in "$TICKS"/*.json; do gzip -9 -n -f "$f"; done

# The lifers map (PrintOracle.java's lifers mode: LifersMapComputation as LifersMapPanel runs
# it), hashed and gzipped; the .detail.json files with every taxon stay in the work dir.
LIFERS=tests/fixtures/oracle/lifers
mkdir -p "$LIFERS"
"$PY" -I tools/oracle/make_lifers_cases.py "$LIFERS"
find "$LIFERS" -name '*.json.gz' -delete
rm -rf "$WORK/lifers"
for name in checklist_status queries; do
    print_oracle "$BSXM/$name.bsxm" lifers "$LIFERS/cases.$name.jsonl" "$WORK/lifers"
done
for f in "$WORK"/lifers/*.json; do
    [[ "$f" == *.detail.json ]] || gzip -9 -n -c "$f" > "$LIFERS/$(basename "$f").gz"
done
# Every species' range map (PrintOracle.java's range mode: LifersMapComputation.forSingleTaxon,
# as SpeciesRangeResult runs it), hashed by species, for the lists with checklists of their
# own regions (checklist_status: Russia and Indonesia in two) and taxonomy (queries_mammals).
rm -rf "$WORK/range"
mkdir -p "$WORK/range"
for name in checklist_status queries_mammals; do
    grep "\"list\": \"$name\"" "$LIFERS/range.jsonl" > "$WORK/range/cases.$name.jsonl"
    print_oracle "$BSXM/$name.bsxm" range "$WORK/range/cases.$name.jsonl" "$WORK/range"
done
for f in "$WORK"/range/*.json; do
    [[ "$f" == *.detail.json ]] || gzip -9 -n -c "$f" > "$LIFERS/$(basename "$f").gz"
done

# The special reports in a list's own taxonomy: the made-up mammals of queries_mammals.bsxm
# (Scythebill offers every one but splits and lumps there).
"$PY" -I tools/oracle/make_mammal_cases.py "$FIXTURES"
MAMMALS="$BSXM/queries_mammals.bsxm"
print_oracle "$MAMMALS" family "$FAMILY/cases.mammals.jsonl" "$FAMILY"
print_oracle "$MAMMALS" years "$YEARS/cases.mammals.jsonl" "$YEARS"
print_oracle "$MAMMALS" timeline "$TIMELINE/cases.queries_mammals.jsonl" "$TIMELINE"
print_oracle "$MAMMALS" ticks "$TICKS/cases.queries_mammals.jsonl" "$TICKS"
# Total ticks' spreadsheets (TotalTicksPanel.saveSpreadsheet, every case and kind), summarized
"$PY" -I tools/oracle/summarize_ticks_xlsx.py "$TICKS" > "$TICKS/sheets.jsonl"
rm -f "$TICKS"/*.xlsx
for folder in "$YEARS" "$TIMELINE" "$TICKS"; do
    for f in "$folder"/mammals_*.json; do gzip -9 -n -f "$f"; done
done
"$PY" -I -W ignore tools/oracle/summarize_xlsx.py --styles "$YEARS/cases.mammals.jsonl" "$YEARS" \
    .xlsx .split.xlsx > "$YEARS/sheets.mammals.jsonl"
rm -f "$YEARS"/*.xlsx
rm -rf "$WORK/lifers_mammals"
print_oracle "$MAMMALS" lifers "$LIFERS/cases.queries_mammals.jsonl" "$WORK/lifers_mammals"
for f in "$WORK"/lifers_mammals/*.json; do
    [[ "$f" == *.detail.json ]] || gzip -9 -n -c "$f" > "$LIFERS/$(basename "$f").gz"
done
print_oracle "$MAMMALS" status "$WORK/status_mammals.jsonl"
grep '"test-mammals-q"' "$WORK/status_mammals.jsonl" > "$STATUS/expected.mammals.jsonl"

# eBird Record Format exports (PrintOracle.java's ebird mode: EbirdExportAction and
# EBirdCsvExport): the reference queries, and everything in two more lists (edge_cases
# without its February 30 sighting, which Scythebill's export fails on).
EBIRD=tests/fixtures/oracle/ebird
mkdir -p "$EBIRD"
"$PY" -I tools/oracle/make_ebird_cases.py "$FIXTURES/queries.txt" "$EBIRD/cases.jsonl"
tail -1 "$EBIRD/cases.jsonl" > "$EBIRD/cases.everything.jsonl"
grep -v '2025-02-30' "$BSXM/edge_cases.bsxm" > "$BSXM/edge_cases.ebird.bsxm"
for list in queries:cases trip_report:cases.everything edge_cases.ebird:cases.everything; do
    name=${list%%:*}
    cases=${list##*:}
    rm -rf "$WORK/ebird-$name"
    print_oracle "$BSXM/$name.bsxm" ebird "$EBIRD/$cases.jsonl" "$WORK/ebird-$name"
    "$PY" -I tools/oracle/summarize_ebird.py "$EBIRD/$cases.jsonl" "$WORK/ebird-$name" \
        > "$EBIRD/$name.jsonl"
done

# Scythebill CSV exports (PrintOracle.java's csv mode: FullReportExport as
# ScythebillCsvExportAction runs it).
CSVX=tests/fixtures/oracle/csv
mkdir -p "$CSVX"
"$PY" -I tools/oracle/make_csv_cases.py "$FIXTURES/queries.txt" "$CSVX/cases.jsonl" \
    "$CSVX/cases.everything.jsonl"
# The mammal queries in the list's own taxonomy (queries_mammals.bsxm), and everything in it.
"$PY" -I tools/oracle/make_csv_cases.py "$FIXTURES/queries_mammals.txt" \
    "$CSVX/cases.mammals.jsonl" test-mammals-q
for list in queries:cases trip_report:cases.everything edge_cases:cases.everything \
        queries_mammals:cases.mammals; do
    name=${list%%:*}
    cases=${list##*:}
    rm -rf "$WORK/csv-$name"
    print_oracle "$BSXM/$name.bsxm" csv "$CSVX/$cases.jsonl" "$WORK/csv-$name"
    "$PY" -I tools/oracle/summarize_ebird.py "$CSVX/$cases.jsonl" "$WORK/csv-$name" \
        > "$CSVX/$name.jsonl"
done

# eBird My Data imports (ImportOracle.java: EBirdMyDataImporter with ImportController's steps,
# the choices made in advance, observers chosen and the questions about other observers'
# sightings answered), on made-up exports, into a new list and trip_report.bsxm (with and
# without its observers). The spreadsheets among them are already there: when
# make_spreadsheet_fixtures.py changes, run it first (it needs LibreOffice).
IMPORTS=tests/fixtures/imports
IMPORTED=tests/fixtures/oracle/imports
"$PY" -I tools/oracle/make_import_fixtures.py "$IMPORTS"
javac -nowarn -d "$WORK/oracle-classes" -cp "$UI_CLASSPATH" tools/oracle/ImportOracle.java
rm -rf "$WORK/imports" "$IMPORTED"
mkdir -p "$IMPORTED"
java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.imports.ImportOracle "$FILES/taxon.xml" \
    "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" "$SCYTHEBILL/app/src/main/resources" \
    "$BSXM/new_list.scythebill.bsxm" "$IMPORTS/cases.jsonl" "$WORK/imports" >/dev/null
for result in "$WORK"/imports/*.json; do
    cp "$result" "$IMPORTED/"
    # (a case stopped at handwritten locations to resolve has no list)
    [[ -e "${result%.json}.bsxm" ]] || continue
    gzip -9 -n -c "${result%.json}.bsxm" > "$IMPORTED/$(basename "${result%.json}").bsxm.gz"
done
for refused in "$WORK"/imports/*.error; do
    [[ -e "$refused" ]] && echo '{"error": true}' > "$IMPORTED/$(basename "${refused%.error}").json"
done
# Names looked up on their own (NameOracle.java: TaxonResolver), in both taxonomies at both
# distances. For a wider check, give make_name_cases.py thousands of names per kind.
javac -nowarn -d "$WORK/oracle-classes" -cp "$UI_CLASSPATH" tools/oracle/NameOracle.java
"$PY" -I tools/oracle/make_name_cases.py "$PACK" "$WORK/names.in.tsv"
java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.imports.NameOracle "$FILES/taxon.xml" \
    "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" "$WORK/names.in.tsv" "$WORK/names.tsv"
gzip -9 -n -c "$WORK/names.tsv" > "$FIXTURES/names.tsv.gz"

# Your own list, to check imports at scale (outputs stay in a private folder):
#   tools/oracle/my_data_from_list.py "$PACK" ~/path/List.bsxm private/my_data.csv
#   write private/cases.jsonl like $IMPORTS/cases.jsonl (file: my_data.csv; list: absolute
#   paths), run ImportOracle with it into private/out, then
#   PIPIT_PRIVATE_IMPORT=private .venv/bin/python -m pytest -m private tests/imports

# A list's own taxonomies as .btxm files (ExtendedTaxonomyOracle.java: the exporter, the
# importer and ExtendedTaxonomyAdder): Scythebill's export of the test mammals, newer
# versions of it (make_btxm_versions.py), adding it to a list, and replacing it.
javac -nowarn -d "$WORK/oracle-classes" -cp "$UI_CLASSPATH" tools/oracle/ExtendedTaxonomyOracle.java
BTXM=tests/fixtures/btxm
extended_taxonomy() {
    java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.taxonomy.ExtendedTaxonomyOracle \
        "$FILES/taxon.xml" "$SCYTHEBILL/model/src/main/resources/avilist-taxon.xml" \
        "$SCYTHEBILL/app/src/main/resources" "$@"
}
extended_taxonomy "$BSXM/taxonomies.bsxm" "$BTXM/test-mammals.btxm" export:test-mammals
"$PY" -I tools/oracle/make_btxm_versions.py "$BTXM/test-mammals.btxm" "$BTXM"
extended_taxonomy "$BSXM/trips.bsxm" "$BSXM/trips.install_mammals.scythebill.bsxm" \
    "install:$BTXM/test-mammals.btxm"
extended_taxonomy "$BSXM/taxonomies.bsxm" "$BSXM/taxonomies.replace.scythebill.bsxm" \
    "replace:$BTXM/test-mammals.v2.btxm"
extended_taxonomy "$BSXM/taxonomies.bsxm" "$BSXM/taxonomies.replace_failed.scythebill.bsxm" \
    "replace:$BTXM/test-mammals.v3.btxm"
mv "$BSXM/taxonomies.replace_failed.scythebill.bsxm.failed.txt" "$BTXM/replace_failed.txt"

# A list's own taxonomy as CSV (TaxonomyCsvOracle.java: ExtendedTaxonomyCsvExporter, and
# ExtendedTaxonomyCsvImporter with what it read saved as a .btxm): the test mammals' versions
# exported, those exports read back, and made-up files with every column, odd input and error.
javac -nowarn -d "$WORK/oracle-classes" -cp "$UI_CLASSPATH" tools/oracle/TaxonomyCsvOracle.java
TAXCSV=tests/fixtures/taxonomy_csv
taxonomy_csv() {
    java -cp "$UI_CLASSPATH" com.scythebill.birdlist.ui.taxonomy.TaxonomyCsvOracle "$@"
}
rm -f "$TAXCSV"/*.scythebill.*
for version in test-mammals test-mammals.v2 test-mammals.v3; do
    taxonomy_csv export "$BTXM/$version.btxm" "$TAXCSV/$version.scythebill.csv"
    taxonomy_csv import "$TAXCSV/$version.scythebill.csv" "$TAXCSV/$version.scythebill.btxm"
done
for file in "$TAXCSV"/*.csv; do
    case "$file" in *.scythebill.csv) continue;; esac
    taxonomy_csv import "$file" "${file%.csv}.scythebill.btxm"
done

# The regions of a list's own taxonomies (make_regions_fixtures.py): .btxm files saved again
# and as CSV, a list with all of them saved again, and the test mammals replaced by a version
# with regions, and by one without.
"$PY" -I tools/oracle/make_regions_fixtures.py "$BTXM" "$BSXM"
for name in unordered shipped shipped_empty; do
    taxonomy_csv resave "$BTXM/regions.$name.btxm" "$BTXM/regions.$name.scythebill.btxm"
    taxonomy_csv export "$BTXM/regions.$name.btxm" "$TAXCSV/regions.$name.scythebill.csv"
    taxonomy_csv import "$TAXCSV/regions.$name.scythebill.csv" \
        "$TAXCSV/regions.$name.scythebill.btxm"
done
round_trip "$BSXM/taxonomies_regions.bsxm" "$BSXM/taxonomies_regions.unchanged.scythebill.bsxm"
extended_taxonomy "$BSXM/taxonomies.bsxm" "$BSXM/taxonomies_regions.added.scythebill.bsxm" \
    "replace:$BTXM/regions.unordered.btxm"
extended_taxonomy "$BSXM/taxonomies_regions.bsxm" \
    "$BSXM/taxonomies_regions.cleared.scythebill.bsxm" "replace:$BTXM/test-mammals.v2.btxm"
extended_taxonomy "$BSXM/trips.bsxm" "$BSXM/taxonomies_regions.install.scythebill.bsxm" \
    "install:$BTXM/regions.shipped.btxm"
rm -f "$BSXM"/*.failed.txt

# eBird hotspot name matching for new locations (HotspotNames.java: Scythebill's own
# EBirdGeocoder.normalizeName and EBirdHotspots.findByName, by reflection).
javac -nowarn -d "$WORK/oracle-classes" -cp "$UI_CLASSPATH" tools/oracle/HotspotNames.java
EBIRD_FIXTURES=tests/fixtures/ebird
java -cp "$UI_CLASSPATH" HotspotNames "$EBIRD_FIXTURES/hotspots.csv" \
    "$EBIRD_FIXTURES/hotspot-names.txt" > "$EBIRD_FIXTURES/hotspot-names.scythebill.tsv"
