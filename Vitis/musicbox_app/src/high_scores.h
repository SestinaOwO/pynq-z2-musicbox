#ifndef MUSICBOX_HIGH_SCORES_H
#define MUSICBOX_HIGH_SCORES_H
#include <stdint.h>
void high_scores_load(void);
unsigned high_scores_get(uint32_t song_hash);
/* Append-only checksummed journal; called at settlement, outside playback.
 * -1: SD write failed (RAM result remains available), 0: saved/no improvement. */
int high_scores_save(uint32_t song_hash,unsigned score,unsigned combo);
#endif
