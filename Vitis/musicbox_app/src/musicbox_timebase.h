#ifndef MUSICBOX_TIMEBASE_H
#define MUSICBOX_TIMEBASE_H

#include <stdint.h>

/* Include xiltimer.h first. The generated BSP defines COUNTS_PER_SECOND as
 * XPAR_CPU_CORE_CLOCK_FREQ_HZ/2 WITHOUT parentheses. Capture the complete
 * expression before using it with division/modulo, never rewrite the BSP.
 */
#ifndef COUNTS_PER_SECOND
#error "Include xiltimer.h before musicbox_timebase.h"
#endif
#define MUSICBOX_TIMER_HZ ((uint64_t)(COUNTS_PER_SECOND))

static inline uint64_t musicbox_ticks_to_ms(uint64_t ticks)
{
    const uint64_t frequency_hz=MUSICBOX_TIMER_HZ;
    /* Quotient/remainder avoids overflowing ticks*1000 on long uptimes. */
    return (ticks/frequency_hz)*1000U + ((ticks%frequency_hz)*1000U)/frequency_hz;
}

#endif
