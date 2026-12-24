// Prints reports through Scythebill's own HtmlOutput, as its Print button does, and lists the
// checklist Scythebill finds for each place (Checklists.getChecklist):
//   PrintOracle taxon.xml avilist.xml appResources in.bsxm print cases.jsonl outDir
//   PrintOracle taxon.xml avilist.xml appResources in.bsxm xlsx cases.jsonl outDir
//   PrintOracle taxon.xml avilist.xml appResources in.bsxm checklists out.jsonl
//   PrintOracle taxon.xml avilist.xml appResources in.bsxm family cases.jsonl outDir
// Each print case is one line of JSON:
//   {"name", "query": {stored query}, "display": "clements"|"avilist", "depth",
//    (display may also be a list taxonomy's id) "fileName", "date", "namesOrder": ScientificOrCommon, "options": ReportPrintPreferences}
// and is written to outDir/<name>.html. Everything PrintAction does is here, with the
// ReportsPanel query executor it is given (the query restored as StoredQueries restores it,
// the single location's checklist, QueryPreferences' countable predicate) and with the date
// and file name taken from the case. The xlsx mode does what SaveAsXlsAction does instead
// (options: ReportSpreadsheetPreferences), to outDir/<name>.xlsx.
// The checklists mode writes, for every place in use in the list and every synthetic place,
// in both taxonomies, the checklist's size and a SHA-256 of its sorted "taxon=STATUS" lines
// (and for a synthetic place, the codes its checklist is the union of).
// The status mode writes, for each of ChecklistStatusReportPanel's choices in both
// taxonomies, the places it lists (id, whether the checklist is custom) with their species.
// The ticks mode writes outDir/<name>.json: TotalTicksProcessor's ticks per country, state
// and county for the case's query.
// The lifers mode writes outDir/<name>.json: LifersMapComputation's result (see writeLifers).
// The range mode writes outDir/<name>.json: every species' range map in the case's taxonomy
// (LifersMapComputation.forSingleTaxon, as SpeciesRangeResult runs it; see writeRange).
// The timeline mode writes outDir/<name>.json: TimelineData for the case's query.
// The years mode writes outDir/<name>.json: YearComparisonProcessor's result for the case's
// query and year range ("from", "to").
// The splits mode writes outDir/<name>.jsonl: SplitsAndLumpsProcessor's result for each
// version the case's taxonomy offers (app resources must be on the classpath).
// The family mode writes outDir/<name>.json: the checklist's places (sorted ids), whether there
// is a checklist, [id, seen, total] for each ORDER, FAMILY and GENUS in taxonomic order, and the
// seen and total species.
// Compiled into Scythebill's reports package (it uses package-private classes); see run.sh.
package com.scythebill.birdlist.ui.panels.reports;

import com.google.common.collect.ImmutableList;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.inject.AbstractModule;
import com.google.inject.Guice;
import com.google.inject.Injector;
import com.google.inject.Provides;
import com.google.inject.Singleton;
import com.scythebill.birdlist.model.checklist.Checklist;
import com.scythebill.birdlist.model.checklist.Checklists;
import com.scythebill.birdlist.model.query.QueryProcessor;
import com.scythebill.birdlist.model.query.QueryResults;
import com.scythebill.birdlist.model.query.SyntheticLocations;
import com.scythebill.birdlist.model.sighting.Location;
import com.scythebill.birdlist.model.sighting.PredefinedLocationPopulator;
import com.scythebill.birdlist.model.sighting.PredefinedLocations;
import com.scythebill.birdlist.model.sighting.ReportSet;
import com.scythebill.birdlist.model.sighting.SightingTaxon;
import com.scythebill.birdlist.model.sighting.upgrades.OneTimeUpgradeProcessor;
import com.scythebill.birdlist.model.sighting.upgrades.UpgraderModule;
import com.scythebill.birdlist.model.sighting.upgrades.UpgraderProcessing;
import com.scythebill.birdlist.model.taxa.MappedTaxonomy;
import com.scythebill.birdlist.model.taxa.Taxon;
import com.scythebill.birdlist.model.taxa.Taxonomy;
import com.scythebill.birdlist.model.taxa.TaxonomyMappings;
import com.scythebill.birdlist.model.taxa.names.NamesPreferences.ScientificOrCommon;
import com.scythebill.birdlist.model.xml.XmlReportSetImport;
import com.scythebill.birdlist.model.xml.XmlTaxonImport;
import com.scythebill.birdlist.ui.io.HtmlOutput;
import com.scythebill.birdlist.ui.io.ReportXlsOutput;
import com.scythebill.birdlist.ui.messages.Messages;
import com.scythebill.birdlist.ui.messages.Messages.Name;
import com.scythebill.birdlist.ui.util.LocationNames;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.security.MessageDigest;
import java.util.*;

public class PrintOracle {
  static Checklists CHECKLISTS;

  public static void main(String[] args) throws Exception {
    Locale.setDefault(Locale.US);
    // As ApplicationModule does: built-in places' display names, and synthetic regions' names
    // (from i18n/ next to taxon.xml).
    com.scythebill.birdlist.model.sighting.LocationDisplayNames.INSTANCE.setProvider(
        com.scythebill.birdlist.model.sighting.ResourceBundleLocationDisplayNames.INSTANCE);
    com.scythebill.birdlist.model.query.SyntheticLocationTranslations.INSTANCE.install(
        Files.readString(Paths.get(args[0]).resolveSibling("i18n/synthetic-locations-en.csv")));
    Taxonomy clements;
    try (Reader r = QueryOracle.reader(args[0])) {
      clements = new XmlTaxonImport().importTaxa(r);
    }
    MappedTaxonomy avilist;
    try (Reader r = QueryOracle.reader(args[1])) {
      avilist = new XmlTaxonImport().importMappedTaxa(r, clements);
    }
    Injector injector = Guice.createInjector(new UpgraderModule(), new AbstractModule() {
      @Provides @Singleton PredefinedLocations predefinedLocations() {
        return PredefinedLocations.loadAndParse();
      }
    });
    Checklists checklists = injector.getInstance(Checklists.class);
    CHECKLISTS = checklists;
    TaxonomyMappings mappings = new TaxonomyMappings(
        QueryOracle.loaders(Paths.get(args[2])), checklists);

    ReportSet reportSet;
    try (BufferedReader r = new BufferedReader(QueryOracle.reader(args[3]))) {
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
    var syntheticLocations = new SyntheticLocations(reportSet.getLocations());

    if (args[4].equals("checklists")) {
      writeChecklists(reportSet, syntheticLocations, checklists, clements, avilist, args[5]);
      return;
    }
    if (args[4].equals("patches")) {
      // The year comparison's suggested places (PatchSuggestions): visits to each place, and
      // the suggestions, narrowest first
      var visits = PatchSuggestions.countVisits(reportSet);
      JsonObject out = new JsonObject();
      JsonObject counts = new JsonObject();
      new TreeMap<>(visits.entrySet().stream().collect(java.util.stream.Collectors.toMap(
          e -> e.getKey().getId(), Map.Entry::getValue))).forEach(counts::addProperty);
      out.add("visits", counts);
      var suggested = new com.google.gson.JsonArray();
      for (Location place : PatchSuggestions.suggest(visits)) {
        suggested.add(place.getId());
      }
      out.add("suggestions", suggested);
      Files.writeString(Paths.get(args[5]), out.toString());
      return;
    }
    if (args[4].equals("describe")) {
      // The species info pop-up's text (SpeciesInfoDescriber.toHtmlAndPlainText, as the
      // lifers map's list asks for it: no checklist, no supplement) for every 40th species of
      // each taxonomy, alternately with and without the family line
      var describer = new com.scythebill.birdlist.ui.panels.SpeciesInfoDescriber(
          clements, avilist, new com.scythebill.birdlist.model.taxa.names.NamesPreferences());
      var display = new com.scythebill.birdlist.ui.panels.SpeciesInfoDescriber.Display(
          false, true, new com.scythebill.birdlist.ui.panels.SpeciesInfoDescriber.Palette(
              java.awt.Color.GRAY, java.awt.Color.BLUE));
      List<Taxonomy> taxonomies = new ArrayList<>(List.of(clements, avilist));
      taxonomies.addAll(reportSet.extendedTaxonomies());
      JsonObject out = new JsonObject();
      for (Taxonomy taxonomy : taxonomies) {
        var described = new com.google.gson.JsonArray();
        List<com.scythebill.birdlist.model.taxa.Species> species = new ArrayList<>();
        com.scythebill.birdlist.model.taxa.TaxonUtils.visitTaxa(taxonomy, taxon -> {
          if (taxon.getType() == Taxon.Type.species) {
            species.add((com.scythebill.birdlist.model.taxa.Species) taxon);
            return false;
          }
          return true;
        });
        for (int i = 0; i < species.size(); i += 40) {
          var one = species.get(i);
          boolean includeFamily = (i / 40) % 2 == 0;
          var text = describer.toHtmlAndPlainText(
              com.scythebill.birdlist.model.sighting.SightingTaxons.newResolved(one),
              reportSet, null, null, includeFamily, null, display);
          var row = new com.google.gson.JsonArray();
          row.add(one.getId());
          row.add(includeFamily);
          row.add(text.plainText());
          described.add(row);
        }
        out.add(taxonomy.getId(), described);
      }
      Files.writeString(Paths.get(args[5]), out.toString());
      return;
    }
    if (args[4].equals("status")) {
      writeChecklistStatus(reportSet, checklists, clements, avilist, args[5]);
      return;
    }

    var eventBus = new com.google.common.eventbus.EventBus();
    var taxonomyStore = new com.scythebill.birdlist.ui.events.TaxonomyStore(eventBus, clements,
        avilist, new com.scythebill.birdlist.ui.events.TaxonomyPreferences(), reportSet,
        com.scythebill.birdlist.ui.prefs.ReportSetPreference.staticValue(
            new com.scythebill.birdlist.ui.events.TaxonomyPreferences.PerReportSet()));
    var locationNames = new LocationNames(
        new com.scythebill.birdlist.ui.panels.UIPreferences(),
        new com.scythebill.birdlist.model.taxa.names.NamesPreferences());
    var defaultUserStore = new com.scythebill.birdlist.ui.events.DefaultUserStore(eventBus,
        reportSet, com.scythebill.birdlist.ui.prefs.ReportSetPreference.staticValue(
            new com.scythebill.birdlist.ui.events.UserPreferences.PerReportSet()),
        new com.scythebill.birdlist.ui.uptodate.UpToDatePreferences());
    var factory = new QueryFieldFactory(reportSet, taxonomyStore, null, null, locationNames,
        syntheticLocations, null, defaultUserStore);
    var queryPreferences = new QueryPreferences(new UndescribedTaxa());
    java.lang.reflect.Field locationType =
        LocationQueryField.Value.class.getDeclaredField("type");
    locationType.setAccessible(true);
    String mode = args[4];
    File outDir = new File(args[6]);
    outDir.mkdirs();

    for (String line : Files.readAllLines(Paths.get(args[5]), StandardCharsets.UTF_8)) {
      if (line.isBlank()) continue;
      JsonObject testCase = JsonParser.parseString(line).getAsJsonObject();
      String display = testCase.get("display").getAsString();
      // avilist, clements, or the id of one of the list's own taxonomies (mammals, say)
      Taxonomy taxonomy = display.equals("avilist") ? avilist
          : display.equals("clements") ? clements
          : com.scythebill.birdlist.model.sighting.ReportSetExtensions.getExtendedTaxonomy(
              reportSet, display);
      taxonomyStore.setTaxonomy(taxonomy);
      Taxon.Type depth = Taxon.Type.valueOf(testCase.get("depth").getAsString());
      JsonObject query = testCase.getAsJsonObject("query");
      List<QueryFieldFactory.QueryFieldValue> fields = new ArrayList<>();
      List<CompositeQueryDefinition.BooleanOperation> operations = new ArrayList<>();
      CompositeQueryDefinition.BooleanOperation legacy = query.has("type")
          ? CompositeQueryDefinition.BooleanOperation.valueOf(query.get("type").getAsString())
          : null;
      for (var element : query.get("fields").getAsJsonArray()) {
        var object = element.getAsJsonObject();
        var fieldType = QueryFieldFactory.QueryFieldType.valueOf(
            object.get("type").getAsString());
        fields.add(fieldType.parseValue(factory, object.get("value")));
        var operation = object.has("bool")
            ? CompositeQueryDefinition.BooleanOperation.valueOf(object.get("bool").getAsString())
            : legacy;
        operations.add(operation == null
            ? CompositeQueryDefinition.BooleanOperation.ALL : operation);
      }
      var restored = new StoredQueries.RestoredQuery(operations, fields);

      // QueryPanel.getLocations, getRootLocation and getReportHints, from the restored fields.
      Set<Location> locations = new HashSet<>();
      Location rootLocation = null;
      int locationFields = 0;
      EnumSet<ReportHints> reportHints = EnumSet.noneOf(ReportHints.class);
      List<String> names = new ArrayList<>();
      List<String> abbreviations = new ArrayList<>();
      for (int i = 0; i < fields.size(); i++) {
        var field = fields.get(i);
        boolean never = operations.get(i) == CompositeQueryDefinition.BooleanOperation.NEVER
            || operations.get(i) == CompositeQueryDefinition.BooleanOperation.NEVER_ALL;
        field.name().transform(s -> never
            ? Messages.getFormattedMessage(Name.NEVER_FORMAT, s) : s).toJavaUtil()
            .ifPresent(names::add);
        field.abbreviation().transform(s -> never
            ? Messages.getFormattedMessage(Name.NEVER_FORMAT, s) : s).toJavaUtil()
            .ifPresent(abbreviations::add);
        if (field instanceof LocationQueryField.Value value) {
          Location location = value.id == null ? null : reportSet.getLocations().getLocation(value.id);
          if (location == null && value.id != null) {
            location = syntheticLocations.byId(value.id);
          }
          locations.add(location);
          locationFields++;
          Object type = locationType.get(value);
          rootLocation = location != null
              && (((Enum<?>) type).name().equals("IN") || ((Enum<?>) type).name().equals("IS"))
              ? location : null;
        }
        if (!field.isNoOp()) {
          switch (field.getType()) {
            case LOCATION -> reportHints.add(ReportHints.LOCATION_RESTRICTION);
            case SPECIES_STATUS -> reportHints.add(ReportHints.SPECIES_STATUS_RESTRICTION);
            case DATE -> reportHints.add(ReportHints.DATE_RESTRICTION);
            default -> {}
          }
        }
      }
      if (locationFields > 1) {
        rootLocation = null;
      }
      String joinedNames = String.join(" ", names);
      String joinedAbbreviations = String.join("-", abbreviations).replace(File.separatorChar, '-');
      com.google.common.base.Optional<String> reportName = joinedNames.isEmpty()
          ? com.google.common.base.Optional.absent()
          : com.google.common.base.Optional.of(joinedNames);
      com.google.common.base.Optional<String> reportAbbreviation = joinedAbbreviations.isEmpty()
          ? com.google.common.base.Optional.absent()
          : com.google.common.base.Optional.of(joinedAbbreviations);

      if (mode.equals("family")) {
        writeFamily(testCase, reportSet, taxonomy, restored, fields, operations, locations,
            queryPreferences, checklists, outDir);
        continue;
      }
      if (mode.equals("ticks")) {
        writeTicks(testCase, reportSet, taxonomy, restored, queryPreferences, outDir,
            locationNames);
        continue;
      }
      if (mode.equals("lifers")) {
        writeLifers(testCase, reportSet, taxonomy, restored, fields, operations, locations,
            queryPreferences, outDir);
        continue;
      }
      if (mode.equals("range")) {
        writeRange(testCase, reportSet, taxonomy, outDir);
        continue;
      }
      if (mode.equals("timeline")) {
        writeTimeline(testCase, reportSet, taxonomy, restored, queryPreferences, outDir);
        continue;
      }
      if (mode.equals("years")) {
        writeYears(testCase, reportSet, taxonomy, restored, queryPreferences, outDir,
            rootLocation, locationNames);
        continue;
      }
      if (mode.equals("splits")) {
        writeSplits(testCase, reportSet, taxonomy, taxonomy == avilist, restored,
            queryPreferences, outDir);
        continue;
      }

      JsonObject options = testCase.getAsJsonObject("options");
      Checklist singleChecklist = null;
      if (locations.size() == 1) {
        Location location = locations.iterator().next();
        if (location != null) {
          singleChecklist = checklists.getChecklist(reportSet, taxonomy, location);
        }
      }
      if (mode.equals("xlsx")) {
        writeSpreadsheet(testCase, options, reportSet, taxonomy, depth, restored,
            queryPreferences, singleChecklist, rootLocation, reportHints, locationNames,
            new File(outDir, testCase.get("name").getAsString() + ".xlsx"));
        continue;
      }
      if (mode.equals("csv")) {
        // ScythebillCsvExportAction: ReportsPanel's query, in the display taxonomy and depth
        // "all": "Scythebill CSV (all taxonomies)", with the incompatible sightings, the birds
        // in the bird taxonomy shown or else "birds" (the preferred one)
        boolean allTaxonomies = testCase.has("all") && testCase.get("all").getAsBoolean();
        QueryProcessor processor = new QueryProcessor(reportSet, taxonomy, singleChecklist, null);
        processor.keepInvalidSightingsAfterUpdate();
        if (allTaxonomies) {
          processor.includingIncompatibleSightings();
        }
        QueryResults csvResults = processor.runQuery(
            restored.rawQueryDefinition(taxonomy, reportSet, depth),
            restored.countablePredicate(taxonomy, queryPreferences), depth);
        var export = new com.scythebill.birdlist.model.export.FullReportExport();
        if (testCase.has("excel") && testCase.get("excel").getAsBoolean()) {
          export.useExcelCompatibleCsv();
        }
        var csvSink = com.google.common.io.Files.asByteSink(
            new File(outDir, testCase.get("name").getAsString() + ".csv"));
        if (allTaxonomies) {
          Taxonomy birds = taxonomy == clements || taxonomy == avilist ? taxonomy
              : testCase.get("birds").getAsString().equals("clements") ? clements : avilist;
          export.exportExplicitSightings(csvSink, reportSet, birds,
              com.google.common.collect.Iterables.concat(
                  csvResults.getAllSightings(), csvResults.getAllIncompatibleSightings()));
        } else {
          export.exportReportSet(csvSink, reportSet, taxonomy, csvResults);
        }
        continue;
      }
      if (mode.equals("ebird")) {
        writeEBird(reportSet, clements, restored, queryPreferences, singleChecklist, outDir,
            testCase.get("name").getAsString());
        continue;
      }
      if (mode.equals("trip")) {
        String caseName = testCase.get("name").getAsString();
        try {
          writeTripReport(testCase, options, reportSet, taxonomy, depth, restored,
              queryPreferences, singleChecklist, rootLocation, reportName, locationNames,
              outDir, caseName);
        } catch (UnsupportedOperationException | NullPointerException e) {
          // Scythebill can't write this one (a synthetic region has no parent to ask for; a
          // trip with no place has a sighting with no place)
          Files.writeString(new File(outDir, caseName + ".error").toPath(), e.toString());
        }
        continue;
      }
      ReportPrintPreferences prefs = new ReportPrintPreferences();
      prefs.includeScientific = options.get("includeScientific").getAsBoolean();
      prefs.showFamilies = options.get("showFamilies").getAsBoolean();
      prefs.showStatus = options.get("showStatus").getAsBoolean();
      prefs.maximumSightings = options.get("maximumSightings").getAsInt();
      prefs.sortType = SortType.valueOf(options.get("sortType").getAsString());
      prefs.sortSightingsType = SortType.valueOf(options.get("sortSightingsType").getAsString());
      prefs.compactPrinting = options.get("compactPrinting").getAsBoolean();
      prefs.onlyCountable = options.get("onlyCountable").getAsBoolean();
      prefs.omitSpAndHybrid = options.get("omitSpAndHybrid").getAsBoolean();
      ScientificOrCommon namesOrder = scientificOrCommon(
          ScientificOrCommon.valueOf(testCase.get("namesOrder").getAsString()),
          prefs.includeScientific);

      // ReportsPanel.executeQuery
      QueryProcessor processor =
          new QueryProcessor(reportSet, taxonomy, singleChecklist, null);
      processor.keepInvalidSightingsAfterUpdate();
      if (prefs.onlyCountable) {
        processor.onlyIncludeCountableSightings();
      }
      QueryResults queryResults = processor.runQuery(
          restored.rawQueryDefinition(taxonomy, reportSet, depth),
          restored.countablePredicate(taxonomy, queryPreferences), depth);

      // PrintAction.actionPerformed
      String fileName = testCase.get("fileName").getAsString();
      String date = testCase.get("date").getAsString();
      com.google.common.base.Optional<String> name = reportName.or(reportAbbreviation);
      String heading = name.or(fileName);
      HtmlOutput htmlOutput = new HtmlOutput(taxonomy, rootLocation, null, locationNames);
      htmlOutput.setPrint(true);
      if (prefs.omitSpAndHybrid) {
        htmlOutput.setOmitSpAndHybrid(prefs.omitSpAndHybrid);
      }
      htmlOutput.setTitle(heading);
      if (name.isPresent()) {
        htmlOutput.setDetails(ImmutableList.of(fileName, date));
        htmlOutput.setDocumentTitle(Messages.getFormattedMessage(
            Name.REPORT_DOCUMENT_TITLE_FORMAT, heading, fileName, date));
      } else {
        htmlOutput.setDetails(ImmutableList.of(date));
        htmlOutput.setDocumentTitle(Messages.getFormattedMessage(
            Name.REPORT_DOCUMENT_TITLE_WITHOUT_NAME_FORMAT, fileName, date));
      }
      htmlOutput.setShowStatus(prefs.showStatus);
      htmlOutput.setCompactOutput(prefs.compactPrinting);
      htmlOutput.setScientificOrCommon(namesOrder);
      htmlOutput.setSightingsCount(prefs.compactPrinting ? 0 : prefs.maximumSightings);
      if (prefs.sortType != SortType.DEFAULT) {
        htmlOutput.setShowFamilyTotals(false);
        htmlOutput.setShowFamilies(false);
      } else {
        boolean showFamilyTotals;
        if (reportHints.contains(ReportHints.SPECIES_STATUS_RESTRICTION)) {
          showFamilyTotals = false;
        } else if (reportHints.contains(ReportHints.LOCATION_RESTRICTION)
            && queryResults.getChecklist(taxonomy) == null) {
          showFamilyTotals = false;
        } else {
          showFamilyTotals = true;
        }
        htmlOutput.setShowFamilyTotals(showFamilyTotals);
        htmlOutput.setShowFamilies(prefs.showFamilies);
      }
      File out = new File(outDir, testCase.get("name").getAsString() + ".html");
      try (Writer writer = new OutputStreamWriter(new FileOutputStream(out),
          StandardCharsets.UTF_8)) {
        htmlOutput.writeSpeciesList(writer, queryResults, prefs.sortType,
            prefs.sortSightingsType.ordering(), reportSet.getLocations());
      }
    }
  }

  /** SaveAsXlsAction.actionPerformed, with ReportsPanel's query executor. */
  static void writeSpreadsheet(JsonObject testCase, JsonObject options, ReportSet reportSet,
      Taxonomy taxonomy, Taxon.Type depth, StoredQueries.RestoredQuery restored,
      QueryPreferences queryPreferences, Checklist checklist, Location rootLocation,
      Set<ReportHints> reportHints, LocationNames locationNames, File out) throws Exception {
    ReportSpreadsheetPreferences prefs = new ReportSpreadsheetPreferences();
    prefs.includeScientific = options.get("includeScientific").getAsBoolean();
    prefs.showFamilies = options.get("showFamilies").getAsBoolean();
    prefs.showStatus = options.get("showStatus").getAsBoolean();
    prefs.showNotes = options.get("showNotes").getAsBoolean();
    prefs.onlyCountable = options.get("onlyCountable").getAsBoolean();
    prefs.omitSpAndHybrid = options.get("omitSpAndHybrid").getAsBoolean();
    prefs.maximumSightings = options.get("maximumSightings").getAsInt();
    prefs.sortType = SortType.valueOf(options.get("sortType").getAsString());
    prefs.sortSightingsType = SortType.valueOf(options.get("sortSightingsType").getAsString());
    prefs.userOutput = UserOutput.valueOf(options.get("userOutput").getAsString());
    prefs.subspeciesInSeparateColumn = options.get("subspeciesInSeparateColumn").getAsBoolean();
    boolean hasSubspecies = depth != Taxon.Type.species;

    QueryProcessor processor = new QueryProcessor(reportSet, taxonomy, checklist, null);
    processor.keepInvalidSightingsAfterUpdate();
    if (prefs.onlyCountable) {
      processor.onlyIncludeCountableSightings();
    }
    prefs.showAllTaxonomies =
        options.has("showAllTaxonomies") && options.get("showAllTaxonomies").getAsBoolean();
    if (prefs.showAllTaxonomies) {
      processor.includingIncompatibleSightings();
    }
    QueryResults queryResults = processor.runQuery(
        restored.rawQueryDefinition(taxonomy, reportSet, depth),
        restored.countablePredicate(taxonomy, queryPreferences), depth);

    ReportXlsOutput output = new ReportXlsOutput(
        out, queryResults, reportSet.getLocations(), locationNames);
    output.setScientificOrCommon(scientificOrCommon(
        ScientificOrCommon.valueOf(testCase.get("namesOrder").getAsString()),
        prefs.includeScientific));
    output.setShowFamilies(prefs.showFamilies);
    output.setShowFamilyTotals(!reportHints.contains(ReportHints.SPECIES_STATUS_RESTRICTION));
    output.setRootLocation(rootLocation);
    output.setSightingsCount(prefs.maximumSightings);
    output.setShowStatus(prefs.showStatus);
    output.setShowNotes(prefs.showNotes);
    output.setShowAllTaxonomies(prefs.showAllTaxonomies);
    output.setOmitSpAndHybrid(prefs.omitSpAndHybrid);
    output.setSubspeciesInSeparateColumn(hasSubspecies && prefs.subspeciesInSeparateColumn);
    output.setUserOutput(reportSet.getUserSet() == null ? UserOutput.NONE : prefs.userOutput);
    output.writeSpeciesList(prefs.sortType, prefs.sortSightingsType.ordering());
  }

  /**
   * SaveAsTripReportAction.actionPerformed, with ReportsPanel's query executor (trips null, so
   * they're matched from the sightings) or the given trips. The lifers and matching trips are
   * Scythebill's own private methods, called by reflection. Writes the HTML, the plain-text
   * copy and the Word document.
   */
  static void writeTripReport(JsonObject testCase, JsonObject options, ReportSet reportSet,
      Taxonomy taxonomy, Taxon.Type depth, StoredQueries.RestoredQuery restored,
      QueryPreferences queryPreferences, Checklist checklist, Location rootLocation,
      com.google.common.base.Optional<String> reportName, LocationNames locationNames,
      File outDir, String name) throws Exception {
    TripReportPreferences prefs = new TripReportPreferences();
    prefs.includeScientific = options.get("includeScientific").getAsBoolean();
    prefs.includeItinerary = options.get("includeItinerary").getAsBoolean();
    prefs.includeSpeciesTable = options.get("includeSpeciesTable").getAsBoolean();
    prefs.includeSpeciesList = options.get("includeSpeciesList").getAsBoolean();
    prefs.showStatus = options.get("showStatus").getAsBoolean();
    prefs.lifersInBold = options.get("lifersInBold").getAsBoolean();

    QueryResults queryResults;
    List<com.scythebill.birdlist.model.sighting.Trip> givenTrips = null;
    if (testCase.has("trips")) {
      givenTrips = new ArrayList<>();
      for (var tripId : testCase.getAsJsonArray("trips")) {
        for (var trip : reportSet.getTrips().allTrips()) {
          if (trip.id().equals(tripId.getAsString())) {
            givenTrips.add(trip);
          }
        }
      }
    }
    if (testCase.has("fromTrips") && testCase.get("fromTrips").getAsBoolean()) {
      // TripsBrowsePanel.tripsQueryExecutor, with includeIncompatibleSightings: the trips'
      // sightings, their common place as the root, and their checklist codes' checklist
      var trips = givenTrips;
      Checklists checklistsForTrips = CHECKLISTS;
      Checklist tripChecklist = checklistsForTrips.getChecklist(reportSet, taxonomy, null,
          checklistsForTrips.getTripChecklistCodes(reportSet, taxonomy, trips));
      rootLocation = com.scythebill.birdlist.model.sighting.TripUtils.getLocationRoot(
          reportSet, trips);
      reportName = com.google.common.base.Optional.absent();
      QueryProcessor processor = new QueryProcessor(reportSet, taxonomy, tripChecklist,
          new LinkedHashMap<>());
      processor.includingIncompatibleSightings();
      java.util.function.Predicate<com.scythebill.birdlist.model.sighting.Sighting> any =
          sighting -> false;
      for (var trip : trips) {
        any = any.or(com.scythebill.birdlist.model.sighting.TripUtils.tripPredicate(
            reportSet, trip, null));
      }
      queryResults = processor.runQuery(any, queryPreferences.getCountablePredicate(
          taxonomy, false, QueryPreferences.HeardOnlyFilter.USE_PREFERENCE), depth);
    } else {
      // ReportsPanel.executeQuery, with includeIncompatibleSightings
      QueryProcessor processor = new QueryProcessor(reportSet, taxonomy, checklist,
          new LinkedHashMap<>());
      processor.keepInvalidSightingsAfterUpdate();
      processor.includingIncompatibleSightings();
      queryResults = processor.runQuery(
          restored.rawQueryDefinition(taxonomy, reportSet, depth),
          restored.countablePredicate(taxonomy, queryPreferences), depth);
    }
    // TripReportDialog: no species table for no visits or too many
    if (queryResults.getAllVisitInfoKeys().size() > 200
        || queryResults.getAllVisitInfoKeys().isEmpty()) {
      prefs.includeSpeciesTable = false;
    }

    // Saved trips only: Pipit doesn't infer trips yet (issue #122). This is what Scythebill has
    // until it has computed them, which here it never does.
    var savedTrips = new com.scythebill.birdlist.ui.panels.trips.InferredTrips(reportSet,
        com.scythebill.birdlist.ui.prefs.ReportSetPreference.staticValue(
            new com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences()),
        locationNames, new NeverRuns(), new com.google.common.eventbus.EventBus(),
        new com.scythebill.birdlist.ui.components.VisitInfoPreferences());
    var action = new SaveAsTripReportAction(reportSet, null, null, null, null, null,
        locationNames, null, queryPreferences, null, null, savedTrips);
    var computeLifers = SaveAsTripReportAction.class.getDeclaredMethod("computeLiferTaxonIds",
        QueryResults.class, Taxonomy.class, java.util.function.Predicate.class);
    computeLifers.setAccessible(true);
    var matchingTrips = SaveAsTripReportAction.class.getDeclaredMethod("matchingTrips",
        QueryResults.class);
    matchingTrips.setAccessible(true);

    var output = new com.scythebill.birdlist.ui.io.TripReportDocOutput(
        queryResults, reportSet, rootLocation, locationNames);
    reportName.toJavaUtil().ifPresent(output::setName);
    output.setScientificOrCommon(scientificOrCommon(
        ScientificOrCommon.valueOf(testCase.get("namesOrder").getAsString()),
        prefs.includeScientific));
    output.setWriteItinerary(prefs.includeItinerary);
    output.setWriteSpeciesList(prefs.includeSpeciesList);
    output.setWriteSpeciesTable(prefs.includeSpeciesTable);
    output.setShowStatus(prefs.showStatus);
    output.setLifersInBold(prefs.lifersInBold);
    java.util.function.Predicate<com.scythebill.birdlist.model.sighting.Sighting> countable =
        queryPreferences.getCountablePredicate(queryResults.getTaxonomy(), false,
            QueryPreferences.HeardOnlyFilter.USE_PREFERENCE);
    if (countable == null) {
      countable = sighting -> true;
    }
    output.setCountablePredicate(countable);
    output.setUseMiles(testCase.get("useMiles").getAsBoolean());
    Map<Taxonomy, Set<String>> liferTaxonIds = new LinkedHashMap<>();
    @SuppressWarnings("unchecked")
    Set<String> lifers = (Set<String>) computeLifers.invoke(
        action, queryResults, queryResults.getTaxonomy(), countable);
    liferTaxonIds.put(queryResults.getTaxonomy(), lifers);
    // Lifers in each other taxonomy, by its own sightings (as SaveAsTripReportAction)
    for (Taxonomy other : queryResults.getIncompatibleTaxonomies()) {
      java.util.function.Predicate<com.scythebill.birdlist.model.sighting.Sighting>
          otherCountable = queryPreferences.getCountablePredicate(
              other, false, QueryPreferences.HeardOnlyFilter.USE_PREFERENCE);
      if (otherCountable == null) {
        otherCountable = sighting -> true;
      }
      @SuppressWarnings("unchecked")
      Set<String> otherLifers = (Set<String>) computeLifers.invoke(
          action, queryResults, other, otherCountable);
      liferTaxonIds.put(other, otherLifers);
    }
    output.setLiferTaxonIds(liferTaxonIds);
    output.setShowAllTaxonomies(
        options.has("showAllTaxonomies") && options.get("showAllTaxonomies").getAsBoolean());
    output.setIncludeFavoritePhotos(false);
    if (givenTrips != null) {
      output.setTrips(givenTrips);
    } else {
      @SuppressWarnings("unchecked")
      Collection<com.scythebill.birdlist.model.sighting.Trip> trips =
          (Collection<com.scythebill.birdlist.model.sighting.Trip>) matchingTrips.invoke(
              action, queryResults);
      output.setTrips(trips);
    }

    StringWriter html = new StringWriter();
    String plainText = output.writeReport(html);
    Files.writeString(new File(outDir, name + ".html").toPath(), html.toString(),
        StandardCharsets.UTF_8);
    Files.writeString(new File(outDir, name + ".txt").toPath(), plainText,
        StandardCharsets.UTF_8);
    try (OutputStream out = new FileOutputStream(new File(outDir, name + ".docx"))) {
      output.writeWordDocument(out);
    }
  }

  /**
   * EbirdExportAction.actionPerformed: the query run in Clements at group depth (as the
   * Reports screen runs it), sightings newest first then in taxonomic order, written with
   * EBirdCsvExport to name.csv, then name-1.csv... past 900K each.
   */
  static void writeEBird(ReportSet reportSet, Taxonomy clements,
      StoredQueries.RestoredQuery restored, QueryPreferences queryPreferences,
      Checklist checklist, File outDir, String name) throws Exception {
    QueryProcessor processor = new QueryProcessor(reportSet, clements, checklist, null);
    processor.keepInvalidSightingsAfterUpdate();
    QueryResults queryResults = processor.runQuery(
        restored.rawQueryDefinition(clements, reportSet, Taxon.Type.group),
        restored.countablePredicate(clements, queryPreferences), Taxon.Type.group);
    List<com.scythebill.birdlist.model.sighting.Sighting> sightings =
        com.google.common.collect.Lists.newArrayList(queryResults.getAllSightings());
    java.util.Collections.sort(sightings,
        com.scythebill.birdlist.model.query.SightingComparators.preferEarlier().compound(
            com.scythebill.birdlist.model.query.SightingComparators.inTaxonomicOrder(clements))
            .reversed());
    var iterator = sightings.iterator();
    int loopCount = 0;
    var namesPreferences = new com.scythebill.birdlist.model.taxa.names.NamesPreferences();
    do {
      File out = new File(outDir, loopCount == 0 ? name + ".csv" : name + "-" + loopCount + ".csv");
      new com.scythebill.birdlist.model.export.EBirdCsvExport(clements, namesPreferences)
          .writeSpeciesList(com.google.common.io.Files.asByteSink(out), iterator, queryResults,
              reportSet);
      loopCount++;
    } while (iterator.hasNext());
  }

  /** ReportPrintDialog (and ReportXlsDialog).getScientificOrCommonFromConfiguration. */
  static ScientificOrCommon scientificOrCommon(ScientificOrCommon preference,
      boolean includeScientific) {
    if (includeScientific) {
      if (preference == ScientificOrCommon.COMMON_ONLY) {
        return ScientificOrCommon.COMMON_FIRST;
      }
    } else if (preference != ScientificOrCommon.COMMON_ONLY) {
      return ScientificOrCommon.COMMON_ONLY;
    }
    return preference;
  }

  static void writeChecklists(ReportSet reportSet, SyntheticLocations syntheticLocations,
      Checklists checklists, Taxonomy clements, Taxonomy avilist, String outPath)
      throws Exception {
    List<Location> places = new ArrayList<>();
    Deque<Location> pending = new ArrayDeque<>(reportSet.getLocations().rootLocations());
    while (!pending.isEmpty()) {
      Location location = pending.pop();
      if (reportSet.getLocations().isInUse(location)) {
        places.add(location);
      }
      pending.addAll(location.contents());
    }
    places.sort(Comparator.comparing(Location::getId));
    for (var synthetic : syntheticLocations.locations()) {
      places.add(synthetic);
    }
    try (PrintWriter out = new PrintWriter(new OutputStreamWriter(
        new FileOutputStream(outPath), StandardCharsets.UTF_8))) {
      for (Location place : places) {
        List<Taxonomy> taxonomies = new ArrayList<>(List.of(clements, avilist));
        taxonomies.addAll(reportSet.extendedTaxonomies());  // the list's own (mammals, say)
        for (Taxonomy taxonomy : taxonomies) {
          Checklist checklist = checklists.getChecklist(reportSet, taxonomy, place);
          JsonObject line = new JsonObject();
          line.addProperty("place", place.getId());
          line.addProperty("taxonomy", taxonomy == clements ? "clements"
              : taxonomy == avilist ? "avilist" : taxonomy.getId());
          if (place instanceof com.scythebill.birdlist.model.query.SyntheticLocation synthetic) {
            List<String> union = new ArrayList<>(synthetic.syntheticChecklistUnion());
            Collections.sort(union);
            line.addProperty("union", String.join(",", union));
          }
          if (checklist != null) {
            List<String> entries = new ArrayList<>();
            for (SightingTaxon taxon : checklist.getTaxa(taxonomy)) {
              entries.add(String.join("/", taxon.getIds()) + "="
                  + checklist.getStatus(taxonomy, taxon));
            }
            Collections.sort(entries);
            line.addProperty("size", entries.size());
            line.addProperty("sha256", sha256(String.join("\n", entries)));
          }
          out.println(line);
        }
      }
    }
  }

  /** QueryPanel.getTaxonEligibilityPredicate, over the restored fields. */
  static java.util.function.Predicate<Taxon> eligibility(
      List<QueryFieldFactory.QueryFieldValue> fields,
      List<CompositeQueryDefinition.BooleanOperation> operations) {
    com.google.common.collect.Multimap<Class<?>, java.util.function.Predicate<Taxon>> included =
        com.google.common.collect.ArrayListMultimap.create();
    com.google.common.collect.Multimap<Class<?>, java.util.function.Predicate<Taxon>> excluded =
        com.google.common.collect.ArrayListMultimap.create();
    for (int i = 0; i < fields.size(); i++) {
      var field = fields.get(i);
      com.google.common.base.Optional<java.util.function.Predicate<Taxon>> predicate =
          com.google.common.base.Optional.absent();
      if (field instanceof FamilyQueryField.Value value) {
        predicate = value.taxonPredicate();
      } else if (field instanceof SpeciesStatusQueryField.Value value) {
        predicate = value.taxonPredicate();
      }
      if (!predicate.isPresent()) {
        continue;
      }
      var operation = operations.get(i);
      if (operation == CompositeQueryDefinition.BooleanOperation.NEVER
          || operation == CompositeQueryDefinition.BooleanOperation.NEVER_ALL) {
        excluded.put(field.getClass(), predicate.get());
      } else {
        included.put(field.getClass(), predicate.get());
      }
    }
    List<java.util.function.Predicate<Taxon>> perType = new ArrayList<>();
    for (Class<?> type : com.google.common.collect.Sets.union(included.keySet(), excluded.keySet())) {
      List<java.util.function.Predicate<Taxon>> in = new ArrayList<>(included.get(type));
      List<java.util.function.Predicate<Taxon>> out = new ArrayList<>(excluded.get(type));
      perType.add(taxon -> (in.isEmpty() || in.stream().anyMatch(p -> p.test(taxon)))
          && out.stream().noneMatch(p -> p.test(taxon)));
    }
    return taxon -> perType.stream().allMatch(p -> p.test(taxon));
  }

  /**
   * LifersMapComputation.compute as LifersMapPanel runs it (options "families", "hideRarities",
   * "endemicsOnly"): outDir/<name>.json with the distinct taxa, and for every region code with
   * taxa (statusForRegion) and every code the map draws, world and drilled in
   * (statusForCountry, where it isn't statusForRegion), [count, the first 12 hex digits of the
   * SHA-256 of the sorted "taxon=STATUS" lines]; and
   * MultiRegionCountryStates. outDir/<name>.detail.json has the lines themselves.
   */
  static void writeLifers(JsonObject testCase, ReportSet reportSet, Taxonomy taxonomy,
      StoredQueries.RestoredQuery restored, List<QueryFieldFactory.QueryFieldValue> fields,
      List<CompositeQueryDefinition.BooleanOperation> operations, Set<Location> locations,
      QueryPreferences queryPreferences, File outDir) throws Exception {
    JsonObject options = testCase.getAsJsonObject("options");
    boolean families = options.get("families").getAsBoolean();
    boolean hideRarities = options.get("hideRarities").getAsBoolean();
    // LifersMapPanel ignores "endemics only" for families
    boolean endemicsOnly = !families && options.get("endemicsOnly").getAsBoolean();
    Taxon.Type type = families ? Taxon.Type.family : Taxon.Type.species;
    var predefined = PredefinedLocations.loadAndParse();
    var result = LifersMapComputation.compute(
        com.google.common.util.concurrent.MoreExecutors.newDirectExecutorService(),
        reportSet, predefined, taxonomy,
        restored.rawQueryDefinition(taxonomy, reportSet, type), queryPreferences, type,
        hideRarities, endemicsOnly, locations, eligibility(fields, operations)).get();
    JsonObject out = new JsonObject();
    JsonObject detail = new JsonObject();
    out.addProperty("total", result.totalDistinctTaxa());
    JsonObject regions = new JsonObject();
    JsonObject regionDetail = new JsonObject();
    for (String code : new TreeSet<>(result.regionCodes())) {
      List<String> lines = statusLines(result.statusForRegion(code));
      regions.add(code, countAndHash(lines));
      var array = new com.google.gson.JsonArray();
      lines.forEach(array::add);
      regionDetail.add(code, array);
    }
    out.add("regions", regions);
    detail.add("regions", regionDetail);
    // What the map draws: every country, and every state of a country it drills into
    var boundaries = com.scythebill.birdlist.model.mapdata.MapBoundaries.instance();
    Set<String> drawn = new TreeSet<>();
    for (var country : boundaries.allCountries()) {
      drawn.add(country.eBirdCode());
    }
    for (String country : Checklists.STATE_CHECKLIST_COUNTRIES) {
      if (country.equals("GB")) {
        boundaries.ukConstituentCountries().forEach(state -> drawn.add(state.eBirdCode()));
      } else {
        boundaries.statesForCountry(country).forEach(state -> drawn.add(state.eBirdCode()));
        com.scythebill.birdlist.ui.panels.map.StateGroupChecklists.groupCodes(country)
            .forEach(drawn::add);
      }
    }
    // Only where the map's count isn't the region's own bucket (unions, and codes drawn
    // without a bucket of their own), to keep the fixtures small
    JsonObject countries = new JsonObject();
    for (String code : drawn) {
      List<String> lines = statusLines(result.statusForCountry(code));
      if (!lines.isEmpty() && !lines.equals(statusLines(result.statusForRegion(code)))) {
        countries.add(code, countAndHash(lines));
      }
    }
    out.add("countries", countries);
    JsonObject halves = new JsonObject();
    var multimap = com.scythebill.birdlist.ui.panels.map.MultiRegionCountryStates.get(
        reportSet.getLocations(), predefined);
    for (String half : new TreeSet<>(multimap.keySet())) {
      var array = new com.google.gson.JsonArray();
      new TreeSet<>(multimap.get(half)).forEach(array::add);
      halves.add(half, array);
    }
    out.add("halves", halves);
    String name = testCase.get("name").getAsString();
    Files.writeString(new File(outDir, name + ".json").toPath(), out.toString());
    Files.writeString(new File(outDir, name + ".detail.json").toPath(), detail.toString());
  }

  /**
   * Every species' range map (forSingleTaxon) in the case's taxonomy: by species ID, the size
   * and hash of its "code=STATUS" lines, a line for each region code it's bucketed under
   * (statusForRegion) and each code the range map can draw (statusForCountry: every country,
   * the states of the checklist-state countries and Russia, the UK's four countries, the
   * state groups and Russia's halves) where that differs. Species with no range are left out.
   */
  static void writeRange(JsonObject testCase, ReportSet reportSet, Taxonomy taxonomy,
      File outDir) throws Exception {
    var predefined = PredefinedLocations.loadAndParse();
    var boundaries = com.scythebill.birdlist.model.mapdata.MapBoundaries.instance();
    Set<String> drawn = new TreeSet<>();
    for (var country : boundaries.allCountries()) {
      drawn.add(country.eBirdCode());
    }
    boundaries.ukConstituentCountries().forEach(state -> drawn.add(state.eBirdCode()));
    Set<String> stateCountries = new TreeSet<>(Checklists.STATE_CHECKLIST_COUNTRIES);
    stateCountries.add("RU");
    for (String country : stateCountries) {
      boundaries.statesForCountry(country).forEach(state -> drawn.add(state.eBirdCode()));
      com.scythebill.birdlist.ui.panels.map.StateGroupChecklists.groupCodes(country)
          .forEach(drawn::add);
    }
    drawn.addAll(com.scythebill.birdlist.ui.panels.map.MultiRegionCountryStates.get(
        reportSet.getLocations(), predefined).keySet());
    List<com.scythebill.birdlist.model.taxa.Species> species = new ArrayList<>();
    com.scythebill.birdlist.model.taxa.TaxonUtils.visitTaxa(taxonomy, taxon -> {
      if (taxon.getType() == Taxon.Type.species) {
        species.add((com.scythebill.birdlist.model.taxa.Species) taxon);
        return false;
      }
      return true;
    });
    JsonObject out = new JsonObject();
    JsonObject detail = new JsonObject();
    for (var taxon : species) {
      var result = LifersMapComputation.forSingleTaxon(reportSet, predefined, taxon);
      List<String> lines = new ArrayList<>();
      for (String code : new TreeSet<>(result.regionCodes())) {
        for (Checklist.Status status : result.statusForRegion(code).values()) {
          lines.add(code + "=" + status.name());
        }
      }
      for (String code : drawn) {
        var union = result.statusForCountry(code);
        if (!union.isEmpty() && !union.equals(result.statusForRegion(code))) {
          for (Checklist.Status status : union.values()) {
            lines.add("^" + code + "=" + status.name());
          }
        }
      }
      if (lines.isEmpty()) {
        continue;
      }
      out.add(taxon.getId(), countAndHash(lines));
      var array = new com.google.gson.JsonArray();
      lines.forEach(array::add);
      detail.add(taxon.getId(), array);
    }
    String name = testCase.get("name").getAsString();
    Files.writeString(new File(outDir, name + ".json").toPath(), out.toString());
    Files.writeString(new File(outDir, name + ".detail.json").toPath(), detail.toString());
  }

  static List<String> statusLines(Map<String, Checklist.Status> statuses) {
    List<String> lines = new ArrayList<>();
    statuses.forEach((taxon, status) -> lines.add(taxon + "=" + status.name()));
    Collections.sort(lines);
    return lines;
  }

  static com.google.gson.JsonArray countAndHash(List<String> lines) throws Exception {
    var row = new com.google.gson.JsonArray();
    row.add(lines.size());
    row.add(sha256(String.join("\n", lines)).substring(0, 12));
    return row;
  }

  static String sha256(String text) throws Exception {
    byte[] digest = MessageDigest.getInstance("SHA-256")
        .digest(text.getBytes(StandardCharsets.UTF_8));
    StringBuilder hex = new StringBuilder();
    for (byte b : digest) hex.append(String.format("%02x", b));
    return hex.toString();
  }

  /**
   * The family report's counts (FamilyReportPanel.recompute and rebuildTotals, with default
   * preferences: extinct species shown, undescribed ones not counted) at each group level.
   */
  static void writeFamily(JsonObject testCase, ReportSet reportSet, Taxonomy taxonomy,
      StoredQueries.RestoredQuery restored, List<QueryFieldFactory.QueryFieldValue> fields,
      List<CompositeQueryDefinition.BooleanOperation> operations, Set<Location> locations,
      QueryPreferences queryPreferences, Checklists checklists, File outDir) throws IOException {
    var queryDefinition = restored.rawQueryDefinition(taxonomy, reportSet, Taxon.Type.species);
    var countablePredicate = restored.countablePredicate(taxonomy, queryPreferences);
    var excludedStatuses = FamilyReportComputation.excludedStatuses(
        queryPreferences.excludedChecklistStatuses(), true);
    java.util.function.Predicate<Taxon> eligibility = eligibility(fields, operations);

    var synthesizer = new com.scythebill.birdlist.model.checklist.ChecklistSynthesizer(
        checklists, reportSet, PredefinedLocations.loadAndParse());
    List<Location> queryLocations = new ArrayList<>();
    for (Location location : locations) {
      if (location != null) {
        queryLocations.add(location);
      }
    }
    var scope = FamilyReportComputation.resolveScope(
        checklists, synthesizer, reportSet, taxonomy, queryLocations);
    var seen = FamilyReportComputation.seenSpeciesIds(
        reportSet, taxonomy, queryDefinition, countablePredicate);
    var speciesFilter = FamilyReportComputation.speciesFilter(false, true, eligibility, seen);

    JsonObject out = new JsonObject();
    out.addProperty("name", testCase.get("name").getAsString());
    var scopeIds = new com.google.gson.JsonArray();
    scope.checklistLocations().stream().map(Location::getId).sorted().forEach(scopeIds::add);
    out.add("scope", scopeIds);
    out.addProperty("checklist", scope.checklist() != null);
    for (Taxon.Type type : List.of(Taxon.Type.order, Taxon.Type.family, Taxon.Type.genus)) {
      FamilyReportTotals totals = FamilyReportTotals.compute(taxonomy, type, scope.checklist(),
          excludedStatuses, speciesFilter, seen);
      var groups = new com.google.gson.JsonArray();
      for (var group : totals.groups()) {
        var row = new com.google.gson.JsonArray();
        row.add(group.group().getId());
        row.add(group.seen());
        row.add(group.total());
        groups.add(row);
      }
      out.add(type.name().toUpperCase(Locale.ROOT), groups);
      out.addProperty("seen", totals.seenSpecies());
      out.addProperty("total", totals.totalSpecies());
    }
    Files.writeString(new File(outDir, testCase.get("name").getAsString() + ".json").toPath(),
        out.toString());
  }


  /**
   * ChecklistStatusReportPanel.showReport for each of its choices, in both taxonomies: the
   * places in the order the report lists them (whether each checklist is custom) and the
   * species listed under each, as one line of JSON per taxonomy and choice.
   */
  static void writeChecklistStatus(ReportSet reportSet, Checklists checklists,
      Taxonomy clements, Taxonomy avilist, String outFile) throws IOException {
    // The species information beside the browser (SpeciesInfoDescriber, as the reworked panel's
    // entry panel describes the chosen species against the location's checklist)
    var describer = new com.scythebill.birdlist.ui.panels.SpeciesInfoDescriber(clements,
        (com.scythebill.birdlist.model.taxa.MappedTaxonomy) avilist,
        new com.scythebill.birdlist.model.taxa.names.NamesPreferences());
    var locationNames = new LocationNames(
        new com.scythebill.birdlist.ui.panels.UIPreferences(),
        new com.scythebill.birdlist.model.taxa.names.NamesPreferences());
    var lines = new ArrayList<String>();
    List<Taxonomy> taxonomies = new ArrayList<>(List.of(clements, avilist));
    taxonomies.addAll(reportSet.extendedTaxonomies());  // the list's own (mammals, say)
    for (Taxonomy taxonomy : taxonomies) {
      // The sightings at each place with a checklist (and at each such place above them)
      com.google.common.collect.Multimap<Location, SightingTaxon> byLocation =
          com.google.common.collect.LinkedHashMultimap.create();
      for (var sighting : reportSet.getSightings(taxonomy)) {
        if (sighting.getLocationId() == null) {
          continue;
        }
        Location location = reportSet.getLocations().getLocation(sighting.getLocationId());
        var status = sighting.getSightingInfo().getSightingStatus();
        String statusName = status.name();
        if (statusName.equals("INTRODUCED_NOT_ESTABLISHED") || statusName.equals("ID_UNCERTAIN")
            || statusName.equals("DOMESTIC") || statusName.equals("RECORD_NOT_ACCEPTED")) {
          continue;
        }
        while (location != null) {
          if (checklists.hasChecklist(taxonomy, reportSet, location)) {
            byLocation.put(location, sighting.getTaxon());
          }
          location = location.getParent();
        }
      }
      for (String choice : List.of("NOT_FOUND", "RARITY", "ENDEMIC", "ESCAPED", "EXTINCT",
          "INTRODUCED", "PROVISIONALLY_INTRODUCED")) {
        com.google.common.collect.ListMultimap<Location,
            SightingTaxon.Resolved> matching =
            com.google.common.collect.ArrayListMultimap.create();
        for (Location location : byLocation.keySet()) {
          Checklist checklist = checklists.getChecklist(reportSet, taxonomy, location);
          if (checklist == null || checklist.isSynthetic()) {
            continue;
          }
          for (SightingTaxon taxon : byLocation.get(location)) {
            var resolved = taxon.resolve(taxonomy);
            if (resolved.getSmallestTaxonType() != Taxon.Type.species) {
              resolved = resolved.getParentOfAtLeastType(Taxon.Type.species)
                  .resolveInternal(taxonomy);
            }
            if (resolved.getType() != SightingTaxon.Type.SINGLE
                && resolved.getType() != SightingTaxon.Type.SINGLE_WITH_SECONDARY_SUBSPECIES) {
              continue;
            }
            Checklist.Status status = checklist.getStatus(taxonomy, resolved.getSightingTaxon());
            boolean matches = switch (choice) {
              case "NOT_FOUND" -> status == null;
              case "RARITY" -> status == Checklist.Status.RARITY
                  || status == Checklist.Status.RARITY_FROM_INTRODUCED;
              default -> status != null && status.name().equals(choice);
            };
            if (matches) {
              matching.put(location, resolved);
            }
          }
        }
        JsonObject out = new JsonObject();
        out.addProperty("taxonomy", taxonomy == avilist ? "avilist"
            : taxonomy == clements ? "clements" : taxonomy.getId());
        out.addProperty("choice", choice);
        var places = new com.google.gson.JsonArray();
        for (Location root : reportSet.getLocations().rootLocations()) {
          appendStatusPlaces(places, matching, root, reportSet, checklists, taxonomy);
        }
        out.add("places", places);
        out.add("problems", checklistStatusProblems(reportSet, checklists, taxonomy, choice,
            describer, locationNames));
        lines.add(out.toString());
      }
    }
    Files.write(Paths.get(outFile), lines, StandardCharsets.UTF_8);
  }

  /**
   * The reworked report's own classes (Scythebill c4a8d8b62), called directly: for each
   * location ChecklistStatusProblems lists, in its order, the species count, the matching
   * sightings and the sightings its matcher accepts (each as its position in
   * getSightings()), and, for a choice that suggests a misidentification, each problem
   * species' ChecklistAlternatives (up to five, as the panel asks), with their statuses.
   */
  static com.google.gson.JsonArray checklistStatusProblems(ReportSet reportSet,
      Checklists checklists, Taxonomy taxonomy, String choiceName,
      com.scythebill.birdlist.ui.panels.SpeciesInfoDescriber describer,
      LocationNames locationNames) {
    var display = new com.scythebill.birdlist.ui.panels.SpeciesInfoDescriber.Display(
        false, true, new com.scythebill.birdlist.ui.panels.SpeciesInfoDescriber.Palette(
            java.awt.Color.GRAY, java.awt.Color.BLUE));
    var all = reportSet.getSightings();
    var position = new java.util.IdentityHashMap<com.scythebill.birdlist.model.sighting.Sighting,
        Integer>();
    for (int i = 0; i < all.size(); i++) {
      position.put(all.get(i), i);
    }
    ChecklistStatusChoice choice = ChecklistStatusChoice.valueOf(choiceName);
    ChecklistStatusProblems problems =
        ChecklistStatusProblems.compute(reportSet, taxonomy, checklists, choice);
    var found = new com.google.gson.JsonArray();
    for (Location location : problems.locations()) {
      JsonObject entry = new JsonObject();
      entry.addProperty("id", location.getId());
      entry.addProperty("species", problems.speciesCount(location));
      var sightings = new com.google.gson.JsonArray();
      var species = new java.util.LinkedHashSet<String>();
      for (var sighting : problems.sightingsAt(location)) {
        sightings.add(position.get(sighting));
        var resolved = sighting.getTaxon().resolve(taxonomy);
        if (resolved.getSmallestTaxonType() != Taxon.Type.species) {
          resolved = resolved.getParentOfAtLeastType(Taxon.Type.species)
              .resolveInternal(taxonomy);
        }
        species.add(resolved.getSightingTaxon().getId());
      }
      entry.add("sightings", sightings);
      Checklist checklist = checklists.getChecklist(reportSet, taxonomy, location);
      var matcher = ChecklistStatusProblems.matcher(
          reportSet, taxonomy, location, checklist, choice);
      var matched = new com.google.gson.JsonArray();
      for (int i = 0; i < all.size(); i++) {
        if (matcher.test(all.get(i))) {
          matched.add(i);
        }
      }
      entry.add("matched", matched);
      // Each species' information as the panel shows it (and each alternative's, previewed),
      // against this location's checklist: the plain text, with the HTML it writes raw
      var described = new java.util.LinkedHashSet<String>(species);
      if (choice.suggestsMisidentification()) {
        JsonObject alternatives = new JsonObject();
        for (String id : species) {
          var listed = new com.google.gson.JsonArray();
          for (var alternative : ChecklistAlternatives.find(
              (com.scythebill.birdlist.model.taxa.Species) taxonomy.getTaxon(id),
              checklist, taxonomy, 5)) {
            var pair = new com.google.gson.JsonArray();
            pair.add(alternative.species().getId());
            pair.add(alternative.status().name());
            listed.add(pair);
            described.add(alternative.species().getId());
          }
          alternatives.add(id, listed);
        }
        entry.add("alternatives", alternatives);
      }
      JsonObject info = new JsonObject();
      for (String id : described) {
        info.addProperty(id, describer.toHtmlAndPlainText(
            com.scythebill.birdlist.model.sighting.SightingTaxons.newResolved(
                taxonomy.getTaxon(id)),
            reportSet, checklist, locationNames.name(location), false, null, display)
            .plainText());
      }
      entry.add("info", info);
      found.add(entry);
    }
    return found;
  }

  private static void appendStatusPlaces(com.google.gson.JsonArray places,
      com.google.common.collect.ListMultimap<Location,
          SightingTaxon.Resolved> matching,
      Location location, ReportSet reportSet, Checklists checklists, Taxonomy taxonomy) {
    if (matching.containsKey(location)) {
      Checklist checklist = checklists.getChecklist(reportSet, taxonomy, location);
      var sorted = com.google.common.collect.ImmutableSortedSet.copyOf(
          new com.scythebill.birdlist.model.util.ResolvedComparator(), matching.get(location));
      JsonObject place = new JsonObject();
      place.addProperty("id", location.getId());
      place.addProperty("custom", !checklist.isBuiltIn());
      var taxa = new com.google.gson.JsonArray();
      for (var resolved : sorted) {
        taxa.add(resolved.getTaxon().getId());
      }
      place.add("taxa", taxa);
      places.add(place);
    }
    for (Location child : location.contents()) {
      appendStatusPlaces(places, matching, child, reportSet, checklists, taxonomy);
    }
  }


  /** SplitsAndLumpsPanel's version ids for each taxonomy (CLEMENTS_ and AVILIST_ versions). */
  static final List<String> CLEMENTS_SPLIT_VERSIONS = List.of("vs-avilist-2026", "2025", "2024",
      "2023", "2022", "2021", "2019", "2018", "2017", "2016", "2015", "69", "68", "67", "66", "65");
  static final List<String> AVILIST_SPLIT_VERSIONS = List.of("vs-clements-2026", "avilist-2025");

  /**
   * SplitsAndLumpsPanel.computeSplitsAndLumps for each version the taxonomy offers: one line
   * of JSON each in outDir/<name>.jsonl, with the result's lists and counts, or "error" where
   * the panel shows "not available" (the processor fails).
   */
  static void writeSplits(JsonObject testCase, ReportSet reportSet, Taxonomy taxonomy,
      boolean isAvilist, StoredQueries.RestoredQuery restored, QueryPreferences queryPreferences,
      File outDir) throws IOException {
    var queryDefinition = restored.rawQueryDefinition(taxonomy, reportSet, Taxon.Type.species);
    var countablePredicate = restored.countablePredicate(taxonomy, queryPreferences);
    var lines = new ArrayList<String>();
    for (String version : isAvilist ? AVILIST_SPLIT_VERSIONS : CLEMENTS_SPLIT_VERSIONS) {
      JsonObject out = new JsonObject();
      out.addProperty("version", version);
      SplitsAndLumpsProcessor.SplitsAndLumpsResult result;
      try {
        result = new SplitsAndLumpsProcessor().process(reportSet, taxonomy, queryDefinition,
            countablePredicate, "/report-" + version + ".csv");
      } catch (RuntimeException e) {
        out.addProperty("error", true);
        lines.add(out.toString());
        continue;
      }
      out.add("splits", splitResults(result.splits));
      out.add("lumps", splitResults(result.lumps));
      out.add("possibleSplits", splitResults(result.possibleSplits));
      out.add("possibleLumps", splitResults(result.possibleLumps));
      out.add("possibleLumpOrSplit", splitResults(result.possibleLumpOrSplit));
      out.addProperty("knownSplitCount", result.knownSplitCount);
      out.addProperty("knownLumpCount", result.knownLumpCount);
      out.addProperty("possibleSplitCount", result.possibleSplitCount);
      out.addProperty("possibleLumpCount", result.possibleLumpCount);
      out.addProperty("unresolvedSpMinimum", result.unresolvedSpMinimum);
      out.addProperty("unresolvedSpMaximum", result.unresolvedSpMaximum);
      lines.add(out.toString());
    }
    Files.write(new File(outDir, testCase.get("name").getAsString() + ".jsonl").toPath(), lines,
        StandardCharsets.UTF_8);
  }

  private static com.google.gson.JsonArray splitResults(
      List<SplitsAndLumpsProcessor.SplitsAndLumpsResult.SingleResult> results) {
    var array = new com.google.gson.JsonArray();
    for (var single : results) {
      JsonObject item = new JsonObject();
      var current = new com.google.gson.JsonArray();
      single.currentTaxa.forEach(current::add);
      item.add("current", current);
      var old = new com.google.gson.JsonArray();
      for (var species : single.oldTaxa) {
        var pair = new com.google.gson.JsonArray();
        pair.add(species.scientific);
        pair.add(species.common);
        old.add(pair);
      }
      item.add("old", old);
      var possible = new com.google.gson.JsonArray();
      for (var species : single.possibleOldTaxa) {
        var pair = new com.google.gson.JsonArray();
        pair.add(species.scientific);
        pair.add(species.common);
        possible.add(pair);
      }
      item.add("possibleOld", possible);
      item.addProperty("unresolvedSp", single.unresolvedSp);
      array.add(item);
    }
    return array;
  }


  /**
   * YearComparisonProcessor.process with the case's year range ("from", "to"), as the year
   * comparison panel runs it: outDir/<name>.json with the years, each species (its sighting
   * taxon, first year ever, and per whole year and half: [year, sightings, earliest, latest];
   * the days it's drawn on per year, sorted), and the species counted per year.
   */
  static void writeYears(JsonObject testCase, ReportSet reportSet, Taxonomy taxonomy,
      StoredQueries.RestoredQuery restored, QueryPreferences queryPreferences, File outDir,
      Location rootLocation, LocationNames locationNames)
      throws IOException {
    var queryDefinition = restored.rawQueryDefinition(taxonomy, reportSet, Taxon.Type.species);
    var countablePredicate = restored.countablePredicate(taxonomy, queryPreferences);
    java.util.function.Predicate<com.scythebill.birdlist.model.sighting.Sighting> range = null;
    if (testCase.has("from")) {
      range = com.scythebill.birdlist.model.query.SightingPredicates.afterOrEquals(
          com.scythebill.birdlist.model.date.PartialDate.of(
              com.scythebill.birdlist.model.date.PartialField.YEAR,
              testCase.get("from").getAsInt()));
    }
    if (testCase.has("to")) {
      var to = com.scythebill.birdlist.model.query.SightingPredicates.beforeOrEquals(
          com.scythebill.birdlist.model.date.PartialDate.of(
              com.scythebill.birdlist.model.date.PartialField.YEAR,
              testCase.get("to").getAsInt()));
      range = range == null ? to : range.and(to);
    }
    var result = new YearComparisonProcessor(reportSet, taxonomy, queryDefinition,
        countablePredicate).process(range);
    JsonObject out = new JsonObject();
    out.addProperty("firstYear", result.getEarliestYear());
    out.addProperty("lastYear", result.getLatestYear());
    var species = new com.google.gson.JsonArray();
    for (var speciesResult : result.speciesResults()) {
      JsonObject item = new JsonObject();
      var taxon = speciesResult.getResolved().getSightingTaxon();
      item.addProperty("taxon", taxon.getType() + ":" + String.join(",", taxon.getIds()));
      item.addProperty("firstYearEver", speciesResult.firstYearEver());
      item.addProperty("yearsPresent", speciesResult.yearsPresent());
      item.addProperty("totalSightings", speciesResult.totalSightings());
      for (var half : YearComparisonProcessor.SplitYearKey.values()) {
        var years = new com.google.gson.JsonArray();
        for (int year = result.getEarliestYear(); year <= result.getLatestYear(); year++) {
          var yearResult = speciesResult.getYearResult(half, year);
          if (yearResult == null) {
            continue;
          }
          var row = new com.google.gson.JsonArray();
          row.add(year);
          row.add(yearResult.frequency());
          row.add(partialDate(yearResult.earliest()));
          row.add(partialDate(yearResult.latest()));
          years.add(row);
        }
        item.add(half.name(), years);
        var total = speciesResult.total(half);
        var totalRow = new com.google.gson.JsonArray();
        totalRow.add(total.frequency());
        totalRow.add(partialDate(total.earliest()));
        totalRow.add(partialDate(total.latest()));
        item.add(half.name() + "_total", totalRow);
      }
      var days = new com.google.gson.JsonArray();
      for (int year = result.getEarliestYear(); year <= result.getLatestYear(); year++) {
        var yearDays = new ArrayList<>(speciesResult.sightingDays(year));
        if (yearDays.isEmpty()) {
          continue;
        }
        java.util.Collections.sort(yearDays);
        var row = new com.google.gson.JsonArray();
        row.add(year);
        var list = new com.google.gson.JsonArray();
        yearDays.forEach(list::add);
        row.add(list);
        days.add(row);
      }
      item.add("days", days);
      species.add(item);
    }
    out.add("species", species);
    var counts = new JsonObject();
    for (var half : YearComparisonProcessor.SplitYearKey.values()) {
      var perYear = new com.google.gson.JsonArray();
      for (int year = result.getEarliestYear(); year <= result.getLatestYear(); year++) {
        perYear.add(result.speciesCount(half, year));
      }
      counts.add(half.name(), perYear);
      counts.addProperty(half.name() + "_all", result.speciesCountAllYears(half));
    }
    out.add("counts", counts);
    var firstSeen = new com.google.gson.JsonArray();
    for (int[] days : result.firstSeenDaysByYear()) {
      var list = new com.google.gson.JsonArray();
      for (int day : days) {
        list.add(day);
      }
      firstSeen.add(list);
    }
    out.add("firstSeenDays", firstSeen);
    Files.writeString(new File(outDir, testCase.get("name").getAsString() + ".json").toPath(),
        out.toString());
    writeYearDetails(testCase, result, outDir);
    // Save as spreadsheet (YearComparisonPanel.saveSpreadsheet), whole years and split into
    // halves: outDir/<name>.xlsx and <name>.split.xlsx.
    for (boolean split : new boolean[] {false, true}) {
      String name = testCase.get("name").getAsString() + (split ? ".split" : "") + ".xlsx";
      try (var stream = new java.io.BufferedOutputStream(
          new java.io.FileOutputStream(new File(outDir, name)))) {
        YearComparisonSpreadsheet.write(result, split, rootLocation, locationNames, stream);
      }
    }
  }

  /** A season row: per month, bars or dots; bars as sightings per week per quarter. */
  private static JsonObject seasonRow(YearComparisonSpeciesDetail.SeasonRow row) {
    JsonObject out = new JsonObject();
    var months = new com.google.gson.JsonArray();
    for (int month = 0; month < 12; month++) {
      JsonObject item = new JsonObject();
      if (row.showsBars(month)) {
        var bars = new com.google.gson.JsonArray();
        for (int quarter = 0; quarter < YearComparisonSpeciesDetail.SeasonRow.BINS_PER_MONTH;
            quarter++) {
          bars.add(row.sightingsPerWeek(month, quarter));
        }
        item.add("bars", bars);
      } else {
        var dots = new com.google.gson.JsonArray();
        row.daysSeen(month).forEach(dots::add);
        item.add("dots", dots);
      }
      months.add(item);
    }
    out.add("months", months);
    out.addProperty("largestBar", row.largestBar());
    return out;
  }

  /**
   * The species detail pane (YearComparisonSpeciesDetail.setSpecies) for every 25th species
   * and the ten seen most:
   * its summary, the all-years row, each year's row (newest first) and the record-date ticks
   * (addTicks: day, label, tooltip), to outDir/<name>.detail.json.
   */
  static void writeYearDetails(JsonObject testCase,
      YearComparisonProcessor.ComparisonResult result, File outDir) throws IOException {
    var half1 = YearComparisonProcessor.SplitYearKey.H1;
    var half2 = YearComparisonProcessor.SplitYearKey.H2;
    var details = new com.google.gson.JsonArray();
    var all = result.speciesResults();
    // Every 25th species, and the ten seen most (whose busy months show bars)
    var chosen = new TreeSet<Integer>();
    for (int i = 0; i < all.size(); i += 25) {
      chosen.add(i);
    }
    var bySightings = new ArrayList<Integer>();
    for (int i = 0; i < all.size(); i++) {
      bySightings.add(i);
    }
    bySightings.sort(Comparator.comparingInt((Integer i) -> -all.get(i).totalSightings())
        .thenComparingInt(i -> i));
    chosen.addAll(bySightings.subList(0, Math.min(10, bySightings.size())));
    for (int i : chosen) {
      var species = all.get(i);
      JsonObject item = new JsonObject();
      var taxon = species.getResolved().getSightingTaxon();
      item.addProperty("taxon", taxon.getType() + ":" + String.join(",", taxon.getIds()));
      item.addProperty("summary", Messages.getFormattedMessage(
          Name.YEAR_COMPARISON_DETAIL_SUMMARY_FORMAT, species.yearsPresent(),
          result.yearCount(), YearComparisonGrid.sightingsText(species.totalSightings())));
      var allYears = new YearComparisonSpeciesDetail.SeasonRow();
      var years = new com.google.gson.JsonArray();
      for (int year = result.getLatestYear(); year >= result.getEarliestYear(); year--) {
        var row = new YearComparisonSpeciesDetail.SeasonRow();
        for (int day : species.sightingDays(year)) {
          row.add(year, day);
          allYears.add(year, day);
        }
        JsonObject yearRow = seasonRow(row);
        yearRow.addProperty("year", year);
        var yearResult = species.getYearResult(YearComparisonProcessor.SplitYearKey.WHOLE_YEAR,
            year);
        yearRow.addProperty("tooltip", yearResult == null ? ""
            : YearComparisonGrid.yearTooltip(year, yearResult));
        years.add(yearRow);
      }
      item.add("allYears", seasonRow(allYears));
      item.add("years", years);
      var ticks = new com.google.gson.JsonArray();
      for (var half : List.of(half1, half2)) {
        var total = species.total(half);
        var earliest = total.earliest();
        var latest = total.latest();
        if (earliest == null || latest == null) {
          continue;
        }
        String halfName = YearComparisonSpeciesDetail.halfLabel(half);
        String earliestTooltip = Messages.getFormattedMessage(
            Name.YEAR_COMPARISON_EARLIEST_FORMAT, halfName, withYear(earliest));
        String latestTooltip = Messages.getFormattedMessage(
            Name.YEAR_COMPARISON_LATEST_FORMAT, halfName, withYear(latest));
        var first = new com.google.gson.JsonArray();
        first.add(YearComparisonSpeciesDetail.tickDay(earliest, false));
        first.add(withoutYear(earliest));
        if (earliest.equals(latest)) {
          first.add(earliestTooltip + "\n" + latestTooltip);
          ticks.add(first);
        } else {
          first.add(earliestTooltip);
          ticks.add(first);
          var last = new com.google.gson.JsonArray();
          last.add(YearComparisonSpeciesDetail.tickDay(latest, true));
          last.add(withoutYear(latest));
          last.add(latestTooltip);
          ticks.add(last);
        }
      }
      item.add("ticks", ticks);
      details.add(item);
    }
    Files.writeString(
        new File(outDir, testCase.get("name").getAsString() + ".detail.json").toPath(),
        details.toString());
  }

  private static String withoutYear(com.scythebill.birdlist.model.date.PartialDate date) {
    return com.scythebill.birdlist.model.date.PartialDateDisplay.toUserStringWithoutYear(
        date, Locale.getDefault());
  }

  private static String withYear(com.scythebill.birdlist.model.date.PartialDate date) {
    return Messages.getFormattedMessage(Name.YEAR_COMPARISON_DATE_WITH_YEAR_FORMAT,
        withoutYear(date), String.valueOf(
            date.get(com.scythebill.birdlist.model.date.PartialField.YEAR)));
  }

  private static com.google.gson.JsonElement partialDate(
      com.scythebill.birdlist.model.date.PartialDate date) {
    if (date == null) {
      return com.google.gson.JsonNull.INSTANCE;
    }
    var fields = new com.google.gson.JsonArray();
    for (var field : List.of(com.scythebill.birdlist.model.date.PartialField.YEAR,
        com.scythebill.birdlist.model.date.PartialField.MONTH,
        com.scythebill.birdlist.model.date.PartialField.DAY)) {
      if (date.isSupported(field)) {
        fields.add(date.get(field));
      } else {
        fields.add(com.google.gson.JsonNull.INSTANCE);
      }
    }
    return fields;
  }


  /**
   * TimelinePanel.showQueryInList: TimelineData for the case's query, as outDir/<name>.json:
   * the lifers in order, each year and day ([date fields, species sorted, place, lifers]),
   * the decades from the first to the last day's, milestones, and the undated counts.
   */
  static void writeTimeline(JsonObject testCase, ReportSet reportSet, Taxonomy taxonomy,
      StoredQueries.RestoredQuery restored, QueryPreferences queryPreferences, File outDir)
      throws IOException {
    var queryProcessor = new QueryProcessor(reportSet, taxonomy);
    queryProcessor.onlyIncludeCountableSightings().dontIncludeFamilyNames();
    QueryResults results = queryProcessor.runQuery(
        restored.rawQueryDefinition(taxonomy, reportSet, Taxon.Type.species),
        restored.countablePredicate(taxonomy, queryPreferences), Taxon.Type.species);
    TimelineData data = TimelineData.fromSightings(
        results.getAllSightings(), taxonomy, reportSet.getLocations()::getLocation);
    JsonObject out = new JsonObject();
    var lifers = new com.google.gson.JsonArray();
    var all = new ArrayList<>(data.latestLifers(java.time.LocalDate.of(9999, 12, 31),
        Integer.MAX_VALUE));
    java.util.Collections.reverse(all);
    for (var lifer : all) {
      var row = new com.google.gson.JsonArray();
      row.add(lifer.speciesId());
      row.add(lifer.day().toString());
      lifers.add(row);
    }
    out.add("lifers", lifers);
    out.add("years", timelinePeriods(data.years()));
    out.add("days", timelinePeriods(data.days()));
    var decades = new com.google.gson.JsonArray();
    if (data.firstDay().isPresent()) {
      int first = TimelineData.decadeOf(data.firstDay().get().getYear()) - 100;
      int last = TimelineData.decadeOf(data.lastDay().get().getYear()) + 100;
      for (int decade = first; decade <= last; decade += 10) {
        var totals = data.decade(decade);
        if (totals.count() > 0) {
          var row = new com.google.gson.JsonArray();
          row.add(decade);
          row.add(totals.count());
          row.add(totals.lifers());
          decades.add(row);
        }
      }
    }
    out.add("decades", decades);
    var milestones = new com.google.gson.JsonArray();
    for (var milestone : data.milestones()) {
      var row = new com.google.gson.JsonArray();
      row.add(milestone.number());
      row.add(milestone.lifer().speciesId());
      row.add(milestone.lifer().day().toString());
      milestones.add(row);
    }
    out.add("milestones", milestones);
    out.addProperty("lifeListTotal", data.lifeListTotal());
    out.addProperty("undatedSpecies", data.undatedSpeciesCount());
    out.addProperty("sightingsInNoYear", data.sightingsInNoYear());
    out.addProperty("sightingsOnNoDay", data.sightingsOnNoDay());
    out.addProperty("latestDay", data.lastDay().map(Object::toString).orElse(null));
    Files.writeString(new File(outDir, testCase.get("name").getAsString() + ".json").toPath(),
        out.toString());
  }

  private static com.google.gson.JsonArray timelinePeriods(List<TimelineData.Period> periods) {
    var array = new com.google.gson.JsonArray();
    for (var period : periods) {
      var row = new com.google.gson.JsonArray();
      row.add(partialDate(period.date()));
      var species = new com.google.gson.JsonArray();
      period.species().stream().sorted().forEach(species::add);
      row.add(species);
      row.add(period.location() == null ? null : period.location().getId());
      row.add(period.lifers());
      array.add(row);
    }
    return array;
  }


  /**
   * TotalTicksPanel.saveSpreadsheet's workbook (private to the panel, so its body is copied
   * here): locations across, most species first; species down, in taxonomic order; a 1 where
   * the species was counted; sums along the second row and the last column.
   */
  static void writeTicksSpreadsheet(com.google.common.collect.Multimap<String, String> totalTicks,
      ReportSet reportSet, Taxonomy taxonomy, LocationNames locationNames, File out)
      throws IOException {
    var inverted = com.google.common.collect.Multimaps.invertFrom(totalTicks,
        com.google.common.collect.ArrayListMultimap.<String, String>create());
    List<com.scythebill.birdlist.model.taxa.Taxon> sortedTaxa = totalTicks.keySet().stream()
        .map(taxonomy::getTaxon)
        .distinct()
        .sorted(java.util.Comparator.comparingInt(
            com.scythebill.birdlist.model.taxa.Taxon::getTaxonomyIndex))
        .collect(java.util.stream.Collectors.toCollection(ArrayList::new));
    java.util.Comparator<Location> speciesCountComparator = java.util.Comparator.comparingInt(
        location -> inverted.get(location.getId()).size());
    List<Location> sortedLocations = totalTicks.values().stream()
        .distinct()
        .map(reportSet.getLocations()::getLocation)
        .sorted(speciesCountComparator.reversed())
        .collect(java.util.stream.Collectors.toCollection(ArrayList::new));

    var workbook = new org.apache.poi.xssf.usermodel.XSSFWorkbook();
    var headerStyle = workbook.createCellStyle();
    headerStyle.setFont(com.scythebill.birdlist.ui.io.SpreadsheetFonts.createBoldFont(workbook));
    var sheet = workbook.createSheet();
    var locationHeader = sheet.createRow(0);
    for (int i = 0; i < sortedLocations.size(); i++) {
      org.apache.poi.ss.util.CellUtil.createCell(
          locationHeader, i + 1, locationNames.name(sortedLocations.get(i)), headerStyle);
    }
    var totalRow = sheet.createRow(1);
    for (int i = 0; i < sortedLocations.size() + 1; i++) {
      var cell = totalRow.createCell(i + 1);
      var range = new org.apache.poi.ss.util.CellRangeAddress(
          2, sortedTaxa.size() + 1, i + 1, i + 1);
      cell.setCellFormula(String.format("SUM(%s)", range.formatAsString()));
    }
    var localNames = taxonomy.getLocalNames();
    for (int i = 0; i < sortedTaxa.size(); i++) {
      var taxonRow = sheet.createRow(i + 2);
      var taxon = sortedTaxa.get(i);
      taxonRow.createCell(0).setCellValue(localNames.compoundName(taxon, false));
      for (int j = 0; j < sortedLocations.size(); j++) {
        if (totalTicks.containsEntry(taxon.getId(), sortedLocations.get(j).getId())) {
          taxonRow.createCell(j + 1).setCellValue(1.0);
        }
      }
      var totalCell = taxonRow.createCell(sortedLocations.size() + 1);
      var range = new org.apache.poi.ss.util.CellRangeAddress(
          i + 2, i + 2, 1, sortedLocations.size());
      totalCell.setCellFormula(String.format("SUM(%s)", range.formatAsString()));
    }
    sheet.autoSizeColumn(0);
    sheet.createFreezePane(1, 2);
    try (var stream = new java.io.FileOutputStream(out)) {
      workbook.write(stream);
    }
  }

  /**
   * TotalTicksProcessor.computeTotalTicks for countries (offshore regions with them and
   * separate), states and counties: outDir/<name>.json
   * with each kind's total and, per species in order, its places' codes (or IDs) sorted.
   */
  static void writeTicks(JsonObject testCase, ReportSet reportSet, Taxonomy taxonomy,
      StoredQueries.RestoredQuery restored, QueryPreferences queryPreferences, File outDir,
      LocationNames locationNames) throws IOException {
    JsonObject out = new JsonObject();
    var predefined = PredefinedLocations.loadAndParse();
    for (var type : List.of(TotalTicksProcessor.TotalTickType.COUNTRY,
        TotalTicksProcessor.TotalTickType.COUNTRY_OFFSHORE_SEPARATE,
        TotalTicksProcessor.TotalTickType.STATE, TotalTicksProcessor.TotalTickType.COUNTY)) {
      var ticks = new TotalTicksProcessor().computeTotalTicks(reportSet, predefined, type,
          taxonomy, restored.rawQueryDefinition(taxonomy, reportSet, Taxon.Type.species),
          restored.countablePredicate(taxonomy, queryPreferences));
      JsonObject kind = new JsonObject();
      kind.addProperty("total", ticks.size());
      var species = new com.google.gson.JsonArray();
      for (String speciesId : ticks.keySet()) {
        var row = new com.google.gson.JsonArray();
        row.add(speciesId);
        var keys = new com.google.gson.JsonArray();
        ticks.get(speciesId).stream().map(id -> {
          if (id == null) {
            return "null";
          }
          Location location = reportSet.getLocations().getLocation(id);
          String code = location == null ? null
              : com.scythebill.birdlist.model.sighting.Locations.getLocationCode(location);
          return code != null ? code : id;
        }).sorted().forEach(keys::add);
        row.add(keys);
        species.add(row);
      }
      kind.add("species", species);
      // TotalTicksPanel.showQueryResults: inverted, most species first (a stable sort).
      var inverted = com.google.common.collect.Multimaps.invertFrom(ticks,
          com.google.common.collect.ArrayListMultimap.<String, String>create());
      var places = new com.google.gson.JsonArray();
      inverted.asMap().entrySet().stream()
          .sorted(java.util.Comparator.comparingInt(
              (java.util.Map.Entry<String, java.util.Collection<String>> e) -> e.getValue().size())
              .reversed())
          .forEach(e -> {
            var row = new com.google.gson.JsonArray();
            Location location = reportSet.getLocations().getLocation(e.getKey());
            String code = location == null ? null
                : com.scythebill.birdlist.model.sighting.Locations.getLocationCode(location);
            row.add(code != null ? code : e.getKey());
            row.add(e.getValue().size());
            places.add(row);
          });
      kind.add("places", places);
      if (!ticks.isEmpty()) {  // TotalTicksPanel disables Save as spreadsheet with none
        writeTicksSpreadsheet(ticks, reportSet, taxonomy, locationNames, new File(outDir,
            testCase.get("name").getAsString() + "." + type.name() + ".xlsx"));
      }
      // TotalTicksMapComputation: species per map code, the codes drawn as zero rather than no
      // data, and (for countries) the regions drawn as part of another country.
      try {
        var map = TotalTicksMapComputation.compute(
            com.google.common.util.concurrent.MoreExecutors.newDirectExecutorService(),
            reportSet, predefined, taxonomy,
            restored.rawQueryDefinition(taxonomy, reportSet, Taxon.Type.species),
            restored.countablePredicate(taxonomy, queryPreferences), type).get();
        JsonObject mapOut = new JsonObject();
        JsonObject counts = new JsonObject();
        new TreeSet<>(map.regionCodesWithData()).forEach(c -> counts.addProperty(c, map.countFor(c)));
        mapOut.add("counts", counts);
        var seeded = new com.google.gson.JsonArray();
        new TreeSet<>(TotalTicksMapComputation.seedCodesForTier(type)).forEach(seeded::add);
        mapOut.add("seeded", seeded);
        JsonObject groups = new JsonObject();
        if (type == TotalTicksProcessor.TotalTickType.COUNTRY) {
          new TreeMap<>(TotalTicksMapComputation.combinedCountryGroupCodes(reportSet, predefined))
              .forEach(groups::addProperty);
        }
        mapOut.add("groups", groups);
        mapOut.addProperty("species", map.totalDistinctSpecies());
        kind.add("map", mapOut);
      } catch (Exception e) {
        throw new IOException(e);
      }
      out.add(type.name(), kind);
    }
    Files.writeString(new File(outDir, testCase.get("name").getAsString() + ".json").toPath(),
        out.toString());
  }


  /** Takes work and never does it. */
  private static final class NeverRuns
      extends com.google.common.util.concurrent.AbstractListeningExecutorService {
    @Override public void execute(Runnable task) {}

    @Override public void shutdown() {}

    @Override public List<Runnable> shutdownNow() {
      return List.of();
    }

    @Override public boolean isShutdown() {
      return false;
    }

    @Override public boolean isTerminated() {
      return false;
    }

    @Override public boolean awaitTermination(long timeout, java.util.concurrent.TimeUnit unit) {
      return true;
    }
  }
}
