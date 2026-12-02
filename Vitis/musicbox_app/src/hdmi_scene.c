#include "hdmi_scene.h"
#include <string.h>
#include "mb_text.h"
#include "ui_zh.h"
#include "sd_player.h"
#include "codec_adau1761.h"
#include "musicbox_control.h"
/* Packed LE bytes map to the 144x45 8x16 text plane starting at x=64.
 * A cell is used once per scene; narrow notes never overwrite a neighbour. */
void hdmi_put_text(uint32_t *words,unsigned col,unsigned row,const char *text)
{
    if(row>=HDMI_TEXT_ROWS)return;
    while(*text && col<HDMI_TEXT_COLS){
        unsigned index=row*HDMI_TEXT_COLS+col;
        uint8_t c=(uint8_t)*text++;
        if(c>=0xe0U && c<=0xefU && text[0] && text[1]){
            uint32_t cp=((uint32_t)c&15U)<<12|((uint32_t)(uint8_t)text[0]&63U)<<6|((uint8_t)text[1]&63U);
            unsigned glyph=ui_zh_glyph(cp,(words[0]>>16)&1U);text+=2;
            if(glyph && col+1U<HDMI_TEXT_COLS){
                unsigned code=glyph;
                for(unsigned half=0;half<2U;++half){
                    unsigned cell=row*HDMI_TEXT_COLS+col++;
                    words[HDMI_TEXT_WORD+cell/4U]&=~(255U<<((cell%4U)*8U));
                    words[HDMI_TEXT_WORD+cell/4U]|=(code+half)<<((cell%4U)*8U);
                }
                continue;
            }
            c='?';
        }
        words[HDMI_TEXT_WORD+index/4U]&=~(255U<<((index%4U)*8U));
        words[HDMI_TEXT_WORD+index/4U]|=(uint32_t)c<<((index%4U)*8U);++col;
    }
}
#define put_text hdmi_put_text
static void note_name(unsigned pitch,char out[5])
{
    static const char *const names[12]={"C","C#","D","D#","E","F","F#","G","G#","A","A#","B"};
    if(pitch>127U)pitch=127U;
    unsigned k=0;const char *name=names[pitch%12U];
    while(*name){out[k++]=*name=='#' ? (char)127:*name;++name;}
    int octave=(int)(pitch/12U)-1;
    if(octave<0){out[k++]='-';octave=-octave;}
    out[k++]=(char)('0'+octave);out[k]=0;
}
static uint32_t display_time(uint32_t ms)
{
    uint32_t seconds=ms/1000U,minutes=seconds/60U;
    seconds%=60U;
    return (minutes/100U)%10U<<16 | (minutes/10U)%10U<<12 |
        minutes%10U<<8 | (seconds/10U)<<4 | seconds%10U;
}

/* Musical mapping is independent of the rotating hardware voice allocator. */
uint8_t hdmi_pitch_from_phase(uint32_t phase)
{
    static const uint32_t phases[128]={731558U,775059U,821146U,869974U,921705U,976513U,1034579U,1096099U,1161276U,1230329U,1303488U,1380998U,1463116U,1550118U,1642292U,1739948U,1843411U,1953026U,2069159U,2192197U,2322552U,2460658U,2606977U,2761996U,2926232U,3100235U,3284585U,3479896U,3686822U,3906052U,4138318U,4384395U,4645104U,4921317U,5213953U,5523991U,5852465U,6200470U,6569170U,6959793U,7373644U,7812103U,8276635U,8768789U,9290209U,9842633U,10427907U,11047982U,11704930U,12400941U,13138339U,13919586U,14747287U,15624207U,16553270U,17537579U,18580418U,19685267U,20855814U,22095965U,23409859U,24801882U,26276679U,27839171U,29494575U,31248413U,33106541U,35075158U,37160835U,39370534U,41711627U,44191930U,46819719U,49603764U,52553357U,55678342U,58989149U,62496826U,66213081U,70150316U,74321671U,78741067U,83423255U,88383859U,93639437U,99207528U,105106715U,111356685U,117978298U,124993653U,132426162U,140300631U,148643341U,157482134U,166846509U,176767719U,187278874U,198415056U,210213429U,222713370U,235956596U,249987305U,264852324U,280601263U,297286682U,314964268U,333693018U,353535438U,374557749U,396830112U,420426858U,445426740U,471913192U,499974611U,529704648U,561202526U,594573365U,629928537U,667386037U,707070876U,749115498U,793660223U,840853716U,890853480U,943826385U,999949222U,1059409297U,1122405052U};
    unsigned lo=0,hi=127;
    if(phase>=phases[127])return 127;
    while(lo<hi){
        unsigned mid=(lo+hi)/2U;
        if(phases[mid]<phase)lo=mid+1U;else hi=mid;
    }
    if(lo && phase-phases[lo-1U]<phases[lo]-phase)--lo;
    return (uint8_t)lo;
}

void hdmi_scene_build(uint32_t words[HDMI_SCENE_WORDS],const struct hdmi_scene_input *in)
{
    uint32_t span=(uint32_t)in->high-in->low+1U,n,rects=0,overflow=0,active=0;
    uint8_t lane_notes[8][4]={{0}},lane_note_count[8]={0};
    char text[100];
    memset(words,0,HDMI_SCENE_WORDS*sizeof(words[0]));
    if(span<8U)span=8U;
    words[0]=in->state;words[1]=in->low;words[2]=span;
    words[3]=in->total_ms ? (uint32_t)(((uint64_t)in->elapsed_ms*1152U)/in->total_ms):0;
    if(words[3]>1152U)words[3]=1152U;
    words[5]=in->count;words[8]=display_time(in->elapsed_ms);words[9]=display_time(in->total_ms);
    put_text(words,0,1,"八音盒");
    static const char *const states[9]={"待机","上传中","就绪","播放中","已停止","已结束","演示","错误","暂停"};
    mb_format(text,sizeof(text),"%s",states[in->state<9U?in->state:7U]);
    put_text(words,130,1,text);
    put_text(words,0,3,(in->title && in->title[0])?in->title:"未选择曲目");
    mb_format(text,sizeof(text),"%02u:%02u / %02u:%02u    %3u%%    音符 %u",
        (unsigned)(in->elapsed_ms/60000U),(unsigned)(in->elapsed_ms/1000U%60U),
        (unsigned)(in->total_ms/60000U),(unsigned)(in->total_ms/1000U%60U),
        (unsigned)(words[3]*100U/1152U),(unsigned)in->count);
    put_text(words,0,5,text);put_text(words,122,5,"预览 3.07s");
    put_text(words,0,8,"即将演奏");
    mb_format(text,sizeof(text),"SD  %s  %u/%u",in->library_status?in->library_status:"",in->track_count?in->selected_track+1U:0U,in->track_count);
    put_text(words,82,3,text);put_text(words,130,8,"低音 > 高音");
    if(sd_player_mode())put_text(words,0,44,"MODE 2    BTN0 播放方式     BTN1 返回     BTN2 增益     BTN3 音量     SW0 音游     SW1 静音");
    else put_text(words,0,44,"MODE 1    BTN0 刷新     BTN1 设置     BTN2 播放/暂停     BTN3 下一首     SW0 音游     SW1 静音");
    static const char *const policies[]={"播完停止","顺序播放","单曲循环"};
    mb_format(text,sizeof(text),"%s    x%u    %ddB",policies[sd_player_policy()%3U],1U<<musicbox_get_gain(),codec_volume_db());
    put_text(words,54,5,text);
    for(n=0;n<8U;++n){
        uint32_t lo=in->low+(n*span+7U)/8U;
        uint32_t hi=in->low+((n+1U)*span+7U)/8U-1U;
        words[16U+n]=((lo/100U)%10U)|(((lo/10U)%10U)<<4)|((lo%10U)<<8)|
            (((hi/100U)%10U)<<12)|(((hi/10U)%10U)<<16)|((hi%10U)<<20);
        char a[5],b[5];note_name(lo,a);note_name(hi,b);
        mb_format(text,sizeof(text),"%s - %s",a,b);
        put_text(words,n*18U+9U-(unsigned)strlen(text)/2U,42,text);
    }
    /* Nearest future events are retained before farther-away rectangles.
     * Active notes are added in the first pass so dense scores cannot hide
     * the currently sounding long note behind many future onsets. */
    for(unsigned pass=0;pass<2U;++pass)for(n=0;n<in->count;++n){
        const struct hdmi_note *note=&in->notes[n];
        int64_t start=(int64_t)note->start_ms-in->elapsed_ms;
        int64_t end=start+note->duration_ms;
        int is_active=start<=0 && end>0;
        uint32_t relative,lane,first,last,width,x0,x1;
        int32_t y0,y1;
        if(start>HDMI_LOOKAHEAD_MS){if(in->state!=SCORE_DEMO)break;else continue;}
        if((pass==0)!=is_active || end<=0)continue;
        if(note->pitch<in->low || (uint32_t)note->pitch>=in->low+span)continue;
        relative=note->pitch-in->low;lane=relative*8U/span;
        first=(lane*span+7U)/8U;last=((lane+1U)*span+7U)/8U;
        width=last-first;
        x0=64U+lane*144U+8U+(relative-first)*124U/width;
        x1=64U+lane*144U+8U+(relative-first+1U)*124U/width-2U;
        y0=556-(int32_t)(end*396/HDMI_LOOKAHEAD_MS);
        y1=556-(int32_t)(start*396/HDMI_LOOKAHEAD_MS);
        if(y0<160)y0=160;
        if(y1>556)y1=556;
        if(y1-y0<4)y0=y1-4;
        if(y0<160)y0=160;
        if(y1<=160 || y0>=556)continue;
        if(is_active && (in->state==SCORE_PLAYING || in->state==SCORE_DEMO)){
            active|=1U<<lane;
            unsigned have=0;for(unsigned j=0;j<lane_note_count[lane];++j)if(lane_notes[lane][j]==note->pitch)have=1;
            if(!have && lane_note_count[lane]<4U)lane_notes[lane][lane_note_count[lane]++]=note->pitch;
        }
        if(rects==HDMI_SCENE_RECTS){++overflow;continue;}
        words[32U+rects*2U]=x0|(x1<<16)|(lane<<29);
        words[33U+rects*2U]=(uint32_t)y0|((uint32_t)y1<<16);
        ++rects;
    }
    words[4]=active;words[7]=rects;words[10]=overflow;
    for(n=0;n<8U;++n){
        text[0]=0;
        for(unsigned j=0;j<lane_note_count[n];++j){
            char name[5];note_name(lane_notes[n][j],name);
            if(j)strcat(text," ");
            strcat(text,name);
        }
        if(!text[0])strcpy(text,"--");
        if(strlen(text)>16U){text[15]='+';text[16]=0;}
        put_text(words,n*18U+9U-(unsigned)strlen(text)/2U,37,text);
    }
    if(in->popup!=POPUP_NONE){
        words[0]|=1U<<17;
        put_text(words,43,16,"MODE 2   /   播放设置");
        if(in->popup==POPUP_GAIN_FAILED || in->popup==POPUP_VOLUME_FAILED){
            put_text(words,43,19,in->popup==POPUP_GAIN_FAILED?"增益":"音量");
            put_text(words,43,22,"Audio unavailable");
            put_text(words,43,26,"Setting not applied");
            return;
        }
        const char *policy=policies[sd_player_policy()%3U];
        if(in->popup==POPUP_SETTINGS)put_text(words,43,19,"当前设置");
        else if(in->popup==POPUP_POLICY)put_text(words,43,19,"播放方式");
        else if(in->popup==POPUP_GAIN)put_text(words,43,19,"当前增益");
        else put_text(words,43,19,"当前音量");
        if(in->popup==POPUP_GAIN)mb_format(text,sizeof(text),"x%u",1U<<musicbox_get_gain());
        else if(in->popup==POPUP_VOLUME)mb_format(text,sizeof(text),"%d dB",codec_volume_db());
        else mb_format(text,sizeof(text),"%s",policy);
        put_text(words,43,22,text);
        mb_format(text,sizeof(text),"%s    |    x%u    |    %d dB",policy,1U<<musicbox_get_gain(),codec_volume_db());
        put_text(words,43,26,text);
    }
}
