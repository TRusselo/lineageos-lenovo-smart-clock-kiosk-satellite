/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * The Lenovo Smart Display 8's sensors HAL: a Bosch BMA253 for motion and a
 * Vishay VCNL4200 for light and proximity, both on one I2C bus. Lenovo's
 * system reads them from an app; no kernel driver does.
 */

#define LOG_TAG "sensors.amber"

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

#define BUS "/dev/i2c-2"

#define BMA253 0x18
#define BMA253_ID 0x00
#define BMA253_ID_VALUE 0xfa
#define BMA253_DATA 0x02
#define BMA253_RANGE 0x0f /* 5: 4 g */
#define BMA253_BANDWIDTH 0x10 /* 0x0b: 62.5 Hz */

#define VCNL4200 0x51
#define VCNL4200_LIGHT_CONFIG 0x00
#define VCNL4200_PROXIMITY_CONFIG 0x03
#define VCNL4200_PROXIMITY_CONFIG2 0x04
#define VCNL4200_PROXIMITY_DATA 0x08
#define VCNL4200_LIGHT_DATA 0x09
#define VCNL4200_ID 0x0e
#define VCNL4200_ID_VALUE 0x1058

#define MS 1000000LL
#define LIGHT_WARMUP (200 * MS)
#define PROXIMITY_WARMUP (100 * MS)

enum { ACCEL, LIGHT, PROXIMITY, COUNT };
/* Android reserves handle 0. */
#define HANDLE(i) ((i) + 1)

static const struct sensor_t kSensors[COUNT] = {
        [ACCEL] = {.name = "BMA253 Accelerometer",
                   .vendor = "Bosch",
                   .version = 1,
                   .handle = HANDLE(ACCEL),
                   .type = SENSOR_TYPE_ACCELEROMETER,
                   .maxRange = 4 * 9.80665f,
                   .resolution = 0.00195f * 9.80665f,
                   .power = 0.13f,
                   .minDelay = 20000,
                   .stringType = SENSOR_STRING_TYPE_ACCELEROMETER,
                   .requiredPermission = "",
                   .maxDelay = 1000000,
                   .flags = SENSOR_FLAG_CONTINUOUS_MODE},
        [LIGHT] = {.name = "VCNL4200 Light Sensor",
                   .vendor = "Vishay",
                   .version = 1,
                   .handle = HANDLE(LIGHT),
                   .type = SENSOR_TYPE_LIGHT,
                   .maxRange = 65535 * 0.012f / 0.035f,
                   .resolution = 0.012f / 0.035f,
                   .power = 0.35f,
                   .minDelay = 100000,
                   .stringType = SENSOR_STRING_TYPE_LIGHT,
                   .requiredPermission = "",
                   .maxDelay = 1000000,
                   .flags = SENSOR_FLAG_ON_CHANGE_MODE},
        [PROXIMITY] = {.name = "VCNL4200 Proximity Sensor",
                       .vendor = "Vishay",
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
};

struct amber_sensors {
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
    uint16_t last_light;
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

static int accel_set(int bus, uint8_t reg, uint8_t value) {
    uint8_t data[] = {reg, value};
    return bus_write(bus, BMA253, data, sizeof(data));
}

static int light_set(int bus, uint8_t reg, uint16_t value) {
    uint8_t data[] = {reg, value & 0xff, value >> 8};
    return bus_write(bus, VCNL4200, data, sizeof(data));
}

static int light_get(int bus, uint8_t reg, uint16_t* value) {
    uint8_t data[2];
    int ret = bus_read(bus, VCNL4200, reg, data, sizeof(data));
    if (ret == 0) *value = (uint16_t)(data[0] | data[1] << 8);
    return ret;
}

/* The settings are Lenovo's. */
static int power(int bus, int sensor, bool on) {
    int ret;
    switch (sensor) {
        case ACCEL:
            if (!on) return 0; /* it draws next to nothing */
            ret = accel_set(bus, BMA253_BANDWIDTH, 0x0b);
            return ret ? ret : accel_set(bus, BMA253_RANGE, 0x05);
        case LIGHT:
            return light_set(bus, VCNL4200_LIGHT_CONFIG, on ? 0x0040 : 0x0001);
        default:
            if (!on) return light_set(bus, VCNL4200_PROXIMITY_CONFIG, 0x0001);
            ret = light_set(bus, VCNL4200_PROXIMITY_CONFIG, 0x08ca);
            return ret ? ret : light_set(bus, VCNL4200_PROXIMITY_CONFIG2, 0x0760);
    }
}

/* Reads one sensor. Returns 1 with an event, 0 without news, or an error. */
static int sample(struct amber_sensors* s, int sensor, int64_t now, sensors_event_t* event) {
    uint8_t raw[6];
    uint16_t count;
    int ret;

    memset(event, 0, sizeof(*event));
    event->version = sizeof(*event);
    event->sensor = HANDLE(sensor);
    event->type = kSensors[sensor].type;
    event->timestamp = now;

    switch (sensor) {
        case ACCEL:
            ret = bus_read(s->bus, BMA253, BMA253_DATA, raw, sizeof(raw));
            if (ret) return ret;
            accel_convert(raw, event->data);
            event->acceleration.status = SENSOR_STATUS_ACCURACY_HIGH;
            return 1;
        case LIGHT:
            ret = light_get(s->bus, VCNL4200_LIGHT_DATA, &count);
            if (ret) return ret;
            if (!s->fresh[LIGHT] && count == s->last_light) return 0;
            s->last_light = count;
            event->light = light_convert(count);
            break;
        default: {
            ret = light_get(s->bus, VCNL4200_PROXIMITY_DATA, &count);
            if (ret) return ret;
            bool near = proximity_near(!s->fresh[PROXIMITY] && s->near, count);
            if (!s->fresh[PROXIMITY] && near == s->near) return 0;
            s->near = near;
            event->distance = near ? 0 : kSensors[PROXIMITY].maxRange;
            break;
        }
    }
    s->fresh[sensor] = false;
    return 1;
}

/* The HAL ---------------------------------------------------------------- */

static int hal_poll(struct sensors_poll_device_t* device, sensors_event_t* events, int size) {
    struct amber_sensors* s = (struct amber_sensors*)device;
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
    struct amber_sensors* s = (struct amber_sensors*)device;
    int i = handle - HANDLE(0);
    int ret = 0;

    if (i < 0 || i >= COUNT) return -EINVAL;
    pthread_mutex_lock(&s->lock);
    if (s->active[i] != !!enabled) {
        ret = power(s->bus, i, enabled);
        if (ret) ALOGE("%s: cannot turn %s: %s", kSensors[i].name, enabled ? "on" : "off", strerror(-ret));
        if (ret == 0 || !enabled) {
            s->active[i] = enabled;
            s->fresh[i] = true;
            s->flushes[i] = 0;
            s->next[i] = now_ns() + (i == LIGHT ? LIGHT_WARMUP : i == PROXIMITY ? PROXIMITY_WARMUP : 0);
            ret = 0;
        }
        pthread_cond_signal(&s->changed);
    }
    pthread_mutex_unlock(&s->lock);
    return ret;
}

static int hal_batch(struct sensors_poll_device_1* device, int handle, int flags __unused,
                     int64_t period, int64_t latency __unused) {
    struct amber_sensors* s = (struct amber_sensors*)device;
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
    struct amber_sensors* s = (struct amber_sensors*)device;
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
    struct amber_sensors* s = (struct amber_sensors*)device;
    for (int i = 0; i < COUNT; i++) power(s->bus, i, false);
    close(s->bus);
    pthread_cond_destroy(&s->changed);
    pthread_mutex_destroy(&s->lock);
    free(s);
    return 0;
}

static int hal_open(const struct hw_module_t* module, const char* name, struct hw_device_t** device) {
    uint8_t motion = 0;
    uint16_t light = 0;

    if (strcmp(name, SENSORS_HARDWARE_POLL) != 0) return -EINVAL;
    struct amber_sensors* s = calloc(1, sizeof(*s));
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
    if (light_get(s->bus, VCNL4200_ID, &light) || light != VCNL4200_ID_VALUE) {
        ALOGE("no VCNL4200: %#x", light);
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
                        .name = "Lenovo Smart Display 8 sensors",
                        .author = "The LineageOS Project",
                        .methods = &kMethods,
                },
        .get_sensors_list = hal_list,
};
