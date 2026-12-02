/* Lab 5 V8: MBX8 struck-tine synthesis with gated note durations.
 * Analog volume/default mute/gain are unchanged. */
#include "codec_adau1761.h"
#include "musicbox_control.h"
#include "score_player.h"
#include "xparameters.h"
#include "xuartps.h"
#include "xuartps_hw.h"
#include "xil_printf.h"
#include "xiltimer.h"
#include "musicbox_timebase.h"
#include "sleep.h"
#include "hdmi_display.h"
#include "sd_player.h"
#include "xil_io.h"

struct melody_note { u8 note; u8 ticks; };
static const struct melody_note melody[] = {
    {0,1},{0,1},{4,1},{4,1},{5,1},{5,1},{4,2},
    {3,1},{3,1},{2,1},{2,1},{1,1},{1,1},{0,2}
};
static const char *const note_names[8] = {"C5","D5","E5","F5","G5","A5","B5","C6"};
static unsigned int melody_position;
static int melody_playing;
static int audio_ready;
static XTime melody_deadline;
static u16 note_strength=24576U;
static unsigned int note_decay=13U;
static const unsigned demo_pitches[8]={72,74,76,77,79,81,83,84};
static int display_stop(void)
{
    melody_playing=0;
    hdmi_display_demo_stop();
    return audio_ready?musicbox_stop():0;
}

static uint64_t now_ms(void)
{
    XTime ticks;
    XTime_GetTime(&ticks);
    return musicbox_ticks_to_ms((uint64_t)ticks);
}

static int score_trigger(unsigned voice,uint32_t phase,uint16_t strength,unsigned decay)
{
    return musicbox_hold_phase((u8)(1U<<voice),phase,strength,decay);
}

static int score_release(uint8_t mask) { return musicbox_release_mask((u8)mask); }
static int system_mute(int muted)
{
    if(!audio_ready)return muted?0:-1;
    return codec_set_muted(muted || ((Xil_In32(0x43C1000CU)>>4)&1U));
}
static void score_output(const char *line) { xil_printf("%s\r\n",line); }

static const struct score_port score_io = {
    display_stop, system_mute, score_trigger, score_release, musicbox_set_gain,
    musicbox_get_gain, musicbox_voice_status, score_output
};
static void audio_startup(int boot)
{
    const char *fault="Codec I2C offline / retry";
    if(boot)hdmi_display_boot("01 / 03    Audio codec  (I2C)");
    if(codec_init_muted()==0){
        if(boot)hdmi_display_boot("02 / 03    Audio controller  (AXI)");
        audio_ready=musicbox_init()==0;
        if(!audio_ready){fault="Audio AXI offline / retry";codec_emergency_mute();}
    }
    hdmi_display_audio_fault(audio_ready?0:fault);
    if(!audio_ready)xil_printf("%s\r\n",fault);
}

static void print_help(void)
{
    xil_printf("\r\nASCII commands; HEX and timed sending OFF:\r\n");
    xil_printf("  p : unmute only; no automatic notes\r\n");
    xil_printf("  1..8 : C5 D5 E5 F5 G5 A5 B5 C6 on voices 0..7\r\n");
    xil_printf("  c : C5-E5-G5 chord (stops old notes, then unmutes)\r\n");
    xil_printf("  t : all 8 scale notes (test cluster, NOT a musical chord)\r\n");
    xil_printf("  d : Twinkle phrase, round-robin voices retain decay tails\r\n");
    xil_printf("  x : stop all notes/melody; clear clipping history\r\n");
    xil_printf("  m : mute first, then stop all notes/melody\r\n");
    xil_printf("  g / v : digital gain UP/DOWN x1 x2 x4 x8; stop notes first\r\n");
    xil_printf("  + / - : headphone gain +/-3 dB, cap -12 dB\r\n");
    xil_printf("  [ / ] : next-note strength -/+8192 (0..65535)\r\n");
    xil_printf("  , / . : next-note decay -/+1 (8..15)\r\n");
    xil_printf("  r : codec + active-mask/clipping status; h : help\r\n");
    xil_printf("Start headphones OFF ears: p, then 1. Gain starts x1.\r\n");
    xil_printf("Multiple keys trigger independent notes; same key retriggers its voice.\r\n");
    xil_printf("V8 duration protocol: @Q status, @B/@E/@C upload, @P play, @S mute/stop, @G gain.\r\n");
    xil_printf("Upload never starts playback. Requires musicbox_audio_v8 / MBX8.\r\n");
}

static int melody_service(void)
{
    XTime now;
    const struct melody_note *note;
    unsigned int voice;
    if (!melody_playing) { return 0; }
    XTime_GetTime(&now);
    if (now<melody_deadline) { return 0; }
    if (melody_position>=sizeof(melody)/sizeof(melody[0])) {
        melody_playing=0;
        xil_printf("MELODY DONE; remaining tails decay naturally.\r\n");
        return 0;
    }
    voice=melody_position%8U;
    note=&melody[melody_position];
    if (musicbox_trigger(voice,note->note,note_strength,note_decay)!=0) { return -1; }
    hdmi_display_demo_note(demo_pitches[note->note],400U*note->ticks,now_ms());
    melody_deadline=now+((XTime)MUSICBOX_TIMER_HZ*400U*note->ticks)/1000U;
    ++melody_position;
    xil_printf("NOTE %s on voice %u.\r\n",note_names[note->note],voice);
    return 0;
}

static int play_group(int all_eight)
{
    unsigned int n;
    melody_playing=0;
    if (display_stop()!=0 || system_mute(0)!=0) { return -1; }
    // Separate AXI requests: note start times differ by sample boundaries.
    for (n=0;n<8U;++n) {
        if (all_eight || n==0U || n==2U || n==4U) {
            if (musicbox_trigger(n,n,note_strength,note_decay)!=0) { return -1; }
            hdmi_display_demo_note(demo_pitches[n],1000U,now_ms());
        }
    }
    xil_printf(all_eight ? "8-VOICE TEST: C D E F G A B C. Send r to check clip.\r\n" :
                          "CHORD: C5 E5 G5. Send r to check clip.\r\n");
    return 0;
}

static int change_digital_gain(int up)
{
    unsigned int gain=musicbox_get_gain();
    melody_playing=0;
    // Only change global gain after stopping notes; avoid amplifying an old tail.
    if (display_stop()!=0) { return -1; }
    if (up && gain<3U) { ++gain; }
    if (!up && gain>0U) { --gain; }
    if (musicbox_set_gain(gain)!=0) { return -1; }
    xil_printf("DIGITAL GAIN x%u; notes stopped. High gains can clip polyphony.\r\n",1U<<gain);
    return 0;
}

static int process_key(u8 key)
{
    int result;
    unsigned int index,level;
    if (key!='r' && key!='R' && key!='h' && key!='H' && key!='?' &&
        key!='p' && key!='P' && key!='+' && key!='-' &&
        key!='\r' && key!='\n' && key!=' ') { score_cancel(); }
    if (key>='1' && key<='8') {
        melody_playing=0;
        index=(unsigned int)(key-'1');
        result=musicbox_trigger(index,index,note_strength,note_decay);
        if(result==0)hdmi_display_demo_note(demo_pitches[index],1000U,now_ms());
        if (result==0) {
            xil_printf("NOTE %s on voice %u; strength=%u; decay=%u.\r\n",
                       note_names[index],index,(unsigned)note_strength,note_decay);
        }
        return result;
    }
    switch(key) {
    case 'p': case 'P': return system_mute(0);
    case 'm': case 'M':
        melody_playing=0;
        if (codec_set_muted(1)!=0) { return -1; }
        return display_stop();
    case 'x': case 'X':
        melody_playing=0;
        result=display_stop();
        if (result==0) { xil_printf("ALL STOPPED; clipping history cleared.\r\n"); }
        return result;
    case 'c': case 'C': return play_group(0);
    case 't': case 'T': return play_group(1);
    case 'd': case 'D':
        melody_playing=0;
        if (display_stop()!=0 || system_mute(0)!=0) { return -1; }
        melody_position=0;
        XTime_GetTime(&melody_deadline);
        melody_playing=1;
        xil_printf("MELODY START: 14 notes, 8-voice round-robin. m/x cancels.\r\n");
        return 0;
    case 'g': case 'G': return change_digital_gain(1);
    case 'v': case 'V': return change_digital_gain(0);
    case '+': return codec_change_volume(3);
    case '-': return codec_change_volume(-3);
    case '[':
        note_strength=note_strength>8192U ? (u16)(note_strength-8192U) : 0U;
        xil_printf("NEXT NOTE strength=%u.\r\n",(unsigned)note_strength); return 0;
    case ']':
        level=(unsigned int)note_strength+8192U;
        note_strength=(u16)(level>65535U ? 65535U : level);
        xil_printf("NEXT NOTE strength=%u.\r\n",(unsigned)note_strength); return 0;
    case ',': case '.':
        if(key==',' && note_decay>8U) { --note_decay; }
        if(key=='.' && note_decay<15U) { ++note_decay; }
        xil_printf("NEXT NOTE decay=%u.\r\n",note_decay); return 0;
    case 'r': case 'R':
        if(codec_dump()!=0) { return -1; }
        musicbox_print_status(); return 0;
    case 'h': case 'H': case '?': print_help(); return 0;
    case '\r': case '\n': case ' ': return 0;
    default: xil_printf("Unknown command. Send h.\r\n"); return 0;
    }
}

int main(void)
{
    XUartPs uart;
    XUartPs_Config *config;
    int result;
    uint64_t retry_audio_at=0;
    config=XUartPs_LookupConfig(XPAR_XUARTPS_0_BASEADDR);
    if(config==NULL || XUartPs_CfgInitialize(&uart,config,config->BaseAddress)!=XST_SUCCESS ||
       XUartPs_SetBaudRate(&uart,115200)!=XST_SUCCESS) { return 1; }
    xil_printf("\r\n=== MUSICBOX V13.1 SD RHYTHM + PLAYER ===\r\n");
    xil_printf("Requires musicbox_rhythm_v13 hardware (MBX8 + MBVM); UART 115200, 8N1.\r\n");
    xil_printf("Initializing codec MUTED; then checking MBX8 controller...\r\n");
    while(hdmi_display_init()!=0)usleep(500000);
    usleep(100000);
    audio_startup(1);
    score_init(&score_io);
    hdmi_display_boot("03 / 03    Reading SD card and MIDI library");
    sd_player_boot_controls(Xil_In32(0x43C1000CU));
    sd_player_init();
    retry_audio_at=now_ms()+3000U;
    xil_printf("SD keys: o mount; n next; b previous; SPACE play/pause/resume. @H toggles pause.\r\n");
    xil_printf("SW0=0 PLAYER: BTN1 mode1/2; BTN0 refresh/policy; BTN2 pause/gain; BTN3 next/volume.\r\n");
    xil_printf("SW0=1 GAME: BTN0 start/pause; BTN2 LEFT/restart; BTN1 RIGHT/menu; BTN3 next. SW1 mute.\r\n");
    xil_printf("TIMER FIX: monotonic milliseconds; timer_hz=%u.\r\n",(unsigned)MUSICBOX_TIMER_HZ);
    xil_printf("READY V8: duration upload enabled; 8 voices, output MUTED, gain x1.\r\n");
    print_help();
    for(;;) {
        unsigned budget=64U;
        result=0;
        while(budget-- && XUartPs_IsReceiveData(XPAR_XUARTPS_0_BASEADDR)) {
            u8 key=XUartPs_RecvByte(XPAR_XUARTPS_0_BASEADDR);
            int consumed;
            if(sd_player_game_key(key))continue;
            if (key=='@') { melody_playing=0; }
            consumed=score_feed(key,now_ms());
            if(consumed){
                result=consumed<0 ? -1:0;
            }else{
                if(key=='o'||key=='O'||key=='n'||key=='N'||key=='b'||key=='B'||key==' ')melody_playing=0;
                result=sd_player_key(key,now_ms())?0:process_key(key);
            }
            if(result!=0) { break; }
        }
        if(result==0) { result=score_service(now_ms()); }
        if(result==0) { result=melody_service(); }
        if(result==0) { sd_player_service(now_ms(),Xil_In32(0x43C1000CU)); }
        if(result!=0 && audio_ready) {
            melody_playing=0;codec_emergency_mute();
            audio_ready=0;score_cancel();hdmi_display_audio_fault("Audio offline / retry");
            xil_printf("CONTROL ERROR; retrying audio.\r\n");
            sd_player_boot_controls(Xil_In32(0x43C1000CU));sd_player_init();retry_audio_at=now_ms()+3000U;
        }
        hdmi_display_service(now_ms());sd_player_save_service(now_ms());
        if(!audio_ready && now_ms()>=retry_audio_at){audio_startup(0);retry_audio_at=now_ms()+3000U;}
        usleep(100);
    }
}
