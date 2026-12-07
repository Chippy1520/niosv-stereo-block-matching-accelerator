`timescale 1ns/1ps
// External mailbox/frame ports represent a host; CPU, firmware, generated bus,
// three cores and all SAD writes are real RTL. Not a model of USB throughput.
module tb_usb_fixture;
  localparam W=640, H=480, EYE=W*H, ARENA=6*EYE, SLOT=1;
  localparam BASE=SLOT*ARENA/4, OUTPUT_WORD=BASE+2*EYE/4;
  bit clk=0, rst_n=0;
  always #10 clk=!clk;
  bit [19:0] fa; bit [9:0] ma;
  bit fw, mw; bit [31:0] fd, md; wire [31:0] fq,mq;
  usb_fixture soc (.clk_clk(clk),.reset_reset_n(rst_n),
    .host_mailbox_address(ma),.host_mailbox_chipselect(1'b1),.host_mailbox_clken(1'b1),.host_mailbox_write(mw),.host_mailbox_writedata(md),.host_mailbox_readdata(mq),.host_mailbox_byteenable(4'hf),
    .host_frames_address(fa),.host_frames_chipselect(1'b1),.host_frames_clken(1'b1),.host_frames_write(fw),.host_frames_writedata(fd),.host_frames_readdata(fq),.host_frames_byteenable(4'hf));
  task automatic write_mb(input int off, input logic [31:0] value);
    @(negedge clk); ma=off/4; md=value; mw=1;
    @(negedge clk); mw=0;
  endtask
  task automatic read_mb(input int off,output logic [31:0] value);
    @(negedge clk); ma=off/4; @(negedge clk); value=mq;
  endtask
  task automatic expect_mb(input int off,input logic [31:0] expected);
    logic [31:0] value;read_mb(off,value);
    if(value!==expected)$fatal(1,"Mailbox byte %0d: expected %h got %h",off,expected,value);
  endtask
  task automatic await_mb(input int off,input logic [31:0] expected);
    logic [31:0] value; do begin repeat(47) @(negedge clk);read_mb(off,value);end while(value!==expected);
  endtask
  function automatic logic [31:0] word4(input int i,input int shift);
    int x,y; logic [31:0] v; x=(4*i)%W;y=(4*i)/W;
    for(int b=0;b<4;b++) v[8*b+:8]=(x+b+shift+13*y)&255;
    return v;
  endfunction
  localparam int DISP=7, EXPECTED=32'h80000000|(DISP<<15), BORDER=32'h12345678;
  int writes=0;
  always @(posedge clk) if(rst_n && soc.sad_memory_write && !soc.sad_memory_waitrequest) begin
    if(soc.sad_memory_writedata!==EXPECTED) $fatal(1,"bad SAD DMA payload");
    writes++;
  end
  initial begin
    repeat(12) @(negedge clk); rst_n=1;
    await_mb(0,32'h53414431);expect_mb(4,1); expect_mb(8,W);expect_mb(12,H); expect_mb(16,11);expect_mb(20,32); expect_mb(24,3);
    expect_mb(28,32'h08000000);expect_mb(32,ARENA);expect_mb(36,2);expect_mb(52,1);
    // Reject out-of-bounds slot before touching the bus; same sequence must not restart.
    write_mb(44,2);write_mb(40,53);await_mb(60,53);expect_mb(48,53);expect_mb(52,4);expect_mb(56,1);
    if(writes!=0)$fatal(1,"invalid slot caused output");
    for(int i=0;i<EYE/2;i++) begin @(negedge clk);fw=1;fa=BASE+i;fd=(i<EYE/4)?word4(i,0):word4(i-EYE/4,DISP);end
    // Explicit canary across the entire destination, including the untouched border.
    for(int i=0;i<EYE;i++)begin @(negedge clk);fw=1;fa=OUTPUT_WORD+i;fd=BORDER;end
    @(negedge clk);fw=0;
    write_mb(44,SLOT);write_mb(40,54);await_mb(48,54);expect_mb(52,2);await_mb(60,54);expect_mb(52,3);expect_mb(56,0);
    if(writes!=(W-41)*(H-10)) $fatal(1,"wrong DMA count %0d",writes);
    for(int i=0;i<EYE;i++) begin
      logic [31:0] want;
      @(negedge clk);fa=OUTPUT_WORD+i; @(negedge clk);
      want=(i%W<41||i/W<10)?BORDER:EXPECTED;
      if(fq!==want)$fatal(1,"frame read-back x=%0d y=%0d is %h not %h",i%W,i/W,fq,want);
    end
    $display("PASS usb_fixture: CPU ELF accepted slot 1 after bad slot, %0d valid DMA writes, %0d host words checked",writes,EYE);$finish;
  end
  initial begin repeat(4000000)@(posedge clk);$fatal(1,"firmware handshake timeout");end
endmodule
