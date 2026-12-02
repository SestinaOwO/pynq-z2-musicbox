`timescale 1ns / 1ps
`default_nettype none

// Eight parallel four-mode struck-tine voices with duration gates.
// cmd: 1=trigger mask, 2=stop mask, 3=stop all/clear clip, 4=apply gain only.
//      5=trigger and hold mask, 6=smooth release mask.
// gain=0..3 means x1/x2/x4/x8. Saturation protects the PCM word, not hearing.
module musicbox_sustain_poly8 (
    input wire audio_clk, audio_resetn, sample_tick,
    input wire command_valid,
    input wire [2:0] command,
    input wire [7:0] voice_mask,
    input wire [31:0] phase_increment,
    input wire [15:0] strength,
    input wire [4:0] decay_shift,
    input wire [1:0] gain_shift,
    output wire signed [15:0] pcm_sample,
    output wire [7:0] active_mask,
    output reg clip_sticky
);
    wire signed [15:0] voice_pcm [0:7];
    reg [1:0] gain_hold;
    reg signed [18:0] mixed_sum;
    wire signed [21:0] wide_sum = {{3{mixed_sum[18]}}, mixed_sum};
    wire signed [21:0] amplified_sum = wide_sum <<< gain_hold;
    wire clipped = amplified_sum > 22'sd32767 || amplified_sum < -22'sd32768;
    integer n;
    genvar v;

    generate for (v=0;v<8;v=v+1) begin : voices
        musicbox_sustain_voice u_voice (
            .audio_clk(audio_clk), .audio_resetn(audio_resetn), .sample_tick(sample_tick),
            .trigger(command_valid && (command==3'd1 || command==3'd5) && voice_mask[v]),
            .sustain_trigger(command==3'd5),
            .release_note(command_valid && command==3'd6 && voice_mask[v]),
            .stop(command_valid && (command==3'd3 || (command==3'd2 && voice_mask[v]))),
            .phase_increment(phase_increment), .strength(strength), .decay_shift(decay_shift),
            .pcm_sample(voice_pcm[v]), .active(active_mask[v])
        );
    end endgenerate

    always @* begin
        mixed_sum = 19'sd0;
        for (n=0;n<8;n=n+1)
            mixed_sum = mixed_sum + $signed({{3{voice_pcm[n][15]}}, voice_pcm[n]});
    end
    assign pcm_sample = amplified_sum > 22'sd32767 ? 16'sh7fff :
                        amplified_sum < -22'sd32768 ? 16'sh8000 : amplified_sum[15:0];

    always @(posedge audio_clk or negedge audio_resetn) begin
        if (!audio_resetn) begin
            gain_hold <= 0;
            clip_sticky <= 0;
        end else if (sample_tick) begin
            if (command_valid && (command==3'd1 || command==3'd4 || command==3'd5)) gain_hold <= gain_shift;
            // Stop-all clears this diagnostic. Other stops preserve past clipping.
            if (command_valid && command==3'd3) clip_sticky <= 0;
            else if (clipped) clip_sticky <= 1;
        end
    end
endmodule
`default_nettype wire
