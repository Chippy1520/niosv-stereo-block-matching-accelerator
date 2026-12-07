// DE2-115: two x16 devices in parallel. 50 MHz, BL1, CL3, closed page.
// Commands/data registered at sys rising edge; DRAM samples half a cycle later.
module board_sdr(input wire clk, reset, input wire [24:0] address,
 input wire read,write,input wire [31:0] writedata,input wire [3:0] byteenable,
 output wire waitrequest,output reg [31:0] readdata,output reg readdatavalid,
 output reg [12:0] addr, output reg [1:0] ba,output reg [3:0] dqm,
 output wire cs_n,ras_n,cas_n,we_n,cke,inout wire [31:0] dq);
 localparam NOP=3'b111, PRE=3'b010, REF=3'b001, MODE=3'b000,
            ACT=3'b011, RD=3'b101, WR=3'b100;
 reg [2:0] cmd;
 assign {ras_n,cas_n,we_n}=cmd;
 assign cs_n=0; assign cke=1;
 reg oe; reg [31:0] data; assign dq=oe?data:32'bz;
 typedef enum logic [3:0] {POWER,INIT_REF1,INIT_REF2,INIT_MODE,IDLE,COLUMN,CAPTURE,RECOVER} state_t;
 state_t state; reg [13:0] delay_count; reg [8:0] refresh_age;
 reg [9:0] col; reg wr; reg [3:0] mask;
 wire refresh_due=refresh_age>=350; // reserve margin before 7.8125 us @ 50 MHz
 assign waitrequest=(state!=IDLE)||refresh_due||reset;
 always @(posedge clk) begin
   if(reset) begin
     state<=POWER; delay_count<=10000; refresh_age<=0; cmd<=NOP; oe<=0;
     addr<=0; ba<=0; dqm<=0; readdatavalid<=0; readdata<=0;
   end else begin
     cmd<=NOP; oe<=0; readdatavalid<=0; dqm<=0;
     if (!refresh_due) refresh_age<=refresh_age+1'b1;
     if(delay_count!=0) delay_count<=delay_count-1'b1;
     else case(state)
       POWER: begin cmd<=PRE; addr<=13'h400; delay_count<=1; state<=INIT_REF1; end
       INIT_REF1: begin cmd<=REF; delay_count<=4; state<=INIT_REF2; end
       INIT_REF2: begin cmd<=REF; delay_count<=4; state<=INIT_MODE; end
       INIT_MODE: begin cmd<=MODE; ba<=0; addr<=13'h030; delay_count<=1; state<=RECOVER; refresh_age<=0; end
       IDLE: if(refresh_due) begin cmd<=REF; refresh_age<=0; delay_count<=4; state<=RECOVER; end
             else if(read||write) begin
               cmd<=ACT; addr<=address[22:10]; ba<=address[24:23];
               col<=address[9:0]; wr<=write; data<=writedata; mask<=~byteenable;
               delay_count<=1; state<=COLUMN;
             end
       COLUMN: begin addr<={2'b0,1'b1,col}; cmd<=wr?WR:RD; oe<=wr;
         dqm<=wr?mask:4'b0; delay_count<=3;
        if(wr) state<=RECOVER; else state<=CAPTURE; end
       CAPTURE: begin readdata<=dq; readdatavalid<=1; state<=RECOVER; end
       RECOVER: state<=IDLE;
       default: state<=POWER;
     endcase
   end
 end
endmodule
