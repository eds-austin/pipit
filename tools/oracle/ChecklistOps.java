// Scythebill's load of a .bsxm (as RoundTrip.java), then a custom checklist edited or
// deleted as its Locations screen does, then save:
//   java -cp <cp> ChecklistOps.java taxon.xml avilist.xml appResources in.bsxm out.bsxm \
//       DISPLAY OP...
// DISPLAY is "clements" or "avilist". "delete:LOC" is ReportSetExtensions.removeChecklist.
// "edit:LOC:CHANGE;..." is EditChecklistPanel (its table model copied below): CHANGE is
// "status=ID=TEXT" (TEXT "native" or a status text), "remove=ID" or "add=ID", with display
// taxon IDs; then OK rebuilds the map (Maps.newHashMapWithExpectedSize) and saves it.
// "sightings:LOC" is CreateChecklistPanel.yourSightings (copied below): a new checklist from
// every sighting in LOC; follow it with "edit:LOC" for its editor's OK, as Pipit saves it.
// "text:LOC:STEP,..." is CreateChecklistFromTextPanel (copied below), then its OK button. Each
// STEP is "type=FILE" (FILE's text added to the text area, on a new line if it has any, as
// typing does), or "click" (Start, Add more or Try harder, as the panel's state says). The text
// left after each click is written to out.bsxm.txt, with "found N" lines. Needs the ui module.
// "ebird:LOC:CODE+CODE..." is EBirdSpeciesListApi.fetch with eBird's answer given (copied
// below: no request): CODE are eBird species codes. Follow both with "edit:LOC" as above.
import com.google.common.base.Charsets;
import com.google.common.io.Files;
import com.google.inject.AbstractModule;
import com.google.inject.Guice;
import com.google.inject.Injector;
import com.google.inject.Provides;
import com.google.inject.Singleton;
import com.scythebill.birdlist.model.checklist.Checklists;
import com.scythebill.birdlist.model.sighting.PredefinedLocationPopulator;
import com.scythebill.birdlist.model.sighting.PredefinedLocations;
import com.scythebill.birdlist.model.sighting.ReportSet;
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
import java.util.*;
import java.util.regex.*;

public class ChecklistOps {
  public static void main(String[] args) throws Exception {
    Taxonomy clements;
    try (Reader r = reader(args[0])) {
      clements = new XmlTaxonImport().importTaxa(r);
    }
    MappedTaxonomy avilist;
    try (Reader r = reader(args[1])) {
      avilist = new XmlTaxonImport().importMappedTaxa(r, clements);
    }
    Injector injector = Guice.createInjector(new UpgraderModule(), new AbstractModule() {
      @Provides @Singleton PredefinedLocations predefinedLocations() {
        return PredefinedLocations.loadAndParse();
      }
    });
    Checklists checklists = injector.getInstance(Checklists.class);
    TaxonomyMappings mappings = new TaxonomyMappings(loaders(Paths.get(args[2])), checklists);

    ReportSet reportSet;
    try (BufferedReader r = new BufferedReader(reader(args[3]))) {
      String first = r.readLine();
      // ReportSetLoader strips a UTF-8 BOM.
      String text = (first != null && first.startsWith("﻿") ? first.substring(1) : first);
      StringBuilder all = new StringBuilder(text == null ? "" : text).append('\n');
      char[] buffer = new char[1 << 16];
      int n;
      while ((n = r.read(buffer)) > 0) all.append(buffer, 0, n);
      reportSet = new XmlReportSetImport().importReportSet(
          new StringReader(all.toString()), clements, com.google.common.base.Optional.of(avilist), mappings);
    }
    injector.getInstance(OneTimeUpgradeProcessor.class).upgradeReportSet(reportSet);
    injector.getInstance(UpgraderProcessing.class).upgradeReportSet(reportSet);
    PredefinedLocationPopulator.populate(
        reportSet.getLocations(), injector.getInstance(PredefinedLocations.class));

    Taxonomy display = args[5].equals("avilist") ? avilist : clements;
    for (int i = 6; i < args.length; i++) {
      String[] op = args[i].split(":", 3);
      var location = reportSet.getLocations().getLocation(op[1]);
      switch (op[0]) {
        case "delete" -> com.scythebill.birdlist.model.sighting.ReportSetExtensions
            .removeChecklist(reportSet, location);
        case "edit" -> edit(reportSet, location, display, op.length > 2 ? op[2] : "");
        case "sightings" -> yourSightings(reportSet, location, clements);
        case "text" -> fromText(reportSet, checklists, location, display, op[2], args[4] + ".txt");
        case "ebird" -> fromEBird(reportSet, checklists, location, clements, op[2]);
        default -> throw new IllegalArgumentException(args[i]);
      }
    }
    try (Writer w = new OutputStreamWriter(new FileOutputStream(args[4]), StandardCharsets.UTF_8)) {
      new XmlReportSetExport().export(w, "UTF-8", reportSet, clements);
    }
    System.out.println("round trip done: " + reportSet.getSightings().size() + " sightings");
  }

  /** CreateChecklistPanel.yourSightings, with taxonomyStore.getClements() given. */
  static void yourSightings(ReportSet reportSet,
      com.scythebill.birdlist.model.sighting.Location location, Taxonomy clements) {
    // Intentionally *don't* care about DefaultUserStore;  grab all the sightings.
    var processor = new com.scythebill.birdlist.model.query.QueryProcessor(reportSet, clements);
    java.util.function.Predicate<com.scythebill.birdlist.model.sighting.Sighting> predicate =
        com.scythebill.birdlist.model.query.SightingPredicates.in(location, reportSet.getLocations());
    var queryResults = processor.runQuery(predicate, null,
        com.scythebill.birdlist.model.taxa.Taxon.Type.subspecies);
    Map<com.scythebill.birdlist.model.sighting.SightingTaxon,
        com.scythebill.birdlist.model.checklist.Checklist.Status> checklistMap =
        com.google.common.collect.Maps.newHashMap();
    for (var resolved : queryResults.getTaxaAsList()) {
      if (resolved.getSmallestTaxonType() == com.scythebill.birdlist.model.taxa.Taxon.Type.family) {
        continue;
      }
      com.scythebill.birdlist.model.checklist.Checklist.Status status = null;
      for (var sighting : queryResults.getAllSightings(resolved)) {
        var sightingStatus = sighting.getSightingInfo().getSightingStatus();
        switch (sightingStatus) {
          case ID_UNCERTAIN, RECORD_NOT_ACCEPTED, DOMESTIC, RESTRAINED, UNSATISFACTORY_VIEWS, DEAD,
              NOT_BY_ME, SIGNS -> {
            // Ignore all these entries
          }
          case BETTER_VIEW_DESIRED, NONE ->
              status = com.scythebill.birdlist.model.checklist.Checklist.Status.NATIVE;
          case INTRODUCED -> status = com.scythebill.birdlist.model.checklist.Checklist.Status.INTRODUCED;
          case PROVISIONALLY_INTRODUCED -> status = com.scythebill.birdlist.model.checklist.Checklist.Status.PROVISIONALLY_INTRODUCED;
          case INTRODUCED_NOT_ESTABLISHED ->
              status = com.scythebill.birdlist.model.checklist.Checklist.Status.ESCAPED;
        }
        if (status != null) {
          break;
        }
      }
      if (status != null) {
        checklistMap.put(resolved.getParentOfAtLeastType(
            com.scythebill.birdlist.model.taxa.Taxon.Type.species), status);
      }
    }
    com.scythebill.birdlist.model.sighting.ReportSetExtensions.setChecklist(reportSet, location,
        new com.scythebill.birdlist.model.checklist.ClementsChecklist(checklistMap));
    reportSet.markDirty();
  }

  /** CreateChecklistFromTextPanel: its constructor, the parse button, typing, and OK. */
  static void fromText(ReportSet reportSet, Checklists checklists,
      com.scythebill.birdlist.model.sighting.Location location, Taxonomy taxonomy, String steps,
      String log) throws IOException {
    com.scythebill.birdlist.model.checklist.Checklist checklist = null;
    var checklistLocation = location.getParent();
    while (checklistLocation != null) {
      if (checklists.hasChecklist(taxonomy, reportSet, checklistLocation)) {
        checklist = checklists.getChecklist(reportSet, taxonomy, checklistLocation);
        break;
      }
      checklistLocation = checklistLocation.getParent();
    }
    var find = new com.scythebill.birdlist.ui.util.FindSpeciesInText(taxonomy, checklist);
    Set<com.scythebill.birdlist.model.sighting.SightingTaxon> foundSet = new HashSet<>();
    boolean useSecondarySearch = false;
    String text = "";
    StringBuilder out = new StringBuilder();
    for (String step : steps.split(",")) {
      if (step.startsWith("type=")) {
        String typed = java.nio.file.Files.readString(Paths.get(step.substring(5)));
        text = text.isEmpty() ? typed : text + "\n" + typed;
        useSecondarySearch = false;  // insertUpdate
        continue;
      }
      var search = useSecondarySearch
          ? find.secondarySearch(/*onlySingletonMatches=*/true)
          : find.primarySearch(/* onlySingletonMatches= */ true);
      var results = find.search(text, search);
      for (var resolved : results.found) {
        var sightingTaxon = resolved.getSightingTaxonInBaseTaxonomy();
        if (sightingTaxon != null) {
          foundSet.add(sightingTaxon);
        }
      }
      text = results.remainingText;
      useSecondarySearch = true;
      out.append("found ").append(results.found.size()).append(" total ").append(foundSet.size())
          .append('\n').append(text).append("\n----\n");
    }
    java.nio.file.Files.writeString(Paths.get(log), out.toString());

    Map<com.scythebill.birdlist.model.sighting.SightingTaxon,
        com.scythebill.birdlist.model.checklist.Checklist.Status> map;
    if (checklist == null) {
      map = com.google.common.collect.Maps.asMap(foundSet, com.google.common.base.Functions.constant(
          com.scythebill.birdlist.model.checklist.Checklist.Status.NATIVE));
    } else {
      map = com.google.common.collect.Maps.newHashMap();
      for (var taxon : foundSet) {
        var resolvedTaxon = taxon.resolve(taxonomy).getSightingTaxon();
        var status = checklist.getStatus(taxonomy, resolvedTaxon);
        // By default, species are "native".  But don't copy "endemic" status down to
        // a custom checklist.
        if (status == null
            || status == com.scythebill.birdlist.model.checklist.Checklist.Status.ENDEMIC) {
          status = com.scythebill.birdlist.model.checklist.Checklist.Status.NATIVE;
        }
        map.put(taxon, status);
      }
    }
    com.scythebill.birdlist.model.sighting.ReportSetExtensions.setChecklist(reportSet, location,
        new com.scythebill.birdlist.model.checklist.ClementsChecklist(map));
    reportSet.markDirty();
  }

  /** EBirdSpeciesListApi.fetch and resolveSpeciesCodes, with eBird's species codes given. */
  static void fromEBird(ReportSet reportSet, Checklists checklists,
      com.scythebill.birdlist.model.sighting.Location location, Taxonomy clements, String codes) {
    com.scythebill.birdlist.model.checklist.Checklist result =
        location.getEBirdHotspotId() != null ? null
            : checklists.getChecklist(reportSet, clements, location);
    if (result == null) {
      Set<String> eBirdSpeciesCodes = new HashSet<>(Arrays.asList(codes.split("\\+")));
      var nearestBuiltInChecklist =
          checklists.getNearestBuiltInChecklist(clements, /* reportSet= */ null, location);
      Map<com.scythebill.birdlist.model.sighting.SightingTaxon,
          com.scythebill.birdlist.model.checklist.Checklist.Status> checklistMap =
          com.google.common.collect.Maps.newHashMap();
      com.scythebill.birdlist.model.taxa.TaxonUtils.visitTaxa(clements, taxon -> {
        if (eBirdSpeciesCodes.contains(taxon.getAccountId())) {
          var sightingTaxon =
              com.scythebill.birdlist.model.sighting.SightingTaxons.newSightingTaxon(taxon.getId());
          if (nearestBuiltInChecklist == null) {
            checklistMap.put(sightingTaxon,
                com.scythebill.birdlist.model.checklist.Checklist.Status.NATIVE);
          } else {
            var status = nearestBuiltInChecklist.getStatus(clements, sightingTaxon);
            if (status != null) {
              checklistMap.put(sightingTaxon, status);
            }
          }
        }
        return true;
      });
      result = new com.scythebill.birdlist.model.checklist.ClementsChecklist(checklistMap);
    }
    com.scythebill.birdlist.model.sighting.ReportSetExtensions.setChecklist(reportSet, location,
        result);
    reportSet.markDirty();
  }

  /** EditChecklistPanel.TableRow. */
  record Row(com.scythebill.birdlist.model.sighting.SightingTaxon taxon,
      com.scythebill.birdlist.model.sighting.SightingTaxon.Resolved resolved,
      com.scythebill.birdlist.model.checklist.Checklist.Status[] status) {}

  /** EditChecklistPanel: its ChecklistTableModel, edits, and the OK button. */
  static void edit(ReportSet reportSet, com.scythebill.birdlist.model.sighting.Location location,
      Taxonomy taxonomy, String changes) {
    var checklist = (com.scythebill.birdlist.model.checklist.ClementsChecklist)
        com.scythebill.birdlist.model.sighting.ReportSetExtensions.getChecklist(reportSet, location);
    Map<com.scythebill.birdlist.model.sighting.SightingTaxon,
        com.scythebill.birdlist.model.checklist.Checklist.Status> checklistMap =
        com.google.common.collect.Maps.newHashMap(checklist.baseChecklistMap());
    var comparator = new com.scythebill.birdlist.model.util.ResolvedComparator();
    List<Row> list = new ArrayList<>();
    for (var entry : checklistMap.entrySet()) {
      list.add(new Row(entry.getKey(), entry.getKey().resolve(taxonomy),
          new com.scythebill.birdlist.model.checklist.Checklist.Status[] {entry.getValue()}));
    }
    Comparator<Row> byResolved = (a, b) -> comparator.compare(a.resolved(), b.resolved());
    Collections.sort(list, byResolved);
    for (String change : changes.isEmpty() ? new String[0] : changes.split(";")) {
      String[] parts = change.split("=", 3);
      switch (parts[0]) {
        case "status" -> {
          var status = parts[2].equals("native")
              ? com.scythebill.birdlist.model.checklist.Checklist.Status.NATIVE
              : com.scythebill.birdlist.model.checklist.Checklist.Status.valueOf(
                  parts[2].toUpperCase(Locale.ROOT).replace('-', '_'));
          rowOf(list, parts[1]).status()[0] = status;
        }
        case "remove" -> list.remove(rowOf(list, parts[1]));
        case "add" -> {
          var resolved = com.scythebill.birdlist.model.sighting.SightingTaxons.newResolved(
              taxonomy.getTaxon(parts[1]));
          var row = new Row(resolved.getSightingTaxonInBaseTaxonomy(), resolved,
              new com.scythebill.birdlist.model.checklist.Checklist.Status[] {
                  com.scythebill.birdlist.model.checklist.Checklist.Status.NATIVE});
          int index = Collections.binarySearch(list, row, byResolved);
          if (index < 0) {
            list.add(-(index + 1), row);
          }
        }
        default -> throw new IllegalArgumentException(change);
      }
    }
    Map<com.scythebill.birdlist.model.sighting.SightingTaxon,
        com.scythebill.birdlist.model.checklist.Checklist.Status> updated =
        com.google.common.collect.Maps.newHashMapWithExpectedSize(list.size());
    for (Row row : list) {
      updated.put(row.taxon(), row.status()[0]);
    }
    com.scythebill.birdlist.model.sighting.ReportSetExtensions.setChecklist(reportSet, location,
        new com.scythebill.birdlist.model.checklist.ClementsChecklist(updated));
  }

  static Row rowOf(List<Row> list, String displayId) {
    for (Row row : list) {
      var resolved = row.resolved();
      if (resolved.getType() == com.scythebill.birdlist.model.sighting.SightingTaxon.Type.SINGLE
          && resolved.getTaxon().getId().equals(displayId)) {
        return row;
      }
    }
    throw new IllegalArgumentException("no row " + displayId);
  }

  static Reader reader(String path) throws IOException {
    return new InputStreamReader(new FileInputStream(path), StandardCharsets.UTF_8);
  }

  /** The TaxonomyMappingLoaders that ApplicationModule registers. */
  @SuppressWarnings("unchecked")
  static java.util.Set<TaxonomyMappingLoader> loaders(Path appResources) throws IOException {
    Path module = appResources.resolve(
        "../java/com/scythebill/birdlist/app/ApplicationModule.java").normalize();
    String source = java.nio.file.Files.readString(module);
    Pattern loader = Pattern.compile(
        "new\\s+TaxonomyMappingLoader\\(\\s*\"([^\"]+)\"\\s*,\\s*Resources\\.asCharSource\\("
            + "\\s*Resources\\.getResource\\(\\s*\"([^\"]+)\"\\s*\\)"
            + "(?:[^;]*?Resources\\.getResource\\(\\s*\"([^\"]+)\"\\s*\\))?[^;]*;",
        Pattern.DOTALL);
    Matcher m = loader.matcher(source);
    java.util.Set<TaxonomyMappingLoader> result = new HashSet<>();
    while (m.find()) {
      File main = appResources.resolve(m.group(2)).toFile();
      File ssp = m.group(3) == null ? null : appResources.resolve(m.group(3)).toFile();
      result.add(new TaxonomyMappingLoader(m.group(1), Files.asCharSource(main, Charsets.UTF_8),
          ssp == null ? null : Files.asCharSource(ssp, Charsets.UTF_8)));
    }
    return result;
  }
}
