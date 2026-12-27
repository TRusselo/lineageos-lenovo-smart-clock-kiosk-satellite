# Kernel for the Lenovo Smart Clock

Linux 4.4.95 for the MT8167S, built apart from Android with `build.sh` from [deadman96385/android_kernel_lenovo_mt8167s](https://github.com/deadman96385/android_kernel_lenovo_mt8167s) at `a9e681a8e4aa612733df79acc360c730f9f791f0`. The image build takes the finished package, which `blobs/cube/kernel.txt` names with its sha256.

- `config`: the configuration it was built with.
- `cube-los181.fragment`: what Android 11 needs on top of the Android 9 port's configuration.
- `patches/`: changes to the source.
- `headers.mk`: hands the packaged headers to LineageOS's build.

`build.sh` writes `cube-kernel-<version>.tar.gz`, with `Image.gz-dtb`, the Wi-Fi and Bluetooth modules and the kernel headers. Put it in `workspace/downloads/cube/`, or in the package registry of the GitLab project that builds the image, as `cube-kernel/<version>/<file>`.
