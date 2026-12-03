#include "hdmi_scene.h"
#include "rhythm.h"
#include "sd_player.h"
#include <stdio.h>
#include <assert.h>
#ifdef ARM_SCENE_TEST
#include "mb_text.h"
static unsigned semihost(unsigned op,const void *p){
    register unsigned r0 __asm__("r0")=op;
    register const void *r1 __asm__("r1")=p;
    __asm__ volatile ("svc 0x123456":"+r"(r0):"r"(r1):"memory");
    return r0;
}
#endif
static unsigned selected,mode;
int sd_player_game(void){return 1;}
unsigned sd_player_selected(void){return selected;}
unsigned sd_player_count(void){return 4;}
unsigned sd_player_best(void){return 867530;}
unsigned sd_player_mode(void){return mode;}
unsigned sd_player_policy(void){return 0;}
unsigned musicbox_get_gain(void){return 1;}
int codec_volume_db(void){return -24;}
const char *sd_player_status(void){return "成绩已保存";}
const char *sd_player_title(unsigned i){static const char *names[]={"Anna Magdalena - 04","Schumann Op.15 No.7","The Portrait","The Ludlows"};return names[i%4];}
static void write_words(const char *name, const uint32_t *words){
#ifdef ARM_SCENE_TEST
    char line[12];semihost(4,name);semihost(4,"\n");
    for(unsigned i=0;i<HDMI_SCENE_WORDS;++i){mb_format(line,sizeof(line),"%08X\n",words[i]);semihost(4,line);}
#else
    FILE *f=fopen(name,"w");assert(f);
    for(unsigned i=0;i<HDMI_SCENE_WORDS;++i)fprintf(f,"%08x\n",words[i]);fclose(f);
#endif
}
static void output(const char *name){
    uint32_t words[HDMI_SCENE_WORDS];hdmi_game_scene(words);
    assert(words[0]&0x10000U);write_words(name,words);
}
static void player_pages(void){
    uint32_t words[HDMI_SCENE_WORDS];
    const struct hdmi_note notes[]={{100,1100,65},{300,1400,69},{800,2000,74},{1600,900,82}};
    struct hdmi_scene_input scene={SCORE_PLAYING,750,43714,4,53,88,notes,
        "Anna Magdalena - 04","曲目就绪",0,4,POPUP_NONE};
    hdmi_scene_build(words,&scene);write_words("player_play.hex",words);
    mode=1;scene.popup=POPUP_VOLUME;hdmi_scene_build(words,&scene);write_words("player_settings.hex",words);
}
int main(void){
    player_pages();
    static struct midi_note notes[24];
    for(unsigned i=0;i<24;++i)notes[i]=(struct midi_note){i*700U,(i%4U)?300U:1500U,(uint8_t)(60U+i%12U),100,0};
    struct midi_result r={notes,24,19000};assert(rhythm_compile(&r)==0);
    output("game_menu.hex");rhythm_start(867530);rhythm_service(4200,1);output("game_play.hex");
    rhythm_pause();output("game_pause.hex");rhythm_resume();rhythm_service(22000,0);output("game_result.hex");
#ifdef ARM_SCENE_TEST
    semihost(4,"ARM SCENES PASS\n");semihost(0x18,(void *)0x20026);
#else
    puts("GAME SCENES PASS: menu/play/pause/result.");
#endif
    return 0;
}
