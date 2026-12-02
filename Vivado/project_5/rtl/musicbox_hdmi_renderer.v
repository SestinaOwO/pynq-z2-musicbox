`timescale 1ns/1ps
`default_nettype none
module musicbox_hdmi_renderer(
    input wire pixel_clk,reset,
    input wire [10:0] x,input wire [9:0] y,
    input wire hs,vs,de,
    input wire [31:0] scene_state,scene_progress,scene_active,scene_count,
    input wire [31:0] scene_time,scene_total,scene_overflow,
    input wire [31:0] lane_ranges[0:7],
    input wire [7:0] rect_count,
    input wire [31:0] rect_x[0:127],rect_y[0:127],
    output wire [12:0] text_index,input wire [7:0] text_char,
    output reg out_hs,out_vs,out_de,output reg [23:0] rgb
);
    function [23:0] color;
        input [2:0] lane;
        begin case(lane)
            0:color=24'h74c7ec;1:color=24'h89b4fa;2:color=24'hb4befe;3:color=24'hcba6f7;
            4:color=24'hf5c2e7;5:color=24'hf38ba8;6:color=24'hfab387;7:color=24'hf9e2af;
        endcase end
    endfunction
    // Text memory and font ROM each add one clock. They align with the
    // rectangle hit/mask pipeline before the final RGB register.
    wire text_window=x>=64 && x<1216 && y<720;
    wire [10:0] text_x=x-11'd64;
    assign text_index=text_window ? (y[9:4]*13'd144)+text_x[10:3]:13'd0;
    reg [3:0] font_row;
    reg [2:0] col0,col1;
    reg valid0,valid1;
    wire [7:0] font_bits;
    musicbox_font u_font(.pixel_clk(pixel_clk),.bank(scene_state[16]),.code(text_char),.row(font_row),.bits(font_bits));
    reg [23:0] bg;
    reg bright_tine,bright0,bright1;
    integer lane,lx;
    wire game=scene_state[16];
    wire game_field=game && (scene_state[9:8]==1 || scene_state[9:8]==2);
    reg [10:0] circle_x;
    reg signed [11:0] circle_dx;
    reg signed [10:0] circle_dy;
    reg [11:0] circle_ax;
    reg [10:0] circle_ay;
    reg circle_hit;
    // Scanline ring spans replace per-pixel squares/multipliers. This keeps
    // the 74.25 MHz pixel path shallow and uses no extra audio DSP slices.
    function [4:0] outer_span(input [4:0] row);
        begin case(row)
            0:outer_span=18;1,2,3,4,5:outer_span=17;
            6,7,8:outer_span=16;9:outer_span=15;10,11:outer_span=14;
            12:outer_span=13;13:outer_span=12;14:outer_span=11;
            15:outer_span=9;16:outer_span=8;17:outer_span=5;default:outer_span=0;
        endcase end
    endfunction
    function [4:0] inner_span(input [4:0] row);
        begin case(row)
            0:inner_span=14;1,2,3,4,5:inner_span=14;6,7:inner_span=13;
            8:inner_span=12;9:inner_span=11;10:inner_span=10;11:inner_span=9;
            12:inner_span=8;13:inner_span=6;default:inner_span=0;
        endcase end
    endfunction
    always @* begin
        case(scene_active[1:0])
            0:circle_x=208;1:circle_x=496;2:circle_x=784;3:circle_x=1072;
        endcase
        circle_dx=$signed({1'b0,x})-$signed({1'b0,circle_x});
        circle_dy=$signed({1'b0,y})-11'sd558;
        circle_ax=circle_dx<0?-circle_dx:circle_dx;
        circle_ay=circle_dy<0?-circle_dy:circle_dy;
        circle_hit=circle_ax<=18 && circle_ay<=18 &&
            circle_ax<=outer_span(circle_ay[4:0]) && circle_ax>=inner_span(circle_ay[4:0]);
        bg=24'h11111b;bright_tine=0;lane=0;lx=0;
        if(y<104)bg=24'h181825;
        if(x>=64 && x<1216 && y>=112 && y<118)begin
            bg=24'h313244;
            if(x<64+scene_progress)bg=24'h89dceb;
        end
        for(lane=0;lane<8;lane=lane+1)begin
            lx=64+lane*144;
            if(!game && x>=lx && x<lx+140 && y>=160 && y<556)begin
                bg=lane[0]?24'h171723:24'h1c1c2b;
                if(y==160 || y==292 || y==424)bg=24'h28283b;
                if(x==lx || x==lx+139)bg=24'h313244;
            end
            if(!game && x>=lx+18 && x<lx+122 && y>=584 && y<676-lane*8)begin
                bg=scene_active[lane] ? color(lane[2:0]):24'h45475a;
                bright_tine=scene_active[lane];
                if(x<lx+22 || x>=lx+118)bg=scene_active[lane] ? 24'hffffff:24'h585b70;
                // Brushed-metal centre highlight and pinned top.
                if(x>=lx+64 && x<lx+68 && !scene_active[lane])bg=24'h585b70;
                if(y<588)bg=24'hcdd6f4;
            end
        end
        if(!game && x>=64 && x<1216 && y>=556 && y<560)bg=24'hf5e0dc;
        if(game_field)begin
            for(lane=0;lane<4;lane=lane+1)begin
                lx=64+lane*288;
                if(x>=lx+24 && x<lx+264 && y>=160 && y<556)begin
                    bg=lane<2?24'h192331:24'h2a1d2c;
                    if(x==lx+24 || x==lx+263)bg=24'h313244;
                end
            end
            // Four columns share one continuous line. Color identifies key.
            if(x>=88 && x<1192 && y>=556 && y<560)bg=x<640?24'h74c7ec:24'hf38ba8;
            // Exactly one globally selected press circle, at the note column.
            if(scene_active[31] && circle_hit)bg=24'hffffff;
        end
        if(scene_overflow!=0 && x>=1200 && x<1216 && y>=128 && y<144)bg=24'hfab387;
    end
    reg [127:0] hits;
    reg [7:0] groups[0:7];
    reg [7:0] mask;
    reg [23:0] bg0,bg1;
    // Register the modal silhouette alongside the rectangle pipeline. Text
    // is drawn last, so falling notes cannot paint through the dialog.
    wire modal=scene_state[17];
    wire card=x>=368 && x<912 && y>=224 && y<464;
    wire top_rule=y>=224 && y<228;
    wire border=x<370 || x>=910 || y>=462;
    reg [2:0] layer0,layer1;
    wire [23:0] base_rgb=mask!=0 ? color(
        mask[7]?3'd7:mask[6]?3'd6:mask[5]?3'd5:mask[4]?3'd4:
        mask[3]?3'd3:mask[2]?3'd2:mask[1]?3'd1:3'd0):bg1;
    reg [2:0] hs_pipe,vs_pipe,de_pipe;
    integer i,g,k;
    always @* begin
        for(g=0;g<8;g=g+1)begin
            groups[g]=0;
            for(k=0;k<16;k=k+1)
                if(hits[g*16+k])groups[g][rect_x[g*16+k][31:29]]=1;
        end
    end
    always @(posedge pixel_clk)begin
        if(reset)begin
            hits<=0;mask<=0;bg0<=0;bg1<=0;hs_pipe<=0;vs_pipe<=0;de_pipe<=0;
            out_hs<=0;out_vs<=0;out_de<=0;rgb<=0;
            font_row<=0;col0<=0;col1<=0;valid0<=0;valid1<=0;
            layer0<=0;layer1<=0;bright0<=0;bright1<=0;
        end else begin
            font_row<=y[3:0];col0<=text_x[2:0];col1<=col0;
            valid0<=text_window;valid1<=valid0;
            for(i=0;i<128;i=i+1)
                hits[i]<=i<rect_count && x>=rect_x[i][10:0] && x<rect_x[i][26:16] &&
                    y>=rect_y[i][9:0] && y<rect_y[i][25:16] && y>=160 && y<556;
            mask<=groups[0]|groups[1]|groups[2]|groups[3]|groups[4]|groups[5]|groups[6]|groups[7];
            bg0<=bg;bg1<=bg0;
            bright0<=bright_tine;bright1<=bright0;
            layer0<=!modal?0:!card?1:top_rule?2:border?3:4;
            layer1<=layer0;
            hs_pipe<={hs_pipe[1:0],hs};vs_pipe<={vs_pipe[1:0],vs};de_pipe<={de_pipe[1:0],de};
            out_hs<=hs_pipe[1];out_vs<=vs_pipe[1];out_de<=de_pipe[1];
            if(!de_pipe[1])rgb<=0;
            else if(valid1 && font_bits[7-col1])begin
                if(layer1>=2)rgb<=24'hf4f5ff;
                else if(layer1==1)rgb<=24'h818797;
                else if(mask!=0 || bright1)rgb<=24'h181825;
                else rgb<=24'hcdd6f4;
            end else case(layer1)
                1:rgb<=(base_rgb>>1)&24'h7f7f7f;
                2:rgb<=24'h89dceb;
                3:rgb<=24'h585b70;
                4:rgb<=24'h252637;
                default:rgb<=base_rgb;
            endcase
        end
    end
endmodule
`default_nettype wire
