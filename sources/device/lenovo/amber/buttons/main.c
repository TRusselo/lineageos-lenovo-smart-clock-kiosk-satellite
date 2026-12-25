/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * The volume buttons of the Lenovo Smart Display 8. They are bare pins that no
 * kernel driver reads (on Lenovo's system an app does), so this makes a
 * keyboard with two keys out of them.
 */

#define LOG_TAG "amber_buttons"

#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <linux/uinput.h>
#include <log/log.h>
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include "buttons.h"

/* Contacts bounce for a few milliseconds. */
#define SETTLE_US 15000
/* How often to look when a pin cannot wake us by itself. */
#define POLL_MS 40

static const struct {
    int pin;
    const char* active_low;
    int key;
} PINS[] = {
        {85, "1", KEY_VOLUMEUP},
        {1019, "0", KEY_VOLUMEDOWN},
};
#define COUNT ((int)(sizeof(PINS) / sizeof(PINS[0])))

static int put(const char* path, const char* value) {
    int fd = open(path, O_WRONLY | O_CLOEXEC);
    if (fd < 0) return -errno;
    int ret = write(fd, value, strlen(value)) < 0 ? -errno : 0;
    close(fd);
    return ret;
}

static int pin_put(int pin, const char* name, const char* value) {
    char path[64];
    snprintf(path, sizeof(path), "/sys/class/gpio/gpio%d/%s", pin, name);
    return put(path, value);
}

/* Opens a pin's value file. Sets *wakes if the pin can wake poll(). */
static int pin_open(int pin, const char* active_low, int* wakes) {
    char path[64];
    snprintf(path, sizeof(path), "%d", pin);
    put("/sys/class/gpio/export", path); /* fails when it already is */
    if (pin_put(pin, "direction", "in") || pin_put(pin, "active_low", active_low)) return -1;
    *wakes = pin_put(pin, "edge", "both") == 0;
    snprintf(path, sizeof(path), "/sys/class/gpio/gpio%d/value", pin);
    return open(path, O_RDONLY | O_CLOEXEC);
}

static int keyboard_open(void) {
    struct uinput_user_dev device = {.name = "amber-buttons", .id = {.bustype = BUS_HOST}};
    int fd = open("/dev/uinput", O_WRONLY | O_CLOEXEC);

    if (fd < 0 || ioctl(fd, UI_SET_EVBIT, EV_KEY)) return -1;
    for (int i = 0; i < COUNT; i++) {
        if (ioctl(fd, UI_SET_KEYBIT, PINS[i].key)) return -1;
    }
    if (write(fd, &device, sizeof(device)) != sizeof(device) || ioctl(fd, UI_DEV_CREATE)) return -1;
    return fd;
}

static void send_key(void* context, int key, int pressed) {
    struct input_event events[2] = {
            {.type = EV_KEY, .code = key, .value = pressed},
            {.type = EV_SYN, .code = SYN_REPORT},
    };
    if (write(*(int*)context, events, sizeof(events)) != sizeof(events)) {
        ALOGE("could not send key %d: %s", key, strerror(errno));
    }
}

int main(void) {
    struct button buttons[COUNT];
    struct pollfd waits[COUNT];
    int timeout = -1;

    for (int i = 0; i < COUNT; i++) {
        int wakes = 0;
        int fd = pin_open(PINS[i].pin, PINS[i].active_low, &wakes);
        if (fd < 0) {
            ALOGE("pin %d: %s", PINS[i].pin, strerror(errno));
            return 1;
        }
        if (!wakes) timeout = POLL_MS;
        buttons[i] = (struct button){fd, PINS[i].key, 0};
        waits[i] = (struct pollfd){.fd = fd, .events = POLLPRI | POLLERR};
    }

    int keyboard = keyboard_open();
    if (keyboard < 0) {
        ALOGE("uinput: %s", strerror(errno));
        return 1;
    }
    ALOGI("volume buttons ready, %s", timeout < 0 ? "woken by the pins" : "checking the pins");

    for (;;) {
        buttons_update(buttons, COUNT, send_key, &keyboard);
        int ready = poll(waits, COUNT, timeout);
        if (ready < 0 && errno != EINTR) return 1;
        if (ready > 0) usleep(SETTLE_US);
    }
}
