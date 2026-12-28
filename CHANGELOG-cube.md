# Lenovo Smart Clock changelog

## Unreleased

### Added
- **LineageOS 18.1 for the Lenovo Smart Clock (CD-24501F)**, with the Kiosk Satellite Edition layer of the Echo Shows. It starts on a clock, with picture, Wi-Fi and Kiosk Satellite. Turning the screen works on a clock too. The microphones do not in the first test build: no app could record, and one of the two channels would have been noise. Both are fixed here.
- **Kiosk Satellite knows the clock.** With Kiosk Satellite 2026.12.42 or newer, it shows this image's own name and source, draws with the renderer that works on the clock from its first start, hides Battery Saver, and is the home screen on a fresh install.
- **Widevine L3**, for apps and websites that ask for it.
- **Sensors.** Android gets the clock's motion, light and proximity sensors, so the screen can turn with the clock and dim with the room.
- **Taps on the case**, for the Lenovo Clock Touch plugin. It needs version 0.6.1 or newer, and no root.
