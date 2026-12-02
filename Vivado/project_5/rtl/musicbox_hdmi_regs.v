`timescale 1ns/1ps
`default_nettype none
// MBVA double-buffered scene mailbox. CPU can write the inactive bank only
// while idle; commit is acknowledged after the whole packet loads in VBLANK.
// 000 ID,004 busy/lock/loss/hpd,008 commit,100..1ecf scene/text (1908 x32).
module musicbox_hdmi_regs(
    input wire aclk,aresetn,
    input wire [5:0] user_controls,output reg software_reset=0,
    input wire [12:0] awaddr,input wire awvalid,output wire awready,
    input wire [31:0] wdata,input wire [3:0] wstrb,input wire wvalid,output wire wready,
    output reg [1:0] bresp,output reg bvalid,input wire bready,
    input wire [12:0] araddr,input wire arvalid,output wire arready,
    output reg [31:0] rdata,output reg [1:0] rresp,output reg rvalid,input wire rready,
    input wire pixel_clk,pixel_reset,vblank_start,
    input wire [12:0] text_index,
    output wire [7:0] text_char,
    input wire locked,loss_seen,connected,
    output reg [31:0] scene_state,scene_progress,scene_active,scene_count,
    output reg [31:0] scene_time,scene_total,scene_overflow,
    output reg [31:0] lane_ranges[0:7],
    output reg [7:0] rect_count,
    output reg [31:0] rect_x[0:127],rect_y[0:127]
);
    reg [31:0] memory[0:4095];
    reg request_toggle=0,ack_toggle=0;
    (* ASYNC_REG="TRUE" *) reg [1:0] ack_sync=0,request_sync=0;
    (* ASYNC_REG="TRUE" *) reg [2:0] monitor_meta=0,monitor_sync=0;
    (* ASYNC_REG="TRUE" *) reg [5:0] controls_meta=0,controls_sync=0;
    reg [11:0] reset_count=0;
    reg aw_pending,w_pending;
    reg [12:0] aw_saved;reg [31:0] w_saved;reg [3:0] strobe_saved;
    wire busy=request_toggle!=ack_sync[1];
    wire commit=aw_saved==13'h008;
    wire in_window=aw_saved>=14'h100 && aw_saved<14'h1ed0 && aw_saved[1:0]==0;
    integer byte_index;
    assign awready=!aw_pending && !bvalid;
    assign wready=!w_pending && !bvalid;
    assign arready=!rvalid;
    always @(posedge aclk) begin
        if(!aresetn)begin
            aw_pending<=0;w_pending<=0;aw_saved<=0;w_saved<=0;strobe_saved<=0;
            bvalid<=0;bresp<=0;rvalid<=0;rresp<=0;rdata<=0;
            request_toggle<=0;ack_sync<=0;monitor_meta<=0;monitor_sync<=0;
            controls_meta<=0;controls_sync<=0;reset_count<=0;software_reset<=0;
        end else begin
            ack_sync<={ack_sync[0],ack_toggle};
            if(reset_count!=0)reset_count<=reset_count-1'b1;
            if(reset_count==1)software_reset<=0;
            monitor_meta<={connected,loss_seen,locked};monitor_sync<=monitor_meta;
            controls_meta<=user_controls;controls_sync<=controls_meta;
            if(awready && awvalid)begin aw_saved<=awaddr;aw_pending<=1;end
            if(wready && wvalid)begin w_saved<=wdata;strobe_saved<=wstrb;w_pending<=1;end
            if(bvalid && bready)bvalid<=0;
            if(aw_pending && w_pending && !bvalid)begin
                aw_pending<=0;w_pending<=0;bvalid<=1;bresp<=0;
                if(aw_saved==13'h010)begin
                    if(strobe_saved==4'hf && w_saved==1)begin
                        reset_count<=12'hfff;software_reset<=1;request_toggle<=0;
                    end else bresp<=2;
                end else if(busy || (!commit && !in_window))bresp<=2;
                else if(commit)begin
                    if(strobe_saved!=4'hf || w_saved!=1)bresp<=2;
                    else request_toggle<=~request_toggle;
                end else begin
                    for(byte_index=0;byte_index<4;byte_index=byte_index+1)
                        if(strobe_saved[byte_index])
                            memory[{request_toggle,11'b0}+((aw_saved-14'h100)>>2)][byte_index*8+:8]
                                <=w_saved[byte_index*8+:8];
                end
            end
            if(rvalid && rready)rvalid<=0;
            if(arready && arvalid)begin
                rvalid<=1;rresp<=0;
                case(araddr)
                    0:rdata<=32'h4d42564d;
                    4:rdata<={27'd0,request_toggle,monitor_sync,busy};
                    12:rdata<={26'd0,controls_sync};
                    default:begin rdata<=0;rresp<=2;end
                endcase
            end
        end
    end
    reg [11:0] read_address;
    reg [31:0] read_data;
    reg [1:0] load_state;
    reg active_bank,text_valid=0;
    reg [1:0] text_byte;
    wire [11:0] ram_address=load_state!=0 ? read_address:
        {active_bank,11'b0}+12'd288+text_index[12:2];
    always @(posedge pixel_clk)begin
        read_data<=memory[ram_address];
        text_byte<=text_index[1:0];
    end
    assign text_char=text_valid && load_state==0 ? read_data[text_byte*8+:8]:8'd0;
    reg [8:0] word_index;
    reg loading_request;
    always @(posedge pixel_clk)begin
        if(pixel_reset)begin
            request_sync<=0;ack_toggle<=0;load_state<=0;word_index<=0;
            read_address<=0;loading_request<=0;
            active_bank<=0;text_valid<=0;
            scene_state<=0;scene_progress<=0;scene_active<=0;scene_count<=0;
            scene_time<=0;scene_total<=0;scene_overflow<=0;rect_count<=0;
        end else begin
            request_sync<={request_sync[0],request_toggle};
            case(load_state)
                0:if(vblank_start && request_sync[1]!=ack_toggle)begin
                    loading_request<=request_sync[1];word_index<=0;
                    read_address<={~request_sync[1],11'b0};load_state<=1;
                end
                1:load_state<=2;
                2:begin
                    case(word_index)
                        0:scene_state<=read_data;
                        3:scene_progress<=read_data>1152 ? 1152:read_data;
                        4:scene_active<=read_data;
                        5:scene_count<=read_data;
                        7:rect_count<=read_data>128 ? 128:read_data[7:0];
                        8:scene_time<=read_data;
                        9:scene_total<=read_data;
                        10:scene_overflow<=read_data;
                        default:begin
                            if(word_index>=16 && word_index<24)lane_ranges[word_index-16]<=read_data;
                            if(word_index>=32)begin
                                if(!word_index[0])rect_x[(word_index-32)>>1]<=read_data;
                                else rect_y[(word_index-32)>>1]<=read_data;
                            end
                        end
                    endcase
                    if(word_index==287)begin
                        ack_toggle<=loading_request;load_state<=0;
                        active_bank<=~loading_request;text_valid<=1;
                    end
                    else begin
                        word_index<=word_index+1'b1;
                        read_address<={~loading_request,11'b0}+word_index+1'b1;
                        load_state<=1;
                    end
                end
                default:load_state<=0;
            endcase
        end
    end
endmodule
`default_nettype wire
