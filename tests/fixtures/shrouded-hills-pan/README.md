# Shrouded Hills Classic pan start

This procedure creates a private starting save for the Steam Deck Classic pan benchmark. The control load used fork commit `b1b75c4f7d26c9b687de3d47d10c59eeef895cfe` and an engine with SHA-256 `c06d9340d18ee427790f5cf3759d0b72707165e34f7f3f790086be530ab57455`.

1. In a disposable layer over the isolated test install, start a new private profile and choose the pre-generated Merwin Tumblebrook character. Set Classic and Free camera, with logical 1720×720 on the 3440×1440 output.
2. At the crash site, let Virgil join and follow the southeast path past the shrine and the encounter. Once world travel is available, choose Shrouded Hills on the world map and follow the plotted route.
3. At the central street by the well, leave the party stationary with the normal HUD visible. Save a new slot. Load it in a fresh process. If the camera recenters, save a separate slot from that settled view. In a fresh process, load a working copy of the second slot and check the same character position, camera origin and HUD.
4. Keep the four slot files in a private reference directory. Record SHA-256 checksums for every file. For each run, make a fresh writable copy in the disposable profile's Arcanum save directory, normally `modules/Arcanum/Save/`. Keep the slot filenames together.

## Reuse the local reference on Steam Deck

The verified private fixture is staged at `~/Arcanum-test-fixtures/shrouded-hills-pan/`. If that directory is missing on another Deck, create a reference using the procedure above and record its own manifest. Make a fresh writable copy for each run:

```sh
cd ~/Arcanum-test-fixtures/shrouded-hills-pan
sha256sum -c SHA256SUMS || exit 1
run_dir=$(mktemp -d)
cp -R modules "$run_dir/"
chmod -R u+rwX "$run_dir/modules"
```

Set `$run_dir/modules` as the save root of the disposable test profile. The reference stays read-only.

The reference in MRV-736 attachment 317 has a local SHA-256 manifest digest of `5644c3a1afe4f092f05dd1c4036e839162f360f365ecf0fbf7701d375297b768`. Recreated saves can differ byte-for-byte as game time and generated object state vary. The pan calibration remains **INCONCLUSIVE**.

## Publication check

The BMP contains an in-game preview. The v25 GSI records slot information and references the portrait by ID. The TFAI index described 34 files in the TFAF payload, including engine/UI state, map-object changes, town-map state and the world-update ledger. The provenance of every nested map-object field could not be established.

A fresh isolated launch with only the GSI/TFAI/TFAF files showed the slot but could not load it through the standard menu. At the pinned revision, `gamelib_saveinfo_load()` requires the associated BMP before it reads the slot metadata. The private four-file control from attachment 317 loaded successfully. This directory contains the reproduction procedure and reference digest. The save, preview, game resources, and test logs are excluded.
