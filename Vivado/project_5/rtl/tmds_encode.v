`timescale 1ns/1ps
`default_nettype none
// DVI-compatible TMDS, LSB first. Reset running disparity in every blanking
// symbol; blue carries {vsync,hsync}, green/red carry control 00.
module lab5_tmds_encode(
    input wire pixel_clk, reset,
    input wire [7:0] data,
    input wire de, c0, c1,
    output reg [9:0] symbol
);
    integer i;
    reg [3:0] ones;
    reg [8:0] qm;
    reg signed [5:0] balance;
    reg signed [5:0] disparity;
    always @* begin
        ones=0;
        for(i=0;i<8;i=i+1) ones=ones+data[i];
        qm[0]=data[0];
        qm[8]=!((ones>4) || ((ones==4) && !data[0]));
        for(i=1;i<8;i=i+1)
            qm[i]=qm[8] ? (qm[i-1]^data[i]) : ~(qm[i-1]^data[i]);
        balance=-6'sd8;
        for(i=0;i<8;i=i+1) balance=balance+(qm[i] ? 6'sd2 : 6'sd0);
    end
    always @(posedge pixel_clk) begin
        if(reset) begin
            symbol<=10'b1101010100; disparity<=0;
        end else if(!de) begin
            case({c1,c0})
                2'b00:symbol<=10'b1101010100;
                2'b01:symbol<=10'b0010101011;
                2'b10:symbol<=10'b0101010100;
                2'b11:symbol<=10'b1010101011;
            endcase
            disparity<=0;
        end else if(disparity==0 || balance==0) begin
            symbol<={~qm[8],qm[8],qm[8] ? qm[7:0] : ~qm[7:0]};
            disparity<=disparity+(qm[8] ? balance : -balance);
        end else if((disparity>0 && balance>0) || (disparity<0 && balance<0)) begin
            symbol<={1'b1,qm[8],~qm[7:0]};
            disparity<=disparity-balance+(qm[8] ? 6'sd2 : 6'sd0);
        end else begin
            symbol<={1'b0,qm[8],qm[7:0]};
            disparity<=disparity+balance-(qm[8] ? 6'sd0 : 6'sd2);
        end
    end
endmodule
`default_nettype wire
