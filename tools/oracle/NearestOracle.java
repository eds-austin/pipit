// Writes the places Scythebill finds nearest to each of a set of centers, as the import's
// ImportResolveLocationsPanel does (ClosestLocations.getNearestLocations, ten within 50 km,
// with its "%.1f km"), for tests/imports/test_nearest_against_scythebill.py:
//
//   java -cp <classpath> tools/oracle/NearestOracle.java <cases.tsv> <out.tsv>
//
// Each line of cases.tsv is a place's name (or "center"), a latitude and a longitude
// (make_nearest_cases.py). out.tsv has the same lines, each center's followed by the names
// and distances found, nearest first.
import com.scythebill.birdlist.model.sighting.ClosestLocations;
import com.scythebill.birdlist.model.sighting.LatLongCoordinates;
import com.scythebill.birdlist.model.sighting.Location;
import com.scythebill.birdlist.model.sighting.LocationSet;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

public class NearestOracle {
  public static void main(String[] args) throws Exception {
    LocationSet locations = new LocationSet.Builder().build();
    List<String> out = new ArrayList<>();
    for (String line : Files.readAllLines(Path.of(args[0]))) {
      String[] fields = line.split("\t", -1);
      LatLongCoordinates point = LatLongCoordinates.withLatAndLong(fields[1], fields[2]);
      StringBuilder found = new StringBuilder(line);
      if (fields[0].equals("center")) {
        for (Object id : new ClosestLocations(point, locations).getNearestLocations(10, 50.0)) {
          Location place = locations.getLocation((String) id);
          found.append(String.format(Locale.ROOT, "\t%s\t%.1f km",
              place.getModelName(), point.kmDistance(place.getLatLong())));
        }
      } else {
        locations.addLocation(
            Location.builder().setName(fields[0]).setLatLong(point).build());
      }
      out.add(found.toString());
    }
    Files.write(Path.of(args[1]), out);
  }
}
