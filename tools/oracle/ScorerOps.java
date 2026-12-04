// Scythebill's load of a .bsxm (as ChecklistOps.java), then its ranking of species for
// entering sightings (LocationTaxonScorer, used as is from the ui module), written out:
//   java -cp <ui cp> ScorerOps.java taxon.xml avilist.xml appResources in.bsxm out.txt \
//       DISPLAY CASE...
// DISPLAY is "clements" or "avilist". CASE is "LOC:MONTH" (SingleLocationSpeciesListPanel:
// the list's sightings, for location LOC on a date in MONTH, or "-" for no date) or
// "editor:LOC" (EditChecklistPanel: no sightings, LOC's parent, no date), or
// "new:LOC:CODE:MONTH", a built-in place not in the list yet, inside LOC (the panel adds it
// to score it if it has a checklist; put it last, as it changes the list). For each case,
// "== CASE" then "ID SCORE" for every taxon of DISPLAY that scores, in taxonomic order.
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
import com.scythebill.birdlist.model.xml.XmlReportSetImport;
import com.scythebill.birdlist.model.xml.XmlTaxonImport;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.*;
import com.google.common.util.concurrent.MoreExecutors;
import com.scythebill.birdlist.model.date.PartialDate;
import com.scythebill.birdlist.model.date.PartialField;
import com.scythebill.birdlist.model.sighting.Location;
import com.scythebill.birdlist.model.sighting.ReentrantReadWriteLockSightingsLock;
import com.scythebill.birdlist.model.sighting.ReportSetMutatorImpl;
import com.scythebill.birdlist.model.sighting.Sighting;
import com.scythebill.birdlist.model.sighting.Trips;
import com.scythebill.birdlist.model.taxa.Taxon;
import com.scythebill.birdlist.model.taxa.TaxonUtils;
import com.scythebill.birdlist.ui.util.LocationTaxonScorer;
import com.scythebill.birdlist.ui.util.TaxonScorer;
import java.util.regex.*;

public class ScorerOps {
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
    StringBuilder out = new StringBuilder();
    for (int i = 6; i < args.length; i++) {
      String[] parts = args[i].split(":");
      TaxonScorer scorer;
      if (parts[0].equals("new")) {
        // SingleLocationSpeciesListPanel's HACK: a built-in place not in the list yet, with
        // a checklist, is added so that it can be scored.
        Location parent = reportSet.getLocations().getLocation(parts[1]);
        Location location = null;
        for (PredefinedLocations.PredefinedLocation predefined
            : injector.getInstance(PredefinedLocations.class).getPredefinedLocations(parent)) {
          if (parts[2].equals(predefined.getCode())) {
            location = predefined.create(reportSet.getLocations(), parent);
          }
        }
        Location root = location;
        while (root != null && root.getId() == null) {
          if (root.isBuiltInLocation() && checklists.hasChecklist(display, reportSet, root)) {
            reportSet.getLocations().ensureAdded(root);
            break;
          }
          root = root.getParent();
        }
        PartialDate date = parts[3].equals("-")
            ? null : PartialDate.of(PartialField.MONTH, Integer.parseInt(parts[3]));
        scorer = LocationTaxonScorer.newTaxonScorer(display, reportSet, root, date, checklists);
      } else if (parts[0].equals("editor")) {
        ReportSet empty = new ReportSet(reportSet.getLocations(),
            new Trips(reportSet.getLocations()), new ArrayList<Sighting>(), clements,
            ReportSetMutatorImpl::new, new ReentrantReadWriteLockSightingsLock());
        Location location = reportSet.getLocations().getLocation(parts[1]);
        scorer = LocationTaxonScorer.newTaxonScorer(
            display, empty, location.getParent(), null, checklists);
      } else {
        Location location = reportSet.getLocations().getLocation(parts[0]);
        PartialDate date = parts[1].equals("-")
            ? null : PartialDate.of(PartialField.MONTH, Integer.parseInt(parts[1]));
        scorer = LocationTaxonScorer.newTaxonScorer(
            display, reportSet, location, date, checklists);
      }
      scorer.start(MoreExecutors.newDirectExecutorService()).get();
      out.append("== ").append(args[i]).append('\n');
      TaxonScorer finalScorer = scorer;
      TaxonUtils.visitTaxa(display, taxon -> {
        long score = finalScorer.getScore(taxon.getId());
        if (score != 0) {
          out.append(taxon.getId()).append(' ').append(score).append('\n');
        }
        return true;
      });
    }
    java.nio.file.Files.writeString(Paths.get(args[4]), out.toString());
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
