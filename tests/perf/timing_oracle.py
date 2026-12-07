"""Validate measured edges against frame geometry, not a controller schedule."""


def validate(frame, stage):
    w, h, k, lanes, profile = (frame[n] for n in ('img_w', 'img_h', 'k', 'lanes', 'profile'))
    if min(w, h, k, lanes) < 1 or profile not in (0, 1):
        raise ValueError('invalid geometry/profile')
    width, height = max(0, w-k-lanes+2), max(0, h-k+1)
    writes = width * height
    reads = 2*((w+3)//4)*h if writes else 0
    gaps = max(0, width-1)*height
    expected = dict(writes=writes, reads=reads, responses=reads, loaded_rows=h if writes else 0,
                    interval_count=gaps)
    bins = [stage[n] for n in ('neither_issue_write', 'write_only', 'issue_only', 'issue_write_overlap')]
    expected['cycles'] = sum(bins)
    expected['write_only'] = writes + frame['write_stalls'] - stage['issue_write_overlap']
    expected['issue_only'] = (w*height if writes else 0) - stage['issue_write_overlap']
    if min(bins) < 0 or frame['cycles'] < 1:
        raise ValueError('invalid cycle bins')
    if not profile:
        expected.update(read_stalls=0, write_stalls=0, response_waits=0)
    if not gaps or not profile:
        expected.update(interval_min=1 if gaps else -1, interval_max=1 if gaps else -1, interval_sum=gaps)
    elif not (1 <= stage['interval_min'] <= stage['interval_max'] and
              gaps*stage['interval_min'] <= stage['interval_sum'] <= gaps*stage['interval_max']):
        raise ValueError('invalid accepted-write gap statistics')
    measured = {**frame, **stage}
    for key, value in expected.items():
        if measured[key] != value:
            raise ValueError(f'{w}x{h} profile {profile}: {key} measured {measured[key]}, expected {value}')
    landmarks = ('first_read', 'first_row_ready', 'kth_row_ready', 'first_scan', 'first_issue',
                 'first_ram', 'first_taps', 'first_abs', 'first_vertical', 'first_window',
                 'first_winner', 'first_offer', 'first_write', 'last_write')
    times = [measured[n] for n in landmarks]
    if (writes and not (0 < times[0] and times == sorted(times) and times[-1] <= frame['cycles'])) or (
            not writes and times != [-1]*len(times)):
        raise ValueError(f'inconsistent milestones: {dict(zip(landmarks, times))}')


def validate_trace(frame, stage, trace, golden):
    """Walk the entire golden raster; consume exactly one bus write per interior pixel."""
    w, h, k, lanes = (frame[n] for n in ('img_w', 'img_h', 'k', 'lanes'))
    first = last = lo = hi = -1
    count = total = 0
    for y in range(h):
        for x in range(w):
            word = int(next(golden), 16)
            if y < k-1 or x < k+lanes-2:
                if word != 0xdeadbeef:
                    raise ValueError(f'bad golden border ({x},{y})')
                continue
            edge, pixel, data = next(trace).split()
            edge = int(edge)
            if int(pixel) != y*w+x or int(data, 16) != word or not last < edge <= frame['cycles']:
                raise ValueError(f'bad accepted write ({x},{y}): {edge} {pixel} {data}')
            if first < 0:
                first = edge
            if x > k+lanes-2:
                gap = edge-last
                count += 1
                total += gap
                lo = gap if lo < 0 else min(lo, gap)
                hi = max(hi, gap)
            last = edge
    if next(trace, None) is not None or next(golden, None) is not None:
        raise ValueError('extra write or golden word after final pixel')
    if (first, last, lo, hi, count, total) != (frame['first_write'], frame['last_write'], stage['interval_min'],
            stage['interval_max'], stage['interval_count'], stage['interval_sum']):
        raise ValueError('trace timestamps disagree with measured intervals')
