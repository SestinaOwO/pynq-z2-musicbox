#ifndef SCORE_PLAYER_H
#define SCORE_PLAYER_H

#include <stdint.h>

#define SCORE_MAX_EVENTS 8192U
#define SCORE_MAX_MS 1800000U

/* Portable core: no UART/MMIO in this file. Only the main loop calls it. */
struct score_port {
    int (*stop)(void);
    int (*mute)(int muted);
    int (*trigger)(unsigned voice, uint32_t phase, uint16_t strength, unsigned decay);
    int (*release)(uint8_t mask);
    int (*gain)(unsigned shift);
    unsigned (*get_gain)(void);
    uint32_t (*monitor)(void);
    void (*emit)(const char *line);
};

void score_init(const struct score_port *port);
/* 1: consumed by protocol; 0: legacy ASCII key; -1: hardware failure. */
int score_feed(uint8_t byte, uint64_t now_ms);
int score_service(uint64_t now_ms);
void score_cancel(void);
int score_protocol_busy(void);

enum score_display_state { SCORE_IDLE, SCORE_UPLOAD, SCORE_READY, SCORE_PLAYING,
    SCORE_STOPPED, SCORE_FINISHED, SCORE_DEMO, SCORE_ERROR, SCORE_PAUSED };
struct score_display_view {
    uint32_t state,count,end_ms,elapsed_ms,generation;
};
struct score_display_event { uint32_t time_ms,phase,duration_ms; };
void score_display_view(struct score_display_view *view,uint64_t now_ms);
int score_display_event(uint32_t index,struct score_display_event *event);
#define SCORE_TITLE_MAX 64U
const char *score_display_title(void);
/* Direct SD loader uses the same validated scheduler and phase mapping. */
struct score_note_input {uint32_t time_ms,duration_ms,phase;uint16_t strength;uint8_t decay;};
int score_load_begin(uint32_t n,uint32_t total_ms,const char *title);
int score_load_note(uint32_t index,const struct score_note_input *note);
int score_load_finish(void);
void score_load_abort(void);
int score_play_local(uint64_t now);
int score_stop_local(void);
int score_pause_local(uint64_t now);
int score_resume_local(uint64_t now);
uint32_t score_phase_for_midi(unsigned pitch);

#endif
