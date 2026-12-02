/* V8 duration upload/timing core for MBX8 hardware. ASCII upload, CRC32,
 * complete-score validation, then PS timer playback. No auto-start on upload.
 * Eight gated voices: trigger once, hold to deadline, then smooth release.
 * CRC covers LE32(count), LE32(end_ms), then each <IIHBBI> event, reserved=0.
 * UART lines start @ and end LF. Numeric fields are unsigned hexadecimal.
 */
#include "score_player.h"
#include "mb_text.h"
#include <string.h>
#include <math.h>

struct score_event {
    uint32_t time_ms, phase, duration_ms;
    uint16_t strength;
    uint8_t decay, reserved;
};
static struct score_event events[SCORE_MAX_EVENTS];
static struct score_port io;
static uint32_t count, received, end_ms, expected_crc, crc;
static uint32_t position, max_late;
static unsigned voice_next;
static uint32_t voice_deadline[8], stolen;
static uint32_t voice_event[8];
static uint8_t held_mask;
static int uploading, ready, playing, start_pending;
static uint64_t epoch;
static char line[160];
static unsigned line_len;
static int collecting, discard;
static uint64_t last_byte;
static uint32_t display_state,display_generation,display_elapsed;
static char score_title[SCORE_TITLE_MAX+1U];

static void say(const char *message) { io.emit(message); }

static uint32_t crc_byte(uint32_t value, uint8_t byte)
{
    unsigned n;
    value ^= byte;
    for (n=0; n<8U; ++n) {
        value=(value>>1) ^ ((value&1U) ? 0xEDB88320U : 0U);
    }
    return value;
}

static void crc_value(uint32_t value, unsigned bytes)
{
    unsigned n;
    for (n=0; n<bytes; ++n) { crc=crc_byte(crc, (uint8_t)(value>>(8U*n))); }
}

static void status(void)
{
    char output[160];
    uint32_t monitor=io.monitor();
    mb_format(output,sizeof(output),
        "MB4 OK Q %s count=%u pos=%u gain=%u clip=%u active=%02X late=%u version=8 title=1",
        uploading ? "UPLOADING" : playing ? "PLAYING" : display_state==SCORE_PAUSED ? "PAUSED" : ready ? "READY" : "EMPTY",
        (unsigned)(ready||uploading ? count : 0U),(unsigned)position,
        io.get_gain(),(unsigned)((monitor>>8)&1U),(unsigned)(monitor&255U),
        (unsigned)max_late);
    say(output);
}

static int parse_hex(const char *text, uint32_t *value)
{
    unsigned n=0;
    uint32_t result=0;
    while (*text) {
        unsigned digit;
        char c=*text++;
        if (c>='0' && c<='9') { digit=(unsigned)(c-'0'); }
        else if (c>='A' && c<='F') { digit=(unsigned)(c-'A')+10U; }
        else if (c>='a' && c<='f') { digit=(unsigned)(c-'a')+10U; }
        else { return -1; }
        if (++n>8U) { return -1; }
        result=(result<<4)|digit;
    }
    if (!n) { return -1; }
    *value=result;
    return 0;
}

static int execute(uint64_t now)
{
    char *tokens[8];
    unsigned nt=0, n;
    uint32_t value[6]={0};
    char *cursor=line;
    char response[96];
    /* Bounded HEX-encoded printable ASCII metadata, independent of score CRC. */
    if(line[0]=='N' && line[1]==' '){
        size_t len=strlen(line+2);char candidate[SCORE_TITLE_MAX+1U];
        if(playing || uploading || !ready){say("MB4 ERR STATE");return 0;}
        if(len==0 || len>SCORE_TITLE_MAX*2U || len%2U){say("MB4 ERR TITLE");return 0;}
        for(size_t i=0;i<len/2U;++i){
            char pair[3]={line[2+i*2],line[3+i*2],0};uint32_t byte;
            if(parse_hex(pair,&byte)!=0 || byte<32U || byte>126U){say("MB4 ERR TITLE");return 0;}
            candidate[i]=(char)byte;
        }
        candidate[len/2U]=0;memcpy(score_title,candidate,len/2U+1U);
        say("MB4 OK N");return 0;
    }
    while (*cursor) {
        while (*cursor==' ') { ++cursor; }
        if (!*cursor) { break; }
        if (nt>=8U) { say("MB4 ERR FORMAT"); return 0; }
        tokens[nt++]=cursor;
        while (*cursor && *cursor!=' ') { ++cursor; }
        if (*cursor) { *cursor++=0; }
    }
    if (!nt || strlen(tokens[0])!=1U) { say("MB4 ERR FORMAT"); return 0; }
    if (nt>7U) { say("MB4 ERR FORMAT"); return 0; }
    for (n=1; n<nt; ++n) {
        if (parse_hex(tokens[n],&value[n-1U])!=0) { say("MB4 ERR FORMAT"); return 0; }
    }
    switch (tokens[0][0]) {
    case 'Q':
        if (nt!=1U) { break; }
        status(); return 0;
    case 'B':
        if (nt!=4U) { break; }
        if (!value[0] || value[0]>SCORE_MAX_EVENTS || !value[1] || value[1]>SCORE_MAX_MS) {
            say("MB4 ERR RANGE"); return 0;
        }
        if (io.mute(1)!=0 || io.stop()!=0) { return -1; }
        playing=ready=start_pending=0; uploading=1;
        display_state=SCORE_UPLOAD;display_elapsed=0;++display_generation;
        score_title[0]=0;
        count=value[0]; end_ms=value[1]; expected_crc=value[2]; received=position=0;
        max_late=stolen=held_mask=0; crc=0xFFFFFFFFU;
        crc_value(count,4); crc_value(end_ms,4);
        say("MB4 OK B"); return 0;
    case 'E':
        if (nt!=7U) { break; }
        if (!uploading) { say("MB4 ERR STATE"); return 0; }
        if (value[0]!=received || received>=count) { say("MB4 ERR INDEX"); return 0; }
        if (value[1]>end_ms || (received && value[1]<events[received-1U].time_ms) ||
            !value[2] || value[2]>=0x80000000U || !value[3] || value[3]>65535U ||
            value[4]<8U || value[4]>15U || !value[5] || value[5]>end_ms ||
            value[1]>end_ms-value[5]) {
            say("MB4 ERR EVENT"); return 0;
        }
        events[received].time_ms=value[1]; events[received].phase=value[2];
        events[received].strength=(uint16_t)value[3];
        events[received].decay=(uint8_t)value[4]; events[received].reserved=0;
        events[received].duration_ms=value[5];
        crc_value(value[1],4); crc_value(value[2],4); crc_value(value[3],2);
        crc_value(value[4],1); crc_value(0,1);
        crc_value(value[5],4);
        mb_format(response,sizeof(response),"MB4 OK E %08X",(unsigned)received);
        ++received; say(response); return 0;
    case 'C':
        if (nt!=1U) { break; }
        if (!uploading || received!=count) { say("MB4 ERR INCOMPLETE"); return 0; }
        if ((crc^0xFFFFFFFFU)!=expected_crc) {
            uploading=ready=0;display_state=SCORE_ERROR; say("MB4 ERR CRC"); return 0;
        }
        uploading=0; ready=1; position=0;
        display_state=SCORE_READY;++display_generation;
        say("MB4 OK C"); return 0;
    case 'P':
        if (nt!=1U) { break; }
        if (!ready || uploading) { say("MB4 ERR NOT_READY"); return 0; }
        if (io.stop()!=0 || io.mute(0)!=0) { return -1; }
        position=0; voice_next=0; max_late=stolen=held_mask=0; epoch=now; playing=1;
        /* The feed timestamp precedes potentially blocking unmute/ACK work.
         * Start on the first service call AFTER that work, not before it. */
        start_pending=1;
        display_state=SCORE_PLAYING;display_elapsed=0;
        say("MB4 OK P"); return 0;
    case 'H':
        if(nt!=1U)break;
        if(playing)return score_pause_local(now);
        if(display_state==SCORE_PAUSED)return score_resume_local(now);
        say("MB4 ERR STATE");return 0;
    case 'S':
        if (nt!=1U) { break; }
        if (io.mute(1)!=0 || io.stop()!=0) { return -1; }
        playing=uploading=start_pending=0; held_mask=0;
        display_state=SCORE_STOPPED;display_elapsed=0;
        say("MB4 OK S"); return 0;
    case 'G':
        if (nt!=2U) { break; }
        if (value[0]>3U) { say("MB4 ERR RANGE"); return 0; }
        if (uploading) { say("MB4 ERR STATE"); return 0; }
        if (io.stop()!=0 || io.gain((unsigned)value[0])!=0) { return -1; }
        playing=start_pending=0; held_mask=0;display_state=SCORE_STOPPED;display_elapsed=0;
        say("MB4 OK G"); return 0;
    default: say("MB4 ERR COMMAND"); return 0;
    }
    say("MB4 ERR FORMAT"); return 0;
}

void score_init(const struct score_port *port)
{
    io=*port; count=received=end_ms=position=max_late=0;
    uploading=ready=playing=start_pending=collecting=discard=0; line_len=0; epoch=last_byte=0;
    held_mask=0; stolen=0; memset(voice_deadline,0,sizeof(voice_deadline));
    display_state=SCORE_IDLE;display_generation=0;display_elapsed=0;
    score_title[0]=0;
}

void score_cancel(void)
{
    uploading=playing=start_pending=0;
    display_state=SCORE_STOPPED;display_elapsed=0;
    if (held_mask) { (void)io.release(held_mask); held_mask=0; }
}

int score_protocol_busy(void){return collecting || uploading || discard;}

static int release_due(uint64_t elapsed)
{
    unsigned voice;
    uint8_t mask=0;
    for (voice=0;voice<8U;++voice) {
        if ((held_mask&(1U<<voice)) && elapsed>=voice_deadline[voice]) {
            mask|=(uint8_t)(1U<<voice);
        }
    }
    if (mask && io.release(mask)!=0) { return -1; }
    held_mask&=(uint8_t)~mask;
    return 0;
}

static unsigned choose_voice(void)
{
    unsigned offset,voice;
    for (offset=0;offset<8U;++offset) {
        voice=(voice_next+offset)%8U;
        if (!(held_mask&(1U<<voice))) {
            voice_next=(voice+1U)%8U;
            return voice;
        }
    }
    /* More than eight overlapping notes: replace the nearest note ending. */
    voice=0;
    for (offset=1;offset<8U;++offset) {
        if (voice_deadline[offset]<voice_deadline[voice]) { voice=offset; }
    }
    ++stolen;
    voice_next=(voice+1U)%8U;
    return voice;
}

int score_feed(uint8_t byte, uint64_t now_ms)
{
    if (discard) {
        if (byte=='\n') { discard=0; }
        return 1;
    }
    if (!collecting) {
        if (byte!='@') { return 0; }
        collecting=1; line_len=0; last_byte=now_ms; return 1;
    }
    last_byte=now_ms;
    if (byte=='\r') { return 1; }
    if (byte=='\n') {
        int result;
        collecting=0; line[line_len]=0;
        result=execute(now_ms);
        return result<0 ? -1 : 1;
    }
    if (byte<32U || byte>126U || line_len>=sizeof(line)-1U) {
        collecting=0; discard=1; say("MB4 ERR LINE"); return 1;
    }
    line[line_len++]=(char)byte;
    return 1;
}

int score_service(uint64_t now_ms)
{
    uint64_t elapsed;
    unsigned budget=32U;
    char response[160];
    if (collecting && now_ms>=last_byte && now_ms-last_byte>2000U) {
        collecting=0; discard=1; say("MB4 ERR TIMEOUT");
    }
    if (!playing) { return 0; }
    if (start_pending) { epoch=now_ms-(start_pending==2?display_elapsed:0U); start_pending=0; }
    /* A reset or invalid backwards clock must not underflow to a huge elapsed
     * value and burst every remaining note. This is a fault, not catch-up. */
    if (now_ms<epoch) { playing=0;display_state=SCORE_ERROR; say("MB4 ERR CLOCK"); return -1; }
    elapsed=now_ms-epoch;
    display_elapsed=(uint32_t)(elapsed>end_ms ? end_ms:elapsed);
    if (release_due(elapsed)!=0) { playing=0; return -1; }
    while (position<count && budget-- && elapsed>=events[position].time_ms) {
        const struct score_event *event=&events[position];
        uint64_t late=elapsed-event->time_ms;
        unsigned voice=choose_voice();
        if (late>max_late) { max_late=(uint32_t)late; }
        if (io.trigger(voice,event->phase,event->strength,event->decay)!=0) {
            playing=0; return -1;
        }
        held_mask|=(uint8_t)(1U<<voice);
        voice_event[voice]=position;
        voice_deadline[voice]=event->time_ms+event->duration_ms;
        ++position;
    }
    if (release_due(elapsed)!=0) { playing=0; return -1; }
    if (position==count && elapsed>=end_ms) {
        playing=0;
        display_state=SCORE_FINISHED;
        mb_format(response,sizeof(response),
            "MB4 DONE notes=%u late_ms=%u clip=%u gain=%u played_ms=%u score_ms=%u stolen=%u",
            (unsigned)count,(unsigned)max_late,(unsigned)((io.monitor()>>8)&1U),io.get_gain(),
            (unsigned)elapsed,(unsigned)end_ms,(unsigned)stolen);
        say(response);
    }
    return 0;
}

void score_display_view(struct score_display_view *view,uint64_t now_ms)
{
    uint64_t elapsed=display_elapsed;
    if(playing && !start_pending && now_ms>=epoch)elapsed=now_ms-epoch;
    view->state=playing ? SCORE_PLAYING:display_state;
    view->count=(ready || uploading) ? count:0;
    view->end_ms=(ready || uploading) ? end_ms:0;
    view->elapsed_ms=(uint32_t)(elapsed>end_ms ? end_ms:elapsed);
    view->generation=display_generation;
}

int score_display_event(uint32_t index,struct score_display_event *event)
{
    if(!ready || uploading || index>=count)return -1;
    event->time_ms=events[index].time_ms;event->phase=events[index].phase;
    event->duration_ms=events[index].duration_ms;return 0;
}

const char *score_display_title(void){return score_title;}

uint32_t score_phase_for_midi(unsigned pitch)
{
    if(pitch>127U)pitch=127U;
    return (uint32_t)(440.0*pow(2.0,((double)pitch-69.0)/12.0)*4294967296.0/48000.0+0.5);
}
int score_load_begin(uint32_t n,uint32_t total_ms,const char *title)
{
    if(!n || n>SCORE_MAX_EVENTS || !total_ms || total_ms>SCORE_MAX_MS)return -1;
    if(io.mute(1)!=0 || io.stop()!=0)return -1;
    playing=ready=start_pending=collecting=discard=0;line_len=0;uploading=1;count=n;end_ms=total_ms;
    received=position=held_mask=max_late=stolen=0;
    display_state=SCORE_UPLOAD;display_elapsed=0;++display_generation;
    size_t k=0;if(title)while(k<SCORE_TITLE_MAX && title[k]){
        unsigned char c=(unsigned char)title[k];score_title[k]=(c>=32U && c<=126U)?(char)c:' ';++k;
    }score_title[k]=0;return 0;
}
int score_load_note(uint32_t index,const struct score_note_input *note)
{
    if(!uploading || index!=received || index>=count || !note || !note->phase ||
       note->phase>=0x80000000U || !note->duration_ms || note->time_ms>end_ms ||
       note->duration_ms>end_ms-note->time_ms || !note->strength || note->decay<8U ||
       note->decay>15U || (index && note->time_ms<events[index-1U].time_ms))return -1;
    events[index].time_ms=note->time_ms;events[index].duration_ms=note->duration_ms;
    events[index].phase=note->phase;events[index].strength=note->strength;
    events[index].decay=note->decay;events[index].reserved=0;++received;return 0;
}
int score_load_finish(void)
{
    if(!uploading || received!=count)return -1;
    uploading=0;ready=1;position=0;display_state=SCORE_READY;++display_generation;return 0;
}
void score_load_abort(void){uploading=ready=playing=start_pending=collecting=discard=0;line_len=0;count=0;display_state=SCORE_ERROR;++display_generation;}
int score_play_local(uint64_t now){strcpy(line,"P");return execute(now);}
int score_stop_local(void){strcpy(line,"S");return execute(0);}
int score_pause_local(uint64_t now){
    if(!playing)return -1;
    if(score_service(now)!=0)return -1;
    if(!playing)return 0;
    if(io.stop()!=0)return -1;
    playing=start_pending=0;display_state=SCORE_PAUSED;say("MB4 OK H PAUSED");return 0;
}
int score_resume_local(uint64_t now){
    if(display_state!=SCORE_PAUSED || !ready)return -1;
    if(io.mute(0)!=0)return -1;
    for(unsigned v=0;v<8U;++v)if(held_mask&(1U<<v)){
        const struct score_event *e=&events[voice_event[v]];
        if(io.trigger(v,e->phase,e->strength,e->decay)!=0)return -1;
    }
    epoch=now-display_elapsed;playing=1;start_pending=2;display_state=SCORE_PLAYING;
    say("MB4 OK H RESUMED");return 0;
}
