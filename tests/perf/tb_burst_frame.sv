`timescale 1ns/1ps
`default_nettype none
// Whole-VGA timing witness, not a model of either DE2-115 memory controller.
module tb_burst_frame #(parameter integer LANES=32);
    localparam W=640, H=480, WORDS=W/4, N=WORDS*H;
    localparam [31:0] L=32'h04000000,R=32'h04200000,O=32'h08000000;
    reg clk=0; always #10 clk=!clk;
    reg rst_n=0,csr_read=1,csr_write=0;
    reg [2:0] csr_address=0; reg [31:0] csr_writedata=0;
    wire [31:0] csr_readdata,rd_address,wr_address,wr_writedata;
    wire [3:0] rd_burstcount,wr_burstcount; wire rd_read,wr_write;
    integer tick=0,start_edge=0,commit_edge=0,rcmd=0,wcmd=0,rbeats=0,wbeats=0;
    integer rptr=0,rleft=0,first_at=0,rgap=8,write_period=4;
    integer wptr=0,wleft=0,ack_at=-1,nextw=0,lc=0,rc=0,both=0;
    reg [31:0] leftmem[0:N-1],rightmem[0:N-1],expected[0:N-1];
    reg right_eye=0;
    wire rd_waitrequest=(rleft!=0);
    wire rd_readdatavalid=(rleft!=0 && tick>=first_at);
    wire [31:0] rd_readdata=right_eye ? rightmem[rptr] : leftmem[rptr];
    wire wr_waitrequest=(tick%write_period!=0 || ack_at>=0);
    wire wr_writeresponsevalid=(ack_at>=0 && tick==ack_at);
    stereo_sad_burst #(.LANES(LANES)) dut(.*);
    task automatic csr(input [2:0] addr,input [31:0] data);
        @(negedge clk); csr_address=addr;csr_writedata=data;csr_write=1;
        @(negedge clk); csr_write=0;csr_address=0;
    endtask
    initial begin
        if (!$value$plusargs("READ_FIRST=%d",rgap)) rgap=8;
        if (!$value$plusargs("WRITE_PERIOD=%d",write_period)) write_period=4;
        if (rgap<1 || write_period<1) $fatal(1,"invalid memory service profile");
        $readmemh("left.hex",leftmem);$readmemh("right.hex",rightmem);$readmemh("map.hex",expected);
        repeat (4) @(negedge clk); rst_n=1;
        csr(1,L); csr(2,R); csr(3,O); csr(0,1);
        while (csr_readdata[1]!==1'b1) @(negedge clk);
        if (csr_readdata[2:0]!==3'b010 || lc!=N || rc!=N || nextw!=N || wbeats!=N || rbeats!=2*N || commit_edge<=start_edge || tick<commit_edge)
            $fatal(1,"incorrect completion status/counts %h L=%0d R=%0d out=%0d commit=%0d",csr_readdata,lc,rc,nextw,commit_edge);
        $display("BURST_FRAME_PASS start_to_commit=%0d start_to_done=%0d read_commands=%0d write_commands=%0d read_beats=%0d write_beats=%0d concurrent_beats=%0d",commit_edge-start_edge,tick-start_edge-1,rcmd,wcmd,rbeats,wbeats,both);
        $finish;
    end
    always @(posedge clk) begin : memory_service
        integer ix,len,base;
        tick<=tick+1;
        if(tick>2000000) $fatal(1,"timeout: read %0d write %0d commit %0d",rbeats,wbeats,commit_edge);
        if(rst_n && csr_write && csr_address==0 && csr_writedata[0]) start_edge<=tick;
        if (rd_read && !rd_waitrequest) begin
            len=rd_burstcount; base=rd_address>=R ? R : L;
            ix=(rd_address-base)>>2;
            if(rd_address[1:0]!=0 || len<1 || len>8 || ix<0 || ix+len>N || (ix%WORDS)+len>WORDS || rd_address[11:0]+4*len>4096)
                $fatal(1,"bad input command %h/%0d",rd_address,len);
            if(ix!=(base==R?rc:lc)) $fatal(1,"input row missing/duplicated %h",rd_address);
            if(base==R) rc<=rc+len; else lc<=lc+len;
            right_eye<=base==R; rptr<=ix;rleft<=len;first_at<=tick+rgap;rcmd<=rcmd+1;
        end
        if(rd_readdatavalid) begin rleft<=rleft-1;rptr<=rptr+1;rbeats<=rbeats+1;end
        if(wr_write && !wr_waitrequest) begin
            ix=wleft>0 ? wptr : (wr_address-O)>>2;
            len=wleft>0 ? wleft : wr_burstcount;
            if (ix!=nextw || ix<0 || ix>=N || len<1 || len>8 || wr_address[1:0]!=0 || (ix%WORDS)+len>WORDS || ix+len>N || (wleft==0 && wr_address[11:0]+4*len>4096))
                $fatal(1,"bad output beat %h count=%0d ix=%0d expected=%0d",wr_address,len,ix,nextw);
            if(wr_writedata!==expected[ix]) $fatal(1,"map mismatch row=%0d word=%0d expected=%h got=%h",ix/WORDS,ix%WORDS,expected[ix],wr_writedata);
            wleft<=len-1;wptr<=ix+1;nextw<=nextw+1;wbeats<=wbeats+1;
            if(wleft==0) wcmd<=wcmd+1;
            if(len==1) ack_at<=tick+3;
        end
        if(rd_readdatavalid && wr_write && !wr_waitrequest) both<=both+1;
        if(wr_writeresponsevalid) begin ack_at<=-1;if(nextw==N) commit_edge<=tick;end
    end
endmodule
`default_nettype wire
