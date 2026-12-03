/* Production FatFs + production SD controller, parser, scheduler and judge.
 * Only the disk sectors and physical audio/MMIO ports are host fixtures. */
#include "ff.h"
#include "diskio.h"
#include "sd_player.h"
#include "score_player.h"
#include "rhythm.h"
#include "high_scores.h"
#include "xiltimer.h"
#include <stdio.h>
#include <assert.h>
#include <stdarg.h>
#include <string.h>
static FILE *image;
static uint64_t clock_ms;
static unsigned gain_shift,triggers,refreshes;
static int muted,volume=-30,write_fail,audio_write_fail;
static int result_visible;
int hdmi_display_result_visible(void){return result_visible;}
int xil_printf(const char *format,...){(void)format;return 0;}
void XTime_GetTime(XTime *t){*t=clock_ms;}
void hdmi_display_refresh(void){++refreshes;}
int musicbox_set_gain(unsigned shift){if(audio_write_fail)return -1;gain_shift=shift;return 0;}
unsigned musicbox_get_gain(void){return gain_shift;}
int codec_set_muted(int m){muted=m;return 0;}
int codec_volume_db(void){return volume;}
int codec_change_volume(int delta){if(audio_write_fail)return -1;volume+=delta;return 0;}
DSTATUS disk_status(BYTE d){return d?STA_NODISK:0;}
DSTATUS disk_initialize(BYTE d){return disk_status(d);}
DRESULT disk_read(BYTE d,BYTE *buffer,LBA_t sector,UINT count){
    if(d || fseek(image,(long)sector*512,SEEK_SET))return RES_PARERR;
    return fread(buffer,512,count,image)==count?RES_OK:RES_ERROR;
}
DRESULT disk_write(BYTE d,const BYTE *buffer,LBA_t sector,UINT count){
    if(write_fail)return RES_ERROR;
    if(d || fseek(image,(long)sector*512,SEEK_SET))return RES_PARERR;
    return fwrite(buffer,512,count,image)==count?RES_OK:RES_ERROR;
}
DWORD get_fattime(void){return 0x5c210000U;}
DRESULT disk_ioctl(BYTE d,BYTE cmd,void *out){(void)d;(void)out;return cmd==CTRL_SYNC && !fflush(image)?RES_OK:RES_PARERR;}
static int stop(void){return 0;}
static int mute(int m){muted=m;return 0;}
static int trigger(unsigned v,uint32_t p,uint16_t s,unsigned d){(void)v;assert(p&&s&&d==13);++triggers;return 0;}
static int release(uint8_t m){assert(m);return 0;}
static uint32_t monitor(void){return 0;}
static void emit(const char *s){(void)s;}
static uint32_t switches;
static struct score_display_view view(void){struct score_display_view v;score_display_view(&v,clock_ms);return v;}
static void service(uint32_t controls){assert(score_service(clock_ms)==0);sd_player_service(clock_ms,controls);sd_player_save_service(clock_ms);}
static void wait_ms(unsigned delta,uint32_t controls){clock_ms+=delta;service(controls);}
static void button(unsigned mask){service(switches|mask);wait_ms(30,switches|mask);wait_ms(30,switches);wait_ms(30,switches);}
static void set_switch(unsigned value){switches=value;service(value);wait_ms(30,value);wait_ms(30,value);}
int main(void){
    image=fopen("fat16.img","r+b");assert(image);
    const struct score_port port={stop,mute,trigger,release,musicbox_set_gain,musicbox_get_gain,monitor,emit};
    score_init(&port);sd_player_boot_controls(8);sd_player_init();
    assert(sd_player_game() && rhythm_view()->page==RHYTHM_MENU);
    switches=8;button(32);assert(rhythm_view()->page==RHYTHM_PLAY);set_switch(0);
    assert(!sd_player_game());assert(sd_player_count()==5); /* fifth unlisted MIDI discovered */
    assert(sd_player_mode()==0 && sd_player_policy()==0 && view().state==SCORE_READY);
    button(2);assert(view().state==SCORE_PLAYING);service(0);wait_ms(1000,0);
    button(2);assert(view().state==SCORE_PAUSED);unsigned frozen=view().elapsed_ms;
    wait_ms(10000,0);assert(view().elapsed_ms==frozen);
    button(2);assert(view().state==SCORE_PLAYING && view().elapsed_ms<frozen+200);
    button(1);assert(sd_player_mode()==1);
    assert(sd_player_popup(clock_ms)==POPUP_SETTINGS);
    audio_write_fail=1;
    button(2);assert(sd_player_popup(clock_ms)==POPUP_GAIN_FAILED && gain_shift==0);
    button(4);assert(sd_player_popup(clock_ms)==POPUP_VOLUME_FAILED && volume==-30);
    audio_write_fail=0;
    button(2);assert(gain_shift==1 && view().state==SCORE_PLAYING);
    assert(sd_player_popup(clock_ms)==POPUP_GAIN);
    button(2);assert(gain_shift==0);
    for(unsigned i=0;i<6;++i)button(4);assert(volume==-12);
    button(4);assert(volume==-15);
    assert(sd_player_popup(clock_ms)==POPUP_VOLUME);
    button(32);assert(sd_player_policy()==1);button(32);assert(sd_player_policy()==2);button(32);assert(sd_player_policy()==0);
    assert(sd_player_popup(clock_ms)==POPUP_POLICY);wait_ms(2300,0);assert(sd_player_popup(clock_ms)==POPUP_NONE);
    button(1);button(32);assert(refreshes==1 && view().state==SCORE_READY);
    button(4);assert(sd_player_selected()==1);
    set_switch(8);assert(sd_player_game() && rhythm_view()->page==RHYTHM_MENU);
    assert(view().end_ms==rhythm_view()->end_ms);
    assert(sd_player_game_key('@')==1);assert(sd_player_game_key('B')==1);assert(sd_player_game_key('\n')==1);
    assert(view().state==SCORE_READY);assert(sd_player_game_key('+')==0);
    button(32);assert(rhythm_view()->page==RHYTHM_PLAY);
    button(4);assert(sd_player_selected()==1); /* next disabled during game */
    button(32);assert(rhythm_view()->page==RHYTHM_PAUSE);
    unsigned elapsed=rhythm_view()->elapsed_ms;wait_ms(30000,8);assert(rhythm_view()->elapsed_ms==elapsed);
    button(1);assert(rhythm_view()->page==RHYTHM_MENU);
    button(2);assert(rhythm_view()->page==RHYTHM_PLAY && rhythm_view()->elapsed_ms<200);
    button(32);button(4);assert(sd_player_selected()==2 && rhythm_view()->page==RHYTHM_MENU);
    button(32);button(32);button(2);assert(rhythm_view()->page==RHYTHM_PLAY);
    const struct rhythm_note first=rhythm_notes()[0];
    uint32_t hit_mask=first.key?1U:2U;
    wait_ms(first.time_ms-view().elapsed_ms-10U,8);
    service(8|hit_mask);wait_ms(10,8|hit_mask);
    wait_ms(first.duration_ms+10U,8|hit_mask);wait_ms(10,8);wait_ms(10,8);
    assert(rhythm_view()->score>0);
    wait_ms(view().end_ms+1,8);
    for(unsigned n=0;n<300 && view().state==SCORE_PLAYING;++n)service(8);
    assert(rhythm_view()->page==RHYTHM_RESULT && view().state==SCORE_FINISHED);
    assert(!strcmp(sd_player_status(),"SD ...")); /* result available before disk access */
    result_visible=1;service(8);
    assert(!strcmp(sd_player_status(),"成绩已保存") && sd_player_best()==rhythm_view()->score);
    button(1);assert(rhythm_view()->page==RHYTHM_MENU);
    set_switch(0);assert(!sd_player_game() && sd_player_mode()==0 && view().state==SCORE_READY);
    set_switch(16);assert(muted);set_switch(0);assert(!muted);
    /* Save, remount, and recover an interrupted append with the actual FAT. */
    assert(high_scores_save(0x11223344,700000,33)==0);
    high_scores_load();assert(high_scores_get(0x11223344)==700000);
    FIL f;UINT written;assert(f_open(&f,"0:/RG13.DAT",FA_WRITE|FA_OPEN_APPEND)==FR_OK);
    assert(f_write(&f,"broken",6,&written)==FR_OK && written==6);assert(f_close(&f)==FR_OK);
    high_scores_load();assert(high_scores_get(0x11223344)==700000);
    assert(high_scores_save(0x11223344,900000,66)==0);high_scores_load();assert(high_scores_get(0x11223344)==900000);
    write_fail=1;assert(high_scores_save(0x11223344,950000,80)==-1);assert(high_scores_get(0x11223344)==950000);
    write_fail=0;high_scores_load();assert(high_scores_get(0x11223344)==900000);
    /* No manifest: discovery still finds every track, including future MIDI. */
    assert(f_unlink("0:/MUSIC/LIST.TXT")==FR_OK);sd_player_init();assert(sd_player_count()==5);
    fclose(image);printf("BOARD HOST PASS: five SD tracks incl. unlisted MIDI; final buttons; pause/resume; mute; game-only SD; FAT16 high-score save/reload/interrupted tail/write failure. triggers=%u\n",triggers);
    return 0;
}
