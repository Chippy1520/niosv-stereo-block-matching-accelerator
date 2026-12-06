# Run after generation: quartus_sh -t check_map.tcl smoke (or shared_ram).
package require ::quartus::project
package require ::quartus::flow
set top [lindex $argv 0]
if {$top eq ""} {set top smoke}
project_new ${top}_map -overwrite
set_global_assignment -name FAMILY "Cyclone IV E"
set_global_assignment -name DEVICE EP4CE115F29C7
set_global_assignment -name TOP_LEVEL_ENTITY $top
set_global_assignment -name QIP_FILE $top/synthesis/$top.qip
export_assignments
execute_module -tool map
project_close
