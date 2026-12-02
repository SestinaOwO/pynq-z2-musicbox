#ifndef MUSICBOX_RHYTHM_H
#define MUSICBOX_RHYTHM_H
#include "midi_reader.h"
#define RHYTHM_MAX_NOTES MIDI_MAX_NOTES
#define RHYTHM_REVISION 1301U
#define RHYTHM_LEAD_MS 2000U
enum rhythm_page { RHYTHM_MENU, RHYTHM_PLAY, RHYTHM_PAUSE, RHYTHM_RESULT };
enum rhythm_note_state { RHYTHM_PENDING, RHYTHM_HOLDING, RHYTHM_DONE };
enum rhythm_judgement { RHYTHM_NONE, RHYTHM_PERFECT, RHYTHM_GOOD, RHYTHM_MISS };
struct rhythm_note {
    uint32_t time_ms,duration_ms;
    uint8_t pitch,key,column,state;
    uint32_t hold_start;
    uint16_t value;
    uint8_t head_perfect,pad;
};
struct rhythm_view {
    unsigned page,count,holds,pairs,combo,max_combo,perfect,good,miss,score,best;
    uint32_t elapsed_ms,end_ms,judgement_ms;
    unsigned judgement,down,indicator_column;
    int indicator;
};
/* Fixed gentle/split rules, complete accompaniment is kept by score_player.
 * Deterministic columns depend on chart times/keys, never on pitch. */
int rhythm_compile(const struct midi_result *score);
const struct rhythm_note *rhythm_notes(void);
const struct rhythm_view *rhythm_view(void);
void rhythm_menu(void);
void rhythm_start(unsigned best);
void rhythm_pause(void);
void rhythm_resume(void);
void rhythm_service(uint32_t elapsed,unsigned down);
uint32_t rhythm_fingerprint(const uint8_t *data,unsigned size);
#endif
