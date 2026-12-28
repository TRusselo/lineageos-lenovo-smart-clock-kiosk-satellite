/* The touch service's words, and the taps it asks the chip for. */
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

    /* Every tap is told by itself, and the plugin counts them. With its double
     * taps on, the chip would tell the second one only as part of a pair. */
    assert(only_single_taps(0x00) == 0x20);
    assert(only_single_taps(0x30) == 0x20);
    assert(only_single_taps(0xc7) == 0xe7); /* the rest stays */
    puts("PASS cube touch");
    return 0;
}
