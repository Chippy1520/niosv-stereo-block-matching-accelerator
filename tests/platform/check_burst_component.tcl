# Run qsys-script in a disposable directory, with hardware/platform and the
# default IP catalog ($) on --search-path. Then run qsys-generate on the
# resulting .qsys file with --synthesis=VERILOG and the same search path.
# Export both managers intact; no RAM model that fakes write completion.
package require -exact qsys 22.1
create_system burst_component_smoke
set_project_property DEVICE_FAMILY {Cyclone IV E}
set_project_property DEVICE EP4CE115F29C7
add_instance sad stereo_sad_burst 1.0
foreach {name kind role} {clock clock sink reset reset sink csr avalon slave rd avalon master wr avalon master} {
    add_interface $name $kind $role
    set_interface_property $name EXPORT_OF sad.$name
}
save_system burst_component_smoke.qsys
