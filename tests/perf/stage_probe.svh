// Pre-edge activity on edges 1..DONE. A write offer includes stalled cycles.
// The four issue/write bins partition elapsed time, not datapath latency.
longint issue_only=0, write_only=0, issue_write_overlap=0, neither_issue_write=0;
longint first_read=-1, first_row_ready=-1, kth_row_ready=-1, first_scan=-1, first_issue=-1;
longint loaded_rows=0, interval_min=-1, interval_max=-1, interval_sum=0, interval_count=0;
integer previous_write_row=-1;
longint first_ram=-1, first_taps=-1, first_abs=-1, first_vertical=-1;
longint first_window=-1, first_winner=-1, first_offer=-1;
localparam integer PXW=IMG_W<=1 ? 1 : $clog2(IMG_W), PYW=IMG_H<=1 ? 1 : $clog2(IMG_H);
localparam [1+PXW+PYW:0] TARGET={1'b1,PXW'(X0),PYW'(Y0),(X0==IMG_W-1)};
wire abs_target=dut.datapath.backend.tags[0]==TARGET;
wire vertical_target=dut.datapath.backend.tags[$clog2(K)]==TARGET;
wire abs_valid=dut.datapath.backend.g_lane[LANES-1].engine.u_column_sad.valid_pipe[0];
wire vertical_valid=dut.datapath.backend.g_lane[LANES-1].engine.column_valid;

task automatic sample_stage_edge;
    integer write_row;
    longint delta;
    if (cycles>0) begin
        case ({dut.issue_column,avm_write})
            2'b00: neither_issue_write++;
            2'b01: write_only++;
            2'b10: issue_only++;
            2'b11: issue_write_overlap++;
            default: $fatal(1,"Unknown issue/write at %0d",cycles);
        endcase
    end
    if (dut.issue_column) begin
        if (first_scan<0) first_scan=cycles;
        if (first_issue<0 && dut.x==X0 && dut.y==Y0) first_issue=cycles;
    end
    if (avm_read && !avm_waitrequest && first_read<0) first_read=cycles;
    if (dut.right_load && dut.word_index==(IMG_W+3)/4-1) begin
        loaded_rows++;
        if (loaded_rows==1) first_row_ready=cycles;
        if (loaded_rows==K) kth_row_ready=cycles;
    end
    if (avm_write && !avm_waitrequest) begin
        write_row=((avm_address-OB)/4)/IMG_W;
        if (write_row==previous_write_row) begin
            delta=cycles-last_write;
            if (!profile && delta!=1) $fatal(1,"Always-ready same-row write gap %0d at edge %0d",delta,cycles);
            if (interval_min<0 || delta<interval_min) interval_min=delta;
            if (delta>interval_max) interval_max=delta;
            interval_count++; interval_sum+=delta;
        end
        previous_write_row=write_row;
    end
endtask

// Falling-edge observation after NBA; label with preceding rising edge.
task automatic sample_stage_results;
    if (first_offer<0) begin
        if (first_ram<0 && dut.datapath.frontend.left_column_valid && dut.datapath.frontend.right_column_valid &&
            dut.datapath.frontend.pending_x==X0 && dut.datapath.frontend.pending_y==Y0) first_ram=cycles;
        if (first_taps<0 && dut.datapath.left_valid && (&dut.datapath.right_valid) &&
            dut.datapath.x==X0 && dut.datapath.y==Y0) first_taps=cycles;
        if (first_abs<0 && abs_target && abs_valid) first_abs=cycles;
        if (first_vertical<0 && vertical_target && vertical_valid) first_vertical=cycles;
        if (first_window<0 && dut.datapath.backend.engine_tag==TARGET && dut.datapath.backend.full_search) first_window=cycles;
        if (first_winner<0 && dut.winner_valid && dut.datapath.x_o==X0 && dut.datapath.y_o==Y0) first_winner=cycles;
        if (avm_write && avm_address==OB+4*(Y0*IMG_W+X0)) first_offer=cycles;
    end
endtask

task automatic report_stages;
    $write("STAGE_COUNTS issue_only=%0d write_only=%0d issue_write_overlap=%0d neither_issue_write=%0d",issue_only,write_only,issue_write_overlap,neither_issue_write);
    $write(" first_read=%0d first_row_ready=%0d kth_row_ready=%0d first_scan=%0d first_issue=%0d loaded_rows=%0d",first_read,first_row_ready,kth_row_ready,first_scan,first_issue,loaded_rows);
    $write(" interval_min=%0d interval_max=%0d interval_sum=%0d interval_count=%0d",interval_min,interval_max,interval_sum,interval_count);
    $display(" first_ram=%0d first_taps=%0d first_abs=%0d first_vertical=%0d first_window=%0d first_winner=%0d first_offer=%0d",first_ram,first_taps,first_abs,first_vertical,first_window,first_winner,first_offer);
endtask
