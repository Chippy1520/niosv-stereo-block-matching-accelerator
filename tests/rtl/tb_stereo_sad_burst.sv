`timescale 1ns/1ps
`default_nettype none
module tb_stereo_sad_burst #(parameter integer K=3, IMG_W=67, IMG_H=19, LANES=4);
    localparam integer RW=(IMG_W+3)/4, NW=RW*IMG_H, STRIDE=4*RW;
    reg clk=0, rst_n=0, csr_write=0, csr_read=1;
    always #5 clk=~clk;
    reg [2:0] csr_address=0;
    reg [31:0] csr_writedata=0;
    wire [31:0] csr_readdata,rd_address,wr_address,wr_writedata;
    wire [3:0] rd_burstcount,wr_burstcount;
    wire rd_read,wr_write;
    reg rd_waitrequest=0, wr_waitrequest=0, rd_readdatavalid=0, wr_writeresponsevalid=0;
    reg [31:0] rd_readdata='x;
    stereo_sad_burst #(.K(K),.IMG_W(IMG_W),.IMG_H(IMG_H),.LANES(LANES)) dut(.*);

    reg [7:0] left_px[0:IMG_H-1][0:IMG_W-1],right_px[0:IMG_H-1][0:IMG_W-1];
    reg [31:0] gold[0:NW-1],lb,rb,ob;
    bit written[0:NW-1],fetched[0:2*NW-1];
    function automatic [7:0] oracle(input integer x,y);
        integer d,dx,dy,cost,best,diff;
        begin
            oracle=255; best='h7fffffff;
            if(x<IMG_W && x>=K+LANES-2 && y>=K-1)
                for(d=0;d<LANES;d=d+1) begin
                    cost=0;
                    for(dy=0;dy<K;dy=dy+1) for(dx=0;dx<K;dx=dx+1) begin
                        diff=int'(left_px[y-dy][x-dx])-int'(right_px[y-dy][x-dx-d]);
                        cost=cost+(diff<0?-diff:diff);
                    end
                    if(cost<best) begin best=cost; oracle=d; end
                end
        end
    endfunction
    function automatic [31:0] pixels(input bit right_side,input integer w);
        integer y,x,b;
        begin
            y=w/RW; x=4*(w%RW); pixels=right_side?32'h11223344:32'hacbdcedf;
            for(b=0;b<4;b=b+1) if(x+b<IMG_W)
                pixels[8*b+:8]=right_side?right_px[y][x+b]:left_px[y][x+b];
        end
    endfunction
    integer nwrites,nreads,overlap,frame,cycles=0,multir,multiw,splitr,splitw,wholds,rgaps;
    bit active=0;
    task automatic prepare(input integer f);
        integer y,x,d,w,b,spacing; reg [31:0] s;
        begin
            frame=f; spacing=4096*((NW*4+8191)/4096);
            lb=32'h1ff4+3*f*spacing; rb=lb+spacing+4; ob=rb+spacing+4;
            s=32'h254392d1+f;
            for(y=0;y<IMG_H;y=y+1) for(x=0;x<IMG_W;x=x+1) begin
                s=s^(s<<13); s=s^(s>>17); s=s^(s<<5); right_px[y][x]=s[7:0];
                d=(y/(K+1)+x/(K+2)+f)%LANES;
                left_px[y][x]=x>=d?right_px[y][x-d]:s[15:8];
                // A band of maximum-contrast ties exercises lowest-disparity selection.
                if(f==2 && y<K+1) begin left_px[y][x]=255; right_px[y][x]=0; end
            end
            for(w=0;w<NW;w=w+1) begin
                for(b=0;b<4;b=b+1) gold[w][8*b+:8]=oracle(4*(w%RW)+b,w/RW);
                written[w]=0; fetched[w]=0; fetched[NW+w]=0;
            end
            nwrites=0; nreads=0; overlap=0; multir=0; multiw=0; splitr=0; splitw=0; wholds=0; rgaps=0;
        end
    endtask
    task automatic bounds(input [31:0] a,base,input [3:0] n);
        integer w;
        begin
            w=(a-base)/4;
            if((^{a,n})===1'bx || n<1 || n>8 || a[1:0]!=0 || a<base ||
               w+n>NW || w%RW+n>RW || int'({1'b0,a[11:0]})+4*n>4096)
                $fatal(1,"illegal burst frame=%0d addr=%h base=%h words=%0d",frame,a,base,n);
        end
    endtask
    // Independent channel models. Drive slave inputs on falling edges, account
    // for transfers at rising edges. One pending command per channel; responses
    // may retire on the same edge as acceptance of the next command.
    integer rleft=0,rword=0,wleft=0,wword=0,ackdelay=-1;
    bit rside,rs=0,ws=0,freeze_ack=0;
    reg [31:0] wa,oldra,oldwa,oldwd;
    reg [3:0] wn,oldrn,oldwn;
    always @(negedge clk) begin
        rd_waitrequest=(frame!=1 && cycles%13<4);
        wr_waitrequest=(frame!=1 && cycles%23<11);
        rd_readdatavalid=rst_n && rleft>0 && (frame==1 || cycles%7>=3);
        rd_readdata=rd_readdatavalid?pixels(rside,rword):32'hxxxxxxxx;
        wr_writeresponsevalid=rst_n && ackdelay==0 && !freeze_ack;
    end
    always @(posedge clk) begin : bus_scoreboard
        integer w;
        cycles=cycles+1;
        if(cycles>5000+NW*400) $fatal(1,"timeout frame=%0d reads=%0d writes=%0d",frame,nreads,nwrites);
        if(!rst_n) begin rleft=0; wleft=0; ackdelay=-1; rs=0; ws=0; end
        else begin
            if((^{rd_read,wr_write})===1'bx || (!active && (rd_read || wr_write))) $fatal(1,"unexpected bus command");
            if(rs && {rd_read,rd_address,rd_burstcount}!=={1'b1,oldra,oldrn}) $fatal(1,"read command changed under stall");
            if(ws && {wr_write,wr_address,wr_burstcount,wr_writedata}!=={1'b1,oldwa,oldwn,oldwd}) $fatal(1,"write beat changed under stall");
            rs=rd_read && rd_waitrequest; ws=wr_write && wr_waitrequest;
            oldra=rd_address; oldrn=rd_burstcount; oldwa=wr_address; oldwn=wr_burstcount; oldwd=wr_writedata;
            if(ws) wholds=wholds+1;
            if(rleft && !rd_readdatavalid) rgaps=rgaps+1;
            if(rd_readdatavalid) begin
                w=(rside?NW:0)+rword;
                if(fetched[w]) $fatal(1,"duplicate input word %0d",w);
                fetched[w]=1; nreads=nreads+1; rword=rword+1; rleft=rleft-1;
            end
            if(rd_read && !rd_waitrequest) begin
                if(rleft!=0) $fatal(1,"second pending read burst");
                rside=rd_address>=rb; bounds(rd_address,rside?rb:lb,rd_burstcount);
                rword=(rd_address-(rside?rb:lb))/4; rleft=rd_burstcount;
                if(rleft>1) multir=multir+1;
                if(rd_address[11:0]+4*rleft==4096) splitr=splitr+1;
            end
            if(wr_writeresponsevalid) ackdelay=-1; else if(ackdelay>0) ackdelay=ackdelay-1;
            if(wr_write) begin
                if(wleft && {wr_address,wr_burstcount}!=={wa,wn}) $fatal(1,"write burst header changed");
                if(!wr_waitrequest) begin
                    if(ackdelay>=0) $fatal(1,"second unacknowledged write burst");
                    if(wleft==0) begin
                        bounds(wr_address,ob,wr_burstcount); wa=wr_address; wn=wr_burstcount;
                        wword=(wa-ob)/4; wleft=wn; if(wn>1) multiw=multiw+1;
                        if(wr_address[11:0]+4*wleft==4096) splitw=splitw+1;
                    end
                    if(written[wword] || wr_writedata!==gold[wword])
                        $fatal(1,"frame=%0d y=%0d word=%0d duplicate=%b got=%h expected=%h",frame,wword/RW,wword%RW,written[wword],wr_writedata,gold[wword]);
                    written[wword]=1; nwrites=nwrites+1; wword=wword+1; wleft=wleft-1;
                    if(wleft==0) begin
                        ackdelay=(frame==1)?0:11;
                        // Keep the final burst of a textured row unacknowledged
                        // long enough for the other output half to fill.
                        if(frame==2 && wword==(K+1)*RW) ackdelay=8*IMG_W+64;
                    end
                end
            end
        end
    end

    // Observe only the compute module's port contract, not controller state or
    // bank ownership flags. For each issued column, reconstruct the K selected
    // banks from previous accepted loads and compare them to the original rows.
`ifndef BURST_DP
`define BURST_DP dut.datapath
`endif
    integer retired_rows=0;
    always @(posedge clk) begin
        if(!rst_n || `BURST_DP.frame_clear_i) retired_rows<=0;
        else if(wr_writeresponsevalid && ((((wa-ob)/4)+wn)%RW==0)) retired_rows<=retired_rows+1;
        // An emitted winner needs a free output half. Measure ownership from
        // acknowledged row tails, without reading either of the DUT's full flags.
        if(rst_n && `BURST_DP.valid_o && `BURST_DP.y_o>=retired_rows+2 && !wr_writeresponsevalid)
            $fatal(1,"winner row %0d before an output half was released (%0d retired)",`BURST_DP.y_o,retired_rows);
    end
    localparam integer BANKS=K+1;
    reg [31:0] shadow_l[0:BANKS-1][0:RW-1],shadow_r[0:BANKS-1][0:RW-1];
    always @(posedge clk) begin : bank_monitor
        integer j,b,x,y,w;
        if(!rst_n || `BURST_DP.frame_clear_i) begin
            for(b=0;b<BANKS;b=b+1) for(w=0;w<RW;w=w+1) begin shadow_l[b][w]='x; shadow_r[b][w]='x; end
        end else begin
            if(`BURST_DP.read_valid_i) begin
                x=`BURST_DP.read_x_i; y=`BURST_DP.read_y_i;
                if(x<0 || x>=IMG_W || y<K-1 || y>=IMG_H || `BURST_DP.read_oldest_i>=BANKS) $fatal(1,"invalid column issue");
                for(j=0;j<K;j=j+1) begin
                    b=(`BURST_DP.read_oldest_i+j)%BANKS; w=(y-K+1+j)*RW+x/4;
                    if(shadow_l[b][x/4]!==pixels(0,w) || shadow_r[b][x/4]!==pixels(1,w)) $fatal(1,"wrong bank contents at issue (%0d,%0d) bank=%0d",x,y,b);
                    if((`BURST_DP.left_write_valid_i || `BURST_DP.right_write_valid_i) && `BURST_DP.write_bank_i==b) $fatal(1,"input loader clobbered active bank %0d",b);
                end
                if(`BURST_DP.left_write_valid_i || `BURST_DP.right_write_valid_i) overlap=overlap+1;
            end
            if(`BURST_DP.left_write_valid_i || `BURST_DP.right_write_valid_i) begin
                b=`BURST_DP.write_bank_i; w=`BURST_DP.write_word_i;
                if(b>=BANKS || w>=RW) $fatal(1,"load outside bank");
                if(`BURST_DP.left_write_valid_i) shadow_l[b][w]=`BURST_DP.left_write_data_i;
                if(`BURST_DP.right_write_valid_i) shadow_r[b][w]=`BURST_DP.right_write_data_i;
            end
        end
    end
    task automatic wr(input [2:0] a,input [31:0] v);
        begin csr_address=a; csr_write=1; csr_read=0; csr_writedata=v;
            @(negedge clk); #1; csr_address=0; csr_write=0; csr_read=1; end
    endtask
    task automatic ck(input [2:0] a,input [31:0] v);
        begin csr_address=a; #1; if(csr_readdata!==v) $fatal(1,"CSR %0d got %h want %h",a,csr_readdata,v); csr_address=0; end
    endtask
    task automatic reset_job;
        begin rst_n=0; repeat(4) @(negedge clk); #1; active=0; rst_n=1; freeze_ack=0; ck(0,0); end
    endtask
    task automatic start_job(input integer f);
        begin prepare(f); wr(1,lb); wr(2,rb); wr(3,ob); active=1; wr(0,1); ck(0,1); end
    endtask
    task automatic complete_job(input integer f);
        begin
            start_job(f); wr(1,lb+4); wr(0,1); ck(1,lb);
            while(nwrites<NW) begin ck(0,1); @(negedge clk); #1; end
            // Freeze the final B response before its sampling edge.
            freeze_ack=1; wr_writeresponsevalid=0;
            repeat(32) begin ck(0,1); @(negedge clk); #1; end
            freeze_ack=0;
            while(csr_readdata!==2) begin ck(0,1); @(negedge clk); #1; end
            if(ackdelay!=-1 || rleft || wleft) $fatal(1,"DONE before bus drain");
            if(IMG_W>=K+LANES-1 && IMG_H>=K && nreads!=2*NW) $fatal(1,"missing input words");
            if((IMG_W<K+LANES-1 || IMG_H<K) && nreads!=0) $fatal(1,"invalid-only frame fetched input");
            if(IMG_W==67 && IMG_H==19 && K==3 && LANES==4 &&
               (!multir || !multiw || !splitr || !splitw || (f==1 && !overlap) || (f==2 && (!rgaps || !wholds)))) $fatal(1,"missing directed coverage frame=%0d overlap=%0d",f,overlap);
            active=0; repeat(6) @(negedge clk); #1; ck(0,2);
            $display("frame=%0d reads=%0d writes=%0d multi_r/w=%0d/%0d issue+load=%0d write_stalls=%0d read_gaps=%0d",f,nreads,nwrites,multir,multiw,overlap,wholds,rgaps);
        end
    endtask
    initial begin
        @(negedge clk); #1; reset_job(); ck(4,32'h53414432); wr(5,32'hd3f0); ck(5,32'hd3f0);
        wr(3,32'h1002); wr(0,1); ck(0,4); repeat(6) @(negedge clk); #1; ck(0,4);
        start_job(0); freeze_ack=1; while(ackdelay<0) begin @(negedge clk); #1; end
        reset_job(); repeat(10) @(negedge clk); #1; ck(0,0);
        complete_job(1); complete_job(2);
        $display("PASS tb_stereo_sad_burst K=%0d W=%0d H=%0d lanes=%0d",K,IMG_W,IMG_H,LANES); $finish;
    end
endmodule
`default_nettype wire
