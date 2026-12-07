# Offline only. Shadow all hardware operations, even inside real System Console.
set box {0x53414431 1 47 14 11 32 3 0x08000000 4096 2 7 0 7 3 0 7}
set ram [binary format x8192]; set stage 0; set writes 0
set fault {}; if {[info exists env(SAD_TEST_FAULT)]} {set fault $env(SAD_TEST_FAULT)}
switch $fault {
    pending {lset box 10 8}
    busy {lset box 13 2}
    abi {lset box 1 2}
    stride {lset box 8 8192}
}
proc get_service_paths {type} {global fault; if {$fault eq "absent"} {return {}}; if {$fault eq "multiple"} {return {mock/0 mock/1}}; return mock/0}
proc claim_service {type path group} {return claimed}
proc close_service {type path} {global writes; puts "SADHOST mock_writes $writes"}
proc master_read_32 {p addr count} {
    global box stage fault
    if {$addr!=0x20000 || $count!=16} {error {bad mailbox read}}
    if {$stage==1} {lset box 12 [lindex $box 10]; lset box 13 2; set stage 2} elseif {$stage==2 && $fault ne "stall"} {
        lset box 13 3; lset box 15 [lindex $box 10]; set stage 3
        if {$fault eq "stale"} {lset box 15 3}
    }
    return $box
}
proc master_write_from_file {p file addr} {
    global ram writes
    incr writes; set i [expr {$addr-0x08000000}]; set f [open $file rb]; set data [read $f]; close $f
    if {$i<4096 || $i+[string length $data]>4096+1408} {error {outside input slot}}
    set ram [string replace $ram $i [expr {$i+[string length $data]-1}] $data]
}
# Independent raw-window oracle: match left window ending at (x,y) against right(x-d,y).
proc compute {} {
    global ram
    binary scan [string range $ram 4096 4767] cu* left; binary scan [string range $ram 4800 5471] cu* right
    set words {}; for {set y 0} {$y<14} {incr y} {for {set x 0} {$x<47} {incr x} {
        set word 0
        if {$x>=41 && $y>=10} {
            set best 99999
            for {set d 0} {$d<32} {incr d} {
                set cost 0
                for {set j 0} {$j<11} {incr j} {for {set i 0} {$i<11} {incr i} {
                    set k [expr {($y-$j)*48+$x-$i}]; incr cost [expr {abs([lindex $left $k]-[lindex $right [expr {$k-$d}]])}]
                }}
                if {$cost<$best} {set best $cost; set word [expr {0x80000000|($d<<15)|$cost}]}
            }
        }; lappend words $word
    }}
    set ram [string replace $ram 5504 8135 [binary format i* $words]]
}
proc master_write_32 {p addr words} {
    global box stage writes; incr writes
    switch [expr {$addr+0}] {
        131116 {if {$words!=1} {error {wrong slot}}; lset box 11 $words}
        131112 {if {[lindex $box 11]!=1 || $words!=8} {error {bad publish order or sequence}}; compute; lset box 10 $words; set stage 1}
        default {error {illegal CSR write}}
    }
}
proc master_read_to_file {p file addr count} {
    global ram stage fault; set i [expr {$addr-0x08000000}]
    if {$stage!=3 || $i<5504 || $i+$count>8136} {error {unsafe readback}}
    if {$fault eq "short"} {incr count -1}
    set f [open $file wb]; puts -nonewline $f [string range $ram $i [expr {$i+$count-1}]]; close $f
}
source $env(SAD_BRIDGE)
