/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <stdbool.h>
#include <stdint.h>

/* Proximity counts. They rise as something comes closer: 39 to 56 with
 * nothing there, 96 and more with a hand 2 cm above the top edge. */
#define PROXIMITY_NEAR 90
#define PROXIMITY_FAR 70

/* The BMA253's six data registers to m/s2. The chip's axes are the panel's,
 * which is mounted sideways: out has the axes of the clock on its base. range
 * is its register 0x0f. False when the chip has no such range. */
bool accel_convert(uint8_t range, const uint8_t raw[6], float out[3]);

/* An LTR-578 light count to lux, on Lenovo's scale. */
float light_convert(uint32_t count);

/* The two proximity registers to a count of 0 to 2047. */
uint16_t proximity_count(uint8_t low, uint8_t high);

bool proximity_near(bool was_near, uint16_t count);
