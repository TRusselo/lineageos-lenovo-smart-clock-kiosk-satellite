#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

ifeq ($(TARGET_DEVICE),amber)

LOCAL_PATH := $(call my-dir)

# Lenovo's camera service only looks for its settings in /system/etc/camera.
include $(CLEAR_VARS)
LOCAL_MODULE := amber_camera_settings
LOCAL_POST_INSTALL_CMD := mkdir -p $(TARGET_OUT)/etc && ln -sfn /vendor/etc/camera $(TARGET_OUT)/etc/camera
include $(BUILD_PHONY_PACKAGE)

endif
