"""Receipt rules for an app-owned, addressed X11 welcome diagnostic.

Pure classification only. This module cannot open a display or send input.
The caller must validate ownership separately; window properties are not a
credential. A private test fixture is not authorization for a device run.
"""

import subprocess

import deck_welcome_evidence as welcome

FIELDS = ("window", "escape_code", "count", "other_count", "last_ns",
          "last_window", "last_code", "last_state", "last_sent", "last_serial")
SYMBOLS = tuple("bench_x11_" + field for field in FIELDS)


def symbol_table(binary):
    """Check ten distinct aligned 8-byte symbols; never invoke the executable."""
    output = subprocess.check_output(["nm", "-S", "--defined-only", str(binary)], text=True, timeout=30)
    found = {}
    for line in output.splitlines():
        fields = line.split()
        if not fields or fields[-1] not in SYMBOLS:
            continue
        if len(fields) != 4 or fields[2] not in ("B", "D") or fields[-1] in found:
            raise ValueError(f"probe symbol is not unique data: {fields[-1]}")
        address, size = int(fields[0], 16), int(fields[1], 16)
        if not address or address % 8 or size != 8 or address in found.values():
            raise ValueError(f"probe symbol has wrong address or size: {fields[-1]}")
        found[fields[-1]] = address
    if set(found) != set(SYMBOLS):
        raise ValueError("the binary is missing X11 probe symbols")
    return found


def snapshot(row):
    probe = row.get("x11")
    if not isinstance(probe, dict) or set(probe) != set(FIELDS) or any(
            type(probe[k]) is not int or not 0 <= probe[k] < 2**64 for k in FIELDS):
        raise ValueError("missing or unstable X11 probe snapshot")
    return probe


def prepare(receipt, log, samples, *, owned, target, active, focus, raw_ns):
    """Gate one Escape pair; an identical XID in unrelated sessions is no proof."""
    baseline = welcome.prepare(receipt, log, samples)
    _, start, before, earlier, _ = baseline
    # owned must come from the verified private session, not an X property.
    if (type(owned) is not int or not 0 < owned < 2**32
            or any(type(value) is not int or value != owned for value in (target, active, focus))):
        raise ValueError("owned target and both X foci must match")
    if not before["raw_ns"] <= raw_ns < min(earlier, start + before["ping"] * welcome.MS) + welcome.FRESH:
        raise ValueError("stale X11 send boundary")
    probe = snapshot(before)
    if (before.get("x_active"), before.get("x_focus")) != (owned, owned):
        raise ValueError("observer baseline has no independent matching X foci")
    if probe["window"] != owned or not 0 < probe["escape_code"] <= 255 or any(
            probe[key] for key in FIELDS[2:]):
        raise ValueError("X11 target/code absent or probe was not clean before send")
    receipt.update(transport="addressed_x11_escape", target=owned, active=active, input_focus=focus,
                   probe_code=probe["escape_code"])
    return baseline


def observe(receipt, log, baseline, samples, *, deadline_raw_ns, rendered_raw_ns=None):
    """Correlate raw ingress with SDL enqueue, independent heartbeat and invite."""
    # Reuse the unchanged legacy classifier's timing, window, focus log and
    # completeness checks. Its 'received' means enqueue, not UI dispatch.
    welcome.observe(receipt, log, baseline, samples, deadline_raw_ns=deadline_raw_ns,
                    rendered_raw_ns=rendered_raw_ns)
    evidence = receipt["outcome"]
    alive = receipt.pop("alive_at_end", None)
    receipt["legacy_alive_at_end"] = alive
    receipt["outcome"] = "inconclusive"
    receipt.pop("ingress", None)
    receipt.pop("pings_after_ingress", None)
    if evidence == "inconclusive":
        return
    _, start, _, _, index = baseline
    end = rendered_raw_ns if rendered_raw_ns is not None else deadline_raw_ns
    send = receipt["send_raw_ns"] - start
    try:
        hit, pings = None, set()
        for row in samples[index:]:
            if row["raw_ns"] >= end:
                break
            p = snapshot(row)
            target, code = receipt["target"], receipt["probe_code"]
            if (row.get("x_active"), row.get("x_focus")) != (target, target):
                raise ValueError("lost or unknown X focus during diagnostic")
            if (p["window"], p["escape_code"]) != (target, code) or p["other_count"]:
                raise ValueError("target or keycode changed, or another window saw Escape")
            pings.add(row["ping"])
            if p["count"] == 0:
                if hit or any(p[key] for key in FIELDS[4:]):
                    raise ValueError("incoherent X11 observation")
                continue
            if (p["count"] != 1 or not send < p["last_ns"] <= row["raw_ns"] - start
                    or (p["last_window"], p["last_code"]) != (target, code) or p["last_sent"] != 1
                    or p["last_state"] != 0 or not p["last_serial"]):
                raise ValueError("unexpected, ambiguous or stale Escape ingress")
            if hit is not None and hit != p:
                raise ValueError("X11 snapshot changed after the single press")
            hit = p
        event = receipt.get("escape_sdl_ns")
        if event is not None and (hit is None or hit["last_ns"] > event):
            raise ValueError("SDL enqueue has no earlier matching X11 ingress")
        receipt["ingress"] = bool(hit)
        # A late ingress cannot borrow earlier heartbeat as proof of
        # subsequent pumping. It also cannot prove what the handler saw.
        if hit is not None:
            later = sum(ping * welcome.MS > hit["last_ns"] for ping in pings)
            receipt["pings_after_ingress"] = later
            if event is None and later < 2:
                raise ValueError("confirmed X11 ingress without SDL KEY_DOWN or two later distinct menu pings")
        if evidence == "loop_not_alive":
            receipt["outcome"] = "loop_not_alive"
        elif evidence == "received_dismissed" and alive:
            receipt["outcome"] = "dismissed"
        elif evidence == "received_not_dismissed":
            receipt["outcome"] = "enqueued_not_dismissed"
        elif evidence == "no_confirmed_receipt":
            receipt["outcome"] = "ingress_no_confirmed_enqueue" if hit else "addressed_not_observed"
        else:
            raise ValueError("no independent menu heartbeat after enqueue")
    except (KeyError, ValueError) as error:
        receipt["reason"] = str(error)


def read_probe(read, symbols):
    if not any(k.startswith("bench_x11_") for k in symbols):
        return {}
    if {k for k in symbols if k.startswith("bench_x11_")} != {
            "bench_x11_" + field for field in FIELDS}:
        raise ValueError("incomplete X11 probe symbol table")

    def snapshot():
        return {field: read("<Q", "bench_x11_" + field)[0] for field in FIELDS}

    first, second = snapshot(), snapshot()
    return {"x11": first if first == second else None}
