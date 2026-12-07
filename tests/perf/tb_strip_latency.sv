`timescale 1ns/1ps
// Early-stop companion to tb_strip_counts: same CSR sequence and bus profiles.
module tb_strip_latency #(parameter W=320,H=240);
    localparam K=11, L=32, X=41, Y=10, WORDS=(W+3)/4;
    localparam LB=4096, RB=LB+4*WORDS*H+64, OB=RB+4*WORDS*H+64;
    bit clk, rst_n, csr_write, csr_read, avm_waitrequest, avm_readdatavalid;
    always #10 clk=!clk;
    logic [2:0] csr_address;
    logic [31:0] csr_writedata,avm_readdata;
    wire [31:0] csr_readdata,avm_address,avm_writedata;
    wire avm_read,avm_write;
    stereo_sad_strips #(.IMG_W(W),.IMG_H(H),.K(K),.LANES(L),.N(3)) dut(.*);
`define C dut.bands.strip[0].core
`define D `C.datapath
`define B `D.backend
`define V `B.g_lane[0].engine.u_column_sad
    // Distinct deterministic bytes; no memory preload, forced state or fake history.
    function automatic int pix(input int side,x,y);
        return ((x*(17+side*6)+y*(31-side*8)) ^ (x*y+side*71)) & 255;
    endfunction
    function automatic int diff(input int x,y,d);
        int v; v=pix(0,x,y)-pix(1,x-d,y); return v<0 ? -v:v;
    endfunction
    int cost[L], best, recword;
    int profile, tick, due=-1, reply, base, off, side, issue=-1, scan=-1, next_x=0;
    int v, dmin, accepted, queue_tick=-1;
    task automatic check(input logic ok,input string where_);
        if(ok !== 1'b1) $fatal(1,"%s failed edge=%0d delta=%0d",where_,tick,tick-issue);
    endtask
    task automatic csr(input int a,b);
        csr_address=a; csr_writedata=b; csr_write=1; @(negedge clk);
    endtask
    initial begin
        if (!$value$plusargs("PROFILE=%d",profile) || profile<0 || profile>1) $fatal;
        for(int d=0;d<L;d++) begin
            cost[d]=0;
            for(int y=0;y<K;y++) for(int x=X-K+1;x<=X;x++) cost[d]+=diff(x,y,d);
            if(cost[d]<cost[best]) best=d;
        end
        recword='h80000000 | (best<<15) | cost[best];
        repeat(4) @(negedge clk); rst_n=1;
        csr(1,LB); csr(2,RB); csr(3,OB); csr_write=0; @(negedge clk);
        csr_address=0; csr_write=1; csr_writedata=1;
        for(tick=0;tick<100*W;tick++) begin
            avm_waitrequest=profile && (tick%7<2 || tick%11==4);
            avm_readdatavalid=(due==tick); avm_readdata=avm_readdatavalid ? reply:'x;
            @(posedge clk);
            if(avm_readdatavalid) due=-1;
            if(avm_read && !avm_waitrequest) begin
                side=(avm_address>=RB); base=side ? RB:LB; off=(avm_address-base)/4;
                check(due==-1 && avm_address>=base && avm_address<base+4*H*WORDS && avm_address[1:0]==0,"read");
                for(int j=0;j<4;j++) reply[j*8+:8]=pix(side,(off%WORDS)*4+j,off/WORDS);
                due=tick+(profile ? 3:1);
            end
            if(`C.issue_column && issue<0) begin
                if(next_x==0) scan=tick;
                check(`C.x==next_x && `C.y==Y && tick==scan+next_x,"scan prefix continuity");
                if(next_x==X) begin issue=tick; check(`C.reserved==0,"first slot"); end
                next_x++;
            end
            accepted=avm_write && !avm_waitrequest && avm_address==OB+4*(Y*W+X);
            if(accepted) check(queue_tick>=0 && dut.bands.grant==1 && `C.wrote && `C.retired==0 && avm_writedata==recword,"accepted target");
            #1; // registered payloads AFTER this rising edge; transfers sampled BEFORE NBA
            if(issue>=0) case(tick-issue)
                0: check(`D.frontend.pending_x==X && `D.frontend.pending_y==Y && `D.frontend.left_column_valid && `C.reserved==1,"RAM read + reservation");
                1: begin
                    check(`D.x==X && `D.y==Y && `D.left_valid && (&`D.right_valid),"align tag");
                    for(int j=0;j<K;j++) begin
                        check(`D.left_column[j*8+:8]==pix(0,X,j),"left column");
                        for(int d=0;d<L;d++) check(`D.right_columns[(d*K+j)*8+:8]==pix(1,X-d,j),"right taps");
                    end
                end
                2,3,4,5,6: begin
                    int level; level=tick-issue-2;
                    check(`V.valid_pipe[level],"vertical valid");
                    for(int n=0;n<(16>>level);n++) begin
                        v=0;
                        for(int j=n<<level;j<((n+1)<<level) && j<K;j++) v+=diff(X,j,0);
                        check(`V.tree[level][n]==v,"lane 0 vertical group");
                    end
                end
                7: begin
                    check(`B.full_search && `B.engine_tag.x==X && `B.engine_tag.y==Y,"window tag");
                    for(int d=0;d<L;d++) check(`B.lane_sad[d*15+:15]==cost[d],"window SAD");
                end
                8,9,10,11,12: begin
                    int level; level=tick-issue-7;
                    for(int n=0;n<(L>>level);n++) begin
                        dmin=n<<level;
                        for(int d=n<<level;d<((n+1)<<level);d++) if(cost[d]<cost[dmin]) dmin=d;
                        check(`B.minimum.active[level][n] && `B.minimum.disparity[level][n]==dmin && `B.minimum.cost[level][n]==cost[dmin],"comparator group");
                    end
                    if(level==5) check(`C.winner_valid && `D.x_o==X && `D.y_o==Y && `C.winner_record==recword,"winner");
                end
                13: begin
                    check(`C.produced==1 && `C.results[0]==recword && `C.retired==0,"queue slot 0"); queue_tick=tick;
                end
            endcase
            if(accepted) begin
                check(`C.retired==1,"retirement");
                $display("PASS %0dx%0d profile=%0d scan=%0d issue=%0d winner=%0d queue=%0d accepted=%0d record=%h",W,H,profile,scan,issue,issue+12,queue_tick,tick,recword); $finish;
            end
            @(negedge clk); csr_write=0;
        end
        $fatal(1,"target write timeout");
    end
`undef C
`undef D
`undef B
`undef V
endmodule
