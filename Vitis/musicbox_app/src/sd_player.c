#include "sd_player.h"
#include "ff.h"
#include "midi_reader.h"
#include "score_player.h"
#include "musicbox_control.h"
#include "codec_adau1761.h"
#include "rhythm.h"
#include "high_scores.h"
#include "hdmi_display.h"
#include "xil_printf.h"
#include "xil_io.h"
#include "xiltimer.h"
#include "musicbox_timebase.h"
#include <string.h>
#include "mb_text.h"
#include <ctype.h>
#define TRACKS 64U
#define MIDI_BYTES (1024U*1024U)
static FATFS fs;static uint8_t midi_data[MIDI_BYTES];
struct track {char file[13],title[65];uint32_t hash;};static struct track library[TRACKS];
static unsigned tracks,selected;static int mounted,owner,loaded,game;
static const char *status_text="SD未就绪";
static uint32_t raw_controls,stable_controls,loaded_generation;
static uint64_t changed[6];
static unsigned previous_mute,mode,policy;
static int volume_direction=1,settled,serial_line;
static struct {int pending;uint32_t hash,score,combo;uint64_t queued;} journal;
static enum player_popup popup;
static uint64_t popup_until;
static void show_popup(enum player_popup kind,uint64_t now){
    popup=kind;popup_until=now+2200U;
}
enum player_popup sd_player_popup(uint64_t now){
    return !game && mode && now<popup_until?popup:POPUP_NONE;
}
static int load_selected(void);
static uint64_t timer_ms(void){XTime t;XTime_GetTime(&t);return musicbox_ticks_to_ms(t);}
void sd_player_boot_controls(uint32_t controls){
    raw_controls=stable_controls=controls&63U;
    previous_mute=(controls>>4)&1U;game=(controls>>3)&1U;
    mode=0;popup=POPUP_NONE;
}
const char *sd_player_status(void){return status_text;}
unsigned sd_player_selected(void){return selected;}
unsigned sd_player_count(void){return tracks;}
int sd_player_game(void){return game;}
unsigned sd_player_mode(void){return mode;}
unsigned sd_player_policy(void){return policy;}
unsigned sd_player_best(void){
    if(!tracks)return 0;
    uint32_t hash=library[selected].hash;
    unsigned best=high_scores_get(hash);
    return journal.pending && journal.hash==hash && journal.score>best?journal.score:best;
}
const char *sd_player_title(unsigned i){return i<tracks?library[i].title:"";}
static int read_file(const char *name,UINT *got){
    FIL f;char path[48];mb_format(path,sizeof(path),"0:/MUSIC/%s",name);
    if(f_open(&f,path,FA_READ)!=FR_OK)return -1;
    FSIZE_t bytes=f_size(&f);FRESULT rc=FR_INVALID_OBJECT;
    if(bytes && bytes<=MIDI_BYTES)rc=f_read(&f,midi_data,(UINT)bytes,got);
    FRESULT close_rc=f_close(&f);
    return rc==FR_OK && close_rc==FR_OK && *got==bytes?0:-1;
}
static void add_track(const char *file,const char *title){
    if(tracks>=TRACKS || strlen(file)>12U || strchr(file,'/') || strchr(file,'\\'))return;
    for(unsigned i=0;i<tracks;++i)if(!strcmp(file,library[i].file))return;
    UINT got=0;if(read_file(file,&got)!=0)return;
    if(got<14U || memcmp(midi_data,"MThd",4))return;
    uint32_t hash=rhythm_fingerprint(midi_data,got);
    for(unsigned i=0;i<tracks;++i)if(hash==library[i].hash)return;
    strcpy(library[tracks].file,file);strncpy(library[tracks].title,title,64);
    library[tracks].title[64]=0;library[tracks++].hash=hash;
}
static int line_read(FIL *f,char *line,unsigned capacity){
    UINT got=0;unsigned used=0;char c;
    while(f_read(f,&c,1,&got)==FR_OK && got){if(c=='\n')break;if(c=='\r')continue;
        if(used+1U<capacity)line[used++]=c;}
    line[used]=0;return used!=0 || got!=0;
}
void sd_player_init(void){
    (void)score_stop_local();score_load_abort();rhythm_menu();
    tracks=selected=0;mounted=owner=loaded=0;settled=0;
    FRESULT rc=f_mount(&fs,"0:/",1);
    if(rc!=FR_OK){status_text="读卡失败";xil_printf("SD MOUNT FAILED %u; o retries.\r\n",(unsigned)rc);return;}
    mounted=1;high_scores_load();FIL f;char line[160];
    if(f_open(&f,"0:/MUSIC/LIST.TXT",FA_READ)==FR_OK){
        while(tracks<TRACKS && line_read(&f,line,sizeof(line))){
            if(!line[0] || line[0]=='#')continue;
            char *split=strchr(line,'|');if(!split)continue;*split++=0;add_track(line,split);
        }(void)f_close(&f);
    }
    /* Every FAT long-name file also has a short alias. LIST.TXT is optional;
     * newly added MIDI files are discovered without precomputed PC charts. */
    DIR dir;FILINFO info;
    if(f_opendir(&dir,"0:/MUSIC")==FR_OK){
        while(tracks<TRACKS && f_readdir(&dir,&info)==FR_OK && info.fname[0]){
            if(info.fattrib&AM_DIR)continue;
            const char *ext=strrchr(info.fname,'.');if(!ext)continue;
            char upper[6]={0};unsigned n=0;while(ext[n] && n<5U){upper[n]=(char)toupper((unsigned char)ext[n]);++n;}
            if(strcmp(upper,".MID") && strcmp(upper,".MIDI"))continue;
            add_track(info.fname,info.fname);
        }(void)f_closedir(&dir);
    }
    status_text=tracks?"读卡就绪":"未找到曲目";
    xil_printf("SD READY V13: %u tracks; directory scan, generic gentle/split charts.\r\n",tracks);
    if(tracks)(void)load_selected();
}
static int load_selected(void){
    if(!mounted || !tracks || score_protocol_busy())return -1;
    (void)score_stop_local();score_load_abort();owner=1;loaded=0;settled=0;rhythm_menu();
    UINT got=0;if(read_file(library[selected].file,&got)!=0){status_text="读卡失败";return -1;}
    struct midi_result result;
    if(midi_read(midi_data,got,&result)!=0){status_text="解析失败";xil_printf("SD MIDI ERROR: %s\r\n",midi_error());return -1;}
    library[selected].hash=rhythm_fingerprint(midi_data,got);
    if(rhythm_compile(&result)!=0){status_text="解析失败";return -1;}
    unsigned lead=game?RHYTHM_LEAD_MS:0U;
    if(score_load_begin(result.count,result.end_ms+lead,library[selected].title)!=0)return -1;
    for(uint32_t n=0;n<result.count;++n){const struct midi_note *note=&result.notes[n];
        struct score_note_input event={note->start_ms+lead,note->duration_ms,score_phase_for_midi(note->pitch),
            (uint16_t)((24576U*note->velocity+63U)/127U),13};
        if(!event.strength)event.strength=1;
        if(score_load_note(n,&event)!=0){score_load_abort();status_text="解析失败";return -1;}
    }
    if(score_load_finish()!=0){score_load_abort();return -1;}
    loaded=1;status_text="曲目就绪";struct score_display_view v;score_display_view(&v,0);loaded_generation=v.generation;
    const struct rhythm_view *r=rhythm_view();
    xil_printf("SD LOADED %u/%u %s; music=%u chart=%u holds=%u pairs=%u best=%u\r\n",
        selected+1U,tracks,library[selected].title,result.count,r->count,r->holds,r->pairs,sd_player_best());
    return 0;
}
static void choose(int direction){
    if(!tracks || score_protocol_busy())return;
    selected=direction<0?(selected?selected-1U:tracks-1U):(selected+1U)%tracks;
    (void)load_selected();
}
static void start_game(void){
    if((!owner || !loaded) && load_selected()!=0)return;
    settled=0;
    if(score_play_local(timer_ms())==0)rhythm_start(sd_player_best());
}
static void toggle(uint64_t now){
    if(score_protocol_busy())return;
    struct score_display_view v;score_display_view(&v,now);
    if(game){
        if(rhythm_view()->page==RHYTHM_PLAY){
            if(score_pause_local(now)==0){score_display_view(&v,now);if(v.state==SCORE_PAUSED)rhythm_pause();}
        }
        else if(rhythm_view()->page==RHYTHM_PAUSE){if(score_resume_local(timer_ms())==0)rhythm_resume();}
        else start_game();
    }else if(v.state==SCORE_PLAYING)(void)score_pause_local(now);
    else if(v.state==SCORE_PAUSED)(void)score_resume_local(timer_ms());
    else {if((!owner || !loaded) && load_selected()!=0)return;(void)score_play_local(timer_ms());}
}
void sd_player_serial_takeover(void){owner=loaded=0;}
int sd_player_game_key(unsigned char key){
    if(!game)return 0;
    if(key=='@'){serial_line=1;return 1;}
    if(serial_line){if(key=='\n'){serial_line=0;xil_printf("MB4 ERR OFFLINE_GAME; use SW0=0 for PC playback/upload.\r\n");}return 1;}
    if(key=='h'||key=='H'||key=='?'||key=='r'||key=='R'||key=='+'||key=='-'||key=='\r'||key=='\n')return 0;
    xil_printf("GAME: SD only; BTN0 start/pause, BTN2 LEFT, BTN1 RIGHT.\r\n");return 1;
}
int sd_player_key(unsigned char key,uint64_t now){
    if(game)return 0;
    switch(key){case 'o':case 'O':if(!score_protocol_busy())sd_player_init();return 1;
        case 'n':case 'N':choose(1);return 1;case 'b':case 'B':choose(-1);return 1;
        case ' ':toggle(now);return 1;default:return 0;}
}
static int cycle_volume(void){
    int db=codec_volume_db();if(db>=-12)volume_direction=-1;if(db<=-30)volume_direction=1;
    return codec_change_volume(volume_direction*3);
}
void sd_player_save_service(uint64_t now){
    if(!journal.pending)return;
    /* Give HDMI a vblank to display the score before any filesystem call.
     * Still save when there is no display, or if the user leaves immediately. */
    if(game && rhythm_view()->page==RHYTHM_RESULT && !hdmi_display_result_visible() &&
       now-journal.queued<250U)return;
    int saved=high_scores_save(journal.hash,journal.score,journal.combo);
    journal.pending=0;
    if(game && rhythm_view()->page==RHYTHM_RESULT && tracks && library[selected].hash==journal.hash)
        status_text=saved==0?"成绩已保存":"成绩未保存";
    xil_printf("GAME SAVE %s\r\n",saved==0?"OK":"ERROR");
}
void sd_player_service(uint64_t now,uint32_t controls){
    struct score_display_view v;score_display_view(&v,now);
    if(owner && loaded && v.generation!=loaded_generation){owner=loaded=0;}
    unsigned old=stable_controls;
    for(unsigned bit=0;bit<6;++bit){unsigned mask=1U<<bit;
        if((controls^raw_controls)&mask){raw_controls^=mask;changed[bit]=now;}
        unsigned debounce=game && bit<2U?5U:25U;
        if(now-changed[bit]>=debounce)stable_controls=(stable_controls&~mask)|(raw_controls&mask);
    }
    unsigned pressed=stable_controls&~old;
    unsigned muted=(stable_controls>>4)&1U;
    if(muted!=previous_mute){previous_mute=muted;(void)codec_set_muted((int)muted);}
    unsigned requested=(stable_controls>>3)&1U;
    if(requested!=(unsigned)game){
        (void)score_stop_local();score_load_abort();game=(int)requested;mode=0;serial_line=0;popup=POPUP_NONE;
        if(tracks)(void)load_selected();else rhythm_menu();
        xil_printf("MODE %s; player mode1.\r\n",game?"OFFLINE RHYTHM":"PLAYER");return;
    }
    if(game){
        unsigned page=rhythm_view()->page;
        if(!tracks && (pressed&(32U|4U))){sd_player_init();return;}
        if(pressed&32U)toggle(now);
        else if(page!=RHYTHM_PLAY){
            if(pressed&1U){(void)score_stop_local();rhythm_menu();}
            else if(pressed&2U)start_game();
            else if(pressed&4U)choose(1);
        }
        score_display_view(&v,now);
        if(loaded && rhythm_view()->page==RHYTHM_PLAY){
            unsigned down=((stable_controls&2U)?1U:0U)|((stable_controls&1U)?2U:0U);
            rhythm_service(v.elapsed_ms,down);
        }
        if(rhythm_view()->page==RHYTHM_RESULT && !settled){
            settled=1;const struct rhythm_view *r=rhythm_view();
            if(r->score>high_scores_get(library[selected].hash)){
                journal.hash=library[selected].hash;journal.score=r->score;journal.combo=r->max_combo;
                journal.queued=now;journal.pending=1;status_text="SD ...";
            }else status_text="BEST";
            xil_printf("GAME RESULT score=%u perfect=%u good=%u miss=%u combo=%u best=%u\r\n",
                r->score,r->perfect,r->good,r->miss,r->max_combo,sd_player_best());
        }
        return;
    }
    if(pressed&1U){mode^=1U;show_popup(mode?POPUP_SETTINGS:POPUP_NONE,now);xil_printf("PLAYER mode%u policy=%u\r\n",mode+1U,policy);}
    else if(pressed&32U){
        if(mode){policy=(policy+1U)%3U;show_popup(POPUP_POLICY,now);xil_printf("PLAY POLICY %u (0=STOP,1=SEQUENCE,2=REPEAT)\r\n",policy);}
        else {hdmi_display_refresh();sd_player_init();}
    }else if(pressed&2U){
        if(mode){int was_playing=v.state==SCORE_PLAYING;
            int rc=was_playing?score_pause_local(now):0;
            if(rc==0){
                rc=musicbox_set_gain(musicbox_get_gain()==1U?0U:1U);
                if(was_playing && score_resume_local(timer_ms())!=0)
                    xil_printf("Audio playback could not resume.\r\n");
            }
            show_popup(rc==0?POPUP_GAIN:POPUP_GAIN_FAILED,now);
        }else toggle(now);
    }else if(pressed&4U){if(mode){int rc=cycle_volume();show_popup(rc==0?POPUP_VOLUME:POPUP_VOLUME_FAILED,now);}else choose(1);}
    score_display_view(&v,now);
    if(owner && loaded && v.state==SCORE_FINISHED && policy && !score_protocol_busy()){
        if(policy==1U)choose(1);
        if(loaded)(void)score_play_local(timer_ms());
    }
}
