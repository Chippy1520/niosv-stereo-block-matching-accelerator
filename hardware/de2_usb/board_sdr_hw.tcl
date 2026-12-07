package require -exact qsys 16.1
set_module_property NAME board_sdr
set_module_property VERSION 1.0
set_module_property GROUP Memory
add_fileset synth QUARTUS_SYNTH ""
set_fileset_property synth TOP_LEVEL board_sdr
add_fileset_file board_sdr.sv SYSTEM_VERILOG PATH board_sdr.sv
add_interface clk clock sink
add_interface_port clk clk clk Input 1
add_interface reset reset sink
set_interface_property reset associatedClock clk
set_interface_property reset synchronousEdges BOTH
add_interface_port reset reset reset Input 1
add_interface s1 avalon end
set_interface_property s1 associatedClock clk
set_interface_property s1 associatedReset reset
set_interface_property s1 addressUnits WORDS
set_interface_property s1 maximumPendingReadTransactions 1
set_interface_property s1 isMemoryDevice true
foreach {p d w} {address Input 25 write Input 1 read Input 1 byteenable Input 4 writedata Input 32 readdata Output 32 waitrequest Output 1 readdatavalid Output 1} {add_interface_port s1 $p $p $d $w}
add_interface pins conduit end
foreach {p d w} {addr Output 13 ba Output 2 dqm Output 4 cs_n Output 1 ras_n Output 1 cas_n Output 1 we_n Output 1 cke Output 1 dq Bidir 32} {add_interface_port pins $p $p $d $w}
