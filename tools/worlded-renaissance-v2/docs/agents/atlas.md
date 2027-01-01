# Resolve a campaign landmark

From the repository root, start a JSONL session with the compiled executable.
Replace `GAME` with the game directory. On Linux and macOS, omit `.exe`.

```powershell
./target/release/worlded-renaissance-v2.exe --game GAME --campaign --jsonl
```

Send one request per line. Wait for the search response before choosing a destination.

```json
{"op":"list_landmarks","query":"#21"}
```

Check that `ok` is true and find the entry with `id` equal to `21` in
`result.results`. You can also use a place name as the search query.
If `result.next` is a number, pass it as `offset` with the same query to fetch
the next page. If several names match, compare their `west` and `south` sector
coordinates before choosing an ID.

Tarant has ID `21` in the base campaign. Use the ID returned by your search
and send the navigation request in the same session.

```json
{"op":"go_landmark","id":21}
```

Check `ok`, `result.landmark.id` and `result.center`. For Tarant, expect
**tile coordinates** `[62243, 65664]` (`x`, `y`) in `result.center`. The
**sector coordinates** are `[972, 1026]` (`west`, `south`). The landmark’s
`source` is `area` for an arrival tile or `worlded` for a sector center.

A standalone session moves its own view. A session connected with `--attach`
cannot switch maps, so open the outdoor map in the editor before attaching.
If a JSONL response contains `"ok": false`, check `error` before continuing.

In `--mcp` mode, call the `list_landmarks` and `go_landmark` tools with the
same arguments, omitting `op`. Check for errors before reading
`result.structuredContent`.
