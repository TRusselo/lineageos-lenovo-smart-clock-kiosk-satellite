/* The amplifier table reaches the amplifier whole and in order, or not at all. */
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "amp.h"

struct log { uint8_t seen[64]; int count; int fail_at; int failures; };

static int record(void* cookie, uint8_t reg, uint8_t value) {
    struct log* log = cookie;
    if (log->count == log->fail_at && log->failures > 0) { log->failures--; return -1; }
    log->seen[log->count * 2] = reg;
    log->seen[log->count++ * 2 + 1] = value;
    return 0;
}

static int run(const void* bytes, size_t size, struct log* log) {
    char path[] = "/tmp/amber-amp-XXXXXX";
    FILE* f = fdopen(mkstemp(path), "wb");
    int ret;
    fwrite(bytes, 1, size, f);
    fclose(f);
    ret = amp_write_table(path, record, log);
    remove(path);
    return ret;
}

/* Works from the given try on. */
static int attempt(void* cookie) {
    int* left = cookie;
    return --*left > 0 ? -EIO : 0;
}

int main(void) {
    int third = 3, never = 100;
    static const uint8_t table[] = {0x00, 0x00, 0x7f, 0x8c, 0x03, 0x11};
    static uint8_t big[4096 * 2 + 2];
    struct log ok = {.fail_at = -1}, retry = {.fail_at = 1, .failures = 2};
    struct log stuck = {.fail_at = 1, .failures = 99}, none = {.fail_at = -1};

    assert(run(table, sizeof(table), &ok) == 3);
    assert(ok.count == 3 && memcmp(ok.seen, table, sizeof(table)) == 0);
    assert(run(table, sizeof(table), &retry) == 3 && memcmp(retry.seen, table, sizeof(table)) == 0);
    assert(run(table, sizeof(table), &stuck) == -EIO && stuck.count == 1);
    assert(run(table, 5, &none) == -EINVAL && run(table, 0, &none) == -EINVAL);
    assert(run(big, sizeof(big), &none) == -EINVAL && none.count == 0);
    assert(amp_write_table("/nonexistent", record, &none) == -ENOENT);
    assert(amp_set_up(10, 0, attempt, &third) == 0 && third == 0);
    assert(amp_set_up(10, 0, attempt, &never) == -EIO && never == 90);
    puts("PASS amber amplifier");
}
