// Scythebill's load of a .bsxm (as RoundTrip.java), then an edit of one visit through
// Scythebill's own SingleLocationEdit (what its Enter Sightings screen does), then save:
//   java -cp <cp> EditVisit.java taxon.xml avilist.xml appResources in.bsxm out.bsxm \
//       DISPLAY LOCATION DATE TIME OP...
// DISPLAY is "clements", "avilist" or a list taxonomy's id (the taxonomy the edit is made in), TIME "HH:mm" or "-".
// TIME "trip:END" enters a trip instead (Scythebill's Trip choice): DATE is its start, END its
// end, "name:TEXT" and "notes:TEXT" give its name and notes (none if left out), and
// "time:HH:mm" (or "time:-") its start time. When a
// trip with that location and dates is recorded, it is edited: its sightings, name, notes,
// links, photos and times load first, as Scythebill's screen loads them (setTripAndUsers,
// SingleLocationDetailsPanel.refreshTrip).
// Ops, with taxon IDs of DISPLAY: "remove:ID", "add:ID:COUNT", "count:ID:COUNT",
// "heard:ID", "comments:TEXT" (the visit's comments), "who:ID,ID" (the Who field's
// observers; "who:" for none), "shown" (the species list shown again after Who changed:
// SingleLocationSpeciesListPanel.shown, below) and "users:ID:ID,ID" (one bird's observers,
// set in its details: SightingInfoPanel's chips, in User.comparator order; "users:ID:" for
// none). A new entry's species list is shown before any bird is added ("add:" ops). On a list with observers, Who starts as SingleLocationEditPanel
// starts it: the observers last chosen (ChosenUsers in the list's preferences), or, when a
// recorded visit or trip loads, its observers (Users.usersForVisitInfoKey, usersForTrip, as
// opened from its screen), always in the chips' order (User.comparator). Before saving, the
// species list's shown() takes observers removed from Who off the loaded sightings and adds
// those added; after, ChosenUsers is saved as Who (as ReportPreferencesManager writes it).
// Needs Gson on the classpath (run.sh's UI classpath). Then, as the species list panel does,
// the taxa are synced in taxonomic order and the edit is applied.
// Steps (ReportSetLoader.call, then FrameRegistry): parse (with taxonomy-ID upgrades),
// one-time upgraders, versioned upgraders, predefined-location population, export.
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

public class EditVisit {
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

    // avilist, clements, or the id of one of the list's own taxonomies (mammals, say)
    Taxonomy display = args[5].equals("avilist") ? avilist
        : args[5].equals("clements") ? clements
        : com.scythebill.birdlist.model.sighting.ReportSetExtensions.getExtendedTaxonomy(
            reportSet, args[5]);
    var userSet = reportSet.getUserSet();
    var gson = new com.google.gson.GsonBuilder().setPrettyPrinting().create();
    var edit = new com.scythebill.birdlist.model.sighting.edits.SingleLocationEdit(
        com.scythebill.birdlist.model.date.PartialDateIO.fromString(args[7]),
        chosen(reportSet, gson).getUsers(userSet));
    edit.setUsers(chips(edit.getUsers()));
    edit.setLocation(reportSet.getLocations().getLocation(args[6]));
    if (args[8].startsWith("trip:")) {
      edit.setTrip(true);
      edit.setEndDate(com.scythebill.birdlist.model.date.PartialDateIO.fromString(args[8].substring(5)));
    } else {
      edit.setTime(args[8].equals("-") ? null : com.scythebill.birdlist.model.io.TimeIO.fromString(args[8]));
    }
    edit.snapshotExistingSightings(reportSet, display);
    var matching = edit.isTrip() ? edit.findMatchingTrip(reportSet) : null;
    if (matching != null) {
      edit.setTripName(matching.name());
      edit.setTripNotes(matching.notes());
      edit.setTripLinks(matching.links());
      edit.setTripPhotos(matching.photos());
      edit.setTime(matching.startTime());
      edit.setEndTime(matching.endTime());
    }
    if (userSet != null && !edit.getSightingInfos().isEmpty()) {
      // Loaded as opened from its screen: Who is its observers, already on the species list
      var users = matching != null
          ? com.scythebill.birdlist.model.user.Users.usersForTrip(reportSet, matching)
          : com.scythebill.birdlist.model.user.Users.usersForVisitInfoKey(reportSet,
              new com.scythebill.birdlist.model.sighting.VisitInfoKey(
                  edit.getLocation().getId(), edit.getDate(), edit.getTime()));
      edit.setUsers(chips(users));
      edit.setUsersOnSpeciesList(users);
    }
    List<com.scythebill.birdlist.model.sighting.SightingTaxon.Resolved> taxa = new ArrayList<>(edit.getCompatibleTaxa(display));
    boolean listShown = edit.getUsersOnSpeciesList() != null;
    for (int i = 9; i < args.length; i++) {
      String[] op = args[i].split(":", 3);
      if (op[0].equals("shown")) {
        shown(edit);
        listShown = true;
        continue;
      }
      if (op[0].equals("name")) {
        edit.setTripName(op[1]);
        continue;
      }
      if (op[0].equals("notes")) {
        edit.setTripNotes(op[1]);
        continue;
      }
      if (op[0].equals("who")) {
        var users = new ArrayList<com.scythebill.birdlist.model.user.User>();
        for (String id : op[1].split(",")) {
          if (!id.isEmpty()) users.add(userSet.userById(id));
        }
        edit.setUsers(chips(users));
        continue;
      }
      if (op[0].equals("time")) {  // the trip's start time: "time:07:30", or "time:-" for none
        String time = args[i].substring(5);
        edit.setTime(time.equals("-") ? null : com.scythebill.birdlist.model.io.TimeIO.fromString(time));
        continue;
      }
      if (op[0].equals("comments")) {
        var info = edit.getVisitInfo();
        var builder = info == null
            ? com.scythebill.birdlist.model.sighting.VisitInfo.builder()
                .withObservationType(com.scythebill.birdlist.model.sighting.VisitInfo.ObservationType.HISTORICAL)
            : info.asBuilder();
        edit.setVisitInfo(builder.withComments(op[1]).build());
        continue;
      }
      var resolved = com.scythebill.birdlist.model.sighting.SightingTaxons.newSightingTaxon(op[1]).resolve(display);
      if (!listShown && userSet != null) {  // the species list is shown before a bird goes on it
        shown(edit);
        listShown = true;
      }
      switch (op[0]) {
        case "remove" -> taxa.removeIf(t -> t.equals(resolved));
        case "add" -> {
          taxa.add(resolved);
          edit.getSightingInfo(resolved).setNumber(
              com.scythebill.birdlist.model.sighting.ApproximateNumber.tryParse(op[2]));
        }
        case "count" -> edit.getSightingInfo(resolved).setNumber(
            com.scythebill.birdlist.model.sighting.ApproximateNumber.tryParse(op[2]));
        case "heard" -> edit.getSightingInfo(resolved).setHeardOnly(true);
        case "users" -> {
          var users = new ArrayList<com.scythebill.birdlist.model.user.User>();
          for (String id : op[2].split(",")) {
            if (!id.isEmpty()) users.add(userSet.userById(id));
          }
          edit.getSightingInfo(resolved).setUsers(chips(users));
        }
        case "ssp" -> {
          // SingleLocationSpeciesListPanel.updateSubspeciesOfCurrentItem.
          // The box lists the display taxonomy's own taxa.
          var newer = com.scythebill.birdlist.model.sighting.SightingTaxons.newResolved(display.getTaxon(op[2]));
          edit.swapTaxa(resolved, newer);
          taxa.replaceAll(t -> t.equals(resolved) ? newer : t);
          var oldStatus = resolved.getTaxon().getStatus();
          var newStatus = newer.getTaxon().getStatus();
          var info = edit.getSightingInfo(newer);
          if (newStatus == com.scythebill.birdlist.model.taxa.Species.Status.IN) {
            info.setSightingStatus(com.scythebill.birdlist.model.sighting.SightingInfo.SightingStatus.INTRODUCED);
          } else if (newStatus == com.scythebill.birdlist.model.taxa.Species.Status.DO) {
            info.setSightingStatus(com.scythebill.birdlist.model.sighting.SightingInfo.SightingStatus.DOMESTIC);
          } else if ((oldStatus == com.scythebill.birdlist.model.taxa.Species.Status.IN
                  || oldStatus == com.scythebill.birdlist.model.taxa.Species.Status.DO)
              && (info.getSightingStatus() == com.scythebill.birdlist.model.sighting.SightingInfo.SightingStatus.INTRODUCED
                  || info.getSightingStatus() == com.scythebill.birdlist.model.sighting.SightingInfo.SightingStatus.DOMESTIC)) {
            info.setSightingStatus(com.scythebill.birdlist.model.sighting.SightingInfo.SightingStatus.NONE);
          }
        }
        default -> throw new IllegalArgumentException(args[i]);
      }
    }
    shown(edit);
    taxa.sort(new com.scythebill.birdlist.model.util.ResolvedComparator());
    edit.syncTaxa(display, com.google.common.collect.ImmutableList.copyOf(taxa));
    edit.apply(reportSet, display);
    if (userSet != null) {
      // SingleLocationEditPanel: chosenUsers.setUsers(edit.getUsers()), saved
      var chosenUsers = chosen(reportSet, gson);
      chosenUsers.setUsers(edit.getUsers());
      String text = reportSet.getPreferencesJson();
      var json = text == null || text.isEmpty()
          ? new com.google.gson.JsonObject()
          : com.google.gson.JsonParser.parseString(text).getAsJsonObject();
      json.add(com.scythebill.birdlist.model.sighting.edits.ChosenUsers.class.getCanonicalName(),
          gson.toJsonTree(chosenUsers));
      reportSet.setPreferencesJson(gson.toJson(json), true);
    }
    try (Writer w = new OutputStreamWriter(new FileOutputStream(args[4]), StandardCharsets.UTF_8)) {
      new XmlReportSetExport().export(w, "UTF-8", reportSet, clements);
    }
    System.out.println("round trip done: " + reportSet.getSightings().size() + " sightings");
  }

  /** The Who field's chips: a TreeSet by User.comparator. */
  static com.google.common.collect.ImmutableSet<com.scythebill.birdlist.model.user.User> chips(
      Collection<com.scythebill.birdlist.model.user.User> users) {
    var sorted = new TreeSet<com.scythebill.birdlist.model.user.User>(
        com.scythebill.birdlist.model.user.User.comparator());
    sorted.addAll(users);
    return com.google.common.collect.ImmutableSet.copyOf(sorted);
  }

  /** ChosenUsers as ReportPreferencesManager reads it from the list's preferences. */
  static com.scythebill.birdlist.model.sighting.edits.ChosenUsers chosen(
      ReportSet reportSet, com.google.gson.Gson gson) {
    String text = reportSet.getPreferencesJson();
    String key = com.scythebill.birdlist.model.sighting.edits.ChosenUsers.class.getCanonicalName();
    if (text != null && !text.isEmpty()) {
      var json = com.google.gson.JsonParser.parseString(text).getAsJsonObject();
      if (json.has(key)) {
        return gson.fromJson(json.getAsJsonObject(key),
            com.scythebill.birdlist.model.sighting.edits.ChosenUsers.class);
      }
    }
    return new com.scythebill.birdlist.model.sighting.edits.ChosenUsers();
  }

  /** SingleLocationSpeciesListPanel.shown: Who's changes since the species list last saw it. */
  static void shown(com.scythebill.birdlist.model.sighting.edits.SingleLocationEdit edit) {
    var usersOnSpeciesList = edit.getUsersOnSpeciesList();
    var users = edit.getUsers();
    if (usersOnSpeciesList != null && users != null && !users.equals(usersOnSpeciesList)) {
      var usersToRemove = com.google.common.collect.Sets.difference(usersOnSpeciesList, users);
      var usersToAdd = com.google.common.collect.Sets.difference(users, usersOnSpeciesList);
      for (var sightingInfo : edit.getSightingInfos()) {
        var sightingUsers = com.google.common.collect.ImmutableSet.<com.scythebill.birdlist.model.user.User>builder();
        sightingUsers.addAll(com.google.common.collect.Sets.difference(sightingInfo.getUsers(), usersToRemove));
        sightingUsers.addAll(usersToAdd);
        sightingInfo.setUsers(sightingUsers.build());
      }
    }
    edit.setUsersOnSpeciesList(edit.getUsers());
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
