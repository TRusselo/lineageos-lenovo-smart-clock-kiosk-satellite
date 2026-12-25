/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 *
 * Lenovo's librecovery_updater_msm.so, which boot control uses to read and
 * write the partition table, wants sparse_crc32 under its C name. Android 11's
 * libsparse only has it under a C++ name.
 */

#include <stddef.h>
#include <stdint.h>

uint32_t sparse_crc32(uint32_t crc_in, const void* buf, size_t size) {
    const uint8_t* p = (const uint8_t*)buf;
    uint32_t crc = ~crc_in;

    while (size--) {
        crc ^= *p++;
        for (int bit = 0; bit < 8; bit++) crc = (crc >> 1) ^ (0xedb88320u & -(crc & 1));
    }
    return ~crc;
}
