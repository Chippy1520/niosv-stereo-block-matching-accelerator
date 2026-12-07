# Frame controller

[Reading map](../design.md#rtl-reading-map) · [RTL](../../rtl/stereo_sad_accel.sv) · [Self-checking bench](../../tests/rtl/tb_stereo_sad_accel.sv)

Inside: [Packed stereo datapath](stereo_sad_datapath.md).

- **Lines 17–51:** `FIRST_X` is the first eligible column. The result ring has a power-of-two depth of at least `ISSUE_TO_WINNER + 3`: two edges for enqueue and first acceptance, plus room to issue without borrowing a credit from the current bus edge. Each pointer has an extra wrap bit to distinguish full from empty.
- **Lines 53–98:** Reads use request/response states. Both `SCAN` and `DRAIN` can present the oldest produced word for writing. Only `SCAN && !full` issues a column; a full ring does not depend on `waitrequest` to decide issue on that edge.
- **Lines 100–114:** Three events can coincide. An eligible issue increments `reserved`; `winner_valid` fills `results[produced]` (low index bits) and advances `produced`; only an accepted write advances `retired`. Thus outstanding reservations include both in-flight and queued words. Border issues warm the datapath without reserving space.
- **Lines 116–155:** The write cursor advances four bytes per accepted word. An aligned start initializes it at the first interior position; an empty interior completes without memory traffic.
- **Lines 156–174:** Fetch the left word, then its right partner; finish loading the row before scanning it.
- **Lines 175–195:** The issue cursor advances independently of write acceptance. After the final issue, `DRAIN` waits until the accepted write retires the last reservation. A separate `ROW_CLEAR` skips the next left border; `NEXT_ROW` rotates banks or sets `done`.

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
    localparam integer MIN_LEVELS = LANES > 1 ? $clog2(LANES) : 1;
    localparam integer ISSUE_TO_WINNER = 3 + $clog2(K) + MIN_LEVELS;
    // Two edges to enqueue/accept; one spare credit keeps issue independent of waitrequest.
    localparam integer SLOT_W = $clog2(ISSUE_TO_WINNER + 2 + 1);

    typedef enum logic [3:0] {IDLE, FRAME_CLEAR, LEFT_REQ, LEFT_RESP,
        RIGHT_REQ, RIGHT_RESP, SCAN, DRAIN, ROW_CLEAR, NEXT_ROW} state_t;
    state_t state;
    logic done, config_error;
    wire busy = state != IDLE;
    logic [31:0] left_base, right_base, output_base, scratch;
    logic [31:0] left_addr, right_addr, pixel_output_addr;
    logic [WORD_W-1:0] word_index;
    logic [X_W-1:0] x;
    logic [Y_W-1:0] y;
    logic [BANK_W-1:0] load_bank, oldest_bank;

    wire winner_valid;
    wire [31:0] winner_record;
    // Reserve a slot at issue, fill it at winner, release it only on bus acceptance.
    logic [31:0] results [0:(1 << SLOT_W)-1];
    logic [SLOT_W:0] reserved, produced, retired;
    wire full = reserved == {~retired[SLOT_W], retired[SLOT_W-1:0]};
    wire wrote = avm_write && !avm_waitrequest;
    wire [SLOT_W:0] next_retired = retired + 1'b1;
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
            SCAN, DRAIN: begin
                avm_write = produced != retired;
                avm_address = pixel_output_addr;
                avm_writedata = results[retired[SLOT_W-1:0]];
            end
            default: ;
        endcase
    end

    wire frame_clear = state == FRAME_CLEAR;
    wire row_clear = state == ROW_CLEAR;
    wire left_load = state == LEFT_RESP && avm_readdatavalid;
    wire right_load = state == RIGHT_RESP && avm_readdatavalid;
    wire issue_column = state == SCAN && !full;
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

    // Each pointer has one extra wrap bit. No reset is needed for invalid slots.
    always_ff @(posedge clk) begin
        if (!rst_n || frame_clear) begin
            reserved <= '0;
            produced <= '0;
            retired <= '0;
        end else begin
            if (issue_column && x >= FIRST_X) reserved <= reserved + 1'b1;
            if (winner_valid) begin
                results[produced[SLOT_W-1:0]] <= winner_record;
                produced <= produced + 1'b1;
            end
            if (wrote) retired <= next_retired;
        end
    end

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
            if (wrote) pixel_output_addr <= pixel_output_addr + 4;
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
                    pixel_output_addr <= output_base + 4*((K-1)*IMG_W + FIRST_X);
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
                SCAN: if (issue_column) begin
                    if (x == IMG_W-1) state <= DRAIN;
                    else x <= x + 1'b1;
                end
                // No further issue. Drain through acceptance, not just winner_valid.
                DRAIN: if (wrote && next_retired == reserved) state <= ROW_CLEAR;
                ROW_CLEAR: begin
                    pixel_output_addr <= pixel_output_addr + 4*FIRST_X;
                    state <= NEXT_ROW;
                end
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
