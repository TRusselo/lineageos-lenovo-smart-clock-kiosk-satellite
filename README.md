# LineageOS 18.1 for the Lenovo Smart Clock, Kiosk Satellite Edition

Android 11 for the first Lenovo Smart Clock (CD-24501F), made for [Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite). It follows [LineageOS for the Echo Shows](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite) by jxlarrea.

**Not ready to install.** It runs on one real clock and is still being tested, and there is no release yet. Until then, use [lenovo-clock-ha-kiosk](https://github.com/TRusselo/lenovo-clock-ha-kiosk), which puts Kiosk Satellite on Lenovo's own system.

## What is in it

- LineageOS 18.1 with the Kiosk Satellite layer of the Echo Shows.
- The clock's own kernel, 4.4.95 ([kernel/cube](kernel/cube/README.md)).
- Lenovo's graphics, sound and backlight drivers, from a public copy of its firmware ([blobs/cube](blobs/cube)). None of them are in this repository.
- `smartclockd`, which runs the speaker amplifier, the microphones, the volume buttons and the mute switch.
- Widevine L3, the software level, for apps and websites that ask for it.

The clock keeps its partitions. Android's `product` goes on Lenovo's `oem` partition. The bootloader, the factory data and the keys in `kb` and `dkb` are never written.

## Installing

`lenlin-clock` does it from a Windows, Mac or Linux computer, from Lenovo's own system or from the earlier clock project: see [the guide](docs/installer/GUIDE.md). On a real clock it has installed LineageOS over the earlier project and updated it. Installing from Lenovo's own system, and `lenlin-clock restore`, have only run against simulated clocks so far.

## Building

```
make sync
DEVICE=cube make stage
make cube
DEVICE=cube make check
```

The build takes the kernel from `workspace/downloads/cube/`. Everything else is downloaded and checked against its sha256.

## Credits

See [docs/credits.md](docs/credits.md). The clock's Android 9 port by [S7ruc7ureV01d](https://github.com/S7ruc7ureV01d/lenovo-smart-clock-lineage) showed how its bootloader, sound chips and buttons work.
