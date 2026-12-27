// Imports files into a .bsxm through Scythebill's own importers, as ImportController does it
// with the choices made in advance, then saves the list:
//   ImportOracle taxon.xml avilist.xml appResources in.bsxm cases.jsonl outDir
// Each case is one line of JSON:
//   {"name", "format": "myData"|"ebirdRecord"|"lifeList2023"|"lifeList"|"scythebillCsv",
//    "file", "ebirdApi": for checklists, recorded eBird answers (relative to cases.jsonl): path (relative to cases.jsonl), "list": the .bsxm to
//    import into (relative to cases.jsonl; in.bsxm if not given),
//    "display": "clements"|"avilist", "onlyNewDates": true|false (the "import only the new
//    dates?" question; default true), "taxa": {taxon key: base taxon ID} (as chosen while
//    resolving taxa; others are dropped), "duplicates": "importAll"|"drop"|"overwrite"}
// A case with "format": "spreadsheet" (any .csv, .xls or .xlsx) may give "sheet", and
// "columns": {column index: SpreadsheetField name, or LOCATION_LEVEL:n, or PLACE_SEEN:location
// ID (a column of ticks for a location the list has or a built-in one), or PLACE_SEEN:parent's
// location ID+name (one for a new location inside that), or null} to change
// what ColumnGuesser guesses. Its counts add "spreadsheet": the workbook's sheets, how each
// column was guessed, the location IDs of those guessed to be places seen ("placesSeen", by
// column index), and the header and rows ColumnMapping makes.
// (a Scythebill CSV's rows in taxonomies the list lacks add "inMissingTaxonomies" and
// "missingTaxonomies" to the counts)
// and is written to outDir/<name>.bsxm, with outDir/<name>.json: the counts the importer
// reports, the taxa left to resolve, the "sp."s to resolve, and how many sightings the
// duplicate check flagged. A case the importer refuses is written as outDir/<name>.error;
// a Scythebill CSV with handwritten locations left to resolve, as outDir/<name>.json alone,
// listing them
// ("locationsToResolve": key, name, text as written, suggested parent's path).
// The list is loaded afresh for each case, as the desktop app loads it (ReportSetLoader, then
// FrameRegistry): parse, one-time upgraders, versioned upgraders, predefined-location
// population.
// Compiled into Scythebill's imports package (it uses package-private classes); see run.sh.
package com.scythebill.birdlist.ui.imports;

import com.google.common.base.Charsets;
import com.google.common.base.Strings;
import com.google.common.collect.HashMultimap;
import com.google.common.collect.ImmutableList;
import com.google.common.collect.HashBasedTable;
import com.google.common.collect.ImmutableSet;
import com.google.common.collect.Sets;
import com.google.common.collect.Multimap;
import com.google.common.hash.BloomFilter;
import com.google.common.hash.Funnel;
import com.google.common.hash.PrimitiveSink;
import com.google.common.io.Files;
import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.inject.AbstractModule;
import com.google.inject.Guice;
import com.google.inject.Injector;
import com.google.inject.Provides;
import com.google.inject.Singleton;
import com.scythebill.birdlist.model.checklist.Checklists;
import com.scythebill.birdlist.model.date.PartialDate;
import com.scythebill.birdlist.model.date.PartialDateIO;
import com.scythebill.birdlist.model.date.PartialField;
import com.scythebill.birdlist.model.sighting.Location;
import com.scythebill.birdlist.model.sighting.PredefinedLocationPopulator;
import com.scythebill.birdlist.model.sighting.PredefinedLocations;
import com.scythebill.birdlist.model.sighting.ReportSet;
import com.scythebill.birdlist.model.sighting.Sighting;
import com.scythebill.birdlist.model.sighting.SightingTaxon;
import com.scythebill.birdlist.model.sighting.SightingTaxons;
import com.scythebill.birdlist.model.sighting.VisitInfo;
import com.scythebill.birdlist.model.sighting.VisitInfoKey;
import com.scythebill.birdlist.model.sighting.upgrades.OneTimeUpgradeProcessor;
import com.scythebill.birdlist.model.sighting.upgrades.UpgraderModule;
import com.scythebill.birdlist.model.sighting.upgrades.UpgraderProcessing;
import com.scythebill.birdlist.model.taxa.MappedTaxonomy;
import com.scythebill.birdlist.model.taxa.Taxonomy;
import com.scythebill.birdlist.model.taxa.TaxonomyMappingLoader;
import com.scythebill.birdlist.model.taxa.TaxonomyMappings;
import com.scythebill.birdlist.model.xml.XmlReportSetExport;
import com.scythebill.birdlist.model.xml.XmlReportSetImport;
import com.scythebill.birdlist.model.xml.XmlTaxonImport;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.nio.file.Paths;
import kotlinx.datetime.LocalTime;
import java.util.*;
import java.util.function.Function;
import com.scythebill.birdlist.model.sighting.edits.ChosenUsers;
import com.scythebill.birdlist.model.user.User;
import java.util.regex.*;

public class ImportOracle {
  static Taxonomy clements;
  static MappedTaxonomy avilist;
  static Injector injector;
  static Checklists checklists;
  static TaxonomyMappings mappings;

  public static void main(String[] args) throws Exception {
    Locale.setDefault(Locale.US);
    com.scythebill.birdlist.model.sighting.LocationDisplayNames.INSTANCE.setProvider(
        com.scythebill.birdlist.model.sighting.ResourceBundleLocationDisplayNames.INSTANCE);
    try (Reader r = reader(args[0])) {
      clements = new XmlTaxonImport().importTaxa(r);
    }
    try (Reader r = reader(args[1])) {
      avilist = new XmlTaxonImport().importMappedTaxa(r, clements);
    }
    injector = Guice.createInjector(new UpgraderModule(), new AbstractModule() {
      @Provides @Singleton PredefinedLocations predefinedLocations() {
        return PredefinedLocations.loadAndParse();
      }
    });
    checklists = injector.getInstance(Checklists.class);
    mappings = new TaxonomyMappings(loaders(Paths.get(args[2])), checklists);
    Path cases = Paths.get(args[4]);
    File outDir = new File(args[5]);
    outDir.mkdirs();
    for (String line : java.nio.file.Files.readAllLines(cases, StandardCharsets.UTF_8)) {
      if (line.isBlank()) continue;
      JsonObject testCase = JsonParser.parseString(line).getAsJsonObject();
      String name = testCase.get("name").getAsString();
      ReportSet reportSet = load(testCase.has("list")
          ? cases.getParent().resolve(testCase.get("list").getAsString()).toString() : args[3]);
      JsonObject summary = new JsonObject();
      try {
        runCase(reportSet, testCase, cases.getParent(), summary);
      } catch (Unplaced e) {
        try (Writer w = new OutputStreamWriter(
            new FileOutputStream(new File(outDir, name + ".json")), StandardCharsets.UTF_8)) {
          w.write(new Gson().toJson(summary) + "\n");
        }
        System.out.println(name + ": " + summary);
        continue;
      } catch (Exception e) {
        try (Writer w = new OutputStreamWriter(
            new FileOutputStream(new File(outDir, name + ".error")), StandardCharsets.UTF_8)) {
          w.write(e.toString() + "\n");
        }
        System.out.println(name + ": " + e);
        continue;
      }
      try (Writer w = new OutputStreamWriter(
          new FileOutputStream(new File(outDir, name + ".bsxm")), StandardCharsets.UTF_8)) {
        new XmlReportSetExport().export(w, "UTF-8", reportSet, clements);
      }
      try (Writer w = new OutputStreamWriter(
          new FileOutputStream(new File(outDir, name + ".json")), StandardCharsets.UTF_8)) {
        w.write(new Gson().toJson(summary) + "\n");
      }
      System.out.println(name + ": " + summary);
    }
    System.exit(0);  // the local eBird servers' threads would keep the JVM running
  }

  /** Handwritten locations left to resolve: the case stops there. */
  static final class Unplaced extends Exception {}

  /** A place's names from the root, joined by "/"; null for none. */
  static String path(com.scythebill.birdlist.model.sighting.Location location) {
    if (location == null) {
      return null;
    }
    String parent = path(location.getParent());
    return parent == null ? location.getModelName() : parent + "/" + location.getModelName();
  }

  static ReportSet load(String path) throws Exception {
    ReportSet reportSet;
    try (BufferedReader r = new BufferedReader(reader(path))) {
      String first = r.readLine();
      String text = (first != null && first.startsWith("﻿") ? first.substring(1) : first);
      StringBuilder all = new StringBuilder(text == null ? "" : text).append('\n');
      char[] buffer = new char[1 << 16];
      int n;
      while ((n = r.read(buffer)) > 0) all.append(buffer, 0, n);
      reportSet = new XmlReportSetImport().importReportSet(new StringReader(all.toString()),
          clements, com.google.common.base.Optional.of(avilist), mappings);
    }
    injector.getInstance(OneTimeUpgradeProcessor.class).upgradeReportSet(reportSet);
    injector.getInstance(UpgraderProcessing.class).upgradeReportSet(reportSet);
    PredefinedLocationPopulator.populate(
        reportSet.getLocations(), injector.getInstance(PredefinedLocations.class));
    return reportSet;
  }

  static void runCase(ReportSet reportSet, JsonObject testCase, Path base, JsonObject summary)
      throws Exception {
    Taxonomy taxonomy = testCase.has("display")
        && testCase.get("display").getAsString().equals("avilist") ? avilist : clements;
    File file = base.resolve(testCase.get("file").getAsString()).toFile();
    PredefinedLocations predefined = injector.getInstance(PredefinedLocations.class);
    SightingsImporter<?> importer = switch (testCase.get("format").getAsString()) {
      case "myData" -> new EBirdMyDataImporter(reportSet, taxonomy, checklists, predefined, file);
      case "ebirdRecord" -> new EBirdImportImporter(reportSet, taxonomy, checklists, predefined, file);
      case "lifeList2023" -> new EBird2023LifeListImporter(reportSet, taxonomy, checklists, predefined, file);
      case "lifeList" -> new EBirdLifeListImporter(reportSet, taxonomy, checklists, predefined, file);
      case "scythebillCsv" -> new ScythebillImporter(reportSet, taxonomy, clements, avilist,
          checklists, predefined, file);
      case "spreadsheet" -> spreadsheetImporter(
          reportSet, taxonomy, predefined, file, testCase, summary);
      case "ebirdChecklist" -> new EBirdChecklistImporter(reportSet, taxonomy, checklists,
          predefined, file, checklistApi(base.resolve(testCase.get("ebirdApi").getAsString())));
      default -> throw new IllegalArgumentException(testCase.get("format").getAsString());
    };

    // ImportController.doImport: the importer's long-running task first (for a checklist:
    // asking eBird where it was)
    Runnable longRunning = importer.longRunningTask();
    if (longRunning != null) {
      longRunning.run();
    }

    // ImportController.beginImport
    Optional<String> initialCheck = Optional.ofNullable(importer.initialCheck().orNull());
    if (initialCheck.isPresent()) {
      throw new IllegalStateException("initialCheck: " + initialCheck.get());
    }
    if (importer.isMassExport()) {
      PartialDate nullDate = PartialDateIO.fromString(
          "1900-01-01");
      Set<PartialDate> existingDates = new LinkedHashSet<>();
      for (Sighting s : reportSet.getSightings(importer.getTaxonomy())) {
        if (s.getLocationId() != null
            && reportSet.getLocations().getLocation(s.getLocationId()).isPrivate()) {
          continue;
        }
        PartialDate date = s.getStoredDateAsPartial();
        existingDates.add(date == null ? nullDate : date);
      }
      ImportController.NewDates newDates =
          ImportController.computeNewDates(existingDates, importer.getAllDates());
      int after = newDates.newDates().size();
      int before = newDates.countBeforeRemovingExisting();
      summary.addProperty("newDates", after);
      summary.addProperty("datesInFile", before);
      if (after > 0 && after < before) {
        boolean onlyNew = !testCase.has("onlyNewDates")
            || testCase.get("onlyNewDates").getAsBoolean();
        if (onlyNew) {
          importer.onlyImportDatesIn(newDates.newDates());
        }
      }
    }

    // parseLocationsAndTaxa
    importer.beforeParseTaxonomyIds();
    Set<String> locationsBefore = ImportCleanup.snapshotLocationIds(reportSet);
    Set<String> tripsBefore = ImportCleanup.snapshotTripIds(reportSet);
    ParsedLocationIds parsedLocationIds = importer.parseLocationIds();
    Map<Object, TaxonImporter.TbdTaxon> allTbd = importer.parseTaxonomyIds();

    // resolveImportedTaxa (without offering other languages' names)
    JsonArray tbdOut = new JsonArray();
    Set<Object> ignored = new LinkedHashSet<>();
    JsonObject chosen = testCase.has("taxa") ? testCase.getAsJsonObject("taxa") : new JsonObject();
    for (Map.Entry<Object, TaxonImporter.TbdTaxon> entry : allTbd.entrySet()) {
      TaxonImporter.TbdTaxon tbd = entry.getValue();
      if (tbd.shouldIgnore()) {
        ignored.add(entry.getKey());
        continue;
      }
      if (Strings.isNullOrEmpty(tbd.commonName) && Strings.isNullOrEmpty(tbd.scientificName)) {
        continue;
      }
      tbdOut.add(String.valueOf(entry.getKey()));
      String key = String.valueOf(entry.getKey());
      if (chosen.has(key)) {
        importer.registerTaxon(entry.getKey(), new TaxonPossibilities(
            SightingTaxons.newSightingTaxon(chosen.get(key).getAsString()), true));
      }
    }
    importer.setIgnoredTaxonIds(ignored);
    summary.add("taxaToResolve", tbdOut);
    summary.addProperty("resolvedTaxa", importer.successfullyResolvedTaxa());

    // resolveImportedLocations
    // (a Scythebill CSV's handwritten text the importer couldn't place: recorded, in order,
    // and the case stops, as Pipit refuses such a file; other formats' places stop it with
    // an error)
    if (!parsedLocationIds.toBeResolvedNames().isEmpty()
        && !(importer instanceof ScythebillImporter)) {
      throw new IllegalStateException("locations to resolve: "
          + parsedLocationIds.toBeResolvedNames().keySet());
    }
    if (!parsedLocationIds.toBeResolvedNames().isEmpty()) {
      JsonArray unplaced = new JsonArray();
      for (Map.Entry<Object, ParsedLocationIds.TbdLocation> entry
          : parsedLocationIds.toBeResolvedNames().entrySet()) {
        ParsedLocationIds.TbdLocation tbd = entry.getValue();
        JsonObject place = new JsonObject();
        place.addProperty("key", String.valueOf(entry.getKey()));
        place.addProperty("name", tbd.name);
        place.addProperty("text", tbd.originalText);
        place.addProperty("parent", path(tbd.preferredParent));
        unplaced.add(place);
      }
      summary.add("locationsToResolve", unplaced);
      throw new Unplaced();
    }

    // parseSightings
    List<Sighting> imports = importer.parseSightings();
    summary.addProperty("sightingsFound", importer.getSightingsFoundCount());
    summary.addProperty("failed", importer.getFailedSightingsCount());
    summary.addProperty("merged", importer.getSightingsMergedCount());
    summary.addProperty("spuhsDropped", importer.getSightingsEBirdSpuhsDroppedCount());
    summary.addProperty("imported", imports.size());
    // Rows in taxonomies the list doesn't have (a Scythebill CSV's Taxonomy column)
    if (importer.getSightingsInMissingTaxonomiesCount() > 0) {
      summary.addProperty("inMissingTaxonomies", importer.getSightingsInMissingTaxonomiesCount());
      JsonArray missing = new JsonArray();
      importer.getMissingTaxonomyIds().forEach(missing::add);
      summary.add("missingTaxonomies", missing);
    }
    if (imports.isEmpty()) {
      throw new IllegalStateException("empty import");
    }
    // parseSightings, then: a list with observers asks who saw an import that doesn't say
    // (ImportChooseUsersPanel; its OK saves the choice as ChosenUsers)
    if (reportSet.getUserSet() != null && !importer.importContainedUserInformation()) {
      if (!testCase.has("users")) {
        throw new IllegalStateException("observers to choose");
      }
      ImmutableSet.Builder<User> chosenUsers = ImmutableSet.builder();
      for (JsonElement id : testCase.getAsJsonArray("users")) {
        chosenUsers.add(reportSet.getUserSet().userById(id.getAsString()));
      }
      ImmutableSet<User> users = chosenUsers.build();
      ChosenUsers preference = new ChosenUsers();
      preference.setUsers(users);
      var gson = new GsonBuilder().setPrettyPrinting().create();
      String text = reportSet.getPreferencesJson();
      JsonObject json = text == null || text.isEmpty()
          ? new JsonObject() : JsonParser.parseString(text).getAsJsonObject();
      json.add(ChosenUsers.class.getCanonicalName(), gson.toJsonTree(preference));
      reportSet.setPreferencesJson(gson.toJson(json), true);
      for (Sighting sighting : imports) {
        sighting.getSightingInfo().setUsers(users);
      }
      summary.addProperty("choseObservers", true);
    }

    int countDuplicates = countDuplicates(reportSet, imports);
    summary.addProperty("duplicatesFlagged", countDuplicates);
    String duplicates = testCase.has("duplicates")
        ? testCase.get("duplicates").getAsString() : "importAll";
    List<Sighting> toRemove = ImmutableList.of();
    boolean flagged = countDuplicates > 0 && countDuplicates > (2 * (imports.size() * 0.0001));
    // checkDuplicatesWithUsers, then its questions as the case answers them
    String step = "plain";
    if (reportSet.getUserSet() != null) {
      int[] overlap = flagged ? userOverlap(reportSet, imports, false) : new int[4];
      if (!flagged || total(overlap) == 0) {
        step = "none";
      } else if (!sameOrSuperset(overlap)) {
        int[] withLocation = userOverlap(reportSet, imports, true);
        boolean byLocation = false;
        step = "observers";
        if (total(withLocation) != total(overlap)) {
          float ratio = ((float) total(withLocation)) / total(overlap);
          summary.addProperty("locationsQuestion", total(withLocation) == 0 ? "all"
              : ratio < 0.1 ? "aFew" : ratio < 0.5 ? "many" : ratio < 0.95 ? "most" : "nearlyAll");
          String locations = testCase.get("locations").getAsString();
          if (locations.equals("separate")) {
            if (total(withLocation) == 0) {
              step = "none";
            } else if (sameOrSuperset(withLocation)) {
              step = "dropByLocation";
              imports = dropDuplicatesByTaxonomy(reportSet, importer.getTaxonomy(), imports, true);
            } else {
              byLocation = true;
            }
          } else if (!locations.equals("merge")) {
            throw new IllegalArgumentException(locations);
          }
        }
        if (step.equals("observers")) {
          switch (testCase.get("observers").getAsString()) {
            case "merge" -> {
              List<List<Sighting>> merged = mergeObservers(reportSet, imports, byLocation);
              imports = merged.get(0);
              toRemove = merged.get(1);
            }
            case "import" -> toRemove = findExistingDuplicates(reportSet, imports, byLocation);
            case "existing" ->
                imports = dropDuplicatesByTaxonomy(reportSet, importer.getTaxonomy(), imports, byLocation);
            default -> throw new IllegalArgumentException(testCase.get("observers").getAsString());
          }
        }
      }
    }
    summary.addProperty("duplicatesStep", step);
    // checkDuplicatesWithoutUsers
    if (step.equals("plain") && flagged) {
      switch (duplicates) {
        case "drop" -> {
          if (countDuplicates != imports.size()) {
            imports = dropDuplicatesByTaxonomy(reportSet, importer.getTaxonomy(), imports, false);
          }
        }
        case "overwrite" -> toRemove = findExistingDuplicates(reportSet, imports, false);
        case "importAll" -> {}
        default -> throw new IllegalArgumentException(duplicates);
      }
    }
    summary.addProperty("removed", toRemove.size());
    summary.addProperty("added", imports.size());

    // finishImport
    reportSet.mutator().adding(imports).removing(toRemove).mutate();
    for (Map.Entry<VisitInfoKey, VisitInfo> entry
        : importer.getAccumulatedVisitInfoMap().entrySet()) {
      VisitInfoKey key = entry.getKey();
      VisitInfo visitInfo = entry.getValue();
      if (key.startTime() == null && visitInfo.observationType().getRequiredFields()
          .contains(VisitInfo.VisitField.START_TIME)) {
        visitInfo = visitInfo.asBuilder()
            .withObservationType(VisitInfo.ObservationType.HISTORICAL).build();
      }
      reportSet.putVisitInfo(key, visitInfo);
    }
    ImportCleanup.cleanUnneededLocationsAndTrips(reportSet, locationsBefore, tripsBefore);
    JsonArray sps = new JsonArray();
    for (SightingTaxon taxon : importer.getSpToResolve()) {
      if (!(taxonomy instanceof MappedTaxonomy)
          || taxon.resolve(taxonomy).getType() == SightingTaxon.Type.SP) {
        sps.add(String.join("/", taxon.getIds()));
      }
    }
    summary.add("spToResolve", sps);
  }

  /** ImportMenuPanel.doImportSpreadsheet, with ImportColumnsPanel's choices made in advance. */
  static SpreadsheetImporter spreadsheetImporter(ReportSet reportSet, Taxonomy taxonomy,
      PredefinedLocations predefined, File file, JsonObject testCase, JsonObject summary)
      throws IOException {
    SpreadsheetTable table = SpreadsheetTable.read(
        file, testCase.has("sheet") ? testCase.get("sheet").getAsString() : null);
    ColumnGuesser.Guess guess = ColumnGuesser.guess(
        table, new PlaceHeaders(reportSet, taxonomy, predefined));
    ColumnMapping mapping = guess.mapping();
    if (testCase.has("columns")) {
      for (Map.Entry<String, JsonElement> entry : testCase.getAsJsonObject("columns").entrySet()) {
        ColumnMapping.Target target = null;
        if (!entry.getValue().isJsonNull()) {
          String[] parts = entry.getValue().getAsString().split(":", 2);
          target = switch (SpreadsheetField.valueOf(parts[0])) {
            case LOCATION_LEVEL -> ColumnMapping.Target.locationLevel(Integer.parseInt(parts[1]));
            case PLACE_SEEN -> {
              String[] added = parts[1].split("\\+", 2);
              if (added.length == 2) {  // as NewLocationDialog makes it
                Location parent = reportSet.getLocations().getLocation(added[0]);
                if (parent == null) {
                  throw new IllegalArgumentException("no location " + added[0]);
                }
                yield ColumnMapping.Target.newPlaceSeen(
                    Location.builder().setName(added[1]).setParent(parent).build());
              }
              if (reportSet.getLocations().getLocation(parts[1]) == null) {
                throw new IllegalArgumentException("no location " + parts[1]);
              }
              yield ColumnMapping.Target.placeSeen(parts[1]);
            }
            default -> ColumnMapping.Target.of(SpreadsheetField.valueOf(parts[0]));
          };
        }
        mapping = mapping.with(Integer.parseInt(entry.getKey()), target);
      }
    }
    JsonObject sheet = new JsonObject();
    Gson gson = new Gson();
    sheet.add("sheets", gson.toJsonTree(SpreadsheetTable.sheetNames(file)));
    JsonArray kinds = new JsonArray();
    JsonObject placesSeen = new JsonObject();
    for (int i = 0; i < table.columnCount(); i++) {
      kinds.add(guess.kindOf(i).name());
      ColumnMapping.Target target = guess.mapping().targetOf(i);
      if (target != null && target.field() == SpreadsheetField.PLACE_SEEN) {
        placesSeen.addProperty(Integer.toString(i), target.locationId());
      }
    }
    sheet.add("kinds", kinds);
    sheet.add("placesSeen", placesSeen);
    sheet.add("header", gson.toJsonTree(mapping.rewriteHeader(table.header())));
    JsonArray rows = new JsonArray();
    for (List<SpreadsheetTable.SpreadsheetCell> row : table.rows()) {
      rows.add(gson.toJsonTree(mapping.formatRow(row)));
    }
    sheet.add("rows", rows);
    summary.add("spreadsheet", sheet);
    return new SpreadsheetImporter(reportSet, taxonomy, clements, avilist, checklists,
        predefined, file, table, mapping);
  }

  // ImportController.SightingFunnel, countDuplicates, dropDuplicates, findExistingDuplicates
  enum SightingFunnel implements Funnel<Sighting> {
    INSTANCE;

    @Override
    public void funnel(Sighting from, PrimitiveSink into) {
      PartialDate dateAsPartial = from.getStartDateAsPartial();
      if (dateAsPartial != null) {
        field(dateAsPartial, PartialField.DAY, into);
        field(dateAsPartial, PartialField.MONTH, into);
        field(dateAsPartial, PartialField.YEAR, into);
      } else {
        into.putInt(-1);
        into.putInt(-1);
        into.putInt(-1);
      }
      LocalTime time = from.getStoredTimeAsPartial();
      if (time != null) {
        into.putInt(time.getHour());
        into.putInt(time.getMinute());
      } else {
        into.putInt(-1);
        into.putInt(-1);
      }
      into.putUnencodedChars(from.getTaxonomy().getId());
      into.putInt(from.getTaxon().getType().ordinal());
      for (String id : from.getTaxon().getIds()) {
        into.putUnencodedChars(id);
      }
    }

    private static void field(PartialDate partial, PartialField field,
        PrimitiveSink into) {
      into.putInt(partial.isSupported(field) ? partial.get(field) : -1);
    }
  }

  static int countDuplicates(ReportSet reportSet, List<Sighting> imports) {
    if (reportSet.getSightings().isEmpty()) {
      return 0;
    }
    BloomFilter<Sighting> filter = BloomFilter.create(
        SightingFunnel.INSTANCE, reportSet.getSightings().size() + imports.size(), 0.0001);
    for (Sighting sighting : reportSet.getSightings()) {
      filter.put(sighting);
    }
    int count = 0;
    for (Sighting imported : imports) {
      if (filter.mightContain(imported)) {
        count++;
      }
    }
    return count;
  }

  static Function<Sighting, ImportController.DuplicateSightingKey> key(boolean byLocation) {
    return byLocation
        ? ImportController.DuplicateSightingKey::forSightingWithLocation
        : ImportController.DuplicateSightingKey::forSighting;
  }

  /**
   * ImportController.dropDuplicates: each taxonomy's sightings compared on their own, birds in
   * the importer's taxonomy; in the import's order.
   */
  static List<Sighting> dropDuplicatesByTaxonomy(
      ReportSet reportSet, Taxonomy importTaxonomy, List<Sighting> imports, boolean byLocation) {
    Map<Taxonomy, List<Sighting>> byTaxonomy = new LinkedHashMap<>();
    for (Sighting imported : imports) {
      Taxonomy taxonomy = com.scythebill.birdlist.model.taxa.TaxonUtils.areCompatible(
          imported.getTaxonomy(), importTaxonomy) ? importTaxonomy : imported.getTaxonomy();
      byTaxonomy.computeIfAbsent(taxonomy, unused -> new ArrayList<>()).add(imported);
    }
    if (byTaxonomy.size() <= 1) {
      return dropDuplicates(reportSet, importTaxonomy, imports, byLocation);
    }
    Set<Sighting> kept = Sets.newIdentityHashSet();
    byTaxonomy.forEach((taxonomy, group) ->
        kept.addAll(dropDuplicates(reportSet, taxonomy, group, byLocation)));
    List<Sighting> inOrder = new ArrayList<>();
    for (Sighting imported : imports) {
      if (kept.contains(imported)) {
        inOrder.add(imported);
      }
    }
    return inOrder;
  }

  static List<Sighting> dropDuplicates(
      ReportSet reportSet, Taxonomy taxonomy, List<Sighting> imports, boolean byLocation) {
    Function<Sighting, ImportController.DuplicateSightingKey> key = key(byLocation);
    Set<ImportController.DuplicateSightingKey> importedKeys = new HashSet<>();
    for (Sighting imported : imports) {
      ImportController.DuplicateSightingKey k = key.apply(imported);
      if (k != null) {
        importedKeys.add(k);
      }
    }
    Function<SightingTaxon, SightingTaxon> taxonMapper = taxonomy instanceof MappedTaxonomy
        ? taxon -> taxon.resolve(taxonomy).getSightingTaxon() : Function.identity();
    Multimap<ImportController.DuplicateSightingKey, SightingTaxon> existing =
        HashMultimap.create();
    for (Sighting sighting : reportSet.getSightings(taxonomy)) {
      ImportController.DuplicateSightingKey k = key.apply(sighting);
      if (k != null && importedKeys.contains(k)) {
        existing.put(k, taxonMapper.apply(sighting.getTaxon()));
      }
    }
    List<Sighting> kept = new ArrayList<>();
    for (Sighting imported : imports) {
      ImportController.DuplicateSightingKey k = key.apply(imported);
      if (k == null || !existing.containsEntry(k, taxonMapper.apply(imported.getTaxon()))) {
        kept.add(imported);
      }
    }
    return kept;
  }

  /** The existing sightings an import could duplicate, by key and taxon (the last wins). */
  static HashBasedTable<ImportController.DuplicateSightingKey, SightingTaxon, Sighting> existing(
      ReportSet reportSet, List<Sighting> imports, boolean byLocation) {
    Set<ImportController.DuplicateSightingKey> keys = new HashSet<>();
    for (Sighting imported : imports) {
      ImportController.DuplicateSightingKey k = key(byLocation).apply(imported);
      if (k != null) {
        keys.add(k);
      }
    }
    HashBasedTable<ImportController.DuplicateSightingKey, SightingTaxon, Sighting> found =
        HashBasedTable.create();
    for (Sighting sighting : reportSet.getSightings()) {
      ImportController.DuplicateSightingKey k = key(byLocation).apply(sighting);
      if (k != null && keys.contains(k)) {
        found.put(k, sighting.getTaxon(), sighting);
      }
    }
    return found;
  }

  /** getUserOverlapStats: same users, existing a superset, a subset, different. */
  static int[] userOverlap(ReportSet reportSet, List<Sighting> imports, boolean byLocation) {
    var found = existing(reportSet, imports, byLocation);
    int[] stats = new int[4];
    for (Sighting imported : imports) {
      ImportController.DuplicateSightingKey k = key(byLocation).apply(imported);
      Sighting sighting = k == null ? null : found.get(k, imported.getTaxon());
      if (sighting != null) {
        Set<User> existingUsers = sighting.getSightingInfo().getUsers();
        Set<User> importedUsers = imported.getSightingInfo().getUsers();
        if (existingUsers.equals(importedUsers)) {
          stats[0]++;
        } else if (existingUsers.containsAll(importedUsers)) {
          stats[1]++;
        } else if (importedUsers.containsAll(existingUsers)) {
          stats[2]++;
        } else {
          stats[3]++;
        }
      }
    }
    return stats;
  }

  static int total(int[] stats) {
    return stats[0] + stats[1] + stats[2] + stats[3];
  }

  static boolean sameOrSuperset(int[] stats) {
    return stats[2] == 0 && stats[3] == 0;
  }

  /** mergeObservers: the imports (with merged copies of existing ones), and what goes. */
  static List<List<Sighting>> mergeObservers(
      ReportSet reportSet, List<Sighting> imports, boolean byLocation) {
    var found = existing(reportSet, imports, byLocation);
    List<Sighting> modified = new ArrayList<>();
    List<Sighting> removed = new ArrayList<>();
    for (Sighting imported : imports) {
      ImportController.DuplicateSightingKey k = key(byLocation).apply(imported);
      Sighting sighting = k == null ? null : found.get(k, imported.getTaxon());
      if (sighting == null) {
        modified.add(imported);
      } else if (!sighting.getSightingInfo().getUsers()
          .equals(imported.getSightingInfo().getUsers())) {
        Sighting.Builder merged = sighting.asBuilder();
        merged.getSightingInfo().setUsers(Sets.union(
            sighting.getSightingInfo().getUsers(), imported.getSightingInfo().getUsers()));
        modified.add(merged.build());
        removed.add(sighting);
      }
    }
    return List.of(modified, removed);
  }

  static List<Sighting> findExistingDuplicates(
      ReportSet reportSet, List<Sighting> imports, boolean byLocation) {
    Multimap<ImportController.DuplicateSightingKey, SightingTaxon> imported =
        HashMultimap.create();
    for (Sighting sighting : imports) {
      ImportController.DuplicateSightingKey k = key(byLocation).apply(sighting);
      if (k != null) {
        imported.put(k, sighting.getTaxon());
      }
    }
    List<Sighting> existing = new ArrayList<>();
    for (Sighting sighting : reportSet.getSightings()) {
      ImportController.DuplicateSightingKey k = key(byLocation).apply(sighting);
      if (imported.containsEntry(k, sighting.getTaxon())) {
        existing.add(sighting);
      }
    }
    return existing;
  }

  /**
   * Scythebill's EBirdChecklistApi, against a local server answering from recorded responses:
   * {dir}/product/checklist/view/S1.json for /ebird/v2/product/checklist/view/S1 (a missing
   * file is a 404, an empty one an empty answer).
   */
  static EBirdChecklistApi checklistApi(Path responses) throws IOException {
    com.sun.net.httpserver.HttpServer server = com.sun.net.httpserver.HttpServer.create(
        new java.net.InetSocketAddress("127.0.0.1", 0), 0);
    server.createContext("/ebird/v2/", exchange -> {
      String path = exchange.getRequestURI().getPath().substring("/ebird/v2/".length());
      java.nio.file.Path file = responses.resolve(path + ".json");
      if (java.nio.file.Files.exists(file)) {
        byte[] body = java.nio.file.Files.readAllBytes(file);
        exchange.sendResponseHeaders(200, body.length == 0 ? -1 : body.length);
        if (body.length > 0) {
          exchange.getResponseBody().write(body);
        }
      } else {
        exchange.sendResponseHeaders(404, -1);
      }
      exchange.close();
    });
    server.start();
    return new EBirdChecklistApi(new Gson(),
        org.apache.http.impl.client.HttpClients.createDefault(),
        "http://127.0.0.1:" + server.getAddress().getPort(), "oracle");
  }

  static Reader reader(String path) throws IOException {
    return new InputStreamReader(new FileInputStream(path), StandardCharsets.UTF_8);
  }

  /** The TaxonomyMappingLoaders that ApplicationModule registers. */
  static Set<TaxonomyMappingLoader> loaders(Path appResources) throws IOException {
    Path module = appResources.resolve(
        "../java/com/scythebill/birdlist/app/ApplicationModule.java").normalize();
    String source = java.nio.file.Files.readString(module);
    Pattern loader = Pattern.compile(
        "new\\s+TaxonomyMappingLoader\\(\\s*\"([^\"]+)\"\\s*,\\s*Resources\\.asCharSource\\("
            + "\\s*Resources\\.getResource\\(\\s*\"([^\"]+)\"\\s*\\)"
            + "(?:[^;]*?Resources\\.getResource\\(\\s*\"([^\"]+)\"\\s*\\))?[^;]*;",
        Pattern.DOTALL);
    Matcher m = loader.matcher(source);
    Set<TaxonomyMappingLoader> result = new HashSet<>();
    while (m.find()) {
      File main = appResources.resolve(m.group(2)).toFile();
      File ssp = m.group(3) == null ? null : appResources.resolve(m.group(3)).toFile();
      result.add(new TaxonomyMappingLoader(m.group(1), Files.asCharSource(main, Charsets.UTF_8),
          ssp == null ? null : Files.asCharSource(ssp, Charsets.UTF_8)));
    }
    return result;
  }
}
