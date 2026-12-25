# Lenovo Smart Display 8 changelog

## Unreleased

### Added
- The first LineageOS 18.1 image for the Lenovo Smart Display 8 (SD-8501F, amber). It starts on a display from slot B in about 30 seconds, with sound, touch and Wi-Fi.
- The volume buttons.
- The motion sensor, which turns the picture with the display, and the light and proximity sensors.
- The camera.
- An optional script that gives user storage and the system the space of Lenovo's system. The product partition is now 307 MB, so images fit both ways.

### Fixed
- The first start waited forever for boot control: Lenovo's library wants `sparse_crc32`, which Android 11 only has under another name.
- Nothing could play: the codec service was not in the manifest and had no codec list.
- The screen came up in portrait and went back to it at every start.
- The microphones were too quiet: they are now 24 dB louder in the sound chip. Lower Kiosk Satellite's microphone gain by as much if you had raised it.

### Known gaps
- No Bluetooth or hardware video decoding.
- No recovery. Do not use a factory reset from Android's settings: it restarts into recovery.
- SELinux is permissive, and adb over USB does not ask for a key.
