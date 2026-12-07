`timescale 1ns/1ps
// Protocol fixture, not an electrical timing model. Independent decoder checks
// the commands actually sampled by the SDRAM rather than peeking at DUT state.
module tb_board_sdr;
  bit clk=0, reset=1; always #10 clk=!clk;
  bit [24:0] address; bit read,write; bit [31:0] wd; bit [3:0] be=15;
  wire waitreq,valid; wire [31:0] rd; wire [12:0] a; wire [1:0] ba;
  wire [3:0] mask; wire cs,ras,cas,we,cke; tri [31:0] dq;
  board_sdr dut(clk,reset,address,read,write,wd,be,waitreq,rd,valid,a,ba,mask,cs,ras,cas,we,cke,dq);
  bit drive; reg [31:0] q; assign dq=drive?q:32'bz;
  logic [31:0] mem[0:15]; bit [12:0] row[4]; bit [3:0] openbank=0;
  integer ticks=0, refs=0, mode=0, lastref=0, initpre=0, pending=-1; logic [31:0] delayed;
  function automatic int key(input logic [24:0] addr);
    // Four addresses differing separately in bank, row and column, for alias checks.
    case(addr) 25'h0000000:return 0;25'h1000000:return 1;25'h0000400:return 2;25'h0000001:return 3;25'h1ffffff:return 4;default:return -1;endcase
  endfunction
  always @(negedge clk) if(!reset)begin : dram
    integer i;
    ticks++;drive=0;
    if(pending>=0)begin if(pending==0)begin q=delayed;drive=1;end pending--;end
    if(mode && ticks-lastref>390)$fatal(1,"refresh deadline");
    if(cs!==0 || cke!==1)$fatal(1,"disabled device");
    case({ras,cas,we})
      3'b010:begin if(!a[10]||ticks<9999)$fatal(1,"bad initial precharge");initpre++;openbank=0;end
      3'b001:begin if(!initpre||openbank)$fatal(1,"bad refresh");refs++;lastref=ticks;end
      3'b000:begin if(ba!=0||a!=13'h030||refs<2)$fatal(1,"not BL1 CL3");mode++;end
      3'b011:begin if(!mode||openbank[ba])$fatal(1,"bad ACT");row[ba]=a;openbank[ba]=1;end
      3'b101,3'b100:begin
        if(!openbank[ba]||!a[10])$fatal(1,"missing ACT or auto-precharge");openbank[ba]=0;
        i=key({ba,row[ba],a[9:0]});if(i<0)$fatal(1,"wrong external address");
        if(!we)begin for(int j=0;j<4;j++)if(!mask[j])mem[i][8*j+:8]=dq[8*j+:8];end
        else begin if(mask!==0 || pending>=0)$fatal(1,"invalid read");pending=2;delayed=mem[i];end
      end
      3'b111:;
      default:$fatal(1,"unexpected command");
    endcase
  end
  task automatic put(input logic [24:0] addr,input logic [31:0] data,input logic [3:0] en);
    @(negedge clk);#1;address=addr;wd=data;be=en;write=1;
    do @(posedge clk);while(waitreq); @(negedge clk);#1;write=0;
  endtask
  task automatic get(input logic [24:0] addr,input logic [31:0] expected);
    @(negedge clk);#1;address=addr;be=15;read=1;
    do @(posedge clk);while(waitreq);@(negedge clk);#1;read=0;
    do @(negedge clk);while(!valid);if(rd!==expected)$fatal(1,"read %h expected %h got %h",addr,expected,rd);
  endtask
  task automatic saturation(input bit writing,input int expected_min);
    int accepted=0,last=-1,min_gap=1000,gap;
    @(negedge clk);#1;address=0;wd=32'h12345678;be=15;read=!writing;write=writing;
    while(accepted<90)begin
      @(posedge clk);
      if(!waitreq)begin
        if(last>=0)begin gap=ticks-last;if(gap<min_gap)min_gap=gap;end
        last=ticks;accepted++;
      end
    end
    @(negedge clk);#1;read=0;write=0;
    if(min_gap!=expected_min)$fatal(1,"unexpected saturated acceptance: %0d",min_gap);
    $display("SDR saturation write=%0d minimum accepted-command gap=%0d clocks",writing,min_gap);
  endtask
  initial begin
    repeat(4)@(negedge clk);#1;reset=0;
    put(0,32'h12345678,15);put(25'h1000000,32'hdeca0123,15);put(25'h400,32'hcdef9012,15);put(1,32'hbabeface,15);put(25'h1ffffff,32'h45a032ff,15);
    put(1,32'h11223344,4'b0101);get(25'h1ffffff,32'h45a032ff);get(0,32'h12345678);get(25'h1000000,32'hdeca0123);get(25'h400,32'hcdef9012);get(1,32'hba22fa44);
    for(int i=0;i<100;i++)get(0,32'h12345678);
    saturation(0,8);saturation(1,7);
    if(refs<4||mode!=1)$fatal(1,"refresh coverage");
    $display("PASS board_sdr: initialization, bank/row/column extremes, masked writes, CL3 read and recurring refresh (%0d)",refs);$finish;
  end
  initial begin repeat(18000)@(posedge clk);$fatal(1,"SDR timeout");end
endmodule
