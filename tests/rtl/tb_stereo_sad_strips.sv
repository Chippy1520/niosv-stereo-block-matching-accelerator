`timescale 1ns/1ps
// Only the public CSR and Avalon pins are observed. No local strip coordinates
// or halo arithmetic in the oracle: all SADs index the original full images.
module tb_stereo_sad_strips #(
    parameter integer K=3, IMG_W=17, IMG_H=7, LANES=4, N=3
);
    localparam integer ROW_WORDS=(IMG_W+3)/4, IN_WORDS=IMG_H*ROW_WORDS;
    localparam integer PIXELS=IMG_W*IMG_H, X0=K+LANES-2, Y0=K-1;
    localparam integer COUNT=(IMG_W>X0 && IMG_H>Y0)?(IMG_W-X0)*(IMG_H-Y0):0;
    localparam integer SAD_W=8+$clog2(K*K), D_W=LANES>1?$clog2(LANES):1;
    localparam [31:0] GUARD=32'hbaadcafe;
    reg clk=0, rst_n=0;
    always #5 clk=~clk;
    reg csr_write=0, csr_read=1;
    reg [2:0] csr_address=0;
    reg [31:0] csr_writedata=0;
    wire [31:0] csr_readdata,avm_address,avm_writedata;
    wire avm_read,avm_write;
    reg avm_waitrequest=1, avm_readdatavalid=0;
    reg [31:0] avm_readdata='x;
    stereo_sad_strips #(.K(K),.IMG_W(IMG_W),.IMG_H(IMG_H),.LANES(LANES),.N(N)) dut (.*);

    reg [7:0] lp[0:PIXELS-1],rp[0:PIXELS-1];
    reg [31:0] image_out[0:PIXELS-1];
    bit seen[0:PIXELS-1];
    reg [31:0] lb,rb,ob;
    integer writes,cycles=0;
    bit active=0,hold_response=0;
    function automatic [31:0] expected(input integer x,y);
        integer d,i,j,delta,cost,best,disp,p;
        begin
            best=32'h7fffffff; disp=0;
            for(d=0;d<LANES;d=d+1) begin
                cost=0;
                for(j=0;j<K;j=j+1) for(i=0;i<K;i=i+1) begin
                    p=(y-j)*IMG_W+x-i;
                    delta=int'(lp[p])-int'(rp[p-d]);
                    cost=cost+(delta<0?-delta:delta);
                end
                if(cost<best) begin best=cost; disp=d; end
            end
            expected=32'h80000000 | (disp<<SAD_W) | best;
        end
    endfunction
    task automatic prepare(input integer frame);
        reg [31:0] rnd;
        integer p,x,y,d;
        begin
            // Regions are disjoint, including for parameter overrides.
            lb=32'h100+frame*4*(2*IN_WORDS+PIXELS+48);
            rb=lb+4*(IN_WORDS+16); ob=rb+4*(IN_WORDS+16);
            rnd=32'h5a17c3bd+frame;
            for(p=0;p<PIXELS;p=p+1) begin
                rnd=rnd^(rnd<<13); rnd=rnd^(rnd>>17); rnd=rnd^(rnd<<5);
                rp[p]=frame==1?8'h00:rnd[7:0];
                lp[p]=frame==1?8'hff:rnd[23:16];
                image_out[p]=GUARD; seen[p]=0;
            end
            // Full-scale nonzero ties, spatially changing shifts, independent noise.
            if(frame==2) for(y=0;y<IMG_H;y=y+1) for(x=0;x<IMG_W;x=x+1) begin
                d=(x/(K+1)+y/(K+1)+1)%LANES;
                if(x>=d) lp[y*IMG_W+x]=rp[y*IMG_W+x-d];
            end
            writes=0;
        end
    endtask
    function automatic [31:0] read_word(input [31:0] addr);
        integer w,y,x,b; bit left_side;
        begin
            left_side=(addr>=lb && addr<lb+4*IN_WORDS);
            if(!left_side && !(addr>=rb && addr<rb+4*IN_WORDS))
                $fatal(1,"Read outside active frame: %h",addr);
            w=(addr-(left_side?lb:rb))/4; y=w/ROW_WORDS; x=4*(w%ROW_WORDS);
            read_word=left_side?32'h9745b20e:32'h685a4df1;
            for(b=0;b<4;b=b+1) if(x+b<IMG_W)
                read_word[8*b+:8]=left_side?lp[y*IMG_W+x+b]:rp[y*IMG_W+x+b];
        end
    endfunction

    reg pending=0,stalled=0,prev_read,prev_write;
    reg [31:0] response,prev_addr,prev_data;
    integer delay_left,p,x,y;
    reg [31:0] want;
    integer last_stalls=0;
    localparam integer ROW_N=(IMG_W>X0)?IMG_W-X0:1;
    localparam integer SOAK=64+K+LANES;
    localparam integer NORMAL=0, READY=1, PRESSURE=2, ABORT_WRITE=3;
    integer bus_mode=NORMAL, blocked_edges=0;
    integer mid_holds=0, final_holds=0;
    function automatic integer hold_length(input integer n);
        begin
            if(n==COUNT-1) hold_length=SOAK+11;
            else if(n==ROW_N/2 || ((n*13+7)%19)<4) hold_length=SOAK+(n*7)%23;
            else hold_length=0;
        end
    endfunction
    always @(negedge clk) begin
        if(!rst_n || !avm_write || writes!=COUNT-1) last_stalls=0;
        // Hold the last result in flight so a premature DONE is observable.
        if(bus_mode==READY) avm_waitrequest<=0;
        else if(bus_mode==ABORT_WRITE) avm_waitrequest<=avm_write && writes>=ROW_N/2;
        else if(bus_mode==PRESSURE) avm_waitrequest<=avm_write && blocked_edges<hold_length(writes);
        else if(avm_write && writes==COUNT-1 && last_stalls<5) begin
            avm_waitrequest<=1; last_stalls=last_stalls+1;
        end else avm_waitrequest <= (cycles%19<6 || cycles%7==0);
    end
    always @(posedge clk) begin
        cycles=cycles+1;
        if(cycles>5000+PIXELS*(LANES+K+80)*8) $fatal(1,"Timeout, writes=%0d/%0d",writes,COUNT);
        avm_readdatavalid<=0; avm_readdata<='x;
        if(!rst_n) begin pending<=0; stalled<=0; blocked_edges=0; end
        else begin
            if((^{avm_read,avm_write})===1'bx || (avm_read && avm_write)) $fatal(1,"Invalid bus command");
            if(stalled && ({avm_read,avm_write,avm_address}!=={prev_read,prev_write,prev_addr} ||
                          (prev_write && avm_writedata!==prev_data))) $fatal(1,"Command changed under stall");
            stalled<=(avm_read||avm_write)&&avm_waitrequest;
            prev_read<=avm_read; prev_write<=avm_write; prev_addr<=avm_address; prev_data<=avm_writedata;
            if(avm_read||avm_write) begin
                if(!active || COUNT==0 || (^avm_address)===1'bx || avm_address[1:0]!=0) $fatal(1,"Invalid transaction addr=%h active=%b",avm_address,active);
            end
            if(pending && !hold_response) begin
                if(delay_left==0) begin
                    avm_readdatavalid<=1; avm_readdata<=response; pending<=0;
                end else delay_left<=delay_left-1;
            end
            if(avm_read && !avm_waitrequest) begin
                if(pending) $fatal(1,"Second outstanding read");
                if(!hold_response && cycles%4==0) begin
                    // Drive now; the master samples this response on the next edge.
                    avm_readdata<=read_word(avm_address); avm_readdatavalid<=1;
                end else begin
                    response<=read_word(avm_address); pending<=1; delay_left<=cycles%6;
                end
            end
            if(avm_write && avm_waitrequest) blocked_edges=blocked_edges+1;
            if(avm_write && !avm_waitrequest) begin
                if(avm_address<ob || avm_address>=ob+4*PIXELS) $fatal(1,"Output outside frame: %h",avm_address);
                p=(avm_address-ob)/4; x=p%IMG_W; y=p/IMG_W;
                // A row belongs to one band. Do not impose an arbitration order
                // between rows, or assume which band gets the remainder rows.
                if(x>X0 && !seen[p-1]) $fatal(1,"Out-of-order column (%0d,%0d)",x,y);
                if(bus_mode==PRESSURE) begin
                    if(blocked_edges!=hold_length(writes)) $fatal(1,"Bad stall stimulus at #%0d: held %0d",writes,blocked_edges);
                    if(blocked_edges>=SOAK && writes==COUNT-1) final_holds=final_holds+1;
                    else if(blocked_edges>=SOAK) mid_holds=mid_holds+1;
                end
                blocked_edges=0;
                if(x<X0 || y<Y0 || seen[p]) $fatal(1,"Border or duplicate write at (%0d,%0d)",x,y);
                want=expected(x,y);
                if(avm_writedata!==want) $fatal(1,"(%0d,%0d) got %h expected %h",x,y,avm_writedata,want);
                seen[p]=1; image_out[p]=avm_writedata; writes=writes+1;
            end
        end
    end
    // CSR tasks enter and return on falling edges. Sample combinational reads after settling.
    task automatic wr(input [2:0] a,input [31:0] v);
        begin csr_address=a; csr_read=0; csr_write=1; csr_writedata=v;
            @(negedge clk); csr_write=0; csr_read=1; csr_address=0; end
    endtask
    task automatic check(input [2:0] a,input [31:0] mask,v);
        begin csr_read=1; csr_address=a; #1;
            if((csr_readdata & mask)!==v) $fatal(1,"CSR %0d got %h mask %h expected %h",a,csr_readdata,mask,v);
            @(negedge clk); csr_address=0; end
    endtask
    task automatic reset_bus;
        begin rst_n=0; repeat(4) @(negedge clk); active=0; hold_response=0; rst_n=1;
            check(0,'1,0); check(1,'1,0); check(2,'1,0); check(3,'1,0); check(5,'1,0); end
    endtask
    task automatic bases;
        begin wr(1,lb); wr(2,rb); wr(3,ob); check(1,'1,lb); check(2,'1,rb); check(3,'1,ob); end
    endtask
    task automatic run_frame(input integer frame);
        integer i;
        begin
            prepare(frame); bases(); active=1; hold_response=(COUNT!=0); wr(0,1);
            if(COUNT!=0) begin
                check(0,7,1);
                wr(0,1); wr(1,lb+4); wr(2,rb+4); wr(3,ob+4);
                check(1,'1,lb); check(2,'1,rb); check(3,'1,ob);
                wr(5,frame); check(5,'1,frame);
                check(0,7,1); hold_response=0;
            end
            #1;
            while(csr_readdata[1]===1'b0) begin
                if(csr_readdata[2:0]!==3'b001) $fatal(1,"Invalid running status %h",csr_readdata);
                @(negedge clk); #1;
            end
            if(csr_readdata[2:0]!==3'b010 || writes!=COUNT || pending) $fatal(1,"Bad completion status=%h count=%0d/%0d pending=%b",csr_readdata,writes,COUNT,pending);
            active=0;
            for(i=0;i<PIXELS;i=i+1) begin
                if(i%IMG_W>=X0 && i/IMG_W>=Y0) begin
                    if(!seen[i] || image_out[i]!==expected(i%IMG_W,i/IMG_W)) $fatal(1,"Missing result %0d",i);
                end else if(image_out[i]!==GUARD) $fatal(1,"Corrupt border %0d",i);
            end
            repeat(20) @(negedge clk); check(0,7,2);
            check(1,'1,lb); check(2,'1,rb); check(3,'1,ob);
        end
    endtask
    integer bad;
    initial begin
        if(K<1 || IMG_W<1 || IMG_H<1 || LANES<1 || N<1 || SAD_W+D_W>31) $fatal(1,"Unsupported bench geometry");
        if($test$plusargs("VCD")) begin $dumpfile("waveform.vcd"); $dumpvars(1,tb_stereo_sad_strips); end
        @(negedge clk); reset_bus(); check(4,'1,32'h53414431);
        wr(4,0); check(4,'1,32'h53414431);
        wr(6,'1); wr(7,'1); check(6,'1,0); check(7,'1,0);
        wr(0,32'hfffffffe); check(0,'1,0); // START is bit zero
        csr_address=4; csr_read=0; #1;
        if(csr_readdata!==0) $fatal(1,"Nonzero CSR data with read deasserted");
        @(negedge clk); csr_read=1;
        wr(5,32'h096df12a); check(5,'1,32'h096df12a);
        prepare(0);
        for(bad=1;bad<=3;bad=bad+1) begin
            bases(); wr(bad,(bad==1?lb:bad==2?rb:ob)+bad); wr(0,1); check(0,5,4); reset_bus();
        end
        if(COUNT!=0) begin
            bases(); active=1; hold_response=1; wr(0,1);
            while(!pending) @(negedge clk);
            check(0,7,1); reset_bus();
        end
        run_frame(1);
        wr(1,lb+1); wr(0,1); check(0,7,6); // invalid restart preserves old done
        run_frame(2); run_frame(3);
        if(COUNT!=0) begin
            bus_mode=READY; run_frame(4);

            bus_mode=PRESSURE; run_frame(5);
            if(final_holds!=1 || (ROW_N/2<COUNT-1 && mid_holds==0)) $fatal(1,"Missing long stall coverage");
            // Abort a stalled mid-row winner; restart with new bases and pixels.
            bus_mode=ABORT_WRITE; prepare(6); bases(); active=1; wr(0,1);
            while(blocked_edges<SOAK) @(negedge clk);
            check(0,7,1); reset_bus(); bus_mode=READY;
            repeat(SOAK) @(negedge clk); check(0,7,0);
            run_frame(7);
            $display("STALL PASS long_nonfinal=%0d final_hold=%0d reset_at_record=%0d",mid_holds,SOAK+11,ROW_N/2);
        end
        $display("PASS tb_stereo_sad_strips K=%0d W=%0d H=%0d lanes=%0d N=%0d records/frame=%0d",K,IMG_W,IMG_H,LANES,N,COUNT);
        $finish;
    end
endmodule
