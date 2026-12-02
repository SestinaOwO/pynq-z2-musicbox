`timescale 1ns/1ps
`default_nettype none
module musicbox_hdmi_core(
    (* X_INTERFACE_INFO="xilinx.com:signal:clock:1.0 s_axi_aclk CLK" *)
    (* X_INTERFACE_PARAMETER="XIL_INTERFACENAME s_axi_aclk, ASSOCIATED_BUSIF S_AXI, ASSOCIATED_RESET s_axi_aresetn, FREQ_HZ 100000000" *)
    input wire s_axi_aclk,
    (* X_INTERFACE_INFO="xilinx.com:signal:reset:1.0 s_axi_aresetn RST" *)
    (* X_INTERFACE_PARAMETER="XIL_INTERFACENAME s_axi_aresetn, POLARITY ACTIVE_LOW" *)
    input wire s_axi_aresetn,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI AWADDR" *)
    (* X_INTERFACE_PARAMETER="XIL_INTERFACENAME S_AXI, PROTOCOL AXI4LITE, DATA_WIDTH 32, ADDR_WIDTH 13, READ_WRITE_MODE READ_WRITE" *)
    input wire [12:0] s_axi_awaddr,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI AWPROT" *)
    input wire [2:0] s_axi_awprot,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI AWVALID" *)
    input wire s_axi_awvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI AWREADY" *)
    output wire s_axi_awready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI WDATA" *)
    input wire [31:0] s_axi_wdata,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI WSTRB" *)
    input wire [3:0] s_axi_wstrb,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI WVALID" *)
    input wire s_axi_wvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI WREADY" *)
    output wire s_axi_wready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI BRESP" *)
    output wire [1:0] s_axi_bresp,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI BVALID" *)
    output wire s_axi_bvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI BREADY" *)
    input wire s_axi_bready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI ARADDR" *)
    input wire [12:0] s_axi_araddr,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI ARPROT" *)
    input wire [2:0] s_axi_arprot,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI ARVALID" *)
    input wire s_axi_arvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI ARREADY" *)
    output wire s_axi_arready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI RDATA" *)
    output wire [31:0] s_axi_rdata,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI RRESP" *)
    output wire [1:0] s_axi_rresp,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI RVALID" *)
    output wire s_axi_rvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI RREADY" *)
    input wire s_axi_rready,
    (* X_INTERFACE_INFO="xilinx.com:signal:clock:1.0 video_ref_clk CLK" *)
    (* X_INTERFACE_PARAMETER="XIL_INTERFACENAME video_ref_clk, FREQ_HZ 125000000" *)
    input wire video_ref_clk,
    input wire btn0,hdmi_tx_hpdn,
    input wire [2:0] user_buttons,input wire [1:0] user_switches,
    output wire [3:0] led,
    output wire hdmi_tx_clk_p,hdmi_tx_clk_n,
    output wire [2:0] hdmi_tx_d_p,hdmi_tx_d_n
);
    wire input_clk,pixel_clk,serial_clk,locked;
    IBUF u_ref(.I(video_ref_clk),.O(input_clk));
    wire software_reset;
    (* ASYNC_REG="TRUE" *) reg [1:0] refresh_sync=0;
    always @(posedge input_clk)refresh_sync<={refresh_sync[0],software_reset};
    lab5_video_clocks u_clocks(.ref_clk(input_clk),.reset(software_reset),
        .pixel_clk(pixel_clk),.serial_clk(serial_clk),.ready(locked));
    lab5_video_status u_status(.ref_clk(input_clk),.clear(refresh_sync[1]),.clocks_ready(locked),
        .hpd_n(hdmi_tx_hpdn),.loss_seen(led[2]),.monitor_connected(led[3]));
    (* ASYNC_REG="TRUE" *) reg [3:0] pixel_reset_pipe=15;
    always @(posedge pixel_clk or negedge locked)begin
        if(!locked)pixel_reset_pipe<=15;
        else pixel_reset_pipe<={pixel_reset_pipe[2:0],1'b0};
    end
    (* ASYNC_REG="TRUE" *) reg [3:0] bus_reset_pipe=15;
    always @(posedge pixel_clk or negedge s_axi_aresetn)begin
        if(!s_axi_aresetn)bus_reset_pipe<=15;
        else bus_reset_pipe<={bus_reset_pipe[2:0],1'b0};
    end
    wire reset=pixel_reset_pipe[3],scene_reset=reset || bus_reset_pipe[3];
    wire hs,vs,de;wire [10:0] x;wire [9:0] y;wire [5:0] frames;
    lab5_video_pattern u_timing(.pixel_clk(pixel_clk),.reset(reset),.hsync(hs),.vsync(vs),.de(de),
        .red(),.green(),.blue(),.pixel_x(x),.pixel_y(y),.frame_count(frames));
    wire [31:0] scene_state,scene_progress,scene_active,scene_count,scene_time,scene_total,scene_overflow;
    wire [31:0] ranges[0:7],rect_x[0:127],rect_y[0:127];wire [7:0] count;
    wire [12:0] text_index;wire [7:0] text_char;
    musicbox_hdmi_regs u_regs(
        .user_controls({btn0,user_switches,user_buttons}),.software_reset(software_reset),
        .aclk(s_axi_aclk),
        .aresetn(s_axi_aresetn),
        .awaddr(s_axi_awaddr),
        .awvalid(s_axi_awvalid),
        .awready(s_axi_awready),
        .wdata(s_axi_wdata),
        .wstrb(s_axi_wstrb),
        .wvalid(s_axi_wvalid),
        .wready(s_axi_wready),
        .bresp(s_axi_bresp),
        .bvalid(s_axi_bvalid),
        .bready(s_axi_bready),
        .araddr(s_axi_araddr),
        .arvalid(s_axi_arvalid),
        .arready(s_axi_arready),
        .rdata(s_axi_rdata),
        .rresp(s_axi_rresp),
        .rvalid(s_axi_rvalid),
        .rready(s_axi_rready),
        .pixel_clk(pixel_clk),.pixel_reset(scene_reset),.vblank_start(x==0 && y==720),
        .text_index(text_index),.text_char(text_char),
        .locked(locked),.loss_seen(led[2]),.connected(led[3]),
        .scene_state(scene_state),.scene_progress(scene_progress),.scene_active(scene_active),.scene_count(scene_count),
        .scene_time(scene_time),.scene_total(scene_total),.scene_overflow(scene_overflow),
        .lane_ranges(ranges),.rect_count(count),.rect_x(rect_x),.rect_y(rect_y));
    wire [23:0] rgb;wire out_hs,out_vs,out_de;
    musicbox_hdmi_renderer u_renderer(.pixel_clk(pixel_clk),.reset(scene_reset),
        .x(x),.y(y),.hs(hs),.vs(vs),.de(de),.scene_state(scene_state),.scene_progress(scene_progress),
        .scene_active(scene_active),.scene_count(scene_count),.scene_time(scene_time),
        .scene_total(scene_total),.scene_overflow(scene_overflow),.lane_ranges(ranges),
        .rect_count(count),.rect_x(rect_x),.rect_y(rect_y),
        .text_index(text_index),.text_char(text_char),
        .out_hs(out_hs),.out_vs(out_vs),.out_de(out_de),.rgb(rgb));
    wire [9:0] symbol[0:2];
    lab5_tmds_encode u_blue(.pixel_clk(pixel_clk),.reset(reset),.data(rgb[7:0]),.de(out_de),.c0(out_hs),.c1(out_vs),.symbol(symbol[0]));
    lab5_tmds_encode u_green(.pixel_clk(pixel_clk),.reset(reset),.data(rgb[15:8]),.de(out_de),.c0(1'b0),.c1(1'b0),.symbol(symbol[1]));
    lab5_tmds_encode u_red(.pixel_clk(pixel_clk),.reset(reset),.data(rgb[23:16]),.de(out_de),.c0(1'b0),.c1(1'b0),.symbol(symbol[2]));
    wire [3:0] serial;genvar lane;
    generate for(lane=0;lane<3;lane=lane+1)begin:tx
        lab5_hdmi_serialize u_ser(.pixel_clk(pixel_clk),.serial_clk(serial_clk),.reset(reset),.symbol(symbol[lane]),.serial(serial[lane]));
        OBUFDS #(.IOSTANDARD("TMDS_33")) u_out(.I(serial[lane]),.O(hdmi_tx_d_p[lane]),.OB(hdmi_tx_d_n[lane]));
    end endgenerate
    lab5_hdmi_serialize u_clock_ser(.pixel_clk(pixel_clk),.serial_clk(serial_clk),.reset(reset),.symbol(10'b0000011111),.serial(serial[3]));
    OBUFDS #(.IOSTANDARD("TMDS_33")) u_clock_out(.I(serial[3]),.O(hdmi_tx_clk_p),.OB(hdmi_tx_clk_n));
    assign led[0]=locked;assign led[1]=frames<30 && !reset;
endmodule
`default_nettype wire
