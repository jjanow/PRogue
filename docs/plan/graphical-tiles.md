# Graphical tiles for PRogue

PRogue opens a graphical window by default (chunk 47; `--terminal` plays in curses). Both play the same runs
using the same keyboard controls, rules and save slots. All shipped graphical artwork was generated on u2.
The pilot established a 40 px default and 24 px compact option; the pilot's sample dungeon and review
images were removed in session 43 (git history has them). pygame-ce 2.5.8 was chosen for its CPython 3.10–3.15
wheels on Linux and Windows x86-64. Chunks 40 to 43 are complete (see [done.md](done.md)); the shipped tileset
is [tiles/default](../../tiles/default/README.md).

## 40. Share the map presentation rules

- Extract the player-facing map composition from `classes/renderer.py` into a display-independent view. Pass the
  viewport dimensions in cells, and share the camera rules for centering small maps and scrolling larger ones. Emit
  only the terrain, occupants and overlays the renderer is allowed to draw. Keep a glyph and display style for
  curses and for the graphical window's fallback.
- Use the world, town or dungeon context when resolving terrain. The same symbol can mean water or a fountain,
  a town gate or an up stair, and a mountain or a wall. Keep theme styling, doors and locks, stairs, and spent
  features legible. Compose terrain, found traps, seen items, visible townsfolk and monsters, the player, and finally
  targeting overlays in the current order. Preserve the current topmost glyph in curses.
- Preserve blank unexplored cells and dim remembered terrain, found traps and seen items. Resolve enemies through
  `targeting.enemy_seen`, and reuse the existing sleep and health cues and targeting path. Item art uses the same
  information the player can see, with generic category icons for the pilot. Any later appearance-specific art for
  unidentified items must use the current run's public appearance and identification state.
- Done when tests cover viewport edges, terrain collisions between map contexts, layer order, fog and invisibility,
  targeting, and identical presentation for items whose distinguishing properties are unknown. Taking a snapshot of
  the map view must leave the game state and seeded RNG untouched. Existing terminal render and input tests pass.

## 41. Pilot the window and the artwork together

The playable pilot and art review were removed in session 43 once the shipped tileset replaced them.

**Window.** Try a desktop Python backend such as pygame-ce. Confirm on Linux and Windows that it can open and resize
a window, draw transparent sprites with nearest-neighbor scaling, and handle arrows, keypad, modifiers, Tab and
Shift+Tab, Ctrl+B, Escape and Enter through the existing input handler. Use the shared map view, a text HUD and
message lines, and existing look and targeting controls. A temporary launcher or diagnostic glyphs are enough to
exercise the prototype. Check the backend against the project's supported Python versions before choosing it.

**Sample artwork.** Use a small sample that tests the range of the art. A floor and wall, a door, a player, a common
enemy and a floor item would cover repeated terrain, a gameplay marker and transparent sprites. For example, a Giant
Rat, a Skeleton and a potion could test how well different silhouettes hold up on light and dim terrain. Assemble the
sample into a dungeon view with a target cursor and a remembered area. Compare a couple of sizes at normal window
scale and in a larger review image. Pick the style, native grid size and palette from that comparison before committing
to production volume.

**Generation options.** An already-running LLM on u2 or u3 can emit constrained pixel grids or drawing instructions
that a deterministic converter turns into PNGs. For grids, give the model one character per palette color and one
for transparency. Reject rows of the wrong length or characters outside that palette before rasterizing. For image
generation, run `comfy/run.py pixel-sprite --host u2 --pixelize` from the `local-llm` checkout, adding a prompt and
seed for the candidate. Use `--host u3` when its image service is available. Terrain needs a repeat test because a
good isolated sprite can still produce obvious seams as a floor tile. On a single host the LLM and ComfyUI run at
different times. When the relevant services are available on separate hosts, draft or queue work on one and render
on the other. Skip busy hosts and leave service startup to the user.

**Done when** one generated sample is playable in the window and the owner has seen it at native scale. Record the
selected backend, a small style reference, the actual asset list for the first release, and the order for later art
batches. Keep experimenting only on the assets that still need a decision.

## 42. Make the graphical window a complete play option

Completed in `322b7e5`. See [verification in the completed chunk](done.md#chunk-42--make-the-window-a-complete-play-option).

- Expose `progue --graphics` with an optional installation extra. Carry forward
  the pilot's tile size selection and `--tileset` manifest override. Support the window from
  the existing launchers and installed entry point. Keep graphical imports at launch time and give a clear message
  for missing dependencies or a display that cannot open. Check both checkout and installed-wheel paths for resources.
- Reuse the existing screen selection, menu content and input actions inside the window. Put the current direct
  screen/input operations behind a small display interface, especially the calls in `Game.walk_to`,
  `rest_until_healed`, and the main loop. Share those action loops and game entry points. The display handles event
  polling, interruption, redraw, resize and text dimensions, so the menu page size matches the rows on screen. For the
  first release use text for menus, help, HUD and messages, with graphical tiles on the map.
- Cover new and quick-start runs, character creation, save and load, inventory, shops, settings, travel, look and
  spell targeting, level-up, messages and confirmations, rest, auto-explore, borg takeover, and death or victory.
  Close the window through the normal quit handling. Keep the existing crash-save path. Saves can be opened in either
  display and carry no graphical backend or asset IDs.
- Done when a player can complete the ordinary new-run and load-run flows from the graphical entry point. Automated
  tests cover input translation, resizing without a turn, menu sizing, interruptions during animated actions,
  and equivalence of turns and saves for a short seeded action sequence in both displays. Smoke-test a real window
  on Linux and Windows. Add headless tests for the graphical extra to the Linux, Windows and macOS platform matrix
  once the backend is chosen. Keep the default install and test run usable without the graphics extra. Document
  installation, controls and the curses launch in `README.md`.

## 43. Generate, validate and ship the tileset

Completed in `f4aaa64`. See [the completed chunk](done.md#chunk-43--generate-validate-and-ship-the-tileset).


- Turn the approved asset list into batches of a few related tiles. Each brief gives the asset key, relevant PRogue
  content, the approved reference, exact size, view angle, allowed palette, canvas and alignment, transparency or
  edge requirements, and what must be readable at normal scale. Review each batch as a contact sheet and on a map
  before accepting it. Regenerate rejected candidates using concrete feedback such as low silhouette contrast, clipped
  feet or visible joins between repeated floors.
- Keep the approved assets and versioned JSON manifest under a dedicated tileset directory. Build on the pilot's
  semantic keys, custom overrides and atlas support. Resolve specific IDs, such as `dungeon.door.locked`, to a
  category tile where available and then to the existing glyph. Key exact monster art through template identity,
  with a generic fallback for older or unrecognized monsters. Load and cache the final sprites once, and draw just
  the current viewport.
- Select release coverage using the pilot. The inventory should account for dungeon terrain and themes, overworld
  routes and sites, town terrain and services, known traps and features, player and townsfolk, monster families and
  any chosen individual monsters, and floor item categories. Give each of these an approved tile or a documented
  fallback. Use deterministic layout for any variations so cosmetic choices do not change the run RNG or saves.
- Record the generating host, LLM or image model, converter or workflow revision, prompt or input grid, seed where
  applicable, model/workflow license information, and output file for each accepted tile or batch. Package only the
  approved assets and their manifest with the game. Generation and post-processing are development tools, so a player
  needs neither a model host nor network access to display the tiles.
- Done when manifest checks cover IDs, file paths, dimensions, transparent sprites and required fallback chains. Review
  fog, targeting, terrain boundaries and critical silhouettes side by side in a dungeon, a town and the valley. Test
  an installed build from outside the checkout, open a save made in the other frontend, and check a deliberately
  missing asset falls back legibly. Run the full test suite and check strict Pyright diagnostics before release.
