/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#include "convert.h"

#define ACCEL_G_PER_COUNT 0.00195f
#define GRAVITY 9.80665f

#define LUX_PER_COUNT 0.012f
#define GLASS 0.035f /* how much light the glass lets through */

static float axis(const uint8_t* raw) {
    /* 12 bits, at the top of the word. The rest are flags. */
    int16_t word = (int16_t)(raw[0] | raw[1] << 8);
    return (float)(word >> 4) * ACCEL_G_PER_COUNT * GRAVITY;
}

void accel_convert(const uint8_t raw[6], float out[3]) {
    /* The chip is mounted a quarter turn from the screen. */
    out[0] = -axis(raw + 2);
    out[1] = axis(raw);
    out[2] = axis(raw + 4);
}

float light_convert(uint16_t count) {
    return (float)count * LUX_PER_COUNT / GLASS;
}

bool proximity_near(bool was_near, uint16_t count) {
    return count >= PROXIMITY_NEAR || (was_near && count > PROXIMITY_FAR);
}
