#ifndef MUSICBOX_SD_PLAYER_H
#define MUSICBOX_SD_PLAYER_H
#include <stdint.h>
void sd_player_init(void);
void sd_player_boot_controls(uint32_t controls);
void sd_player_save_service(uint64_t now);
void sd_player_service(uint64_t now,uint32_t controls);
int sd_player_key(unsigned char key,uint64_t now);
void sd_player_serial_takeover(void);
const char *sd_player_status(void);
unsigned sd_player_selected(void);
unsigned sd_player_count(void);
int sd_player_game(void);
unsigned sd_player_mode(void);
unsigned sd_player_policy(void);
enum player_popup { POPUP_NONE, POPUP_SETTINGS, POPUP_POLICY, POPUP_GAIN, POPUP_VOLUME,
                    POPUP_GAIN_FAILED, POPUP_VOLUME_FAILED };
enum player_popup sd_player_popup(uint64_t now);
unsigned sd_player_best(void);
const char *sd_player_title(unsigned index);
int sd_player_game_key(unsigned char key);
#endif
