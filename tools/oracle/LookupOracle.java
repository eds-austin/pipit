// Writes the eBird code Scythebill finds at each of a set of coordinates (MapData.getISOCode),
// for taxonomy/tests/maps/test_lookup_against_scythebill.py:
//
//   java -cp <classpath> tools/oracle/LookupOracle.java <points.tsv> <out.tsv>
//
// Each line of points.tsv is a latitude, a longitude and what the point is there to check,
// tab-separated (make_lookup_points.py); out.tsv puts the code (empty for none) after them.
import com.scythebill.birdlist.model.mapdata.MapData;
import com.scythebill.birdlist.model.sighting.LatLongCoordinates;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

public class LookupOracle {
  public static void main(String[] args) throws Exception {
    List<String> out = new ArrayList<>();
    for (String line : Files.readAllLines(Path.of(args[0]))) {
      String[] fields = line.split("\t", -1);
      String code = MapData.instance().getISOCode(
          LatLongCoordinates.withLatAndLong(fields[0], fields[1]));
      out.add(line + "\t" + (code == null ? "" : code));
    }
    Files.write(Path.of(args[1]), out);
  }
}
