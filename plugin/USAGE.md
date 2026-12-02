# Using Claude Bridge from a script

Copy `java/claudebridge/` into the script folder (the `/bridge-install <script>` command does
this). The script must be marked **Trusted** on its Scripter page: the bridge uses files and a
background thread.

## Use from a script

```java
import claudebridge.ClaudeBridge;

public class Main extends Script {
    private ClaudeBridge bridge;

    @Override public void onStart() {
        bridge = new ClaudeBridge("my-script", client, this::log)
            .noProgressTicks(200)               // no_progress incident after 200 ticks without progress()
            .state(() -> Map.of("step", currentStep));
    }

    @Override public void onLoop() {
        bridge.tick();                          // once per loop, never blocks
        // ... script work ...
        bridge.progress();                      // whenever the script gets somewhere
        // on a problem:
        // bridge.incident("failed", "could not find the NPC", null);
    }

    @Override public void onStop() {
        bridge.close();                         // writes a crash incident if error() was called
    }
}
```

Use `bridge.log(line)` to keep log lines for incidents, `bridge.error(throwable)` to record a
crash, and `bridge.dumpCache()` to build the cache index.

## PureApi dialogue supplier

```java
bridge.dialogue(() -> {
    if (!api.dialogue.isOpen()) return null;
    Map<String, Object> d = new LinkedHashMap<>();
    d.put("text", api.dialogue.getText());
    d.put("options", api.dialogue.getOptions());
    return d;
});
```

The supplier runs on the client thread; return null when no dialogue is open. Adapt the calls to
the dialogue methods your PureApi version has (see the Javadoc).
