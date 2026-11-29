# Tutorials

Hands-on, learn-by-doing walkthroughs. Each is a complete task from start to in-game result, with the honest
tier (byte-exact vs. stated) called out as you go.

- **[Set up OpenWrath on Windows from scratch (via WSL)](setup-windows-wsl.md)** — fresh Kane's Wrath install, no
  OpenWrath yet → a working toolchain that can extract the game's UI art, staying in the WSL terminal the whole time.
  Start here if you're on Windows. *Build + configure; zero-EA, read-only.*

- **[Author a mod on Windows (via WSL)](author-a-mod-on-wsl.md)** — build a gameplay mod in the WSL terminal
  (`mod new` → edit → `mod package`), install + `mod activate` it so the **native-Windows** game loads it from the
  right Documents path, and launch it on Windows. Honest about the one step only you can do (the in-game launch), with
  a human-validation checklist. *Build + install verified; in-game launch is the human step.*

- **[Edit a unit's texture in Blender](edit-a-unit-texture-in-blender.md)** — decode a model with its textures,
  repaint the skin in Blender, and get it rendering on your own retail 1.3 game (and switch it back off). The full
  import → edit → export → build → play loop. *Stated-tier, LOCAL-ONLY.*

- **[Extract the main-menu / multiplayer-menu UI assets](extract-ui-menu-assets.md)** — a bring-your-own recipe to
  pull the menu/shell textures (byte-exact DDS) and the `.apt/.const/.dat` layout files out of your own install, with
  an honest per-stream inventory + coverage. *Extraction only — ships zero EA content.*

More to come (build your first gameplay mod; change a unit's armor; repack a `.big`).
