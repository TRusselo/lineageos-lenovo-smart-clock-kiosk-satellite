# Installing LineageOS on a Lenovo Smart Clock

`lenlin-clock` (LENovo LINeage) does the whole installation from your computer. It asks everything first, then works by itself and tells you each time it needs you at the clock. If anything goes wrong, run the same command again: it goes on where it stopped.

It starts from either system:
- **Lenovo's own system**, as the clock came.
- **The Android 8.1 system** of the earlier [clock project](https://github.com/TRusselo/lenovo-clock-ha-kiosk), which is the upgrade path.

It is for the first Lenovo Smart Clock only, with **CD-24501F** on the label. The Smart Clock Essential and the Smart Clock 2 are other devices, and this would damage them.

> [!CAUTION]
> **This is new, and has run on only one real clock.** There it installed LineageOS over the earlier clock project and updated it. Installing from Lenovo's own system, and going back to it, have only run against simulated clocks. Installing erases everything on the clock. The code and docs were written by an AI (Claude) with the author, and there is no warranty.

## 1. What you need

- A USB **data** cable with a USB-A plug for the clock's own USB port, and whatever plug your computer has at the other end. Many cables only charge.
- A Windows 10 or 11 PC, a Mac with an M1 chip or newer, or a Linux PC, with 6 GB free. Copying Lenovo's system takes 10 GB while it works.
- **Wi-Fi that this computer is on too.** The clock's USB port is for accessories once Android runs, so the tool reaches the clock over the network.
- About 20 minutes, or an hour with the copy.

## 2. Download it

| Your computer | Download |
|---|---|
| Windows | [lenlin-clock-windows-x86_64.zip](https://github.com/TRusselo/lineageos-lenovo-smart-clock-kiosk-satellite/releases/download/installer/lenlin-clock-windows-x86_64.zip) |
| Mac | [lenlin-clock-macos-arm64.zip](https://github.com/TRusselo/lineageos-lenovo-smart-clock-kiosk-satellite/releases/download/installer/lenlin-clock-macos-arm64.zip) |
| Linux | [lenlin-clock-linux-x86_64.zip](https://github.com/TRusselo/lineageos-lenovo-smart-clock-kiosk-satellite/releases/download/installer/lenlin-clock-linux-x86_64.zip) |

Unzip it into a folder of its own. Do the one-time [USB setup](drivers.md) on Windows and Linux.

## 3. Start it

- **Windows:** open the `lenlin-clock` folder and double-click `lenlin-clock`. If Windows warns about it, choose **More info**, then **Run anyway**.
- **Mac:** open Terminal, type `cd ` with a space after it, drag the unzipped folder onto the window and press Return. Then:

  ```bash
  xattr -dr com.apple.quarantine lenlin-clock
  ./lenlin-clock/lenlin-clock
  ```

  The first line stops macOS from blocking a program that Apple has not checked.
- **Linux:** open a terminal in the unzipped folder, then:

  ```bash
  ./lenlin-clock/lenlin-clock
  ```

## 4. Follow it

| Question | Enter means |
|---|---|
| The clock's address | It has Lenovo's own system. If it already runs Kiosk Satellite or LineageOS, type its address |
| Erase and install | Stop. Type `install` to go on |
| Copy the clock first (only from Lenovo's system) | Make the copy. It is the only way back to Lenovo's system |
| Wi-Fi name and password | Choose the network on the clock's screen later |
| Fixed address | Automatic, from your router |
| F-Droid, an app store with free and open apps | No app store |
| Lenovo Clock Touch, the plugin for taps on the clock's case | Install it, or bring it up to date. Kiosk Satellite shows **New version** when there is one |
| Plug in the USB cable (from the earlier project or LineageOS) | It is plugged in, and the power too |

The Wi-Fi password is not shown, saved or logged. It goes onto the clock once, and the clock erases that note at its first start.

A box marked **On the clock** is your turn. It says which button to hold. The screen stays dark in fastboot and BROM mode, which is normal. A logo or a clock face means it started as usual: unplug it and try again.

**From the earlier clock project** no buttons should be needed: the tool restarts the clock into fastboot mode over Wi-Fi. Use the computer that set the clock up, because the clock only knows that one. The tool shows the address of Kiosk Satellite's web page, `http://<the clock's address>:2324`. Export your settings there before you go on, and import them on the same page at the end.

## 5. Set the UI scale

For Kiosk Satellite to display best on the clock's small screen, and for Music Assistant to be usable, change the UI scale to 80: **Kiosk Satellite > Settings > Device > Scale UI > 80**.

| Scale UI 100, as installed | Scale UI 80 |
|---|---|
| ![Music Assistant at 100: the player and the menu cover most of the screen](ui-scale-100.png) | ![Music Assistant at 80: the artists, the albums and all the player's buttons fit](ui-scale-80.png) |

## A plain Android tablet

`lenlin-clock setup --no-kiosk` leaves Kiosk Satellite out. There are no Google apps. To bring Kiosk Satellite back later, run `lenlin-clock setup --kiosk`. To go from a kiosk to a tablet, everything on the clock has to be erased again.

A factory reset also brings Kiosk Satellite back.

## Later

The commands below are typed in a terminal in the unzipped folder: `lenlin-clock\lenlin-clock` on Windows (type `cmd` in the folder's address bar for a terminal), `./lenlin-clock/lenlin-clock` on a Mac or Linux.

| Command | What it does |
|---|---|
| `lenlin-clock` | On a clock with LineageOS: type `update` for the newest version. Your apps and settings stay. The clock also [updates itself](https://github.com/TRusselo/lineageos-lenovo-smart-clock-kiosk-satellite#updates) |
| `lenlin-clock wifi` | Another Wi-Fi network, or a fixed address |
| `lenlin-clock wakeword FOLDER` | Adds your own files for Amazon's wake words. None come with this project |
| `lenlin-clock status` | What the clock says about itself |

## Going back to Lenovo's system

`lenlin-clock restore` puts the copy back that was made before the installation, from this same clock. It finds a copy made by this tool by itself, in `lenlin-clock-files/clock-backup`. For any other place, or the zip file the earlier project made: `lenlin-clock restore FOLDER`.

It erases LineageOS and everything else on the clock, and asks you to hold the button twice. The bootloader, the partition table and the clock's own keys are never written. Without a copy there is no way back.

## If something goes wrong

- **It stops, or you closed it.** Run the same command again. `lenlin-clock setup --restart` begins again from the start.
- **The clock does not show up on USB.** Hold VOLUME UP before the power goes in, not after. Then try another cable or USB port.
- **You use another computer than the one that installed LineageOS.** The clock's screen asks about debugging. Tick the box to always allow it and tap **Allow**, then run the tool again.
- **The tool does not find the clock on Wi-Fi.** If the clock shows a list of networks, choose yours there: the password had a typo. If it is connected, type its address into the tool. Some routers keep devices apart, often on a guest network.
- **LineageOS does not start.** Type `again` when the tool offers it.
- **The clock shows nothing at all.** Unplug its power for three seconds. Fastboot and BROM mode are part of the clock itself and do not depend on what is installed.

Anything else: [open an issue](https://github.com/TRusselo/lineageos-lenovo-smart-clock-kiosk-satellite/issues/new) and attach the `report-….zip` the tool made. It leaves out passwords, network names, addresses and serial numbers.

## From source

With [uv](https://docs.astral.sh/uv/) and a copy of this repository, on any computer:

```bash
cd installer
uv run --no-project --with-requirements requirements.txt python -m lenlin_clock
```
