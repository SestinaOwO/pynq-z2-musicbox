#ifndef HDMI_DISPLAY_H
#define HDMI_DISPLAY_H
#include <stdint.h>
int hdmi_display_init(void);
void hdmi_display_refresh(void);
void hdmi_display_service(uint64_t now_ms);
void hdmi_display_boot(const char *step);
void hdmi_display_audio_fault(const char *message);
int hdmi_display_result_visible(void);
void hdmi_display_demo_note(unsigned midi_pitch,unsigned duration_ms,uint64_t now_ms);
void hdmi_display_demo_stop(void);
#endif
