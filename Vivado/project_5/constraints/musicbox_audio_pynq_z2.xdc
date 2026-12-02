# PYNQ-Z2 only. Verified against PYNQ-Z2 v1.0.xdc, Audio section.
# Add this file ONLY after all six scalar ports and codec_iic exist in the BD.
# Names below must match the external ports exactly (no automatic _0 suffix).
set_property -dict { PACKAGE_PIN U5  IOSTANDARD LVCMOS33 } [get_ports codec_mclk]
set_property -dict { PACKAGE_PIN R18 IOSTANDARD LVCMOS33 } [get_ports codec_bclk]
set_property -dict { PACKAGE_PIN T17 IOSTANDARD LVCMOS33 } [get_ports codec_lrclk]
set_property -dict { PACKAGE_PIN G18 IOSTANDARD LVCMOS33 } [get_ports codec_dacdat]
set_property -dict { PACKAGE_PIN M17 IOSTANDARD LVCMOS33 } [get_ports codec_adr0]
set_property -dict { PACKAGE_PIN M18 IOSTANDARD LVCMOS33 } [get_ports codec_adr1]
set_property -dict { PACKAGE_PIN T9  IOSTANDARD LVCMOS33 } [get_ports codec_iic_sda_io]
set_property -dict { PACKAGE_PIN U9  IOSTANDARD LVCMOS33 } [get_ports codec_iic_scl_io]

# MCLK is derived from the Clocking Wizard; do not invent an external input clock.
# codec DOUT (F17) is unused because this bring-up design is playback only.
