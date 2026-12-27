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

$(call inherit-product, frameworks/native/build/tablet-7in-xhdpi-2048-dalvik-heap.mk)

# Screen: an 800x1280 panel mounted sideways, at Lenovo's density.
PRODUCT_AAPT_CONFIG := normal
PRODUCT_AAPT_PREF_CONFIG := xhdpi
TARGET_SCREEN_DENSITY := 300
TARGET_SCREEN_HEIGHT := 800
TARGET_SCREEN_WIDTH := 1280

PRODUCT_SOONG_NAMESPACES += \
    $(LOCAL_PATH)

# Audio: our own HAL on the kernel's sound card (audio/). It writes the
# amplifier's settings, which extract-amber-blobs.sh takes from Lenovo's app.
PRODUCT_PACKAGES += \
    android.hardware.audio@2.0-impl \
    android.hardware.audio.effect@2.0-impl \
    android.hardware.audio.service \
    audio.a2dp.default \
    audio.primary.amber \
    audio.r_submix.default

PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/audio/audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/a2dp_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/a2dp_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/r_submix_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/r_submix_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/audio_policy_volumes.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_volumes.xml \
    frameworks/av/services/audiopolicy/config/default_volume_tables.xml:$(TARGET_COPY_OUT_VENDOR)/etc/default_volume_tables.xml

# Bluetooth: Lenovo's service (blobs/amber/files.txt), with an adapter for a
# function Android 11 changed (shims/) and the two libraries that are empty now.
PRODUCT_PACKAGES += \
    libbase_shim \
    libhidltransport \
    libhwbinder

PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/bluetooth/amber_bluetooth.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/amber_bluetooth.rc \
    frameworks/native/data/etc/android.hardware.bluetooth.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth.xml \
    frameworks/native/data/etc/android.hardware.bluetooth_le.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth_le.xml

# Widevine (blobs/amber/widevine.txt), with the library it was built against.
PRODUCT_PACKAGES += \
    libprotobuf-cpp-lite-3.9.1

PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/drm/amber_widevine.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/amber_widevine.rc

# Boot control: init.msm8x53.rc marks the slot as good once Android is up.
# The bootloader otherwise goes to the other slot after a few starts.
PRODUCT_PACKAGES += \
    android.hardware.boot@1.0-impl \
    android.hardware.boot@1.0-service \
    bootctl \
    libsparse_shim

# Display
PRODUCT_PACKAGES += \
    android.hardware.graphics.allocator@2.0-impl \
    android.hardware.graphics.allocator@2.0-service \
    android.hardware.graphics.composer@2.1-impl \
    android.hardware.graphics.composer@2.1-service \
    android.hardware.graphics.mapper@2.0-impl-2.1 \
    android.hardware.memtrack@1.0-impl \
    android.hardware.memtrack@1.0-service \
    gralloc.msm8953 \
    hwcomposer.msm8953 \
    libtinyxml \
    memtrack.msm8953

# The touchscreen is mounted sideways, as the panel is (system.prop). Android finds the file by the name
# the kernel driver gives: Himax, Goodix, FocalTech or Elan.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/idc/himax-touchscreen.idc:$(TARGET_COPY_OUT_VENDOR)/usr/idc/himax-touchscreen.idc \
    $(LOCAL_PATH)/configs/idc/goodix-ts.idc:$(TARGET_COPY_OUT_VENDOR)/usr/idc/goodix-ts.idc \
    $(LOCAL_PATH)/configs/idc/fts_ts.idc:$(TARGET_COPY_OUT_VENDOR)/usr/idc/fts_ts.idc \
    $(LOCAL_PATH)/configs/idc/Elan_Touchscreen.idc:$(TARGET_COPY_OUT_VENDOR)/usr/idc/Elan_Touchscreen.idc

# The volume buttons, which no kernel driver reads (buttons/).
PRODUCT_PACKAGES += \
    amber_buttons

# Codecs: the chip's video decoders through Lenovo's libraries
# (blobs/amber/files.txt), and Android's own in software for the rest.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/media/mediacodec.policy:$(TARGET_COPY_OUT_VENDOR)/etc/seccomp_policy/mediacodec.policy \
    $(LOCAL_PATH)/configs/media/media_codecs.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs.xml

# Camera: Lenovo's service and HAL (blobs/amber/files.txt), our settings.
PRODUCT_PACKAGES += \
    amber_camera_settings \
    android.hardware.camera.provider@2.4-impl \
    android.hardware.camera.provider@2.4-service

PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/camera/amber_camera.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/amber_camera.rc \
    $(LOCAL_PATH)/camera/camera_config.xml:$(TARGET_COPY_OUT_VENDOR)/etc/camera/camera_config.xml \
    frameworks/native/data/etc/android.hardware.camera.front.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.front.xml

# Backlight
PRODUCT_PACKAGES += \
    android.hardware.light@2.0-impl \
    android.hardware.light@2.0-service \
    lights.msm8953

# No configstore HAL: SurfaceFlinger takes its settings from properties.
PRODUCT_PACKAGES += \
    disable_configstore

# Gatekeeper and keymaster in software: the image does not use the TEE.
PRODUCT_PACKAGES += \
    android.hardware.gatekeeper@1.0-service.software \
    android.hardware.keymaster@4.1-service

# Health, without the battery the charger chip's driver makes up
PRODUCT_PACKAGES += \
    android.hardware.health@2.1-impl-amber \
    android.hardware.health@2.1-service

# Init
PRODUCT_PACKAGES += \
    init.msm8x53.rc \
    init.msm8x53.usb.rc

PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/fstab.msm8x53:$(TARGET_COPY_OUT_VENDOR)/etc/fstab.msm8x53 \
    $(LOCAL_PATH)/init/ueventd.msm8x53.rc:$(TARGET_COPY_OUT_VENDOR)/ueventd.rc

# The network stack and tethering inside system_server, as on the Echos.
PRODUCT_PACKAGES += \
    InProcessNetworkStack \
    com.android.tethering.inprocess

# Android's features, without the parts this image has no driver for yet.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/permissions/amber-unavailable.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/amber-unavailable.xml \
    frameworks/native/data/etc/android.hardware.opengles.aep.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.opengles.aep.xml \
    frameworks/native/data/etc/android.hardware.touchscreen.multitouch.jazzhand.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.touchscreen.multitouch.jazzhand.xml \
    frameworks/native/data/etc/android.hardware.vulkan.level-1.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.vulkan.level-1.xml \
    frameworks/native/data/etc/android.hardware.vulkan.version-1_0_3.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.vulkan.version-1_0_3.xml \
    frameworks/native/data/etc/tablet_core_hardware.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/tablet_core_hardware.xml

# Sensors: our own HAL for the motion and light chips (sensors/).
PRODUCT_PACKAGES += \
    android.hardware.sensors@1.0-impl \
    android.hardware.sensors@1.0-service \
    sensors.amber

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
    wpa_supplicant \
    wpa_supplicant.conf

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.wifi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.xml \
    $(LOCAL_PATH)/configs/wifi/wpa_supplicant_overlay.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant_overlay.conf

# Overlays, built into their packages as the layer's are (show.mk). A product
# overlay, because LineageOS's are and would win over a device overlay.
PRODUCT_PACKAGE_OVERLAYS += \
    $(LOCAL_PATH)/overlay

PRODUCT_ENFORCE_RRO_EXCLUDED_OVERLAYS += \
    $(LOCAL_PATH)/overlay

# Lenovo's drivers and firmware (blobs/amber).
$(call inherit-product, vendor/lenovo/amber/amber-vendor.mk)
