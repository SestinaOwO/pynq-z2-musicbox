`timescale 1ns/1ps
`default_nettype none
// CEA-720p positive sync, 1280+110+40+220 by 720+5+5+20.
// V2 nominal pixel clock 74.25 MHz gives exactly 60 Hz.
module lab5_video_pattern(
    input wire pixel_clk, reset,
    output wire hsync, vsync, de,
    output reg [7:0] red,green,blue,
    output wire [10:0] pixel_x,
    output wire [9:0] pixel_y,
    output reg [5:0] frame_count
);
    reg [10:0] x;
    reg [9:0] y;
    assign pixel_x=x;assign pixel_y=y;
    assign de=(x<1280 && y<720);
    assign hsync=(x>=1390 && x<1430);
    assign vsync=(y>=725 && y<730);
    always @(posedge pixel_clk) begin
        if(reset) begin x<=0;y<=0;frame_count<=0;end
        else if(x==1649) begin
            x<=0;
            if(y==749) begin y<=0;frame_count<=frame_count==59 ? 0:frame_count+1'b1;end
            else y<=y+1'b1;
        end else x<=x+1'b1;
    end
    always @* begin
        red=0;green=0;blue=0;
        if(de) begin
            if(x<160) begin red=255;green=255;blue=255;end
            else if(x<320) begin red=255;green=255;blue=0;end
            else if(x<480) begin red=0;green=255;blue=255;end
            else if(x<640) begin red=0;green=255;blue=0;end
            else if(x<800) begin red=255;green=0;blue=255;end
            else if(x<960) begin red=255;green=0;blue=0;end
            else if(x<1120) begin red=0;green=0;blue=255;end
            else begin red=0;green=0;blue=0;end
            // Gray ramp along bottom reveals data-bit order errors.
            if(y>=640 && y<704) begin
                red=x[10:3];green=x[10:3];blue=x[10:3];
            end
            // White border makes overscan/cropping visible.
            if(x<4 || x>=1276 || y<4 || y>=716) begin red=255;green=255;blue=255;end
            // A one-second marker changes shade every half second.
            if(x>=1216 && x<1264 && y>=16 && y<48) begin
                red=frame_count<30 ? 255:32;green=red;blue=red;
            end
        end
    end
endmodule
`default_nettype wire
