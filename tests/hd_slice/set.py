"""Synthetic schema 1 set.json against the real parser. No store, part or game file."""
from hashlib import sha256
import json
from pathlib import Path
from signal import SIGABRT
import subprocess
import sys
import tempfile

probe = str(Path(sys.argv[1]).resolve())
LIMIT = 16 << 20  # of set.json, and today of one manifest

TREE, SIGN, ROCK, WALK = (
    "0ab98fa812b81022dac140260c7b38cbc1dec8db5614fc1fc7fa57797ff66427",
    "241fefbc323e6ce9172bb7cdf84189d245c686b3ee26dcb3794ce6b88ea7cf58",
    "8ef69baccc0ee02b15b7020f1476abb5bde3347e3b6ceb5084259ca10c3a6ff4",
    "ff69c51e9abc220d6909465d6d7fcc34509317b755e06278564fc6598f442efa")
PARTS = [(TREE, 915, False), (SIGN, 718, False), (ROCK, 521, True), (WALK, 7068, True)]
ARTS = [
    ("art/critter/syn-idle.art", WALK, "11e80b6aa24680b51e6b9f506e09a275982359e0a6bc109c506162d202f2f5a0"),
    ("art/critter/syn-walk.art", WALK, "59ac87a3491de10eea37b941d8a098301990b38d77ae248063afd862e6cc5acd"),
    ("art/scenery/syn-rock.art", ROCK, "bdcccf3eae6e9987d155a10911d4b8f12cfb00f4d131794bd2d4d28b7bf8b758"),
    ("art/scenery/syn-sign.art", SIGN, "a74bc4fd46ea35bcf19bff6958d40799149b632740bff0c5b90bcb8a9a5a68c4"),
    ("art/scenery/syn-tree.art", TREE, "9fec4c2adff4c3a6ff413e56ff30db621d51560f272756de030feee4bb79aad3")]


def document(parts=PARTS, arts=ARTS):
    return dict(schema=1, engine=dict(min=1, below=2),
                parts=[dict(id=i, manifest_bytes=n, starter=s) for i, n, s in parts],
                arts=[dict(path=p, part=i, source_sha256=h) for p, i, h in arts])


def encode(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode() + b"\n"


gold = encode(document())
assert sha256(gold).hexdigest() == "3840b4276383424b4171d506ec6c0a1b512b55c234206e433d59dd42a638c4a1"
ROW = 40 * len(ARTS) + 44 * len(PARTS) + sum(len(p) + 1 for p, _, _ in ARTS)
TABLE = "\n".join(
    [f"ok 4 5 {ROW}"]
    + [f"part {i} {n} {sum(a[1] == i for a in ARTS)} {int(s)}" for i, n, s in PARTS]
    + [f"art {p} {[q[0] for q in PARTS].index(i)} {h}" for p, i, h in ARTS]) + "\n"
count = 0

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp, "set.json")

    def run(data, *level):
        path.write_bytes(data)
        p = subprocess.run([probe, path, *map(str, level)], text=True, capture_output=True)
        assert p.returncode == 0 and not p.stderr, (p, data[:300])
        return p.stdout

    def expect(name, data, wanted, *level):
        global count
        count += 1
        got = run(data, *level)
        assert got == wanted if "\n" in wanted else got.split("\n")[0].startswith(wanted), (name, wanted, got[:200])

    def refuse(name, reason, change):
        doc = json.loads(gold)
        change(doc)
        expect(name, encode(doc), f"refused {reason}\n")

    def accept(name, change, wanted=TABLE):
        doc = json.loads(gold)
        change(doc)
        expect(name, encode(doc), wanted)

    part = lambda d, n=0: d["parts"][n]
    art = lambda d, n=0: d["arts"][n]

    # The same content in any spelling gives the same table.
    for _ in range(5):
        expect("golden", gold, TABLE)
    expect("other member order, indented", json.dumps(document(), indent=3).encode(), TABLE)
    expect("escaped ASCII", gold.replace(b'"arts"', b'"\\u0061rts"').replace(b"syn-idle", b"syn\\u002didle"), TABLE)

    # Reader level: min <= level < below.
    span = lambda low, high: encode(dict(document(), engine=dict(min=low, below=high)))
    for low, high, level, wanted in [
            (1, 2, 1, "ok"), (1, 3, 2, "ok"), (2, 3, 2, "ok"), (1, 2**63 - 1, 7, "ok"),
            (1, 2, 2, "refused set_engine"), (1, 2, 3, "refused set_engine"), (2, 3, 1, "refused set_engine"),
            (2**31, 2**40, 1, "refused set_engine"), (1, 2**32 + 1, 1, "ok"),
            (0, 2, 1, "refused set_invalid"), (-1, 2, 1, "refused set_invalid"),
            (1, 1, 1, "refused set_invalid"), (2, 1, 1, "refused set_invalid"),
            (1.0, 2, 1, "refused set_invalid"), (1, 2.0, 1, "refused set_invalid"),
            ("1", 2, 1, "refused set_invalid"), (1, "2", 1, "refused set_invalid"),
            (True, 2, 1, "refused set_invalid"), (1, None, 1, "refused set_invalid"),
            ("2.7.1", "3.0.0", 1, "refused set_invalid")]:
        expect((low, high, level), span(low, high), wanted, level)
    refuse("no engine", "set_invalid", lambda d: d.pop("engine"))
    refuse("engine list", "set_invalid", lambda d: d.update(engine=[1, 2]))
    refuse("no below", "set_invalid", lambda d: d["engine"].pop("below"))

    for value in (0, 2, -1, 1.0, "1", True, None, [1], 2**40 + 1):
        refuse(("schema", value), "set_schema", lambda d: d.update(schema=value))
    refuse("no schema", "set_schema", lambda d: d.pop("schema"))
    # A later schema is named as such, whatever else it changed.
    expect("schema 2 alone", b'{"schema":2}', "refused set_schema\n")

    for key in ("parts", "arts"):
        refuse((key, "absent"), "set_invalid", lambda d: d.pop(key))
        for value in ([], {}, None, "x", 1):
            refuse((key, value), "set_invalid", lambda d: d.update({key: value}))
        for value in ([], {}, None, "x", 1):
            refuse((key, "row", value), "set_invalid", lambda d: d[key].__setitem__(1, value))
        for member in list(json.loads(gold)[key][0]):
            refuse((key, member, "absent"), "set_invalid", lambda d: d[key][2].pop(member))
            for value in (None, [], {}, 1.5, "", "x"):
                refuse((key, member, value), "set_invalid", lambda d: d[key][2].update({member: value}))

    # Parts.
    hexes = lambda s: (s.upper(), s[:-1], s + "0", s[:-1] + "g", " " + s[1:], s[:-1] + "\u00e9")
    for value in hexes(TREE):
        refuse(("id", value), "set_invalid", lambda d: part(d).update(id=value))
    refuse("parts descending", "set_invalid", lambda d: d["parts"].reverse())
    refuse("last two parts swapped", "set_invalid", lambda d: d["parts"].insert(2, d["parts"].pop()))
    refuse("part twice", "set_invalid", lambda d: d["parts"].insert(0, dict(part(d))))
    for value in (0, 1, "true"):
        refuse(("starter", value), "set_invalid", lambda d: part(d).update(starter=value))
    for value in (0, -1, LIMIT + 1, 2**32 + 5, 2**63 - 1, 915.0, "915", True):
        refuse(("manifest_bytes", value), "set_invalid", lambda d: part(d).update(manifest_bytes=value))
    for value in (1, LIMIT):
        accept(("manifest_bytes", value), lambda d: part(d).update(manifest_bytes=value),
               TABLE.replace(f"{TREE} 915 ", f"{TREE} {value} "))

    # ART rows. The path rule is the v1 rule, with its 512 bytes.
    for value in hexes(WALK):
        refuse(("part", value), "set_invalid", lambda d: art(d).update(part=value))
        refuse(("source", value), "set_invalid", lambda d: art(d).update(source_sha256=value))
    for value in ("art/critter/SYN.art", "art/../a.art", "art//a.art", "/art/a.art", "a.art", "Art/a.art", "art/.art",
                  "art/a.ART", "art/a.png", "art/a.art/", "art/a b.art", "art/a\\b.art", "art/a.b/c.art",
                  "images/a.png", "art/\u00e9.art", "art/a.art\n", "./art/a.art"):
        refuse(("path", value), "set_invalid", lambda d: art(d).update(path=value))
    accept("dots in a file name", lambda d: art(d).update(path="art/a.b..c.art"),
           TABLE.replace("art/critter/syn-idle.art", "art/a.b..c.art").replace(f" {ROW}\n", f" {ROW - 10}\n"))
    for size in (260, 511, 512):  # TIG_MAX_PATH (260) is no rule of this file
        for long in ("art/" + "a" * (size - 8) + ".art", "art/" + ("a/" * size)[:size - 9] + "b.art"):
            assert len(long) == size
            accept((size, long[:9]), lambda d: art(d).update(path=long),
                   TABLE.replace("art/critter/syn-idle.art", long).replace(f" {ROW}\n", f" {ROW - 24 + size}\n"))
    for size in (513, 514, 1024, 70000):
        refuse(("path size", size), "set_invalid", lambda d: art(d).update(path="art/" + "a" * (size - 8) + ".art"))
    twins = ["art/" + "a" * 503 + c + ".art" for c in "ab"]  # equal up to byte 507
    accept("long twins", lambda d: (art(d).update(path=twins[0]), art(d, 1).update(path=twins[1])),
           TABLE.replace("art/critter/syn-idle.art", twins[0]).replace("art/critter/syn-walk.art", twins[1])
           .replace(f" {ROW}\n", f" {ROW + 2 * (512 - 24)}\n"))
    refuse("arts descending", "set_invalid", lambda d: d["arts"].reverse())
    refuse("last two arts swapped", "set_invalid", lambda d: d["arts"].insert(3, d["arts"].pop()))
    # Byte order, not locale order: '-' < '.' < '/' < '0' < '_' < 'a'.
    order = ["art/a-.art", "art/a.art", "art/a/x.art", "art/a0.art", "art/a_.art", "art/aa.art"]
    assert order == sorted(order)
    rows = [(p, TREE, "0" * 64) for p in order]
    expect("byte order", encode(document(PARTS[:1], rows)), "ok 1 6 ")
    for n in range(5):
        swapped = rows[:n] + [rows[n + 1], rows[n]] + rows[n + 2:]
        expect(("byte order", n), encode(document(PARTS[:1], swapped)), "refused set_invalid\n")
    refuse("path twice", "set_duplicate_path", lambda d: d["arts"].insert(0, dict(art(d))))
    refuse("path in two parts", "set_duplicate_path", lambda d: d["arts"].insert(0, dict(art(d), part=ROCK)))
    refuse("path with two sources", "set_conflicting_digest",
           lambda d: d["arts"].insert(0, dict(art(d), source_sha256="0" * 64)))

    # References both ways.
    for value in ("0" * 64, "f" * 64, TREE[:-1] + "8", WALK[:-1] + "b"):
        refuse(("unknown part", value), "set_part_mismatch", lambda d: art(d).update(part=value))
    for n in range(4):
        orphan = [a for a in ARTS if a[1] != PARTS[n][0]]
        expect(("part without a row", n), encode(document(PARTS, orphan)), "refused set_part_mismatch\n")
    refuse("position instead of an ID", "set_invalid", lambda d: art(d).update(part=3))

    # Unknown members are ignored at every level, whatever they hold.
    extra = {"parts ": 1, "Schema": 2, "": None, "deep": {"schema": 2, "a": [1.5, {"id": "x"}, "\u00e9\U0001f600"]}}
    accept("unknown members", lambda d: [o.update(extra) for o in (d, d["engine"], *d["parts"], *d["arts"])])
    nest = lambda n: gold.replace(b'"engine":', b'"x":' + b"[" * n + b"]" * n + b',"engine":', 1)
    # The library counts the root too: 2047 levels inside a member make 2048.
    expect("deepest unknown member", nest(2047), TABLE)
    expect("one level too deep", nest(2048), "refused set_invalid\n")
    long = gold.replace(b'"engine":', b'"x":"' + b"y" * 3000000 + b'","engine":', 1)
    expect("long unknown member", long, TABLE)
    # The parser judges the document as a whole before any member is ignored.
    unknown = lambda text: gold.replace(b'"engine":', b'"x":' + text + b',"engine":', 1)
    for text in (b"9223372036854775807", b"-9223372036854775808", b"1e308", b'"\\u0001"'):
        expect(("unknown member", text), unknown(text), TABLE)
    for text in (b"9223372036854775808", b"-9223372036854775809", b"1e999", b'"a\\u0000b"', b'{"a\\u0000b":1}'):
        expect(("unknown member", text), unknown(text), "refused set_invalid\n")

    # A repeated member refuses the set at every level, known or not, equal or not.
    for old, new in [(b'"schema":1', b'"schema":1,"schema":1'), (b'"engine":', b'"engine":{},"engine":'),
                     (b'"min":1', b'"min":1,"min":1'), (b'"starter":true', b'"starter":true,"starter":true'),
                     (b'"path":', b'"path":"x","path":'), (b'"arts":', b'"\\u0061rts":[],"arts":'),
                     (b'"schema":1', b'"schema":1,"z":1,"z":2'), (b'"min":1', b'"min":1,"z":1,"z":1'),
                     (b'"starter":true', b'"starter":true,"z":1,"z":1'), (b'"path":', b'"z":1,"z":1,"path":'),
                     (b'"schema":1', b'"schema":1,"z":{"y":[{"x":1,"x":1}]}')]:
        assert old in gold
        expect(("repeated", new), gold.replace(old, new, 1), "refused set_invalid\n")

    # Not one JSON object.
    for bad in (b"", b" ", b"\n", b"{", b"[]", b"[" + gold + b"]", b"null", b"1", b'"x"', gold + b"x", gold + gold, gold[:-2],
                gold[:700], b"\xef\xbb\xbf" + gold, gold.replace(b"syn-idle", b"syn\xffidle"), gold.replace(b":1", b":01", 1),
                gold.replace(b'"schema":1', b'"schema":1,', 1), b"'" + gold, gold.replace(b'"schema":1', b'"schema":1e999')):
        expect(("malformed", bad[:20]), bad, "refused set_")
    for at in (0, 1, 500, len(gold) - 1, len(gold)):
        expect(("NUL", at), gold[:at] + b"\0" + gold[at:], "refused set_invalid\n")
    # The library itself skips a NUL right after a number or a literal.
    for old in (b'"schema":1', b'"manifest_bytes":915', b'"starter":true', b'"starter":false'):
        assert old in gold
        expect(("NUL after", old), gold.replace(old, old + b"\0", 1), "refused set_invalid\n")
    expect("escaped NUL in a value", gold.replace(b"syn-idle.art", b"syn-idle.art\\u0000x"), "refused set_invalid\n")
    expect("escaped NUL in a key", gold.replace(b'"engine":', b'"engine\\u0000":1,"engine":'), "refused set_invalid\n")
    # Every truncation of a valid file is refused, and a sanitizer sees no read past it.
    for size in range(0, len(gold) - 1, 97):
        expect(("cut", size), gold[:size], "refused set_invalid\n")

    # The file limit, inclusive.
    expect("16 MiB", gold + b" " * (LIMIT - len(gold)), TABLE)
    expect("16 MiB and one byte", gold + b" " * (LIMIT + 1 - len(gold)), "refused set_invalid\n")

    # One token as long as the file limit allows, plain and spelled in escapes.
    room = LIMIT - len(unknown(b'""'))
    for body in (b"y" * room, b"\\n" * (room // 2) + b"y" * (room % 2)):
        filled = unknown(b'"' + body + b'"')
        assert len(filled) == LIMIT
        expect("longest token", filled, TABLE)

    # More rows than any small fixed table: no count limit besides the file size.
    ids = sorted(sha256(b"part %d" % n).hexdigest() for n in range(1500))
    many = [(f"art/n/{n:05}.art", ids[n % 1500], sha256(b"%d" % n).hexdigest()) for n in range(20000)]
    expect("many rows", encode(document([(i, 1, False) for i in ids], many)), "ok 1500 20000 ")

    # The helper that installs sets refuses what the game would refuse. Its own test reads the same cases.
    shared = json.loads(Path(__file__).resolve().parents[2].joinpath("tools/hd-media/testdata/sets.json").read_text(encoding="utf-8"))
    for case in shared["cases"]:
        assert case["old"] in shared["base"], case
        data = shared["base"].replace(case["old"], case["new"], 1).encode()
        expect(case["name"], data, "ok " if case["game"] else "refused ")

    # The guard around the JSON library.
    def guard(mode, data=gold):
        path.write_bytes(data)
        return subprocess.run([probe, mode, path], text=True, capture_output=True)

    def quiet(mode, data, wanted):
        p = guard(mode, data)
        assert p.returncode == 0 and p.stdout == wanted + "\n" and not p.stderr, (mode, p)

    # Every failed allocation is a shortage: no table, no leak, hooks restored,
    # with the default allocator and with another one.
    points = 0
    keyed = json.dumps(dict(manifest_bytes=0, **document())).encode()  # a token of 16 bytes comes first
    rows = encode(dict(document(), x=["z" * 300] * 40, y={str(n): n for n in range(100)}))
    for data in (gold, keyed, rows):
        p = guard("--faults", data)
        assert p.returncode == 0 and p.stdout.startswith("faults ") and not p.stderr, p
        points += int(p.stdout.split()[1])
    # The token buffer never asks for a larger block; a long array does.
    for data in (gold, keyed, long):
        quiet("--no-growth", data, "ok")
    quiet("--no-growth", rows, "set_no_memory")
    for data in (gold, keyed, rows, long, nest(2047)):
        quiet("--same", data, "same")
    # Final for the process, one line in the log, nothing parsed.
    for mode, why in (("--no-realloc", "the JSON allocator has no realloc"),
                      ("--layout", "the JSON library allocates in another order")):
        p = guard(mode)
        assert (p.returncode, p.stdout, p.stderr) == (0, "unavailable\n", f"HD: unavailable until restart: {why}\n"), p
    # Programming errors: an assertion, or without asserts a shortage and one line.
    asserts = subprocess.run([probe, "--asserts"], text=True, capture_output=True, check=True).stdout == "yes\n"
    for mode, why in (("--reenter", "during another parse"), ("--thread", "on another thread"),
                      ("--unopened", "before it was opened")):
        p = guard(mode)
        line = f"HD: JSON guard used {why}\n"
        if asserts:
            assert p.returncode == -SIGABRT and p.stderr.startswith(line) and "JSON guard misused" in p.stderr, p
        else:
            assert (p.returncode, p.stdout, p.stderr) == (0, "refused\n", line), p

print(f"PASS: {count} synthetic set.json cases, {points} injected allocation failures, misuse "
      + ("asserts" if asserts else "is refused"))
