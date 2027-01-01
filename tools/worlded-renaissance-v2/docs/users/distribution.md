# Sharing your work

What did you build in WorldEd?

| Project | What to share |
| --- | --- |
| [A change to the Arcanum campaign](#campaign-change) | A mod ZIP for players, a source folder for a Renaissance pull request, or both |
| [A standalone adventure](#custom-module) | One `.dat` file that players can start as a separate module |
| [A house sold by Edwin Harrow](#edwin-harrow-property) | A house scene and a catalog entry for the shared housing project |

**Already have a mod ZIP?** Go straight to [Install a campaign mod](#install-a-campaign-mod).

## Campaign change

The chest from the [campaign exercise](scenarios.md#create-a-campaign-mod) can reach players in two ways. Send them a ZIP to install themselves, or submit the source files for review in a pull request (PR). **One export supports both.** You can share the ZIP without opening a PR.

### Export the change from WorldEd

If you already exported the chest, [prepare the files](#prepare-the-zip-and-review-files). Otherwise, open the extracted Windows editor ZIP or your Renaissance source folder. Create an empty `OUT` folder next to `tools/`, outside the installed game.

1. Open **Arcanum campaign**. Press **Ctrl+S** and open **Activity → Changes**. For this example, check only the added chest. Use **Compare** to confirm its location.
2. Choose **Export selected…**. Browse to `OUT`, enter `willow.cache` as the new folder name and confirm the summary. WorldEd creates that folder.
3. Open `OUT/willow.cache/`. You should see `manifest.json`, `runtime.rwp` and, for the chest, an `objects/` folder. Keep them together. The original campaign map stays intact.

The folder name becomes the package ID. Choose a unique lowercase ID for your own project and use it wherever you see `willow.cache`. WorldEd exports revision 1.

### Prepare the ZIP and review files

Open a terminal in the folder containing both `tools/` and `OUT/`. Run each command separately with Python 3. Use `py` or `python3` in place of `python` if needed.

**Check the export.** Continue when you see `Valid: willow.cache revision 1`.

```sh
python tools/world-updates/package.py check OUT/willow.cache
```

**Create both outputs.** This command rebuilds the package and compares it with your export. It creates `OUT/ready/`. If that folder already exists, choose a new name.

```sh
python tools/world-updates/package.py prepare OUT/willow.cache OUT/ready
```

Open `OUT/ready/` and choose the result you need.

| Your goal | What to take from `OUT/ready/` |
| --- | --- |
| [Send the mod to players](#share-the-zip) | `willow.cache-r1.zip` |
| [Propose the change to Renaissance](#pull-request) | The `willow.cache/` folder inside `contribution/resources/world-updates/` |

The command creates local files. You decide when to publish them.

### Share the ZIP

[Install the ZIP](#install-a-campaign-mod) in a clean test installation first. Try a new character and a copy of an existing save. Visit the chest, change its contents, save, reload and return. Check that the chest appears once and keeps its inventory.

Send players **`willow.cache-r1.zip`** along with the installation steps below. Tell them where to find the chest, which other mods they need and which Renaissance version you tested. Keep a copy of every published revision.

### Install a campaign mod

**Before installing**, close the game and keep a copy of your save. Use trusted mods only. A save can depend on the exact update you install. [Read about save recovery](../../../../docs/world-updates.md#what-happens-to-a-saved-game) before removing or replacing a package.

1. Extract the ZIP into a temporary folder. Open the extracted `willow.cache/` folder and check that it contains both `manifest.json` and `runtime.rwp`. This is the **package folder**.
2. Find your Renaissance installation. The folder containing `arcanum1.dat` or `modules/` is the **game folder**.
3. Extract the [Windows editor ZIP](https://github.com/adraenor/arcanum-modern/releases) if needed. Open a terminal in the extracted folder containing `tools/` or the matching Renaissance source folder. Both methods below require Python 3. Choose one.

**Graphical installer.** If your Python installation includes Tk, run the following command.

```sh
python tools/world-updates/package_gui.py
```

Open **Installation**, select **Package folder** and **Game folder**, then click **Run preflight**. Check the ID, revision and destination. If they match, select **I confirm this installation** and click **Install package**.

**Terminal alternative.** This example assumes you extracted the ZIP into `OUT/unpacked/`. Replace `TEST_GAME` with the full path to the game folder, keeping the quotes.

```sh
python tools/world-updates/package.py check OUT/unpacked/willow.cache
python tools/world-updates/package.py install OUT/unpacked/willow.cache "TEST_GAME"
```

Restart Renaissance and visit the affected area in the **Arcanum campaign**. The installer places the package under `ArcanumModern/world-updates/` and updates `index.mes`. A manual installation takes priority over a bundled revision with the same ID.

If the change is missing, check the module’s `Save/WorldUpdates/updates.log`. A sector can stay pending until you visit it. A conditional change leaves conflicting player data intact.

### Pull request

A pull request asks the Renaissance team to review your change for inclusion in the project. Start with the [prepared files](#prepare-the-zip-and-review-files) and a working branch of the Renaissance repository.

1. Open `OUT/ready/contribution/resources/world-updates/`. Copy the whole `willow.cache/` folder into `resources/world-updates/` on your branch.
2. Check that `resources/world-updates/willow.cache/manifest.json` exists alongside the declared resources. Review the operation IDs and the conditions for applying each change. Include only assets you can redistribute.
3. Rebuild the proposed files into a fresh `OUT/rebuilt/` folder and run the checks below.

```sh
python tools/world-updates/package.py compile resources/world-updates/willow.cache/manifest.json OUT/rebuilt
python tools/world-updates/package.py check OUT/rebuilt
python tests/test_world_updates.py
```

Commit the package source folder. Leave out the ZIP, `runtime.rwp`, registries, saves and game archives. Keep editable script sources separate and document their build commands.

Push your branch and open a pull request. Describe the map and coordinates, what players should find, dependencies and what you tested with both a new character and an existing save. The project checks the submitted resources and compiles the update for the native reader. Shipping it by default also requires the release team to package the update and register it in `bundled.mes`.

**Publishing a later revision?** Keep the same package ID and preserve all published operations and resources. Add new operations at a higher revision. Replacing the contents of revision 1 can prevent existing saves from loading.

## Custom module

For a [standalone adventure](scenarios.md#create-a-standalone-adventure), send players **one module DAT**. Here the module is called `WillowTrail`.

1. Register the start map, set a walkable starting position and save. Keep editable scripts, build files and private notes outside the module. The packer combines loose resources with entries from the installed module DAT.
2. Choose **File → Pack saved module** when available, or switch modules and accept the packing prompt. Look for `modules/WillowTrail.dat` in the working game folder.
3. To export a separate verified copy, open PowerShell in the extracted editor folder. Replace `GAME` with the working game folder and `OUT` with an existing folder outside the game. The destination DAT must be new.

```powershell
.\worlded-renaissance-v2.exe --game "GAME" --module WillowTrail --output-root "OUT" export module
```

Copy `WillowTrail.dat` to a clean test installation’s `modules/` folder. Start **WillowTrail** with a new character. Check the spawn point, inventory, scripts and travel between maps. A loose `modules/WillowTrail/` folder can hide missing files during this test.

**For players**, send the tested `WillowTrail.dat`. Ask them to copy it into `modules/` and start **WillowTrail**.

## Edwin Harrow property

A house sold by Edwin Harrow needs an entry in his list of offers. The shared housing builder generates the seller dialogue, descriptions and property updates together. A standalone `housing.*` package cannot add the offer.

1. Follow the [house exercise](scenarios.md#build-a-house-for-sale) using the latest `resources/house/catalog.json`. In **Price, keys and guards…**, choose a language under **Test purchase** to check the sale on the plot.
2. Choose **Export for review…** and name a new folder, for example `OUT/lodge/`. Open `OUT/lodge/resources/house/`.
3. On a working branch, copy the entire `willow_lodge/` scene into `resources/house/`. Compare the exported `catalog.json` with the current one and merge only the new entry. Preserve the existing properties, slots, keys and package IDs.
4. From the repository root, build and test the combined catalog.

```sh
python tools/house/build-content.py --output OUT/housing
python tests/test_house_catalog.py
```

Open a pull request with **`resources/house/willow_lodge/`** and **the change to `resources/house/catalog.json`**. Include the plot location, price and results of the [purchase checks](../../../../docs/housing.md#test-before-distribution).

See the [housing guide](../../../../docs/housing.md) and [package format](../../../world-updates/FORMAT.md) for runtime details.
