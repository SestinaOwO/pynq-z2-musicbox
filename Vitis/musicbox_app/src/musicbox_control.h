#ifndef MUSICBOX_CONTROL_H
#define MUSICBOX_CONTROL_H

#include "xil_types.h"

#define MUSICBOX_ID_VALUE 0x4D425838U
#define MUSICBOX_STATUS_BUSY 1U

int musicbox_init(void);
int musicbox_stop(void);
int musicbox_stop_mask(u8 mask);
int musicbox_set_gain(unsigned int shift);
int musicbox_trigger(unsigned int voice, unsigned int note, u16 strength, unsigned int decay);
int musicbox_trigger_phase(u8 mask, u32 phase, u16 strength, unsigned int decay);
int musicbox_hold_phase(u8 mask, u32 phase, u16 strength, unsigned int decay);
int musicbox_release_mask(u8 mask);
u32 musicbox_status(void);
u32 musicbox_voice_status(void);
unsigned int musicbox_get_gain(void);
void musicbox_print_status(void);

#endif
