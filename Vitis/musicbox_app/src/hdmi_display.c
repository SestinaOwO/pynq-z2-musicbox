#include "hdmi_display.h"
#include "hdmi_scene.h"
#include "xil_io.h"
#include "xil_printf.h"
#include "sd_player.h"
#include "sleep.h"
#include "rhythm.h"
#include <string.h>

#define HDMI_BASE 0x43C10000U
#define HDMI_ID 0x4d42564dU
static uint32_t words[HDMI_SCENE_WORDS];
static struct hdmi_note notes[SCORE_MAX_EVENTS],demo[8];
static uint32_t generation=0xffffffffU,cached_count;
static uint8_t low=60,high=84;
static int enabled;
static uint64_t last_update,demo_epoch;
static unsigned demo_next;
static unsigned write_index;
static int scene_pending;
static uint32_t sent_cache[HDMI_SCENE_WORDS*2U];
static int bank_valid[2];static unsigned next_bank;
static int committed_result;
static const char *audio_fault;
void hdmi_display_audio_fault(const char *message){audio_fault=message;}
int hdmi_display_result_visible(void){
    return enabled && committed_result && (Xil_In32(HDMI_BASE+4U)&3U)==2U;
}
void hdmi_display_refresh(void){
    scene_pending=0;bank_valid[0]=bank_valid[1]=0;
    committed_result=0;
    Xil_Out32(HDMI_BASE+16U,1U);
}

int hdmi_display_init(void)
{
    if(Xil_In32(HDMI_BASE)!=HDMI_ID){
        xil_printf("HDMI V13 ID mismatch; use musicbox_rhythm_v13 XSA/bitstream.\r\n");return -1;
    }
    enabled=1;last_update=0;demo_next=0;scene_pending=0;bank_valid[0]=bank_valid[1]=0;
    xil_printf("HDMI V13 OK: offline rhythm / player, four columns, shared line, no rotation.\r\n");
    return 0;
}

void hdmi_display_demo_stop(void)
{
    unsigned n;for(n=0;n<8U;++n)demo[n].duration_ms=0;
}

/* Startup-only display, independent of the SD library and the audio codec.
 * Commit the complete first frame; bound the wait if HDMI has no lock. */
void hdmi_display_boot(const char *step){
    if(!enabled)return;
    for(unsigned pass=0;pass<2U;++pass){
        unsigned polls=0;
        while((Xil_In32(HDMI_BASE+4U)&3U)!=2U){
            if(++polls>=1600U)return;
            usleep(100);
        }
        if(pass)return;
        memset(words,0,sizeof(words));words[0]=1U<<17;
        hdmi_put_text(words,43,16,"MUSICBOX   /   V13.1");
        hdmi_put_text(words,43,21,step);
        for(unsigned i=0;i<HDMI_SCENE_WORDS;++i)Xil_Out32(HDMI_BASE+0x100U+4U*i,words[i]);
        SYNCHRONIZE_IO;Xil_Out32(HDMI_BASE+8U,1U);SYNCHRONIZE_IO;
        scene_pending=0;bank_valid[0]=bank_valid[1]=0;committed_result=0;
    }
}

void hdmi_display_demo_note(unsigned pitch,unsigned duration,uint64_t now)
{
    if(demo_epoch==0)demo_epoch=now;
    demo[demo_next].start_ms=(uint32_t)(now-demo_epoch);
    demo[demo_next].duration_ms=duration;demo[demo_next].pitch=(uint8_t)pitch;
    demo_next=(demo_next+1U)%8U;
}

void hdmi_display_service(uint64_t now)
{
    struct score_display_view view;
    struct hdmi_scene_input scene;
    uint32_t status,n;
    if(!enabled)return;
    status=Xil_In32(HDMI_BASE+4U);
    if(!(status&2U)){scene_pending=0;bank_valid[0]=bank_valid[1]=0;return;}
    if(status&1U)return;
    if(scene_pending){
        /* Bound AXI work per main-loop pass. Audio service always runs first;
         * a complete scene still switches atomically at the next VBLANK. */
        unsigned budget=192U;
        for(;write_index<HDMI_SCENE_WORDS && budget; ++write_index){
            /* Each inactive bank has its own previous content. The array
             * below keeps the last scene from two commits ago. */
            unsigned cache=next_bank*HDMI_SCENE_WORDS+write_index;
            if(!bank_valid[next_bank] || sent_cache[cache]!=words[write_index]){
                Xil_Out32(HDMI_BASE+0x100U+write_index*4U,words[write_index]);--budget;
                sent_cache[cache]=words[write_index];
            }
        }
        if(write_index==HDMI_SCENE_WORDS){
            SYNCHRONIZE_IO;Xil_Out32(HDMI_BASE+8U,1U);SYNCHRONIZE_IO;
            committed_result=(words[0]&0x10300U)==(0x10000U|(RHYTHM_RESULT<<8));
            scene_pending=0;bank_valid[next_bank]=1;
        }
        return;
    }
    if(now-last_update<16U)return;
    last_update=now;
    score_display_view(&view,now);
    if(generation!=view.generation){
        struct score_display_event event;
        cached_count=0;low=127;high=0;
        for(n=0;n<view.count && n<SCORE_MAX_EVENTS;++n){
            if(score_display_event(n,&event)!=0)break;
            notes[n].start_ms=event.time_ms;notes[n].duration_ms=event.duration_ms;
            notes[n].pitch=hdmi_pitch_from_phase(event.phase);
            if(notes[n].pitch<low)low=notes[n].pitch;
            if(notes[n].pitch>high)high=notes[n].pitch;
            ++cached_count;
        }
        if(cached_count==0){low=60;high=84;}
        generation=view.generation;
    }
    scene.state=view.state;scene.elapsed_ms=view.elapsed_ms;scene.total_ms=view.end_ms;
    scene.count=cached_count;scene.low=low;scene.high=high;scene.notes=notes;
    scene.title=score_display_title();
    scene.library_status=sd_player_status();scene.selected_track=sd_player_selected();scene.track_count=sd_player_count();
    scene.popup=sd_player_popup(now);
    if(view.state==SCORE_UPLOAD || view.state==SCORE_ERROR)scene.count=0;
    for(n=0;n<8U;++n){
        if(demo[n].duration_ms && now-demo_epoch>=demo[n].start_ms &&
           now-demo_epoch<demo[n].start_ms+demo[n].duration_ms && view.state!=SCORE_PLAYING){
            scene.state=SCORE_DEMO;scene.notes=demo;scene.count=8;scene.low=72;scene.high=84;
            scene.title="Board keyboard / Twinkle demo";
            scene.elapsed_ms=(uint32_t)(now-demo_epoch);scene.total_ms=0;break;
        }
    }
    if(sd_player_game())hdmi_game_scene(words);else hdmi_scene_build(words,&scene);
    if(audio_fault)hdmi_put_text(words,81,1,audio_fault);
    next_bank=(status>>4)&1U;write_index=0;scene_pending=1;
}
