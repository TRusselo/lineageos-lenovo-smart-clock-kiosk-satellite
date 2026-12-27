/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * The Lenovo Smart Clock's sensors HAL: a Bosch BMA253 for motion and a
 * LITE-ON LTR-578 for light and proximity, both on one I2C bus. Lenovo's
 * system reads them from an app; no kernel driver does. clocktouchd (touch/)
 * sets up the BMA253 for taps and may change its range, so that is read again
 * with every sample and never written here.
 */

#define LOG_TAG "sensors.mt8167"

#include <errno.h>
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <linux/i2c.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include <hardware/hardware.h>
#include <hardware/sensors.h>
#include <log/log.h>

#include "convert.h"

#define BUS "/dev/i2c-0"

#define BMA253 0x18
#define BMA253_ID 0x00
#define BMA253_ID_VALUE 0xfa
#define BMA253_DATA 0x02
#define BMA253_RANGE 0x0f
#define BMA253_BANDWIDTH 0x10 /* 0x0b: 62.5 Hz */

#define LTR578 0x53
#define LTR578_CONTROL 0x00 /* 1: proximity on, 2: light on */
#define LTR578_PROXIMITY_LED 0x01
#define LTR578_PROXIMITY_PULSES 0x02
#define LTR578_PROXIMITY_RATE 0x03
#define LTR578_LIGHT_RATE 0x04
#define LTR578_LIGHT_GAIN 0x05
#define LTR578_ID 0x06
#define LTR578_ID_VALUE 0xb0 /* the lower half is the revision */
#define LTR578_PROXIMITY_DATA 0x08
#define LTR578_LIGHT_DATA 0x0d

#define MS 1000000LL
#define LIGHT_WARMUP (200 * MS)
#define PROXIMITY_WARMUP (100 * MS)

/* The plugin for the clock's taps tells a hand on the top edge by the count. */
#define TYPE_PROXIMITY_COUNT (SENSOR_TYPE_DEVICE_PRIVATE_BASE + 1)

enum { ACCEL, LIGHT, PROXIMITY, PROXIMITY_COUNT, COUNT };
/* Android reserves handle 0. */
#define HANDLE(i) ((i) + 1)

static const struct sensor_t kSensors[COUNT] = {
        [ACCEL] = {.name = "BMA253 Accelerometer",
                   .vendor = "Bosch",
                   .version = 1,
                   .handle = HANDLE(ACCEL),
                   .type = SENSOR_TYPE_ACCELEROMETER,
                   .maxRange = 4 * 9.80665f,
                   .resolution = 4 / 2048.0f * 9.80665f,
                   .power = 0.13f,
                   .minDelay = 20000,
                   .stringType = SENSOR_STRING_TYPE_ACCELEROMETER,
                   .requiredPermission = "",
                   .maxDelay = 1000000,
                   .flags = SENSOR_FLAG_CONTINUOUS_MODE},
        [LIGHT] = {.name = "LTR-578 Light Sensor",
                   .vendor = "LITE-ON",
                   .version = 1,
                   .handle = HANDLE(LIGHT),
                   .type = SENSOR_TYPE_LIGHT,
                   .maxRange = 262143,
                   .resolution = 0.04f,
                   .power = 0.35f,
                   .minDelay = 100000,
                   .stringType = SENSOR_STRING_TYPE_LIGHT,
                   .requiredPermission = "",
                   .maxDelay = 1000000,
                   .flags = SENSOR_FLAG_ON_CHANGE_MODE},
        [PROXIMITY] = {.name = "LTR-578 Proximity Sensor",
                       .vendor = "LITE-ON",
                       .version = 1,
                       .handle = HANDLE(PROXIMITY),
                       .type = SENSOR_TYPE_PROXIMITY,
                       /* It only tells near (0) from far (this). */
                       .maxRange = 5.0f,
                       .resolution = 5.0f,
                       .power = 0.35f,
                       .minDelay = 100000,
                       .stringType = SENSOR_STRING_TYPE_PROXIMITY,
                       .requiredPermission = "",
                       .maxDelay = 1000000,
                       .flags = SENSOR_FLAG_ON_CHANGE_MODE | SENSOR_FLAG_WAKE_UP},
        [PROXIMITY_COUNT] = {.name = "LTR-578 Proximity Count",
                             .vendor = "LITE-ON",
                             .version = 1,
                             .handle = HANDLE(PROXIMITY_COUNT),
                             .type = TYPE_PROXIMITY_COUNT,
                             .maxRange = 2047,
                             .resolution = 1,
                             .power = 0.35f,
                             .minDelay = 100000,
                             .stringType = "com.lenovo.sensor.proximity_count",
                             .requiredPermission = "",
                             .maxDelay = 1000000,
                             .flags = SENSOR_FLAG_ON_CHANGE_MODE},
};

struct cube_sensors {
    struct sensors_poll_device_1 device;
    int bus;
    pthread_mutex_t lock;
    pthread_cond_t changed;
    bool active[COUNT];
    bool failed[COUNT];
    bool fresh[COUNT]; /* nothing reported since it was turned on */
    int flushes[COUNT];
    int64_t period[COUNT];
    int64_t next[COUNT];
    uint32_t last_light;
    uint16_t last_count;
    bool near;
};

static int64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_BOOTTIME, &t);
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}

/* The chips -------------------------------------------------------------- */

static int bus_read(int bus, uint8_t chip, uint8_t reg, uint8_t* data, uint16_t size) {
    struct i2c_msg messages[2] = {
            {.addr = chip, .len = 1, .buf = &reg},
            {.addr = chip, .flags = I2C_M_RD, .len = size, .buf = data},
    };
    struct i2c_rdwr_ioctl_data transfer = {messages, 2};
    return ioctl(bus, I2C_RDWR, &transfer) < 0 ? -errno : 0;
}

static int bus_write(int bus, uint8_t chip, uint8_t* data, uint16_t size) {
    struct i2c_msg message = {.addr = chip, .len = size, .buf = data};
    struct i2c_rdwr_ioctl_data transfer = {&message, 1};
    return ioctl(bus, I2C_RDWR, &transfer) < 0 ? -errno : 0;
}

static int reg_set(int bus, uint8_t chip, uint8_t reg, uint8_t value) {
    uint8_t data[] = {reg, value};
    return bus_write(bus, chip, data, sizeof(data));
}

static int light_power(int bus, uint8_t bit, bool on) {
    uint8_t control;
    int ret = bus_read(bus, LTR578, LTR578_CONTROL, &control, 1);
    if (ret) return ret;
    return reg_set(bus, LTR578, LTR578_CONTROL, on ? control | bit : control & ~bit);
}

/* The settings are Lenovo's. */
static int power(struct cube_sensors* s, int sensor, bool on) {
    int bus = s->bus;
    int ret;
    switch (sensor) {
        case ACCEL:
            /* It stays on for the taps. */
            return on ? reg_set(bus, BMA253, BMA253_BANDWIDTH, 0x0b) : 0;
        case LIGHT:
            ret = light_power(bus, 2, on);
            if (ret || !on) return ret;
            ret = reg_set(bus, LTR578, LTR578_LIGHT_GAIN, 0x04);
            return ret ? ret : reg_set(bus, LTR578, LTR578_LIGHT_RATE, 0x22);
        default:
            /* Two sensors to Android, one to the chip. */
            if (s->active[sensor == PROXIMITY ? PROXIMITY_COUNT : PROXIMITY]) return 0;
            ret = light_power(bus, 1, on);
            if (ret || !on) return ret;
            ret = reg_set(bus, LTR578, LTR578_PROXIMITY_LED, 0x36);
            if (!ret) ret = reg_set(bus, LTR578, LTR578_PROXIMITY_PULSES, 0x10);
            return ret ? ret : reg_set(bus, LTR578, LTR578_PROXIMITY_RATE, 0x5c);
    }
}

/* Reads one sensor. Returns 1 with an event, 0 without news, or an error. */
static int sample(struct cube_sensors* s, int sensor, int64_t now, sensors_event_t* event) {
    uint8_t raw[6], range;
    uint32_t count;
    int ret;

    memset(event, 0, sizeof(*event));
    event->version = sizeof(*event);
    event->sensor = HANDLE(sensor);
    event->type = kSensors[sensor].type;
    event->timestamp = now;

    switch (sensor) {
        case ACCEL:
            ret = bus_read(s->bus, BMA253, BMA253_RANGE, &range, 1);
            if (!ret) ret = bus_read(s->bus, BMA253, BMA253_DATA, raw, sizeof(raw));
            if (ret) return ret;
            if (!accel_convert(range, raw, event->data)) return -ERANGE;
            event->acceleration.status = SENSOR_STATUS_ACCURACY_HIGH;
            return 1;
        case LIGHT:
            ret = bus_read(s->bus, LTR578, LTR578_LIGHT_DATA, raw, 3);
            if (ret) return ret;
            count = raw[0] | raw[1] << 8 | (raw[2] & 0x0f) << 16;
            if (!s->fresh[LIGHT] && count == s->last_light) return 0;
            s->last_light = count;
            event->light = light_convert(count);
            break;
        default:
            ret = bus_read(s->bus, LTR578, LTR578_PROXIMITY_DATA, raw, 2);
            if (ret) return ret;
            count = proximity_count(raw[0], raw[1]);
            if (sensor == PROXIMITY_COUNT) {
                if (!s->fresh[sensor] && count == s->last_count) return 0;
                s->last_count = (uint16_t)count;
                event->data[0] = (float)count;
            } else {
                bool near = proximity_near(!s->fresh[sensor] && s->near, (uint16_t)count);
                if (!s->fresh[sensor] && near == s->near) return 0;
                s->near = near;
                event->distance = near ? 0 : kSensors[PROXIMITY].maxRange;
            }
            break;
    }
    s->fresh[sensor] = false;
    return 1;
}

/* The HAL ---------------------------------------------------------------- */

static int hal_poll(struct sensors_poll_device_t* device, sensors_event_t* events, int size) {
    struct cube_sensors* s = (struct cube_sensors*)device;
    int count = 0;

    if (size < 1) return -EINVAL;
    pthread_mutex_lock(&s->lock);
    for (;;) {
        int64_t now = now_ns();
        int64_t next = INT64_MAX;

        for (int i = 0; i < COUNT && count < size; i++) {
            if (s->active[i] && now >= s->next[i]) {
                int ret = sample(s, i, now, &events[count]);
                if (ret < 0 && !s->failed[i]) ALOGE("%s: %s", kSensors[i].name, strerror(-ret));
                s->failed[i] = ret < 0;
                if (ret > 0) count++;
                s->next[i] += s->period[i];
                if (s->next[i] <= now) s->next[i] = now + s->period[i];
            }
            if (s->active[i] && s->next[i] < next) next = s->next[i];
        }
        for (int i = 0; i < COUNT; i++) {
            for (; s->flushes[i] > 0 && count < size; s->flushes[i]--) {
                sensors_event_t* event = &events[count++];
                memset(event, 0, sizeof(*event));
                event->version = META_DATA_VERSION;
                event->type = SENSOR_TYPE_META_DATA;
                event->meta_data.what = META_DATA_FLUSH_COMPLETE;
                event->meta_data.sensor = HANDLE(i);
            }
        }
        if (count > 0) break;

        if (next == INT64_MAX) {
            pthread_cond_wait(&s->changed, &s->lock);
        } else {
            struct timespec until;
            int64_t wait = next - now;
            clock_gettime(CLOCK_MONOTONIC, &until);
            wait += until.tv_nsec;
            until.tv_sec += wait / 1000000000LL;
            until.tv_nsec = wait % 1000000000LL;
            pthread_cond_timedwait(&s->changed, &s->lock, &until);
        }
    }
    pthread_mutex_unlock(&s->lock);
    return count;
}

static int hal_activate(struct sensors_poll_device_t* device, int handle, int enabled) {
    struct cube_sensors* s = (struct cube_sensors*)device;
    int i = handle - HANDLE(0);
    int ret = 0;

    if (i < 0 || i >= COUNT) return -EINVAL;
    pthread_mutex_lock(&s->lock);
    if (s->active[i] != !!enabled) {
        ret = power(s, i, enabled);
        if (ret) ALOGE("%s: cannot turn %s: %s", kSensors[i].name, enabled ? "on" : "off", strerror(-ret));
        if (ret == 0 || !enabled) {
            s->active[i] = enabled;
            s->fresh[i] = true;
            s->flushes[i] = 0;
            s->next[i] = now_ns() + (i == LIGHT ? LIGHT_WARMUP : i == ACCEL ? 0 : PROXIMITY_WARMUP);
            ret = 0;
        }
        pthread_cond_signal(&s->changed);
    }
    pthread_mutex_unlock(&s->lock);
    return ret;
}

static int hal_batch(struct sensors_poll_device_1* device, int handle, int flags __unused,
                     int64_t period, int64_t latency __unused) {
    struct cube_sensors* s = (struct cube_sensors*)device;
    int i = handle - HANDLE(0);

    if (i < 0 || i >= COUNT) return -EINVAL;
    int64_t shortest = kSensors[i].minDelay * 1000LL;
    int64_t longest = kSensors[i].maxDelay * 1000LL;
    if (period < shortest) period = shortest;
    if (period > longest) period = longest;
    pthread_mutex_lock(&s->lock);
    s->period[i] = period;
    int64_t soon = now_ns() + period;
    if (!s->fresh[i] && s->next[i] > soon) s->next[i] = soon;
    pthread_cond_signal(&s->changed);
    pthread_mutex_unlock(&s->lock);
    return 0;
}

static int hal_set_delay(struct sensors_poll_device_t* device, int handle, int64_t period) {
    return hal_batch((struct sensors_poll_device_1*)device, handle, 0, period, 0);
}

static int hal_flush(struct sensors_poll_device_1* device, int handle) {
    struct cube_sensors* s = (struct cube_sensors*)device;
    int i = handle - HANDLE(0);
    int ret = -EINVAL;

    if (i < 0 || i >= COUNT) return ret;
    pthread_mutex_lock(&s->lock);
    if (s->active[i]) {
        s->flushes[i]++;
        pthread_cond_signal(&s->changed);
        ret = 0;
    }
    pthread_mutex_unlock(&s->lock);
    return ret;
}

static int hal_close(struct hw_device_t* device) {
    struct cube_sensors* s = (struct cube_sensors*)device;
    light_power(s->bus, 3, false);
    close(s->bus);
    pthread_cond_destroy(&s->changed);
    pthread_mutex_destroy(&s->lock);
    free(s);
    return 0;
}

static int hal_open(const struct hw_module_t* module, const char* name, struct hw_device_t** device) {
    uint8_t motion = 0, light = 0;

    if (strcmp(name, SENSORS_HARDWARE_POLL) != 0) return -EINVAL;
    struct cube_sensors* s = calloc(1, sizeof(*s));
    if (!s) return -ENOMEM;

    s->bus = open(BUS, O_RDWR | O_CLOEXEC);
    if (s->bus < 0) {
        int ret = -errno;
        ALOGE("%s: %s", BUS, strerror(errno));
        free(s);
        return ret;
    }
    if (bus_read(s->bus, BMA253, BMA253_ID, &motion, 1) || motion != BMA253_ID_VALUE) {
        ALOGE("no BMA253: %#x", motion);
    }
    if (bus_read(s->bus, LTR578, LTR578_ID, &light, 1) || (light & 0xf0) != LTR578_ID_VALUE) {
        ALOGE("no LTR-578: %#x", light);
    }

    pthread_mutex_init(&s->lock, NULL);
    pthread_condattr_t clock;
    pthread_condattr_init(&clock);
    pthread_condattr_setclock(&clock, CLOCK_MONOTONIC);
    pthread_cond_init(&s->changed, &clock);
    pthread_condattr_destroy(&clock);
    for (int i = 0; i < COUNT; i++) {
        s->fresh[i] = true;
        s->period[i] = 200 * MS;
    }

    s->device.common.tag = HARDWARE_DEVICE_TAG;
    s->device.common.version = SENSORS_DEVICE_API_VERSION_1_3;
    s->device.common.module = (struct hw_module_t*)module;
    s->device.common.close = hal_close;
    s->device.activate = hal_activate;
    s->device.setDelay = hal_set_delay;
    s->device.poll = hal_poll;
    s->device.batch = hal_batch;
    s->device.flush = hal_flush;
    *device = &s->device.common;
    return 0;
}

static int hal_list(struct sensors_module_t* module __unused, struct sensor_t const** list) {
    *list = kSensors;
    return COUNT;
}

static struct hw_module_methods_t kMethods = {.open = hal_open};

struct sensors_module_t HAL_MODULE_INFO_SYM = {
        .common =
                {
                        .tag = HARDWARE_MODULE_TAG,
                        .version_major = 1,
                        .version_minor = 0,
                        .id = SENSORS_HARDWARE_MODULE_ID,
                        .name = "Lenovo Smart Clock sensors",
                        .author = "The LineageOS Project",
                        .methods = &kMethods,
                },
        .get_sensors_list = hal_list,
};
