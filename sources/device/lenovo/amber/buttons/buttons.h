/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

struct button {
    int fd;      /* the pin's value file, which reads 1 while pressed */
    int key;     /* the Linux key code it stands for */
    int pressed; /* as last reported */
};

/* Reads every button and reports those that changed. Returns how many did. */
int buttons_update(struct button* buttons, int count,
                   void (*report)(void* context, int key, int pressed), void* context);
