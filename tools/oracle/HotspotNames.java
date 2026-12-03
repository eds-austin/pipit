import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

/**
 * Scythebill's own eBird hotspot name matching (EBirdGeocoder.normalizeName and
 * EBirdHotspots.findByName), for pipit.ebird.hotspots to be checked against.
 *
 * Usage: HotspotNames HOTSPOTS.csv NAMES.txt
 * For each line of NAMES.txt prints "name<TAB>normalized<TAB>id,id,..." (the matches).
 */
public class HotspotNames {
  public static void main(String[] args) throws Exception {
    Class<?> geocoder = Class.forName("com.scythebill.birdlist.ui.locationapi.ebird.EBirdGeocoder");
    Class<?> hotspotsClass = Class.forName(geocoder.getName() + "$EBirdHotspots");
    Class<?> hotspotClass = Class.forName(geocoder.getName() + "$EBirdHotspot");
    Method normalize = geocoder.getDeclaredMethod("normalizeName", String.class);
    normalize.setAccessible(true);
    Constructor<?> newHotspots = hotspotsClass.getDeclaredConstructor();
    newHotspots.setAccessible(true);
    Object hotspots = newHotspots.newInstance();
    Field list = hotspotsClass.getDeclaredField("hotspots");
    list.setAccessible(true);
    Constructor<?> newHotspot = hotspotClass.getDeclaredConstructor(String[].class);
    newHotspot.setAccessible(true);
    @SuppressWarnings("unchecked")
    List<Object> all = (List<Object>) list.get(hotspots);
    // eBird's CSV as Scythebill reads it (CsvImportLines), one hotspot a row.
    var lines = com.scythebill.birdlist.model.io.CsvImportLines.fromReader(
        Files.newBufferedReader(Path.of(args[0]), StandardCharsets.UTF_8));
    String[] line;
    while ((line = lines.nextLine()) != null) {
      all.add(newHotspot.newInstance((Object) line));
    }
    Method findByName = hotspotsClass.getDeclaredMethod("findByName", String.class);
    findByName.setAccessible(true);
    Field id = hotspotClass.getDeclaredField("locationId");
    id.setAccessible(true);
    for (String name : Files.readAllLines(Path.of(args[1]), StandardCharsets.UTF_8)) {
      StringBuilder ids = new StringBuilder();
      for (Object hotspot : (List<?>) findByName.invoke(hotspots, name)) {
        if (ids.length() > 0) {
          ids.append(',');
        }
        ids.append(id.get(hotspot));
      }
      System.out.println(name + "\t" + normalize.invoke(null, name) + "\t" + ids);
    }
  }
}
