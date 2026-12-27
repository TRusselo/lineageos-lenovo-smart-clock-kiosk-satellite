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

/* A single tap is told after this long without a double one, as in Lenovo's
 * own app. */
#define TAP_WAIT_MS 330
#define TAPS_MAX 8
struct taps {
    int64_t due[TAPS_MAX];
    int count;
};
void tap_single(struct taps* taps, int64_t now);
void tap_double(struct taps* taps);
/* Whether a single tap is due. Takes it out. */
bool taps_due(struct taps* taps, int64_t now);
/* Milliseconds until the next one is, or -1. */
int taps_wait(const struct taps* taps, int64_t now);
