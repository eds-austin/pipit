// Writes what Scythebill's MapBoundaries makes of the bundled Natural Earth layers, for
// tests/map/test_boundaries_against_scythebill.py:
//
//   java -cp <ui classpath> tools/oracle/MapOracle.java <out.json>
//
// The JSON has "countries" (allCountries, in order), "states" (statesForCountry for each country
// code, in order), "uk" (ukConstituentCountries) and "counties" (countiesForState for each US
// state). Each region is [code, displayName, parentCode or null, area, minX, minY, maxX, maxY,
// parts, insideX, insideY]: the area in square degrees, the envelope, the number of polygons, and
// the point inside it that trip inference uses (SightingDays.boundaryPoint: getInteriorPoint).
import com.google.gson.JsonArray;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.scythebill.birdlist.model.mapdata.MapBoundaries;
import java.io.File;
import java.nio.file.Files;
import org.locationtech.jts.geom.Envelope;
import org.locationtech.jts.geom.Geometry;
import org.locationtech.jts.geom.Polygon;

public class MapOracle {
  public static void main(String[] args) throws Exception {
    MapBoundaries boundaries = MapBoundaries.instance();
    JsonObject out = new JsonObject();
    JsonArray countries = new JsonArray();
    JsonObject states = new JsonObject();
    for (var country : boundaries.allCountries()) {
      countries.add(region(country.eBirdCode(), country.displayName(), null, country.geometry()));
      JsonArray ofCountry = new JsonArray();
      for (var state : boundaries.statesForCountry(country.eBirdCode())) {
        ofCountry.add(region(state.eBirdCode(), state.displayName(), state.parentCountryCode(),
            state.geometry()));
      }
      if (!ofCountry.isEmpty()) {
        states.add(country.eBirdCode(), ofCountry);
      }
    }
    out.add("countries", countries);
    out.add("states", states);
    JsonArray uk = new JsonArray();
    for (var state : boundaries.ukConstituentCountries()) {
      uk.add(region(state.eBirdCode(), state.displayName(), state.parentCountryCode(),
          state.geometry()));
    }
    out.add("uk", uk);
    JsonObject counties = new JsonObject();
    for (var state : boundaries.statesForCountry("US")) {
      JsonArray ofState = new JsonArray();
      for (var county : boundaries.countiesForState(state.eBirdCode())) {
        ofState.add(region(county.eBirdCode(), county.displayName(), county.parentStateCode(),
            county.geometry()));
      }
      if (!ofState.isEmpty()) {
        counties.add(state.eBirdCode(), ofState);
      }
    }
    out.add("counties", counties);
    Files.writeString(new File(args[0]).toPath(), out.toString());
  }

  static JsonArray region(String code, String name, String parent, Geometry geometry) {
    JsonArray row = new JsonArray();
    row.add(code);
    row.add(name);
    if (parent == null) {
      row.add(JsonNull.INSTANCE);
    } else {
      row.add(parent);
    }
    row.add(geometry.getArea());
    Envelope envelope = geometry.getEnvelopeInternal();
    row.add(envelope.getMinX());
    row.add(envelope.getMinY());
    row.add(envelope.getMaxX());
    row.add(envelope.getMaxY());
    row.add(polygons(geometry));
    row.add(geometry.getInteriorPoint().getX());
    row.add(geometry.getInteriorPoint().getY());
    return row;
  }

  static int polygons(Geometry geometry) {
    if (geometry instanceof Polygon) {
      return geometry.isEmpty() ? 0 : 1;
    }
    int count = 0;
    for (int i = 0; i < geometry.getNumGeometries(); i++) {
      count += polygons(geometry.getGeometryN(i));
    }
    return count;
  }
}
