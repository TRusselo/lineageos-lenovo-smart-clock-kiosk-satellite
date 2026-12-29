/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#include "convert.h"

#define GRAVITY 9.80665f

static float axis(const uint8_t* raw, float full) {
    /* 12 bits, at the top of the word. The rest are flags. */
    int16_t word = (int16_t)(raw[0] | raw[1] << 8);
    return (float)(word >> 4) * full / 2048 * GRAVITY;
}

bool accel_convert(uint8_t range, const uint8_t raw[6], float out[3]) {
    float full;
    switch (range & 0x0f) {
        case 0x03: full = 2; break;
        case 0x05: full = 4; break;
        case 0x08: full = 8; break;
        case 0x0c: full = 16; break;
        default: return false;
    }
    out[0] = -axis(raw + 2, full);
    out[1] = axis(raw, full);
    out[2] = axis(raw + 4, full);
    return true;
}

float light_convert(uint32_t count) {
    float value = (float)count;
    return count < 80 ? value / (25 - 24 * value / 80) : value;
}

uint16_t proximity_count(uint8_t low, uint8_t high) {
    if (high & 0x08) return 2047; /* more than it can count */
    return (uint16_t)((high & 0x07) << 8 | low);
}

bool proximity_near(bool was_near, uint16_t count) {
    return count >= PROXIMITY_NEAR || (was_near && count > PROXIMITY_FAR);
}
