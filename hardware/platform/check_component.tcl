# Run with qsys-script from a disposable generation directory (see ../README.md).
package require -exact qsys 22.1
create_system smoke
set_project_property DEVICE_FAMILY {Cyclone IV E}
set_project_property DEVICE EP4CE115F29C7
add_instance sad stereo_sad_accel 1.0
foreach {name kind role} {clock clock sink reset reset sink csr avalon slave memory avalon master} {
    add_interface $name $kind $role
    set_interface_property $name EXPORT_OF sad.$name
}
save_system smoke.qsys
