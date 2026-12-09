package require -exact qsys 22.1
create_system usb_system
set_project_property DEVICE_FAMILY {Cyclone IV E}
set_project_property DEVICE EP4CE115F29C7
add_instance clock clock_source
set_instance_parameter_value clock clockFrequency 50000000
add_instance cpu intel_niosv_m
set_instance_parameter_value cpu enableDebug true
set_instance_parameter_value cpu resetSlave ram.s1
foreach {name bytes} {ram 65536 mailbox 4096} {
 add_instance $name altera_avalon_onchip_memory2
 set_instance_parameter_value $name memorySize $bytes
}
add_instance jtag altera_jtag_avalon_master
add_instance sdram board_sdr
add_instance sad stereo_sad_accel
set lanes 64
if {[info exists ::env(SAD_JTAG_LANES)]} {set lanes $::env(SAD_JTAG_LANES)}
switch -- $lanes {
 32 {set strips 3}
 64 {set strips 1}
 default {error {SAD_JTAG_LANES must be 32 or 64}}
}
foreach {p v} [list N $strips K 11 IMG_W 640 IMG_H 480 LANES $lanes] {
 set_instance_parameter_value sad $p $v
}
foreach port {cpu.clk ram.clk1 mailbox.clk1 sad.clock jtag.clk sdram.clk} {add_connection clock.clk $port}
foreach port {cpu.reset ram.reset1 mailbox.reset1 sad.reset jtag.clk_reset sdram.reset} {add_connection clock.clk_reset $port}
proc map_at {master slave base} {
 add_connection $master $slave
 set_connection_parameter_value $master/$slave baseAddress $base
}
foreach m {cpu.data_manager cpu.instruction_manager} {
 map_at $m ram.s1 0
 map_at $m cpu.dm_agent 0x30000
}
map_at cpu.data_manager sad.csr 0x10000
map_at cpu.data_manager cpu.timer_sw_agent 0x11000
foreach m {cpu.data_manager jtag.master} {map_at $m mailbox.s1 0x20000}
foreach m {cpu.instruction_manager cpu.data_manager jtag.master sad.memory} {map_at $m sdram.s1 0x08000000}
foreach {name type dir target} {clk clock sink clock.clk_in reset reset sink clock.clk_in_reset dram conduit end sdram.pins} {
 add_interface $name $type $dir
 set_interface_property $name EXPORT_OF $target
}
save_system usb_system.qsys
