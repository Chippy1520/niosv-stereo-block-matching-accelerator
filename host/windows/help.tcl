puts "Tcl [info patchlevel]; try=[info commands try]; dict=[info commands dict]"
foreach cmd {master_write_from_file master_read_to_file master_read_32 master_write_32 claim_service} {puts [help $cmd]}
