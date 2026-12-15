using System.Text.Json;
using Umbra;

// Internal protocol. One private directory per ordered sequence; never a pack.
const string revision = "230e97970caef0ae50ee9d366e1fc4aba1b3ce1e";
if (args is ["self-test"]) {
    var a = Make(new(1, 1, -3, 5), [10, 20, 30, 255]);
    var b = Make(new(1, 1, -3, 5), [50, 60, 70, 255]);
    var shifted = Make(new(1, 1, -2, 5), [10, 20, 30, 255]);
    if (a.Hash == shifted.Hash) throw new InvalidDataException("different anchors collapsed");
    var reordered = Restore([a,b,a], [Double(b), Double(a)]);
    if (!reordered.Select(s => s.Pixels.Span[0]).SequenceEqual(new byte[] {10,50,10}))
        throw new InvalidDataException("ordinal mismatch");
    try {
        Restore([a,b], [Double(a)]);
        throw new Exception("incomplete accepted");
    } catch (InvalidDataException) {}
    Console.WriteLine("ordered duplicate expansion: PASS");
    return;
}
if (args.Length != 4) throw new ArgumentException("MODE DEVICE MODEL_DIR WORK_DIR");
var device = args[1] switch {
    "cpu" => UmbraDevice.Cpu,
    "cuda" => UmbraDevice.Gpu,
    _ => throw new ArgumentException("unknown device")
};
var work = args[3];
var specs = JsonSerializer.Deserialize<Spec[]>(File.ReadAllBytes(Path.Combine(work, "frames.json")))!;
var frames = specs.Select((s,i) => Make(s, File.ReadAllBytes(Path.Combine(work, $"{i}.in")))).ToArray();
var id = new UmbraSequenceId("input");
var sequence = new UmbraSequence(id, frames);
UmbraSprite[] results;
switch (args[0]) {
    case "vsr":
        using (var vsr = new UmbraVsrUpscaleModel(args[2], work, device))
            results = Restore(frames, vsr.Run([new UmbraSequenceGroup(id, [sequence])]));
        break;
    case "mosr":
        using (var mosr = new UmbraMosrUpscaleModel(args[2], device))
            results = Restore(frames, mosr.Run([sequence]));
        break;
    default: throw new ArgumentException("unknown mode");
}
for (int i = 0; i < results.Length; ++i)
    File.WriteAllBytes(Path.Combine(work, $"{i}.out"), results[i].Pixels.Span);
File.WriteAllText(Path.Combine(work, "completed"), revision);

static UmbraFrame Make(Spec s, byte[] rgba)
{
    if (rgba.Length != checked(s.W*s.H*4)) throw new InvalidDataException("RGBA size");
    var meta = new UmbraSpriteMetadata(s.W, s.H, s.W, s.H, -s.X, -s.Y, false);
    // Umbra collapses matching keys. The same pixels anchored differently
    // are distinct on the temporal canvas; equal held frames remain shared.
    byte[] key = [..BitConverter.GetBytes(s.X), ..BitConverter.GetBytes(s.Y), ..rgba];
    return new(UmbraSpriteHash.Create(s.W, s.H, key), new(meta, rgba));
}

static UmbraSprite[] Restore(UmbraFrame[] frames, IEnumerable<UmbraUpscaledFrame> generated)
{
    var unique = generated.ToDictionary(f => f.Hash, f => f.Sprite);
    if (unique.Count != frames.Select(f => f.Hash).Distinct().Count())
        throw new InvalidDataException("wrong distinct output count");
    return frames.Select(f => {
        var m = f.Sprite.Metadata;
        var expected = m with { PixelWidth = 2*m.Width, PixelHeight = 2*m.Height };
        if (!unique.TryGetValue(f.Hash, out var s) || s.Metadata != expected ||
            s.Pixels.Length != checked(expected.PixelWidth*expected.PixelHeight*4))
            throw new InvalidDataException("missing frame, conflicting anchor or not 2x RGBA");
        return s;
    }).ToArray();
}

static UmbraUpscaledFrame Double(UmbraFrame f) => new(f.Hash, new(
    f.Sprite.Metadata with { PixelWidth = 2, PixelHeight = 2 },
    Enumerable.Repeat(f.Sprite.Pixels.ToArray(), 4).SelectMany(x => x).ToArray()));

record Spec(int W, int H, int X, int Y);
