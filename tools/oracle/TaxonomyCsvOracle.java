package com.scythebill.birdlist.ui.taxonomy;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;

// A list's own taxonomy as CSV, as Scythebill's Manage taxonomies reads and writes it:
//   java -cp <ui cp> com.scythebill.birdlist.ui.taxonomy.TaxonomyCsvOracle MODE IN OUT
// "export": IN is a .btxm (ExtendedTaxonomyXmlImporter), written to OUT as CSV
// (ExtendedTaxonomyCsvExporter, as "Export this taxonomy as CSV" does).
// "import": IN is a CSV (ExtendedTaxonomyCsvImporter, as "Add or upgrade a taxonomy" reads a
// .csv), written to OUT as a .btxm (ExtendedTaxonomyXmlExporter), so the taxonomy read, its
// IDs and checklists included, can be compared byte for byte. When Scythebill can't read it,
// OUT.error holds the exception instead.
// "resave": IN is a .btxm, written to OUT as a .btxm (ExtendedTaxonomyXmlExporter).

public class TaxonomyCsvOracle {
  public static void main(String[] args) throws Exception {
    String mode = args[0];
    try (Reader in = new InputStreamReader(new FileInputStream(args[1]), StandardCharsets.UTF_8)) {
      if (mode.equals("export")) {
        TaxonomyWithChecklists read = new ExtendedTaxonomyXmlImporter().readExtendedTaxonomy(in);
        try (Writer out = writer(args[2])) {
          new ExtendedTaxonomyCsvExporter().writeExtendedTaxonomy(read.taxonomy, read.checklists,
              out);
        }
      } else if (mode.equals("resave")) {
        TaxonomyWithChecklists read = new ExtendedTaxonomyXmlImporter().readExtendedTaxonomy(in);
        try (Writer out = writer(args[2])) {
          new ExtendedTaxonomyXmlExporter().writeExtendedTaxonomy(read, out);
        }
      } else if (mode.equals("import")) {
        TaxonomyWithChecklists read;
        try {
          read = new ExtendedTaxonomyCsvImporter().readExtendedTaxonomy(in);
        } catch (Exception e) {
          Files.writeString(Paths.get(args[2] + ".error"), e.toString() + "\n");
          return;
        }
        try (Writer out = writer(args[2])) {
          new ExtendedTaxonomyXmlExporter().writeExtendedTaxonomy(read, out);
        }
      } else {
        throw new IllegalArgumentException(mode);
      }
    }
  }

  private static Writer writer(String path) throws IOException {
    return new OutputStreamWriter(new BufferedOutputStream(new FileOutputStream(path)),
        StandardCharsets.UTF_8);
  }
}
