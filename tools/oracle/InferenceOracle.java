// What Scythebill infers from a list's sightings (home areas, trips, local days), once per case
// of settings, for tests/inference/test_inference_against_scythebill.py, with the trips, saved
// and inferred, its Locations screen and timeline show for each place, year and day:
//
//   java -cp <ui classpath> InferenceOracle.java taxon.xml avilist.xml appResources in.bsxm
//       cases.json out.json
//
// The list is loaded as TripOps.java loads it. Each case has a name, the list's preferences text
// (or null) and whether distances are in miles. The settings are read by Scythebill's own
// ReportPreferencesManager and TripInferencePreferences, and names use its English formatter.
import com.google.common.base.Charsets;
import com.google.common.io.Files;
import com.google.gson.*;
import com.google.inject.AbstractModule;
import com.google.inject.Guice;
import com.google.inject.Injector;
import com.google.inject.Provides;
import com.google.inject.Singleton;
import com.scythebill.birdlist.model.checklist.Checklists;
import com.scythebill.birdlist.model.date.PartialDate;
import com.scythebill.birdlist.model.date.PartialDateComparisons;
import com.scythebill.birdlist.model.date.PartialDateIO;
import com.scythebill.birdlist.model.date.PartialDatePredicates;
import com.scythebill.birdlist.model.sighting.Location;
import com.scythebill.birdlist.model.sighting.Locations;
import com.scythebill.birdlist.model.sighting.PredefinedLocationPopulator;
import com.scythebill.birdlist.model.sighting.PredefinedLocations;
import com.scythebill.birdlist.model.sighting.ReportSet;
import com.scythebill.birdlist.model.sighting.Trip;
import com.scythebill.birdlist.model.sighting.inference.*;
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
import com.scythebill.birdlist.ui.components.VisitInfoPanel.MilesOrKilometers;
import com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.*;
import java.util.regex.*;

public class InferenceOracle {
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
    JsonObject out = new JsonObject();
    Gson gson = new Gson();
    for (JsonElement element
        : JsonParser.parseString(java.nio.file.Files.readString(Paths.get(args[4]))).getAsJsonArray()) {
      JsonObject test = element.getAsJsonObject();
      JsonElement preferences = test.get("preferences");
      reportSet.setPreferencesJson(preferences.isJsonNull() ? null : preferences.getAsString(), false);
      TripInferenceSettings settings = new com.scythebill.birdlist.ui.prefs.ReportPreferencesManager(reportSet, gson)
          .getPreference(TripInferencePreferences.class)
          .settings(test.get("miles").getAsBoolean()
              ? MilesOrKilometers.MILES : MilesOrKilometers.KILOMETERS);
      InferredTimeline timeline = TripInference.compute(
          reportSet, SightingDays.from(reportSet), settings, InferredTripNames.ENGLISH);
      JsonObject found = new JsonObject();
      found.addProperty("kilometers", settings.dayTripDistance().kilometers());
      JsonArray homes = new JsonArray();
      for (HomeArea home : timeline.homeAreas()) {
        homes.add(row(home.locationId(), home.start(), home.end(), home.userEdited()));
      }
      found.add("homeAreas", homes);
      JsonArray trips = new JsonArray();
      for (InferredTrip trip : timeline.trips()) {
        JsonArray row = row(trip.id(), trip.name(), trip.locationId(), null);
        row.set(3, row(trip.days().toArray()));
        trips.add(row);
      }
      found.add("trips", trips);
      found.add("localDays", row(timeline.nearHomeDays().toArray()));
      found.add("loneVisitDays", row(timeline.loneVisitDays().toArray()));
      // Every trip, as InferredTrips.allTrips lists them: the saved ones, then the inferred.
      List<Trip> all = new ArrayList<>(reportSet.getTrips().allTrips());
      all.addAll(timeline.trips());
      JsonObject shownAt = new JsonObject();
      Set<Location> tripPlaces = new LinkedHashSet<>();
      for (Location root : reportSet.getLocations().rootLocations()) {
        Locations.visitLocations(root, location -> {
          JsonArray ids = ids(tripsIn(all, location));
          if (!ids.isEmpty()) {
            shownAt.add(location.getId(), ids);
            tripPlaces.add(location);
          }
        });
      }
      found.add("tripsAt", shownAt);
      Set<PartialDate> dates = new LinkedHashSet<>();
      for (java.time.LocalDate day : SightingDays.from(reportSet).locationsByDay().keySet()) {
        dates.add(PartialDateIO.fromString(String.valueOf(day.getYear())));
        dates.add(PartialDateIO.fromString(day.toString()));
      }
      JsonArray shownIn = new JsonArray();
      for (PartialDate date : dates) {
        if (tripsIn(all, date, null).isEmpty()) continue;
        List<Location> places = new ArrayList<>(tripPlaces);
        places.add(0, null);
        for (Location place : places) {
          JsonArray ids = ids(tripsIn(all, date, place));
          if (!ids.isEmpty()) {
            JsonArray row = row(PartialDateIO.toString(date), place == null ? null : place.getId(), null);
            row.set(2, ids);
            shownIn.add(row);
          }
        }
      }
      found.add("tripsIn", shownIn);
      out.add(test.get("name").getAsString(), found);
    }
    java.nio.file.Files.writeString(Paths.get(args[5]), out.toString());
  }

  /** LocationBrowsePanel.tripsIn, which is private, for one location. */
  static List<Trip> tripsIn(List<Trip> all, Location location) {
    Set<String> allLocationIds = new HashSet<>();
    Locations.visitLocations(location, l -> allLocationIds.add(l.getId()));
    return all.stream()
        .filter(t -> allLocationIds.contains(t.locationId()))
        .collect(java.util.stream.Collectors.toCollection(ArrayList::new));
  }

  /** TimelinePanel.tripsIn, which is private: a year or day, and its place if it has one. */
  static List<Trip> tripsIn(List<Trip> all, PartialDate date, Location place) {
    Set<String> allLocationIds = new HashSet<>();
    if (place != null) {
      Locations.visitLocations(place, l -> allLocationIds.add(l.getId()));
    }
    return all.stream()
        .filter(t -> place == null || allLocationIds.contains(t.locationId()))
        .filter(t -> PartialDatePredicates.afterOrEquals(date).invoke(t.startDate())
           && PartialDatePredicates.beforeOrEquals(date).invoke(t.endDate()))
        .collect(java.util.stream.Collectors.toCollection(ArrayList::new));
  }

  /** The trips' IDs in the order ReportsTreeModel shows them (its TRIP_COMPARATOR). */
  static JsonArray ids(List<Trip> trips) {
    JsonArray ids = new JsonArray();
    trips.stream()
        .sorted(Comparator.comparing(
            Trip::startDate, PartialDateComparisons::comparePartialDates).reversed())
        .forEach(trip -> ids.add(trip.id()));
    return ids;
  }

  static JsonArray row(Object... values) {
    JsonArray row = new JsonArray();
    for (Object value : values) {
      if (value == null) {
        row.add(JsonNull.INSTANCE);
      } else if (value instanceof Boolean flag) {
        row.add(flag);
      } else {
        row.add(value.toString());
      }
    }
    return row;
  }

  static Reader reader(String path) throws IOException {
    return new InputStreamReader(new FileInputStream(path), StandardCharsets.UTF_8);
  }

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
