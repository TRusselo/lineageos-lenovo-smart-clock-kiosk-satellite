#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

# adb without a key prompt, until the first image is known to show a screen
# that can answer one.
WITH_ADB_INSECURE := true

$(call inherit-product, $(SRC_TARGET_DIR)/product/generic_no_telephony.mk)
$(call inherit-product, device/lenovo/cube/device.mk)
$(call inherit-product, vendor/lineage/config/common_mini_tablet_wifionly.mk)

# The Kiosk Satellite Edition layer of the Echo Shows, without the echo
# canceller for Amazon's MT8163 audio HAL, and without system updates: the
# clock has no recovery to install them from.
ECHO_SHOW_AMZNAEC := false
ECHO_SHOW_OTA := false
$(call inherit-product, vendor/kiosk-satellite/config/common.mk)
$(call inherit-product, vendor/kiosk-satellite/config/show.mk)
$(call inherit-product, device/kiosk-satellite/cube/device.mk)

PRODUCT_NAME := lineage_cube
PRODUCT_DEVICE := cube
PRODUCT_MANUFACTURER := Lenovo
PRODUCT_BRAND := google
# (KS) shows in Home Assistant and on the router that the clock runs this
# image.
PRODUCT_MODEL := Smart Clock (KS)
PRODUCT_CHARACTERISTICS := tablet,nosdcard
PRODUCT_LOCALES := en_US
