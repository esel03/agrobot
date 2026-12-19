"""Частный тракт Т: V-27 (сеть), V-28 (порядок), V-02 (медиа и модели)."""

import unittest
from copy import deepcopy
from types import MappingProxyType


RUN = 'probe-A'
FIELDS = {
    'boundary': dict(network='wifi', public_sip=False, public_rtp=False, public_ari=False),
    'registration': dict(internal_pjsip=True, client='linphone', device='iphone',
                         external_operator=False),
    'echo': dict(foreground=True, sim=False),
    'media': dict(ari=True, external_media=True, ws_rx=True, ws_tx=True),
    'phrase': dict(prerecorded=True, models=False),
    'interrupt': dict(output_stopped=True, input_continues=True, models=False),
    'models': dict(vad='local', stt='local', llm='local', tts='local'),
}
STEPS = tuple(FIELDS)


def journal(run_id=RUN):
    return [dict(run_id=run_id, step=step, ok=True, **fields)
            for step, fields in FIELDS.items()]


class EchoEvidenceTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.echo_evidence import validate_echo_evidence
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.echo_evidence':
                raise
            self.fail('До DEV отсутствует agrobot/echo_evidence.py')
        self.validate = validate_echo_evidence

    def check(self, events, expected, run_id=RUN):
        before = deepcopy(events)
        for _ in range(2):
            self.assertEqual(self.validate(run_id, events), expected)
            self.assertEqual(events, before)

    def test_complete_private_runs(self):
        for network in ('wifi', 'tailscale'):
            with self.subTest(network=network):
                events = journal()
                events[0]['network'] = network
                self.check(events, ())
                events[2].update(models=True, extra={'trace': [1, 2]})
                self.check(events, ())
                readonly = tuple(map(MappingProxyType, events))
                self.assertEqual(self.validate(RUN, readonly), ())

    def test_each_step_constraint(self):
        alternatives = {'wifi': 'public', 'linphone': 'other', 'iphone': 'android',
                        'local': 'cloud'}
        for i, step in enumerate(STEPS):
            for field, required in FIELDS[step].items():
                if isinstance(required, bool):
                    wrong = (not required, int(required), str(required).lower())
                else:
                    wrong = (alternatives[required], required.upper(), 1, [])
                for value in (*wrong, None):
                    with self.subTest(step=step, field=field, value=value):
                        events = journal()
                        events[i][field] = value
                        self.check(events, (f'invalid:{step}',))
                with self.subTest(step=step, absent=field):
                    events = journal()
                    del events[i][field]
                    self.check(events, (f'invalid:{step}',))

    def test_missing_in_contract_order(self):
        for kept in ((), ('echo',), *(tuple(s for s in STEPS if s != omitted)
                                      for omitted in STEPS)):
            with self.subTest(kept=kept):
                events = [e for e in journal() if e['step'] in kept]
                self.check(events, tuple(f'missing:{s}' for s in STEPS if s not in kept))

    def test_adjacent_inversions(self):
        for i, (left, right) in enumerate(zip(STEPS, STEPS[1:])):
            with self.subTest(left=left, right=right):
                events = journal()
                events[i], events[i + 1] = events[i + 1], events[i]
                before = deepcopy(events)
                # Контракт не выбирает между ранним и запоздавшим шагом пары.
                early, late = f'order:{right}', f'order:{left}'
                result = self.validate(RUN, events)
                self.assertIn(result, ((early,), (late,), (early, late)))
                self.assertEqual(events, before)
                self.check(events, result)

    def test_repeated_step(self):
        for i, step in enumerate(STEPS):
            with self.subTest(step=step):
                events = journal()
                events[i:i] = [events[i].copy(), events[i].copy()]
                self.check(events, (f'duplicate:{step}',))

    def test_unsuccessful_step(self):
        for i, step in enumerate(STEPS):
            with self.subTest(step=step):
                events = journal()
                events[i]['ok'] = False
                self.check(events, (f'failed:{step}',))

    def test_foreign_media(self):
        for other in (RUN.lower(), RUN + ' ', 'probe-B'):
            with self.subTest(other=other):
                events = journal()
                events[3]['run_id'] = other
                self.check(events, ('mixed_run', 'missing:media'))
                self.check(journal(other), (), other)

    def test_unknown_step(self):
        for step in ('MEDIA', 'other'):
            with self.subTest(step=step):
                events = journal()
                events[3]['step'] = step
                self.check(events, ('unknown_step', 'missing:media'))

    def test_malformed_record(self):
        for record in (None, 1, [], 'media', {}):
            with self.subTest(record=record):
                events = journal()
                events[3] = record
                self.check(events, ('invalid_event', 'missing:media'))
        for field in ('ok', 'run_id', 'step'):
            with self.subTest(absent=field):
                events = journal()
                del events[3][field]
                self.check(events, ('invalid_event', 'missing:media'))

    def test_strict_envelope_and_recovery(self):
        for field, values in [('ok', (1, 0, 'True', 'false', None, [])),
                              ('run_id', ('', 1, None, [])),
                              ('step', (None, 1, []))]:
            for value in values:
                with self.subTest(field=field, value=value):
                    events = journal()
                    events[3][field] = value
                    self.check(events, ('invalid_event', 'missing:media'))
                    self.check(journal(), ())
                    self.check(journal('next'), (), 'next')

    def test_empty_requested_run_cannot_succeed(self):
        self.check(journal(''), ('invalid_event', *(f'missing:{s}' for s in STEPS)), '')

    def test_discovery_order_and_unique_codes(self):
        events = journal()
        events[0]['public_rtp'] = True
        events[1]['run_id'] = 'another'
        events[2]['ok'] = False
        events[3] = None
        events[4]['step'] = 'other'
        events[5]['run_id'] = 'another'
        events[6].update(vad='remote', tts='remote')
        self.check(events, ('invalid:boundary', 'mixed_run', 'failed:echo',
                            'invalid_event', 'unknown_step', 'invalid:models',
                            'missing:registration', 'missing:media', 'missing:phrase',
                            'missing:interrupt'))

    def test_rejected_entries_do_not_reserve_media(self):
        for rejected, code in [(dict(run_id='other'), 'mixed_run'),
                               (dict(ok=1), 'invalid_event'),
                               (dict(step='extra'), 'unknown_step')]:
            for position in (3, 4):
                with self.subTest(code=code, position=position):
                    events = journal()
                    events.insert(position, {**events[3], **rejected})
                    self.check(events, (code,))
