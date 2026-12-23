// What Scythebill's TaxonResolver finds for imported names, in each taxonomy, at the name
// distances importers use:
//   NameOracle taxon.xml avilist.xml names.tsv out.tsv
// names.tsv has a name per line: common name, scientific name and subspecies, tab-separated,
// each empty for none. out.tsv has the same lines with a column for each of clements and
// avilist at distances 1 and 2: the primary taxon, the second primary, the alternates (in
// order) and whether the primary is a good match, separated by "|", or "-" for nothing found.
// A taxon is its base IDs, joined by "/" for a sp. and "+" for a hybrid.
// Compiled into Scythebill's imports package (TaxonPossibilities' fields are private, and read
// by reflection); see run.sh.
package com.scythebill.birdlist.ui.imports;

import com.scythebill.birdlist.model.sighting.SightingTaxon;
import com.scythebill.birdlist.model.taxa.MappedTaxonomy;
import com.scythebill.birdlist.model.taxa.Taxonomy;
import com.scythebill.birdlist.model.xml.XmlTaxonImport;
import java.io.*;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.stream.Collectors;

public class NameOracle {
  public static void main(String[] args) throws Exception {
    Locale.setDefault(Locale.US);
    Taxonomy clements;
    try (Reader r = Files.newBufferedReader(Path.of(args[0]), StandardCharsets.UTF_8)) {
      clements = new XmlTaxonImport().importTaxa(r);
    }
    MappedTaxonomy avilist;
    try (Reader r = Files.newBufferedReader(Path.of(args[1]), StandardCharsets.UTF_8)) {
      avilist = new XmlTaxonImport().importMappedTaxa(r, clements);
    }
    List<TaxonResolver> resolvers = new ArrayList<>();
    for (Taxonomy taxonomy : List.of(clements, avilist)) {
      for (int distance : new int[] {1, 2}) {
        TaxonResolver resolver = new TaxonResolver(taxonomy);
        resolver.setMaximumNameDistance(distance);
        resolvers.add(resolver);
      }
    }
    try (PrintWriter out = new PrintWriter(
        Files.newBufferedWriter(Path.of(args[3]), StandardCharsets.UTF_8))) {
      for (String line : Files.readAllLines(Path.of(args[2]), StandardCharsets.UTF_8)) {
        String[] name = line.split("\t", -1);
        StringBuilder row = new StringBuilder(line);
        for (TaxonResolver resolver : resolvers) {
          row.append('\t').append(found(resolver, name));
        }
        out.print(row.append('\n'));
      }
    }
  }

  private static String found(TaxonResolver resolver, String[] name) throws Exception {
    TaxonPossibilities found;
    try {
      found = resolver.map(orNull(name[0]), orNull(name[1]), orNull(name[2]));
    } catch (RuntimeException e) {
      return "error";
    }
    if (found == null) {
      return "-";
    }
    Collection<?> alternates = (Collection<?>) field(found, "alternates");
    return text(field(found, "primary")) + "|" + text(field(found, "anotherPrimary")) + "|"
        + (alternates == null ? "" : alternates.stream()
            .map(NameOracle::text).collect(Collectors.joining(",")))
        + "|" + (found.isPrimaryGoodMatch() ? "good" : "doubtful");
  }

  private static String orNull(String text) {
    return text.isEmpty() ? null : text;
  }

  private static Object field(Object object, String name) throws Exception {
    Field field = TaxonPossibilities.class.getDeclaredField(name);
    field.setAccessible(true);
    return field.get(object);
  }

  private static String text(Object object) {
    if (object == null) {
      return "";
    }
    SightingTaxon taxon = (SightingTaxon) object;
    if (taxon.getType() == SightingTaxon.Type.SINGLE_WITH_SECONDARY_SUBSPECIES) {
      return taxon.getId() + ":" + taxon.getSubIdentifier();
    }
    return String.join(taxon.getType() == SightingTaxon.Type.HYBRID ? "+" : "/",
        new TreeSet<>(taxon.getIds()));
  }
}
