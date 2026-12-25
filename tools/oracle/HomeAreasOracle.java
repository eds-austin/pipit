// The preferences text Scythebill saves for home areas and the day-trip distance, once per case,
// for tests/inference/test_home_areas_against_scythebill.py:
//
//   java -cp <ui classpath> HomeAreasOracle.java cases.json out.json
//
// Each case has a name, the list's preferences text (or null), and what to change: the home
// areas (HomeAreasStrip.editHomeAreas), the distance (its combo, in miles or kilometers), days to
// hide or show again (TripsBrowsePanel.hideTrips and unhideSelectedDays), or several. Saved as HomeAreasStrip.changed does, with the app's Gson (CommonModule).
// "distances" gives each choice of the combo as Scythebill keeps it and shows it again.
import com.google.gson.*;
import com.scythebill.birdlist.model.sighting.Distance;
import com.scythebill.birdlist.model.sighting.ReportSet;
import com.scythebill.birdlist.model.sighting.ReportSets;
import com.scythebill.birdlist.model.sighting.inference.HomeArea;
import com.scythebill.birdlist.model.taxa.TaxonomyImpl;
import com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences;
import com.scythebill.birdlist.ui.prefs.ReportPreferencesManager;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.YearMonth;
import java.util.*;

public class HomeAreasOracle {
  public static void main(String[] args) throws Exception {
    Gson gson = new GsonBuilder().setPrettyPrinting().create();
    JsonObject saved = new JsonObject();
    for (JsonElement element
        : JsonParser.parseString(Files.readString(Path.of(args[0]))).getAsJsonArray()) {
      JsonObject test = element.getAsJsonObject();
      ReportSet reportSet = ReportSets.newReportSet(new TaxonomyImpl("test", "test"));
      JsonElement text = test.get("preferences");
      reportSet.setPreferencesJson(text.isJsonNull() ? null : text.getAsString(), false);
      ReportPreferencesManager manager = new ReportPreferencesManager(reportSet, gson);
      TripInferencePreferences preferences = manager.getPreference(TripInferencePreferences.class);
      if (test.has("homeAreas")) {
        List<HomeArea> areas = new ArrayList<>();
        for (JsonElement each : test.getAsJsonArray("homeAreas")) {
          JsonArray area = each.getAsJsonArray();
          areas.add(new HomeArea(area.get(0).getAsString(),
              YearMonth.parse(area.get(1).getAsString()),
              area.get(2).isJsonNull() ? null : YearMonth.parse(area.get(2).getAsString()), true));
        }
        preferences.setHomeAreas(areas);
      }
      if (test.has("miles")) {
        preferences.setDayTripDistance(Distance.inMiles(test.get("miles").getAsInt()));
      } else if (test.has("kilometers")) {
        preferences.setDayTripDistance(Distance.inKilometers(test.get("kilometers").getAsInt()));
      }
      for (String change : new String[] {"hide", "show"}) {
        if (test.has(change)) {
          for (JsonElement day : test.getAsJsonArray(change)) {
            preferences.setHidden(java.time.LocalDate.parse(day.getAsString()), change.equals("hide"));
          }
        }
      }
      manager.save(true);
      saved.addProperty(test.get("name").getAsString(), reportSet.getPreferencesJson());
    }

    JsonArray distances = new JsonArray();
    for (int miles : new int[] {15, 30, 60, 100, 125, 200, 300}) {
      distances.add(distance(miles, true, Distance.inMiles(miles)));
    }
    for (int kilometers : new int[] {25, 50, 100, 150, 200, 300, 500}) {
      distances.add(distance(kilometers, false, Distance.inKilometers(kilometers)));
    }
    JsonObject out = new JsonObject();
    out.add("saved", saved);
    out.add("distances", distances);
    Files.writeString(Path.of(args[1]), gson.toJson(out) + "\n");
  }

  /** The choice, whether it's in miles, the kilometers kept, and it in miles and in km again. */
  static JsonArray distance(int choice, boolean miles, Distance distance) {
    Distance kept = Distance.inKilometers(distance.kilometers());
    JsonArray row = new JsonArray();
    row.add(choice);
    row.add(miles);
    row.add(Float.toString(kept.kilometers()));
    row.add(Math.round(kept.miles()));
    row.add(Math.round(kept.kilometers()));
    return row;
  }
}
