# LineageOS for the Lenovo Smart Display 8, Kiosk Satellite Edition

LineageOS 18.1 (Android 11) with [Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite) for the Lenovo Smart Display 8 (SD-8501F, "amber").

**Early days.** It runs on one display so far, and there is no public release yet. See the known gaps in [CHANGELOG-amber.md](CHANGELOG-amber.md).

It is a port of the [LineageOS Echo Kiosk Satellite Edition](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite) by jxlarrea, by way of the [Echo Plus (2nd gen) port](https://github.com/TRusselo/lineageos-echo-plus-2-kiosk-satellite). The Echo files are still here so upstream's releases merge.

## What works

| Part | How |
|---|---|
| Kernel | Google's 4.9.112 source for this display, with Android 11's options ([kernel/amber](kernel/amber/README.md)) |
| Screen and graphics | Qualcomm's open display code with Lenovo's Adreno driver |
| Speaker and microphones | A sound driver of its own, with the amplifier settings from Lenovo's app |
| Wi-Fi | The driver in the kernel |
| Volume buttons and microphone switch | A small service of its own for the buttons; the switch works in hardware |
| Motion, light and proximity sensors | A sensor driver of its own |
| Camera | Lenovo's camera service and driver |
| Bluetooth | Lenovo's Bluetooth service |
| Video decoding | Lenovo's hardware decoders, up to 1080p |
| Recovery | TWRP, made from the Echo Show 8's ([how to use it](docs/lenovo-smart-display-8-recovery.md)) |

## How it fits the display

An image is `boot`, `system`, `vendor`, `product` and `vbmeta` for one of the two slots. `product` goes in the slot's `oem` partition, because `system` holds only 512 MB.

`/data` is shared by both slots and has to be erased when going from Lenovo's system to this one or back.

The partition table can stay as it is. [Repartitioning](docs/lenovo-smart-display-8-repartition.md) is optional and doubles user storage to about 2 GB, at the cost of Lenovo's system.

## Building

`DEVICE=amber` works with the scripts in [docs/building.md](docs/building.md). `scripts/extract-amber-blobs.sh` downloads Lenovo's firmware and takes the files `blobs/amber/files.txt` lists. It also makes the recovery from the TWRP `blobs/amber/firmware.txt` names. Neither Lenovo's files nor TWRP are in this repository. `make check DEVICE=amber` checks the finished image.

On GitLab, the Echo Plus (2nd gen)'s pipeline starts this one, and both build in one source tree. An upstream `crown` release or `FORCE=1` makes a new build.

## Credits

[docs/credits.md](docs/credits.md)
