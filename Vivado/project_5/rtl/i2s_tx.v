`timescale 1ns / 1ps
`default_nettype none

// FPGA is the I2S clock master. 12.288 MHz -> 3.072 MHz BCLK -> 48 kHz LRCLK.
// Two 32-bit slots per frame; 16-bit two's-complement samples, MSB first.
// LRCLK=0: left. LRCLK=1: right. One BCLK of I2S delay after each LRCLK edge.
// All internal logic uses mclk; bclk is an output, not an internal clock.
module i2s_tx (
    input  wire               mclk,
    input  wire               resetn,
    input  wire signed [15:0] sample_left,
    input  wire signed [15:0] sample_right,
    output wire               sample_tick,
    output wire               bclk,
    output wire               lrclk,
    output reg                sdata
);
    reg [7:0] clock_count;
    reg [15:0] left_hold;
    reg [15:0] right_hold;

    assign bclk        = clock_count[1];
    assign lrclk       = clock_count[7];
    assign sample_tick = resetn && (clock_count == 8'hff);

    always @(posedge mclk or negedge resetn) begin
        if (!resetn) begin
            clock_count <= 8'd0;
            left_hold   <= 16'd0;
            right_hold  <= 16'd0;
            sdata       <= 1'b0;
        end else begin
            clock_count <= clock_count + 1'b1;

            // Capture BOTH channels together at the start of a stereo frame.
            // A producer updating on sample_tick has one frame of pipeline delay.
            if (clock_count == 8'hff) begin
                left_hold  <= sample_left;
                right_hold <= sample_right;
            end

            // Change data only on BCLK falling edges. The receiver samples rising.
            // Old slot index 0..15 -> new slot index 1..16 -> sample bits 15..0.
            // New slot index 0 is the I2S delay bit; 17..31 are zero padding.
            if (clock_count[1:0] == 2'b11) begin
                if (clock_count[6:2] < 5'd16) begin
                    if (clock_count[7])
                        sdata <= right_hold[15 - clock_count[6:2]];
                    else
                        sdata <= left_hold[15 - clock_count[6:2]];
                end else begin
                    sdata <= 1'b0;
                end
            end
        end
    end
endmodule

`default_nettype wire
