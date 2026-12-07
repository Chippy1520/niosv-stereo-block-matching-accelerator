`timescale 1ns/1ps
module tb_frame_counts #(
    parameter integer K=11, IMG_W=640, IMG_H=480, LANES=32
);
    localparam integer INPUT_WORDS=((IMG_W+3)/4)*IMG_H, PIXELS=IMG_W*IMG_H;
    localparam integer X0=K+LANES-2, Y0=K-1;
    localparam integer OUTPUTS=(IMG_W>X0 && IMG_H>Y0) ? (IMG_W-X0)*(IMG_H-Y0) : 0;
    localparam integer READS=OUTPUTS ? 2*INPUT_WORDS : 0;
    localparam [31:0] LB='h1000, RB=LB+4*INPUT_WORDS+64, OB=RB+4*INPUT_WORDS+64;
    localparam [31:0] SENTINEL=32'hdeadbeef;
    localparam longint WATCHDOG=1024+64'd1*PIXELS*(64+K+LANES);

    reg clk=0, rst_n=0;
    always #10 clk=~clk;
    reg csr_write=0, csr_read=0;
    reg [2:0] csr_address=0;
    reg [31:0] csr_writedata=0, avm_readdata='x;
    reg avm_waitrequest=0, avm_readdatavalid=0;
    wire [31:0] csr_readdata, avm_address, avm_writedata;
    wire avm_read, avm_write;
    stereo_sad_accel #(.K(K),.IMG_W(IMG_W),.IMG_H(IMG_H),.LANES(LANES)) dut (.*);

    reg [31:0] left_mem[0:INPUT_WORDS-1], right_mem[0:INPUT_WORDS-1];
    reg [31:0] expected[0:PIXELS-1], result[0:PIXELS-1];
    bit left_seen[0:INPUT_WORDS-1], right_seen[0:INPUT_WORDS-1], written[0:PIXELS-1];
    function automatic bit border(input integer p);
        border=(p%IMG_W<X0 || p/IMG_W<Y0);
    endfunction

    // Enter and return on falling edges. The CSR agent has no waitrequest.
    task automatic set_base(input [2:0] addr,input [31:0] value);
        csr_address=addr; csr_write=1; csr_read=0; csr_writedata=value;
        @(negedge clk);
    endtask

    string left_path,right_path,expected_path,dump_path,trace_path;
    integer trace_fd=0;
    integer profile=0, p, reads=0, writes=0, responses=0;
    longint cycles=0, first_write=-1, last_write=-1, due=-1;
    longint read_stalls=0, write_stalls=0, response_waits=0;
    reg [31:0] reply, held_addr, held_data;
    reg held_read, held_write;
    bit stalled=0;

    `include "stage_probe.svh"

    initial begin
        if (!$value$plusargs("LEFT=%s",left_path) || !$value$plusargs("RIGHT=%s",right_path) ||
            !$value$plusargs("EXPECTED=%s",expected_path)) $fatal(1,"Require +LEFT, +RIGHT and +EXPECTED hex paths");
        if ($test$plusargs("PROFILE") && !$value$plusargs("PROFILE=%d",profile)) $fatal(1,"Invalid PROFILE");
        if (profile!==0 && profile!==1) $fatal(1,"Unsupported PROFILE=%0d",profile);
        if ($value$plusargs("TRACE=%s",trace_path)) begin
            trace_fd=$fopen(trace_path,"w");
            if (!trace_fd) $fatal(1,"Cannot open write trace");
        end
        $readmemh(left_path,left_mem); $readmemh(right_path,right_mem); $readmemh(expected_path,expected);
        for (p=0;p<INPUT_WORDS;p=p+1)
            if ((^left_mem[p])===1'bx || (^right_mem[p])===1'bx) $fatal(1,"Missing/unknown input word %0d",p);
        for (p=0;p<PIXELS;p=p+1) begin
            if ((^expected[p])===1'bx || (border(p) && expected[p]!=SENTINEL))
                $fatal(1,"Invalid expected word [%0d]=%h",p,expected[p]);
            result[p]=SENTINEL;
        end

        repeat (4) @(negedge clk);
        rst_n=1;
        set_base(1,LB); set_base(2,RB); set_base(3,OB);
        csr_address=0; csr_write=0; csr_read=1; #1;
        if (csr_readdata[2:0]!==0) $fatal(1,"Not idle before START");
        @(negedge clk);
        csr_write=1; csr_read=0; csr_writedata=1;
        forever begin
            // cycles labels the upcoming rising edge. Accept at n, respond at n+1 or n+3.
            avm_waitrequest=(profile==1 && (cycles%7<2 || cycles%11==4));
            avm_readdatavalid=(due==cycles);
            avm_readdata=avm_readdatavalid ? reply : 32'bx;
            @(posedge clk);
            sample_stage_edge();
            if ((^{avm_read,avm_write})===1'bx || (avm_read && avm_write)) $fatal(1,"Invalid bus command");
            if (stalled && ({avm_read,avm_write,avm_address}!=={held_read,held_write,held_addr} ||
                            (held_write && avm_writedata!==held_data))) $fatal(1,"Command changed during stall");
            stalled=(avm_read || avm_write) && avm_waitrequest;
            held_read=avm_read; held_write=avm_write; held_addr=avm_address; held_data=avm_writedata;
            if ((avm_read || avm_write) && ((^avm_address)===1'bx || avm_address[1:0]!=0))
                $fatal(1,"Invalid bus address %h",avm_address);
            if (avm_readdatavalid) begin responses=responses+1; due=-1; end
            // Only count otherwise idle edges strictly between acceptance and response.
            if (due>=0 && !avm_read && !avm_write) response_waits=response_waits+1;
            if (avm_read && avm_waitrequest) read_stalls=read_stalls+1;
            if (avm_write && avm_waitrequest) write_stalls=write_stalls+1;
            if (avm_read && !avm_waitrequest) begin
                if (due>=0) $fatal(1,"Multiple outstanding reads");
                if (avm_address>=LB && avm_address<LB+4*INPUT_WORDS) begin
                    p=(avm_address-LB)/4;
                    if (left_seen[p]) $fatal(1,"Duplicate left read %0d",p);
                    left_seen[p]=1; reply=left_mem[p];
                end else if (avm_address>=RB && avm_address<RB+4*INPUT_WORDS) begin
                    p=(avm_address-RB)/4;
                    if (right_seen[p]) $fatal(1,"Duplicate right read %0d",p);
                    right_seen[p]=1; reply=right_mem[p];
                end else $fatal(1,"Out-of-range read %h",avm_address);
                reads=reads+1; due=cycles+(profile==0 ? 1 : 3);
            end
            if (avm_write && !avm_waitrequest) begin
                if (avm_address<OB || avm_address>=OB+4*PIXELS) $fatal(1,"Out-of-range write %h",avm_address);
                p=(avm_address-OB)/4;
                if (trace_fd) $fdisplay(trace_fd,"%0d %0d %08h",cycles,p,avm_writedata);
                if (border(p) || written[p]) $fatal(1,"Border/duplicate write at pixel %0d",p);
                if (avm_writedata!==expected[p]) $fatal(1,"pixel %0d got %h expected %h at edge %0d",p,avm_writedata,expected[p],cycles);
                result[p]=avm_writedata; written[p]=1; writes=writes+1;
                if (first_write<0) first_write=cycles;
                last_write=cycles;
            end
            // Observe status AFTER the sampled edge but BEFORE another rising edge.
            // At edge zero, switch CSR from START to status without an intervening posedge.
            @(negedge clk);
            csr_write=0; csr_read=1; #1;
            sample_stage_results();
            if (csr_readdata[2:0]===3'b010) begin
                if (stalled || due>=0 || responses!=reads || reads!=READS || writes!=OUTPUTS)
                    $fatal(1,"Incomplete frame: reads=%0d/%0d responses=%0d writes=%0d/%0d",reads,READS,responses,writes,OUTPUTS);
                for (p=0;p<PIXELS;p=p+1)
                    if (result[p]!==expected[p] || written[p]==border(p)) $fatal(1,"Final memory mismatch at %0d",p);
                if ($value$plusargs("DUMP=%s",dump_path)) $writememh(dump_path,result);
                if (trace_fd) $fclose(trace_fd);
                report_stages();
                $display("FRAME_COUNTS k=%0d img_w=%0d img_h=%0d lanes=%0d profile=%0d cycles=%0d reads=%0d writes=%0d responses=%0d read_stalls=%0d write_stalls=%0d response_waits=%0d first_write=%0d last_write=%0d",K,IMG_W,IMG_H,LANES,profile,cycles,reads,writes,responses,read_stalls,write_stalls,response_waits,first_write,last_write);
                $finish;
            end else if (csr_readdata[2:0]!==3'b001) $fatal(1,"Bad status %h at edge %0d",csr_readdata,cycles);
            if (cycles>=WATCHDOG) $fatal(1,"Watchdog: edge %0d reads=%0d writes=%0d",cycles,reads,writes);
            cycles=cycles+1;
        end
    end
endmodule
