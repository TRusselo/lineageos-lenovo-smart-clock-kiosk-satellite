/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#include "buttons.h"

#include <unistd.h>

int buttons_update(struct button* buttons, int count,
                   void (*report)(void* context, int key, int pressed), void* context) {
    int changed = 0;

    for (int i = 0; i < count; i++) {
        char value;
        if (pread(buttons[i].fd, &value, 1, 0) != 1) continue;
        int pressed = value == '1';
        if (pressed == buttons[i].pressed) continue;
        buttons[i].pressed = pressed;
        report(context, buttons[i].key, pressed);
        changed++;
    }
    return changed;
}
