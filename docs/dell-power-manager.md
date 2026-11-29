# What Dell Power Manager does under the hood

Notes from decompiling **Dell Power Manager Service 3.18.0** (installer
`Dell-Power-Manager-Service_2963M_WIN64_3.18.0_A00.EXE`, MSI `DPM_Setup64_3_18_0.msi`,
GUI package `DellPowerManagerAppx_3.18.85.0`). The point is interoperability: which
firmware calls the Windows app makes for each power feature, and how to reach the
same thing from Linux. Everything below is described in our own words; no Dell code
is copied into this repository.

## The short version

Dell Power Manager does **not** use a private driver. Every hardware feature goes
through one door: the Dell **SMBIOS calling interface** over ACPI-WMI (the same
interface Linux's `dell_smbios` + `dell_wmi` drivers already speak). On Linux that
door is open to root as the character device **`/dev/wmi/dell-smbios`**, so every
feature the Windows app has can be reached from Linux, even where no sysfs file
exists yet.

| Feature | Firmware call (class / select) | Already in Linux sysfs? |
| --- | --- | --- |
| Charge mode per battery (Standard, Express, Primarily AC, Adaptive, Custom) | 8 / 19, battery number in the call | Partly: `BATx/charge_types` from `dell_laptop`, but it uses global SMBIOS tokens, not per battery |
| Custom start/stop limits per battery | 8 / 19, mode 5 + start + stop | Partly: `charge_control_start/end_threshold`, global |
| Read mode, supported modes, limit range, battery location | 8 / 18, command 3 | No. Probe with `tools/dell_smbios_probe.py` |
| Advanced Charge (on/off) | tokens 0x0375 on, 0x0374 off | No sysfs file; reachable by token write, or a `dell-wmi-sysman` attribute if the BIOS lists one |
| Advanced Charge weekly schedule | 8 / 19, mode 7 + schedule block | No |
| Peak Shift (on/off, threshold, weekly schedule) | read 8 / 18 arg 4, write 8 / 19 arg 1 | No |
| Battery health, failure code, time left | 8 / battery number | No (health % is not in sysfs; `energy_full / energy_full_design` is the usual stand-in) |
| Thermal mode (Balanced, Cool, Quiet, Ultra) | 17 / 19 | **Yes**: `/sys/firmware/acpi/platform_profile` from `dell_pc` uses this exact call |
| Fan failure state | returned by 17 / 19 | No (read only) |
| Fan speed control | not in Dell Power Manager at all | `dell_smm_hwmon` gives RPM and, where allowed, pwm |
| Battery Extender | Windows-only software (mute, dim, kbd light off, radios off, Cool/Quiet thermal mode) | Nothing to reach; our Stealth/thermal code already does the same things |

## How the call works

Dell Power Manager reads a descriptor (vendor `DELL`, signature ` WMI`, interface
version, buffer length) from the WMI query object on the `PNP0C14` device, then
sends every request as a byte buffer of exactly that length to the BIOS method
`DoBFn` on the `BFn` class (`root/wmi`). Linux does the same: the descriptor is
`dell_wmi_descriptor`, the method is the WMI GUID `A80593CE-A997-11DA-B012-B45F3B2FD5E1`,
and `/dev/wmi/dell-smbios` hands the buffer through.

The buffer starts with a 44-byte header. Offsets below count from the class field.

| Offset | Size | Field |
| --- | --- | --- |
| 0 | u16 | class |
| 2 | u16 | select |
| 4, 8, 12, 16 | u32 ×4 | arguments 1 to 4 (`cbArg1..4`) |
| 20 | u32 | result 1: status. 0 = OK. Dell pre-fills it with `0xFFFFFFFD` ("not executed") |
| 24, 28, 32 | u32 ×3 | results 2 to 4 |
| 36 | u32 | arg attributes: tells the BIOS which argument is an *offset* into the buffer (0x100 = arg 2, 0x10000 = arg 3) |
| 40 | u32 | length of the extra data block that offset points to |

When a call returns or takes a larger structure (schedules), Dell puts it right
after the header (offset 44), points an argument at it, and for reads pre-fills
the block with a u32 (`length - 4`) followed by the ASCII pattern `DSCI` repeated.

Other status codes seen: `0xFFFFFFFE` function not supported, `0xFFFFFFFF` error,
`0xFFFFFFFB` buffer format error, `0xFFFFFFFA` buffer too small.

On Linux, `/dev/wmi/dell-smbios`:

- `read()` 8 bytes gives the required total size (a u64).
- `ioctl(fd, 0xC0344400, buf)` (that is `_IOWR('D', 0, struct dell_wmi_smbios_buffer)`)
  runs the call. `buf` is that many bytes: a u64 holding the size, then the 44-byte
  header and extra data exactly as above. The reply overwrites the buffer.
- Root only. The kernel refuses a short list of manufacturing and diagnostic calls,
  and protected tokens, but not the battery or thermal calls used here.

Before running any class, Dell checks the class bit in the SMBIOS calling-interface
table (type 0xDA, handle 0xDA00). Batteries are counted from SMBIOS type 22
"Portable Battery" tables (and Dell's OEM type 126 with handle 0x16xx). Battery
numbers in calls start at **1**, so on the 7230 expect BAT0 = 1 and BAT1 = 2.
Dell matches them to Windows batteries by serial number, which we should do too
(`/sys/class/power_supply/BATx/serial_number`).

## Battery calls (class 8)

### Health: class 8, select = battery number (1..16)

No arguments. Results:

- result 2 bytes: status (0 high, 1 low, 2 critical, 3 charging), AC (0 off, 1 on,
  2 backup), flags (bit 0 health info valid, bit 1 failure info valid), failure code.
- result 3 bytes: charge %, flags (1 high, 2 low, 4 critical, 8 charging,
  0x80 no battery), health class, **health %**.
- result 4 low 16 bits: time left. `0xFFFF` = unknown, bit 15 set = minutes,
  otherwise seconds; the low 15 bits are the number.

Health classes: 3 normal ("Excellent" in the UI), 2 caution 1 ("Good"),
1 caution 2 ("Fair"), 0 replace ("Poor"). Failure codes: 0 none, 1 fuse blown,
2 cell imbalance, 3 over-voltage, 4 FET inoperative, 5 communication error,
6 not a Dell battery. Dell hides charge-mode controls for code 6.

### Charge properties: class 8, select 18, arg 1 byte 0 = 3, byte 1 = battery number

Arg 2 = 44 (offset of a 36-byte block), arg attributes 0x100, length 36. Results:

| Offset | Meaning |
| --- | --- |
| 24 | current mode: 1 Standard, 2 Express, 3 Primarily AC, 4 Adaptive, 5 Custom, 6 Long Life (fixed by the battery), 7 Advanced |
| 25, 26 | custom start and stop % (valid when mode is 5) |
| 28 | u32 supported-mode bits: 1 Standard, 2 Express, 4 Primarily AC, 8 Adaptive, 0x10 Custom, 0x20 Long Life, 0x40 Advanced |
| 32, 33 | lowest and highest % allowed for custom limits |
| 34 | minimum gap between start and stop ("dead band"; Dell's default is 5) |
| 35 | location: 0 primary, 1 slice, 2 module bay |

If Advanced is supported, the block at arg 2 holds the Advanced Charge schedule
(layout below).

### Set charge mode: class 8, select 19, arg 1 byte 0 = 0, byte 1 = battery number

- Standard / Express / Primarily AC / Adaptive: arg 2 byte 0 = mode (1..4).
- Custom: arg 2 byte 0 = 5, byte 1 = start %, byte 2 = stop %. The BIOS writes back
  the limits it actually applied in result 3 bytes 0 and 1, so read those and show
  them; it may round to its own limits.
- Advanced Charge schedule: arg 2 byte 0 = 7, arg 3 = 44 (offset of a 36-byte
  schedule block), arg attributes 0x10000, length 36. Dell does not set a battery
  number here, so the schedule is system wide.

Advanced Charge itself is switched with SMBIOS **tokens 0x0375 (on) / 0x0374 (off)**
(class 1, select 0, arg 1 = token location, arg 2 = token value; the location and
value come from the token list in SMBIOS table 0xDA).

### Peak Shift

- Read: class 8, select 18, arg 1 = 4, arg 2 = 44, attributes 0x100, length 36.
  Result bytes at 24..27: enabled (1/0), battery threshold %, lowest and highest
  allowed threshold. The schedule block comes back at arg 2.
- Write: class 8, select 19, arg 1 = 1, arg 2 byte 0 = enable, byte 1 = threshold %,
  arg 3 = 44 (schedule block), attributes 0x10000, length 36.

Peak Shift is system wide (no battery number).

### Schedule block (36 bytes, used by both)

- u32 size of the rest (32), u32 version (ASCII "0100" packed big end first, i.e. "01.00").
- 7 days, Sunday first, 4 bytes each.
  - Advanced Charge: begin-of-day time, work-period length, 2 reserved.
  - Peak Shift: start time, end time, charge-start time, 1 reserved.
- Time byte: `hour << 2 | quarter`, where quarter is 0..3 for :00, :15, :30, :45.

## Thermal (class 17, select 19)

- Read: arg 1 = 0. Result 2 byte 0 = supported modes, result 3 byte 0 = current
  mode, result 3 byte 3 = fan failure (0 none, 1 catastrophic, 2 minimal).
- Write: arg 1 = 1, arg 2 byte 0 = new mode, arg 2 byte 1 = Active Acoustic Control
  setting when used.
- Mode bits: 1 Balanced ("Optimized"), 2 Cool, 4 Quiet, 8 Ultra performance.

This is the call the Linux `dell_pc` driver wraps as `platform_profile`
(balanced, cool, quiet, performance), so our Thermal page needs nothing new. The
fan failure byte is the one extra bit worth showing. Battery Extender's "reduce
CPU power" is just this call too (default value 4, Quiet).

## Other tokens Dell Power Manager knows

Useful for the Rugged Control Center side; all are class 1 token writes:

| Feature | On | Off |
| --- | --- | --- |
| Advanced Charge | 0x0375 | 0x0374 |
| Ambient light sensor | 0x0188 | 0x0187 |
| Wireless radios | 0x0180 | 0x017F |
| Microphone | 0x01DF | 0x01DE |
| Camera | 0x0285 | 0x0286 |
| Unobtrusive (stealth) mode | 0x034D | 0x034E |
| Switchable graphics | 0x037A | 0x037B |
| Module bay device | 0x01D9 | 0x01D8 |

Keyboard light levels by token: 0x01E1, 0x02EA, 0x02EB, 0x02EC, 0x02F6 (off to
max). Keyboard light also has class 4 select 11 (what `dell_laptop` already uses
for `dell::kbd_backlight`), and Wi-Fi/BT/WWAN have class 17 select 11 (what
`dell_laptop` uses for rfkill).

## What this means for DellRuggedCC

1. **Thermal profiles: done already** via `platform_profile`. Add the fan
   failure flag if we want it, through the probe call.
2. **Global charge mode and thresholds: done already** via `dell_laptop`'s
   `charge_types` and `charge_control_*_threshold`. As far as we know the kernel
   sets these with global tokens (0x0341 Primarily AC, 0x0342 Adaptive, 0x0343
   Custom, 0x0346 Standard, 0x0347 Express, 0x0349/0x034A custom start/stop), so
   BAT0 and BAT1 show the same value. This is from memory of the kernel source and
   should be checked on the tablet.
3. **True per-battery charge modes and limits** need the class 8 select 19 call
   through `/dev/wmi/dell-smbios`. That fits our existing `drcc-bios-helper`
   (root, confirm before writing). Worth doing only if the probe shows battery 2
   answers on its own.
4. **Battery health, failure code and Dell's health %** for both batteries: read
   only, low risk, same device. Good addition to the Batteries page.
5. **Peak Shift and Advanced Charge**: reachable via the same device. Check
   `/sys/class/firmware-attributes/dell-wmi-sysman/attributes/` first; if the BIOS
   lists them there (names usually look like `PeakShiftCfg`, `AdvBatteryChargeCfg`,
   but that is a guess), our BIOS Settings page can already change them without
   new code.
6. **Fan control**: Dell Power Manager has none. Keep using `dell_smm_hwmon`.

## Next step on the tablet

```sh
sudo python3 tools/dell_smbios_probe.py --raw
ls /sys/class/firmware-attributes/dell-wmi-sysman/attributes/ | grep -i -E 'batt|charge|peak|therm'
cat /sys/class/power_supply/BAT*/charge_types
```

The probe sends only the read calls above and changes nothing. Its output tells
us whether battery 2 has its own charge mode, what limits the BIOS allows, and
whether Peak Shift and Advanced Charge exist on this model.
