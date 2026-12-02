//Copyright 1986-2022 Xilinx, Inc. All Rights Reserved.
//Copyright 2022-2025 Advanced Micro Devices, Inc. All Rights Reserved.
//--------------------------------------------------------------------------------
//Tool Version: Vivado v.2025.2 (win64) Build 6299465 Fri Nov 14 19:35:11 GMT 2025
//Date        : Sun Nov 29 18:02:20 2026
//Host        : Seyanto running 64-bit major release  (build 9200)
//Command     : generate_target design_1_wrapper.bd
//Design      : design_1_wrapper
//Purpose     : IP block netlist
//--------------------------------------------------------------------------------
`timescale 1 ps / 1 ps

module design_1_wrapper
   (DDR_addr,
    DDR_ba,
    DDR_cas_n,
    DDR_ck_n,
    DDR_ck_p,
    DDR_cke,
    DDR_cs_n,
    DDR_dm,
    DDR_dq,
    DDR_dqs_n,
    DDR_dqs_p,
    DDR_odt,
    DDR_ras_n,
    DDR_reset_n,
    DDR_we_n,
    FIXED_IO_ddr_vrn,
    FIXED_IO_ddr_vrp,
    FIXED_IO_mio,
    FIXED_IO_ps_clk,
    FIXED_IO_ps_porb,
    FIXED_IO_ps_srstb,
    btn0,
    codec_adr0,
    codec_adr1,
    codec_bclk,
    codec_dacdat,
    codec_iic_scl_io,
    codec_iic_sda_io,
    codec_lrclk,
    codec_mclk,
    hdmi_tx_clk_n,
    hdmi_tx_clk_p,
    hdmi_tx_d_n,
    hdmi_tx_d_p,
    hdmi_tx_hpdn,
    led,
    user_buttons,
    user_switches,
    video_ref_clk);
  inout [14:0]DDR_addr;
  inout [2:0]DDR_ba;
  inout DDR_cas_n;
  inout DDR_ck_n;
  inout DDR_ck_p;
  inout DDR_cke;
  inout DDR_cs_n;
  inout [3:0]DDR_dm;
  inout [31:0]DDR_dq;
  inout [3:0]DDR_dqs_n;
  inout [3:0]DDR_dqs_p;
  inout DDR_odt;
  inout DDR_ras_n;
  inout DDR_reset_n;
  inout DDR_we_n;
  inout FIXED_IO_ddr_vrn;
  inout FIXED_IO_ddr_vrp;
  inout [53:0]FIXED_IO_mio;
  inout FIXED_IO_ps_clk;
  inout FIXED_IO_ps_porb;
  inout FIXED_IO_ps_srstb;
  input btn0;
  output codec_adr0;
  output codec_adr1;
  output codec_bclk;
  output codec_dacdat;
  inout codec_iic_scl_io;
  inout codec_iic_sda_io;
  output codec_lrclk;
  output codec_mclk;
  output hdmi_tx_clk_n;
  output hdmi_tx_clk_p;
  output [2:0]hdmi_tx_d_n;
  output [2:0]hdmi_tx_d_p;
  input hdmi_tx_hpdn;
  output [3:0]led;
  input [2:0]user_buttons;
  input [1:0]user_switches;
  input video_ref_clk;

  wire [14:0]DDR_addr;
  wire [2:0]DDR_ba;
  wire DDR_cas_n;
  wire DDR_ck_n;
  wire DDR_ck_p;
  wire DDR_cke;
  wire DDR_cs_n;
  wire [3:0]DDR_dm;
  wire [31:0]DDR_dq;
  wire [3:0]DDR_dqs_n;
  wire [3:0]DDR_dqs_p;
  wire DDR_odt;
  wire DDR_ras_n;
  wire DDR_reset_n;
  wire DDR_we_n;
  wire FIXED_IO_ddr_vrn;
  wire FIXED_IO_ddr_vrp;
  wire [53:0]FIXED_IO_mio;
  wire FIXED_IO_ps_clk;
  wire FIXED_IO_ps_porb;
  wire FIXED_IO_ps_srstb;
  wire btn0;
  wire codec_adr0;
  wire codec_adr1;
  wire codec_bclk;
  wire codec_dacdat;
  wire codec_iic_scl_i;
  wire codec_iic_scl_io;
  wire codec_iic_scl_o;
  wire codec_iic_scl_t;
  wire codec_iic_sda_i;
  wire codec_iic_sda_io;
  wire codec_iic_sda_o;
  wire codec_iic_sda_t;
  wire codec_lrclk;
  wire codec_mclk;
  wire hdmi_tx_clk_n;
  wire hdmi_tx_clk_p;
  wire [2:0]hdmi_tx_d_n;
  wire [2:0]hdmi_tx_d_p;
  wire hdmi_tx_hpdn;
  wire [3:0]led;
  wire [2:0]user_buttons;
  wire [1:0]user_switches;
  wire video_ref_clk;

  IOBUF codec_iic_scl_iobuf
       (.I(codec_iic_scl_o),
        .IO(codec_iic_scl_io),
        .O(codec_iic_scl_i),
        .T(codec_iic_scl_t));
  IOBUF codec_iic_sda_iobuf
       (.I(codec_iic_sda_o),
        .IO(codec_iic_sda_io),
        .O(codec_iic_sda_i),
        .T(codec_iic_sda_t));
  design_1 design_1_i
       (.DDR_addr(DDR_addr),
        .DDR_ba(DDR_ba),
        .DDR_cas_n(DDR_cas_n),
        .DDR_ck_n(DDR_ck_n),
        .DDR_ck_p(DDR_ck_p),
        .DDR_cke(DDR_cke),
        .DDR_cs_n(DDR_cs_n),
        .DDR_dm(DDR_dm),
        .DDR_dq(DDR_dq),
        .DDR_dqs_n(DDR_dqs_n),
        .DDR_dqs_p(DDR_dqs_p),
        .DDR_odt(DDR_odt),
        .DDR_ras_n(DDR_ras_n),
        .DDR_reset_n(DDR_reset_n),
        .DDR_we_n(DDR_we_n),
        .FIXED_IO_ddr_vrn(FIXED_IO_ddr_vrn),
        .FIXED_IO_ddr_vrp(FIXED_IO_ddr_vrp),
        .FIXED_IO_mio(FIXED_IO_mio),
        .FIXED_IO_ps_clk(FIXED_IO_ps_clk),
        .FIXED_IO_ps_porb(FIXED_IO_ps_porb),
        .FIXED_IO_ps_srstb(FIXED_IO_ps_srstb),
        .btn0(btn0),
        .codec_adr0(codec_adr0),
        .codec_adr1(codec_adr1),
        .codec_bclk(codec_bclk),
        .codec_dacdat(codec_dacdat),
        .codec_iic_scl_i(codec_iic_scl_i),
        .codec_iic_scl_o(codec_iic_scl_o),
        .codec_iic_scl_t(codec_iic_scl_t),
        .codec_iic_sda_i(codec_iic_sda_i),
        .codec_iic_sda_o(codec_iic_sda_o),
        .codec_iic_sda_t(codec_iic_sda_t),
        .codec_lrclk(codec_lrclk),
        .codec_mclk(codec_mclk),
        .hdmi_tx_clk_n(hdmi_tx_clk_n),
        .hdmi_tx_clk_p(hdmi_tx_clk_p),
        .hdmi_tx_d_n(hdmi_tx_d_n),
        .hdmi_tx_d_p(hdmi_tx_d_p),
        .hdmi_tx_hpdn(hdmi_tx_hpdn),
        .led(led),
        .user_buttons(user_buttons),
        .user_switches(user_switches),
        .video_ref_clk(video_ref_clk));
endmodule
