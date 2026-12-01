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


// Scythebill's load of a .bsxm (as RoundTrip.java), then a change to the list's extended
// taxonomies as its Manage taxonomies screen makes it, then save:
//   java -cp <cp> TaxonomyOps.java taxon.xml avilist.xml appResources in.bsxm out.bsxm OP...
// "delete:ID" is TaxonomyManagementPanel.removeTaxonomy (its sightings, then the taxonomy);
// "removeSighting:TAXON" removes the first sighting of that taxon on its own, as the Species
// screen deletes one; "none" just loads and saves.

public class TaxonomyOps {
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

    for (int i = 5; i < args.length; i++) {
      String[] op = args[i].split(":", 2);
      switch (op[0]) {
        case "delete" -> delete(reportSet, op[1]);
        case "none" -> { }
        case "removeSighting" -> {
          // SightingBrowsePanel's delete: the first sighting of that taxon, on its own.
          for (var sighting : reportSet.getSightings()) {
            if (sighting.getTaxon().getIds().contains(op[1])) {
              reportSet.mutator().removing(List.of(sighting)).mutate();
              break;
            }
          }
        }
        default -> throw new IllegalArgumentException(args[i]);
      }
    }
    try (Writer w = new OutputStreamWriter(new FileOutputStream(args[4]), StandardCharsets.UTF_8)) {
      new XmlReportSetExport().export(w, "UTF-8", reportSet, clements);
    }
    System.out.println("round trip done: " + reportSet.getSightings().size() + " sightings");
  }

  /** TripInfoBrowsePanel.save, with the edited values in place of its fields. */
  /** TaxonomyManagementPanel.removeTaxonomy, after its confirmation. */
  static void delete(ReportSet reportSet, String taxonomyId) {
    com.scythebill.birdlist.model.taxa.Taxonomy taxonomy = null;
    for (var candidate : com.scythebill.birdlist.model.sighting.ReportSetExtensions
        .extendedTaxonomies(reportSet)) {
      if (candidate.getId().equals(taxonomyId)) taxonomy = candidate;
    }
    if (taxonomy == null) throw new IllegalArgumentException("no taxonomy " + taxonomyId);
    List<com.scythebill.birdlist.model.sighting.Sighting> sightingsToDelete = new ArrayList<>();
    for (var sighting : reportSet.getSightings()) {
      if (sighting.getTaxonomy() == taxonomy) {
        sightingsToDelete.add(sighting);
      }
    }
    reportSet.mutator().removing(sightingsToDelete).mutate();
    com.scythebill.birdlist.model.sighting.ReportSetExtensions.removeExtendedTaxonomy(reportSet, taxonomy);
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
