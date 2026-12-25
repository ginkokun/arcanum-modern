# A set of the real builder, for the tests of `textures.rs`

Invented art only: three parts that `tools/arc-hd/build.py` built and attested, two still
images (starter) and one animation of 32 images (rest). The starter marks are for the test only.
`set.json` was written by `tools/arc-hd/make_set.py`. The transfer files, named by a Part ID, and
`manifest.json`, the format 1 file list, were written by `tools/arc-hd/pack_parts.py`.

Made with `python3 -B tests/hd_slice/packed_set.py BUILDER OUT`. The helper downloads the transfer
files as opaque bytes and does not lay them out yet.
