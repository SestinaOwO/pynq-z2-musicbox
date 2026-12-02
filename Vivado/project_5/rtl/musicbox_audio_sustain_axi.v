`timescale 1ns / 1ps
`default_nettype none

// MBX8: four-mode, gated eight-voice audio controller. V3 register addresses.
// 00 ID, 04 busy/any_active, 08 phase, 0C decay/strength, 10 command,
// 14 voice mask, 18 active mask + sticky clip at bit 8, 1C gain shift 0..3.
// Payload is held until audio-domain acknowledgement, as in v2.
module musicbox_audio_sustain_axi (
    (* X_INTERFACE_INFO="xilinx.com:signal:clock:1.0 s_axi_aclk CLK" *)
    (* X_INTERFACE_PARAMETER="XIL_INTERFACENAME s_axi_aclk, ASSOCIATED_BUSIF S_AXI, ASSOCIATED_RESET s_axi_aresetn, FREQ_HZ 100000000" *)
    input wire s_axi_aclk,
    (* X_INTERFACE_INFO="xilinx.com:signal:reset:1.0 s_axi_aresetn RST" *)
    (* X_INTERFACE_PARAMETER="XIL_INTERFACENAME s_axi_aresetn, POLARITY ACTIVE_LOW" *)
    input wire s_axi_aresetn,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI AWADDR" *)
    (* X_INTERFACE_PARAMETER="XIL_INTERFACENAME S_AXI, PROTOCOL AXI4LITE, DATA_WIDTH 32, ADDR_WIDTH 6, READ_WRITE_MODE READ_WRITE" *)
    input wire [5:0] s_axi_awaddr,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI AWPROT" *) input wire [2:0] s_axi_awprot,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI AWVALID" *) input wire s_axi_awvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI AWREADY" *) output wire s_axi_awready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI WDATA" *) input wire [31:0] s_axi_wdata,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI WSTRB" *) input wire [3:0] s_axi_wstrb,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI WVALID" *) input wire s_axi_wvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI WREADY" *) output wire s_axi_wready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI BRESP" *) output reg [1:0] s_axi_bresp,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI BVALID" *) output reg s_axi_bvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI BREADY" *) input wire s_axi_bready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI ARADDR" *) input wire [5:0] s_axi_araddr,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI ARPROT" *) input wire [2:0] s_axi_arprot,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI ARVALID" *) input wire s_axi_arvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI ARREADY" *) output wire s_axi_arready,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI RDATA" *) output reg [31:0] s_axi_rdata,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI RRESP" *) output reg [1:0] s_axi_rresp,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI RVALID" *) output reg s_axi_rvalid,
    (* X_INTERFACE_INFO="xilinx.com:interface:aximm:1.0 S_AXI RREADY" *) input wire s_axi_rready,
    (* X_INTERFACE_INFO="xilinx.com:signal:clock:1.0 audio_clk CLK" *)
    (* X_INTERFACE_PARAMETER="XIL_INTERFACENAME audio_clk, ASSOCIATED_RESET audio_resetn, FREQ_HZ 12288000" *)
    input wire audio_clk,
    (* X_INTERFACE_INFO="xilinx.com:signal:reset:1.0 audio_resetn RST" *)
    (* X_INTERFACE_PARAMETER="XIL_INTERFACENAME audio_resetn, POLARITY ACTIVE_LOW" *)
    input wire audio_resetn,
    output wire codec_bclk, codec_lrclk, codec_dacdat, codec_adr0, codec_adr1
);
    reg aw_pending, w_pending;
    reg [5:0] aw_address;
    reg [31:0] w_data;
    reg [3:0] w_strobe;
    reg [31:0] phase_config, voice_config, mask_config, gain_config;
    reg [31:0] mailbox_phase;
    reg [20:0] mailbox_voice;
    reg [7:0] mailbox_mask;
    reg [2:0] mailbox_command;
    reg [1:0] mailbox_gain;
    reg request_toggle, acknowledge_toggle;
    (* ASYNC_REG="TRUE" *) reg [1:0] ack_sync, request_sync, clip_sync;
    (* ASYNC_REG="TRUE" *) reg [7:0] active_meta, active_sync;
    reg [7:0] active_audio_q;
    wire [7:0] active_audio;
    wire clip_audio;
    wire busy = request_toggle != ack_sync[1];
    wire sample_tick;
    wire pending_audio = request_sync[1] != acknowledge_toggle;
    reg cmd_captured;
    reg [31:0] audio_phase;
    reg [20:0] audio_voice;
    reg [7:0] audio_mask;
    reg [2:0] audio_command;
    reg [1:0] audio_gain;
    wire signed [15:0] pcm;
    wire bad_mask = mask_config[31:8]!=0 || mask_config[7:0]==0;
    wire bad_trigger = phase_config==0 || voice_config[20:16]<8 || voice_config[20:16]>15;

    function [31:0] merge_bytes;
        input [31:0] previous, next_value;
        input [3:0] strobe;
        integer b;
        begin
            for (b=0;b<4;b=b+1)
                merge_bytes[b*8+:8] = strobe[b] ? next_value[b*8+:8] : previous[b*8+:8];
        end
    endfunction

    assign s_axi_awready = !aw_pending && !s_axi_bvalid;
    assign s_axi_wready = !w_pending && !s_axi_bvalid;
    assign s_axi_arready = !s_axi_rvalid;
    assign codec_adr0=0;
    assign codec_adr1=0;

    always @(posedge s_axi_aclk or negedge s_axi_aresetn) begin
        if (!s_axi_aresetn) begin
            aw_pending<=0; w_pending<=0; aw_address<=0; w_data<=0; w_strobe<=0;
            s_axi_bvalid<=0; s_axi_bresp<=0; s_axi_rvalid<=0; s_axi_rresp<=0; s_axi_rdata<=0;
            phase_config<=32'd46819719; voice_config<=32'h000dffff;
            mask_config<=1; gain_config<=0;
            mailbox_phase<=0; mailbox_voice<=0; mailbox_mask<=0; mailbox_command<=0; mailbox_gain<=0;
            request_toggle<=0; ack_sync<=0; active_meta<=0; active_sync<=0; clip_sync<=0;
        end else begin
            ack_sync<={ack_sync[0],acknowledge_toggle};
            active_meta<=active_audio_q; active_sync<=active_meta;
            clip_sync<={clip_sync[0],clip_audio};
            if (s_axi_awready && s_axi_awvalid) begin aw_pending<=1; aw_address<=s_axi_awaddr; end
            if (s_axi_wready && s_axi_wvalid) begin w_pending<=1; w_data<=s_axi_wdata; w_strobe<=s_axi_wstrb; end
            if (s_axi_bvalid && s_axi_bready) s_axi_bvalid<=0;
            if (aw_pending && w_pending && !s_axi_bvalid) begin
                aw_pending<=0; w_pending<=0; s_axi_bvalid<=1; s_axi_bresp<=0;
                case (aw_address)
                    6'h08: phase_config<=merge_bytes(phase_config,w_data,w_strobe);
                    6'h0c: voice_config<=merge_bytes(voice_config,w_data,w_strobe);
                    6'h14: mask_config<=merge_bytes(mask_config,w_data,w_strobe);
                    6'h1c: gain_config<=merge_bytes(gain_config,w_data,w_strobe);
                    6'h10: if (w_strobe[0]) begin
                        if (busy || w_data[7:0]<1 || w_data[7:0]>6 ||
                            ((w_data[7:0]==1 || w_data[7:0]==2 || w_data[7:0]==5 || w_data[7:0]==6) && bad_mask) ||
                            ((w_data[7:0]==1 || w_data[7:0]==5) && bad_trigger) ||
                            ((w_data[7:0]==1 || w_data[7:0]==4 || w_data[7:0]==5) && gain_config>3)) begin
                            s_axi_bresp<=2'b10;
                        end else begin
                            mailbox_phase<=phase_config; mailbox_voice<=voice_config[20:0];
                            mailbox_mask<=mask_config[7:0]; mailbox_gain<=gain_config[1:0];
                            mailbox_command<=w_data[2:0]; request_toggle<=~request_toggle;
                        end
                    end
                    default: s_axi_bresp<=2'b10;
                endcase
            end
            if (s_axi_rvalid && s_axi_rready) s_axi_rvalid<=0;
            if (s_axi_arready && s_axi_arvalid) begin
                s_axi_rvalid<=1; s_axi_rresp<=0;
                case (s_axi_araddr)
                    6'h00: s_axi_rdata<=32'h4d425838;
                    6'h04: s_axi_rdata<={30'd0,|active_sync,busy};
                    6'h08: s_axi_rdata<=phase_config;
                    6'h0c: s_axi_rdata<=voice_config;
                    6'h10: s_axi_rdata<=0;
                    6'h14: s_axi_rdata<=mask_config;
                    6'h18: s_axi_rdata<={23'd0,clip_sync[1],active_sync};
                    6'h1c: s_axi_rdata<=gain_config;
                    default: begin s_axi_rdata<=0; s_axi_rresp<=2'b10; end
                endcase
            end
        end
    end

    always @(posedge audio_clk or negedge audio_resetn) begin
        if (!audio_resetn) begin
            request_sync<=0; acknowledge_toggle<=0; active_audio_q<=0; cmd_captured<=0;
            audio_phase<=0; audio_voice<=0; audio_mask<=0; audio_command<=0; audio_gain<=0;
        end else begin
            request_sync<={request_sync[0],request_toggle}; active_audio_q<=active_audio;
            if (pending_audio && !cmd_captured) begin
                audio_phase<=mailbox_phase; audio_voice<=mailbox_voice;
                audio_mask<=mailbox_mask; audio_command<=mailbox_command; audio_gain<=mailbox_gain;
                cmd_captured<=1;
            end
            if (sample_tick && cmd_captured) begin
                acknowledge_toggle<=request_sync[1]; cmd_captured<=0;
            end
        end
    end

    musicbox_sustain_poly8 u_poly (
        .audio_clk(audio_clk), .audio_resetn(audio_resetn), .sample_tick(sample_tick),
        .command_valid(cmd_captured), .command(audio_command), .voice_mask(audio_mask),
        .phase_increment(audio_phase), .strength(audio_voice[15:0]), .decay_shift(audio_voice[20:16]),
        .gain_shift(audio_gain), .pcm_sample(pcm), .active_mask(active_audio), .clip_sticky(clip_audio)
    );
    i2s_tx u_i2s (
        .mclk(audio_clk), .resetn(audio_resetn), .sample_left(pcm), .sample_right(pcm),
        .sample_tick(sample_tick), .bclk(codec_bclk), .lrclk(codec_lrclk), .sdata(codec_dacdat)
    );
endmodule
`default_nettype wire
