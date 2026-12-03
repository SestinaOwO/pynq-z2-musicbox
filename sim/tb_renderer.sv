`timescale 1ns/1ps
module tb_renderer;
    reg clk=0,reset=1;always #5 clk=~clk;
    reg [10:0] x=0;reg [9:0] y=0;reg hs=0,vs=0,de=1;
    reg [31:0] state=3,progress=576,active=3,events=4,t=0,total=0,overflow=0;
    reg [31:0] ranges[0:7],rx[0:127],ry[0:127];reg [7:0] count=2;
    reg [31:0] scene[0:1907];
    wire oh,ov,od;wire [23:0] rgb;
    wire [12:0] text_index;reg [7:0] text_char=0;
    always @(posedge clk)text_char<=scene[288+text_index/4]>>((text_index%4)*8);
    musicbox_hdmi_renderer dut(.pixel_clk(clk),.reset(reset),.x(x),.y(y),.hs(hs),.vs(vs),.de(de),
        .scene_state(state),.scene_progress(progress),.scene_active(active),.scene_count(events),
        .scene_time(t),.scene_total(total),.scene_overflow(overflow),.lane_ranges(ranges),
        .rect_count(count),.rect_x(rx),.rect_y(ry),.text_index(text_index),.text_char(text_char),
        .out_hs(oh),.out_vs(ov),.out_de(od),.rgb(rgb));
    task pixel(input integer px,input integer py,input [23:0] expected);
        begin
            @(negedge clk);x=px;y=py;
            repeat(4)@(negedge clk);
            if(rgb!==expected)$fatal(1,"pixel %0d,%0d got=%h expected=%h",px,py,rgb,expected);
        end
    endtask
    integer i,f,px,py,text_pixels,page;
    reg [255:0] filename;
    initial begin
        for(i=0;i<1908;i=i+1)scene[i]=0;
        for(i=0;i<128;i=i+1)begin rx[i]=0;ry[i]=0;end
        for(i=0;i<8;i=i+1)ranges[i]=0;
        rx[0]=80|(110<<16);ry[0]=200|(556<<16);
        rx[1]=120|(150<<16);ry[1]=300|(400<<16);
        repeat(5)@(negedge clk);reset=0;
        pixel(90,250,24'h74c7ec);pixel(130,350,24'h74c7ec);
        pixel(115,350,24'h1c1c2b);pixel(90,557,24'hf5e0dc);
        pixel(110,600,24'h74c7ec);pixel(110+144*2,600,24'h45475a);
        pixel(100,114,24'h89dceb);pixel(1000,114,24'h313244);
        state=32'h10100;active=32'h80000000;count=0;
        pixel(400,557,24'h74c7ec);pixel(650,557,24'hf38ba8);
        pixel(224,558,24'hffffff);pixel(512,558,24'h74c7ec);
        pixel(90,600,24'h11111b); // no player tines in game
        state=3;active=3;count=2;
        @(negedge clk);de=0;hs=1;vs=1;repeat(4)@(negedge clk);
        if(rgb!==0 || od!==0 || oh!==1 || ov!==1)$fatal(1,"Pipeline sync/blanking mismatch");
        de=1;hs=0;vs=0;
        for(page=0;page<6;page=page+1)begin
        case(page)
            0:filename="game_play";1:filename="game_menu";2:filename="game_pause";3:filename="game_result";
            4:filename="player_play";5:filename="player_settings";
        endcase
        $readmemh($sformatf("%0s.hex",filename),scene);
        state=scene[0];progress=scene[3];active=scene[4];events=scene[5];count=scene[7];
        t=scene[8];total=scene[9];overflow=scene[10];
        for(i=0;i<128;i=i+1)begin rx[i]=scene[32+i*2];ry[i]=scene[33+i*2];end
        f=$fopen($sformatf("%0s.ppm",filename),"wb");$fwrite(f,"P6\n1280 720\n255\n");text_pixels=0;
        for(py=0;py<720;py=py+1)begin
            for(px=0;px<1283;px=px+1)begin
                @(negedge clk);x=px<1280?px:0;y=py;#1;
                if(px>=3)begin
                    $fwrite(f,"%c%c%c",rgb[23:16],rgb[15:8],rgb[7:0]);
                    if(py>=48 && py<64 && rgb==(state[17]?24'h818797:24'hcdd6f4))text_pixels=text_pixels+1;
                end
            end
        end
        $fclose(f);
        if(text_pixels<100)$fatal(1,"Track title font did not render");
        if(state[17])begin
            pixel(641,225,24'h89dceb);pixel(371,450,24'h252637);pixel(368,451,24'h585b70);
        end
        end
        $display("HDMI RENDERER PASS: same-lane polyphony, holds, title/note font, text/RGB/sync alignment; frame exported.");
        $finish;
    end
    initial begin #100000000;$fatal(1,"renderer timeout");end
endmodule
