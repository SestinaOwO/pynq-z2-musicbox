`timescale 1ns/1ps
`default_nettype none
// PYNQ-Z2 H16: 125 MHz from the Ethernet PHY. Both stages use integer
// feedback and output dividers, giving nominally exact CEA-720p clocks.
module lab5_video_clocks(
    input wire ref_clk, reset,
    output wire pixel_clk, serial_clk, ready
);
    wire fb0,fb0_buf,clk27_raw,clk27,lock27;
    wire fb1,fb1_buf,pixel_raw,serial_raw,lock_video;
    // 125 / 5 * 27 = 675 MHz VCO; /25 = 27 MHz.
    MMCME2_BASE #(.CLKIN1_PERIOD(8.0),.DIVCLK_DIVIDE(5),
        .CLKFBOUT_MULT_F(27.0),.CLKOUT0_DIVIDE_F(25.0),
        .BANDWIDTH("OPTIMIZED"),.STARTUP_WAIT("FALSE")) u_ref_mmcm (
        .CLKIN1(ref_clk),.CLKFBIN(fb0_buf),.CLKFBOUT(fb0),
        .CLKOUT0(clk27_raw),.LOCKED(lock27),.PWRDWN(1'b0),.RST(reset),
        .CLKFBOUTB(),.CLKOUT0B(),.CLKOUT1(),.CLKOUT1B(),.CLKOUT2(),.CLKOUT2B(),
        .CLKOUT3(),.CLKOUT3B(),.CLKOUT4(),.CLKOUT5(),.CLKOUT6()
    );
    BUFG u_ref_feedback(.I(fb0),.O(fb0_buf));
    BUFG u_ref_output(.I(clk27_raw),.O(clk27));
    // Reset stage 2 immediately on input loss; release on the 27 MHz clock.
    (* ASYNC_REG="TRUE" *) reg [3:0] stage2_reset=4'b1111;
    always @(posedge clk27 or negedge lock27) begin
        if(!lock27)stage2_reset<=4'b1111;
        else stage2_reset<={stage2_reset[2:0],1'b0};
    end
    // 27 / 2 * 55 = 742.5 MHz VCO; /2 = 371.25, /10 = 74.25 MHz.
    MMCME2_BASE #(.CLKIN1_PERIOD(37.037037),.DIVCLK_DIVIDE(2),
        .CLKFBOUT_MULT_F(55.0),.CLKOUT0_DIVIDE_F(2.0),.CLKOUT1_DIVIDE(10),
        .BANDWIDTH("OPTIMIZED"),.STARTUP_WAIT("FALSE")) u_video_mmcm (
        .CLKIN1(clk27),.CLKFBIN(fb1_buf),.CLKFBOUT(fb1),
        .CLKOUT0(serial_raw),.CLKOUT1(pixel_raw),.LOCKED(lock_video),
        .PWRDWN(1'b0),.RST(reset || stage2_reset[3]),
        .CLKFBOUTB(),.CLKOUT0B(),.CLKOUT1B(),.CLKOUT2(),.CLKOUT2B(),
        .CLKOUT3(),.CLKOUT3B(),.CLKOUT4(),.CLKOUT5(),.CLKOUT6()
    );
    BUFG u_video_feedback(.I(fb1),.O(fb1_buf));
    BUFG u_pixel(.I(pixel_raw),.O(pixel_clk));
    BUFG u_serial(.I(serial_raw),.O(serial_clk));
    assign ready=lock27 && lock_video;
endmodule
`default_nettype wire
