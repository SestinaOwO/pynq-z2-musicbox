/* MBX8 only. Single PS writer; every command waits for audio-domain ACK.
 * Monitoring active bits is deliberately NOT used as a voice-allocation lock. */
#include "musicbox_control.h"
#include "xparameters.h"
#include "xil_io.h"
#include "xil_printf.h"
#include "sleep.h"

#if defined(XPAR_MUSICBOX_AUDIO_SUSTAIN_AXI_0_BASEADDR)
#define MUSICBOX_BASE XPAR_MUSICBOX_AUDIO_SUSTAIN_AXI_0_BASEADDR
#elif defined(XPAR_MUSICBOX_AUDIO_SUSTAIN_AXI_0_S_AXI_BASEADDR)
#define MUSICBOX_BASE XPAR_MUSICBOX_AUDIO_SUSTAIN_AXI_0_S_AXI_BASEADDR
#else
/* Fixed ABI address; ID must match MBX8 before any sound command is allowed. */
#define MUSICBOX_BASE 0x43C00000U
#endif

#define REG_ID      0x00U
#define REG_STATUS  0x04U
#define REG_PHASE   0x08U
#define REG_VOICE   0x0CU
#define REG_COMMAND 0x10U
#define REG_MASK    0x14U
#define REG_MONITOR 0x18U
#define REG_GAIN    0x1CU
#define WAIT_POLLS  1000U

static int hardware_ready;
static unsigned int current_gain;
static const u32 phases[8] = {
    46819719U, 52553357U, 58989149U, 62496826U,
    70150316U, 78741067U, 88383859U, 93639437U
};

static int wait_idle(void)
{
    unsigned int n;
    for (n=0; n<WAIT_POLLS; ++n) {
        if (!(Xil_In32(MUSICBOX_BASE + REG_STATUS) & MUSICBOX_STATUS_BUSY)) {
            return 0;
        }
        usleep(10);
    }
    xil_printf("AUDIO AXI TIMEOUT: mailbox busy; check audio clock/reset.\r\n");
    return -1;
}

static int write_verified(u32 offset, u32 value)
{
    Xil_Out32(MUSICBOX_BASE + offset, value);
    SYNCHRONIZE_IO;
    if (Xil_In32(MUSICBOX_BASE + offset) != value) {
        xil_printf("AUDIO parameter readback error at offset 0x%02x.\r\n", (unsigned)offset);
        return -1;
    }
    return 0;
}

static int command(u32 value)
{
    if (!hardware_ready || wait_idle() != 0) { return -1; }
    Xil_Out32(MUSICBOX_BASE + REG_COMMAND, value);
    SYNCHRONIZE_IO;
    return wait_idle();
}

u32 musicbox_status(void) { return Xil_In32(MUSICBOX_BASE + REG_STATUS); }
u32 musicbox_voice_status(void) { return Xil_In32(MUSICBOX_BASE + REG_MONITOR); }
unsigned int musicbox_get_gain(void) { return current_gain; }

int musicbox_stop(void)
{
    /* Hardware command 3 stops every voice and clears historical clipping. */
    return command(3U);
}

int musicbox_stop_mask(u8 mask)
{
    if (!hardware_ready || mask==0 || wait_idle()!=0) { return -1; }
    if (write_verified(REG_MASK, mask)!=0) { return -1; }
    return command(2U);
}

int musicbox_set_gain(unsigned int shift)
{
    if (!hardware_ready || shift>3U || wait_idle()!=0) { return -1; }
    if (write_verified(REG_GAIN, shift)!=0 || command(4U)!=0) { return -1; }
    current_gain=shift;
    return 0;
}

int musicbox_init(void)
{
    u32 id;
    hardware_ready=0;
    current_gain=0;
    /* A readback test cannot prevent a bus fault on missing/unclocked AXI. */
    id=Xil_In32(MUSICBOX_BASE + REG_ID);
    if (id!=MUSICBOX_ID_VALUE) {
        xil_printf("AUDIO ID ERROR: got 0x%08x, need MBX8 0x%08x.\r\n",
                   (unsigned)id, (unsigned)MUSICBOX_ID_VALUE);
        return -1;
    }
    hardware_ready=1;
    if (musicbox_stop()!=0 || musicbox_set_gain(0)!=0) {
        hardware_ready=0;
        return -1;
    }
    xil_printf("AUDIO AXI V8 OK: MBX8 at 0x%08x; 8 duration-aware voices; gain x1; stopped.\r\n",
               (unsigned)MUSICBOX_BASE);
    return 0;
}

static int trigger_phase(u8 mask, u32 phase, u16 strength, unsigned int decay, u32 cmd)
{
    u32 voice=(decay<<16) | (u32)strength;
    if (!hardware_ready || mask==0 || phase==0 || decay<8U || decay>15U) { return -1; }
    if (wait_idle()!=0 || write_verified(REG_PHASE,phase)!=0 ||
        write_verified(REG_VOICE,voice)!=0 || write_verified(REG_MASK,mask)!=0 ||
        write_verified(REG_GAIN,current_gain)!=0) { return -1; }
    return command(cmd);
}

int musicbox_trigger_phase(u8 mask, u32 phase, u16 strength, unsigned int decay)
{
    return trigger_phase(mask,phase,strength,decay,1U);
}

int musicbox_hold_phase(u8 mask, u32 phase, u16 strength, unsigned int decay)
{
    return trigger_phase(mask,phase,strength,decay,5U);
}

int musicbox_release_mask(u8 mask)
{
    if (!hardware_ready || mask==0 || wait_idle()!=0) { return -1; }
    if (write_verified(REG_MASK,mask)!=0) { return -1; }
    return command(6U);
}

int musicbox_trigger(unsigned int voice, unsigned int note, u16 strength, unsigned int decay)
{
    if (voice>=8U || note>=8U) { return -1; }
    return musicbox_trigger_phase((u8)(1U<<voice), phases[note], strength, decay);
}

void musicbox_print_status(void)
{
    u32 status=musicbox_status();
    u32 monitor=musicbox_voice_status();
    xil_printf("AUDIO busy=%u; active_mask=0x%02x; clipped_since_stop=%u; digital_gain=x%u.\r\n",
               (unsigned)(status&1U), (unsigned)(monitor&255U),
               (unsigned)((monitor>>8)&1U), 1U<<current_gain);
    xil_printf("Active bits are asynchronous monitoring only. x clears clipping history.\r\n");
}
