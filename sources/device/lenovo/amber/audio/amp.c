/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

#include "amp.h"

#include <errno.h>
#include <fcntl.h>
#include <unistd.h>

#define MAX_REGISTERS 4096
#define TRIES 3

int amp_write_table(const char* path, amp_write_t write_reg, void* cookie) {
    static uint8_t table[MAX_REGISTERS * 2 + 1];
    size_t size = 0;
    ssize_t got;
    int fd = open(path, O_RDONLY | O_CLOEXEC);

    if (fd < 0) return -errno;
    while ((got = read(fd, table + size, sizeof(table) - size)) > 0) size += got;
    close(fd);
    if (got < 0) return -EIO;
    if (size == 0 || size % 2 != 0 || size > MAX_REGISTERS * 2) return -EINVAL;

    for (size_t i = 0; i < size; i += 2) {
        int tries = TRIES;

        while (write_reg(cookie, table[i], table[i + 1]) != 0) {
            if (--tries == 0) return -EIO;
        }
    }
    return size / 2;
}

int amp_set_up(int tries, unsigned int pause_us, int (*attempt)(void*), void* cookie) {
    int ret = -EINVAL;

    while (tries-- > 0 && (ret = attempt(cookie)) != 0) {
        if (tries > 0) usleep(pause_us);
    }
    return ret;
}
