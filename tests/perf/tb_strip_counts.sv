`timescale 1ns/1ps
module tb_strip_counts #(parameter integer K=11, IMG_W=640, IMG_H=480, LANES=32, N=1);
    localparam integer WORDS=(IMG_W+3)/4, INPUT_WORDS=WORDS*IMG_H, PIXELS=IMG_W*IMG_H;
    localparam integer X0=K+LANES-2, Y0=K-1, VH=IMG_H-Y0;
    localparam integer E=(IMG_W<=X0 || VH<=0) ? 0 : (N<VH ? N : VH);
    localparam integer OUTPUTS=E ? (IMG_W-X0)*VH : 0;
    localparam [31:0] LB='h1000, RB=LB+4*INPUT_WORDS+64, OB=RB+4*INPUT_WORDS+64;
    localparam longint WATCHDOG=1024+64'd1*(PIXELS+E*Y0*IMG_W)*(64+K+LANES);
    reg clk=0, rst_n=0;
    always #10 clk=~clk;
    reg csr_write=0, csr_read=0;
    reg [2:0] csr_address=0;
    reg [31:0] csr_writedata=0, avm_readdata;
    reg avm_waitrequest=0, avm_readdatavalid=0;
    wire [31:0] csr_readdata, avm_address, avm_writedata;
    wire avm_read, avm_write;
    stereo_sad_strips #(.K(K),.IMG_W(IMG_W),.IMG_H(IMG_H),.LANES(LANES),.N(N)) dut (.*);

    reg [31:0] left_mem[INPUT_WORDS], right_mem[INPUT_WORDS], expected[PIXELS];
    int left_hits[INPUT_WORDS], right_hits[INPUT_WORDS], needed[IMG_H];
    bit written[PIXELS];
    function automatic bit border(input integer p);
        return p%IMG_W<X0 || p/IMG_W<Y0;
    endfunction
    task automatic set_base(input [2:0] addr,input [31:0] value);
        csr_address=addr; csr_write=1; csr_read=0; csr_writedata=value;
        @(negedge clk);
    endtask

    integer profile, p, reads=0, writes=0, responses=0;
    longint cycles=0, first_write=-1, last_write=-1, due=-1;
    longint read_stalls=0, write_stalls=0, response_waits=0;
    reg [31:0] reply, held_addr, held_data;
    reg held_read, held_write;
    bit stalled=0;

    initial begin
        if (!$value$plusargs("PROFILE=%d",profile) || !(profile inside {0,1})) $fatal(1,"Require +PROFILE=0 or 1");
        $readmemh("left.hex",left_mem); $readmemh("right.hex",right_mem); $readmemh("expected.hex",expected);
        // Relative valid-output rows [lo,hi) consume absolute input rows [lo,hi+Y0).
        for (int i=0;i<E;i++)
            for (int y=i*VH/(E ? E : 1);y<(i+1)*VH/(E ? E : 1)+Y0;y++) needed[y]++;
        for (p=0;p<PIXELS;p++)
            if (border(p) ? expected[p]!==32'hdeadbeef : expected[p][31]!==1'b1)
                $fatal(1,"Invalid oracle at pixel %0d",p);
        repeat (4) @(negedge clk);
        rst_n=1;
        set_base(1,LB); set_base(2,RB); set_base(3,OB);
        csr_address=0; csr_write=0; csr_read=1; #1;
        if (csr_readdata[2:0]!==0) $fatal(1,"Not idle before START");
        @(negedge clk);
        csr_write=1; csr_read=0; csr_writedata=1;
        forever begin
            // Same absolute edge labels as tb_frame_counts (START=0, cycles=DONE edge).
            avm_waitrequest=(profile==1 && (cycles%7<2 || cycles%11==4));
            avm_readdatavalid=(due==cycles);
            avm_readdata=avm_readdatavalid ? reply : 32'bx;
            @(posedge clk);
            if ($isunknown({avm_read,avm_write}) || (avm_read && avm_write)) $fatal(1,"Invalid command at %0d",cycles);
            if (stalled && ({avm_read,avm_write,avm_address}!=={held_read,held_write,held_addr} ||
                            (held_write && avm_writedata!==held_data))) $fatal(1,"Stalled command changed at %0d",cycles);
            stalled=(avm_read || avm_write) && avm_waitrequest;
            held_read=avm_read; held_write=avm_write; held_addr=avm_address; held_data=avm_writedata;
            if ((avm_read || avm_write) && ($isunknown(avm_address) || avm_address[1:0]!=0))
                $fatal(1,"Invalid address %h",avm_address);
            if (avm_readdatavalid) begin responses++; due=-1; end
            if (due>=0 && !avm_read && !avm_write) response_waits++;
            if (avm_read && avm_waitrequest) read_stalls++;
            if (avm_write && avm_waitrequest) write_stalls++;
            if (avm_read && !avm_waitrequest) begin
                if (due>=0) $fatal(1,"Multiple outstanding reads at edge %0d",cycles);
                if (avm_address>=LB && avm_address<LB+4*INPUT_WORDS) begin
                    p=(avm_address-LB)/4; left_hits[p]++; reply=left_mem[p];
                end else if (avm_address>=RB && avm_address<RB+4*INPUT_WORDS) begin
                    p=(avm_address-RB)/4; right_hits[p]++; reply=right_mem[p];
                end else $fatal(1,"Out-of-range read %h",avm_address);
                reads++; due=cycles+(profile==0 ? 1 : 3);
            end
            if (avm_write && !avm_waitrequest) begin
                if (avm_address<OB || avm_address>=OB+4*PIXELS) $fatal(1,"Out-of-range write %h",avm_address);
                p=(avm_address-OB)/4;
                if (border(p) || written[p]) $fatal(1,"Border/duplicate write at pixel %0d",p);
                if (avm_writedata!==expected[p]) $fatal(1,"pixel %0d got %h expected %h at edge %0d",p,avm_writedata,expected[p],cycles);
                written[p]=1; writes++;
                if (first_write<0) first_write=cycles;
                last_write=cycles;
            end
            @(negedge clk);
            csr_write=0; csr_read=1; #1;
            if (csr_readdata[2:0]===3'b010) begin
                if (stalled || due>=0 || responses!=reads || writes!=OUTPUTS || avm_read || avm_write)
                    $fatal(1,"Incomplete DONE: reads=%0d responses=%0d writes=%0d/%0d",reads,responses,writes,OUTPUTS);
                for (p=0;p<INPUT_WORDS;p++)
                    if (left_hits[p]!=needed[p/WORDS] || right_hits[p]!=needed[p/WORDS])
                        $fatal(1,"Input word %0d read left=%0d right=%0d expected=%0d each",p,left_hits[p],right_hits[p],needed[p/WORDS]);
                for (p=0;p<PIXELS;p++)
                    if (written[p]==border(p)) $fatal(1,"Coverage mismatch at pixel %0d",p);
                $display("STRIP_COUNTS k=%0d img_w=%0d img_h=%0d lanes=%0d n=%0d effective_n=%0d profile=%0d cycles=%0d reads=%0d writes=%0d responses=%0d read_stalls=%0d write_stalls=%0d response_waits=%0d first_write=%0d last_write=%0d",K,IMG_W,IMG_H,LANES,N,E,profile,cycles,reads,writes,responses,read_stalls,write_stalls,response_waits,first_write,last_write);
                $finish;
            end else if (csr_readdata[2:0]!==3'b001) $fatal(1,"Bad status %h at edge %0d",csr_readdata,cycles);
            if (cycles>=WATCHDOG) $fatal(1,"Watchdog: edge %0d reads=%0d writes=%0d",cycles,reads,writes);
            cycles++;
        end
    end
endmodule
