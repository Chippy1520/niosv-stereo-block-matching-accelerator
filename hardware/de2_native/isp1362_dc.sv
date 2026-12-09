// 50 MHz Avalon word slave: data (0), command (1), free-running ticks (2).
// Legacy ISP1362 mode selects the device controller. Cypress mode uses all HPI addresses.
module isp1362_dc #(parameter CYPRESS=0)(input wire clk, reset, input wire [1:0] address,
 input wire read,write,input wire [31:0] writedata, output wire [31:0] readdata,
 output wire waitrequest, output wire [1:0] addr, output wire cs_n,rd_n,wr_n,rst_n,
 inout wire [15:0] dq, output reg attach);
 reg [4:0] phase;
 reg writing;
 reg [1:0] port_address;
 reg [15:0] dout,din;
 reg [31:0] ticks;
 reg [20:0] startup;
 // 20 ms hardware reset then 20 ms recovery before the first access.
 assign rst_n = !reset && startup >= 1000000;
 wire ready = startup == 2000000;
 wire select_dc = CYPRESS || !address[1];
 assign waitrequest = select_dc && phase != 16;
 assign readdata = select_dc ? {16'b0,din} : ticks;
 assign addr = port_address;
 assign cs_n = !(phase >= 1 && phase <= 6);
 wire strobe = phase >= 2 && phase <= 5;
 assign rd_n = !(strobe && !writing);
 assign wr_n = !(strobe && writing);
 assign dq = writing && phase >= 1 && phase <= 7 ? dout : 16'hzzzz;
 always @(posedge clk) begin
   if (reset) begin
     attach<=0; phase<=0; ticks<=0; startup<=0; writing<=0; port_address<=0; din<=0; dout<=0;
   end else begin
     if (!CYPRESS && address==3 && write) attach<=writedata[0];
     ticks<=ticks+1'b1;
     if (!ready) startup<=startup+1'b1;
     if (phase==0) begin
       if (ready && select_dc && (read || write)) begin
         port_address<=CYPRESS ? address : {1'b1,address[0]}; writing<=write; dout<=writedata[15:0]; phase<=1;
       end
     end else if (phase==16) phase<=0;
     else phase<=phase+1'b1;
     if (phase==5 && !writing) din<=dq;
   end
 end
endmodule
