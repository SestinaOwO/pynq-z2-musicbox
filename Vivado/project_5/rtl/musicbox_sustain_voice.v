`timescale 1ns / 1ps
`default_nettype none

// Four-mode struck tine approximation, NOT a sampled physical music box.
// Ratios: 1, 11/4, 173/32, 143/16. Peak weights: 1/2,1/4,1/8,1/16.
// Q16 envelope precision; 32-sample attack; higher modes decay faster.
// Mode increments >= 21 kHz are disabled BEFORE truncation to 32 bits.
// Two audio-clock arithmetic stages settle well before next I2S sample_tick.
module musicbox_sustain_voice (
    input wire audio_clk,
    input wire audio_resetn,
    input wire sample_tick,
    input wire trigger,
    input wire stop,
    input wire sustain_trigger,
    input wire release_note,
    input wire [31:0] phase_increment,
    input wire [15:0] strength,
    input wire [4:0] decay_shift,
    output wire signed [15:0] pcm_sample,
    output wire active
);
    reg [31:0] phase [0:3];
    reg [31:0] increment_hold;
    reg [31:0] mode_increment [0:3];
    reg [31:0] envelope [0:3];
    reg [5:0] decay_hold [0:3];
    reg [3:0] mode_enabled;
    reg [5:0] attack_left;
    reg [31:0] attack_step;
    reg gate_hold;
    reg [31:0] sustain_floor [0:3];
    reg signed [48:0] product [0:3];
    reg signed [15:0] pcm_hold;
    integer i;

    wire [39:0] base_wide={8'd0,phase_increment};
    wire [39:0] mode1_wide=((base_wide<<3)+(base_wide<<1)+base_wide)>>2;
    wire [39:0] mode2_wide=((base_wide<<7)+(base_wide<<5)+(base_wide<<3)+(base_wide<<2)+base_wide)>>5;
    wire [39:0] mode3_wide=((base_wide<<7)+(base_wide<<3)+(base_wide<<2)+(base_wide<<1)+base_wide)>>4;
    wire [3:0] allowed={mode3_wide<40'h0070000000,mode2_wide<40'h0070000000,
                        mode1_wide<40'h0070000000,base_wide<40'h0070000000};

    function [15:0] quarter_sine;
        input [6:0] index;
        begin
            case (index)
                 0: quarter_sine=0;     1: quarter_sine=804;
                 2: quarter_sine=1608;  3: quarter_sine=2410;
                 4: quarter_sine=3212;  5: quarter_sine=4011;
                 6: quarter_sine=4808;  7: quarter_sine=5602;
                 8: quarter_sine=6393;  9: quarter_sine=7179;
                10: quarter_sine=7962; 11: quarter_sine=8739;
                12: quarter_sine=9512; 13: quarter_sine=10278;
                14: quarter_sine=11039;15: quarter_sine=11793;
                16: quarter_sine=12539;17: quarter_sine=13279;
                18: quarter_sine=14010;19: quarter_sine=14732;
                20: quarter_sine=15446;21: quarter_sine=16151;
                22: quarter_sine=16846;23: quarter_sine=17530;
                24: quarter_sine=18204;25: quarter_sine=18868;
                26: quarter_sine=19519;27: quarter_sine=20159;
                28: quarter_sine=20787;29: quarter_sine=21403;
                30: quarter_sine=22005;31: quarter_sine=22594;
                32: quarter_sine=23170;33: quarter_sine=23731;
                34: quarter_sine=24279;35: quarter_sine=24811;
                36: quarter_sine=25329;37: quarter_sine=25832;
                38: quarter_sine=26319;39: quarter_sine=26790;
                40: quarter_sine=27245;41: quarter_sine=27683;
                42: quarter_sine=28105;43: quarter_sine=28510;
                44: quarter_sine=28898;45: quarter_sine=29268;
                46: quarter_sine=29621;47: quarter_sine=29956;
                48: quarter_sine=30273;49: quarter_sine=30571;
                50: quarter_sine=30852;51: quarter_sine=31113;
                52: quarter_sine=31356;53: quarter_sine=31580;
                54: quarter_sine=31785;55: quarter_sine=31971;
                56: quarter_sine=32137;57: quarter_sine=32285;
                58: quarter_sine=32412;59: quarter_sine=32521;
                60: quarter_sine=32609;61: quarter_sine=32678;
                62: quarter_sine=32728;63: quarter_sine=32757;
                64: quarter_sine=32767;
                default: quarter_sine=0;
            endcase
        end
    endfunction

    function signed [15:0] sine;
        input [31:0] angle;
        reg [6:0] index;
        reg signed [15:0] magnitude;
        begin
            index=angle[30] ? 7'd64-{1'b0,angle[29:24]} : {1'b0,angle[29:24]};
            magnitude=$signed(quarter_sine(index));
            sine=angle[31] ? -magnitude : magnitude;
        end
    endfunction

    wire signed [48:0] weighted_sum=(product[0]>>>36)+(product[1]>>>37)+
                                  (product[2]>>>38)+(product[3]>>>39);
    assign pcm_sample=pcm_hold;
    assign active=(|envelope[0]) || (|envelope[1]) || (|envelope[2]) || (|envelope[3]) ||
                  ((attack_left!=0) && (|mode_enabled));

    always @(posedge audio_clk or negedge audio_resetn) begin
        if (!audio_resetn) begin
            increment_hold <= 0;
            mode_enabled<=0; attack_left<=0; attack_step<=0; pcm_hold<=0; gate_hold<=0;
            for (i=0;i<4;i=i+1) begin
                phase[i]<=0; mode_increment[i]<=0; envelope[i]<=0;
                decay_hold[i]<=14-i; product[i]<=0;
                sustain_floor[i]<=0;
            end
        end else begin
            // Continuous two-stage pipeline, no generated/gated clocks.
            for (i=0;i<4;i=i+1)
                product[i]<=sine(phase[i])*$signed({1'b0,envelope[i]});
            pcm_hold<=weighted_sum[15:0];
            if (sample_tick && stop) begin
                attack_left<=0; mode_enabled<=0; gate_hold<=0;
                for (i=0;i<4;i=i+1) begin phase[i]<=0; envelope[i]<=0; end
            end else if (sample_tick && trigger) begin
                increment_hold <= phase_increment;
                mode_increment[0]<=phase_increment;
                mode_increment[1]<=mode1_wide[31:0]; mode_increment[2]<=mode2_wide[31:0];
                mode_increment[3]<=mode3_wide[31:0];
                mode_enabled<=strength!=0 && phase_increment!=0 ? allowed : 4'd0;
                attack_left<=strength!=0 && phase_increment!=0 && (|allowed) ? 6'd32 : 6'd0;
                attack_step<={5'd0,strength,11'd0}; // (strength<<16)/32 exactly
                gate_hold<=sustain_trigger;
                sustain_floor[0]<=sustain_trigger ? {2'd0,strength,14'd0} : 32'd0;
                sustain_floor[1]<=sustain_trigger ? {4'd0,strength,12'd0} : 32'd0;
                sustain_floor[2]<=0; sustain_floor[3]<=0;
                for (i=0;i<4;i=i+1) begin
                    phase[i]<=0; envelope[i]<=0;
                    decay_hold[i]<=({1'b0,decay_shift}+6'd1)-i;
                end
            end else if (sample_tick) begin
                if (release_note) gate_hold<=0;
                if (attack_left!=0) attack_left<=attack_left-1'b1;
                for (i=0;i<4;i=i+1) begin
                    phase[i]<=phase[i]+mode_increment[i];
                    if (!mode_enabled[i]) envelope[i]<=0;
                    else if (attack_left!=0) envelope[i]<=envelope[i]+attack_step;
                    else if (gate_hold && !release_note && sustain_floor[i]!=0) begin
                        if (envelope[i]<=sustain_floor[i] ||
                            envelope[i]-sustain_floor[i]<=((envelope[i]>>decay_hold[i])+32'd1))
                            envelope[i]<=sustain_floor[i];
                        else envelope[i]<=envelope[i]-((envelope[i]>>decay_hold[i])+32'd1);
                    end
                    else if (envelope[i]<=32'd65536) envelope[i]<=0;
                    else if (release_note || (!gate_hold && sustain_floor[0]!=0))
                        envelope[i]<=envelope[i]-((envelope[i]>>11)+32'd1);
                    else envelope[i]<=envelope[i]-((envelope[i]>>decay_hold[i])+32'd1);
                end
            end
        end
    end
endmodule
`default_nettype wire
