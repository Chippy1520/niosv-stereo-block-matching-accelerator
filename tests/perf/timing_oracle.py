"""Independent edge predictions for an aligned START; no trace or pixel inputs."""


def predict(w, h, k, lanes, profile) -> dict:
    """START is edge 0. Landmarks are sampling edges, or None if absent:

    first_read: first accepted bus read; first_row_ready, kth_row_ready: final
    right response for row 1 and row k respectively (rows numbered from 1);
    first_scan, first_eligible_issue: first SCAN and first result-producing SCAN;
    first_write, last_write: accepted writes; done: edge setting DONE.

    load_min, load_max, load_total count clocks per loaded row (first LEFT_REQ
    attempt through final RIGHT_RESP inclusive). active_total counts clocks from
    first SCAN through last accepted write inclusive, summed over scanned rows.
    control_total counts FRAME_CLEAR, ROW_CLEAR and NEXT_ROW. These three
    disjoint totals cover edges 1..done. write_spacing maps same-row accepted
    write edge differences to frequencies. No samples gives {}, absent load
    extrema are None, and empty totals are zero.
    """
    if any(type(n) is not int or n < 1 for n in (w, h, k, lanes)):
        raise ValueError('w, h, k, lanes must be positive integers')
    if profile not in (0, 1):
        raise ValueError('profile must be 0 or 1')

    def accept(edge):
        while profile and (edge % 7 < 2 or edge % 11 == 4):
            edge += 1
        return edge

    result = dict.fromkeys(('first_read', 'first_row_ready', 'kth_row_ready',
                            'first_scan', 'first_eligible_issue', 'first_write',
                            'last_write', 'load_min', 'load_max'))
    result.update(done=1, load_total=0, active_total=0, control_total=1,
                  write_spacing={})
    prefix = k + lanes - 2  # columns issued without waiting for a result
    if h < k or w <= prefix:
        return result

    reads_per_row = 2 * ((w + 3) // 4)
    response_delay = 3 if profile else 1
    # Registered winner after issue + frontend + reduction + sum + comparison.
    winner_delay = 2 + (k - 1).bit_length() + 1 + max(1, (lanes - 1).bit_length())
    start = 2  # first request attempt after FRAME_CLEAR on edge 1
    result['first_read'] = accept(start)
    spacing = result['write_spacing']
    for row in range(1, h + 1):
        request = start
        for _ in range(reads_per_row):
            request = accept(request) + response_delay + 1
        ready = request - 1
        load = request - start
        result['load_total'] += load
        result['load_min'] = load if row == 1 else min(load, result['load_min'])
        result['load_max'] = load if row == 1 else max(load, result['load_max'])
        if row == 1:
            result['first_row_ready'] = ready
        end = ready
        if row >= k:
            scan = ready + 1
            issue = scan + prefix
            if row == k:
                result.update(kth_row_ready=ready, first_scan=scan,
                              first_eligible_issue=issue)
            previous = None  # deliberately omit cross-row gaps
            for _ in range(w - prefix):
                # Controller samples winner one edge later; bus writes the next.
                write = accept(issue + winner_delay + 2)
                if previous is not None:
                    gap = write - previous
                    spacing[gap] = spacing.get(gap, 0) + 1
                elif row == k:
                    result['first_write'] = write
                previous = write
                issue = write + 1
            result['last_write'] = previous
            result['active_total'] += previous - scan + 1
            end = previous + 1  # ROW_CLEAR
            result['control_total'] += 1
        result['control_total'] += 1  # NEXT_ROW, also sets DONE on last row
        result['done'] = end + 1
        start = end + 2
    return result


def _self_check():
    # One word each side: p0 accepts at 2,4; p1 at 2,6. Winner follows
    # the sole issue by four clocks, then capture, then accepted write.
    for profile, ready, scan, write, done in [(0, 5, 6, 12, 14), (1, 9, 10, 16, 18)]:
        assert predict(1, 1, 1, 1, profile) == dict(
            first_read=2, first_row_ready=ready, kth_row_ready=ready,
            first_scan=scan, first_eligible_issue=scan, first_write=write,
            last_write=write, done=done, load_min=ready-1, load_max=ready-1,
            load_total=ready-1, active_total=7, control_total=3, write_spacing={})
    for args in [(4, 1, 2, 1, 0), (2, 3, 2, 2, 1)]:
        empty = predict(*args)
        for key in ('first_read', 'first_row_ready', 'kth_row_ready', 'first_scan',
                    'first_eligible_issue', 'first_write', 'last_write', 'load_min', 'load_max'):
            assert empty.pop(key) is None
        assert empty == dict(done=1, load_total=0, active_total=0, control_total=1, write_spacing={})


if __name__ == '__main__':
    _self_check()
