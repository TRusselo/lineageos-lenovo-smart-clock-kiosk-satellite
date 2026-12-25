/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <stdint.h>

/* Writes one register. Returns 0 when the amplifier took it. */
typedef int (*amp_write_t)(void* cookie, uint8_t reg, uint8_t value);

/*
 * Writes the register table in the file, pairs of register and value, in
 * order. Returns how many it wrote, or a negative errno. A table that is not
 * whole is not written at all, and the first write that keeps failing ends
 * it: the registers are paged, so the ones after it could land anywhere.
 */
int amp_write_table(const char* path, amp_write_t write_reg, void* cookie);

/*
 * Runs attempt until it returns 0, at most tries times and pause_us apart.
 * Returns what the last one did.
 */
int amp_set_up(int tries, unsigned int pause_us, int (*attempt)(void*), void* cookie);
