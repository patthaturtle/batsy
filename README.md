# 🦇 Batsy

An interactive pixel bat desktop companion for **Wayland** and **Hyprland**, built with Python, GTK4, Cairo, and `gtk4-layer-shell`.

Inspired by the [CodeTap Pixel Bat Animation](https://codetap.org/project/pixel-bat-animation/live-preview), Batsy swoops across your desktop on curved Bézier paths, roosts upside down under your top bar or active windows, clings to screen edges, playfully chases your cursor, turns into a stone gargoyle when your screen locks, and optionally integrates with KDE Connect.

---

## ✨ Features

- **Autonomous Bat Behaviors**:
  - **Roam**: Swoops across the screen for your configured **Flight Duration**, then lands to rest for your configured **Perch Duration**.
  - **Window**: Roosts upside down on the top edge of your focused Hyprland window and follows it as you move or resize it.
  - **Roost**: Hangs upside down along your top bar.
  - **Perch**: Sits upright along the bottom screen edge, blinking and looking around.
  - **Chase**: Orbits and playfully flutters around your mouse cursor (pauses for 2 seconds when hovered so you can click or grab him).
  - **Stay Put**: Stays right where you place him.
- **Interactive Controls**:
  - **Left Click**: Pet Batsy (hearts + happy expression) or wake him from resting.
  - **Drag & Drop**: Pick Batsy up and drop him near any screen edge to roost, perch, or cling to the wall.
  - **Hover**: Move your cursor over a sleeping bat to make him peek open his eyes.
  - **Right Click**: Open the context menu for modes, scale (`1x`–`4x`), themes, KDE Connect, and Settings.
- **Settings & Sentries**:
  - **Wrap-Up Reminder**: Optional late-night bedtime nudge near your cursor.
  - **Roaming & Timings**: Configurable **Perch Duration**, **Flight Duration**, and **Moth Chase** (`Off` or `3s`–`30s`).
  - **Hyperlock Statue**: Turns into a stone gargoyle when your screen is locked (`hyprlock`, `swaylock`, `gtklock`, or `logind`).
  - **Roost on Windows**: Allow Batsy to land on active Hyprland windows during free roam.
  - **KDE Connect Support** (optional): View phone status/battery, ring your phone, send clipboard text, and reply to incoming notifications directly beside Batsy.
  - **Update Checker**: Built-in **Check Update** button in Settings to check GitHub for newer releases.
- **Themes**:
  - `Wallpaper`: Automatically tints Batsy and his menu from **Pywal**, **Matugen**, **Wallust**, **Ryoku**, `BATSY_PALETTE_PATH`, or directly from your active wallpaper image (`swww`, `hyprpaper`, or `gsettings`).
  - Also includes `Classic`, `Vampire`, and `Ghost` presets.

---

## 📋 Requirements

- **Wayland** compositor with `wlr-layer-shell` support (**Hyprland** recommended for cursor tracking and active window roosting)
- **Python 3.10+**
- **GTK4** & **gtk4-layer-shell**
- Python packages: `PyGObject`, `pycairo`, `Pillow`, `numpy`
- Optional: `kdeconnect` (for phone integration), `wl-clipboard` (for Send Clip)

### Installing System Dependencies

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

---

## 🚀 Installation

```bash
git clone https://github.com/patthaturtle/batsy.git
cd batsy
chmod +x install.sh
./install.sh
```

Then launch Batsy:
```bash
batsy
```

To autostart Batsy on Hyprland, add to your `hyprland.conf`:
```ini
exec-once = batsy
```

---

## 🛠️ CLI Usage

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

Configuration is saved to `~/.config/batsy/config.json`.

---

## 🧪 Running Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

---

## 📄 License

MIT License — see [LICENSE](LICENSE).
