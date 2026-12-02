import claudebridge.Json;
import java.util.*;

public class JsonTest {
    static int fails;

    static void eq(Object want, Object got, String what) {
        if (!Objects.equals(want, got)) {
            fails++;
            System.out.println("FAIL " + what + ": want " + want + " got " + got);
        }
    }

    public static void main(String[] a) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("s", "a\"b\\c\nd\t\u0001");
        m.put("n", 5);
        m.put("d", 1.5);
        m.put("b", true);
        m.put("z", null);
        m.put("l", Arrays.asList(1, "x"));
        m.put("arr", new int[] {3, 4});
        String w = Json.write(m);
        eq("{\"s\":\"a\\\"b\\\\c\\nd\\t\\u0001\",\"n\":5,\"d\":1.5,\"b\":true,\"z\":null,\"l\":[1,\"x\"],\"arr\":[3,4]}", w, "write");

        @SuppressWarnings("unchecked")
        Map<String, Object> p = (Map<String, Object>) Json.parse(w);
        eq("a\"b\\c\nd\t\u0001", p.get("s"), "parse string");
        eq(5L, p.get("n"), "parse long");
        eq(1.5, p.get("d"), "parse double");
        eq(true, p.get("b"), "parse bool");
        eq(true, p.containsKey("z") && p.get("z") == null, "parse null");
        eq(Arrays.asList(1L, "x"), p.get("l"), "parse list");
        eq("\u00e9", Json.parse("\"\\u00e9\""), "unicode escape");
        eq(new LinkedHashMap<>(), Json.parse(" { } "), "empty object");
        try {
            Json.parse("{\"a\":1} x");
            eq("error", "none", "trailing data rejected");
        } catch (IllegalArgumentException expected) {
        }
        try {
            Json.parse("{\"a\":");
            eq("error", "none", "truncated rejected");
        } catch (IllegalArgumentException expected) {
        }
        System.out.println(fails == 0 ? "JsonTest: all passed" : "JsonTest: " + fails + " failed");
        if (fails > 0) System.exit(1);
    }
}
