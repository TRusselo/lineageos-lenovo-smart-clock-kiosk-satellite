/* The sensor chips' raw registers become what Android expects. */
#include <assert.h>
#include <math.h>
#include <stdio.h>

#include "convert.h"

static void put(uint8_t* b, int milli_g) {
    int raw = (int)lround(milli_g / 1.95) * 16;
    b[0] = (uint8_t)((raw & 0xf0) | 1); /* bit 0 only says the value is new */
    b[1] = (uint8_t)(raw >> 8);
}

static void check(int x, int y, int z, float ax, float ay, float az) {
    uint8_t b[6];
    float out[3];
    put(b, x);
    put(b + 2, y);
    put(b + 4, z);
    accel_convert(b, out);
    assert(fabsf(out[0] - ax) < 0.05f && fabsf(out[1] - ay) < 0.05f && fabsf(out[2] - az) < 0.05f);
}

int main(void) {
    /* As read from a display on its stand: up is +y, and it leans back. */
    check(918, -64, 359, 0.63f, 9.00f, 3.52f);
    /* On its left and right sides: gravity's up is along x. */
    check(0, -1000, 0, 9.81f, 0, 0);
    check(0, 1000, 0, -9.81f, 0, 0);
    /* On its back, screen up. */
    check(0, 0, 1000, 0, 0, 9.81f);

    /* 0.012 lux a count, behind glass that lets 3.5% through. */
    assert(light_convert(0) == 0);
    assert(fabsf(light_convert(153) - 52.46f) < 0.05f);
    assert(light_convert(65535) > 22000);

    /* As recorded on a display: an empty room, a hand or a person a foot away. */
    assert(!proximity_near(false, 61));
    assert(!proximity_near(true, 86));
    assert(proximity_near(false, 124));
    assert(proximity_near(false, 445));

    /* Near and far keep apart, so a hand at the edge does not flicker. */
    assert(!proximity_near(false, 43));
    assert(!proximity_near(false, PROXIMITY_NEAR - 1));
    assert(proximity_near(false, PROXIMITY_NEAR));
    assert(proximity_near(true, PROXIMITY_NEAR - 1));
    assert(proximity_near(true, PROXIMITY_FAR + 1));
    assert(!proximity_near(true, PROXIMITY_FAR));
    puts("PASS amber sensors");
    return 0;
}
