/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Taps on the clock's case, for the Lenovo Clock Touch plugin of Kiosk
 * Satellite. An app cannot get at the motion chip, its two interrupt lines or
 * the touchscreen's events. On Lenovo's system the plugin takes the taps from
 * Lenovo's app and the rest from a helper it starts as root.
 *
 * Any app may connect to /dev/socket/clocktouch. It sends "set <range>
 * <threshold>" (the chip's registers 0x0f and 0x2b), "touch 0|1" and "quit",
 * and gets these lines:
 *
 *   applied <range> <threshold> wrote|kept    error apply <errno>
 *   tap 0|1            a single or a double tap
 *   touch 0|1          the last finger left the screen, or one is on it
 *   touch-ready        touch-unavailable <errno>
 *   temp <milli-C>     the CPU's, every 30 seconds
 */

#define LOG_TAG "clocktouchd"

#include <errno.h>
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <linux/i2c.h>
#include <linux/input.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#include <cutils/sockets.h>
#include <log/log.h>

#include "touch.h"

#define BUS "/dev/i2c-0"
#define BMA253 0x18
#define BMA253_ID_VALUE 0xfa

/* The SoC's pins start at 387. */
#define GPIO_SINGLE (387 + 15)
#define GPIO_DOUBLE (387 + 16)

#define CLIENTS 4
#define TEMP_EVERY_MS 30000
#define RETRY_MS 10000

struct client {
    int fd;
    bool touch;
    char line[64];
    size_t used;
};

static struct client clients[CLIENTS];
static int bus = -1;
static int screen = -1;
static bool finger;

static int64_t now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000LL + t.tv_nsec / 1000000;
}

/* The apps --------------------------------------------------------------- */

static void drop(struct client* c) {
    if (c->fd >= 0) close(c->fd);
    c->fd = -1;
    c->touch = false;
    c->used = 0;
}

static void say(struct client* c, const char* line) {
    size_t size = strlen(line);
    if (c->fd >= 0 && send(c->fd, line, size, MSG_NOSIGNAL | MSG_DONTWAIT) != (ssize_t)size) drop(c);
}

static void say_all(const char* line, bool touch_only) {
    for (int i = 0; i < CLIENTS; i++) {
        if (!touch_only || clients[i].touch) say(&clients[i], line);
    }
}

/* The motion chip -------------------------------------------------------- */

static int chip_read(uint8_t reg, uint8_t* value) {
    struct i2c_msg messages[2] = {
            {.addr = BMA253, .len = 1, .buf = &reg},
            {.addr = BMA253, .flags = I2C_M_RD, .len = 1, .buf = value},
    };
    struct i2c_rdwr_ioctl_data transfer = {messages, 2};
    return ioctl(bus, I2C_RDWR, &transfer) < 0 ? -errno : 0;
}

static int chip_write(uint8_t reg, uint8_t value) {
    uint8_t data[] = {reg, value};
    struct i2c_msg message = {.addr = BMA253, .len = sizeof(data), .buf = data};
    struct i2c_rdwr_ioctl_data transfer = {&message, 1};
    return ioctl(bus, I2C_RDWR, &transfer) < 0 ? -errno : 0;
}

/* Lenovo's settings: a single tap pulls the first interrupt line and a double
 * one the second. The sensors HAL may already read the chip, so it is not
 * reset first. */
static int chip_setup(void) {
    static const uint8_t setup[][2] = {
            {0x10, 0x0b}, /* 62.5 Hz */
            {0x0f, 0x05}, /* 4 g */
            {0x19, 0x20}, /* single tap: line 1 */
            {0x1b, 0x10}, /* double tap: line 2 */
            {0x2b, 0x03}, /* a tap's strength */
            {0x21, 0x00}, /* a line goes back by itself */
    };
    uint8_t value = 0;
    int ret = chip_read(0x00, &value);
    if (ret) return ret;
    if (value != BMA253_ID_VALUE) return -ENODEV;
    for (size_t i = 0; i < sizeof(setup) / sizeof(setup[0]); i++) {
        ret = chip_write(setup[i][0], setup[i][1]);
        if (ret) return ret;
    }
    ret = chip_read(0x2a, &value);
    if (!ret) ret = chip_write(0x2a, value | 0xc0);
    if (!ret) ret = chip_read(0x16, &value);
    if (!ret) ret = chip_write(0x16, value | 0x30); /* both taps on */
    return ret;
}

static void apply(struct client* c, uint8_t range, uint8_t threshold) {
    char line[64];
    uint8_t is_range = 0, is_threshold = 0;
    int ret = chip_read(0x0f, &is_range);
    if (!ret) ret = chip_read(0x2b, &is_threshold);
    bool same = !ret && (is_range & 0x0f) == range && (is_threshold & 0xdf) == threshold;
    if (!ret && !same) {
        ret = chip_write(0x0f, range);
        if (!ret) ret = chip_write(0x2b, threshold);
    }
    if (ret) {
        snprintf(line, sizeof(line), "error apply %d\n", ret);
    } else {
        snprintf(line, sizeof(line), "applied %d %d %s\n", range, threshold, same ? "kept" : "wrote");
    }
    say(c, line);
}

static int line_open(int gpio) {
    char path[64], number[16];
    int size = snprintf(number, sizeof(number), "%d", gpio);
    int fd = open("/sys/class/gpio/export", O_WRONLY | O_CLOEXEC);
    if (fd >= 0) {
        if (write(fd, number, size) < 0 && errno != EBUSY) ALOGE("gpio%d: %s", gpio, strerror(errno));
        close(fd);
    }
    static const char* const settings[][2] = {{"direction", "in"}, {"edge", "rising"}};
    for (int i = 0; i < 2; i++) {
        snprintf(path, sizeof(path), "/sys/class/gpio/gpio%d/%s", gpio, settings[i][0]);
        fd = open(path, O_WRONLY | O_CLOEXEC);
        if (fd < 0 || write(fd, settings[i][1], strlen(settings[i][1])) < 0) ALOGE("%s: %s", path, strerror(errno));
        if (fd >= 0) close(fd);
    }
    snprintf(path, sizeof(path), "/sys/class/gpio/gpio%d/value", gpio);
    fd = open(path, O_RDONLY | O_CLOEXEC);
    char value;
    if (fd >= 0) pread(fd, &value, 1, 0); /* the first poll would return at once */
    return fd;
}

/* The touchscreen -------------------------------------------------------- */

static bool has(const unsigned long* bits, int bit) {
    return bits[bit / (8 * sizeof(long))] >> bit % (8 * sizeof(long)) & 1;
}

static int screen_open(void) {
    char path[32];
    for (int i = 0; i < 32; i++) {
        unsigned long keys[KEY_CNT / (8 * sizeof(long)) + 1] = {0};
        unsigned long axes[ABS_CNT / (8 * sizeof(long)) + 1] = {0};
        snprintf(path, sizeof(path), "/dev/input/event%d", i);
        int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0) continue;
        if (ioctl(fd, EVIOCGBIT(EV_KEY, sizeof(keys)), keys) >= 0 && has(keys, BTN_TOUCH) &&
            ioctl(fd, EVIOCGBIT(EV_ABS, sizeof(axes)), axes) >= 0 && has(axes, ABS_MT_POSITION_X)) {
            return fd;
        }
        close(fd);
    }
    return -ENODEV;
}

static bool screen_wanted(void) {
    for (int i = 0; i < CLIENTS; i++) {
        if (clients[i].touch) return true;
    }
    return false;
}

static void screen_close(void) {
    if (screen >= 0) close(screen);
    screen = -1;
    if (finger) say_all("touch 0\n", true); /* nobody may think one is still there */
    finger = false;
}

static void screen_read(void) {
    struct input_event event;
    ssize_t size;
    while ((size = read(screen, &event, sizeof(event))) == sizeof(event)) {
        if (event.type != EV_KEY || event.code != BTN_TOUCH || !!event.value == finger) continue;
        finger = !!event.value;
        say_all(finger ? "touch 1\n" : "touch 0\n", true);
    }
    if (size < 0 && (errno == EAGAIN || errno == EINTR)) return;
    screen_close();
}

/* The CPU's temperature -------------------------------------------------- */

static bool read_text(const char* path, char* text, size_t size) {
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    ssize_t got = read(fd, text, size - 1);
    close(fd);
    if (got <= 0) return false;
    text[got] = 0;
    text[strcspn(text, "\n")] = 0;
    return true;
}

static void say_temperature(void) {
    char path[64], text[32], line[64];
    for (int i = 0; i < 16; i++) {
        snprintf(path, sizeof(path), "/sys/class/thermal/thermal_zone%d/type", i);
        if (!read_text(path, text, sizeof(text)) || strcmp(text, "mtktscpu") != 0) continue;
        snprintf(path, sizeof(path), "/sys/class/thermal/thermal_zone%d/temp", i);
        if (!read_text(path, text, sizeof(text))) return;
        snprintf(line, sizeof(line), "temp %d\n", atoi(text));
        say_all(line, false);
        return;
    }
}

/* ------------------------------------------------------------------------- */

static void hear(struct client* c) {
    ssize_t size = recv(c->fd, c->line + c->used, sizeof(c->line) - 1 - c->used, MSG_DONTWAIT);
    if (size < 0 && (errno == EAGAIN || errno == EINTR)) return;
    if (size <= 0) {
        drop(c);
        return;
    }
    c->used += (size_t)size;
    c->line[c->used] = 0;

    char* end;
    while (c->fd >= 0 && (end = strchr(c->line, '\n'))) {
        struct command command;
        *end = 0;
        if (!parse_command(c->line, &command)) {
            say(c, "error bad-command\n");
        } else if (command.kind == SET) {
            apply(c, command.range, command.threshold);
        } else if (command.kind == TOUCH) {
            c->touch = command.on;
            if (c->touch && screen >= 0) say(c, "touch-ready\n");
        } else {
            drop(c);
            return;
        }
        size_t taken = (size_t)(end + 1 - c->line);
        if (c->fd < 0) return;
        c->used -= taken;
        memmove(c->line, end + 1, c->used + 1);
    }
    if (c->used == sizeof(c->line) - 1) drop(c); /* no such command */
}

static void sooner(int* wait, int64_t milliseconds) {
    if (milliseconds < 0) milliseconds = 0;
    if (*wait < 0 || milliseconds < *wait) *wait = (int)milliseconds;
}

int main(void) {
    struct taps taps = {0};
    int64_t next_temperature = 0, next_screen = 0, next_chip = 0;
    bool chip_ready = false;

    for (int i = 0; i < CLIENTS; i++) clients[i].fd = -1;
    int server = android_get_control_socket("clocktouch");
    if (server < 0 || listen(server, CLIENTS) < 0) {
        ALOGE("no socket: %s", strerror(errno));
        return 1;
    }
    bus = open(BUS, O_RDWR | O_CLOEXEC);
    if (bus < 0) ALOGE("%s: %s", BUS, strerror(errno));
    int single = line_open(GPIO_SINGLE);
    int twice = line_open(GPIO_DOUBLE);

    for (;;) {
        int64_t now = now_ms();
        int wait = taps_wait(&taps, now);
        bool anyone = false;
        for (int i = 0; i < CLIENTS; i++) anyone |= clients[i].fd >= 0;

        if (!chip_ready && now >= next_chip) {
            int ret = chip_setup();
            chip_ready = ret == 0;
            if (ret) ALOGE("BMA253: %s", strerror(-ret));
            next_chip = now + RETRY_MS;
        }
        if (!chip_ready) sooner(&wait, next_chip - now);
        if (anyone) {
            if (now >= next_temperature) {
                say_temperature();
                next_temperature = now + TEMP_EVERY_MS;
            }
            sooner(&wait, next_temperature - now);
        }
        if (!screen_wanted()) {
            screen_close();
            next_screen = 0;
        } else if (screen < 0) {
            if (now >= next_screen) {
                screen = screen_open();
                if (screen >= 0) {
                    say_all("touch-ready\n", true);
                } else {
                    char line[48];
                    snprintf(line, sizeof(line), "touch-unavailable %d\n", screen);
                    say_all(line, true);
                }
                next_screen = now + RETRY_MS;
            }
            if (screen < 0) sooner(&wait, next_screen - now);
        }

        /* poll() passes over a negative one. */
        struct pollfd fds[4 + CLIENTS] = {
                {.fd = server, .events = POLLIN},
                {.fd = single, .events = POLLPRI},
                {.fd = twice, .events = POLLPRI},
                {.fd = screen, .events = POLLIN},
        };
        for (int i = 0; i < CLIENTS; i++) fds[4 + i] = (struct pollfd){.fd = clients[i].fd, .events = POLLIN};
        if (poll(fds, 4 + CLIENTS, wait) < 0) {
            if (errno == EINTR) continue;
            ALOGE("poll: %s", strerror(errno));
            return 1;
        }

        now = now_ms();
        char value;
        if (fds[1].revents & POLLPRI) {
            pread(single, &value, 1, 0);
            tap_single(&taps, now);
        }
        if (fds[2].revents & POLLPRI) {
            pread(twice, &value, 1, 0);
            tap_double(&taps);
            say_all("tap 1\n", false);
        }
        while (taps_due(&taps, now)) say_all("tap 0\n", false);
        if (fds[3].revents) screen_read();
        for (int i = 0; i < CLIENTS; i++) {
            if (fds[4 + i].revents && clients[i].fd == fds[4 + i].fd) hear(&clients[i]);
        }
        if (fds[0].revents & POLLIN) {
            int fd = accept4(server, NULL, NULL, SOCK_CLOEXEC);
            int i = 0;
            while (i < CLIENTS && clients[i].fd >= 0) i++;
            if (fd >= 0 && i == CLIENTS) close(fd);
            if (fd >= 0 && i < CLIENTS) {
                clients[i].fd = fd;
                next_temperature = 0;
            }
        }
    }
}
