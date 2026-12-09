# Offline only. Shadow all hardware operations, even inside real System Console.
set lanes 32
if {[info exists env(SAD_FIXTURE_LANES)]} {set lanes $env(SAD_FIXTURE_LANES)}
set w $env(SAD_EXPECT_W); set h $env(SAD_EXPECT_H)
set strips [expr {$lanes==64 ? 1 : 3}]
set pitch [expr {4*(($w+3)/4)}]
set input_bytes [expr {$pitch*$h}]
set plane [expr {($input_bytes+63)&~63}]
set result_bytes [expr {4*$w*$h}]
set stride [expr {2*$plane+(($result_bytes+63)&~63)}]
set result_base [expr {$stride+2*$plane}]
set box [list 0x53414431 1 $w $h 11 $lanes $strips 0x08000000 $stride 2 7 0 7 3 0 7]
set ram [binary format x[expr {2*$stride}]]; set stage 0; set writes 0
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
    global ram writes stride result_base
    incr writes; set i [expr {$addr-0x08000000}]; set f [open $file rb]; set data [read $f]; close $f
    if {$i<$stride || $i+[string length $data]>$result_base} {error {outside input slot}}
    set ram [string replace $ram $i [expr {$i+[string length $data]-1}] $data]
}
# Independent raw-window oracle: match left window ending at (x,y) against right(x-d,y).
proc compute {} {
    global ram stride plane input_bytes result_base result_bytes w h pitch lanes
    binary scan [string range $ram $stride [expr {$stride+$input_bytes-1}]] cu* left
    binary scan [string range $ram [expr {$stride+$plane}] [expr {$stride+$plane+$input_bytes-1}]] cu* right
    set words {}; for {set y 0} {$y<$h} {incr y} {for {set x 0} {$x<$w} {incr x} {
        set word 0
        if {$x>=11+$lanes-2 && $y>=10} {
            set best 99999
            for {set d 0} {$d<$lanes} {incr d} {
                set cost 0
                for {set j 0} {$j<11} {incr j} {for {set i 0} {$i<11} {incr i} {
                    set k [expr {($y-$j)*$pitch+$x-$i}]; incr cost [expr {abs([lindex $left $k]-[lindex $right [expr {$k-$d}]])}]
                }}
                if {$cost<$best} {set best $cost; set word [expr {0x80000000|($d<<15)|$cost}]}
            }
        }; lappend words $word
    }}
    set ram [string replace $ram $result_base [expr {$result_base+$result_bytes-1}] [binary format i* $words]]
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
    global ram stage fault result_base result_bytes; set i [expr {$addr-0x08000000}]
    if {$stage!=3 || $i<$result_base || $i+$count>$result_base+$result_bytes} {error {unsafe readback}}
    if {$fault eq "short"} {incr count -1}
    set f [open $file wb]; puts -nonewline $f [string range $ram $i [expr {$i+$count-1}]]; close $f
}
source $env(SAD_BRIDGE)
