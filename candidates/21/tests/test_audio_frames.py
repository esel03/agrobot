"""R-056, R-057, V-02: synthetic PCM only, not a transport test."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


PROFILE = dict(codec='pcm_s16', sample_rate=16000, sample_width_bits=16,
               channels=1, frame_ms=20, byte_order='little')
A = ((-32768, -1, 0, 1, 32767) * 64,
     bytes.fromhex('00 80 ff ff 00 00 01 00 ff 7f') * 64)
# Non-periodic reference to expose permutations of whole sample blocks.
RAMP = tuple(-30000 + 187 * i for i in range(320))
B = (RAMP, b''.join(n.to_bytes(2, 'little', signed=True) for n in RAMP))
SILENCE = ((0,) * 320, bytes(640))


class AudioFrameTests(unittest.TestCase):
    def setUp(self):
        try:
            import agrobot.audio_frames as audio
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.audio_frames':
                raise
            self.fail('До DEV отсутствует agrobot/audio_frames.py')
        self.audio = audio
        self.fmt = audio.AudioFormat(**PROFILE)
        self.assertTrue(issubclass(audio.AudioFrameError, ValueError))

    def reject(self, pattern, function, *args):
        with self.assertRaisesRegex(self.audio.AudioFrameError, '(?i)' + pattern) as caught:
            function(*args)
        message = str(caught.exception)
        for data in args[:-1]:
            if data:
                self.assertNotIn(repr(data[:5]), message)
                self.assertNotIn(repr(data), message)
                if isinstance(data, bytes) and len(data) >= 10:
                    self.assertNotIn(data[:10].hex(), message.lower().replace(' ', ''))
                elif isinstance(data, (tuple, list)) and len(data) >= 5:
                    self.assertNotIn(', '.join(map(str, data[:5])), message)

    def test_control_profile_is_immutable(self):
        self.assertIsNone(self.audio.validate_format(self.fmt))
        for field, value in PROFILE.items():
            with self.subTest(field=field):
                with self.assertRaises((AttributeError, TypeError)):
                    setattr(self.fmt, field, None)
                self.assertEqual(getattr(self.fmt, field), value)

    def test_decode_signed_little_endian(self):
        for samples, payload in (A, B, SILENCE):
            with self.subTest(first=samples[0]):
                result = self.audio.decode_frame(payload, self.fmt)
                self.assertIs(type(result), tuple)
                self.assertTrue(all(type(n) is int for n in result))
                self.assertEqual(result, samples)

    def test_encode_signed_little_endian(self):
        for samples, payload in (A, B, SILENCE):
            with self.subTest(first=samples[0]):
                result = self.audio.encode_frame(samples, self.fmt)
                self.assertIs(type(result), bytes)
                self.assertEqual(result, payload)

    def test_both_round_trips(self):
        encode, decode = self.audio.encode_frame, self.audio.decode_frame
        for samples, payload in (A, B, SILENCE):
            with self.subTest(first=samples[0]):
                self.assertEqual(decode(encode(samples, self.fmt), self.fmt), samples)
                self.assertEqual(encode(decode(payload, self.fmt), self.fmt), payload)

    def test_single_profile_mismatch(self):
        cases = (
            ('codec', ('alaw', b'pcm_s16'), 'codec|кодек'),
            ('sample_rate', (8000, 16000.0, '16000'), 'rate|частот'),
            ('sample_width_bits', (8, 16.0, '16'), 'width|bit|разряд|бит'),
            ('channels', (2, True, 1.0, '1'), 'channel|канал'),
            ('frame_ms', (10, 20.0, '20'), 'frame_ms|duration|ms|длитель|мс'),
            ('byte_order', ('big', b'little'), 'order|endian|поряд'),
        )
        for field, variants, pattern in cases:
            for value in variants:
                for name, args in (('validate_format', ()), ('decode_frame', (A[1],)),
                                   ('encode_frame', (A[0],))):
                    with self.subTest(field=field, value=value, function=name):
                        fmt = self.audio.AudioFormat(**{**PROFILE, field: value})
                        self.reject(pattern, getattr(self.audio, name), *args, fmt)

    def test_payload_size(self):
        for size in (0, 1, 638, 639, 641, 642, 1280):
            with self.subTest(size=size):
                self.reject('payload|size|length|byte|640|размер|длин|байт',
                            self.audio.decode_frame, (A[1] * 2)[:size], self.fmt)
                self.assertEqual(self.audio.decode_frame(bytes(640), self.fmt), SILENCE[0])

    def test_sample_count(self):
        for count in (0, 1, 319, 321, 640):
            with self.subTest(count=count):
                self.reject('sample|count|length|size|320|отсч|числ|размер|длин',
                            self.audio.encode_frame, (A[0] * 2)[:count], self.fmt)

    def test_sample_range_and_type(self):
        for value in (-32769, 32768, 0.0, 1.25, True, False, '1'):
            for index in (0, 160, 319):
                with self.subTest(value=value, index=index):
                    samples = B[0][:index] + (value,) + B[0][index + 1:]
                    self.reject('sample|отсч|сэмпл|семпл|pcm|int16',
                                self.audio.encode_frame, samples, self.fmt)

    def test_no_container_coercion(self):
        for value in (bytearray(A[1]), memoryview(A[1]), 'x' * 640):
            with self.subTest(payload=type(value)):
                self.reject('payload|bytes|байт|кадр', self.audio.decode_frame, value, self.fmt)
        with self.subTest(samples=list):
            self.reject('sample|tuple|кортеж|отсч', self.audio.encode_frame, list(A[0]), self.fmt)

    def test_interleaving_and_recovery(self):
        for first, other in ((A, B), (B, A)):
            for decode_first in (True, False):
                with self.subTest(first=first[0][0], decode_first=decode_first):
                    good, bad = self.audio.decode_frame, self.audio.encode_frame
                    source, expected = first[1], first[0]
                    neighbor, target = other
                    if not decode_first:
                        good, bad = bad, good
                        source, expected = first
                        neighbor, target = other[1], other[0]
                    self.assertEqual(good(source, self.fmt), expected)
                    self.assertEqual(bad(neighbor, self.fmt), target)
                    self.reject('sample|payload|size|length|byte|320|640|отсч|длин|размер|байт',
                                bad, neighbor[:-1], self.fmt)
                    self.assertEqual(good(source, self.fmt), expected)
                    self.assertEqual(bad(neighbor, self.fmt), target)

    def test_parallel_streams(self):
        # Synchronize starts, not completion order. Check in the main thread.
        with ThreadPoolExecutor(max_workers=2) as pool:
            for left, right in ((A, B), (B, A)):
                for pair in (('decode', 'encode'), ('encode', 'decode'),
                             ('decode', 'decode'), ('encode', 'encode')):
                    with self.subTest(first=left[0][0], directions=pair):
                        gate = Barrier(2, timeout=5)

                        def run(direction, frame):
                            function = getattr(self.audio, direction + '_frame')
                            data = frame[1] if direction == 'decode' else frame[0]
                            results = []
                            for _ in range(8):
                                gate.wait()
                                results.append(function(data, self.fmt))
                            return results

                        jobs = [(pool.submit(run, direction, frame),
                                 frame[0] if direction == 'decode' else frame[1])
                                for direction, frame in zip(pair, (left, right))]
                        for job, expected in jobs:
                            for result in job.result():
                                self.assertEqual(result, expected)
