/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <stdbool.h>
#include <stdint.h>

/* What an app may say to clocktouchd, a line each. */
struct command {
    enum { SET, TOUCH, QUIT } kind;
    uint8_t range;     /* the BMA253's register 0x0f */
    uint8_t threshold; /* its register 0x2b, the tap's strength */
    bool on;
};
bool parse_command(const char* line, struct command* command);

/* The chip's register 0x16 with its single taps on and its double ones off. */
uint8_t only_single_taps(uint8_t value);
