# Lenovo Smart Clock changelog

## 2026.12.9-r1 - 2026-12-30

### From upstream's [crown-2026.12.9](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite/releases/tag/crown-2026.12.9)
- Fixed: **Bluetooth LE iBeacon broadcasting and offloaded BLE scan filtering.** The Bluetooth stack was built with Android 11's `BLE_VND_INCLUDED` flag off, so `HCI_BLE_VENDOR_CAP` (`0xFD53`) was never queried and `isMultipleAdvertisementSupported()` always returned `false`. `BLE_VND_INCLUDED` and Bluetooth 5 advertising set count reporting are now enabled, exposing the controller's multi-advertising slots for iBeacon broadcasting in Kiosk Satellite as well as offloaded BLE scan filters and RPA offloading for the Bluetooth proxy.

## 2026.12.8-r3 - 2026-12-30

### Added
- **The clock updates itself.** A new release shows up as the clock's **Firmware** update in Home Assistant and under **About > System** in Kiosk Satellite. The clock writes it next to the running system and restarts into it. If the new system does not start, the clock goes back to the one before. To get this version on a clock with 2026.12.8-r1, run `lenlin-clock` once more and type `update`.
- **LineageOS's Updater**, in Settings > System, for a clock without Kiosk Satellite. It is off while Kiosk Satellite is installed, which shows updates itself.

### Installer
- `lenlin-clock` 0.1.1 also updates a clock that has updated itself. Older versions cannot.

## 2026.12.8-r1 - 2026-12-29

### Added
- **LineageOS 18.1 for the Lenovo Smart Clock (CD-24501F)**, with the Kiosk Satellite Edition layer of the Echo Shows. It runs on one clock so far.
- **Kiosk Satellite knows the clock.** With Kiosk Satellite 2026.12.42 or newer, it shows this image's own name and source, draws with the renderer that works on the clock from its first start, hides Battery Saver, and is the home screen on a fresh install.
- **Widevine L3**, for apps and websites that ask for it.
- **Sensors.** Android gets the clock's motion, light and proximity sensors, so the screen can turn with the clock and dim with the room.
- **adb only lets in computers you approved.** The computer you install with is approved already. The clock's screen asks about any other.
- **Taps on the case** reach the Lenovo Clock Touch plugin without root. The plugin is still being adjusted for this system. `lenlin-clock` installs it from its own repository once it has a version for LineageOS (0.6.2), and Kiosk Satellite then shows its updates.
- **The picture starts the right way up**, from the boot animation on.

### Known gaps
- Updates need the installer, `lenlin-clock`.
