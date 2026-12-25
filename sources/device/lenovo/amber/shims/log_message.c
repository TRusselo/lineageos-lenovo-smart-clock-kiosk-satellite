/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 *
 * Lenovo's Bluetooth library logs through Android 8's
 * android::base::LogMessage(file, line, id, severity, error). Android 11's
 * takes a tag before the error.
 */

#include <stddef.h>

void* _ZN7android4base10LogMessageC1EPKcjNS0_5LogIdENS0_11LogSeverityES3_i(
        void* self, const char* file, unsigned int line, int id, int severity, const char* tag, int error);

void* _ZN7android4base10LogMessageC1EPKcjNS0_5LogIdENS0_11LogSeverityEi(
        void* self, const char* file, unsigned int line, int id, int severity, int error);

void* _ZN7android4base10LogMessageC1EPKcjNS0_5LogIdENS0_11LogSeverityEi(
        void* self, const char* file, unsigned int line, int id, int severity, int error) {
    return _ZN7android4base10LogMessageC1EPKcjNS0_5LogIdENS0_11LogSeverityES3_i(
            self, file, line, id, severity, NULL, error);
}
