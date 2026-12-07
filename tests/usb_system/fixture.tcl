# Simulation fixture: real CPU + accelerator, two host-visible BRAM ports stand in
# for JTAG and external SDRAM. These are functional tests, not physical link tests.
package require -exact qsys 22.1
create_system usb_fixture
set_project_property DEVICE_FAMILY {Cyclone IV E}
set_project_property DEVICE EP4CE115F29C7
add_instance clock clock_source
set_instance_parameter_value clock clockFrequency 50000000
add_instance cpu intel_niosv_m
add_instance sad stereo_sad_accel 1.0
foreach {k v} {K 11 LANES 32 N 3 IMG_W 640 IMG_H 480} {set_instance_parameter_value sad $k $v}
foreach {name bytes} {ram 65536 mailbox 4096 frames 4194304} {
    add_instance $name altera_avalon_onchip_memory2
    set_instance_parameter_value $name memorySize $bytes
    if {![string equal $name ram]} {
        set_instance_parameter_value $name dualPort true
        set_instance_parameter_value $name singleClockOperation true
        add_interface host_$name avalon end
        set_interface_property host_$name EXPORT_OF $name.s2
    }
    add_connection clock.clk $name.clk1
    add_connection clock.clk_reset $name.reset1
}
foreach i {cpu.clk sad.clock} {add_connection clock.clk $i}
foreach i {cpu.reset sad.reset} {add_connection clock.clk_reset $i}
proc at {m s a} {add_connection $m $s; set_connection_parameter_value $m/$s baseAddress $a}
at cpu.instruction_manager ram.s1 0
at cpu.data_manager ram.s1 0
at cpu.data_manager sad.csr 0x10000
at cpu.data_manager cpu.timer_sw_agent 0x11000
at cpu.data_manager mailbox.s1 0x20000
at cpu.data_manager frames.s1 0x08000000
at sad.memory frames.s1 0x08000000
set_instance_parameter_value cpu resetSlave ram.s1
set_instance_parameter_value cpu enableDebug true
at cpu.data_manager cpu.dm_agent 0x30000
at cpu.instruction_manager cpu.dm_agent 0x30000
add_interface clk clock sink
set_interface_property clk EXPORT_OF clock.clk_in
add_interface reset reset sink
set_interface_property reset EXPORT_OF clock.clk_in_reset
save_system usb_fixture.qsys
