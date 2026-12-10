"""Read 16 ms packets independently of DSP and network work."""
import queue
import threading
import time

from .device import blocks, raw_audio

CAPTURE_FRAMES = 256
CAPTURE_QUEUE_PACKETS = 128


def microphone_packets(stopping, stats, *, control=None, data=None, trace=None):
    if stopping.is_set():
        return
    stats['capture_packet_samples']=CAPTURE_FRAMES
    stats['capture_packet_ms']=CAPTURE_FRAMES/16
    stats['capture_queue_budget_ms']=CAPTURE_QUEUE_PACKETS*CAPTURE_FRAMES/16
    packets = queue.Queue(maxsize=CAPTURE_QUEUE_PACKETS)
    finished = threading.Event()

    def enqueue(value):
        if packets.full():
            try:
                packets.get_nowait()
                stats['capture_packets_dropped'] = stats.get('capture_packets_dropped', 0) + 1
            except queue.Empty:
                pass
        packets.put_nowait(value)
        stats['capture_queue_peak_packets'] = max(stats.get('capture_queue_peak_packets', 0), packets.qsize())

    def read():
        try:
            with raw_audio(control, data) as device:
                device.trace = trace
                for seq, block in enumerate(blocks(device, CAPTURE_FRAMES)):
                    if stopping.is_set() or finished.is_set():
                        break
                    enqueue((seq, block, time.monotonic()))
        except Exception as error:
            if not stopping.is_set() and not finished.is_set():
                enqueue(error)

    reader = threading.Thread(target=read, name='m260c-serial', daemon=True)
    reader.start()
    try:
        while not stopping.is_set():
            try:
                packet = packets.get(timeout=.1)
            except queue.Empty:
                # Stop may be requested while get() is waiting. The reader's
                # normal shutdown is not a capture failure in that interval.
                if stopping.is_set():
                    return
                if not reader.is_alive():
                    raise RuntimeError('M260C capture thread ended without a stop request')
                continue
            if isinstance(packet, Exception):
                raise RuntimeError('M260C capture failed: ' + str(packet)) from packet
            yield packet
    finally:
        finished.set()
        reader.join(timeout=10)
        if reader.is_alive():
            raise RuntimeError('M260C serial reader did not stop')
