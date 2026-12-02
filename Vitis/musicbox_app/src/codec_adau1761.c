/*
 * Lab 5 audio v1: original bare-metal playback-only implementation.
 * Register definitions: Analog Devices ADAU1761 data sheet Rev. F.
 * PYNQ v3.0.1 audio_adau1761.cpp cross-checked for L/R headphone routing.
 * Unlike the PYNQ base overlay: our MCLK is 12.288 MHz, not 10 MHz;
 * we use direct MCLK/256 (no PLL), PL-master I2S and no SigmaDSP program.
 */
#include "codec_adau1761.h"
#include "xparameters.h"
#include "xil_printf.h"
#include "xiic_l.h"
#include "sleep.h"

#define IIC_BASE       XPAR_AXI_IIC_0_BASEADDR
#define CODEC_ADDRESS  0x38U
#define POLL_US        10U
#define TIMEOUT_POLLS  10000U
#define HP_DEFAULT     27   /* -30 dB: register field minus 57. */
#define HP_MAX         45   /* Bring-up limit: -12 dB, not full gain. */

static int hp_volume = HP_DEFAULT;
static int is_muted = 1;
static int is_ready;

struct reg_value {
    u16 reg;
    u8 value;
};

static u32 iic_read(u32 offset)
{
    return XIic_ReadReg(IIC_BASE, offset);
}

static void iic_write(u32 offset, u32 value)
{
    XIic_WriteReg(IIC_BASE, offset, value);
}

static int iic_idle(void)
{
    unsigned int n;
    for (n = 0; n < TIMEOUT_POLLS; ++n) {
        if (!(iic_read(XIIC_SR_REG_OFFSET) & XIIC_SR_BUS_BUSY_MASK)) {
            return 0;
        }
        usleep(POLL_US);
    }
    xil_printf("I2C timeout: bus remains busy.\r\n");
    return -1;
}

static int iic_reset(void)
{
    iic_write(XIIC_RESETR_OFFSET, XIIC_RESET_MASK);
    usleep(10);
    iic_write(XIIC_DGIER_OFFSET, 0);
    iic_write(XIIC_IIER_OFFSET, 0);
    iic_write(XIIC_RFD_REG_OFFSET, 15);
    iic_write(XIIC_CR_REG_OFFSET, XIIC_CR_TX_FIFO_RESET_MASK);
    iic_write(XIIC_CR_REG_OFFSET, XIIC_CR_ENABLE_DEVICE_MASK);
    if (iic_idle() != 0) {
        return -1;
    }
    if ((iic_read(XIIC_SR_REG_OFFSET) &
         (XIIC_SR_RX_FIFO_EMPTY_MASK | XIIC_SR_TX_FIFO_EMPTY_MASK)) !=
        (XIIC_SR_RX_FIFO_EMPTY_MASK | XIIC_SR_TX_FIFO_EMPTY_MASK)) {
        xil_printf("I2C reset failed: FIFO not empty.\r\n");
        return -1;
    }
    return 0;
}

/*
 * A whole short transaction fits in the 16-word dynamic TX FIFO.
 * Read: START+W, reg-hi, reg-lo, repeated START+R, STOP+count(1).
 * Write: START+W, reg-hi, reg-lo, STOP+value.
 * This avoids the unbounded polling loops in the minimal BSP helpers.
 * MMIO itself still requires a programmed, clocked AXI peripheral.
 */
static int reg_transfer(u16 reg, u8 *value, int reading)
{
    unsigned int n;
    int received = 0;
    u32 irq;
    u32 status;

    if (iic_idle() != 0) {
        return -1;
    }
    /* IISR is toggle-on-write: write only bits that are currently set. */
    iic_write(XIIC_IISR_OFFSET, iic_read(XIIC_IISR_OFFSET));
    iic_write(XIIC_DTR_REG_OFFSET,
              XIIC_TX_DYN_START_MASK | (CODEC_ADDRESS << 1));
    iic_write(XIIC_DTR_REG_OFFSET, reg >> 8);
    iic_write(XIIC_DTR_REG_OFFSET, reg & 0xFFU);
    if (reading) {
        iic_write(XIIC_DTR_REG_OFFSET,
                  XIIC_TX_DYN_START_MASK | (CODEC_ADDRESS << 1) | 1U);
        iic_write(XIIC_DTR_REG_OFFSET, XIIC_TX_DYN_STOP_MASK | 1U);
    } else {
        iic_write(XIIC_DTR_REG_OFFSET, XIIC_TX_DYN_STOP_MASK | *value);
    }

    for (n = 0; n < TIMEOUT_POLLS; ++n) {
        irq = iic_read(XIIC_IISR_OFFSET);
        status = iic_read(XIIC_SR_REG_OFFSET);
        if (irq & XIIC_INTR_ARB_LOST_MASK) {
            xil_printf("I2C arbitration lost at 0x%04x.\r\n", (unsigned)reg);
            break;
        }
        if (reading && !received && !(status & XIIC_SR_RX_FIFO_EMPTY_MASK)) {
            *value = (u8)iic_read(XIIC_DRR_REG_OFFSET);
            received = 1;
        }
        /* The master's final read NACK sets TX_ERROR too: normal for read. */
        /* A rejected address can leave the rest of a combined read queued.
         * A normal master NACK follows the final received byte instead. */
        int rejected_read = reading && !received &&
            !(status & (XIIC_SR_BUS_BUSY_MASK | XIIC_SR_TX_FIFO_EMPTY_MASK)) &&
            (irq & XIIC_INTR_BNB_MASK);
        if ((!reading || rejected_read) && (irq & XIIC_INTR_TX_ERROR_MASK)) {
            xil_printf("I2C NACK at 0x%04x (codec address 0x38).\r\n",
                       (unsigned)reg);
            break;
        }
        if ((irq & XIIC_INTR_BNB_MASK) &&
            !(status & XIIC_SR_BUS_BUSY_MASK) &&
            (status & XIIC_SR_TX_FIFO_EMPTY_MASK)) {
            if (!reading || received) {
                return 0;
            }
            xil_printf("I2C read has no data at 0x%04x.\r\n", (unsigned)reg);
            break;
        }
        usleep(POLL_US);
    }
    if (n == TIMEOUT_POLLS) {
        xil_printf("I2C transaction timeout at 0x%04x.\r\n", (unsigned)reg);
    }
    (void)iic_reset();
    return -1;
}

static int reg_write(u16 reg, u8 value)
{
    return reg_transfer(reg, &value, 0);
}

static int reg_read(u16 reg, u8 *value)
{
    return reg_transfer(reg, value, 1);
}

static int write_checked(u16 reg, u8 value)
{
    u8 actual;
    if (reg_write(reg, value) != 0 || reg_read(reg, &actual) != 0) {
        return -1;
    }
    if (actual != value) {
        xil_printf("Readback mismatch 0x%04x: wrote 0x%02x, read 0x%02x.\r\n",
                   (unsigned)reg, (unsigned)value, (unsigned)actual);
        return -1;
    }
    return 0;
}

void codec_emergency_mute(void)
{
    /* Best effort only: a broken I2C link cannot guarantee analog mute. */
    (void)reg_write(0x4023, 0x01);
    (void)reg_write(0x4024, 0x01);
    (void)reg_write(0x401C, 0x00);
    (void)reg_write(0x401E, 0x00);
    is_ready = 0;
    is_muted = 1;
}

int codec_init_muted(void)
{
    static const struct reg_value setup[] = {
        {0x4023, 0x01}, /* Headphone L muted, lowest gain, HP mode on. */
        {0x4024, 0x01}, /* Headphone R muted. */
        {0x401C, 0x00}, {0x401E, 0x00}, /* Mute playback mixers first. */
        {0x40F5, 0x00}, {0x40F6, 0x00}, /* No SigmaDSP processing. */
        {0x40F9, 0x47}, /* Slew, interpolator, serial input and serial port. */
        {0x40FA, 0x01}, /* Sample clock on; codec is NOT BCLK/LRCLK master. */
        {0x4009, 0x00}, {0x400B, 0x00}, /* Record mixers off. */
        {0x400E, 0x00}, /* Microphone bias off. */
        {0x4019, 0x00}, /* ADCs off: playback-only. */
        {0x4015, 0x00}, /* Codec slave, falling-edge data, LR low = left. */
        {0x4016, 0x00}, /* 64 BCLK/frame, MSB first, one-bit I2S delay. */
        {0x4017, 0x00}, /* Converter sample rate = 48 kHz. */
        {0x40F8, 0x00}, /* Serial sample rate = 48 kHz. */
        {0x40F2, 0x01}, /* Serial L0/R0 directly to DAC, bypass DSP. */
        {0x40F3, 0x00}, {0x40F4, 0x00}, /* No output route; pins are I2S. */
        {0x401D, 0x00}, {0x401F, 0x00}, /* No analog input bypass. */
        {0x4020, 0x00}, {0x4021, 0x00}, /* Line-out mixers off. */
        {0x4022, 0x00}, {0x4027, 0x00}, /* Mono/virtual-ground output unused. */
        {0x4025, 0x00}, {0x4026, 0x00}, /* Line outputs muted. */
        {0x4028, 0x00}, /* Pop suppression on; analog volume slewing on. */
        {0x4029, 0x03}, /* L/R playback analog power on, normal bias. */
        {0x402A, 0x03}, /* Both DACs on, stereo. */
        {0x402B, 0x00}, {0x402C, 0x00}, /* DAC digital gain = 0 dB. */
        {0x401C, 0x21}, /* Left DAC -> left playback mixer. */
        {0x401E, 0x41}, /* Right DAC -> right playback mixer. */
        {0x4036, 0x00}, {0x4036, 0x03} /* Reset slave-mode dejitter circuit. */
    };
    unsigned int i;
    u8 clock;

    is_ready = 0;
    hp_volume = HP_DEFAULT;
    is_muted = 1;
    if (iic_reset() != 0 || reg_read(0x4000, &clock) != 0) {
        return -1;
    }
    xil_printf("Codec responds at 7-bit I2C address 0x38; clock = 0x%02x.\r\n",
               (unsigned)clock);
    /* On a warm rerun, mute the previous configuration before clock changes. */
    if (clock & 1U) {
        if (reg_write(0x4023, 0x01) != 0 || reg_write(0x4024, 0x01) != 0) {
            return -1;
        }
        usleep(100000);
    }
    /* Direct MCLK, 256fs, core enabled. No PLL is needed at 12.288 MHz. */
    if (write_checked(0x4000, 0x01) != 0) {
        return -1;
    }
    usleep(10000);
    for (i = 0; i < sizeof(setup) / sizeof(setup[0]); ++i) {
        if (write_checked(setup[i].reg, setup[i].value) != 0) {
            codec_emergency_mute();
            return -1;
        }
    }
    usleep(100000);
    is_ready = 1;
    if (codec_set_muted(1) != 0) {
        codec_emergency_mute();
        return -1;
    }
    xil_printf("CODEC INIT OK: 48 kHz stereo I2S, output MUTED, HP gain -30 dB.\r\n");
    return 0;
}

static int apply_volume(void)
{
    u8 value = (u8)((hp_volume << 2) | 1 | (is_muted ? 0 : 2));
    if (write_checked(0x4023, value) != 0 ||
        write_checked(0x4024, value) != 0) {
        codec_emergency_mute();
        return -1;
    }
    xil_printf("OUTPUT %s; headphone gain = %d dB.\r\n",
               is_muted ? "MUTED" : "PLAYING", hp_volume - 57);
    return 0;
}

int codec_set_muted(int muted)
{
    if (!is_ready) {
        return -1;
    }
    is_muted = muted != 0;
    return apply_volume();
}

int codec_change_volume(int delta_db)
{
    if (!is_ready) {
        return -1;
    }
    int previous = hp_volume;
    hp_volume += delta_db;
    if (hp_volume < 0) {
        hp_volume = 0;
    }
    if (hp_volume > HP_MAX) {
        hp_volume = HP_MAX;
    }
    if (apply_volume() != 0) {
        hp_volume = previous;
        return -1;
    }
    return 0;
}

int codec_volume_db(void){return hp_volume-57;}

int codec_dump(void)
{
    static const u16 regs[] = {
        0x4000, 0x4015, 0x4016, 0x4017, 0x401C, 0x401E,
        0x4023, 0x4024, 0x4029, 0x402A, 0x4036, 0x40F2, 0x40F9, 0x40FA
    };
    unsigned int i;
    u8 value;
    for (i = 0; i < sizeof(regs) / sizeof(regs[0]); ++i) {
        if (reg_read(regs[i], &value) != 0) {
            return -1;
        }
        xil_printf("  0x%04x = 0x%02x\r\n", (unsigned)regs[i], (unsigned)value);
    }
    return 0;
}
