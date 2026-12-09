`timescale 1ns/1ps
`default_nettype none
// Platform Designer requires the status bus alongside writeresponsevalid.
// SAD2 observes completion, not status; targets must guarantee successful writes.
module stereo_sad_burst_pd #(
    parameter integer K=11, IMG_W=640, IMG_H=480, LANES=32
) (
    input wire clk, rst_n, csr_write, csr_read,
    input wire [2:0] csr_address,
    input wire [31:0] csr_writedata,
    output wire [31:0] csr_readdata,
    output wire [31:0] rd_address,
    output wire [3:0] rd_burstcount,
    output wire rd_read,
    input wire rd_waitrequest, rd_readdatavalid,
    input wire [31:0] rd_readdata,
    output wire [31:0] wr_address, wr_writedata,
    output wire [3:0] wr_burstcount,
    output wire wr_write,
    input wire wr_waitrequest, wr_writeresponsevalid,
    input wire [1:0] wr_response
);
    stereo_sad_burst #(.K(K), .IMG_W(IMG_W), .IMG_H(IMG_H), .LANES(LANES)) core (.*);
endmodule
`default_nettype wire
