`timescale 1ns/1ps
`default_nettype none
// 7-series 10:1 serializer: 5x pixel clock, DDR, master/slave OSERDESE2.
module lab5_hdmi_serialize(
    input wire pixel_clk, serial_clk, reset,
    input wire [9:0] symbol,
    output wire serial
);
    wire shift1,shift2;
    OSERDESE2 #(.DATA_RATE_OQ("DDR"),.DATA_RATE_TQ("SDR"),.DATA_WIDTH(10),
        .SERDES_MODE("MASTER"),.TRISTATE_WIDTH(1),.INIT_OQ(0),.SRVAL_OQ(0)) u_master (
        .CLK(serial_clk),.CLKDIV(pixel_clk),.RST(reset),.OCE(1'b1),.OQ(serial),
        .D1(symbol[0]),.D2(symbol[1]),.D3(symbol[2]),.D4(symbol[3]),
        .D5(symbol[4]),.D6(symbol[5]),.D7(symbol[6]),.D8(symbol[7]),
        .SHIFTIN1(shift1),.SHIFTIN2(shift2),.SHIFTOUT1(),.SHIFTOUT2(),
        .T1(1'b0),.T2(1'b0),.T3(1'b0),.T4(1'b0),.TCE(1'b0),.TBYTEIN(1'b0),
        .OFB(),.TFB(),.TQ(),.TBYTEOUT()
    );
    OSERDESE2 #(.DATA_RATE_OQ("DDR"),.DATA_RATE_TQ("SDR"),.DATA_WIDTH(10),
        .SERDES_MODE("SLAVE"),.TRISTATE_WIDTH(1),.INIT_OQ(0),.SRVAL_OQ(0)) u_slave (
        .CLK(serial_clk),.CLKDIV(pixel_clk),.RST(reset),.OCE(1'b1),.OQ(),
        .D1(1'b0),.D2(1'b0),.D3(symbol[8]),.D4(symbol[9]),
        .D5(1'b0),.D6(1'b0),.D7(1'b0),.D8(1'b0),
        .SHIFTIN1(1'b0),.SHIFTIN2(1'b0),.SHIFTOUT1(shift1),.SHIFTOUT2(shift2),
        .T1(1'b0),.T2(1'b0),.T3(1'b0),.T4(1'b0),.TCE(1'b0),.TBYTEIN(1'b0),
        .OFB(),.TFB(),.TQ(),.TBYTEOUT()
    );
endmodule
`default_nettype wire
