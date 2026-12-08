<p align="center">
  <img src="docs/media/batsy_icon.png" alt="Batsy icon" width="96" />
</p>

<h1 align="center">Batsy</h1>

<p align="center">
  <strong>An interactive pixel-art bat desktop companion for Wayland &amp; Hyprland — swooping across your screen, roosting on active windows, chasing your cursor, and adapting to your wallpaper.</strong>
</p>

<p align="center">
  <em>A solo hobby project · Proudly built with human-assisted coding.</em>
</p>

<p align="center">
  <a href="https://github.com/patthaturtle/batsy/releases/latest"><img src="https://img.shields.io/github/v/release/patthaturtle/batsy?color=f4bd67&label=Release&style=for-the-badge" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/Platform-Linux%20(Wayland%20%2F%20Hyprland)-4c7a52?style=for-the-badge" alt="Platform" />
  <img src="https://img.shields.io/badge/Python%203-GTK4%20%2F%20Layer--Shell-5e81ac?style=for-the-badge" alt="Python 3 GTK4" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-845e3c?style=for-the-badge" alt="MIT License" /></a>
</p>

<p align="center">
  <img src="docs/media/batsy_hero.gif" alt="Batsy swooping, roosting on a Hyprland window, and perching with hearts" width="720" />
</p>

Batsy lives natively on your Wayland desktop using **GTK4**, **Cairo**, and **`gtk4-layer-shell`** — zero focus stealing, crisp nearest-neighbor pixel art (`1x`–`4x`), smooth curved Bézier flight physics, and a built-in one-click self-updater.

---

## Behaviors

Switch between **6 modes** from the right-click menu or CLI — or drag Batsy anywhere on your screen:

| Preview | Behavior |
| :---: | :--- |
| <img src="docs/media/behavior_roost.gif" alt="Roosting upside down" width="220" /> | **Ceiling &amp; Window Roosting**<br/>Flies up to your top bar or active Hyprland window edge, folds his wings, breathes in his sleep with periodic ear twitches, and curiously **peeks open his eyes** when you hover over him. |
| <img src="docs/media/behavior_perch.gif" alt="Bottom edge perching" width="220" /> | **Ledge Perching &amp; Wall Clinging**<br/>Lands upright along the bottom edge (blinking, looking left &amp; right, and shuffling his wings) or clings sideways to the left and right monitor bezels. |
| <img src="docs/media/behavior_chase.gif" alt="Chasing the mouse cursor" width="220" /> | **Cursor Chase &amp; Periodic Moth Chase**<br/>Playfully orbits and flutters around your cursor in dedicated **Chase** mode — or set an automatic **Moth Chase** duration (`Off`, or `3s`–`30s`) during free roam. Pauses for 2 seconds when hovered so you can always grab or pet him. |
| <img src="docs/media/behavior_gargoyle.gif" alt="Stone gargoyle on screen lock" width="220" /> | **Hyperlock Stone Gargoyle**<br/>Turns into a frozen stone gargoyle statue whenever your screen locks (`hyprlock`, `swaylock`, `gtklock`, or `logind`), then bursts out in a puff of stone dust when you unlock. |

---

## Themes

<p align="center">
  <img src="docs/media/themes_showcase.png" alt="Batsy color themes: Wallpaper, Classic, Vampire, Ghost" width="720" />
</p>

- **Wallpaper (Dynamic):** Automatically tints both Batsy and his context menu from **Pywal**, **Matugen** (v1 &amp; v2), **Wallust**, **Ryoku**, a custom `BATSY_PALETTE_PATH`, or by **sampling your active wallpaper directly** (`swww`, `hyprpaper`, or `gsettings`) — no palette tool required!
- **Presets:** Includes **Classic**, **Vampire**, and **Ghost** themes with instant live switching.

---

## Features

- **Autonomous Free Roam with Tunable Timings:** Configure **Flight Duration** (`5s`–`2m`), **Perch Duration** (`15s`–`5m`), and **Moth Chase** (`Off`, `3s`–`30s`) right from Settings.
- **Active Window Roosting (Hyprland):** Hitches along smoothly as you move or resize your focused window.
- **Wrap-Up Bedtime Reminder:** Optional late-night cursor nudge after your chosen bedtime hour.
- **KDE Connect Support (Optional):** See phone connection &amp; battery status, ring your phone, push clipboard text, and view/reply to incoming phone notifications right beside Batsy.
- **One-Click Self-Updater:** Open **Settings → Check Update** to check GitHub Releases, automatically download &amp; install the latest version, and restart Batsy in place.

---

## Installation &amp; Quick Start

### 1. System Dependencies

- **Wayland** compositor with `wlr-layer-shell` (**Hyprland** recommended for cursor tracking &amp; window roosting)
- **Python 3.10+**, **GTK4**, **gtk4-layer-shell**
- Optional: `kdeconnect` (phone integration), `wl-clipboard` (Send Clip)

**Arch Linux:**
```bash
sudo pacman -S gtk4 gtk4-layer-shell python-gobject python-cairo python-pillow python-numpy
```

**Fedora:**
```bash
sudo dnf install gtk4 gtk4-layer-shell python3-gobject python3-cairo python3-pillow python3-numpy
```

**Ubuntu / Debian:**
```bash
sudo apt install libgtk-4-1 libgtk4-layer-shell0 python3-gi python3-gi-cairo python3-pil python3-numpy gir1.2-gtk-4.0 gir1.2-gtk4layershell-1.0
```

### 2. Install &amp; Run

```bash
git clone https://github.com/patthaturtle/batsy.git
cd batsy
./install.sh
batsy
```

To autostart Batsy in Hyprland (`~/.config/hypr/hyprland.conf`):
```ini
exec-once = batsy
```

---

## Controls &amp; CLI

### Mouse Controls
- **Left Click:** Pet Batsy (floating hearts &amp; happy squint) or wake him from roosting/perching.
- **Left Drag:** Pick Batsy up and drop him near any screen edge to roost, perch, or cling to the wall.
- **Hover:** Peek open a sleeping bat's eyes, or briefly pause him during Chase mode.
- **Right Click:** Open the context menu (Behavior Modes, Scale `1x`–`4x`, Themes, KDE Connect, and Settings).

### Command Line
```text
batsy                  Launch Batsy (or open menu at cursor if already running)
batsy --mode           List available behavior modes and current mode
batsy --mode <MODE>    Switch mode: roam | window | roost | perch | chase | stay
batsy --next-mode      Cycle to the next behavior mode
batsy --menu           Open Batsy's context menu at the cursor
batsy --pet            Pet Batsy
batsy --version        Show Batsy version
batsy --quit           Gracefully stop Batsy
```

Configuration is stored at `~/.config/batsy/config.json`.

---

## Running Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

---

## License &amp; Credits

- Licensed under the **MIT License** — see [LICENSE](LICENSE).
- Base pixel-bat sprite inspiration from the [CodeTap Pixel Bat Animation](https://codetap.org/project/pixel-bat-animation/live-preview), expanded with custom animations, themes, and Wayland/Hyprland behaviors.

---

## Support

I can't possibly guess why, but if you want you can give me for a coffee ☕

[![Support me on Ko-fi](https://img.shields.io/badge/Ko--fi-Buy%20me%20a%20coffee-FF5E5B?style=for-the-badge&logo=ko-fi&logoColor=white)](https://ko-fi.com/chelonian) — **[ko-fi.com/chelonian](https://ko-fi.com/chelonian)**
