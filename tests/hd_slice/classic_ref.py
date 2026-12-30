"""Generate test-only includes from the checked-out Classic engine; compare stage-tagged RGB."""
import difflib
import re
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
src = here.parents[1] / "source"
tig = src / "first_party/tig/src"


def generate(out):
    art = (tig / "art.c").read_text()
    types = art[art.index("#define ART_ID_TYPE_SHIFT"):art.index("static int art_get_video_buffer")]
    for name in ("dword_5BEA18", "dword_5BEA28"):
        types += re.search(rf"^static int {name}\[4\] = \{{.*?^\}};", art, re.M | re.S)[0] + "\n"
    for path, names in [(tig / "video.c", ["TigVideoBuffer", "TigVideoState", "TigFadeState"]),
                        (tig / "window.c", ["TigWindow"])]:
        for name in names:
            types += re.search(rf"^typedef struct {name} \{{.*?^\}} {name};", path.read_text(), re.M | re.S)[0] + "\n"
    win_limit = re.search(r"^#define TIG_WINDOW_BUTTON_MAX .*", (tig / "window.c").read_text(), re.M)[0]
    (out / "classic_types.inc").write_text(win_limit + "\n" + types)
    ui = (src / "src/ui/modern_ui.c").read_text()
    start = ui.index("static float world_zoom_clamp(float zoom)\n{")
    sync = ui.index("static void world_zoom_sync(void)\n{", start)
    (out / "classic_zoom.inc").write_text(ui[start:ui.index("\n}", sync) + 2] + "\n")
    bodies = []
    for path, names in [
        (tig / "art.c", "tig_art_type tig_art_id_rotation_get tig_art_id_frame_get tig_art_id_frame_set tig_art_id_flags_get tig_art_id_palette_get tig_art_id_anim_get tig_art_anim_data art_frame_bound art_frame_get tig_art_frame_data sub_502FD0 art_stretch_span art_stretch_log art_blit sub_504790 tig_art_id_damaged_get tig_art_id_damaged_set tig_art_id_flags_set tig_art_id_palette_set tig_art_wall_id_p_piece_get tig_art_wall_id_p_piece_set tig_art_id_rotation_set tig_art_tile_id_flippable1_get tig_art_tile_id_flippable2_get tig_art_tile_id_flippable_get tig_art_item_id_disposition_get sub_505940 tig_art_blit"),
        (tig / "video.c", "tig_video_window_get tig_video_buffer_set_color_key tig_video_buffer_create tig_video_buffer_destroy tig_video_resize_logical tig_video_buffer_data tig_video_buffer_lock tig_video_buffer_lock_read tig_video_buffer_unlock tig_video_buffer_get_pixel_color tig_video_buffer_fill sub_520FB0 tig_video_buffer_blit tig_video_blit tig_video_fill tig_video_3d_begin_scene tig_video_3d_end_scene tig_video_apply_gamma tig_video_flip"),
        (tig / "window.c", "tig_window_handle_to_index tig_window_invalidate_rect tig_window_scroll sub_51D050 tig_window_display tig_window_vbid_get"),
        (src / "src/game/combat.c", "combat_consume_action_points"),
        (src / "src/game/object.c", "object_pick_at"), (src / "src/game/gamelib.c", "gamelib_draw_game gamelib_invalidate_rect gamelib_draw"), (src / "src/game/anim.c", "sub_42CC80")]:
        source = path.read_text()
        for name in names.split():
            # Project convention: definitions start at column 0; outer '}' is unindented.
            match = re.search(rf"^\w[\w *]* {name}\([^;{{}}]*\)\n\{{.*?^\}}", source, re.M | re.S)
            if not match:
                raise ValueError(f"{path}: missing definition {name}")
            bodies.append(match[0])
    (out / "classic_steps.inc").write_text("\n".join(bodies))


def tiny(rows):
    # Hand-worked, not derived from the generator or the saved run: 2x2 logical
    # at (2,1) overlaps wall/roof/actor; index 1 draws but is not a hit.
    data = {tuple(line.split()[:2]): line.split()[2:] for line in rows}
    def at(stage, x, y):
        return data[(stage, str(y))][x]
    samples = [at("W", x, y) for y in (1, 2) for x in (2, 3)]
    if samples != ["a04020", "2040a0", "404040", "60c0a0"]:
        raise ValueError(f"independent overlap control failed: {samples}")
    # Black alpha 128: dst * (255-128)/255, truncating channels. Adjacent
    # samples straddle the seam. Native cursor stays white above the fade.
    if [at("F", x, 0) for x in (5, 6)] != ["3f2f1f", "1f3f0f"] or at("F", 9, 6) != "ffffff":
        raise ValueError("independent fade/seam/cursor control failed")
    if [at("W", x, 3) for x in (1, 2, 3, 4)] != ["806040", "d08020", "d08020", "408020"]:
        raise ValueError("two-tile seam broke")
    if at("D0", 0, 3) != "802060" or at("W", 0, 3) != "806040":
        raise ValueError("intermediate window not distinguished from world")
    if [line for line in rows if line.startswith("A ")] != ["A 1 27 4"]:
        raise ValueError("missed, duplicate, or mistimed action marker")
    if [data[("P", str(i))] for i in range(5)] != [["15"], ["15"], ["27"], ["0"], ["0"]]:
        raise ValueError("overlap/empty/roof screen picks changed")


def check(exe):
    golden = (here / "classic_ref.txt").read_text().splitlines()
    tiny(golden)
    for fault, key, old, new in [(None,None,None,None)]*2 + [("pixel","F 0","3f2f1f","ffffff"),("pick","P 1","15","27")]:
        expected = list(golden)
        if fault:
            i, = (i for i,line in enumerate(golden) if line.startswith(key + " "))
            tag, row, value, *rest = golden[i].split()
            if value != old:
                raise ValueError(f"{key}: expected original value {old}, found {value}")
            expected[i] = " ".join((tag, row, new, *rest))
        args = [exe, fault] if fault else [exe]
        actual = subprocess.check_output(args, text=True, timeout=10).splitlines()
        if actual != expected:
            raise SystemExit("\n".join(difflib.unified_diff(expected, actual, lineterm="")))
    print("PASS: fresh Classic runs match W, D0, F, target and action records; both injected faults detected.")
    # Non-HD world-copy picture on the real flip (SKIP in HD builds).
    result = subprocess.run([exe, "worldcopy"], text=True, capture_output=True, timeout=60)
    if result.returncode or not result.stdout.startswith(("PASS:", "SKIP:")):
        raise SystemExit(f"worldcopy failed ({result.returncode}):\n{result.stdout}{result.stderr}")
    print(result.stdout.strip())


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--generate":
        generate(Path(sys.argv[2]))
    else:
        check(str(Path(sys.argv[1]).resolve()))
