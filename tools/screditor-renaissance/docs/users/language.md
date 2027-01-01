# Writing scripts and conversations in ScrEditor

Use this guide to create a reward, connect a conversation to a script and
inspect the compiled resources. The [operation tables](operations.md) list
every script event, condition and action. The [editor guide](../../README.md)
covers installation and opening a resource from WorldEd.

## Choose a document

| File | Edit with | Result |
| --- | --- | --- |
| `.wscript` | Structured source editor | A UTF-8 program that compiles to a native `.scr` |
| `.scr` | Native instruction editor | An engine script with a header and IF / THEN / ELSE rows |
| `.wdlg` | Dialogue editor | A UTF-8 JSON source that can refer to script labels |
| `.dlg` | Dialogue editor | A native conversation with numeric destinations |

Select **File → Open project folder…** for your working files and **Select
game folder…** for installed resources. Use **All**, **Project** or **Game**
in the library to choose where to look. Check the resource path before
editing an ID that exists in several places. Use **Save as…** to make a local
copy of an archived resource.

Keep the numeric file prefix unique within each resource type. A script and
its matching dialogue should share both number and file stem, for example
`49001_reward_keeper.wscript` and `49001_reward_keeper.wdlg`. Keep build
output outside the project. Build discovery walks subfolders, skips symbolic
links and `.git`, and compares stems without regard to case. A source takes
precedence over a native file of the same kind and stem. Duplicate sources
and ambiguous native-only copies cause a build error.

## Read a compiled script

Open a `.scr` and choose **Structured** beside **Native**. ScrEditor
reconstructs the current instructions. The left gutter gives native
instruction numbers. Click a
number or double-click a regular statement to edit that instruction in
**Native**. **Copy code** copies the displayed text without the gutter.

### Edit code and update references

1. Save any pending Native instruction edits. Choose **Edit code**.
2. Keep each `label row_N:` with its original instruction when moving code.
   Add new statements without a row label. Use **Ctrl+Space** to insert a
   call. To replace a referenced instruction, leave its label on the replacement.
3. Press **F7** to compile and review the planned files without writing.
   **F12** follows a single `dialog(...);` statement on the current line.
4. Save with **Ctrl+S** and review any linked files before confirming.
   For an archive resource, choose a loose SCR file in the project's `scr/`
   directory. Keep the same numeric prefix. Return to **Browse** or **Native**
   after saving or undoing your edits.

For example, inserting an action before an existing reward keeps the old
reward label on the line where dialogue replies should resume.

```wscript
label row_0: dialog(1);
do_nothing();
label row_1: global(1900) = 1;
label row_2: return;
```

If the reward moves from instruction 1 to 2, the matching dialogue target
changes from `-1` to `-2`. A positive target still identifies a dialogue
line. A zero target continues after the dialogue call. ScrEditor updates
local jumps and direct, delayed and scheduled script calls. Literal
self-call targets use the original numbering. When an object event can
enter a moved instruction, ScrEditor may add jumps at the beginning of
the script to preserve those entry points.

Open the full project and select the correct game module before moving
instructions. A standalone file search covers nearby scripts and dialogues.
Files outside that scope and events already stored in saved games cannot
be updated. Missing targets, ambiguous computed calls and conflicting edits
can block saving. Restore the target label or keep the original numbering.

ScrEditor preserves the native header, unused fields and unchanged rows.
After saving, the view is rebuilt from the compiled instructions. SCR files
cannot store comments, custom label names or the original loop structure.
Keep a `.wscript` source project when you need those details.

### Follow a dialogue call

Open script 1009 in the campaign. In **Native**, double-click
`dialog(3:1)` or select the action and use **Open dialogue · line 1** or
**F12**. In **Structured**, click the underlined `dialog(1);`. Both
open the matching dialogue at line ID 1. The native prefix `3` means a
constant numeric operand. The dialogue file number comes from the script.

In a `.wscript`, place the caret on the call and press **F12**. The source
must compile. Put different dialogue calls on separate lines. ScrEditor
prefers matching project sources, reuses open documents and clears the
dialogue search filter to reveal the line. A computed line opens the
dialogue with a runtime notice. Missing files and line IDs produce a
status message. Following a call never creates a new file.

## Create a chest that pays once

Choose **File → New structured script**. Save the following as
`49000_reward_chest.wscript` in a test project after checking that the number
is free. This example uses the **Use** event of an unlocked container.

```wscript
// Each chest keeps its own first-use counter.
if (counter(0) == 0) {
    counter(0) = 1;
    adjust_gold(player, 50);
}
return default;
```

1. Open **Properties…**. Set counter 0 to zero and choose **Apply**.
   Press **F7** and resolve any error at the reported line and column.
2. Open **Native listing**. Locate the counter check, the assignment, the
   gold adjustment and the return that allows normal chest behavior.
3. Save the source, then use **Export game resource…** to produce the SCR.
   For a project with several files, use **Build project…**.
4. Put the SCR in the editable module’s `scr/` directory. In WorldEd select
   the chest’s **Use** script, set ID `49000` and confirm the attachment.
   Verify the initial counter on the placed chest. Header changes do not
   automatically replace state on existing attachments.
5. Start a test. Open the chest twice. Check that the first visit adds 50
   gold, the second adds nothing and both open the chest. Try a second chest
   to verify that the two attachments keep separate counters.

If both chests must share one reward, reserve a project-wide flag and check
its uses first. A shared flag can affect unrelated quests if reused.

## Language essentials

Names start with an ASCII letter or underscore and can include digits.
Use decimal or hexadecimal integers, `//` comments and braces around blocks.
Terminate statements with a semicolon. The compiler accepts sources up to
1 MiB. Use **Ctrl+Space** to search and insert statements or calls.

| Form | Meaning |
| --- | --- |
| `let amount = 5;` | Bind a numeric local in the current block. The ten local slots also hold temporary results. |
| `counter(0)` through `counter(3)` | Four byte counters on this attachment. Keep values in 0–255. |
| `global(n)` | Shared numeric variable, index 0–1999. |
| `flag(n)` | Shared flag, index 0–3199. |
| `pc_var(player, n)`, `pc_flag(player, n)` | Value on the selected character, with a literal index from 0 to 65535. |
| `player`, `triggerer`, `self` or `attachee`, `current`, `extra` | Object references supplied by the event. Choose a focus that exists for this event. |
| `object(kind, index)` | Explicit native focus 0–23. Local object focus 11 accepts indexes 0–9. |
| `raw(type, value)` | Native numeric operand with a byte type and signed 32-bit value. Use for a known encoding. |

Use literal indexes in operand functions. A local stores a number. For an
object argument, pass a focus directly. In the native tables, use the full
name (`SAT_ADJUST_GOLD`) or its lowercase short form (`adjust_gold`).
Conditions belong in tests. Actions are statements.

- Arithmetic supports unary minus, addition, subtraction and multiplication.
  Division is unavailable in the original runtime. Assignment supports
  `=`, `+=`, `-=`, `*=`, `++` and `--`.
- Compare with `==`, `!=`, `<`, `<=`, `>` or `>=`. Combine conditions with
  `!`, `&&` and `||`. Logical evaluation short-circuits. Use parentheses
  to make the order clear.
- Branch with `if`, `else if` and `else`. Repeat with `while` or `for`.
  Use `continue;` to skip ahead and `break;` to exit the nearest loop.
  Bound loops so the game can return to event processing.
- `label reward:` marks a target. `goto reward;` jumps to it.
  Use named labels instead of native instruction numbers in source.
- `return;` skips the event’s default behavior. `return default;` runs it.
  Reaching the end of the source also skips the default.

For example, the following loop adds one coin for each completed step up to
three. The script runs the reward each time the event fires.

```wscript
let amount = 0;
for (let i = 0; i < 3; i++) {
    if (i >= counter(1)) {
        break;
    }
    amount += 1;
}
if (amount > 0) {
    adjust_gold(player, amount);
}
return default;
```

If compilation reports that no local slot is free, shorten variable lifetimes
or simplify a nested expression. A local name cannot shadow a live local,
an object alias or a Boolean constant.

### Read a value from the engine

Some actions write to an argument. For example, `get_hit_points` takes
a character followed by two writable numeric destinations. This handler
heals an injured player by one point before running the default behavior.

```wscript
let health = 0;
let maximum = 0;
get_hit_points(player, health, maximum);
if (health < maximum) {
    heal_hp(player, 1);
}
return default;
```

In the [action table](operations.md#actions), look for `out_current`
and `out_max`. Passing numeric constants in those positions would leave
the program without variables to read afterward.

## Connect a conversation to a reward

Open the [sample project](../../../../examples/scripts). The NPC script starts
a dialogue at line 1. Choosing the first reply resumes the script at
`reward`. Choosing the other reply ends the conversation.

```wscript
dialog(1);
return;

label reward:
if (counter(0) == 0) {
    counter(0) = 1;
    adjust_gold(player, 50);
}
return;
```

Choose **File → New dialogue**. Use **Add NPC line** first, then **Add response**
for each choice. Save the following structure under the matching `.wdlg` stem.

```json
{
  "format": "renaissance-dialogue-source",
  "version": 1,
  "lines": [
    ["1", "Your pay is ready.", "Your pay is ready.", "", "", "0", ""],
    ["2", "I will take it.", "", "1", "", "@reward", ""],
    ["3", "Later.", "", "1", "", "0", ""]
  ]
}
```

Each row contains seven strings in this order.

| Position | Field | How to fill it |
| --- | --- | --- |
| 1 | Line ID | A unique positive integer. Number replies after their NPC line and before the next NPC line. |
| 2 | Text | The displayed line or response. |
| 3 | Alternate text or gender | For an NPC, supply the alternate player text. For a response use the editor’s gender field, 0 or 1. |
| 4 | Intelligence | Leave empty for NPC speech. A response uses a nonzero number. |
| 5 | Condition | The native dialogue condition, or an empty string. |
| 6 | Destination | `0` ends the conversation. A positive ID jumps to NPC speech. A negative number resumes a script instruction. A source label such as `@reward` resolves during compilation. |
| 7 | Effect | The native dialogue effect, or an empty string. |

Native text must fit the game encoding. Avoid braces and NUL in fields.
The compiler sorts new dialogue records by ID. Keep at least one NPC line
and check warnings about replies without preceding speech or more than five
eligible responses.

Use **Find text or ID**, **Choose destination…** and **Go to line** to check
the branches. **Delete line** can leave incoming references, so validate again.
**Preview conversation** follows the dialogue structure. Check scripted
effects in a playtest.

Build both files together. The compiler resolves `@reward` to a negative
native instruction number. A label at instruction zero cannot be a dialogue
target because zero ends the conversation. Rebuild the dialogue if edits
move the label. Install the matching SCR and DLG in the test module’s
`scr/` and `dlg/` folders and attach the script to **Dialog** on an NPC.
Check both replies and repeat the reward branch.

## Edit native instructions and defaults

Use **New native script** or open an SCR. Select a row and one of its
**IF**, **THEN** and **ELSE** cells. Pick an operation and set its operands.
For example, select the gold adjustment action, choose the player focus
and supply a numeric amount. Check both outcomes of a condition.

**Add action** and **Add condition** insert rows. **Duplicate**, **Move up**,
**Move down** and **Delete** change row order. Check jump destinations
after rearranging code. Use **Undo** and **Redo** to correct an edit.

In **Properties…**, edit the description, local flags and four default
counters. Additional flags control trap type, automatic removal, death and
surrender speech, trigger radius and teleport triggers. Apply the settings
and export the native resource. Keep an existing matching SCR beside its
source when you need its header during a project build. The builder also
looks in the project’s `exports/scr/` directory.

## Build and verify from a terminal

Run from the repository root with ScrEditor on your path. Choose a fresh
output folder. Replace `OUT` with that path.

```sh
screditor-renaissance --validate examples/scripts/49000_reward_chest.wscript
screditor-renaissance --compile-project examples/scripts --output OUT
screditor-renaissance --validate OUT/scr/49000_reward_chest.scr
screditor-renaissance --validate OUT/scr/49001_reward_keeper.scr
screditor-renaissance --validate OUT/dlg/49001_reward_keeper.dlg
```

Use `--compile FILE.wscript --output FILE.scr` for a single script. An
existing destination supplies its header and is then replaced. Validating
a WDLG source alone checks its source structure. Build the project to catch
missing script labels and validate the resulting native dialogue. Read any
warnings even when the process exits successfully.

## Shortcut reference

| Action | Shortcut |
| --- | --- |
| New structured script, open file, close tab | **Ctrl+N**, **Ctrl+O**, **Ctrl+W** |
| Save, save as | **Ctrl+S**, **Ctrl+Shift+S** |
| Insert a statement or expression | **Ctrl+Space** |
| Validate, build project | **F7**, **Ctrl+F7** |
| Undo and redo native row edits | **Ctrl+Z**, **Ctrl+Y** |

Use **Command** for the primary modifier on macOS.
