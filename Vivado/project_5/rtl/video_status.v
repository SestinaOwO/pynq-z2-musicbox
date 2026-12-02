`timescale 1ns/1ps
`default_nettype none
module lab5_video_status(
    input wire ref_clk, clear, clocks_ready, hpd_n,
    output reg loss_seen=1'b0,
    output wire monitor_connected
);
    (* ASYNC_REG="TRUE" *) reg [1:0] ready_sync=0,hpd_sync=2'b11;
    reg armed=0;
    always @(posedge ref_clk) begin
        ready_sync<={ready_sync[0],clocks_ready};
        hpd_sync<={hpd_sync[0],hpd_n};
        if(clear)armed<=0;
        else if(ready_sync[1])armed<=1;
    end
    // Async set catches a short LOCKED drop, even if the reference clock
    // stops during the event. Do not arm until the first successful lock.
    wire loss_event=armed && !clocks_ready;
    always @(posedge ref_clk or posedge loss_event) begin
        if(loss_event)loss_seen<=1;
        else if(clear)loss_seen<=0;
    end
    assign monitor_connected=!hpd_sync[1];
endmodule
`default_nettype wire
