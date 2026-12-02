#ifndef HDMI_SCENE_H
#define HDMI_SCENE_H
#include <stdint.h>
#include "score_player.h"
#define HDMI_TEXT_COLS 144U
#define HDMI_TEXT_ROWS 45U
#define HDMI_TEXT_WORD 288U
#define HDMI_SCENE_WORDS (HDMI_TEXT_WORD+HDMI_TEXT_COLS*HDMI_TEXT_ROWS/4U)
#define HDMI_SCENE_RECTS 128U
#define HDMI_LOOKAHEAD_MS 3072U
struct hdmi_note { uint32_t start_ms,duration_ms; uint8_t pitch; };
struct hdmi_scene_input {
    uint32_t state,elapsed_ms,total_ms,count;
    uint8_t low,high;
    const struct hdmi_note *notes;
    const char *title;
    const char *library_status;
    unsigned selected_track,track_count;
    unsigned popup;
};
uint8_t hdmi_pitch_from_phase(uint32_t phase);
void hdmi_scene_build(uint32_t words[HDMI_SCENE_WORDS],const struct hdmi_scene_input *in);
void hdmi_put_text(uint32_t *words,unsigned col,unsigned row,const char *text);
void hdmi_game_scene(uint32_t words[HDMI_SCENE_WORDS]);
#endif
