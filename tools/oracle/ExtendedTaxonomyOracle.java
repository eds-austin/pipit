package com.scythebill.birdlist.ui.taxonomy;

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
import com.scythebill.birdlist.model.sighting.Sighting;
import com.scythebill.birdlist.model.sighting.SightingTaxon;
import com.scythebill.birdlist.model.sighting.SightingTaxons;
import com.scythebill.birdlist.model.sighting.ReportSetExtensions;

// Scythebill's load of a .bsxm (as RoundTrip.java), then a list taxonomy (.btxm) change as its
// Manage taxonomies screen makes it:
//   java -cp <ui cp> com.scythebill.birdlist.ui.taxonomy.ExtendedTaxonomyOracle taxon.xml
//       avilist.xml appResources in.bsxm out OP
// "export:ID" writes the list's taxonomy ID as a .btxm to out (ExtendedTaxonomyXmlExporter);
// "install:F.btxm" and "replace:F.btxm" read F (ExtendedTaxonomyXmlImporter) and add it
// (ExtendedTaxonomyAdder: a new taxonomy, or a newer version of one in the list, its
// sightings mapped by name), then save the list to out, and the sightings that couldn't be
// mapped to out.failed.txt (left out, as PendingTaxonomyUpgrade.commitUpgrade leaves them).

public class ExtendedTaxonomyOracle {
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

    String[] op = args[5].split(":", 2);
    switch (op[0]) {
      case "export" -> {
        Taxonomy taxonomy = ReportSetExtensions.getExtendedTaxonomy(reportSet, op[1]);
        try (Writer w = new OutputStreamWriter(new FileOutputStream(args[4]), StandardCharsets.UTF_8)) {
          writeExtendedTaxonomy(new TaxonomyWithChecklists(taxonomy,
              ReportSetExtensions.getExtendedTaxonomyChecklist(reportSet, op[1])), w);
        }
        return;
      }
      case "install", "replace" -> {
        TaxonomyWithChecklists read;
        try (Reader r = reader(op[1])) {
          read = new ExtendedTaxonomyXmlImporter().readExtendedTaxonomy(r);
        }
        List<String> failed = addTaxonomy(reportSet, read.taxonomy, read.checklists);
        java.nio.file.Files.write(Paths.get(args[4] + ".failed.txt"), failed, StandardCharsets.UTF_8);
      }
      default -> throw new IllegalArgumentException(args[5]);
    }
    try (Writer w = new OutputStreamWriter(new FileOutputStream(args[4]), StandardCharsets.UTF_8)) {
      new XmlReportSetExport().export(w, "UTF-8", reportSet, clements);
    }
  }

  /** ExtendedTaxonomyXmlExporter.writeExtendedTaxonomy (copied: it's package-private here). */
  static void writeExtendedTaxonomy(TaxonomyWithChecklists extendedTaxonomy, Writer out)
      throws IOException {
    com.scythebill.birdlist.model.io.ResponseWriter rw =
        new com.scythebill.birdlist.model.io.XmlResponseWriter(out, "UTF-8");
    rw = new com.scythebill.birdlist.model.io.IndentingResponseWriter(rw);
    rw.startDocument();
    rw.startElement("extended-taxonomy");
    rw.writeAttribute("xmlns", com.scythebill.birdlist.model.xml.XmlTaxonExport.NAMESPACE);
    rw.writeAttribute("version", "1.0");
    new com.scythebill.birdlist.model.xml.XmlTaxonExport()
        .withChecklists(extendedTaxonomy.checklists)
        .writeTaxonomy(extendedTaxonomy.taxonomy, rw);
    rw.endElement("extended-taxonomy");
    rw.endDocument();
    rw.flush();
  }

  /**
   * ExtendedTaxonomyAdder.addTaxonomy and upgradeTaxonomies (copied: they need a window's
   * TaxonomyStore), then PendingTaxonomyUpgrade.commitUpgrade when some sightings fail.
   * Returns the failed sightings ("taxon location date").
   */
  static List<String> addTaxonomy(ReportSet reportSet, Taxonomy taxonomy,
      com.scythebill.birdlist.model.checklist.ExtendedTaxonomyChecklists checklists) {
    com.google.common.util.concurrent.Futures.getUnchecked(
        new com.scythebill.birdlist.model.util.TaxonomyIndexer(
            com.google.common.util.concurrent.Futures.immediateFuture(taxonomy))
        .load(com.google.common.util.concurrent.MoreExecutors.newDirectExecutorService()));
    ((com.scythebill.birdlist.model.taxa.TaxonomyImpl) taxonomy).setLocalNames(
        com.scythebill.birdlist.model.taxa.names.LocalNamesImpl.trivial());
    Taxonomy fromTaxonomy = ReportSetExtensions.getExtendedTaxonomy(reportSet, taxonomy.getId());
    if (fromTaxonomy == null) {
      ReportSetExtensions.addExtendedTaxonomy(reportSet, taxonomy, checklists);
      return List.of();
    }
    Taxonomy toTaxonomy = taxonomy;
    List<Sighting> existingSightings = com.google.common.collect.Lists.newArrayList(reportSet.getSightings(fromTaxonomy));
    if (existingSightings.isEmpty()) {
      ReportSetExtensions.replaceExtendedTaxonomy(reportSet, fromTaxonomy, toTaxonomy, checklists);
      return List.of();
    }
    com.scythebill.birdlist.ui.imports.TaxonResolver taxonResolver =
        new com.scythebill.birdlist.ui.imports.TaxonResolver(toTaxonomy);
    List<Sighting> upgradedSightings = new ArrayList<>();
    List<Sighting> failedUpgrades = new ArrayList<>();
    for (Sighting sighting : existingSightings) {
      SightingTaxon.Resolved resolved = sighting.getTaxon().resolve(fromTaxonomy);
      if (resolved.getType() == SightingTaxon.Type.SINGLE) {
        SightingTaxon toTaxon = resolveTaxon(taxonResolver, resolved.getTaxon(), toTaxonomy);
        if (toTaxon == null) {
          failedUpgrades.add(sighting);
        } else {
          upgradedSightings.add(sighting.asBuilder().setTaxon(toTaxon).setTaxonomy(toTaxonomy).build());
        }
      } else {
        Set<String> taxonIds = new LinkedHashSet<>();
        for (com.scythebill.birdlist.model.taxa.Taxon taxon : resolved.getTaxa()) {
          SightingTaxon toTaxon = resolveTaxon(taxonResolver, taxon, toTaxonomy);
          if (toTaxon != null) {
            taxonIds.addAll(toTaxon.getIds());
          }
        }
        if (taxonIds.isEmpty()) {
          failedUpgrades.add(sighting);
        } else {
          SightingTaxon upgradedTaxon;
          if (taxonIds.size() == 1) {
            upgradedTaxon = SightingTaxons.newSightingTaxon(taxonIds.iterator().next());
          } else if (resolved.getType() == SightingTaxon.Type.HYBRID) {
            upgradedTaxon = SightingTaxons.newHybridTaxon(taxonIds);
          } else {
            upgradedTaxon = SightingTaxons.newSpTaxon(taxonIds);
          }
          upgradedSightings.add(sighting.asBuilder().setTaxon(upgradedTaxon).setTaxonomy(toTaxonomy).build());
        }
      }
    }
    // upgradeTaxonomies when nothing failed, and commitUpgrade when something did: the same.
    reportSet.mutator().removing(existingSightings).mutate();
    ReportSetExtensions.replaceExtendedTaxonomy(reportSet, fromTaxonomy, toTaxonomy, checklists);
    reportSet.mutator().adding(upgradedSightings).mutate();
    List<String> failed = new ArrayList<>();
    for (Sighting sighting : failedUpgrades) {
      failed.add(String.join(",", sighting.getTaxon().getIds()) + " " + sighting.getLocationId()
          + " " + sighting.getStoredDateAsPartial());
    }
    return failed;
  }

  static SightingTaxon resolveTaxon(com.scythebill.birdlist.ui.imports.TaxonResolver taxonResolver,
      com.scythebill.birdlist.model.taxa.Taxon taxon, Taxonomy toTaxonomy) {
    com.scythebill.birdlist.model.taxa.Taxon species =
        com.scythebill.birdlist.model.taxa.TaxonUtils.getParentOfType(
            taxon, com.scythebill.birdlist.model.taxa.Taxon.Type.species);
    String commonName = species.getCommonName();
    String sciName = com.scythebill.birdlist.model.taxa.TaxonUtils.getFullName(species);
    String subspecies = taxon.getType() == com.scythebill.birdlist.model.taxa.Taxon.Type.subspecies
        ? taxon.getName() : null;
    com.scythebill.birdlist.ui.imports.TaxonPossibilities possibilities =
        taxonResolver.map(commonName, sciName, subspecies);
    if (possibilities == null) {
      return null;
    }
    return possibilities.choose(null, toTaxonomy);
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
