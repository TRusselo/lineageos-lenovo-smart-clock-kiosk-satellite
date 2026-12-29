# LineageOS 18.1 for the Lenovo Smart Clock, Kiosk Satellite Edition

LineageOS 18.1 (Android 11) with [Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite) for the first Lenovo Smart Clock (CD-24501F, "cube"). The Smart Clock Essential and the Smart Clock 2 are other devices, and this would damage them.

**Early days.** It runs on one clock so far. See the [known gaps](#known-gaps).

It is a port of the [LineageOS Echo Kiosk Satellite Edition](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite) by jxlarrea. The Echo files are still here so upstream's releases merge.

![Music Assistant in Kiosk Satellite on the clock](docs/installer/ui-scale-80.png)

## What is in it

| Part | How |
|---|---|
| Kernel | The clock's own 4.4.95, with Android 11's options ([kernel/cube](kernel/cube/README.md)) |
| Screen and graphics | Lenovo's PowerVR driver |
| Speaker, microphones, volume buttons and mute switch | Lenovo's audio library, and a small service of its own, `smartclockd` |
| Wi-Fi and Bluetooth | The kernel's modules |
| Motion, light and proximity sensors | A sensor driver of its own. The screen turns with the clock |
| Widevine | L3, the software level, for apps and websites that ask for it |
| Kiosk Satellite | Downloaded and set up at the first start. The Home button opens it |

Lenovo's drivers come from a public copy of its firmware ([blobs/cube](blobs/cube)). None of them are in this repository.

The clock keeps its partitions. Android's `product` goes on Lenovo's `oem` partition. The bootloader, the factory data and the keys in `kb` and `dkb` are never written.

## Installing

**[Use the installer](docs/installer/GUIDE.md).** `lenlin-clock` takes a clock from Lenovo's own system or from the earlier [clock project](https://github.com/TRusselo/lenovo-clock-ha-kiosk) to LineageOS, from Windows, a Mac or Linux. It erases everything on the clock.

On a real clock it has installed LineageOS over the earlier project, and updated it. Starting from Lenovo's own system, and `lenlin-clock restore`, which goes back to it, have only run against simulated clocks so far.

For Kiosk Satellite to display best, and for Music Assistant to be usable, change the UI scale: **Kiosk Satellite > Settings > Device > Scale UI > 80**.

## Updates

The clock does not update itself. Run `lenlin-clock` again and type `update`: it installs the newest [release](https://github.com/TRusselo/lineageos-lenovo-smart-clock-kiosk-satellite/releases), and your apps and settings stay. Kiosk Satellite updates separately.

## Computers that may control the clock

adb works over Wi-Fi on port 5555, because the clock's USB port is for accessories once Android runs. The clock only lets in computers you approved. The one you install with is approved already. For another, the clock's screen asks about debugging the first time it connects: tap **Allow**.

This turns adb over Wi-Fi off, also after restarts and updates:

```sh
adb connect CLOCK_ADDRESS
adb shell echo_service adb wifi off
```

`lenlin-clock` cannot reach the clock after that, not even to update it.

## Known gaps

- No updates from the clock itself or from Home Assistant.
- [Lenovo Clock Touch](https://github.com/TRusselo/lenovo-clock-touch), the plugin for taps on the case, is still being adjusted for this system.
- SELinux does not enforce its rules.

## Building

```sh
make sync
DEVICE=cube make stage
make cube
DEVICE=cube make check
```

The build takes the kernel package from `workspace/downloads/cube/`. [kernel/cube](kernel/cube/README.md) says how to make it. Everything else is downloaded and checked against its sha256.

## Credits

See [docs/credits.md](docs/credits.md). The clock's Android 9 port by [S7ruc7ureV01d](https://github.com/S7ruc7ureV01d/lenovo-smart-clock-lineage) showed how its bootloader, sound chips and buttons work.
