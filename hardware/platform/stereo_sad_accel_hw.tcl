package require -exact qsys 16.1
set_module_property NAME stereo_sad_accel
set_module_property VERSION 1.0
set_module_property DISPLAY_NAME "Stereo SAD accelerator"
set_module_property GROUP "Image processing"

foreach type {QUARTUS_SYNTH SIM_VERILOG} {
    add_fileset $type $type ""
    set_fileset_property $type TOP_LEVEL stereo_sad_strips
    foreach mod {row_word_bank packed_circular_row_buffer left_column_delay right_column_shift stereo_frontend column_sad column_sum_buffer sad_engine comparator_tree sad_search_backend stereo_sad_datapath stereo_sad_accel stereo_sad_strips} {
        add_fileset_file $mod.sv SYSTEM_VERILOG PATH ../../rtl/$mod.sv
    }
}
foreach {param default} {K 11 IMG_W 640 IMG_H 480 LANES 32 N 1} {
    add_parameter $param INTEGER $default
    set_parameter_property $param HDL_PARAMETER true
}

add_interface clock clock end
add_interface_port clock clk clk Input 1
add_interface reset reset end
set_interface_property reset associatedClock clock
set_interface_property reset synchronousEdges BOTH
add_interface_port reset rst_n reset_n Input 1

add_interface csr avalon end
add_interface memory avalon start
foreach iface {csr memory} {
    set_interface_property $iface associatedClock clock
    set_interface_property $iface associatedReset reset
}
set_interface_property csr addressUnits WORDS
set_interface_property csr readLatency 0
set_interface_property csr readWaitTime 0
set_interface_property csr writeWaitTime 0
foreach {role dir width} {address Input 3 read Input 1 write Input 1 writedata Input 32 readdata Output 32} {
    add_interface_port csr csr_$role $role $dir $width
}
set_interface_property memory addressUnits SYMBOLS
set_interface_property memory maximumPendingReadTransactions 1
foreach {role dir width} {address Output 32 read Output 1 write Output 1 writedata Output 32 waitrequest Input 1 readdata Input 32 readdatavalid Input 1} {
    add_interface_port memory avm_$role $role $dir $width
}
