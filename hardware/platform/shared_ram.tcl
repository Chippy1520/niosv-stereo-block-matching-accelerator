# A small Nios V/m integration system; on-chip RAM is NOT external SDRAM.
package require -exact qsys 22.1
create_system shared_ram
set_project_property DEVICE_FAMILY {Cyclone IV E}
set_project_property DEVICE EP4CE115F29C7
add_instance clock clock_source
set_instance_parameter_value clock clockFrequency 50000000
add_instance cpu intel_niosv_m
add_instance ram altera_avalon_onchip_memory2
set_instance_parameter_value ram memorySize 65536
add_instance sad stereo_sad_accel 1.0
foreach {name value} {K 3 IMG_W 19 IMG_H 15 LANES 5} {
    set_instance_parameter_value sad $name $value
}
if {[info exists strip_count]} {
    set_instance_parameter_value sad N $strip_count
}
foreach port {cpu.clk ram.clk1 sad.clock} { add_connection clock.clk $port }
foreach port {cpu.reset ram.reset1 sad.reset} { add_connection clock.clk_reset $port }
proc map_at {master slave base} {
    add_connection $master $slave
    set_connection_parameter_value $master/$slave baseAddress $base
}
map_at cpu.instruction_manager ram.s1 0x0000
map_at cpu.data_manager ram.s1 0x0000
map_at sad.memory ram.s1 0x0000
map_at cpu.data_manager sad.csr 0x10000
map_at cpu.data_manager cpu.timer_sw_agent 0x11000
set_instance_parameter_value cpu resetSlave ram.s1
set_instance_parameter_value cpu enableDebug true
map_at cpu.data_manager cpu.dm_agent 0x20000
map_at cpu.instruction_manager cpu.dm_agent 0x20000
add_interface clk clock sink
set_interface_property clk EXPORT_OF clock.clk_in
add_interface reset reset sink
set_interface_property reset EXPORT_OF clock.clk_in_reset
save_system shared_ram.qsys
