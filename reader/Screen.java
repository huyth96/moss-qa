import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.lang.reflect.InvocationTargetException;

/**
 * Prints the UI tree of the active window for every line it gets, like
 * `uiautomator dump`, but does not give up on a screen that never stands still.
 *
 * It stays connected between two reads. Android switches accessibility off when
 * nobody is connected, and older web views (seen with version 88) stop telling
 * their content after that has happened a few times. It is also much faster.
 *
 * Runs through app_process as the shell user, on top of the phone's own
 * uiautomator.jar, and ends when its input is closed. Nothing is installed.
 * Built by reader/build.ps1 into screen.jar, which Moss QA copies to the phone.
 */
public final class Screen {
    private static final String CORE = "com.android.uiautomator.core.";
    private static final int FEW = 3;  // bare window frames: the app is still building its tree
    private static final File FILE = new File("/data/local/tmp/mossqa-screen.xml");

    public static void main(String[] args) throws Exception {
        PrintStream out = System.out;
        Object shell = Class.forName(CORE + "UiAutomationShellWrapper").getConstructor().newInstance();
        call(shell, "connect");
        try {
            shell.getClass().getMethod("setCompressedLayoutHierarchy", boolean.class).invoke(shell, false);
            Object ui = call(shell, "getUiAutomation");
            BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
            while (in.readLine() != null) {
                try {
                    read(ui, out);
                } catch (Exception e) {
                    out.println(e.getCause() == null ? e : e.getCause());
                }
                out.print("\n#end\n");
                out.flush();
            }
        } finally {
            FILE.delete();
            call(shell, "disconnect");
        }
        System.exit(0);
    }

    private static void read(Object ui, PrintStream out) throws Exception {
        boolean moving = false;
        try {
            ui.getClass().getMethod("waitForIdle", long.class, long.class).invoke(ui, 300L, 1500L);
        } catch (InvocationTargetException timeout) {
            // An animated screen. Its tree can be read all the same.
            moving = true;
        }
        Object root = null;
        for (int i = 0; i < 8; i++) {
            forget(ui);
            Object now = call(ui, "getRootInActiveWindow");
            if (now != null) root = now;
            if (now != null && !loading(now) && size(now) > FEW) break;
            Thread.sleep(250);
        }
        if (root == null) {
            out.println("no root node");
            return;
        }
        Object before = root;
        if (moving) {
            print(before, out, "<!--earlier-->");
            Thread.sleep(300);
            forget(ui);
            Object now = call(ui, "getRootInActiveWindow");
            if (now != null) root = now;
        }
        print(root, out, "<!--now-->");
    }

    /** Nodes are cached for as long as the connection lives. Every read must ask the app again. */
    private static void forget(Object ui) {
        try {
            ui.getClass().getMethod("clearCache").invoke(ui);  // Android 14
            return;
        } catch (Exception older) {
            // below
        }
        try {
            Class<?> client = Class.forName("android.view.accessibility.AccessibilityInteractionClient");
            Object instance;
            try {
                instance = client.getMethod("getInstance").invoke(null);
            } catch (NoSuchMethodException newer) {
                instance = client.getMethod("getInstance", Class.forName("android.content.Context")).invoke(null, (Object) null);
            }
            try {
                client.getMethod("clearCache").invoke(instance);
            } catch (NoSuchMethodException newer) {
                client.getMethod("clearCache", int.class).invoke(instance, call(ui, "getConnectionId"));
            }
        } catch (Exception unknown) {
            // Then the events of the app keep the cache up to date, as in every UI test.
        }
    }

    private static int size(Object node) throws Exception {
        int count = (Integer) call(node, "getChildCount"), sum = 1;
        for (int i = 0; i < count && sum <= FEW; i++) {
            Object child = child(node, i);
            if (child != null) sum += size(child);
        }
        return sum;
    }

    /** A web page builds its tree only after somebody has asked for it. */
    private static boolean loading(Object node) throws Exception {
        int count = (Integer) call(node, "getChildCount");
        if (count == 0) return String.valueOf(call(node, "getClassName")).endsWith("WebView");
        for (int i = 0; i < count; i++) {
            Object child = child(node, i);
            if (child != null && loading(child)) return true;
        }
        return false;
    }

    private static void print(Object root, PrintStream out, String title) throws Exception {
        Object displays = Class.forName("android.hardware.display.DisplayManagerGlobal").getMethod("getInstance").invoke(null);
        Object display = displays.getClass().getMethod("getRealDisplay", int.class).invoke(displays, 0);
        Class<?> point = Class.forName("android.graphics.Point");
        Object size = point.getConstructor().newInstance();
        display.getClass().getMethod("getRealSize", point).invoke(display, size);
        Class.forName(CORE + "AccessibilityNodeInfoDumper").getMethod("dumpWindowToFile",
                Class.forName("android.view.accessibility.AccessibilityNodeInfo"), File.class, int.class, int.class, int.class)
                .invoke(null, root, FILE, call(display, "getRotation"), point.getField("x").get(size), point.getField("y").get(size));
        out.print("\n" + title);
        try (FileInputStream file = new FileInputStream(FILE)) {
            byte[] part = new byte[16384];
            for (int n; (n = file.read(part)) > 0; ) out.write(part, 0, n);
        }
    }

    private static Object child(Object node, int i) throws Exception {
        return node.getClass().getMethod("getChild", int.class).invoke(node, i);
    }

    private static Object call(Object target, String name) throws Exception {
        return target.getClass().getMethod(name).invoke(target);
    }
}
