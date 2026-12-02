#ifndef MUSICBOX_MIDI_READER_H
#define MUSICBOX_MIDI_READER_H
#include <stdint.h>
#include <stddef.h>
#define MIDI_MAX_NOTES 8192U
struct midi_note {uint32_t start_ms,duration_ms;uint8_t pitch,velocity,channel;};
struct midi_result {const struct midi_note *notes;uint32_t count,end_ms;};
/* Static work buffers; single main-loop caller, no heap. Format 0/1 PPQN,
 * tempo changes, note off and sustain. Same leading-silence policy as web. */
int midi_read(const uint8_t *data,size_t size,struct midi_result *result);
const char *midi_error(void);
#endif
