public class Main {
    static final BufferedReader input = new BufferedReader(new InputStreamReader(System.in, java.nio.charset.StandardCharsets.UTF_8));
    static int number() throws IOException { return Integer.parseInt(input.readLine()); }
    static String text() throws IOException {
        return new String(java.util.HexFormat.of().parseHex(input.readLine().substring(1)), java.nio.charset.StandardCharsets.UTF_8);
    }
    static int[] numbers() throws IOException {
        int[] a = new int[number()];
        for (int i=0;i<a.length;i++) a[i]=number();
        return a;
    }
    static String[] strings() throws IOException {
        String[] a = new String[number()];
        for (int i=0;i<a.length;i++) a[i]=text();
        return a;
    }
    static String json(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (char c : s.toCharArray()) {
            if (c<32) b.append(String.format("\\u%04x",(int)c));
            else {
                if (c=='"' || c=='\\') b.append('\\');
                b.append(c);
            }
        }
        return b.append('"').toString();
    }
    static String json(int x) { return Integer.toString(x); }
    static String json(boolean x) { return Boolean.toString(x); }
    static String json(int[] a) { return Arrays.toString(a); }
    static String json(String[] a) {
        StringJoiner j=new StringJoiner(",","[","]");
        for(String item:a) j.add(json(item));
        return j.toString();
    }
    public static void main(String[] args) throws Exception {
        // CALL
    }
}
