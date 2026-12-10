`timescale 1ns/1ps
`default_nettype none
module tb_sad2_depth8 #(parameter integer LANES=64);
    // K=2. Each two-row band has a known unique shift. For the transition
    // between bands compute the SAD independently, including lowest-d ties.
    localparam K=2, W=LANES+11, H=LANES==64 ? 9 : 2*LANES+1, RW=(W+3)/4, N=RW*H;
    localparam L=32'h10000, R=32'h20000, O=32'h30000;
    reg clk=0,rst_n=0,csr_write=0,csr_read=1;
    always #5 clk=~clk;
    reg [2:0] csr_address=0;
    reg [31:0] csr_writedata=0,rd_readdata;
    wire [31:0] csr_readdata,rd_address,wr_address,wr_writedata;
    wire [3:0] rd_burstcount,wr_burstcount;
    wire rd_read,wr_write;
    reg rd_waitrequest,wr_waitrequest,rd_readdatavalid,wr_writeresponsevalid;
    stereo_sad_burst #(.K(K),.IMG_W(W),.IMG_H(H),.LANES(LANES)) dut(.*);
    // Bound the 64-lane wall time; target both ends and the 31/32 boundary.
    function automatic integer shift(input integer y);
        if(LANES==64) case(y/2)
            0: shift=0; 1: shift=31; 2: shift=32; default: shift=63;
        endcase else shift=(y/2)%LANES;
    endfunction
    function automatic integer px(input bit right_eye,input integer x,y);
        px=(17*(x-(right_eye?0:shift(y)))+y*31)&255;
    endfunction
    function automatic integer winner(input integer x,y);
        integer d,i,j,s,best,delta;
        begin
            winner=-1; best=1021;
            if(y>=1 && x>=LANES && x<W) for(d=0;d<LANES;d=d+1) begin
                s=0;
                for(j=0;j<K;j=j+1) for(i=0;i<K;i=i+1) begin
                    delta=px(0,x-i,y-j)-px(1,x-i-d,y-j); s=s+(delta<0?-delta:delta);
                end
                if(s<best) begin best=s; winner=d; end
            end
        end
    endfunction
    function automatic [7:0] code(input integer d); code=8'(203-3*d); endfunction
    reg [31:0] raw[0:N-1],mapped[0:N-1];
    integer t=0,rx=0,ra=0,tx=0,wa=0,delay_ack=0,count=0;
    bit depth=0;
    always @(negedge clk) begin : slave
        integer b,w;
        rd_waitrequest=t%7<2; wr_waitrequest=t%9<4;
        rd_readdatavalid=rx>0 && t%5!=0; wr_writeresponsevalid=delay_ack==1;
        w=(ra-(ra>=R?R:L))/4;
        for(b=0;b<4;b=b+1) rd_readdata[8*b+:8]=px(ra>=R,4*(w%RW)+b,w/RW);
    end
    always @(posedge clk) begin
        t=t+1; if(t>200*N+5000) $fatal(1,"timeout");
        if(rst_n) begin
            if(rd_readdatavalid) begin rx=rx-1; ra=ra+4; end
            if(rd_read && !rd_waitrequest) begin if(rx) $fatal; rx=rd_burstcount; ra=rd_address; end
            if(delay_ack) delay_ack=delay_ack-1;
            if(wr_write && !wr_waitrequest) begin
                if(!tx) begin tx=wr_burstcount; wa=(wr_address-O)/4; end
                if(wa!=count || wr_writedata!==(depth?mapped[count]:raw[count]))
                    $fatal(1,"depth=%b word=%d got=%h raw=%h mapped=%h",depth,count,wr_writedata,raw[count],mapped[count]);
                wa=wa+1; count=count+1; tx=tx-1; if(!tx) delay_ack=4;
            end
        end
    end
    task automatic put(input integer a,v);
        begin csr_address=a; csr_writedata=v; csr_write=1; @(negedge clk); #1; csr_write=0; end
    endtask
    task automatic check(input integer a,v);
        begin csr_address=a; #1; if(csr_readdata!==v) $fatal(1,"CSR %d got %h expected %h",a,csr_readdata,v); end
    endtask
    task automatic frame(input bit mode,input integer status);
        begin
            depth=mode; count=0; put(1,L); put(2,R); put(3,O); put(0,1); check(0,1);
            put(6,0); put(7,0); put(6,1); check(7,status);
            csr_address=0; #1; while(csr_readdata!==2) begin @(negedge clk); #1; end
            if(count!=N || delay_ack || tx) $fatal(1,"incomplete frame");
        end
    endtask
    integer i,b,d; reg [LANES-1:0] seen='0;
    initial begin
        for(i=0;i<N;i=i+1) for(b=0;b<4;b=b+1) begin
            d=winner(4*(i%RW)+b,i/RW);
            raw[i][8*b+:8]=d<0?255:d; mapped[i][8*b+:8]=d<0?255:code(d);
            if(d>=0) seen[d]=1;
        end
        if(LANES==64 ? !(seen[0] && seen[(LANES-1)/2] && seen[LANES/2] && seen[LANES-1]) : !(&seen)) $fatal(1,"missing oracle lane");
        repeat(3) @(negedge clk); #1; rst_n=1; check(6,32'h44385531); check(7,0);
        for(i=LANES-1;i>0;i=i-1) put(7,(i<<8)|code(i));
        put(7,(128<<8)|42); put(6,1); check(7,0); frame(0,0);
        put(7,code(0)); check(7,2); put(6,1); check(7,3); put(7,0);
        frame(1,3); frame(1,3); put(6,0); check(7,0); frame(0,0);
        for(i=0;i<LANES;i=i+1) put(7,(i<<8)|code(i));
        put(6,1); check(7,3); rst_n=0; @(negedge clk); #1; rst_n=1; put(6,1); check(7,0);
        $display("PASS tb_sad2_depth8 lanes=%0d words/frame=%0d",LANES,N); $finish;
    end
endmodule
`default_nettype wire
