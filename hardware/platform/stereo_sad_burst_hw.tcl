package require -exact qsys 16.1
set_module_property NAME stereo_sad_burst
set_module_property VERSION 1.0
set_module_property DISPLAY_NAME "Stereo SAD accelerator (split burst masters)"
set_module_property GROUP "Image processing"

foreach type {QUARTUS_SYNTH SIM_VERILOG} {
    add_fileset $type $type ""
    set_fileset_property $type TOP_LEVEL stereo_sad_burst_pd
    add_fileset_file stereo_sad_burst_pd.sv SYSTEM_VERILOG PATH stereo_sad_burst_pd.sv TOP_LEVEL_FILE
    foreach mod {row_word_bank packed_circular_row_buffer left_column_delay right_column_shift stereo_frontend column_sad column_sum_buffer sad_engine comparator_tree sad_search_backend stereo_sad_datapath stereo_sad_burst} {
        add_fileset_file $mod.sv SYSTEM_VERILOG PATH ../../rtl/$mod.sv
    }
}
foreach {param default} {K 11 IMG_W 640 IMG_H 480 LANES 32} {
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
add_interface rd avalon start
add_interface wr avalon start
foreach iface {csr rd wr} {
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
foreach iface {rd wr} {
    set_interface_property $iface addressUnits SYMBOLS
    set_interface_property $iface burstcountUnits WORDS
    add_interface_port $iface ${iface}_address address Output 32
    add_interface_port $iface ${iface}_burstcount burstcount Output 4
    add_interface_port $iface ${iface}_waitrequest waitrequest Input 1
}
set_interface_property rd maximumPendingReadTransactions 1
add_interface_port rd rd_read read Output 1
add_interface_port rd rd_readdatavalid readdatavalid Input 1
add_interface_port rd rd_readdata readdata Input 32

# Non-posted writes: one completion per burst, not one per accepted beat.
set_interface_property wr constantBurstBehavior true
set_interface_property wr maximumPendingWriteTransactions 1
add_interface_port wr wr_write write Output 1
add_interface_port wr wr_writedata writedata Output 32
add_interface_port wr wr_writeresponsevalid writeresponsevalid Input 1
add_interface_port wr wr_response response Input 2
