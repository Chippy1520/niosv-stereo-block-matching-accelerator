package require -exact qsys 16.1
set_module_property NAME isp1362_dc
set_module_property VERSION 1.0
set_module_property GROUP Memory
add_parameter CYPRESS INTEGER 0
set_parameter_property CYPRESS HDL_PARAMETER true
add_fileset synth QUARTUS_SYNTH ""
set_fileset_property synth TOP_LEVEL isp1362_dc
add_fileset_file isp1362_dc.sv SYSTEM_VERILOG PATH isp1362_dc.sv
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
foreach {p d w} {address Input 2 write Input 1 read Input 1 writedata Input 32 readdata Output 32 waitrequest Output 1} {add_interface_port s1 $p $p $d $w}
add_interface pins conduit end
foreach {p d w} {attach Output 1 addr Output 2 cs_n Output 1 rd_n Output 1 wr_n Output 1 rst_n Output 1 dq Bidir 16} {add_interface_port pins $p $p $d $w}
