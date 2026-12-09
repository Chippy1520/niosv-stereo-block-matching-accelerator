module de2_native(input wire CLOCK_50, input wire KEY0_N,
 inout wire [15:0] OTG_DATA, output wire [1:0] OTG_ADDR,
`ifndef CYPRESS_USB
 output wire [1:0] OTG_DACK_N,
`endif
 output wire OTG_CS_N,OTG_WR_N,OTG_RD_N,OTG_RST_N,
`ifndef CYPRESS_USB
 output wire OTG_FSPEED,OTG_LSPEED,
`endif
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
 wire attach;
`ifndef CYPRESS_USB
 assign OTG_DACK_N=2'b11; // PIO only
 assign OTG_FSPEED=attach ? 1'b1 : 1'bz; // R93 (1.5k to D+), Rev B sheet 20
 assign OTG_LSPEED=1'bz; // do not pull D- up or down
`endif
 native_system soc(.usb_attach(attach),.usb_addr(OTG_ADDR),.usb_cs_n(OTG_CS_N),.usb_rd_n(OTG_RD_N),
   .usb_wr_n(OTG_WR_N),.usb_rst_n(OTG_RST_N),.usb_dq(OTG_DATA),.clk_clk(clocks[0]),.reset_reset_n(KEY0_N && locked),
   .dram_addr(DRAM_ADDR),.dram_ba(DRAM_BA),.dram_dqm(DRAM_DQM),.dram_cs_n(DRAM_CS_N),
   .dram_ras_n(DRAM_RAS_N),.dram_cas_n(DRAM_CAS_N),.dram_we_n(DRAM_WE_N),
   .dram_cke(DRAM_CKE),.dram_dq(DRAM_DQ));
endmodule
