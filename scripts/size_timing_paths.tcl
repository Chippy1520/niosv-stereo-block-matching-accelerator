# Run in the copied project directory after successful fit, not post-map.
project_open row_memory
create_timing_netlist
read_sdc
set groups [dict create global {}]
foreach {group pattern} {
    front_row {*stereo_frontend:*}
    absolute_diffs {*column_sad:*difference_reg*}
    vertical_tree {*column_sad:*sum_reg*}
    window_sum {*column_sum_buffer:*}
    comparator {*comparator_tree:*}
} {
    dict set groups $group [get_keepers $pattern]
}
# Include the strip wrapper/arbiter and core CSRs, address and result registers.
dict set groups writeback_control_arbiter [remove_from_collection [get_keepers *] [get_keepers {*stereo_sad_datapath:*}]]
set fd [open paths.tmp w]
puts $fd [join {corner stage check relationship_ns slack_ns data_delay_ns from to} \t]
foreach_in_collection op [get_available_operating_conditions] {
    set_operating_conditions $op
    update_timing_netlist
    set corner [get_operating_conditions_info $op -display_name]
    dict for {group ends} $groups {
        set opts {}
        if {$group ne "global"} {
            if {![get_collection_size $ends]} {error "No keepers: $group"}
            set opts [list -to $ends]
        }
        foreach check {setup hold} {
            set paths [get_timing_paths -$check -from_clock clk -to_clock clk {*}$opts -npaths 1]
            if {![get_collection_size $paths]} {error "No constrained $check path: $group"}
            foreach_in_collection p $paths {
                puts $fd [join [list $corner $group $check [get_path_info $p -clock_relationship] [get_path_info $p -slack] [get_path_info $p -data_delay] [get_node_info -name [get_path_info $p -from]] [get_node_info -name [get_path_info $p -to]]] \t]
            }
        }
    }
    flush $fd
}
close $fd
delete_timing_netlist
project_close -dont_export_assignments
file rename -force paths.tmp paths.tsv
