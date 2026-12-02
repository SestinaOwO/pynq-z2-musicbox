#include "hdmi_scene.h"
#include "rhythm.h"
#include "sd_player.h"
#include <string.h>
#include "mb_text.h"
static void text(uint32_t *w,unsigned col,unsigned row,const char *s){hdmi_put_text(w,col,row,s);}
static void rect(uint32_t *w,unsigned *count,unsigned x0,unsigned x1,int y0,int y1,unsigned color){
    if(y0<160)y0=160;
    if(y1>556)y1=556;
    if(y1<=y0 || *count>=HDMI_SCENE_RECTS)return;
    unsigned i=32U+(*count)*2U;w[i]=x0|(x1<<16)|(color<<29);w[i+1U]=(unsigned)y0|((unsigned)y1<<16);++*count;
}
void hdmi_game_scene(uint32_t w[HDMI_SCENE_WORDS]){
    const struct rhythm_view *r=rhythm_view();const struct rhythm_note *notes=rhythm_notes();char line[140];
    memset(w,0,HDMI_SCENE_WORDS*sizeof(w[0]));
    w[0]=0x10000U|(r->page<<8);w[3]=r->end_ms?(uint32_t)((uint64_t)r->elapsed_ms*1152U/r->end_ms):0;
    if(w[3]>1152U)w[3]=1152U;
    text(w,0,1,"音游   舒缓 + 双线");
    text(w,0,3,sd_player_title(sd_player_selected()));
    mb_format(line,sizeof(line),"SCORE %07u     COMBO %u     BEST %07u",r->score,r->combo,sd_player_best());text(w,0,5,line);
    if(r->page==RHYTHM_MENU){
        text(w,4,10,"选关菜单");
        if(!sd_player_count()){text(w,8,14,sd_player_status());text(w,8,17,"BTN0 / BTN3   Retry SD");}
        unsigned selected=sd_player_selected(),first=selected>2U?selected-2U:0U;
        for(unsigned i=first;i<sd_player_count() && i<first+7U;++i){
            mb_format(line,sizeof(line),"%s %02u   %.64s",i==selected?">>":"  ",i+1U,sd_player_title(i));text(w,8,14U+(i-first)*3U,line);
        }
        mb_format(line,sizeof(line),"音符 %u    长按 %u    双键 %u    最高分 %07u",r->count,r->holds,r->pairs,sd_player_best());text(w,4,37,line);
        text(w,4,40,"BTN0 开始    BTN3 下一首    SW0 返回播放器");
    }else if(r->page==RHYTHM_RESULT){
        text(w,4,11,"本曲结束");
        mb_format(line,sizeof(line),"SCORE       %07u",r->score);text(w,12,16,line);
        mb_format(line,sizeof(line),"BEST        %07u",sd_player_best());text(w,12,19,line);
        mb_format(line,sizeof(line),"PERFECT  %4u     GOOD  %4u     MISS  %4u",r->perfect,r->good,r->miss);text(w,12,23,line);
        mb_format(line,sizeof(line),"MAX COMBO   %u",r->max_combo);text(w,12,27,line);
        text(w,12,31,sd_player_status());
        text(w,4,38,"BTN0 开始    BTN1 返回选关    BTN2 重新开始    BTN3 下一首");
    }else{
        unsigned rects=0;
        for(unsigned i=0;i<r->count;++i){const struct rhythm_note *n=&notes[i];
            int64_t until=(int64_t)n->time_ms-r->elapsed_ms;
            if(until>2900)break;
            if(n->state==RHYTHM_DONE || until+(int64_t)n->duration_ms < -160)continue;
            int y=556-(int)(until*396/2600);
            int tail=556-(int)((until+n->duration_ms)*396/2600);
            unsigned x=64U+n->column*288U,color=n->key?5U:0U;
            if(n->duration_ms)rect(w,&rects,x+128,x+160,tail,y,color);
            rect(w,&rects,x+48,x+240,y-8,y+2,color);
        }
        w[7]=rects;if(r->indicator)w[4]=0x80000000U|r->indicator_column;
        if(r->page==RHYTHM_PAUSE){
            w[0]|=1U<<17;
            text(w,43,16,"PAUSE   /   已暂停");
            mb_format(line,sizeof(line),"%.44s",sd_player_title(sd_player_selected()));text(w,43,19,line);
            text(w,43,22,"BTN0  继续");text(w,72,22,"BTN1  返回选关");
            text(w,43,25,"BTN2  重新开始");text(w,72,25,"BTN3  下一首");
        }
        else if(r->elapsed_ms<2000){text(w,62,18,"准备开始");}
        else if(r->judgement && r->elapsed_ms-r->judgement_ms<550U){
            static const char *const labels[]={"","PERFECT","GOOD","MISS"};text(w,63,12,labels[r->judgement]);
            if(r->combo>1U){mb_format(line,sizeof(line),"COMBO x%u",r->combo);text(w,61,14,line);}
        }
        text(w,12,37,"左判定 BTN2");text(w,104,37,"右判定 BTN1");
        text(w,4,40,"BTN0 开始/暂停/继续    SW1 静音    SW0 返回播放器");
    }
    text(w,0,43,"SD MIDI  /  GENTLE + SPLIT  /  NO ROTATION  /  PERFECT +/-80ms  GOOD +/-160ms");
}
