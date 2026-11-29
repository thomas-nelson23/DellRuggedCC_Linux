# How Dell Rugged Control Center talks to the hardware

These are notes from studying Dell Rugged Control Center (RCC) for Windows,
version 3.5.24.0 (Dell package 65XTW, A00). We studied it only to learn which
firmware interfaces it uses, so this Linux app can work with the same hardware.
No Dell code is in this repository. Everything below is a description of
behaviour in our own words, plus numeric IDs, which are facts about the
firmware interface.

Status: **nothing here has been tested on the Latitude 7230 yet.** This RCC
build is from 2020 and was written for older rugged models (7202, 7212, 7220).
The 7230 BIOS may add, drop or renumber some of these. Each section ends with a
check to run on the tablet.

## How RCC is built

* **UI and logic.** A .NET Framework WPF app packaged as an AppX
  (`RuggedControlCenterUI.exe` plus plug-in DLLs for BIOS, keyboard, radio,
  GPS, barcode and system control).
* **Privileged service.** `RCCNativeService.exe` is a native C++ Windows
  service. The UI sends it JSON-RPC calls over the named pipe `dell_rcc_pipe`.
  Every BIOS call goes through this service.
* **BIOS transport.** The service calls the WMI method `DoBFn` on the class
  `BFn`, with the 32-byte request passed in a `BDat` object, on the ACPI WMI
  device `ACPI\PNP0C14\0_0` in `root\wmi`. This is **Dell's SMBIOS calling
  interface over WMI**, which on Linux is the `dell-smbios` (WMI backend) driver.
  Linux exposes it as `/dev/wmi/dell-smbios`, and `dell-laptop` and `dell-pc`
  use it in the kernel.
* **Hotkey events.** P-buttons and Fn hotkeys come from the Dell WMI *event*
  interface, which is the same one Linux's `dell-wmi` driver listens to.

### The request buffer

Each request uses the standard calling-interface buffer, which matches
`struct calling_interface_buffer` in the Linux kernel:

| Offset | Field | Meaning |
|---|---|---|
| 0x00 | u16 class | function class |
| 0x02 | u16 select | function within the class |
| 0x04 | u32 input[4] | arguments |
| 0x14 | u32 output[4] | output[0] is the status (0 is OK; -1, -2, -3 mean error, not supported, not run) |

Below, a call is written as `class/select (input…)`. RCC uses four kinds of call:

* `0/0 (token)` reads a **token**: output[1] is its value (RCC treats non-zero as active).
* `1/0 (token, value)` writes or activates a token.
* `17/x` and `4/11` are function calls that are not tokens.
* `10/3` reads BIOS password and lock status.

One thing to verify: RCC puts the **token ID** in input[0]. The Linux
`dell-laptop` driver puts the token's **location** from the SMBIOS 0xDA table
there. On many Dells the two are equal for these tokens. Check on the tablet:
the kernel lists every token at `/sys/devices/platform/dell-smbios.0/tokens/`
as `<id>_location` and `<id>_value`, with the ID in 4-digit hex. If a token's
location equals its ID, both conventions mean the same thing.

## Feature by feature

### Stealth mode

* Master switch: `17/20`. Read with input[0]=0 (the state comes back in
  output[1]). Set with input[0]=sub-command and input[1]=on/off. The meaning
  of the sub-command is inferred from the code and still needs checking.
* RCC first reads token `0x0413` to decide whether stealth mode exists.
* Each part of stealth mode is a pair of tokens that RCC activates with `1/0`:

| Component | `_ON` token | `_OFF` token |
|---|---|---|
| Stealth mode itself | 0x02ED (749) | 0x02EE (750) |
| LEDs | 0x0412 | 0x0413 |
| LCD backlight | 0x0410 | 0x0411 |
| Speakers | 0x0414 | 0x0415 |
| Fans | 0x040C | 0x040D |
| GPS | 0x040E | 0x040F |
| Wi-Fi | 0x0416 | 0x0417 |
| WWAN | 0x0418 | 0x0419 |
| Bluetooth | 0x040A | 0x040B |
| WiGig | 0x03A4 | 0x03A5 |

RCC reads the `_OFF` token of each pair to show which components stealth
mode turns off, and activates one token of the pair to change it. From the
code we could not tell for sure whether `_OFF` means "turned off in stealth"
or "the component is off now". Read the tokens on the tablet before writing any.

**On Linux:** there is no kernel driver for this. It can be reached through
`/dev/wmi/dell-smbios` from the root helper. The kernel allows raw calls only
with CAP_SYS_RAWIO, so the request has to go through the polkit
`drcc-bios-helper`. An alternative is `smbios-token-ctl` from libsmbios for
the token pairs. Check first with
`ls /sys/devices/platform/dell-smbios.0/tokens/ | grep -iE '^0(2e[de]|40[a-f]|41[0-9]|3a[45])_'`.

### Keyboard backlight

* Brightness and timeout use `4/11`, which is the same keyboard backlight
  interface Linux's `dell-laptop` already drives.
* Brightness token: 0x02EB (747).
* Timeout tokens: 0x0451 and 0x0452, one for AC power and one for battery. The value
  encodes the timeout (5 s, 10 s, 15 s, 30 s, 1 min, 5 min, 15 min, or always on).
* Colour (on models with RGB backlight): the colour-cycle token is 0x0391 and
  takes a bitmask (white=1, red=2, green=4, blue=8, custom1=0x10,
  custom2=0x20). The active colour token is 0x0392.
* Fn-lock: token 0x0403 (1027).

**On Linux:** already reachable. `dell::kbd_backlight` provides brightness,
plus `stop_timeout` and `start_triggers` for the AC and battery timeouts.
Fn-lock and colour can be set through the same token path as stealth mode,
if the tablet has those tokens.

### Radios (Wi-Fi, Bluetooth, WWAN, airplane mode)

* Radio state is read with `17/11 (0)`. Airplane mode is toggled in the BIOS
  with `17/11 (3)`. This is the same `17/11` interface that `dell-laptop` and
  `dell-rbtn` use for rfkill.
* Actual on/off for WWAN goes through Windows' mobile broadband API, not the
  BIOS. Wi-Fi and Bluetooth go through Windows' radio API.

**On Linux:** already reachable through `/dev/rfkill` (dell-laptop and
`dell-rbtn` provide the hardware switch). For WWAN, also use ModemManager
(`mmcli -m 0 --enable`/`--disable`).

### GPS

* RCC's "GPS on/off" switch is **not** a BIOS call. It turns Windows location
  permission on or off (`SensorPermissionState` under the Windows sensor
  override registry key) and reads the state of the Windows location sensor.
* The GPS plug-in talks to the receiver directly over a serial COM port. It
  speaks NMEA, plus u-blox UBX, Trimble TSIP and TAIP for configuration, and
  can share the receiver as a virtual COM port.
* Power to the GPS hardware is controlled by the stealth tokens 0x040E/0x040F
  above.

**On Linux:** use gpsd on the receiver's tty (`/dev/ttyACM*` or `/dev/ttyUSB*`,
or the GNSS port of the WWAN modem through ModemManager's location API). To
power the receiver, try `rfkill list` for a `gps` entry first. Otherwise use
the GPS tokens through the BIOS helper.

### Antenna switch (pass-through antenna ports)

* Token 0x053F (1343). Read it with `0/0`, write it with `1/0 (0x53F, value)`.
* Values: 0 none, 1 WWAN+WLAN, 2 WLAN+GPS, 3 WWAN+GPS, 4 WLAN, 5 WWAN, 6 GPS.
  This selects which radios use the external pass-through antennas.
* RCC offers this only on the "Latitude 7220 Rugged Extreme Tablet". The 7230
  may have it too. Check that `053f_location` exists in the token directory.

**On Linux:** reachable through the BIOS helper if the token exists. The BIOS
may also expose it as a `dell-wmi-sysman` attribute, which is the safer route
when it exists: look for "antenna" under
`/sys/class/firmware-attributes/dell-wmi-sysman/attributes/`.

### Programmable buttons P1, P2, P3

* The BIOS reports them as **Dell WMI events of type 0x0010**, with these codes:

| Button | Press | Release |
|---|---|---|
| P1 | 0x0850 | 0x0853 |
| P2 | 0x0851 | 0x0854 |
| P3 | 0x0852 | 0x0855 |

* RCC times how long a button is held itself: if it is held for at least 1 s,
  it counts as a long press. It allows long press on every Latitude Rugged
  Tablet except the 7202.
* It reads button capabilities with `17/18`, using an extended 128-byte buffer.
* There is no BIOS "assignment" step. Programmable buttons are only events,
  and the app decides what each one does.

**On Linux:** this is the main uncertainty. The kernel's `dell-wmi` driver
handles type 0x0010 events, but turns them into key presses only if its
keymap lists the code. Unlisted codes are logged instead. Press each button on
the tablet and run `journalctl -k | grep -i 'dell_wmi'`. If you see lines like
"Unknown key with type 0x0010 and code 0x0850", the buttons are not reaching
user space. In that case there are two fixes:
1. Add the six codes to `dell-wmi`'s keymap (a small kernel patch that could
   go upstream). Map them to KEY_PROG1–3 and treat release as key-up, which
   `buttons.py` already understands.
2. Remap them on the tablet with a udev `hwdb` entry, if the codes show up as
   scancodes on the "Dell WMI hotkeys" input device (`evtest` shows this).

The other Fn hotkeys RCC handles arrive the same way: Fn+Esc is 0x0151,
Fn+F10 is 0x0152, Fn+F4 is 0x0150, Fn+PrtScr is 0x0153, Fn+C is 0x0154 and
Fn+F7 is 0x0155.

### Touchscreen on/off (not glove mode)

* RCC's touchscreen switch disables or enables the "HID-compliant touch
  screen" device through Windows' device manager APIs (SetupDi). It does not
  use the BIOS.

**On Linux:** write 1 to `/sys/class/input/<touch device>/inhibited` to turn
touch off, or set it in KDE's touchscreen settings. No BIOS work is needed.

### BIOS lock status

* `10/3` returns whether an admin password is set. RCC disables
  BIOS-backed controls when it is.

**On Linux:** `dell-wmi-sysman` shows this as
`authentication/Admin/is_enabled`.

## Not in this version of RCC

* **Touch, glove and stylus modes.** We found no code for them. On the 7230
  this is probably a BIOS setup option, or a setting in the touch controller
  firmware. The next thing to check is the `dell-wmi-sysman` attribute list.
* **Battery charge modes and limits.** These are not in RCC. Dell does them
  with tokens 0x0341–0x034A (the same ones Linux's `dell-laptop` uses for
  `charge_types` and `charge_control_*_threshold`). The setting covers the
  whole system, not one battery, so BAT1 most likely follows BAT0's mode.
  Verify with `cat /sys/class/power_supply/BAT*/charge_types`.
* **Thermal and fan profiles.** These are not in RCC, which only listens for a
  "thermal" BIOS event (type 19). Linux already covers this with
  `dell-pc` → `/sys/firmware/acpi/platform_profile`.

## Summary: what is reachable on Linux

| Feature | RCC mechanism | Linux route | Status |
|---|---|---|---|
| Keyboard backlight + timeout | `4/11`, tokens 0x2EB, 0x451/0x452 | `dell::kbd_backlight` sysfs | Works today |
| Wi-Fi / BT / WWAN / airplane | `17/11` + Windows radio APIs | `/dev/rfkill`, ModemManager | Works today |
| Thermal profile | (not in RCC) | `platform_profile` | Works today |
| Charge modes | (not in RCC) | `dell-laptop` charge_types | Works today on BAT0; check BAT1 |
| Touchscreen on/off | Windows device disable | input `inhibited` | Easy, no BIOS |
| BIOS lock status | `10/3` | dell-wmi-sysman | Works today |
| Stealth mode + components | `17/20` + token pairs 0x40A–0x419 | `/dev/wmi/dell-smbios` via BIOS helper | Reachable, needs new helper call |
| Antenna switch | token 0x53F | BIOS helper, or sysman if present | Reachable if the token exists on 7230 |
| Fn-lock, kbd colour | tokens 0x403, 0x391/0x392 | BIOS helper | Reachable if tokens exist |
| GPS on/off | Windows location permission + stealth GPS tokens | gpsd + rfkill/token | Reachable |
| P1/P2/P3 | WMI event 0x0010, codes 0x850–0x855 | `dell-wmi` keymap | **Check dmesg first**; may need a keymap patch or hwdb |
| Glove/stylus mode | (not in RCC) | probably BIOS setting | Unknown |

## Checks to run on the tablet

```sh
# Which of RCC's tokens the 7230 BIOS has (IDs in hex)
ls /sys/devices/platform/dell-smbios.0/tokens/ | grep -iE '^0(2e[bde]|39[12]|403|40[a-f]|41[0-9]|3a[45]|45[12]|53f|34[1-9a])_'

# Do P1-P3 reach user space? Press each button, then:
journalctl -k -b | grep -i dell_wmi | tail

# BIOS attributes that might cover glove mode or the antenna switch
ls /sys/class/firmware-attributes/dell-wmi-sysman/attributes/ | grep -iE 'touch|glove|stylus|antenna|gps|stealth|prog'

# Battery charge controls on both batteries
grep . /sys/class/power_supply/BAT*/charge_types /sys/class/power_supply/BAT*/charge_control_*_threshold 2>/dev/null
```
