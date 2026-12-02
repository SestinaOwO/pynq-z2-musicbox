#include "midi_reader.h"
#include <string.h>
#define MAX_MESSAGES 65536U
#define NONE 0xffffU
enum {MSG_TEMPO,MSG_ON,MSG_OFF,MSG_PEDAL,MSG_END};
struct message {uint32_t tick,order,value;uint8_t type,ch,pitch,vel;};
static struct message messages[MAX_MESSAGES];
static struct midi_note notes[MIDI_MAX_NOTES];
static uint16_t heads[16][128],tails[16][128],sustain[16],next[MIDI_MAX_NOTES];
static uint8_t pedal[16],closed[MIDI_MAX_NOTES];
static const char *error_text="OK";
static uint32_t be32(const uint8_t *p){return (uint32_t)p[0]<<24|(uint32_t)p[1]<<16|(uint32_t)p[2]<<8|p[3];}
static uint16_t be16(const uint8_t *p){return (uint16_t)((uint16_t)p[0]<<8|p[1]);}
static int fail(const char *s){error_text=s;return -1;}
const char *midi_error(void){return error_text;}
static int vlq(const uint8_t *p,size_t end,size_t *pos,uint32_t *value)
{
    *value=0;for(unsigned n=0;n<4U;++n){
        if(*pos>=end)return -1;
        uint8_t b=p[(*pos)++];*value=(*value<<7)|(b&127U);
        if(!(b&128U))return 0;
    }return -1;
}
static int less(const struct message *a,const struct message *b)
{
    if(a->tick!=b->tick)return a->tick<b->tick;
    if((a->type==MSG_TEMPO)!=(b->type==MSG_TEMPO))return a->type==MSG_TEMPO;
    return a->order<b->order;
}
/* In-place heapsort bounds stack and time on malformed or reverse data. */
static void sift(uint32_t root,uint32_t length)
{
    for(;;){uint32_t child=root*2U+1U;if(child>=length)return;
        if(child+1U<length && less(&messages[child],&messages[child+1U]))++child;
        if(!less(&messages[root],&messages[child]))return;
        struct message temp=messages[root];messages[root]=messages[child];messages[child]=temp;root=child;
    }
}
static void sort_messages(uint32_t length)
{
    for(uint32_t n=length/2U;n>0;--n)sift(n-1U,length);
    for(uint32_t n=length;n>1U;--n){struct message t=messages[0];messages[0]=messages[n-1U];messages[n-1U]=t;sift(0,n-1U);}
}
static void close_note(uint16_t index,uint32_t stop)
{
    notes[index].duration_ms=stop>notes[index].start_ms ? stop-notes[index].start_ms:1U;closed[index]=1;
}
int midi_read(const uint8_t *data,size_t size,struct midi_result *result)
{
    uint32_t nmsg=0,serial=0,final_tick=0,nnotes=0;
    if(!data || !result || size<14 || memcmp(data,"MThd",4))return fail("Not a MIDI file");
    uint32_t header=be32(data+4);uint16_t format=be16(data+8),tracks=be16(data+10),division=be16(data+12);
    if(header<6 || header>size-8U || format>1 || !tracks || tracks>256 ||
       (format==0 && tracks!=1) || !division || (division&0x8000U))return fail("Unsupported MIDI header");
    size_t pos=8U+header;
    for(unsigned track=0;track<tracks;++track){
        if(size-pos<8 || memcmp(data+pos,"MTrk",4))return fail("Missing MIDI track");
        uint32_t length=be32(data+pos+4);pos+=8;if(length>size-pos)return fail("Truncated MIDI track");
        size_t end=pos+length;uint32_t tick=0;uint8_t running=0;
        while(pos<end){
            uint32_t delta;if(vlq(data,end,&pos,&delta) || tick>0xffffffffU-delta)return fail("Bad MIDI delta");
            tick+=delta;if(tick>final_tick)final_tick=tick;
            if(pos>=end)return fail("Truncated MIDI event");
            uint8_t status=data[pos];
            if(status>=128U){++pos;if(status<0xf0U)running=status;}
            else if(running)status=running;else return fail("Invalid running status");
            struct message msg={tick,serial++,0,MSG_END,0,0,0};int keep=0;
            if(status==0xffU){
                if(pos>=end)return fail("Truncated meta");
                uint8_t type=data[pos++];uint32_t len;
                if(vlq(data,end,&pos,&len) || len>end-pos)return fail("Bad meta length");
                if(type==0x51U){
                    if(len!=3)return fail("Bad tempo");
                    msg.value=(uint32_t)data[pos]<<16|(uint32_t)data[pos+1]<<8|data[pos+2];
                    if(!msg.value)return fail("Zero tempo");
                    msg.type=MSG_TEMPO;keep=1;
                }
                pos+=len;if(type==0x2fU){pos=end;break;}
            }else if(status==0xf0U || status==0xf7U){
                running=0;uint32_t len;if(vlq(data,end,&pos,&len) || len>end-pos)return fail("Bad SysEx");pos+=len;
            }else if(status<0xf0U){
                uint8_t kind=status&0xf0U;unsigned len=(kind==0xc0U || kind==0xd0U)?1U:2U;
                if(end-pos<len || data[pos]>=128U || (len==2U && data[pos+1]>=128U))return fail("Bad channel data");
                msg.ch=status&15U;msg.pitch=data[pos];msg.vel=len==2U?data[pos+1]:0;pos+=len;
                if(kind==0x90U && msg.vel){msg.type=MSG_ON;keep=msg.ch!=9U;}
                else if(kind==0x80U || (kind==0x90U && !msg.vel)){msg.type=MSG_OFF;keep=msg.ch!=9U;}
                else if(kind==0xb0U && msg.pitch==64U){msg.type=MSG_PEDAL;keep=1;}
            }else return fail("Unsupported system event");
            if(keep){if(nmsg==MAX_MESSAGES-1U)return fail("Too many MIDI messages");messages[nmsg++]=msg;}
        }
        pos=end;
    }
    messages[nmsg++]=(struct message){final_tick,serial,0,MSG_END,0,0,0};sort_messages(nmsg);
    memset(heads,255,sizeof(heads));memset(tails,255,sizeof(tails));memset(sustain,255,sizeof(sustain));
    memset(pedal,0,sizeof(pedal));memset(closed,0,sizeof(closed));
    uint32_t previous=0,tempo=500000U,last_ms=0;uint64_t numerator=0;
    for(uint32_t n=0;n<nmsg;++n){
        struct message *m=&messages[n];numerator+=(uint64_t)(m->tick-previous)*tempo;previous=m->tick;
        if(m->type==MSG_TEMPO){tempo=m->value;continue;}
        uint64_t divisor=(uint64_t)division*1000U;uint64_t ms=(numerator+divisor/2U)/divisor;
        if(ms>1800000U)return fail("MIDI longer than 30 minutes");
        last_ms=(uint32_t)ms;
        if(m->type==MSG_ON){
            if(nnotes==MIDI_MAX_NOTES)return fail("Too many MIDI notes");
            uint16_t i=(uint16_t)nnotes++;
            notes[i]=(struct midi_note){last_ms,0,m->pitch,m->vel,m->ch};next[i]=NONE;
            if(heads[m->ch][m->pitch]==NONE)heads[m->ch][m->pitch]=i;else next[tails[m->ch][m->pitch]]=i;
            tails[m->ch][m->pitch]=i;
        }else if(m->type==MSG_OFF && heads[m->ch][m->pitch]!=NONE){
            uint16_t i=heads[m->ch][m->pitch];heads[m->ch][m->pitch]=next[i];
            if(pedal[m->ch]){next[i]=sustain[m->ch];sustain[m->ch]=i;}else close_note(i,last_ms);
        }else if(m->type==MSG_PEDAL){
            pedal[m->ch]=m->vel>=64U;
            if(!pedal[m->ch]){uint16_t i=sustain[m->ch];while(i!=NONE){uint16_t j=next[i];close_note(i,last_ms);i=j;}sustain[m->ch]=NONE;}
        }
    }
    if(!nnotes)return fail("MIDI has no playable notes");
    uint32_t first=notes[0].start_ms,end_ms=0;
    for(uint32_t n=0;n<nnotes;++n){
        if(!closed[n])close_note((uint16_t)n,last_ms>notes[n].start_ms+1000U?last_ms:notes[n].start_ms+1000U);
        notes[n].start_ms-=first;
        if(notes[n].start_ms+notes[n].duration_ms>end_ms)end_ms=notes[n].start_ms+notes[n].duration_ms;
    }
    if(end_ms>1798500U)return fail("MIDI duration exceeds score limit");
    result->notes=notes;result->count=nnotes;result->end_ms=end_ms+1500U;error_text="OK";return 0;
}
