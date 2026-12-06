# Frame controller

[Reading map](../design.md#rtl-reading-map) · [RTL](../../rtl/stereo_sad_accel.sv) · [Self-checking bench](../../tests/rtl/tb_stereo_sad_accel.sv)

Inside: [Packed stereo datapath](stereo_sad_datapath.md).

- **Lines 17–44:** Size row, word and bank counters; hold one result and one output cursor. Base registers are configuration, not live pointers.
- **Lines 46–75:** Decode the CPU register port separately from external command states. A stalled request cannot change its address or payload.
- **Lines 77–90:** A valid response loads one eye. Only SCAN issues a column; frame and row clears are separate edges.
- **Lines 93–131:** Reset the CSR state; accept a start only when idle and aligned. Initialize the output cursor at row K−1; an empty interior finishes without transfers.
- **Lines 132–151:** Request one word for each eye, in order; advance only on a response and finish loading the row before scanning it.
- **Lines 152–172:** Walk past the left border without a store. For an eligible x, wait for the computed word and hold it through write acceptance. Increment the cursor even on the last pixel to reach the next row.
- **Lines 173–185:** Drain before clearing. Rotate bank indices instead of copying rows, or set done after the final row.

<details><summary>Open the matching SystemVerilog source</summary>

```systemverilog
`timescale 1ns/1ps
`default_nettype none

module stereo_sad_accel #(
    parameter integer K = 11, IMG_W = 640, IMG_H = 480, LANES = 32
) (
    input wire clk, rst_n,
    input wire csr_write, csr_read,
    input wire [2:0] csr_address,
    input wire [31:0] csr_writedata,
    output logic [31:0] csr_readdata,
    output logic [31:0] avm_address, avm_writedata,
    output logic avm_read, avm_write,
    input wire avm_waitrequest, avm_readdatavalid,
    input wire [31:0] avm_readdata
);
    localparam integer WORDS = (IMG_W+3)/4;
    localparam integer WORD_W = WORDS <= 1 ? 1 : $clog2(WORDS);
    localparam integer X_W = IMG_W <= 1 ? 1 : $clog2(IMG_W);
    localparam integer Y_W = IMG_H <= 1 ? 1 : $clog2(IMG_H);
    localparam integer BANK_W = $clog2(K+1); // one spare
    localparam integer FIRST_X = K+LANES-2;


    typedef enum logic [3:0] {IDLE, FRAME_CLEAR, LEFT_REQ, LEFT_RESP,
        RIGHT_REQ, RIGHT_RESP, SCAN, WAIT_WINNER, WRITE_RESULT,
        ROW_CLEAR, NEXT_ROW} state_t;
    state_t state;
    logic done, config_error;
    wire busy = state != IDLE;
    logic [31:0] left_base, right_base, output_base, scratch;
    logic [31:0] left_addr, right_addr, pixel_output_addr;
    logic [31:0] result_hold;
    logic [WORD_W-1:0] word_index;
    logic [X_W-1:0] x;
    logic [Y_W-1:0] y;
    logic [BANK_W-1:0] load_bank, oldest_bank;

    wire winner_valid;
    wire [31:0] winner_record;
    wire aligned = {left_base[1:0],right_base[1:0],output_base[1:0]} == 0;
    function automatic [BANK_W-1:0] next_bank(input [BANK_W-1:0] bank);
        next_bank = bank == K ? '0 : bank + 1'b1;
    endfunction

    always_comb begin
        csr_readdata = '0;
        if (csr_read) case (csr_address)
            0: csr_readdata = {29'b0,config_error,done,busy};
            1: csr_readdata = left_base;
            2: csr_readdata = right_base;
            3: csr_readdata = output_base;
            4: csr_readdata = 32'h53414431;
            5: csr_readdata = scratch;
            default: csr_readdata = '0;
        endcase
    end

    // Request states and their registered payloads do not change on a stall.
    always_comb begin
        avm_read = 1'b0;
        avm_write = 1'b0;
        avm_address = '0;
        avm_writedata = '0;
        if (rst_n) case (state)
            LEFT_REQ: begin avm_read = 1'b1; avm_address = left_addr; end
            RIGHT_REQ: begin avm_read = 1'b1; avm_address = right_addr; end
            WRITE_RESULT: begin
                avm_write = 1'b1;
                avm_address = pixel_output_addr;
                avm_writedata = result_hold;
            end
            default: ;
        endcase
    end

    wire frame_clear = state == FRAME_CLEAR;
    wire row_clear = state == ROW_CLEAR;
    wire left_load = state == LEFT_RESP && avm_readdatavalid;
    wire right_load = state == RIGHT_RESP && avm_readdatavalid;
    wire issue_column = state == SCAN;
    stereo_sad_datapath #(.K(K), .PIXEL_W(8), .IMG_W(IMG_W), .IMG_H(IMG_H),
        .LANES(LANES), .SPARE_ROWS(1)) datapath (
        .clk(clk), .rst_n(rst_n), .frame_clear_i(frame_clear), .row_clear_i(row_clear),
        .left_write_valid_i(left_load), .right_write_valid_i(right_load),
        .write_bank_i(load_bank), .write_word_i(word_index),
        .left_write_data_i(avm_readdata), .right_write_data_i(avm_readdata),
        .read_valid_i(issue_column), .read_x_i(x), .read_y_i(y),
        .read_oldest_i(oldest_bank), .valid_o(winner_valid), .result_o(winner_record),
        .sad_o(), .disparity_o(), .x_o(), .y_o(), .row_last_o()
    );

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            state <= IDLE;
            done <= 0;
            config_error <= 0;
            left_base <= 0;
            right_base <= 0;
            output_base <= 0;
            scratch <= 0;
        end else begin
            if (csr_write && csr_address == 5) scratch <= csr_writedata;
            case (state)
                IDLE: if (csr_write) case (csr_address)
                    1: left_base <= csr_writedata;
                    2: right_base <= csr_writedata;
                    3: output_base <= csr_writedata;
                    0: if (csr_writedata[0]) begin
                        config_error <= !aligned;
                        if (aligned) begin
                            done <= 0;
                            state <= FRAME_CLEAR;
                        end
                    end
                    default: ;
                endcase
                FRAME_CLEAR: begin
                    left_addr <= left_base;
                    right_addr <= right_base;
                    // The first K-1 rows are loaded but never scanned.
                    pixel_output_addr <= output_base + 4*(K-1)*IMG_W;
                    word_index <= '0;
                    load_bank <= '0;
                    oldest_bank <= '0;
                    y <= '0;
                    // No complete window: finish without touching memory or issuing a column.
                    if (IMG_H < K || IMG_W <= FIRST_X) begin
                        done <= 1;
                        state <= IDLE;
                    end else state <= LEFT_REQ;
                end
                LEFT_REQ: if (!avm_waitrequest) state <= LEFT_RESP;
                LEFT_RESP: if (avm_readdatavalid) begin
                    left_addr <= left_addr + 4;
                    state <= RIGHT_REQ;
                end
                RIGHT_REQ: if (!avm_waitrequest) state <= RIGHT_RESP;
                RIGHT_RESP: if (avm_readdatavalid) begin
                    right_addr <= right_addr + 4;
                    if (word_index == WORDS-1) begin
                        word_index <= '0;
                        x <= '0;

                        if (y >= K-1) state <= SCAN;
                        else state <= NEXT_ROW;
                    end else begin
                        word_index <= word_index + 1'b1;
                        state <= LEFT_REQ;
                    end
                end
                SCAN: begin
                    if (x >= FIRST_X) state <= WAIT_WINNER;
                    else begin
                        x <= x + 1'b1;
                        pixel_output_addr <= pixel_output_addr + 4;
                    end
                end
                WAIT_WINNER: if (winner_valid) begin
                    result_hold <= winner_record;
                    state <= WRITE_RESULT;
                end
                WRITE_RESULT: if (!avm_waitrequest) begin
                    // Consuming the last pixel also advances to x=0 of the next row.
                    pixel_output_addr <= pixel_output_addr + 4;
                    if (x == IMG_W-1) state <= ROW_CLEAR;
                    else begin
                        x <= x + 1'b1;
                        state <= SCAN;
                    end
                end

                ROW_CLEAR: state <= NEXT_ROW;
                NEXT_ROW: if (y == IMG_H-1) begin
                    done <= 1;
                    state <= IDLE;
                end else begin
                    y <= y + 1'b1;

                    load_bank <= next_bank(load_bank);
                    if (y >= K-1) oldest_bank <= next_bank(oldest_bank);
                    state <= LEFT_REQ;
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule
`default_nettype wire
```

</details>
