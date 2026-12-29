# Lenovo Smart Clock changelog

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
