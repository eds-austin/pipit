// Scythebill's load of a .bsxm (as RoundTrip.java), then observer changes made as its
// Preferences > Observers tab makes them, then save:
//   java -cp <ui cp> ObserverOps.java taxon.xml avilist.xml appResources in.bsxm out.bsxm OP...
// "on:NAME|ABBR:all" or "on:NAME|ABBR:none" turns observers on with a first observer
// (PreferencesPanel.enableMultipleUsers, copied below: "all" answers Yes to adding it to every
// sighting); "add:NAME|ABBR" is UserSetPanel.addUser and "edit:ID:NAME|ABBR"
// UserSetPanel.editUser (UserSet.addUser on UserDialog's builder: the name collapsed, the
// abbreviation as typed, either empty for none). "delete:ID:drop" and "delete:ID:leave" are
// UserSetPanel.deleteUser answering "Drop sightings" or "Leave empty" (copied below), and
// "off" is PreferencesPanel.disableMultipleUsers answering OK: ReportSet.clearUserSet, no
// chosen observers and no default observer (PerReportSet's userId removed). "suggest:NAME" and "suggest:NAME|ID" print
// the abbreviation UserDialog suggests for NAME (UserSetAbbreviations), for a new observer or
// while editing observer ID. The preferences are written as ReportPreferencesManager.save
// writes them (pretty Gson, existing members kept in place, new ones added at the end):
// UserPreferences.PerReportSet's userId (DefaultUserStore.setUser), then ChosenUsers.
import com.google.common.collect.ImmutableSet;
import com.scythebill.birdlist.model.sighting.Sighting;
import com.scythebill.birdlist.model.sighting.edits.ChosenUsers;
import com.scythebill.birdlist.model.user.User;
import com.scythebill.birdlist.model.user.UserBuilderValidationKt;
import com.scythebill.birdlist.model.user.UserSet;
import com.scythebill.birdlist.model.user.UserSetAbbreviations;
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

public class ObserverOps {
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


    var gson = new com.google.gson.GsonBuilder().setPrettyPrinting().create();
    for (int i = 5; i < args.length; i++) {
      String[] op = args[i].split(":", 3);
      switch (op[0]) {
        case "on" -> {
          if (reportSet.getUserSet() != null) throw new IllegalStateException("already on");
          UserSet userSet = new UserSet();
          reportSet.setUserSet(userSet);
          User added = userSet.addUser(builder(userSet, userSet.newUserBuilder(), op[1]));
          prefs(reportSet, gson, "com.scythebill.birdlist.ui.events.UserPreferences.PerReportSet",
              userIdJson(added.id()));
          if (!reportSet.getSightings().isEmpty()) {
            if (op[2].equals("all")) {
              ImmutableSet<User> users = ImmutableSet.of(added);
              for (Sighting sighting : reportSet.getSightings()) {
                sighting.getSightingInfo().setUsers(users);
              }
              chosen(reportSet, gson, users);
            }
          } else {
            chosen(reportSet, gson, ImmutableSet.of(added));
          }
        }
        case "add" -> {
          UserSet userSet = reportSet.getUserSet();
          userSet.addUser(builder(userSet, userSet.newUserBuilder(), op[1]));
        }
        case "edit" -> {
          UserSet userSet = reportSet.getUserSet();
          userSet.addUser(builder(userSet, userSet.userById(op[1]).asBuilder(), op[2]));
        }
        case "delete" -> {
          UserSet userSet = reportSet.getUserSet();
          User user = userSet.userById(op[1]);
          boolean drop = op[2].equals("drop");
          ImmutableSet<User> onlyThatUser = ImmutableSet.of(user);
          userSet.removeUser(user);
          List<Sighting> sightingsToRemove = new ArrayList<>();
          for (Sighting sighting : reportSet.getSightings()) {
            if (sighting.hasSightingInfo()) {
              Set<User> users = sighting.getSightingInfo().getUsers();
              if (drop && users.equals(onlyThatUser)) {
                sightingsToRemove.add(sighting);
              } else if (users.contains(user)) {
                sighting.getSightingInfo().setUsers(users.stream()
                    .filter(existing -> !existing.equals(user))
                    .collect(ImmutableSet.toImmutableSet()));
              }
            }
          }
          if (!sightingsToRemove.isEmpty()) {
            reportSet.mutator().removing(sightingsToRemove).mutate();
          }
        }
        case "off" -> {
          var chosenUsers = new ChosenUsers();
          chosenUsers.setUsers(ImmutableSet.of());
          reportSet.clearUserSet();
          String key = "com.scythebill.birdlist.ui.events.UserPreferences.PerReportSet";
          String text = reportSet.getPreferencesJson();
          var json = text == null || text.isEmpty()
              ? new com.google.gson.JsonObject()
              : com.google.gson.JsonParser.parseString(text).getAsJsonObject();
          var perReportSet = json.has(key)
              ? json.getAsJsonObject(key) : new com.google.gson.JsonObject();
          perReportSet.remove("userId");
          prefs(reportSet, gson, key, perReportSet);
          prefs(reportSet, gson, ChosenUsers.class.getCanonicalName(), gson.toJsonTree(chosenUsers));
        }
        case "suggest" -> {
          String[] parts = op[1].split("\\|", -1);
          UserSet userSet = reportSet.getUserSet() == null ? new UserSet() : reportSet.getUserSet();
          Optional<User> current = parts.length > 1
              ? Optional.of(userSet.userById(parts[1])) : Optional.empty();
          System.out.println(op[1] + "\t"
              + UserSetAbbreviations.computeDefaultAbbreviation(userSet, parts[0], current).orElse(""));
        }
        default -> throw new IllegalArgumentException(args[i]);
      }
    }

    try (Writer w = new OutputStreamWriter(new FileOutputStream(args[4]), StandardCharsets.UTF_8)) {
      new XmlReportSetExport().export(w, "UTF-8", reportSet, clements);
    }
  }

  /** UserDialog.recomputeValue: the name and abbreviation as typed ("NAME|ABBR"). */
  static User.Builder builder(UserSet userSet, User.Builder builder, String spec) {
    String[] parts = spec.split("\\|", -1);
    builder.setName(parts[0]);
    builder.setAbbreviation(parts[1]);
    if (!UserBuilderValidationKt.isValid(builder, userSet)) {  // UserDialog's OK is disabled
      throw new IllegalArgumentException(spec);
    }
    return builder;
  }

  static com.google.gson.JsonObject userIdJson(String id) {
    var object = new com.google.gson.JsonObject();
    object.addProperty("userId", id);
    return object;
  }

  /** ChosenUsers.setUsers, then saved. */
  static void chosen(ReportSet reportSet, com.google.gson.Gson gson, ImmutableSet<User> users) {
    var chosenUsers = new ChosenUsers();
    chosenUsers.setUsers(users);
    prefs(reportSet, gson, ChosenUsers.class.getCanonicalName(), gson.toJsonTree(chosenUsers));
  }

  /** ReportPreferencesManager.save for one @SerializeAsJson preference. */
  static void prefs(ReportSet reportSet, com.google.gson.Gson gson, String key,
      com.google.gson.JsonElement value) {
    String text = reportSet.getPreferencesJson();
    var json = text == null || text.isEmpty()
        ? new com.google.gson.JsonObject()
        : com.google.gson.JsonParser.parseString(text).getAsJsonObject();
    json.add(key, value);
    reportSet.setPreferencesJson(gson.toJson(json), true);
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
