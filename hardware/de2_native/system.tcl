package require -exact qsys 22.1
create_system native_system
set_project_property DEVICE_FAMILY {Cyclone IV E}
set_project_property DEVICE EP4CE115F29C7
add_instance clock clock_source
set_instance_parameter_value clock clockFrequency 50000000
add_instance cpu intel_niosv_m
set_instance_parameter_value cpu enableDebug true
set_instance_parameter_value cpu resetSlave ram.s1
foreach {name bytes} {ram 65536} {
 add_instance $name altera_avalon_onchip_memory2
 set_instance_parameter_value $name memorySize $bytes
}
if {![info exists cypress]} {set cypress 0}
add_instance dc isp1362_dc
set_instance_parameter_value dc CYPRESS $cypress
add_instance sdram board_sdr
add_instance sad stereo_sad_accel
set strips [expr {$cypress ? 1 : 3}]
set lanes [expr {$cypress ? 64 : 32}]
foreach {p v} [list N $strips K 11 IMG_W 640 IMG_H 480 LANES $lanes] {set_instance_parameter_value sad $p $v}
foreach port {cpu.clk ram.clk1 sad.clock dc.clk sdram.clk} {add_connection clock.clk $port}
foreach port {cpu.reset ram.reset1 sad.reset dc.reset sdram.reset} {add_connection clock.clk_reset $port}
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
map_at cpu.data_manager dc.s1 0x12000
foreach m {cpu.instruction_manager cpu.data_manager sad.memory} {map_at $m sdram.s1 0x08000000}
foreach {name type dir target} {clk clock sink clock.clk_in reset reset sink clock.clk_in_reset dram conduit end sdram.pins usb conduit end dc.pins} {
 add_interface $name $type $dir
 set_interface_property $name EXPORT_OF $target
}
save_system native_system.qsys
