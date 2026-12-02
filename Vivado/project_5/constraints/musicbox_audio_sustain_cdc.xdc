set mbx8_sync0 [get_cells -hier -regexp {.*((request_sync|ack_sync|clip_sync)_reg\[0\]|active_meta_reg\[[0-7]\])$}]
set_false_path -to [get_pins -of_objects $mbx8_sync0 -filter {REF_PIN_NAME == D}]
set mbx8_payload [get_cells -hier -regexp {.*mailbox_(phase|voice|mask|command|gain)_reg(\[[0-9]+\])?$}]
set_max_delay -datapath_only 80.0 -from $mbx8_payload
