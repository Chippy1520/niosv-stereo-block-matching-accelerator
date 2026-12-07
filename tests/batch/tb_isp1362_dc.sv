`timescale 1ns/1ps
// Bus-level checks of the external DC bridge, not an ISP1362 or USB model.
module tb_isp1362_dc;
 reg clk=0,reset=1,read=0,write=0; always #10 clk=!clk;
 reg [1:0] address=0; reg [31:0] writedata=0; wire [31:0] readdata; wire waitrequest;
 wire [1:0] addr; wire cs_n,rd_n,wr_n,rst_n,attach; tri [15:0] dq;
 reg [15:0] device_word=16'hbcad; assign dq=(!rd_n && !cs_n)?device_word:16'hzzzz;
 isp1362_dc dut(.*);
 integer writes=0,reads=0,callbacks=0;
 time last_strobe=0; time write_start=0, read_start=0;
 always @(negedge wr_n or negedge rd_n) if(!reset) begin
   if(last_strobe && $time-last_strobe<205) $fatal(1,"ISP1362 cycle too short");
   last_strobe=$time;
 end
 always @(posedge wr_n) if(!reset && write_start && $time-write_start<22) $fatal(1,"short write strobe");
 always @(posedge rd_n) if(!reset && read_start && $time-read_start<25) $fatal(1,"short read strobe");
 always @(negedge wr_n) begin
   write_start=$time;
   if(cs_n!==0 || rd_n!==1 || addr!=={1'b1,address[0]} || dq!==writedata[15:0]) $fatal(1,"bad physical write");
   writes=writes+1;
 end
 always @(negedge rd_n) begin
   read_start=$time;
   if(cs_n!==0 || wr_n!==1 || addr!=={1'b1,address[0]}) $fatal(1,"bad physical read");
   reads=reads+1;
 end
 task access(input [1:0] a,input bit wr,input [15:0] v);
   integer edges;
   begin
     @(negedge clk); address=a; write=wr; read=!wr; writedata={16'hdefa,v};
     edges=0;
     @(posedge clk);
     while(waitrequest) begin
       edges=edges+1; if(edges>30) $fatal(1,"Avalon request stalled"); @(posedge clk);
     end
     if(edges<2 || !cs_n || !wr_n || !rd_n) $fatal(1,"premature Avalon acceptance");
     if(!wr && readdata!=={16'b0,device_word}) $fatal(1,"wrong captured word");
     callbacks=callbacks+1;
     @(negedge clk); write=0; read=0;
   end
 endtask
 reg [31:0] tick0;
 initial begin
   repeat(3) @(negedge clk); reset=0;
   repeat(999999) @(negedge clk);
   if(rst_n!==0 || attach!==0) $fatal(1,"external reset or premature attach");
   @(negedge clk); if(rst_n!==1) $fatal(1,"failed to release reset");
   repeat(1000001) @(negedge clk);
   access(1,1,16'h55aa); access(0,1,16'ha50a);
   access(0,0,0); device_word=16'h7553; access(1,0,0);
   @(negedge clk); address=2; read=1;
   @(posedge clk); if(waitrequest!==0) $fatal(1,"tick read stalled"); tick0=readdata;
   repeat(4) @(posedge clk); if(readdata!==tick0+4) $fatal(1,"wrong tick counter");
   if(callbacks!=4 || writes!=2 || reads!=2 || dq!==16'hzzzz) $fatal(1,"external cycle duplicated or bus not released");
   @(negedge clk); read=0; address=3; write=1; writedata=1;
   @(negedge clk); write=0;
   if(attach!==1 || !cs_n) $fatal(1,"software attach failed");
   reset=1; @(negedge clk); if(attach!==0) $fatal(1,"failed to detach on reset");
   $display("PASS ISP1362 bridge reset, selected port, physical strobes, Avalon back-pressure and ticks"); $finish;
 end
 initial begin #42000000; $fatal(1,"test timeout"); end
endmodule
