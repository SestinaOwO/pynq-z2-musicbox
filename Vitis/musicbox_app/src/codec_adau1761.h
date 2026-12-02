#ifndef CODEC_ADAU1761_H
#define CODEC_ADAU1761_H

#include "xil_types.h"

/* PYNQ-Z2, ADR1=ADR0=0. All functions return 0 on success. */
int codec_init_muted(void);
int codec_set_muted(int muted);
int codec_change_volume(int delta_db);
int codec_volume_db(void);
int codec_dump(void);
void codec_emergency_mute(void);

#endif
