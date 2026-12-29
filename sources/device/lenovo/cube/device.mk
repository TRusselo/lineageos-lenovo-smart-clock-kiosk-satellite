#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

# Android Things 8.1. The kernel counts network traffic with qtaguid, which
# Android 11 only uses on devices this old. The image has a vendor partition
# but none of Treble's separation: everything in it is built together.
PRODUCT_SHIPPING_API_LEVEL := 27
PRODUCT_FULL_TREBLE_OVERRIDE := false

PRODUCT_MINIMIZE_JAVA_DEBUG_INFO := true

PRODUCT_BUILD_SYSTEM_IMAGE := true
PRODUCT_BUILD_VENDOR_IMAGE := true
PRODUCT_BUILD_PRODUCT_IMAGE := true
PRODUCT_BUILD_VBMETA_IMAGE := true

# 1 GB of memory, as on the Echo Show 5
$(call inherit-product, frameworks/native/build/tablet-7in-hdpi-1024-dalvik-heap.mk)

# Screen: a 480x800 panel used on its side, at Lenovo's density. The window
# manager turns the picture (overlay/), as Lenovo's system does.
PRODUCT_AAPT_CONFIG := normal
PRODUCT_AAPT_PREF_CONFIG := hdpi
TARGET_SCREEN_DENSITY := 240
TARGET_SCREEN_HEIGHT := 480
TARGET_SCREEN_WIDTH := 800

PRODUCT_SOONG_NAMESPACES += \
    $(LOCAL_PATH) \
    $(LOCAL_PATH)/smartclockd

# Audio: Lenovo's HAL (blobs/cube/files.txt) in Android's service.
PRODUCT_PACKAGES += \
    android.hardware.audio@2.0-impl \
    android.hardware.audio.effect@2.0-impl \
    android.hardware.audio.service \
    audio.a2dp.default \
    audio.r_submix.default \
    libaudioroute \
    libbase_shim \
    libtinyalsa

PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/audio/audio_mapping.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_mapping.xml \
    $(LOCAL_PATH)/configs/audio/audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/a2dp_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/a2dp_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/r_submix_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/r_submix_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/audio_policy_volumes.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_volumes.xml \
    frameworks/av/services/audiopolicy/config/default_volume_tables.xml:$(TARGET_COPY_OUT_VENDOR)/etc/default_volume_tables.xml

# The speaker amplifier, the microphones' converter, the volume buttons and
# the mute switch, which no kernel driver handles (smartclockd/).
PRODUCT_PACKAGES += \
    smartclockd

# Bluetooth
PRODUCT_PACKAGES += \
    android.hardware.bluetooth@1.0-impl \
    android.hardware.bluetooth@1.0-service \
    cube-btmac \
    libbt-vendor

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.bluetooth.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth.xml \
    frameworks/native/data/etc/android.hardware.bluetooth_le.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth_le.xml

# Boot control: init.mt8167.rc marks the slot as good once Android is up.
# The bootloader otherwise gives up on it after a few starts.
PRODUCT_PACKAGES += \
    android.hardware.boot@1.0-impl \
    android.hardware.boot@1.0-service \
    bootctl \
    bootctrl.avb

# Display: Lenovo's gralloc, hwcomposer and PowerVR driver
# (blobs/cube/files.txt) in Android's services.
PRODUCT_PACKAGES += \
    android.hardware.graphics.allocator@2.0-impl \
    android.hardware.graphics.allocator@2.0-service \
    android.hardware.graphics.composer@2.1-impl \
    android.hardware.graphics.composer@2.1-service \
    android.hardware.graphics.mapper@2.0-impl \
    android.hardware.memtrack@1.0-impl \
    android.hardware.memtrack@1.0-service \
    libion \
    libutilscallstack

# Backlight
PRODUCT_PACKAGES += \
    android.hardware.light@2.0-impl \
    android.hardware.light@2.0-service

# Codecs: Android's own, in software.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/media/media_codecs.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs.xml

# Widevine, software only (blobs/cube/widevine.txt), with the library it was
# built against.
PRODUCT_PACKAGES += \
    libprotobuf-cpp-lite-3.9.1

PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/drm/cube_widevine.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/cube_widevine.rc

# No configstore HAL: SurfaceFlinger takes its settings from properties.
PRODUCT_PACKAGES += \
    disable_configstore

# Gatekeeper and keymaster in software: the image does not use the TEE.
PRODUCT_PACKAGES += \
    android.hardware.gatekeeper@1.0-service.software \
    android.hardware.keymaster@4.1-service

# Health, without a battery the kernel may make up
PRODUCT_PACKAGES += \
    android.hardware.health@2.1-impl-cube \
    android.hardware.health@2.1-service

# Init. The kernel's device tree names no partitions to mount, so Android's
# first stage takes them from the fstab in the root.
PRODUCT_PACKAGES += \
    cube-setup \
    cube-update \
    init.mt8167.rc \
    init.mt8167.usb.rc

PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/fstab.mt8167:$(TARGET_COPY_OUT_ROOT)/fstab.mt8167 \
    $(LOCAL_PATH)/configs/fstab.mt8167:$(TARGET_COPY_OUT_VENDOR)/etc/fstab.mt8167 \
    $(LOCAL_PATH)/init/ueventd.mt8167.rc:$(TARGET_COPY_OUT_VENDOR)/ueventd.rc

# The network stack and tethering inside system_server, as on the Echos.
PRODUCT_PACKAGES += \
    InProcessNetworkStack \
    com.android.tethering.inprocess

# Android's features, without the parts the clock does not have.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/permissions/cube-unavailable.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/cube-unavailable.xml \
    frameworks/native/data/etc/android.hardware.touchscreen.multitouch.distinct.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.touchscreen.multitouch.distinct.xml \
    frameworks/native/data/etc/tablet_core_hardware.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/tablet_core_hardware.xml

# The touchscreen, under the name its kernel driver gives.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/idc/mtk-tpd.idc:$(TARGET_COPY_OUT_VENDOR)/usr/idc/mtk-tpd.idc

# Sensors (sensors/), and taps on the case for the Lenovo Clock Touch plugin of
# Kiosk Satellite (touch/)
PRODUCT_PACKAGES += \
    android.hardware.sensors@1.0-impl \
    android.hardware.sensors@1.0-service \
    clocktouchd \
    sensors.mt8167

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.sensor.accelerometer.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.accelerometer.xml \
    frameworks/native/data/etc/android.hardware.sensor.light.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.light.xml \
    frameworks/native/data/etc/android.hardware.sensor.proximity.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.proximity.xml

# USB
PRODUCT_PACKAGES += \
    android.hardware.usb@1.0-service.basic

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.usb.accessory.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.usb.accessory.xml

# Wi-Fi
PRODUCT_PACKAGES += \
    android.hardware.wifi@1.0-service \
    hostapd \
    libwifi-hal \
    wpa_supplicant

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.wifi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.xml \
    $(LOCAL_PATH)/configs/wifi/wpa_supplicant.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant.conf \
    $(LOCAL_PATH)/configs/wifi/wpa_supplicant_overlay.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant_overlay.conf

# Overlays, built into their packages as the layer's are (show.mk). A product
# overlay, because LineageOS's are and would win over a device overlay.
PRODUCT_PACKAGE_OVERLAYS += \
    $(LOCAL_PATH)/overlay

PRODUCT_ENFORCE_RRO_EXCLUDED_OVERLAYS += \
    $(LOCAL_PATH)/overlay

# Lenovo's drivers, firmware and the kernel's modules (blobs/cube).
$(call inherit-product, vendor/lenovo/cube/cube-vendor.mk)
