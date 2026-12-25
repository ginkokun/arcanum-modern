# A set of the real builder, for the tests of `textures.rs`

Invented art only. `set.json` was written by `tools/arc-hd/make_set.py` at `4905dc22`
from three parts that `tools/arc-hd/build.py` built and attested: two still images
(starter) and one animation of 32 images (rest). The starter marks are for the test only.

`manifest.json` is the format 1 file list. The files named by a Part ID are stand-ins
for the transfer files: the part's manifest followed by its images. The packing of a
part is not decided yet, and the helper treats these files as opaque bytes.
