# L2 Farm Helper on Microprocessor

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![NumPy](https://img.shields.io/badge/NumPy-013243?style=flat-square&logo=numpy&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-5C3EE8?style=flat-square&logo=opencv&logoColor=white)
![Qt](https://img.shields.io/badge/PySide6-41CD52?style=flat-square&logo=qt&logoColor=white)
![C](https://img.shields.io/badge/C-A8B9CC?style=flat-square&logo=c&logoColor=black)
![Raspberry Pi Pico](https://img.shields.io/badge/Raspberry%20Pi%20Pico-A22846?style=flat-square&logo=raspberrypi&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram%20Bot%20API-26A5E4?style=flat-square&logo=telegram&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-0078D6?style=flat-square&logo=windows&logoColor=white)

> [!IMPORTANT]
> **This is a public partial version of the project.**
> About half of the source modules — including **target selection and the combat rotation, skill/cooldown and buff recognition, event detectors, one of the work modes, the hardware input transport, the firmware device profiles, the main overlay window and all image samples / test fixtures** — are intentionally **not included**.
> The repository does **not** run as-is and is published only to present the project. The full source is kept private. If you are interested in the full version, contact me on Telegram: [@ambiexc](https://t.me/ambiexc).

### About

Farming helper for **Lineage 2** — **20 000+ lines** of Python and C, with four work modes.
The program looks at the screen the same way a player does: it captures the desktop, recognizes the game interface with computer vision and presses keys through an **external microcontroller** that the PC sees as an ordinary USB keyboard and mouse.

It is a helper, not a cheat: it does **not** modify the game client, read or write game memory, inject code, hook the game process or touch network packets.

* Transparent always-on-top overlay on top of the game
* Four work modes: melee farm, ranged farm, assist and one more **[HIDDEN]** mode
* Dozens of humanization heuristics (Bézier mouse paths, truncated Gaussian randomness for every timing, fatigue, micro-corrections)
* Detection of important events with **Telegram** notifications — death, private messages, captcha / unexpected windows, PvP and more
* Keyboard and mouse input from a **Raspberry Pi Pico** running custom firmware written in C

> [!NOTE]
> The software is **100% UNDETECTABLE**, but use it **at your own risk**: the main reason for bans is manual checks by the server administration — captcha, training dummies and other methods.

Tools: Python 3.14, NumPy, OpenCV, PySide6 (Qt 6), BetterCam (DXGI Desktop Duplication), Windows OCR, hidapi, Telegram Bot API, C, Raspberry Pi Pico SDK, TinyUSB, Nuitka.

---

### Features

#### Overlay and control

* Transparent always-on-top overlay menu; region frames are click-through and never take focus; the app's own windows are excluded from screen capture
* Region editor: every recognized area (HP/MP/CP bars, target window, skill panel, buff panel, chat, death dialog) is set in physical screen pixels, with optional colored frames, and saved automatically
* A hotkey hides / shows the menu; while the menu is open the routine is paused and **no input is sent**, screen capture keeps running
* Start / Stop, live status line, health checks on startup (capture, HID device, runtime) that close the app with an explanation instead of working in a broken state

#### Work modes

| Mode | What it does |
|---|---|
| **MD** | Melee farm: target search, combat rotation on the skill panel, auto-attack, movement while searching |
| **RD** | Ranged farm: the same cycle tuned for ranged classes, plus an optional emergency skill hotkey that fires below a chosen HP threshold |
| **Assist** | Party assist: every 1–2 seconds the helper takes the target of the chosen main assist through a configured screen area, reads the target name with OCR (confirmed on two frames) and attacks only when the main assist is fighting someone |
| **[HIDDEN]** | The fourth mode is not described in the public version |

Options on top of the modes:

* **NM** — stand-still farm: skills are used with Shift and the character never moves
* **Short** — faster target switching when the target does not change
* **SReset** — periodic anchor action followed by a short pause of all input
* **Auto attack** — auto-attack icon is found on the panel automatically, with a fallback hotkey
* **Strafe search** — when there is no target, the character walks back and forth with a balanced movement model instead of standing still

#### Combat routine

* Target selection by hotkey, confirmed by the target's HP bar (HSV color analysis); target death is confirmed on two different frames, never on one
* Rotation over the 8 leftmost skill panel slots: occupied slots are detected by their frame, skills on cooldown are detected by icon darkening compared to a "ready panel" snapshot
* A skill added to an empty slot is picked up automatically, without recalibration
* Auto-attack icon recognition by masked template matching
* A press counts as successful only when cooldown or damage is actually seen on screen; no damage for a random period → new target
* Two pressing styles — *Precise* and *Adrenaline* — randomly re-selected every few minutes
* **Auto-rebuff**: up to 24 buff slots are compared against the active buff bar; a missing buff is confirmed by voting across several different frames before the click

#### Events and Telegram notifications

| Event | Reaction |
|---|---|
| CP drops (possible PvP) | Notification, farm continues |
| New white chat / private message | Notification (white chat can be turned off) |
| Character death | STOP + notification, optional automatic return to village |
| Unexpected window (captcha, check dialog) | STOP + notification for manual check |

* Every event is confirmed over time to avoid false positives; each type has its own cooldown
* Notifications are asynchronous and never block the farm; system sound as an alternative
* Strict TLS verification for the Telegram API; bot tokens and URLs never get into logs

#### Humanization

* Mouse movement along randomized **Bézier curves** with varying curvature, speed, acceleration and deceleration
* All delays and key holds are drawn from a **truncated Gaussian distribution** within fixed bounds — no constant intervals
* Random target points inside a button or area (Gaussian, not uniform)
* Occasional small overshoot-and-correct movements
* **Fatigue**: the longer a session runs, the slower and longer the actions become
* Background mouse events between combat actions (camera turns, cursor moves, ground clicks) chosen by floating weights
* Movement model that keeps the character near the starting point while searching
* Combat actions always have priority: background events are cancelled the moment the farm needs input

#### Hardware input (Raspberry Pi Pico)

* Custom firmware in C on Pico SDK + TinyUSB: composite USB keyboard + mouse
* Command protocol with acknowledgements; 6-key rollover keyboard state
* Hardware watchdog: if the PC stops talking to the board, all keys and buttons are released
* Python side: verified device discovery, thread-safe transport, write rate limiting, lazy open / idle close, cancellable actions and a global stop latch
* Unit tests for the firmware logic run on the PC with hardware stubs

#### Engineering

* Screen capture isolated in a separate process with timeouts and automatic recovery
* "Fail closed" everywhere: stale frame, changed settings or missing region → no input
* Separate threads for vision, buff recognition, events and input, with explicit priorities
* Portable Windows build with Nuitka
* ~70 unittest modules plus C tests for the firmware

---

### Project structure

```
vision/          screen capture (DXGI), regions, analysis worker
routine/         farm routine: target, rotation, modes, timings
mouse_events/    background mouse events and their scheduler
hid_controller/  humanization policies, fatigue, input safety
event_monitor/   event confirmation engine and Telegram notifications
ui/              overlay, region editor, health checks
firmware/        Raspberry Pi Pico firmware (C, TinyUSB)
tests/           unit tests
```

---

### Public partial version

**Not included:**

| Part | Files |
|---|---|
| Target selection and combat rotation | `routine/zone.py`, `routine/sequence.py`, `routine/refresh.py`, `routine/sreset.py` |
| Settings, vision worker, image analysis, skill panel and buff recognition | `vision/config.py`, `vision/worker.py`, `vision/analyzer.py`, `vision/triggers.py`, `vision/markers.py`, `vision/marker_worker.py`, `vision/name_worker.py`, `vision/native_ocr.py` |
| Background mouse events | `mouse_events/scheduler.py`, `mouse_events/consumer.py`, `mouse_events/camera.py`, `mouse_events/adhd_strafe.py`, `mouse_events/ground_click.py` |
| Hardware input transport | `hid_controller/controller.py`, `hid_controller/protocol.py`, `hid_controller/devices.py`, `hid_controller/demo.py` |
| Event detectors and recovery | `event_monitor/detectors.py`, `event_monitor/service.py`, `event_monitor/recovery.py` |
| **[HIDDEN]** mode | the whole package |
| Main overlay window and region editor | `ui/overlay.py`, `ui/roi_editor.py` |
| Firmware device profiles and build scripts | `firmware/profiles/`, `firmware/*.ps1`, `hardware/` |
| Settings migration, diagnostics, release build | `config_compat.py`, `runtime_strings.py`, `log_records.py`, `self_check.py`, `release_checks.py`, `packaging/`, `tools/` |
| Image samples, test fixtures and most tests | `*/assets/`, `tests/fixtures/`, ~55 test modules |
| Internal documentation | module READMEs |
