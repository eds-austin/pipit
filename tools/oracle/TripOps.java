// Scythebill's load of a .bsxm (as RoundTrip.java), then trip changes made as its Trips
// screen makes them, then save:
//   java -cp <cp> TripOps.java taxon.xml avilist.xml appResources in.bsxm out.bsxm OP...
// "delete:ID" is ReportSet.deleteTrips (as TripsBrowsePanel.deleteTrips); "edit:ID:F=V|..."
// with fields name, start, end, loc, notes is TripInfoBrowsePanel.save (copied below,
// including moving the trip's sightings at its old place to the new one). "create:NAME:F=V|..."
// with fields start, end, loc, notes is a new trip from Trips.newTripBuilder, as Scythebill's
// Create trip and Automatically create trips make one (and as Pipit's New trip does).
// Trips from recorded visits (VISIT is "LOC/DATE/TIME", TIME "-" for none), as
// LocationBrowsePanel.createTrip and AutomaticTripsDialog (copied below) make them:
// "convert:VISIT" is Convert to a trip (one visit: its sightings become the trip's, without a
// date or time), "group:VISIT,VISIT,..." is Create trip (several: a trip over them, no
// sighting changed), "auto:ID,ID" Automatically create trips with those places (and every
// place inside them) excluded ("auto:" for none). Two differences from Scythebill, as Pipit
// makes them (docs/BROWSING.md): no trip gets an end time (Scythebill's reader would load it
// as the start time), and Automatically create trips also creates the last trip it finds
// (Scythebill's buildTrips forgets it). Names use Locale.US, as Pipit's do.
// "merge:ID,ID,..." is Merge trips (TripUtils.mergeTrips, the trips in that order), then the
// merged trips deleted with it as their replacement (ReportSet.deleteTrips), as Pipit does
// (Scythebill only adds the merged trip).
// Inferred trips have the IDs inference gives them ("~inferred-2019-10-30"), worked out afresh
// for each operation, as InferredTrips does. "edit" on one saves it first (InferredTrips
// .saveIfInferred, named by TripUtils.nameWithDate), then changes the fields given. "merge"
// takes them too; only its saved trips are deleted. "hide:ID,ID" is Not a trip and
// "show:DATE,DATE" Show as a trip again (TripsBrowsePanel.hideTrips and unhideSelectedDays).
// These need the ui module on the classpath.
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

public class TripOps {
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

    Locale.setDefault(Locale.US);
    for (int i = 5; i < args.length; i++) {
      String[] op = args[i].split(":", 3);
      if (op[0].equals("convert") || op[0].equals("group")) {
        List<com.scythebill.birdlist.model.sighting.VisitInfoKey> keys = new ArrayList<>();
        for (String visit : args[i].substring(op[0].length() + 1).split(",")) {
          String[] parts = visit.split("/", 3);
          keys.add(new com.scythebill.birdlist.model.sighting.VisitInfoKey(parts[0],
              com.scythebill.birdlist.model.date.PartialDateIO.fromString(parts[1]),
              parts[2].equals("-") ? null : com.scythebill.birdlist.model.io.TimeIO.fromString(parts[2])));
        }
        if (op[0].equals("convert") != (keys.size() == 1)) throw new IllegalArgumentException(args[i]);
        createTrip(reportSet, new LinkedHashSet<>(keys));
        continue;
      }
      if (op[0].equals("auto")) {
        Set<String> excluded = new HashSet<>();
        for (String id : op[1].split(",")) if (!id.isEmpty()) excluded.add(id);
        buildTrips(reportSet, excluded);
        continue;
      }
      if (op[0].equals("hide") || op[0].equals("show")) {
        var manager = new com.scythebill.birdlist.ui.prefs.ReportPreferencesManager(reportSet, GSON);
        var preferences = manager.getPreference(
            com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences.class);
        for (String id : op[1].split(",")) {
          if (op[0].equals("show")) {
            preferences.setHidden(java.time.LocalDate.parse(id), false);
          } else {
            for (var day : ((com.scythebill.birdlist.model.sighting.inference.InferredTrip)
                trip(reportSet, id)).days()) {
              preferences.setHidden(day, true);
            }
          }
        }
        manager.save(true);
        continue;
      }
      if (op[0].equals("create")) {
        create(reportSet, op[1], op[2]);
        continue;
      }
      if (op[0].equals("merge")) {
        // TripsBrowsePanel.mergeTrips (TripUtils.mergeTrips), then, as Pipit merges, its
        // commented-out deleteTrips(trips, merged).
        List<com.scythebill.birdlist.model.sighting.Trip> merging = new ArrayList<>();
        for (String id : op[1].split(",")) {
          merging.add(trip(reportSet, id));
        }
        var merged = com.scythebill.birdlist.model.sighting.TripUtils.mergeTrips(reportSet, merging);
        merging.removeIf(
            each -> each instanceof com.scythebill.birdlist.model.sighting.inference.InferredTrip);
        reportSet.deleteTrips(merging, merged);
        continue;
      }
      com.scythebill.birdlist.model.sighting.Trip trip = trip(reportSet, op[1]);
      switch (op[0]) {
        case "delete" -> reportSet.deleteTrips(List.of(trip), null);
        case "edit" -> edit(reportSet, trip, op[2]);
        default -> throw new IllegalArgumentException(args[i]);
      }
    }
    try (Writer w = new OutputStreamWriter(new FileOutputStream(args[4]), StandardCharsets.UTF_8)) {
      new XmlReportSetExport().export(w, "UTF-8", reportSet, clements);
    }
    System.out.println("round trip done: " + reportSet.getSightings().size() + " sightings");
  }

  /** CommonModule's. */
  static final com.google.gson.Gson GSON =
      new com.google.gson.GsonBuilder().setPrettyPrinting().create();

  /** The saved trip with this ID, or the inferred one (InferredTrips.compute). */
  static com.scythebill.birdlist.model.sighting.Trip trip(ReportSet reportSet, String id) {
    for (var candidate : reportSet.getTrips().allTrips()) {
      if (candidate.id().equals(id)) return candidate;
    }
    if (id.startsWith(com.scythebill.birdlist.model.sighting.inference.InferredTrip.ID_PREFIX)) {
      var settings = new com.scythebill.birdlist.ui.prefs.ReportPreferencesManager(reportSet, GSON)
          .getPreference(com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences.class)
          .settings(com.scythebill.birdlist.ui.components.VisitInfoPanel.MilesOrKilometers.KILOMETERS);
      var timeline = com.scythebill.birdlist.model.sighting.inference.TripInference.compute(
          reportSet, com.scythebill.birdlist.model.sighting.inference.SightingDays.from(reportSet),
          settings, com.scythebill.birdlist.model.sighting.inference.InferredTripNames.ENGLISH);
      for (var candidate : timeline.trips()) {
        if (candidate.id().equals(id)) return candidate;
      }
    }
    throw new IllegalArgumentException("no trip " + id);
  }

  /** LocationBrowsePanel.createTrip with the visits selected (answering Yes), no end time. */
  static void createTrip(ReportSet reportSet,
      Set<com.scythebill.birdlist.model.sighting.VisitInfoKey> visitInfoKeys) {
    if (visitInfoKeys.size() == 1) {
      // Converting a visit into a trip.
      var visit = visitInfoKeys.iterator().next();
      var visitInfo = reportSet.getVisitInfo(visit);
      var location = reportSet.getLocations().getLocation(visit.locationId());
      String name = String.format("%s, %s", location.getDisplayName(),
          com.scythebill.birdlist.model.date.PartialDateDisplay.toShortUserString(visit.date(), Locale.getDefault()));
      var trip = reportSet.getTrips().newTripBuilder()
          .withStartDate(visit.date())
          .withStartTime(visit.startTime())
          .withEndDate(visit.date())
          .withEndTime(null)  // Pipit: no end time
          .withLocationId(visit.locationId())
          .withName(name)
          .withNotes(visitInfo == null ? null : visitInfo.comments())
          .build();
      List<com.scythebill.birdlist.model.sighting.Sighting> toAdd = new ArrayList<>();
      List<com.scythebill.birdlist.model.sighting.Sighting> toRemove = new ArrayList<>();
      for (var sighting : reportSet.getSightings()) {
        if (visit.matches(sighting)) {
          toRemove.add(sighting);
          toAdd.add(sighting.asBuilder().setDate(null).setTime(null).setTrip(trip).build());
        }
      }
      reportSet.mutator().adding(toAdd).removing(toRemove).mutate();
    } else {
      var sorted = com.google.common.collect.ImmutableList.sortedCopyOf(
          new com.scythebill.birdlist.model.sighting.VisitInfoKeyOrdering(), visitInfoKeys);
      var first = sorted.get(0);
      var last = sorted.get(sorted.size() - 1);
      var location = reportSet.getLocations().getLocation(first.locationId());
      for (var key : com.google.common.collect.Iterables.skip(sorted, 1)) {
        location = com.scythebill.birdlist.model.sighting.Locations.getCommonAncestor(
            location, reportSet.getLocations().getLocation(key.locationId()));
      }
      String dateString = com.scythebill.birdlist.model.sighting.TripUtils.rangeToUserString(
          first.date(), last.date(), Locale.getDefault());
      String name = location == null
          ? dateString
          : dateString == null
              ? location.getDisplayName()
              : String.format("%s, %s", location.getDisplayName(), dateString);
      reportSet.getTrips().newTripBuilder()
          .withStartDate(first.date())
          .withStartTime(first.startTime())
          .withEndDate(last.date())
          .withEndTime(null)  // Pipit: no end time
          .withLocationId(location == null ? null : location.getId())
          .withName(name)
          .build();
    }
    reportSet.markDirty();
  }

  /** AutomaticTripsDialog.buildTrips with addTrip, answering OK; also the last trip. */
  static void buildTrips(ReportSet reportSet, Set<String> parentLocationIdsToExclude) {
    var locations = reportSet.getLocations();
    Set<String> fullLocationIdsToExclude = new HashSet<>();
    for (String locationId : parentLocationIdsToExclude) {
      addAllLocationContents(fullLocationIdsToExclude, locations.getLocation(locationId));
    }
    com.google.common.collect.RangeSet<Integer> tripRanges = com.google.common.collect.TreeRangeSet.create();
    for (var trip : reportSet.getTrips().allTrips()) {
      tripRanges.add(com.scythebill.birdlist.model.sighting.TripUtils.dateRange(trip));
    }
    SortedSet<com.scythebill.birdlist.model.sighting.VisitInfoKey> visitInfoKeys =
        new TreeSet<>(new com.scythebill.birdlist.model.sighting.VisitInfoKeyOrdering());
    for (var sighting : reportSet.getSightings()) {
      var key = com.scythebill.birdlist.model.sighting.VisitInfoKey.forSighting(sighting);
      if (key != null) {
        visitInfoKeys.add(key);
      }
    }
    com.scythebill.birdlist.model.sighting.VisitInfoKey startOfCurrentTrip = null;
    com.scythebill.birdlist.model.sighting.VisitInfoKey endOfCurrentTrip = null;
    com.scythebill.birdlist.model.sighting.Location tripLocation = null;
    for (var key : visitInfoKeys) {
      var visitRange = com.scythebill.birdlist.model.sighting.TripUtils.dateRange(key.date(), key.date());
      int keyDate = visitRange.lowerEndpoint();
      boolean excluded = fullLocationIdsToExclude.contains(key.locationId())
          || tripRanges.contains(keyDate);
      if (excluded) {
        if (startOfCurrentTrip != null) {
          addTrip(reportSet, startOfCurrentTrip, endOfCurrentTrip, tripLocation);
          startOfCurrentTrip = null;
          endOfCurrentTrip = null;
          tripLocation = null;
        }
      } else if (startOfCurrentTrip == null) {
        startOfCurrentTrip = key;
        endOfCurrentTrip = key;
        tripLocation = locations.getLocation(key.locationId());
      } else if ((keyDate - com.scythebill.birdlist.model.sighting.TripUtils.dateRange(
          endOfCurrentTrip.date(), endOfCurrentTrip.date()).lowerEndpoint()) >= 100) {
        // More than a month has passed;  start a new trip
        addTrip(reportSet, startOfCurrentTrip, endOfCurrentTrip, tripLocation);
        startOfCurrentTrip = key;
        endOfCurrentTrip = key;
        tripLocation = locations.getLocation(key.locationId());
      } else {
        var newTripLocation = com.scythebill.birdlist.model.sighting.Locations.getCommonAncestor(
            tripLocation, locations.getLocation(key.locationId()));
        if (newTripLocation == null) {
          addTrip(reportSet, startOfCurrentTrip, endOfCurrentTrip, tripLocation);
          startOfCurrentTrip = key;
          endOfCurrentTrip = key;
          tripLocation = locations.getLocation(key.locationId());
        } else {
          tripLocation = newTripLocation;
          endOfCurrentTrip = key;
        }
      }
    }
    if (startOfCurrentTrip != null) {  // Pipit: the last trip too (Scythebill forgets it)
      addTrip(reportSet, startOfCurrentTrip, endOfCurrentTrip, tripLocation);
    }
  }

  /** AutomaticTripsDialog.addTrip, no end time. */
  static void addTrip(ReportSet reportSet, com.scythebill.birdlist.model.sighting.VisitInfoKey start,
      com.scythebill.birdlist.model.sighting.VisitInfoKey end,
      com.scythebill.birdlist.model.sighting.Location location) {
    String dateString = com.scythebill.birdlist.model.sighting.TripUtils.rangeToUserString(
        start.date(), end.date(), Locale.getDefault());
    var startDate = start.date();
    var startTime = start.startTime();
    var endDate = end.date();
    // Catch trip dates like "Nov. 2015 to Nov. 7 2015".
    if (com.scythebill.birdlist.model.date.PartialDatePredicates.isStrictSuperset(startDate, endDate)
        && com.scythebill.birdlist.model.date.PartialDatePredicates.comparePartialsSubset(startDate, endDate) == 0) {
      endDate = startDate;
    }
    String name = dateString == null
        ? location.getDisplayName()
        : String.format("%s, %s", location.getDisplayName(), dateString);
    reportSet.getTrips().newTripBuilder()
        .withStartDate(startDate)
        .withStartTime(startTime)
        .withEndDate(endDate)
        .withEndTime(null)  // Pipit: no end time
        .withLocationId(location.getId())
        .withName(name)
        .build();
    reportSet.markDirty();
  }

  static void addAllLocationContents(Set<String> ids, com.scythebill.birdlist.model.sighting.Location location) {
    ids.add(location.getId());
    for (var content : location.contents()) {
      addAllLocationContents(ids, content);
    }
  }

  /** A new trip: Trips.newTripBuilder, its name and fields as given, no times. */
  static void create(ReportSet reportSet, String name, String spec) {
    Map<String, String> values = new HashMap<>();
    for (String part : spec.split("\\|")) {
      String[] pair = part.split("=", 2);
      values.put(pair[0], pair[1]);
    }
    reportSet.getTrips().newTripBuilder()
        .withName(name)
        .withStartDate(com.scythebill.birdlist.model.date.PartialDateIO.fromString(values.get("start")))
        .withEndDate(com.scythebill.birdlist.model.date.PartialDateIO.fromString(values.get("end")))
        .withLocationId(values.get("loc"))
        .withNotes(values.get("notes"))
        .build();
    reportSet.markDirty();
  }

  /** TripInfoBrowsePanel.save, with the edited values in place of its fields. */
  static void edit(ReportSet reportSet, com.scythebill.birdlist.model.sighting.Trip trip,
      String spec) {
    Map<String, String> values = new HashMap<>();
    for (String part : spec.split("\\|")) {
      String[] pair = part.split("=", 2);
      values.put(pair[0], pair[1]);
    }
    String name = values.getOrDefault("name", com.google.common.base.Strings.nullToEmpty(trip.name()));
    var start = values.containsKey("start")
        ? com.scythebill.birdlist.model.date.PartialDateIO.fromString(values.get("start"))
        : trip.startDate();
    var end = values.containsKey("end")
        ? com.scythebill.birdlist.model.date.PartialDateIO.fromString(values.get("end"))
        : trip.endDate();
    String notes = values.getOrDefault("notes", trip.notes() == null ? "" : trip.notes());
    var where = values.containsKey("loc")
        ? reportSet.getLocations().getLocation(values.get("loc"))
        : (trip.locationId() == null ? null : reportSet.getLocations().getLocation(trip.locationId()));

    // InferredTrips.saveIfInferred: its fields show the inferred trip, so only a name typed over
    // that one's replaces the saved trip's.
    if (trip instanceof com.scythebill.birdlist.model.sighting.inference.InferredTrip inferred) {
      trip = inferred.save(reportSet,
          com.scythebill.birdlist.model.sighting.TripUtils.nameWithDate(inferred, Locale.getDefault()));
      if (name.equals(inferred.name())) name = trip.name();
    }

    // As the panel's fields: null shows (and compares) as "".
    if (!java.util.Objects.equals(com.google.common.base.Strings.nullToEmpty(trip.name()), name)) {
      trip.setName(name);
    }
    if (!java.util.Objects.equals(trip.startDate(), start)
        || !java.util.Objects.equals(trip.endDate(), end)) {
      trip.setDates(start, end);
    }
    String originalNotes = trip.notes() == null ? "" : trip.notes();
    if (!java.util.Objects.equals(originalNotes, notes)) {
      trip.setNotes(notes);
    }
    if (where != null) {
      reportSet.getLocations().ensureAdded(where);
    }
    if (!java.util.Objects.equals(trip.locationId(), where == null ? null : where.getId())) {
      if (where != null) {
        List<com.scythebill.birdlist.model.sighting.Sighting> toRemove = new ArrayList<>();
        List<com.scythebill.birdlist.model.sighting.Sighting> toAdd = new ArrayList<>();
        for (var sighting : reportSet.getSightings()) {
          if (sighting.getTrip() == trip
              && java.util.Objects.equals(sighting.getLocationId(), trip.locationId())) {
            toAdd.add(sighting.asBuilder().setLocation(where).build());
            toRemove.add(sighting);
          }
        }
        reportSet.mutator().adding(toAdd).removing(toRemove).mutate();
      }
      trip.setLocation(where);
    }
    trip.setLinks(trip.links());
    trip.setPhotos(trip.photos());
    reportSet.markDirty();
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
