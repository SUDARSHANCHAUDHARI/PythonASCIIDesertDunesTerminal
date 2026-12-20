# PythonASCIIDesertDunesTerminal

**Web version:** https://desertdunes.three.sudarshantechlabs.com

![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3](https://img.shields.io/badge/python-3-blue) ![Terminal](https://img.shields.io/badge/platform-terminal-lightgrey)

> Rolling sand dunes drawn in coloured ASCII letters right in your terminal. The wind blows plumes of sand off the crests, the air shimmers in the heat, and now and then a camel caravan walks across the sand.

PythonASCIIDesertDunesTerminal is the terminal version of the ASCII desert dunes. Four rows of long, overlapping dunes run back to the horizon, with lit windward slopes, sharp crests and steep slip faces in shadow that curve down each dune. Switch between day, sunset and night, and between calm, a breeze and a sandstorm. Click the sand for a gust of wind, or send a caravan of camels across the dunes. It is a single Python file with no dependencies, for anyone who wants a desert in a terminal window.

## Screenshots

![PythonASCIIDesertDunesTerminal screenshot 1](screenshots/screenshot-1.jpg)
![PythonASCIIDesertDunesTerminal screenshot 2](screenshots/screenshot-2.jpg)
![PythonASCIIDesertDunesTerminal screenshot 3](screenshots/screenshot-3.jpg)
![PythonASCIIDesertDunesTerminal screenshot 4](screenshots/screenshot-4.jpg)
![PythonASCIIDesertDunesTerminal screenshot 5](screenshots/screenshot-5.jpg)

## Overview

`desert_dunes.py` runs the same seeded simulation as the three.js twin, [ThreeJSASCIIDesertDunes](https://github.com/SUDARSHANCHAUDHARI/ThreeJSASCIIDesertDunes), ported line for line, so the dunes, the caravan, the stars and every grain of flying sand come out the same in both. It paints the desert with the same maths as the page's shader, one character per terminal cell, in 24-bit colour. The dunes do not move, so their day, sunset and night colours are worked out once per terminal size; each frame only blends them, adds the sun or moon, the haze and the moving things.

## Features

- **Dunes**: four overlapping rows from the horizon to the front, every dune its own width and height, with lit windward slopes, bright crests, shaded lee faces, darker troughs and wind ripples on the near rows. Far rows fade into the sky.
- **Time of day**: day (the default), sunset and night, blending smoothly from one to the next. By day the sun is high and drifts slowly; at sunset it is low and large in an orange sky; at night stars come out and the moon lights the sand blue.
- **Heat shimmer** near the horizon by day.
- **Wind** in three strengths: calm, a breeze (the default) and a sandstorm. The stronger the wind, the more sand blows off the crests and the more fine sand flies past. In a sandstorm a thick haze hides the far dunes.
- **Gusts**: click the sand for a burst of grains. Near the crests it lifts plumes of sand off them for a few seconds.
- **The caravan**: a guide with a lantern leads five camels on ropes, three with riders and two with loads. The first sets off after 6 to 12 seconds, then one every 40 to 60 seconds after the last has gone. Press `C` to send one now.
- Tufts of dry grass along the tops of the near dunes.
- A status line such as `desert dunes · day · breeze · caravan in 12 s · 93 grains in the air`.
- Follows the terminal size and starts the desert again on resize, down to a 40 × 16 minimum.
- A snapshot mode (`--at`) that prints one plain-text frame and exits, with the size settable through `COLUMNS` and `LINES`.

## Usage

```sh
git clone https://github.com/SUDARSHANCHAUDHARI/PythonASCIIDesertDunesTerminal.git
cd PythonASCIIDesertDunesTerminal
python3 desert_dunes.py
```

The desert fills the terminal and follows it when you resize the window. Shrink the terminal font (`Cmd -`) for more detail. Quit with `Q`, `Esc` or `Ctrl-C`; the terminal is restored on the way out.

## Keys

- Mouse click: a gust of wind where you click
- `T` day / sunset / night
- `W` calm / breeze / sandstorm
- `C` send a caravan
- `Space` pause and resume
- `R` restart the desert
- `Q` or `Esc` quit

## Options

- `--time {day,sunset,night}`: the starting time of day (default `day`).
- `--wind {calm,breeze,sandstorm}`: the starting wind (default `breeze`).
- `--at T` prints one plain-text frame (no colour codes) at `T` seconds and exits. Handy for a quick look or a test:

  ```sh
  python3 desert_dunes.py --at 20
  python3 desert_dunes.py --time night --wind sandstorm --at 20
  ```

- The frame size follows the terminal. Set `COLUMNS` and `LINES` to pick a size, for example `COLUMNS=100 LINES=34 python3 desert_dunes.py --at 20`. The smallest size is 40 × 16.

## Requirements

- Python 3, standard library only. Nothing to install.
- A terminal with truecolor (24-bit) support, such as iTerm2, Kitty, WezTerm or Windows Terminal.
- The keys and the mouse need a POSIX terminal (macOS or Linux). Elsewhere the desert plays without controls.

## How It Works

- **Simulation.** `make_sim`, `step_sim`, `poke` and `send_caravan` are a line-for-line port of the three.js page's simulation: the same mulberry32 generator, integer hash, value noise and dune ridges, the same constants, the same order of steps and random draws, and the same drawing code. The view is 60 units tall with the horizon at 30; a terminal cell is treated as twice as tall as it is wide, and the dunes keep their size, so a wider terminal shows more of them.
- **Static cells.** For each terminal size, `Canvas` works the ridges out once per column and then, for every cell, what the page's shader paints there by day, at sunset and at night: sky or sand, lit or shaded face, crest line, trough, contact shadow, ripples and fade into the sky. It also keeps how much wind haze the cell takes and whether it is sky.
- **Each frame.** `render()` blends each cell's three colours by the time-of-day weights, shifts rows near the horizon for the heat shimmer, adds the sun or moon on sky cells and the wind haze; then draws the stars, the dry grass, the caravan (by day with a darker rim so it stands out from the sand), the sand grains, the fine flying sand and the lantern's glow. Each cell's letter is picked by its brightest channel from ` .,:-~=+*vxo%#&W@`. At 160 × 48 a frame takes under 10 ms.
- **Timings.** The time of day fades over a few seconds; a gust lifts plumes for 3 seconds; the caravan walks at 2.2 units a second, the first after 6 to 12 seconds, then every 40 to 60.

## Tech Stack

- **Language**: Python 3, standard library only — no `pip install`, no `requirements.txt`
- **Rendering**: 24-bit ANSI escape codes, one character per terminal cell, chosen by brightness from ` .,:-~=+*vxo%#&W@`
- **Input**: `termios` and `tty` for cbreak-mode keys and SGR mouse reports, both optional — without them (Windows) the desert plays without controls
- **Maths**: hash, value noise, dune ridges, shading and drawing ported from the three.js twin's simulation and shader
- **Build**: none

## License

MIT © 2026 Sudarshan Kishor Chaudhari (SudarshanTechLabs) — see [LICENSE](LICENSE).

---

## About

I'm Sudarshan Kishor Chaudhari, a Senior Quality Engineer, Test Automation specialist, and AI systems builder based in Bangkok, Thailand.

I have 13+ years of experience in software quality engineering, working across SaaS, fintech, gaming, web, mobile, cloud, and digital signage platforms. My background combines hands-on test automation with QA leadership, test strategy, CI/CD, release quality, production investigation, and cross-platform validation.

Alongside my professional QA career, I run [SudarshanTechLabs](https://sudarshantechlabs.com/), my independent engineering and product lab where I design, build, test, and ship software across Android, web, AI, cybersecurity, developer tooling, and cross-platform applications.

### What I work on

- ⚙️ **Quality Engineering & Test Automation** — Playwright, Selenium, Cypress, Appium, API testing, automation frameworks, end-to-end testing, CI/CD, release gates, GitHub Actions, risk-based testing, and production validation
- 🤖 **AI Systems & Automation** — AI agents, multi-agent orchestration, MCP servers, AI-assisted QA, prompt tooling, developer workflows, automation systems, and Claude Code plugins
- 📱 **Mobile & Cross-Platform Applications** — Android applications built with Kotlin and Jetpack Compose, Google Play releases, automated build and publishing pipelines, and cross-platform development spanning iOS, web, Windows, and macOS
- 🌐 **Web Applications & Platforms** — Full-stack applications using Next.js, TypeScript, Firebase, Cloudflare, REST APIs, and modern web infrastructure
- 🛠️ **Developer Tooling & CLI Engineering** — Rust, Python, TypeScript, CLI utilities, multi-repository tooling, build automation, release tooling, and engineering productivity systems
- 🛡️ **Cybersecurity & Observability** — Threat detection, log analysis, security auditing, vulnerability assessment, monitoring, and security-focused developer tools
- 📺 **Digital Signage & Device Platforms** — Content validation, playback testing, device compatibility, production investigation, monitoring, and QA across diverse hardware and operating-system environments

My work sits at the intersection of quality engineering, automation, AI, and software development. I approach products with a QA mindset from the beginning: understanding failure modes, designing for testability, automating repetitive work, and building release confidence into the engineering process.

Through SudarshanTechLabs, I also build products and tools from idea to production, covering architecture, development, testing, CI/CD, release automation, monitoring, and ongoing maintenance.

🌐 [sudarshantechlabs.com](https://sudarshantechlabs.com/) · 💼 [LinkedIn](https://linkedin.com/in/sudarshan-chaudhari) · 🐙 [GitHub](https://github.com/SUDARSHANCHAUDHARI) · ✉️ [sunny.sudarshan@gmail.com](mailto:sunny.sudarshan@gmail.com)
