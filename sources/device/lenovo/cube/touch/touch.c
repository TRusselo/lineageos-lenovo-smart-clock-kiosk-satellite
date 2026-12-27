/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#include "touch.h"

#include <stdio.h>
#include <string.h>

bool parse_command(const char* line, struct command* command) {
    int range, threshold, on;
    char rest;

    if (sscanf(line, "set %i %i %c", &range, &threshold, &rest) == 2) {
        if (range != 0x03 && range != 0x05 && range != 0x08 && range != 0x0c) return false;
        if (threshold < 0 || threshold > 0xff || threshold & 0x20) return false;
        command->kind = SET;
        command->range = (uint8_t)range;
        command->threshold = (uint8_t)threshold;
        return true;
    }
    if (sscanf(line, "touch %i %c", &on, &rest) == 1 && (on == 0 || on == 1)) {
        command->kind = TOUCH;
        command->on = on;
        return true;
    }
    if (strncmp(line, "quit", 4) == 0 && strchr("\r\n", line[4])) {
        command->kind = QUIT;
        return true;
    }
    return false;
}

void tap_single(struct taps* taps, int64_t now) {
    if (taps->count < TAPS_MAX) taps->due[taps->count++] = now + TAP_WAIT_MS;
}

void tap_double(struct taps* taps) {
    taps->count = 0;
}

bool taps_due(struct taps* taps, int64_t now) {
    if (taps->count == 0 || now < taps->due[0]) return false;
    taps->count--;
    memmove(taps->due, taps->due + 1, (size_t)taps->count * sizeof(taps->due[0]));
    return true;
}

int taps_wait(const struct taps* taps, int64_t now) {
    if (taps->count == 0) return -1;
    return taps->due[0] > now ? (int)(taps->due[0] - now) : 0;
}
