# DellRuggedCC for Linux

A Linux replacement for Dell Rugged Control Center, built for the
**Latitude 7230 Rugged Extreme Tablet** on CachyOS / KDE Plasma. It is a Qt 6
desktop app (Python + PySide6) that talks to the stock kernel drivers
(`dell_laptop`, `dell_wmi_sysman`, `dell_pc`, `dell_smm_hwmon`, `rfkill`), so
there is no kernel module to build.

![Overview](docs/overview.png)

## What it does

| Page | What you get | Kernel interface |
| --- | --- | --- |
| Overview | Model, BIOS version, both batteries, power source, quick stealth switch | DMI, `power_supply` |
| Batteries | Charge, health, power draw, time left, cycles for BAT0 and BAT1 (hot-swap aware). Charge mode (Standard, ExpressCharge, Primarily AC, Adaptive, Custom) and custom start/stop limits | `power_supply/BAT*/charge_types`, `charge_control_*_threshold` |
| Keyboard & Stealth | Keyboard backlight level and idle timeout. Stealth mode dims the screen, kills the keyboard light, mutes sound and optionally turns radios off, then restores everything | `leds/dell::kbd_backlight`, logind, WirePlumber, rfkill |
| Display & Touch | Screen brightness | `backlight`, logind |
| Thermal & Fans | Dell thermal profile (Cool, Quiet, Balanced, Ultra performance), fan speed and temperatures | `platform_profile`, `hwmon` |
| Radios | Wi-Fi, Bluetooth, WWAN and GPS switches, plus an all-radios switch | `/dev/rfkill` |
| Buttons | Bind P1/P2/etc. to built-in actions or any command | evdev (Intel HID / Dell WMI) |
| Sensors & Health | Every hwmon sensor, load, memory, disk, battery wear | `hwmon`, `/proc` |
| BIOS Settings | Browse, filter and change every BIOS setting the firmware exposes | `firmware-attributes/dell-wmi-sysman` |

Anything the kernel does not expose on your machine is shown as unavailable
instead of failing.

### Known limits

- **Touch mode (finger / glove / stylus)** cannot be switched live. Windows does
  this through a vendor touch-controller interface that has no Linux driver. The
  Display page links to any matching BIOS setting if your firmware has one.
- **GPS** only gets a switch if the kernel registers a GPS rfkill device. On
  this tablet it usually follows the WWAN module or a BIOS setting.
- **Programmable buttons** work if the button produces a key event on Linux.
  Use *Add* on the Buttons page to find out; it tells you if nothing arrives.
- Per-battery charge modes depend on the `dell_laptop` driver, which may only
  offer them for the primary battery.
  See [docs/dell-power-manager.md](docs/dell-power-manager.md) for the
  firmware calls Dell's own tools use, and `tools/dell_smbios_probe.py` to
  check what this tablet's BIOS supports (read only, needs root).

## Try it without touching hardware

```sh
sudo pacman -S pyside6
python -m dellruggedcc --demo
```

`--demo` runs against a fake Latitude 7230 in a temp folder. Nothing real is read or written.

## Install

```sh
makepkg -si                      # Arch / CachyOS package from this checkout
# or, without a package:
sudo make install                # sudo make uninstall to remove
```

Then start **Dell Rugged Control Center** from the app launcher, or run `dellruggedcc`.
Running straight from a checkout (`python -m dellruggedcc`) also works; password
prompts are just more generic because the polkit policy is not installed.

## Updating

The Overview page has a **Check for updates** button. It compares the commit
you have installed with the tip of `main` on GitHub. If there is a newer one,
**Update now** downloads it to `~/.cache/dellruggedcc`, rebuilds the package
(or runs `make install` if you did not install a package) and asks for your
password once to install it. Nothing is checked or downloaded unless you tap
the button.

## Permissions and safety

The app runs as you. Brightness, keyboard backlight and radios normally need
no password (they go through logind and `/dev/rfkill`). Everything else goes
through a small root helper started with polkit (`pkexec`):

- `drcc-helper` can only write a fixed allow list of sysfs files (charge mode
  and limits, thermal profile, backlights, rfkill) and validates every value
  against what the kernel says is allowed. It can also read BIOS settings,
  because the kernel only lets root read them. Authentication is remembered
  for a few minutes.
- `drcc-bios-helper` is the only thing that can write a BIOS setting. It asks
  for your password **every time**, and the app shows a confirmation dialog
  with the old and new value (default button: Cancel) before it is ever called.
  Values are checked against the firmware's own list of allowed values.

To skip the password for everyday controls (not BIOS writes), see
`data/49-dellruggedcc.rules.example`.

## Programmable buttons

```sh
sudo usermod -aG input $USER     # once, then log out and in
```

Open the Buttons page, tap *Add*, press the hardware button, pick an action, and
start the background service from the same page
(`systemctl --user enable --now dellruggedcc-buttons.service`). The service only
watches the Intel HID / Dell WMI button devices, not your main keyboard, and
ignores keys you have not mapped.

Built-in actions are also available from a shell or KDE shortcuts:

```sh
dellruggedcc --list-actions
dellruggedcc --action stealth-toggle
```

## Look and feel

The interface uses one dark, high-contrast theme ("Field Dark") with large
type and finger-sized controls, defined in `dellruggedcc/ui/theme.py`. It
ships its own fonts, Inter and Space Grotesk (SIL Open Font License, see
`dellruggedcc/fonts/`), so it looks the same under any desktop theme.

![Batteries](docs/batteries.png)

## Development

```sh
pip install pytest PySide6
make test        # runs against the fake hardware tree, no root needed
```

Set `DRCC_SYSFS_ROOT=/some/dir` to point the app at any fake `/sys` tree.
Layout: hardware code is in `dellruggedcc/*.py` (no Qt), the GUI in
`dellruggedcc/ui/` (`theme.py` for the look, `widgets.py` for shared controls,
`pages.py` for the screens), and the root helper is the standalone `dellruggedcc/helper.py`.
