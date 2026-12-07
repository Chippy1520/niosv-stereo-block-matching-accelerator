`timescale 1ns/1ps
// Pin-side scoreboard, independent of the controller's FSM. Not a vendor AC model.
module tb_sdr;
 reg clk=0, reset=1, read=0, write=0; always #10 clk=!clk;
 wire memclk; assign #7.5 memclk=clk;
 reg [24:0] address; reg [31:0] writedata; reg [3:0] byteenable;
 wire [31:0] readdata,dq; wire waitrequest,readdatavalid,cs_n,ras_n,cas_n,we_n,cke;
 wire [12:0] addr; wire [1:0] ba; wire [3:0] dqm;
 board_sdr dut(.*);
 reg [31:0] model[0:1]; reg [31:0] drive; reg driven=0; assign dq=driven?drive:32'bz;
 integer init=0,refs=0,cycles=0,lastref=0; reg active=0; reg [12:0] row; reg [1:0] bank;
 integer idx,i; reg [31:0] pending; reg [2:0] pipe=0;
 always @(posedge memclk) if (!reset) begin
   cycles=cycles+1; driven<=0;
   if(pipe[2]) begin driven<=#5 1;drive<=#5 pending; end
   pipe<={pipe[1:0],1'b0};
   if (!cs_n && cke) case ({ras_n,cas_n,we_n})
    3'b010: begin if (!addr[10] || cycles<10000) $fatal(1,"precharge/init"); init=1; end
    3'b001: begin if(active || init==0) $fatal(1,"refresh"); refs=refs+1; lastref=cycles; end
    3'b000: begin if(refs<2 || addr!=13'h30 || ba!=0) $fatal(1,"MRS"); init=2; end
    3'b011: begin if(active || init!=2) $fatal(1,"ACT"); active=1; row=addr; bank=ba; end
    3'b100,3'b101: begin
      if(!active || ba!=bank || !addr[10]) $fatal(1,"column"); active=0;
      case ({ba,row,addr[9:0]})
       25'h0000000: idx=0; 25'h1ffffff:idx=1; default:$fatal(1,"wrong address");
      endcase
      if(!we_n) for(i=0;i<4;i=i+1) begin if(!dqm[i]) model[idx][8*i+:8]=dq[8*i+:8]; end
      else begin if(dqm!=0) $fatal(1,"read masked"); pending=model[idx]; pipe[0]<=1; end
    end
   endcase
   if(init==2 && cycles-lastref>390) $fatal(1,"refresh late");
 end
 task access(input bit w,input [24:0] a,input [3:0] be,input [31:0] value);
 begin @(negedge clk);read=!w;write=w;address=a;byteenable=be;writedata=value;
 do @(posedge clk); while(waitrequest); @(negedge clk); read=0; write=0;
 if(!w) begin while(!readdatavalid) @(negedge clk); if(readdata!==value) $fatal(1,"read %h expected %h",readdata,value); end
 end endtask
 initial begin repeat(5) @(negedge clk);reset=0;
 access(1,0,15,32'h11223344); access(1,25'h1ffffff,15,32'h55aa55aa);
 access(1,0,5,32'hffeeddcc); repeat(800) @(negedge clk);
 access(0,0,15,32'h11ee33cc); access(0,25'h1ffffff,15,32'h55aa55aa);
 if(refs<4) $fatal; $display("PASS SDR init, refresh, bank/row/column endpoints, DQM and CL3 readback");$finish;end
 initial #300000 $fatal(1,"timeout");
endmodule
