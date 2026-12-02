# Scoped to musicbox_hdmi_rhythm_axi. Payload bank is held from commit through
# pixel-domain acknowledgement; only request/ack and monitor bits synchronize.
set_false_path -to [get_pins -hier -regexp {.*(pixel_reset_pipe|stage2_reset)_reg\[[0-3]\]/PRE}]
set_false_path -to [get_pins -hier -regexp {.*bus_reset_pipe_reg\[[0-3]\]/PRE}]
set_false_path -to [get_pins -hier -regexp {.*(ready_sync|request_sync|ack_sync)_reg\[0\]/D}]
set_false_path -to [get_pins -hier -regexp {.*hpd_sync_reg\[0\]/D}]
set_false_path -to [get_pins -hier -regexp {.*loss_seen_reg/PRE}]
set_false_path -to [get_pins -hier -regexp {.*monitor_meta_reg\[[0-2]\]/D}]
set_false_path -to [get_pins -hier -regexp {.*controls_meta_reg\[[0-5]\]/D}]
# MMCM RST has no timed data arc; only the status receiver needs a synchronizer.
set_false_path -to [get_pins -hier -regexp {.*refresh_sync_reg\[0\]/D}]
# Inferred true dual-clock RAM has registered read output in pixel domain;
# RAM content is inactive during writes and held through the explicit handshake.
