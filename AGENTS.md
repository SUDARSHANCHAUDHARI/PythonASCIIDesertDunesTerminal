# PythonASCIIDesertDunesTerminal Repository Instructions

## Scope

PythonASCIIDesertDunesTerminal is a single Python 3 script, `desert_dunes.py`, that draws rolling sand dunes in the terminal with 24-bit ANSI colour. It uses the standard library only and has no build step. Do not add third-party packages, a framework, a backend or analytics unless the project owner explicitly asks.

## Behavior contracts

- Standard library only. `termios` and `tty` are optional: without them (non-POSIX) the desert plays without keyboard or mouse controls.
- The simulation (from `TAU` down to `emit_dynamic`) is a line-for-line port of the `SIM-START` ... `SIM-END` block in the three.js page (`ThreeJSASCIIDesertDunes/index.html`): same constants, same mulberry32 `Rng`, same `hash2`, `vnoise` and `ridge`, same step order, the same order of random draws and the same emitters, so the same seed gives the same dunes, crests, stars, grains, caravan and sky in both. Keep the two in step.
- The view is `WORLD_H` = 60 units tall with y up from the bottom edge and the horizon at `HORIZON` = 30, and as wide as the terminal's shape allows; a terminal cell counts as twice as tall as it is wide. The dunes keep their size, so a wider terminal shows more of them. A resize starts the desert again.
- Dunes: four overlapping rows in `LAYERS`, far to near. `ridge(i, x)` puts each crest at `CREST` = 0.72 of its wave: a long windward slope that rolls over into a sharp brink, then a steep slip face; noise bends the spacing and picks each dune's height. `face_x(i, x, d)` gives the skyline point a face d units below it is shaded from, along a curve that changes from dune to dune. Crests are local high points of the ridge tables that no nearer row hides.
- Time of day: `day` (default), `sunset` or `night`; `sim.tod` eases toward it and `todW` gives three weights that add up to 1. `sky_bodies` gives the sun and the moon. Heat shimmer shows by day only.
- Wind: `calm`, `breeze` (default) or `sandstorm` (`WIND` = wind speed, haze, fine sand). Wind, haze and fine sand ease toward the mode; grains blow off the crests at a rate that grows with the wind.
- A left click is `poke`: `GUST_GRAINS` = 160 grains burst out at the click and for `GUST_T` = 3 s the crests within `GUST_R` = 16 units lift extra plumes.
- The caravan (a guide with a lantern and 5 camels on ropes, riders on 1, 3 and 5) walks along the top of row `CAR_LAYER` = 2 at 2.2 units a second. The first sets off after 6-12 s, then the next is due 40-60 s after one has gone. `C` sends one now unless one is already crossing.
- Rendering ports the page's dune shader. `Canvas` works out once per terminal size the ridges for each column and, for every cell, the colour the shader paints there by day, at sunset and at night, how much wind haze it takes and whether it is sky. The cell colours use `face_x`, as the shader does. Each frame blends the three colours by the time-of-day weights, shifts rows near the horizon by a whole cell for the heat shimmer, adds the sun or moon on sky cells and the wind haze, then draws layers 0 (stars), 1 (dry grass), 2 (the caravan; by day a little darker, with a darker rim on the cells around it, because sand-coloured camels are hard to pick out in a terminal), 3 (sand grains) and 4 (fine sand), both blended by the share of the cell they cover, and 5 (additive glow).
- The glyph comes from the brightest channel over the 17-glyph ramp ` .,:-~=+*vxo%#&W@`, the same rule as the ASCII koi pond.
- `--at T` runs the desert from 0 to T seconds in 1/30 s steps and prints one plain-text frame (no escape codes) plus the status line, sized to the terminal (`COLUMNS` and `LINES` win), and exits 0. `--time` and `--wind` set the start.
- The live view needs at least 40 × 16; below that it shows "Make the terminal at least 40x16." instead of drawing.
- On every exit (`Q`, `Esc`, Ctrl+C or an error) the terminal is restored: input mode, mouse reporting off, cursor shown, alternate screen left.
- Change the look only when the project owner asks, one part at a time.

## Verification

Byte-compile the script and print snapshots before committing:

```sh
python3 -m py_compile desert_dunes.py
COLUMNS=100 LINES=34 python3 desert_dunes.py --at 20                                 # exit 0: 33 rows of 100 characters, then "desert dunes · day · breeze · caravan crossing · N grains in the air ..."
COLUMNS=100 LINES=34 python3 desert_dunes.py --time night --wind sandstorm --at 20   # exit 0: "desert dunes · night · sandstorm · ..."
COLUMNS=30 LINES=10 python3 desert_dunes.py --at 1                                   # exit 0: "Make the terminal at least 40x16."
```

`py_compile` writes `__pycache__/`, which Git ignores. If the simulation changes, make the same change in the three.js page and compare the two: build `make_sim(aspect, seed, time, wind)` here and `makeSim(aspect, seed, time, wind)` there for a few aspects, seeds, times and winds, step both at 1/30 s with clicks near and away from the crests, a sent caravan and time and wind changes on the way, and compare the sky, wind, haze, crests, stars, grains, gusts, fine sand, caravan, the emitted points and the status text: the numbers must agree to about 1e-12 and the strings exactly.

A frame must render well under 100 ms at 160 × 48. The live view, colours, keys and mouse only show in a real terminal, so ask the owner to run `python3 desert_dunes.py` and confirm. Do not use screenshots or recordings unless the project owner explicitly authorizes that exact action in the current request.

## Repository safety

- Use `SUDARSHANCHAUDHARI <sunny.sudarshan@gmail.com>` for Git operations.
- Stage files explicitly; do not use `git add .`.
- Never commit `.env*`, credentials, private keys, host-local state, or generated caches.
- This repository is **public**: the project owner approved public visibility on 2026-12-05. Everything committed here is world-readable, so never add anything that should not be.
- Do not add GitHub Actions workflows.
