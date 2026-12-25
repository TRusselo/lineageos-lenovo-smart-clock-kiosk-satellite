# The Lenovo Smart Display 8 kernel

Linux 4.9.112 from Google's [qcom-msm-v4.9](https://android.googlesource.com/platform/hardware/bsp/kernel/qcom/qcom-msm-v4.9), tag `android-o-mr1-iot-release-smart-display-r40.1J`, which includes the Wi-Fi driver. The image build does not compile it. It takes the package `blobs/amber/kernel.txt` names: `amber-kernel/zImage-dtb` and `amber-kernel/include`, the output of `make headers_install`.

To build it:

1. Check out the tag and apply `patches/` in order.
2. Use `config`, which is Lenovo's own configuration with the serial console and `amber-los181.fragment` for Android 11.
3. Build `zImage-dtb` and `headers_install` with GNU Make 4.3 and LineageOS's arm GCC 4.9, `ARCH=arm`, `CROSS_COMPILE=arm-linux-androideabi-`. Make 4.4 breaks the audio and Wi-Fi makefiles.

Patches:

- `0001` stops the Wi-Fi driver from crashing on an access point with 802.11k beacon tables.
- `0002` has Android mount the `oem` partition as `/product`, and leaves out verified boot for `vendor`.
