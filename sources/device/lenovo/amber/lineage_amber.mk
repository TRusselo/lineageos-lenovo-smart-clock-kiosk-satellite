#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

# adb over USB without a key prompt, until the first image is known to show a
# screen that can answer one.
WITH_ADB_INSECURE := true

$(call inherit-product, $(SRC_TARGET_DIR)/product/generic_no_telephony.mk)
$(call inherit-product, device/lenovo/amber/device.mk)
$(call inherit-product, vendor/lineage/config/common_mini_tablet_wifionly.mk)

# The Kiosk Satellite Edition layer of the Echo Shows. The echo canceller it
# brings for some of them loads into Amazon's MT8163 audio HAL.
ECHO_SHOW_AMZNAEC := false
$(call inherit-product, vendor/kiosk-satellite/config/common.mk)
$(call inherit-product, vendor/kiosk-satellite/config/show.mk)
$(call inherit-product, device/kiosk-satellite/amber/device.mk)

PRODUCT_NAME := lineage_amber
PRODUCT_DEVICE := amber
PRODUCT_MANUFACTURER := Lenovo
PRODUCT_BRAND := google
# (KS) shows in Home Assistant and on the router that the display runs this
# image.
PRODUCT_MODEL := Smart Display 8 (KS)
PRODUCT_CHARACTERISTICS := tablet,nosdcard
PRODUCT_LOCALES := en_US
