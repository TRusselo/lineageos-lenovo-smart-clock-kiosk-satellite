#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

DEVICE_PATH := device/lenovo/cube

# The MT8167S is a 64-bit chip that Lenovo runs with a 64-bit kernel and a
# 32-bit userspace. Its Cortex-A35 cores take the Cortex-A53 tuning.
TARGET_ARCH := arm
TARGET_ARCH_VARIANT := armv8-a
TARGET_CPU_ABI := armeabi-v7a
TARGET_CPU_ABI2 := armeabi
TARGET_CPU_VARIANT := cortex-a53
TARGET_USES_64_BIT_BINDER := true

TARGET_NO_BOOTLOADER := true
TARGET_BOOTLOADER_BOARD_NAME := cube
TARGET_BOARD_PLATFORM := mt8167
MALLOC_SVELTE := true

# Kernel: a finished image, its modules and headers (kernel/cube,
# scripts/extract-cube-blobs.sh). The source folder only holds the headers.
TARGET_KERNEL_ARCH := arm64
TARGET_KERNEL_SOURCE := vendor/lenovo/cube/kernel-headers
TARGET_KERNEL_CONFIG := cube_defconfig
TARGET_KERNEL_CLANG_COMPILE := false
BOARD_KERNEL_IMAGE_NAME := Image.gz-dtb
TARGET_FORCE_PREBUILT_KERNEL := true
TARGET_PREBUILT_KERNEL := vendor/lenovo/cube/Image.gz-dtb

# Boot image, at Lenovo's addresses. The bootloader has the kernel mount the
# slot's system partition as the root, so the ramdisk is empty.
BOARD_KERNEL_BASE := 0x40078000
BOARD_KERNEL_PAGESIZE := 2048
# The bootloader passes on the first 99 characters of the command line and
# drops the rest. Android takes the storage device from the fstab's paths, and
# init.mt8167.rc sets the firmware folder.
BOARD_KERNEL_CMDLINE := bootopt=64S3,32N2,64N2
BOARD_KERNEL_CMDLINE += androidboot.hardware=mt8167
BOARD_KERNEL_CMDLINE += androidboot.selinux=permissive
BOARD_MKBOOTIMG_ARGS := --kernel_offset 0x00008000 --ramdisk_offset 0x14f88000
BOARD_MKBOOTIMG_ARGS += --tags_offset 0x0df88000 --header_version 0
BOARD_MKBOOTIMG_ARGS += --ramdisk $(DEVICE_PATH)/prebuilt/empty-ramdisk.gz

# Partitions, two slots of each. The image writes boot, system, vendor, oem
# and vbmeta of one slot. Android mounts oem as /product, since system alone
# is too small (configs/fstab.mt8167).
BOARD_BUILD_SYSTEM_ROOT_IMAGE := true
BOARD_FLASH_BLOCK_SIZE := 131072
BOARD_BOOTIMAGE_PARTITION_SIZE := 33554432
BOARD_SYSTEMIMAGE_PARTITION_SIZE := 536870912
BOARD_VENDORIMAGE_PARTITION_SIZE := 67108864
BOARD_PRODUCTIMAGE_PARTITION_SIZE := 524288000
BOARD_USERDATAIMAGE_PARTITION_SIZE := 1073741824
BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE := ext4
TARGET_COPY_OUT_VENDOR := vendor
TARGET_COPY_OUT_PRODUCT := product
TARGET_USERIMAGES_USE_EXT4 := true
TARGET_NO_RECOVERY := true

# system is small. Only Android's core ships precompiled: apps are compiled on
# the clock instead, which makes the first start slower.
WITH_DEXPREOPT := true
WITH_DEXPREOPT_BOOT_IMG_AND_SYSTEM_SERVER_ONLY := true
DONT_UNCOMPRESS_PRIV_APPS_DEXS := true
BOARD_SYSTEMIMAGE_JOURNAL_SIZE := 0
# Room for 8192 files instead of 129024, whose table takes 31 MB.
BOARD_SYSTEMIMAGE_EXTFS_INODE_COUNT := 8192

# The bootloader takes the root partition from the vbmeta image. It marks the
# slot as broken unless vbmeta looks like Lenovo's: rollback index 1, flags 0
# and the descriptors of oem_bootloader, oem and factory, which come from
# Lenovo's own vbmeta. Unlocked, it starts the build's test key.
BOARD_AVB_ENABLE := true
BOARD_AVB_ROLLBACK_INDEX := 1
BOARD_AVB_MAKE_VBMETA_IMAGE_ARGS += --include_descriptors_from_image vendor/lenovo/cube/vbmeta-stock.img

# Display: Lenovo's PowerVR driver, gralloc and hwcomposer.
TARGET_USES_ION := true
TARGET_USES_HWC2 := true
NUM_FRAMEBUFFER_SURFACE_BUFFERS := 3

# Wi-Fi (MT7668, the HAL from hardware/mediatek/mt76xx). The driver is a
# module that powers the chip itself.
BOARD_WLAN_DEVICE := MediaTek
BOARD_MEDIATEK_COMBO_CHIP := mt76xx
WPA_SUPPLICANT_VERSION := VER_0_8_X
BOARD_WPA_SUPPLICANT_DRIVER := NL80211
BOARD_HOSTAPD_DRIVER := NL80211
BOARD_WPA_SUPPLICANT_PRIVATE_LIB := lib_driver_cmd_mtk
BOARD_HOSTAPD_PRIVATE_LIB := lib_driver_cmd_mtk
WIFI_HIDL_UNIFIED_SUPPLICANT_SERVICE_RC_ENTRY := true

# Bluetooth (MT7668, libbt-vendor from hardware/mediatek/mt76xx)
BOARD_HAVE_BLUETOOTH := true
BOARD_BLUETOOTH_BDROID_BUILDCFG_INCLUDE_DIR := $(DEVICE_PATH)/bluetooth

# SELinux is permissive (the kernel command line).
BOARD_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy
# The wake word service (common/pryond) is part of system.
BOARD_PLAT_PRIVATE_SEPOLICY_DIR += $(DEVICE_PATH)/sepolicy-system

# Lenovo's libraries take functions from Android 8.1's libutils and libbase
# that live elsewhere in Android 11 or have one more argument (shims/).
TARGET_LD_SHIM_LIBS := /vendor/lib/libsrv_um.so|libutilscallstack.so
TARGET_LD_SHIM_LIBS += /vendor/lib/libion_ulit.so|libutilscallstack.so
TARGET_LD_SHIM_LIBS += /vendor/lib/hw/gralloc.mt8167.so|libutilscallstack.so
TARGET_LD_SHIM_LIBS += /vendor/lib/hw/hwcomposer.mt8167.so|libutilscallstack.so
TARGET_LD_SHIM_LIBS += /vendor/lib/libaudiomap.so|libbase_shim.so

# HIDL
DEVICE_MANIFEST_FILE += $(DEVICE_PATH)/manifest.xml
PRODUCT_ENFORCE_VINTF_MANIFEST_OVERRIDE := true

# Lenovo's libraries are copied as they are.
BUILD_BROKEN_ELF_PREBUILT_PRODUCT_COPY_FILES := true

# Properties. All of them go in system: without the split the build leaves a
# vendor.prop out.
BOARD_PROPERTY_OVERRIDES_SPLIT_ENABLED := false
TARGET_SYSTEM_PROP += $(DEVICE_PATH)/system.prop
