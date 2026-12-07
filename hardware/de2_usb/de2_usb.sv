module de2_usb(input wire CLOCK_50, input wire KEY0_N,
 output wire DRAM_CLK, DRAM_CKE, DRAM_CS_N, DRAM_RAS_N, DRAM_CAS_N, DRAM_WE_N,
 output wire [12:0] DRAM_ADDR, output wire [1:0] DRAM_BA,
 output wire [3:0] DRAM_DQM, inout wire [31:0] DRAM_DQ);
 wire [4:0] clocks; wire locked;
 altpll #(.intended_device_family("Cyclone IV E"), .inclk0_input_frequency(20000),
   .operation_mode("NORMAL"), .compensate_clock("CLK0"), .width_clock(5),
   .clk0_multiply_by(1), .clk0_divide_by(1), .clk1_multiply_by(1), .clk1_divide_by(1),
   .clk1_phase_shift("7500"), .port_clk0("PORT_USED"), .port_clk1("PORT_USED"),
   .port_locked("PORT_USED"), .port_areset("PORT_USED")) pll
   (.inclk({1'b0,CLOCK_50}), .areset(~KEY0_N), .clk(clocks), .locked(locked));
 assign DRAM_CLK=clocks[1];
 usb_system soc(.clk_clk(clocks[0]),.reset_reset_n(KEY0_N && locked),
   .dram_addr(DRAM_ADDR),.dram_ba(DRAM_BA),.dram_dqm(DRAM_DQM),.dram_cs_n(DRAM_CS_N),
   .dram_ras_n(DRAM_RAS_N),.dram_cas_n(DRAM_CAS_N),.dram_we_n(DRAM_WE_N),
   .dram_cke(DRAM_CKE),.dram_dq(DRAM_DQ));
endmodule
