/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <stdbool.h>
#include <stdint.h>

/* Proximity counts. They rise as something comes closer: 40 to 60 with nobody
 * there, 120 and more from about a foot away. */
#define PROXIMITY_NEAR 120
#define PROXIMITY_FAR 90

/* The BMA253's six data registers, at 4 g, to m/s2 along the screen's axes. */
void accel_convert(const uint8_t raw[6], float out[3]);

/* A VCNL4200 light count, at 100 ms, to lux in front of the glass. */
float light_convert(uint16_t count);

bool proximity_near(bool was_near, uint16_t count);
