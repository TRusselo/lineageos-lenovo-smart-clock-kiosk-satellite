#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

DEVICE_PATH := device/lenovo/amber

# The APQ8053 is a 64-bit chip that Lenovo runs with a 32-bit kernel and
# userspace.
TARGET_ARCH := arm
TARGET_ARCH_VARIANT := armv8-a
TARGET_CPU_ABI := armeabi-v7a
TARGET_CPU_ABI2 := armeabi
TARGET_CPU_VARIANT := cortex-a53
TARGET_USES_64_BIT_BINDER := true

TARGET_NO_BOOTLOADER := true
TARGET_BOOTLOADER_BOARD_NAME := amber
TARGET_BOARD_PLATFORM := msm8953
BOARD_USES_QCOM_HARDWARE := true

# Kernel: a finished image and its headers (kernel/amber,
# scripts/extract-amber-blobs.sh). The source folder only holds the headers.
TARGET_KERNEL_ARCH := arm
TARGET_KERNEL_SOURCE := vendor/lenovo/amber/kernel-headers
TARGET_KERNEL_CONFIG := amber_defconfig
TARGET_KERNEL_CLANG_COMPILE := false
BOARD_KERNEL_IMAGE_NAME := zImage-dtb
TARGET_FORCE_PREBUILT_KERNEL := true
TARGET_PREBUILT_KERNEL := vendor/lenovo/amber/zImage-dtb

# Boot image, at Lenovo's addresses. The bootloader has the kernel mount the
# slot's system partition as the root, and only uses the ramdisk to start
# recovery. That is TWRP (recovery/, scripts/make-amber-recovery.py).
BOARD_KERNEL_BASE := 0x10000000
BOARD_KERNEL_PAGESIZE := 2048
BOARD_KERNEL_CMDLINE := console=ttyMSM0,115200,n8 androidboot.hardware=msm8x53
BOARD_KERNEL_CMDLINE += androidboot.boot_devices=soc/7824900.sdhci
BOARD_KERNEL_CMDLINE += firmware_class.path=/vendor/firmware
BOARD_KERNEL_CMDLINE += androidboot.selinux=permissive
BOARD_MKBOOTIMG_ARGS := --ramdisk_offset 0x01000000 --tags_offset 0x00000100
BOARD_MKBOOTIMG_ARGS += --ramdisk vendor/lenovo/amber/recovery-ramdisk.gz

# Partitions, two slots of each. The image writes boot, system, vendor, oem
# and vbmeta of one slot. The kernel's device tree has Android mount oem as
# /product, since system alone is too small. product is smaller than Lenovo's
# oem, so it also fits a repartitioned display (scripts/repartition-amber.py).
BOARD_BUILD_SYSTEM_ROOT_IMAGE := true
BOARD_FLASH_BLOCK_SIZE := 131072
BOARD_BOOTIMAGE_PARTITION_SIZE := 33554432
BOARD_SYSTEMIMAGE_PARTITION_SIZE := 536870912
BOARD_VENDORIMAGE_PARTITION_SIZE := 134217728
BOARD_PRODUCTIMAGE_PARTITION_SIZE := 321912832
BOARD_USERDATAIMAGE_PARTITION_SIZE := 1129041920
BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE := ext4
TARGET_COPY_OUT_VENDOR := vendor
TARGET_COPY_OUT_PRODUCT := product
TARGET_USERIMAGES_USE_EXT4 := true
TARGET_NO_RECOVERY := true

# system is small. Only Android's core ships precompiled: apps are compiled on
# the display instead, which makes the first start slower.
WITH_DEXPREOPT := true
WITH_DEXPREOPT_BOOT_IMG_AND_SYSTEM_SERVER_ONLY := true
DONT_UNCOMPRESS_PRIV_APPS_DEXS := true
BOARD_SYSTEMIMAGE_JOURNAL_SIZE := 0
# Room for 8192 files instead of 129024, whose table takes 31 MB.
BOARD_SYSTEMIMAGE_EXTFS_INODE_COUNT := 8192

# The mount points of Lenovo's own partitions, which stay as they are.
BOARD_ROOT_EXTRA_FOLDERS := bt_firmware dsp firmware persist

# The bootloader takes the root partition from the vbmeta image. Flag 1 turns
# the hash trees off, as Lenovo's own image does.
BOARD_AVB_ENABLE := true
BOARD_AVB_MAKE_VBMETA_IMAGE_ARGS += --flags 1

# Display: Qualcomm's open gralloc and hwcomposer with Lenovo's graphics
# driver.
TARGET_USES_ION := true
TARGET_USES_GRALLOC1 := true
TARGET_USES_HWC2 := true

# Wi-Fi (QCA9379, the driver is in the kernel)
BOARD_WLAN_DEVICE := qcwcn
WPA_SUPPLICANT_VERSION := VER_0_8_X
BOARD_WPA_SUPPLICANT_DRIVER := NL80211
BOARD_WPA_SUPPLICANT_PRIVATE_LIB := lib_driver_cmd_qcwcn
BOARD_HOSTAPD_DRIVER := NL80211
BOARD_HOSTAPD_PRIVATE_LIB := lib_driver_cmd_qcwcn
WIFI_DRIVER_FW_PATH_PARAM := "/sys/module/wlan/parameters/fwpath"
WIFI_DRIVER_FW_PATH_STA := "sta"
WIFI_DRIVER_FW_PATH_AP := "ap"
WIFI_HIDL_UNIFIED_SUPPLICANT_SERVICE_RC_ENTRY := true

# SELinux is permissive (the kernel command line). The policy labels the
# folders, the device nodes and the firmware partitions, for the day it enforces.
BOARD_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy
# pryond is in the system partition, so its policy is the system's.
BOARD_PLAT_PRIVATE_SEPOLICY_DIR += $(DEVICE_PATH)/sepolicy-system

# Lenovo's partition table code wants a function under a name Android 11 no
# longer has (shims/). Boot control, and with it the whole start, needs it.
TARGET_LD_SHIM_LIBS := /vendor/lib/librecovery_updater_msm.so|libsparse_shim.so

# Lenovo's Bluetooth library logs with a call that has one more argument now.
TARGET_LD_SHIM_LIBS += /vendor/lib/hw/android.hardware.bluetooth@1.0-impl-qti.so|libbase_shim.so

# The video libraries are Lenovo's (blobs/amber/files.txt). This leaves out the
# tree's own, which have the same names, and its audio code, which needs those.
# The audio HAL is ours (audio/).
USE_DEVICE_SPECIFIC_MEDIA := true
USE_DEVICE_SPECIFIC_AUDIO := true

# HIDL
DEVICE_MANIFEST_FILE += $(DEVICE_PATH)/manifest.xml
PRODUCT_ENFORCE_VINTF_MANIFEST_OVERRIDE := true

# The graphics driver's libraries are copied as they are.
BUILD_BROKEN_ELF_PREBUILT_PRODUCT_COPY_FILES := true

# Properties. All of them go in system: without the split the build leaves a
# vendor.prop out.
BOARD_PROPERTY_OVERRIDES_SPLIT_ENABLED := false
TARGET_SYSTEM_PROP += $(DEVICE_PATH)/system.prop
