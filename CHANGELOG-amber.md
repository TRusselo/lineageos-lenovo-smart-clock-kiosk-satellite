# Lenovo Smart Display 8 changelog

## Unreleased

### Added
- The first LineageOS 18.1 image for the Lenovo Smart Display 8 (SD-8501F, amber). It starts on a display from slot B in about 30 seconds, with sound, touch and Wi-Fi.
- The volume buttons.

### Fixed
- The first start waited forever for boot control: Lenovo's library wants `sparse_crc32`, which Android 11 only has under another name.
- Nothing could play: the codec service was not in the manifest and had no codec list.
- The screen came up in portrait and went back to it at every start.
- The microphones were too quiet: they are now 24 dB louder in the sound chip. Lower Kiosk Satellite's microphone gain by as much if you had raised it.

### Known gaps
- No automatic rotation: the motion sensor (BMA220) has no driver yet.
- No Bluetooth, camera, light sensor, camera switch or hardware video decoding.
- No recovery. Do not use a factory reset from Android's settings: it restarts into recovery.
- SELinux is permissive, and adb over USB does not ask for a key.
