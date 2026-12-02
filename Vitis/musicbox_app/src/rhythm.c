/* Portable gentle/split chart compiler and two-key tap/hold judgement. */
#include "rhythm.h"
#include <string.h>
#include <stdlib.h>
#include <math.h>
struct candidate { unsigned first,last,primary,alt; int prior; double rank,best; unsigned take; };
static struct candidate groups[MIDI_MAX_NOTES];
static unsigned order[MIDI_MAX_NOTES],chosen[MIDI_MAX_NOTES];
static struct rhythm_note chart[RHYTHM_MAX_NOTES];
static const struct midi_note *source;
static struct rhythm_view view;
static unsigned judged,earned,last_down;
static uint32_t random_state;
static int compare(const void *aa,const void *bb){
    unsigned a=*(const unsigned *)aa,b=*(const unsigned *)bb;
    if(source[a].start_ms!=source[b].start_ms)return source[a].start_ms<source[b].start_ms?-1:1;
    if(source[a].pitch!=source[b].pitch)return source[a].pitch>source[b].pitch?-1:1;
    return a<b?-1:a!=b;
}
static double rank_note(const struct midi_note *n,double center,double previous){
    return (double)n->velocity/127.0+(n->duration_ms<1200?n->duration_ms:1200)/1900.0
        -fmax(0,center-5-n->pitch)*.055-fmax(0,n->pitch-center-23)*.04
        -fmax(0,fabs(n->pitch-previous)-7)*.035;
}
uint32_t rhythm_fingerprint(const uint8_t *data,unsigned size){
    uint32_t h=2166136261U;for(unsigned i=0;i<size;++i)h=(h^data[i])*16777619U;
    return h;
}
static unsigned random_bit(void){
    random_state^=random_state<<13;random_state^=random_state>>17;random_state^=random_state<<5;
    return random_state&1U;
}
int rhythm_compile(const struct midi_result *s){
    if(!s || !s->count || s->count>MIDI_MAX_NOTES)return -1;
    memset(&view,0,sizeof(view));source=s->notes;view.end_ms=s->end_ms;
    unsigned hist[128]={0};for(unsigned i=0;i<s->count;++i){order[i]=i;++hist[source[i].pitch];}
    unsigned a=0,b=0,cumulative=0;
    for(unsigned p=0;p<128;++p){unsigned before=cumulative;cumulative+=hist[p];
        if(before<=(s->count-1U)/2U && cumulative>(s->count-1U)/2U)a=p;
        if(before<=s->count/2U && cumulative>s->count/2U)b=p;
    }
    double center=(a+b)/2.0,previous=center;
    qsort(order,s->count,sizeof(order[0]),compare);
    unsigned ng=0;
    for(unsigned i=0;i<s->count;){
        struct candidate *g=&groups[ng++];g->first=i;g->primary=i;
        uint32_t anchor=source[order[i]].start_ms;
        while(i<s->count && source[order[i]].start_ms-anchor<=42U)++i;
        g->last=i;g->rank=rank_note(&source[order[g->first]],center,previous);
        for(unsigned j=g->first+1U;j<g->last;++j){double r=rank_note(&source[order[j]],center,previous);
            if(r>g->rank){g->rank=r;g->primary=j;}}
        const struct midi_note *primary=&source[order[g->primary]];
        double alt_rank=-1e30;g->alt=s->count;
        for(unsigned j=g->first;j<g->last;++j){const struct midi_note *n=&source[order[j]];
            if(j==g->primary || abs((int)n->pitch-primary->pitch)<4 || n->velocity<primary->velocity*.68)continue;
            double r=rank_note(n,center,previous);if(r>alt_rank){alt_rank=r;g->alt=j;}}
        previous=primary->pitch;
    }
    /* Representative times can differ by <=42ms within their anchored group.
     * Adjacent groups remain sorted, so weighted interval DP is linear. */
    int prior=-1;
    for(unsigned i=0;i<ng;++i){struct candidate *g=&groups[i];uint32_t t=source[order[g->primary]].start_ms;
        while(prior+1<(int)i && t-source[order[groups[prior+1].primary]].start_ms>=380U)++prior;
        g->prior=prior;double value=fmax(.2,g->rank)+(prior>=0?groups[prior].best:0);
        double old=i?groups[i-1U].best:0;g->take=value>old;g->best=g->take?value:old;
    }
    unsigned nc=0;for(int i=(int)ng-1;i>=0;){if(groups[i].take){chosen[nc++]=(unsigned)i;i=groups[i].prior;}else --i;}
    for(unsigned i=0;i<nc/2U;++i){unsigned tmp=chosen[i];chosen[i]=chosen[nc-1U-i];chosen[nc-1U-i]=tmp;}
    int64_t available[2]={-10000,-10000};unsigned last_key=1;
    for(unsigned i=0;i<nc;++i){const struct candidate *g=&groups[chosen[i]];
        const struct midi_note *n=&source[order[g->primary]];uint32_t t=n->start_ms;
        int pair=g->alt<s->count && (int64_t)t-available[0]>=380 && (int64_t)t-available[1]>=380 && i%5U==0;
        if(pair){const struct midi_note *alt=&source[order[g->alt]];
            for(unsigned key=0;key<2;++key){const struct midi_note *p=(key==(n->pitch<alt->pitch?0U:1U))?n:alt;
                if(view.count>=RHYTHM_MAX_NOTES)return -1;
                chart[view.count++]=(struct rhythm_note){.time_ms=t,.pitch=p->pitch,.key=(uint8_t)key};available[key]=t;}
            ++view.pairs;
        }else{
            uint32_t next=i+1U<nc?source[order[groups[chosen[i+1U]].primary]].start_ms:s->end_ms-500U;
            int64_t hold=(int64_t)next-t-190; if(hold>(int64_t)n->duration_ms)hold=n->duration_ms;
            if(hold>3800)hold=3800;
            if(hold<700)hold=0;
            last_key^=1U;if(view.count>=RHYTHM_MAX_NOTES)return -1;
            chart[view.count++]=(struct rhythm_note){.time_ms=t,.duration_ms=(uint32_t)hold,.pitch=n->pitch,.key=(uint8_t)last_key};
            available[last_key]=(int64_t)t+hold;if(hold)++view.holds;
        }
    }
    random_state=2166136261U;for(unsigned i=0;i<view.count;++i)random_state=(random_state^chart[i].time_ms^chart[i].key)*16777619U;
    if(!random_state)random_state=1;
    unsigned remaining[2]={0},bag[2]={0};
    for(unsigned i=0;i<view.count;++i){unsigned key=chart[i].key;
        if(!remaining[key]){bag[key]=random_bit();remaining[key]=2;}
        chart[i].column=(uint8_t)(key*2U+bag[key]);bag[key]^=1U;--remaining[key];}
    for(unsigned i=0;i<view.count;++i)chart[i].time_ms+=RHYTHM_LEAD_MS;
    view.end_ms+=RHYTHM_LEAD_MS;rhythm_menu();return 0;
}
const struct rhythm_note *rhythm_notes(void){return chart;}
const struct rhythm_view *rhythm_view(void){return &view;}
void rhythm_menu(void){view.page=RHYTHM_MENU;view.down=0;view.indicator=0;last_down=0;}
void rhythm_start(unsigned best){
    view.page=RHYTHM_PLAY;view.elapsed_ms=view.combo=view.max_combo=view.perfect=view.good=view.miss=view.score=0;
    view.best=best;view.judgement=RHYTHM_NONE;view.down=0;view.indicator=0;last_down=judged=earned=0;
    for(unsigned i=0;i<view.count;++i){chart[i].state=RHYTHM_PENDING;chart[i].value=0;chart[i].hold_start=0;}
}
void rhythm_pause(void){if(view.page==RHYTHM_PLAY){view.page=RHYTHM_PAUSE;view.down=0;view.indicator=0;}}
void rhythm_resume(void){if(view.page==RHYTHM_PAUSE){view.page=RHYTHM_PLAY;last_down=0;}}
static void finish(struct rhythm_note *n,unsigned value,unsigned judgement,uint32_t t){
    n->state=RHYTHM_DONE;n->value=(uint16_t)value;earned+=value;++judged;
    view.score=view.count?(unsigned)(((uint64_t)earned*1000000U+view.count*500U)/(view.count*1000U)):0;
    view.judgement=judgement;view.judgement_ms=t;
    if(judgement==RHYTHM_MISS){++view.miss;view.combo=0;}else{
        if(judgement==RHYTHM_PERFECT)++view.perfect;else ++view.good;
        ++view.combo;if(view.combo>view.max_combo)view.max_combo=view.combo;
    }
}
void rhythm_service(uint32_t t,unsigned down){
    if(view.page!=RHYTHM_PLAY)return;
    view.elapsed_ms=t;down&=3U;unsigned pressed=down&~last_down;view.down=down;last_down=down;
    /* Complete sustained notes before checking a new head. Pause freezes t. */
    for(unsigned i=0;i<view.count;++i){struct rhythm_note *n=&chart[i];if(n->state!=RHYTHM_HOLDING)continue;
        uint32_t end=n->time_ms+n->duration_ms;
        if((down&(1U<<n->key)) && t+45U<end)continue;
        uint32_t start=n->hold_start>n->time_ms?n->hold_start:n->time_ms;
        uint32_t coverage=t>start?t-start:0;
        if(coverage>n->duration_ms)coverage=n->duration_ms;
        if(t+45U>=end)coverage=end>start?end-start:0;
        unsigned value=(n->head_perfect?500U:325U)+(unsigned)((uint64_t)coverage*500U/n->duration_ms);
        unsigned j=coverage*2U<n->duration_ms?RHYTHM_MISS:
            n->head_perfect && coverage*100U>=n->duration_ms*95U?RHYTHM_PERFECT:RHYTHM_GOOD;
        finish(n,j==RHYTHM_MISS?0U:value,j,t);
    }
    for(unsigned key=0;key<2;++key)if(pressed&(1U<<key)){
        struct rhythm_note *nearest=0;unsigned distance=161;
        for(unsigned i=0;i<view.count;++i){struct rhythm_note *n=&chart[i];
            if(n->state!=RHYTHM_PENDING || n->key!=key)continue;
            unsigned d=t>n->time_ms?t-n->time_ms:n->time_ms-t;
            if(d<distance){nearest=n;distance=d;}}
        if(nearest){if(nearest->duration_ms){nearest->state=RHYTHM_HOLDING;
                nearest->hold_start=t;nearest->head_perfect=(uint8_t)(distance<=80U);
                view.judgement=distance<=80U?RHYTHM_PERFECT:RHYTHM_GOOD;view.judgement_ms=t;
            }else finish(nearest,distance<=80U?1000U:650U,distance<=80U?RHYTHM_PERFECT:RHYTHM_GOOD,t);}
    }
    view.indicator=0;unsigned nearest_distance=0xffffffffU,holding=0;
    for(unsigned i=0;i<view.count;++i){struct rhythm_note *n=&chart[i];
        if(n->state==RHYTHM_PENDING && (uint64_t)t>n->time_ms+160U)finish(n,0,RHYTHM_MISS,t);
        if(!(down&(1U<<n->key)))continue;
        unsigned active=n->state==RHYTHM_HOLDING;
        unsigned d=t>n->time_ms?t-n->time_ms:n->time_ms-t;
        if(!active && (n->state==RHYTHM_DONE?(!n->value || d>200U):n->time_ms>t+2900U || t>n->time_ms+200U))continue;
        if(active && !holding){view.indicator=0;nearest_distance=0xffffffffU;holding=1;}
        if(holding && !active)continue;
        if(!view.indicator || d<nearest_distance){view.indicator=1;view.indicator_column=n->column;nearest_distance=d;}
    }
    if(t>=view.end_ms){
        for(unsigned i=0;judged<view.count && i<view.count;++i)
            if(chart[i].state!=RHYTHM_DONE)finish(&chart[i],0,RHYTHM_MISS,t);
        view.page=RHYTHM_RESULT;view.down=0;view.indicator=0;
    }
}
