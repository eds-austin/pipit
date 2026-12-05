import com.google.common.collect.ImmutableList;
import com.google.common.collect.ImmutableSet;
import com.google.common.collect.Sets;
import com.google.common.collect.TreeMultimap;
import com.google.inject.AbstractModule;
import com.google.inject.Guice;
import com.google.inject.Injector;
import com.google.inject.Provides;
import com.google.inject.Singleton;
import com.scythebill.birdlist.model.checklist.ChecklistResolution;
import com.scythebill.birdlist.model.checklist.Checklists;
import com.scythebill.birdlist.model.sighting.PredefinedLocationPopulator;
import com.scythebill.birdlist.model.sighting.PredefinedLocations;
import com.scythebill.birdlist.model.sighting.ReportSet;
import com.scythebill.birdlist.model.sighting.ReportSetExtensions;
import com.scythebill.birdlist.model.sighting.Sighting;
import com.scythebill.birdlist.model.sighting.SightingTaxon;
import com.scythebill.birdlist.model.sighting.SightingTaxon.Resolved;
import com.scythebill.birdlist.model.sighting.SightingTaxons;
import com.scythebill.birdlist.model.sighting.upgrades.OneTimeUpgradeProcessor;
import com.scythebill.birdlist.model.sighting.upgrades.UpgraderModule;
import com.scythebill.birdlist.model.sighting.upgrades.UpgraderProcessing;
import com.scythebill.birdlist.model.taxa.CompletedUpgrade;
import com.scythebill.birdlist.model.taxa.MappedTaxonomy;
import com.scythebill.birdlist.model.taxa.Taxon;
import com.scythebill.birdlist.model.taxa.Taxonomy;
import com.scythebill.birdlist.model.taxa.TaxonomyMappings;
import com.scythebill.birdlist.model.util.ResolvedComparator;
import com.scythebill.birdlist.model.xml.XmlReportSetExport;
import com.scythebill.birdlist.model.xml.XmlReportSetImport;
import com.scythebill.birdlist.model.xml.XmlTaxonImport;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.*;
import java.util.regex.*;
import java.nio.file.Path;
import com.google.common.base.Charsets;
import com.scythebill.birdlist.model.taxa.TaxonomyMappingLoader;

/**
 * What Scythebill does after opening a list in an older taxonomy (FrameRegistry with
 * TaxonomyUpgradeNotice): load, upgrade and populate as RoundTrip.java does, then
 *
 * <ol>
 *   <li>the notice's two lists (getTaxonNames: the taxa to check, with scientific names, and
 *       the sightings that became a sp., in taxonomic order, each only if still a sp.);
 *   <li>attemptChecklistResolution, accepted (removing, then adding, the changed sightings);
 *   <li>resolving some of what's left by hand, as SightingBrowsePanel.save does one sighting
 *       at a time: every third sighting whose taxon is still to resolve, up to 40, becomes
 *       the (k mod n)-th of its sorted IDs;
 *   <li>Resolve splits with AviList preferred: the groups and choices it shows, then some
 *       resolved by hand in AviList (see step 4 below).
 * </ol>
 *
 * Args: taxon.xml avilist.xml app-resources in.bsxm out-prefix. Writes out-prefix.notice.txt,
 * out-prefix.resolved.bsxm (after step 2, absent when nothing resolved) and
 * out-prefix.manual.bsxm (after step 3), out-prefix.avilist.txt and out-prefix.avilist.bsxm
 * (step 4).
 */
public class ResolveOracle {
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
    TaxonomyMappings mappings =
        new TaxonomyMappings(loaders(Paths.get(args[2])), checklists);
    ReportSet reportSet;
    try (Reader r = reader(args[3])) {
      reportSet = new XmlReportSetImport().importReportSet(
          r, clements, com.google.common.base.Optional.of(avilist), mappings);
    }
    CompletedUpgrade upgrade = ReportSetExtensions.getCompletedUpgrade(reportSet);
    injector.getInstance(OneTimeUpgradeProcessor.class).upgradeReportSet(reportSet);
    injector.getInstance(UpgraderProcessing.class).upgradeReportSet(reportSet);
    PredefinedLocationPopulator.populate(
        reportSet.getLocations(), injector.getInstance(PredefinedLocations.class));

    String prefix = args[4];
    List<String> lines = new ArrayList<>();
    // 1. The notice (the current taxonomy is forced to eBird/Clements).
    for (Resolved resolved : stillSp(clements, upgrade.warnings(), null)) {
      lines.add("warn " + ids(resolved.getSightingTaxon()) + "\t" + resolved.getCommonName()
          + " (" + resolved.getFullName() + ")");
    }
    Set<SightingTaxon> spsToResolve = Sets.newHashSet();
    for (Resolved resolved : stillSp(clements, upgrade.sps(clements), spsToResolve)) {
      lines.add("sp " + ids(resolved.getSightingTaxon()) + "\t" + resolved.getCommonName());
    }

    // 2. Checklist resolution, accepted.
    ChecklistResolution resolution = new ChecklistResolution(checklists, ImmutableSet.of());
    ImmutableSet<SightingTaxon> remaining =
        resolution.attemptChecklistResolution(reportSet, spsToResolve, clements);
    Set<SightingTaxon> toResolve = spsToResolve;
    if (remaining != null) {
      int added = resolution.sightingsToAdd().size();
      lines.add("counts " + (resolution.notSimplifiedCount() + added) + " "
          + (added - resolution.simplifiedButNotFullyResolved()) + " "
          + resolution.simplifiedButNotFullyResolved() + " " + resolution.notSimplifiedCount());
      // ChecklistResolutionResults: from -> to, in taxonomic order, skipping the unchanged.
      ResolvedComparator comparator = new ResolvedComparator();
      TreeMultimap<Resolved, Resolved> resolutions = TreeMultimap.create(comparator, comparator);
      resolution.taxaMappings().forEach(
          (k, v) -> resolutions.put(k.resolve(clements), v.resolve(clements)));
      for (Resolved from : resolutions.keySet()) {
        Set<Resolved> to = resolutions.get(from);
        if (to.size() == 1 && to.contains(from)) {
          continue;
        }
        StringBuilder line = new StringBuilder("become " + ids(from.getSightingTaxon()) + " ->");
        for (Resolved each : to) {
          line.append(' ').append(ids(each.getSightingTaxon()));
        }
        lines.add(line.toString());
      }
      reportSet.mutator()
          .removing(resolution.sightingsToRemove())
          .adding(resolution.sightingsToAdd())
          .mutate();
      toResolve = remaining;
      export(reportSet, clements, prefix + ".resolved.bsxm");
    } else {
      lines.add("counts none");
    }
    List<String> left = new ArrayList<>();
    for (SightingTaxon taxon : toResolve) {
      left.add("remaining " + ids(taxon));
    }
    Collections.sort(left);
    lines.addAll(left);

    // 3. By hand.
    int eligible = 0;
    int changed = 0;
    for (Sighting sighting : ImmutableList.copyOf(reportSet.getSightings())) {
      if (changed >= 40 || !toResolve.contains(sighting.getTaxon())) {
        continue;
      }
      if (eligible++ % 3 != 0) {
        continue;
      }
      List<String> choices = new ArrayList<>(sighting.getTaxon().getIds());
      Collections.sort(choices);
      String chosen = choices.get(changed % choices.size());
      Sighting replaced = sighting.asBuilder()
          .setTaxon(SightingTaxons.newSightingTaxon(chosen)).build();
      reportSet.mutator()
          .removing(ImmutableList.of(sighting))
          .adding(ImmutableList.of(replaced))
          .mutate();
      changed++;
    }
    lines.add("manual " + changed);
    export(reportSet, clements, prefix + ".manual.bsxm");

    // 4. Resolve splits with AviList preferred (ResolveTaxaPanel in the preferred bird
    //    taxonomy): only the sightings whose sp. is still a sp. in AviList
    //    (getQueryDefinition's MappedTaxonomy predicate), grouped as the browser shows them in
    //    AviList, with SpResolverComboBox's choices; then some resolved by hand as
    //    SightingBrowsePanel.save does: every third such sighting, up to 40, becomes the
    //    (k mod n)-th of its AviList IDs, sorted, stored as getSightingTaxonInBaseTaxonomy.
    List<String> av = new ArrayList<>();
    TreeMap<Resolved, Integer> groups = new TreeMap<>(new ResolvedComparator());
    int hidden = 0;
    for (Sighting sighting : reportSet.getSightings()) {
      if (!toResolve.contains(sighting.getTaxon())) {
        continue;
      }
      Resolved resolved = sighting.getTaxon().resolve(avilist);
      if (resolved.getSightingTaxon().getType() != SightingTaxon.Type.SP) {
        hidden++;
        continue;
      }
      groups.merge(resolved, 1, Integer::sum);
    }
    for (Map.Entry<Resolved, Integer> group : groups.entrySet()) {
      Resolved resolved = group.getKey();
      av.add("group " + ids(resolved.getSightingTaxon()) + "\t" + resolved.getCommonName()
          + " (" + resolved.getFullName() + ")\t" + group.getValue());
      for (Taxon taxon : resolved.getTaxa()) {
        Resolved choice = SightingTaxons.newResolved(taxon);
        av.add("choice " + taxon.getId() + "\t" + choice.getCommonName() + " ("
            + choice.getFullName() + ")");
      }
    }
    av.add("hidden " + hidden);
    int eligibleAv = 0;
    int changedAv = 0;
    for (Sighting sighting : ImmutableList.copyOf(reportSet.getSightings())) {
      if (changedAv >= 40 || !toResolve.contains(sighting.getTaxon())) {
        continue;
      }
      Resolved resolved = sighting.getTaxon().resolve(avilist);
      if (resolved.getSightingTaxon().getType() != SightingTaxon.Type.SP) {
        continue;
      }
      if (eligibleAv++ % 3 != 0) {
        continue;
      }
      List<Taxon> choices = new ArrayList<>(resolved.getTaxa());
      choices.sort(Comparator.comparing(Taxon::getId));
      Taxon chosen = choices.get(changedAv % choices.size());
      SightingTaxon base = SightingTaxons.newResolved(chosen).getSightingTaxonInBaseTaxonomy();
      av.add("set " + ids(sighting.getTaxon()) + " -> " + chosen.getId() + " = " + ids(base));
      Sighting replaced = sighting.asBuilder().setTaxon(base).build();
      reportSet.mutator()
          .removing(ImmutableList.of(sighting))
          .adding(ImmutableList.of(replaced))
          .mutate();
      changedAv++;
    }
    av.add("manual " + changedAv);
    export(reportSet, clements, prefix + ".avilist.bsxm");
    Files.write(Paths.get(prefix + ".avilist.txt"), av, StandardCharsets.UTF_8);
    Files.write(Paths.get(prefix + ".notice.txt"), lines, StandardCharsets.UTF_8);
    System.out.println("resolve done: " + lines.size() + " lines");
  }

  /** TaxonomyUpgradeNotice.getTaxonNames: what's still a sp. there, in taxonomic order. */
  static List<Resolved> stillSp(
      Taxonomy taxonomy, Collection<SightingTaxon> taxa, Set<SightingTaxon> collect) {
    TreeSet<Resolved> sorted = Sets.newTreeSet(new ResolvedComparator());
    for (SightingTaxon taxon : taxa) {
      Resolved resolved = taxon.resolve(taxonomy);
      if (resolved.getSightingTaxon().getType() == SightingTaxon.Type.SP) {
        if (collect != null) {
          collect.add(taxon);
        }
        sorted.add(resolved);
      }
    }
    return new ArrayList<>(sorted);
  }

  static String ids(SightingTaxon taxon) {
    return String.join(",", taxon.getIds());
  }

  static void export(ReportSet reportSet, Taxonomy clements, String path) throws IOException {
    try (Writer w = new OutputStreamWriter(new FileOutputStream(path), StandardCharsets.UTF_8)) {
      new XmlReportSetExport().export(w, "UTF-8", reportSet, clements);
    }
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
      result.add(new TaxonomyMappingLoader(m.group(1), com.google.common.io.Files.asCharSource(main, Charsets.UTF_8),
          ssp == null ? null : com.google.common.io.Files.asCharSource(ssp, Charsets.UTF_8)));
    }
    return result;
  }
}
