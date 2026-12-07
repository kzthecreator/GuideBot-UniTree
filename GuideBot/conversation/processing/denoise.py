"""Stateful mono 16 kHz adapter for DPDFNet2 48 kHz HR."""

from pathlib import Path

import numpy as np
from scipy.signal import firwin, lfilter

from GuideBot.robot.audio.m260c.array import pcm16

DEFAULT_MODEL = Path.home() / '.local/share/guidebot/deps/DPDFNet/dpdfnet2_48khz_hr.onnx'


class DPDFNet:
    hop = 480

    def __init__(self, model=DEFAULT_MODEL):
        import onnxruntime as ort

        if not model.is_file():
            raise ValueError(f'找不到 DPDFNet2 48 kHz HR 模型：{model}')
        options = ort.SessionOptions()
        # Small streaming hops share this CPU with serial, ASR and ROS health RPCs.
        # One non-spinning worker avoids contention without changing DSP/model state.
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.add_session_config_entry('session.intra_op.allow_spinning', '0')
        options.add_session_config_entry('session.inter_op.allow_spinning', '0')
        self.session = ort.InferenceSession(str(model), options, providers=['CPUExecutionProvider'])
        metadata = self.session.get_modelmeta().custom_metadata_map
        if (metadata.get('profile'), metadata.get('hop_length')) != ('dpdfnet2_48khz_hr', '480'):
            raise ValueError('需要原生 48 kHz 的 DPDFNet2 HR 流式模型。')
        self.spec_name, self.state_name = [tensor.name for tensor in self.session.get_inputs()]
        self.initial_state = np.zeros(int(metadata['state_size']), np.float32)
        norms = np.fromstring(metadata['erb_norm_init'] + ',' + metadata['spec_norm_init'],
                              sep=',', dtype=np.float32)
        self.initial_state[:len(norms)] = norms
        self.filter = firwin(63, 1/3).astype(np.float32)
        self.up_filter = 3 * self.filter
        self.window = np.sin(np.pi/2 * np.sin(np.pi*(np.arange(2*self.hop)+.5)/(2*self.hop))**2).astype(np.float32)
        self.reset()

    def reset(self):
        self.state = self.initial_state.copy()
        self.up_state = np.zeros(len(self.filter)-1, np.float32)
        self.down_state = self.up_state.copy()
        self.pending = np.empty(0, np.float32)
        self.previous = np.zeros(self.hop, np.float32)
        self.tail = self.previous.copy()

    def process(self, samples):
        if not len(samples):
            return np.empty(0, dtype='<i2')
        up = np.zeros(3*len(samples), np.float32)
        up[::3] = samples.astype(np.float32) / 32768
        high, self.up_state = lfilter(self.up_filter, [1], up, zi=self.up_state)
        joined = np.concatenate((self.pending, high.astype(np.float32)))
        complete = len(joined) // self.hop * self.hop
        self.pending = joined[complete:].copy()
        if not complete:
            return np.empty(0, dtype='<i2')
        output = np.empty(complete, np.float32)
        for start in range(0, complete, self.hop):
            chunk = joined[start:start+self.hop]
            spectrum = np.fft.rfft(np.concatenate((self.previous, chunk)) * self.window)
            spectrum = np.stack((spectrum.real, spectrum.imag), axis=-1).astype(np.float32)
            enhanced, self.state = self.session.run(None, {
                self.spec_name: spectrum[None, None, :, :],
                self.state_name: self.state,
            })
            bins = enhanced.reshape(-1, 2)
            frame = np.fft.irfft(bins[:, 0] + 1j*bins[:, 1]).astype(np.float32) * self.window
            output[start:start+self.hop] = self.tail + frame[:self.hop]
            self.tail = frame[self.hop:]
            self.previous = chunk
        low, self.down_state = lfilter(self.filter, [1], output, zi=self.down_state)
        return pcm16(low[::3] * 32768)
