"""Time a Chrome extension renderer identified by a trace mark in its offscreen page."""
import asyncio
from time import monotonic
from uuid import uuid4

import psutil


async def identify_offscreen(cdp, offscreen):
    marker = 'qa_offscreen_cpu_' + uuid4().hex
    done = asyncio.Event()
    pids = set()

    def collected(event):
        for entry in event['value']:
            if entry.get('name') == marker:
                pids.add(entry['pid'])

    def complete(_):
        done.set()

    cdp.on('Tracing.dataCollected', collected)
    cdp.on('Tracing.tracingComplete', complete)
    try:
        await cdp.send('Tracing.start', {
            'categories': 'blink.user_timing', 'transferMode': 'ReportEvents',
        })
        try:
            await offscreen.js(f'performance.mark("{marker}"); performance.clearMarks("{marker}"); true')
        finally:
            await cdp.send('Tracing.end')
        await asyncio.wait_for(done.wait(), 8)
    finally:
        cdp.remove_listener('Tracing.dataCollected', collected)
        cdp.remove_listener('Tracing.tracingComplete', complete)
    if len(pids) != 1:
        raise RuntimeError(f'Expected one PID for offscreen trace mark, observed {sorted(pids)}')
    pid = pids.pop()
    processes = (await cdp.send('SystemInfo.getProcessInfo'))['processInfo']
    if not any(row['id'] == pid and row['type'] == 'renderer' for row in processes):
        raise RuntimeError(f'Trace mark is outside the live Chrome renderer list: {pid}')
    return psutil.Process(pid)


def cpu_snapshot(process):
    cpu = process.cpu_times()
    return monotonic(), cpu.user + cpu.system


def elapsed_cpu(process, start):
    wall, spent = cpu_snapshot(process)
    wall -= start[0]
    spent -= start[1]
    if wall <= 0 or spent < 0:
        raise RuntimeError('Inconsistent process CPU interval')
    return {'pid': process.pid, 'wallSeconds': wall, 'cpuSeconds': spent,
            'oneCorePercent': 100 * spent / wall,
            'scope': 'Whole Chrome renderer containing the offscreen processor, under real-tab playback. '
                     'Includes tasks sharing the renderer and QA observer. Includes all renderer threads. '
                     'Excludes the separate Chrome audio service, GPU, video page and physical output.'}
