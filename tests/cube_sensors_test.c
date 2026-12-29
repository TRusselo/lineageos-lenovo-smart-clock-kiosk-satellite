/* The sensor chips' raw registers become what Android expects. */
#include <assert.h>
#include <math.h>
#include <stdio.h>

#include "convert.h"

static void put(uint8_t* b, double g, double full) {
    int raw = (int)lround(g * 2048 / full) * 16;
    b[0] = (uint8_t)((raw & 0xf0) | 1); /* bit 0 only says the value is new */
    b[1] = (uint8_t)(raw >> 8);
}

/* x, y and z are the chip's, and the panel's. Android gets the clock's, with the
 * panel on its side. */
static void check(uint8_t range, double full, double x, double y, double z) {
    uint8_t b[6];
    float out[3];
    put(b, x, full);
    put(b + 2, y, full);
    put(b + 4, z, full);
    assert(accel_convert(range, b, out));
    assert(fabs(out[0] + y * 9.80665) < 0.05 && fabs(out[1] - x * 9.80665) < 0.05 && fabs(out[2] - z * 9.80665) < 0.05);
}

/* Android's own rule for turning the screen (WindowOrientationListener). */
static int rotation(double chip_x, double chip_y) {
    uint8_t b[6] = {0};
    float out[3];
    put(b, chip_x, 2);
    put(b + 2, chip_y, 2);
    assert(accel_convert(0x03, b, out));
    double x = out[0], y = out[1];
    double angle = -atan2(-x, y) * 180 / M_PI;
    if (angle < 0) angle += 360;
    return ((int)angle + 45) / 90 % 4;
}

int main(void) {
    /* The touch service changes the range with the tap sensitivity. */
    check(0x05, 4, 0.92, -0.01, 0.385);
    check(0x03, 2, 0.92, -0.01, 0.385);
    check(0x08, 8, 0.92, -0.01, 0.385);
    float out[3];
    uint8_t none[6] = {0};
    assert(!accel_convert(0x00, none, out));

    /* As the clock measured: on its base the picture is not turned (0), on
     * its left side 1 and on its right side 3. */
    assert(rotation(0.92, -0.01) == 0);
    assert(rotation(0.02, -0.98) == 1);
    assert(rotation(-0.02, 0.90) == 3);

    /* Lenovo's own scale. */
    assert(light_convert(0) == 0);
    assert(fabsf(light_convert(40) - 40.0f / 13) < 0.01f);
    assert(fabsf(light_convert(80) - 80) < 0.01f);
    assert(light_convert(12000) == 12000);

    /* A full count that ran over is as near as it gets. */
    assert(proximity_count(0x34, 0x00) == 0x34);
    assert(proximity_count(0x34, 0x03) == 0x334);
    assert(proximity_count(0x34, 0x08) == 2047);

    /* As recorded on a clock: 39 to 56 with nothing there, 96 and more with a
     * hand at 2 cm. */
    assert(!proximity_near(false, 56) && !proximity_near(true, 56));
    assert(proximity_near(false, 96));
    assert(!proximity_near(false, 78) && proximity_near(true, 78));
    puts("PASS cube sensors");
    return 0;
}
