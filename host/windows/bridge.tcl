# One invocation, one exclusive claim. Only run mode may write.
proc event {s} {puts "SADHOST $s"; flush stdout}
proc align64 {n} {expr {($n+63)&~63}}
proc snapshot {} {
    global svc
    set fields {magic abi w h k lanes n base stride slots req slot ack state error completed}
    set vals [master_read_32 $svc 0x20000 16]
    if {[llength $vals] != 16} {error {short mailbox read}}
    set d [dict create]
    foreach f $fields v $vals {dict set d $f [expr {wide($v)&0xffffffff}]}
    return $d
}
proc compatible {d} {
    dict with d {
        global env
        set profiles {32 3 64 1}
        if {$w!=$env(SAD_EXPECT_W) || $h!=$env(SAD_EXPECT_H)} {error {geometry does not match expected firmware profile}}
        if {![dict exists $profiles $lanes] || [dict get $profiles $lanes]!=$n} {error {unsupported JTAG accelerator profile}}
        if {[info exists env(SAD_EXPECT_LANES)] && $env(SAD_EXPECT_LANES) ne "" && $lanes!=$env(SAD_EXPECT_LANES)} {error {lane count does not match requested profile}}
        if {$magic!=0x53414431 || $abi!=1 || $k!=11 || $w<$k+$lanes-1 || $h<11 || $w>4096 || $h>4096 || $slots!=2 || $base!=0x08000000 || $slot>=2 || $state ni {1 2 3 4}} {error {incompatible mailbox v1 descriptor/status}}
        set plane [align64 [expr {4*(($w+3)/4)*$h}]]
        if {$stride!=2*$plane+[align64 [expr {4*$w*$h}]] || 2*$stride>0x08000000} {error {invalid SDRAM slot bounds}}
    }
}
proc transfer {direction file address size} {
    global svc env
    set chunk $env(SAD_CHUNK)
    if {![string is integer -strict $chunk] || $chunk<4 || $chunk>1048576 || $chunk%4} {error {bad chunk size}}
    set temp [file join $env(SAD_DIR) chunk.bin]
    if {$direction eq "upload"} {
        if {[file size $file]!=$size} {error {wrong packed plane length}}
        set stream [open $file rb]
    } else {set stream [open $file wb]}
    set next 0
    try {
        for {set off 0} {$off<$size} {incr off $chunk} {
            set count [expr {min($chunk,$size-$off)}]; set ptr [expr {$address+$off}]
            if {$direction eq "upload"} {
                set data [read $stream $count]; if {[string length $data]!=$count} {error {short input}}
                set f [open $temp wb]; try {puts -nonewline $f $data} finally {close $f}
                master_write_from_file $svc $temp $ptr
            } else {
                file delete -force $temp
                master_read_to_file $svc $temp $ptr $count
                if {[file size $temp]!=$count} {error {short readback}}
                set f [open $temp rb]; try {fcopy $f $stream} finally {close $f}
            }
            set pct [expr {100*($off+$count)/$size}]
            if {$pct>=$next || $pct==100} {event "$direction [file tail $file] $pct%"; set next [expr {$pct+5}]}
        }
    } finally {close $stream}
}
proc transaction {} {
    global svc env
    set d [snapshot]; event "mailbox $d"; compatible $d
    if {$env(SAD_MODE) eq "status"} {return}
    if {$env(SAD_MODE) ni {run batch}} {error {unknown operation}}
    dict with d {}
    if {$w!=$env(SAD_W) || $h!=$env(SAD_H)} {error {image dimensions differ from firmware}}
    if {$state ni {1 3} || $error!=0 || $req!=$ack || $req!=$completed} {error {pending request or firmware fault; no upload}}
    event "lanes $lanes"
    set target [expr {1-$slot}]; set seq [expr {($req+1)&0xffffffff}]; if {!$seq} {set seq 1}
    set start [expr {$base+$target*$stride}]; set size [expr {4*(($w+3)/4)*$h}]; set plane [align64 $size]
    if {[snapshot] ne $d} {error {unstable mailbox}}
    set t [clock milliseconds]
    foreach {eye offset} [list left 0 right $plane] {transfer upload [file join $env(SAD_DIR) $eye.bin] [expr {$start+$offset}] $size}
    event "upload_ms [expr {[clock milliseconds]-$t}]"
    if {[snapshot] ne $d} {error {mailbox changed before publish}}
    master_write_32 $svc 0x2002c [list $target]
    master_write_32 $svc 0x20028 [list $seq]
    event "submitted seq=$seq slot=$target"
    set until [expr {[clock milliseconds]+int(1000*$env(SAD_TIMEOUT))}]; set last {}
    while 1 {
        set cur [snapshot]
        foreach key {magic abi w h k lanes n base stride slots} {if {[dict get $cur $key]!=[dict get $d $key]} {error {firmware descriptor changed}}}
        dict with cur {}
        if {$req!=$seq || $slot!=$target || $error || $state ni {1 2 3} || $ack ni [list $seq [dict get $d req]] || $completed ni [list $seq [dict get $d completed]]} {error "request changed or firmware fault: $cur"}
        if {$state ne $last} {event "firmware state=$state ack=$ack completed=$completed"; set last $state}
        if {$state==3 && $ack==$seq && $completed==$seq} break
        if {[clock milliseconds]>=$until} {error {completion timeout; do not retry blindly}}
        after 20
    }
    set t [clock milliseconds]; transfer download [file join $env(SAD_DIR) result.bin] [expr {$start+2*$plane}] [expr {4*$w*$h}]
    if {[snapshot] ne $cur} {error {mailbox changed during readback}}
    event "download_ms [expr {[clock milliseconds]-$t}]"; event "verified seq=$seq slot=$target"
}
proc main {} {
    global env svc
    set paths [get_service_paths master]; foreach p $paths {event "master $p"}
    if {$env(SAD_MODE) eq "list" && [llength $paths]} {return}
    if {![llength $paths]} {error {no Avalon master found; check USB-Blaster, bitstream and power}}
    set p $env(SAD_MASTER)
    if {$p eq "" && [llength $paths]==1} {set p [lindex $paths 0]}
    if {$p ni $paths} {error {select an exact master path from the list}}
    set svc [claim_service master $p ""]
    try {
        if {$env(SAD_MODE) eq "batch"} {
            set count $env(SAD_BATCH_COUNT)
            if {![string is integer -strict $count] || $count < 1 || $count > 100} {
                error {batch count must be between 1 and 100}
            }
            set work $env(SAD_DIR)
            for {set i 0} {$i < $count} {incr i} {
                set env(SAD_DIR) [file join $work [format %03d $i]]
                event "frame-start $i"
                set started [clock milliseconds]
                transaction
                event "frame-finished $i [expr {[clock milliseconds]-$started}]"
            }
        } else {
            transaction
        }
    } finally {close_service master $svc}
}
if {[catch {main} msg]} {event "ERROR $msg"} else {event OK}
