/* The volume button service reports each press and release once. */
#include <assert.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#include "buttons.h"

static int keys[8], values[8], events;

static void record(void* context, int key, int pressed) {
    (void)context;
    keys[events] = key;
    values[events++] = pressed;
}

static void set(const char* path, const char* value) {
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    assert(fd >= 0 && write(fd, value, 2) == 2);
    close(fd);
}

int main(void) {
    char up[] = "/tmp/amber-up-XXXXXX", down[] = "/tmp/amber-down-XXXXXX";
    close(mkstemp(up));
    close(mkstemp(down));
    set(up, "0\n");
    set(down, "0\n");
    struct button buttons[2] = {{open(up, O_RDONLY), 115, 0}, {open(down, O_RDONLY), 114, 0}};

    assert(buttons_update(buttons, 2, record, NULL) == 0 && events == 0);
    set(up, "1\n");
    assert(buttons_update(buttons, 2, record, NULL) == 1);
    assert(events == 1 && keys[0] == 115 && values[0] == 1);
    assert(buttons_update(buttons, 2, record, NULL) == 0); /* still held */
    set(up, "0\n");
    set(down, "1\n");
    assert(buttons_update(buttons, 2, record, NULL) == 2);
    assert(keys[1] == 115 && values[1] == 0 && keys[2] == 114 && values[2] == 1);

    /* A pin that cannot be read keeps its state and presses nothing. */
    close(buttons[1].fd);
    buttons[1].fd = -1;
    assert(buttons_update(buttons, 2, record, NULL) == 0 && events == 3);

    unlink(up);
    unlink(down);
    puts("PASS amber buttons");
    return 0;
}
