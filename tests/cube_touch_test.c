/* The touch service's words, and how it tells one tap from two. */
#include <assert.h>
#include <stdio.h>

#include "touch.h"

int main(void) {
    struct command c;

    assert(parse_command("set 5 3", &c) && c.kind == SET && c.range == 5 && c.threshold == 3);
    assert(parse_command("set 0x03 0x01\n", &c) && c.kind == SET && c.range == 3 && c.threshold == 1);
    assert(parse_command("touch 1", &c) && c.kind == TOUCH && c.on);
    assert(parse_command("touch 0", &c) && c.kind == TOUCH && !c.on);
    assert(parse_command("quit", &c) && c.kind == QUIT);
    /* Any app may talk to it, so nothing else gets to the chip. */
    assert(!parse_command("set 4 3", &c));
    assert(!parse_command("set 5 0x20", &c));   /* the chip's reserved bit */
    assert(!parse_command("set 5 -1", &c) && !parse_command("set 5 256", &c));
    assert(!parse_command("set 5", &c) && !parse_command("set 5 3 1", &c));
    assert(!parse_command("touch 2", &c) && !parse_command("", &c) && !parse_command("reboot", &c));

    /* The chip reports a single tap at once and the double one on top of it. */
    struct taps t = {0};
    assert(taps_wait(&t, 1000) < 0);
    tap_single(&t, 1000);
    assert(taps_wait(&t, 1000) == TAP_WAIT_MS);
    assert(!taps_due(&t, 1000 + TAP_WAIT_MS - 1));
    assert(taps_due(&t, 1000 + TAP_WAIT_MS));
    assert(!taps_due(&t, 1000 + TAP_WAIT_MS));  /* once */
    tap_single(&t, 2000);
    tap_double(&t);
    assert(!taps_due(&t, 3000));
    /* Two single ones close together are both told, as Lenovo's app does. */
    tap_single(&t, 4000);
    tap_single(&t, 4200);
    assert(taps_due(&t, 4000 + TAP_WAIT_MS));
    assert(taps_due(&t, 4200 + TAP_WAIT_MS));
    assert(!taps_due(&t, 9000));
    puts("PASS cube touch");
    return 0;
}
