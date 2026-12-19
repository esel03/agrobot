"""ROUTE 35: R-092 (источник), R-127 (шкала), R-128 (вызов без секретов)."""

import unittest
from copy import deepcopy
from dataclasses import fields, is_dataclass, replace
from itertools import product


class EvidenceTimelineTests(unittest.TestCase):
    def setUp(self):
        try:
            import agrobot.evidence_timeline as api
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.evidence_timeline':
                raise
            self.fail('До DEV отсутствует agrobot/evidence_timeline.py')
        self.api = api
        self.validate = api.validate_timeline
        self.resolve = api.resolve_source
        self.track = api.Track('A', 'inbound', 1000)
        self.line = api.Utterance('A', 't', 1, 'inbound', 0, 1000, '30 т')
        self.quote = api.QuoteRef('A', 't', 1, 'inbound', 0, 1000)
        self.call = api.ToolCall('A', 'k', 10, 20, 'ok')
        self.ref = api.ToolRef('A', 'k')
        self.snap = api.Timeline((self.track,), (self.line,), (self.call,))

    def assertInvalidSnapshot(self, snapshot):
        before = deepcopy(snapshot)
        for ref in (None, self.quote, self.ref, self.api.ToolRef('missing', 'k')):
            with self.subTest(ref=ref):
                with self.assertRaises(ValueError):
                    if ref is None:
                        self.validate(snapshot)
                    else:
                        self.resolve(snapshot, ref)
                self.assertEqual(snapshot, before)

    def test_frozen_public_records(self):
        expected = (
            (self.track, 'attempt_id direction duration_ms'),
            (self.line, 'attempt_id turn_id revision direction start_ms end_ms text'),
            (self.call, 'attempt_id tool_call_id start_ms end_ms status'),
            (self.quote, 'attempt_id turn_id revision direction start_ms end_ms'),
            (self.ref, 'attempt_id tool_call_id'),
            (self.snap, 'tracks utterances tools'),
        )
        for record, names in expected:
            with self.subTest(record=type(record).__name__):
                self.assertTrue(is_dataclass(record))
                self.assertTrue(type(record).__dataclass_params__.frozen)
                self.assertEqual([f.name for f in fields(record)], names.split())

    def test_01_quote_bounds(self):
        self.assertIsNone(self.validate(self.snap))
        for start, end in ((0, 1000), (0, 1), (999, 1000), (10, 11)):
            with self.subTest(start=start, end=end):
                ref = replace(self.quote, start_ms=start, end_ms=end)
                self.assertIs(self.resolve(self.snap, ref), self.line)
        for start, end in ((0, 1001), (-1, 1000), (0, 0), (1000, 1000), (9, 8)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                self.resolve(self.snap, replace(self.quote, start_ms=start, end_ms=end))

    def test_02_revision_text_and_local_interval(self):
        second = replace(self.line, revision=2, start_ms=100, end_ms=800, text='20 т')
        snap = replace(self.snap, utterances=(second, self.line))
        for rev, expected in ((1, '30 т'), (2, '20 т')):
            with self.subTest(revision=rev):
                ref = replace(self.quote, revision=rev, start_ms=100, end_ms=800)
                self.assertEqual(self.resolve(snap, ref).text, expected)
        for start, end in ((99, 800), (100, 801), (800, 801), (0, 100)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                self.resolve(snap, replace(self.quote, revision=2, start_ms=start, end_ms=end))
        with self.assertRaises(LookupError):
            self.resolve(snap, replace(self.quote, revision=3))

    def test_03_exact_attempt_turn_and_direction(self):
        other = replace(self.line, attempt_id='B', text='40 т')
        next_turn = replace(self.line, turn_id='u', text='50 т', revision=0)
        snap = replace(self.snap, tracks=(self.track, replace(self.track, attempt_id='B')),
                       utterances=(other, next_turn, self.line))
        for line in (other, self.line, next_turn):
            with self.subTest(line=line):
                ref = replace(self.quote, attempt_id=line.attempt_id, turn_id=line.turn_id,
                              revision=line.revision)
                self.assertIs(self.resolve(snap, ref), line)
        for change in ({'attempt_id': 'C'}, {'turn_id': 'absent'}, {'direction': 'outbound'}):
            with self.subTest(change=change), self.assertRaises(LookupError):
                self.resolve(snap, replace(self.quote, **change))

    def test_04_opposite_tracks(self):
        short = self.api.Track('A', 'outbound', 500)
        reply = replace(self.line, direction='outbound', end_ms=500, text='да')
        snap = replace(self.snap, tracks=(short, self.track), utterances=(reply, self.line))
        self.assertIsNone(self.validate(snap))
        for line in (reply, self.line):
            with self.subTest(direction=line.direction):
                ref = replace(self.quote, direction=line.direction, end_ms=500)
                self.assertIs(self.resolve(snap, ref), line)
        self.assertInvalidSnapshot(replace(snap, utterances=(self.line, replace(reply, end_ms=501))))

    def test_04_missing_or_wrong_track(self):
        for tracks in ((), (replace(self.track, direction='outbound'),),
                       (replace(self.track, attempt_id='B'),)):
            with self.subTest(tracks=tracks):
                self.assertInvalidSnapshot(replace(self.snap, tracks=tracks))

    def test_04_invalid_utterance_interval(self):
        for start, end in ((0, 0), (8, 7), (0, 1001), (-1, 10)):
            with self.subTest(start=start, end=end):
                bad = replace(self.line, start_ms=start, end_ms=end)
                self.assertInvalidSnapshot(replace(self.snap, utterances=(bad,)))

    def test_05_tools_without_tracks(self):
        other = self.api.ToolCall('B', 'k', 0, 0, 'timeout')
        extra = self.api.ToolCall('B', 'only-B', 1001, 1002, 'error')
        snap = self.api.Timeline((), (), (other, extra, self.call))
        self.assertIsNone(self.validate(snap))
        for call, status in ((self.call, 'ok'), (other, 'timeout'), (extra, 'error')):
            with self.subTest(call=call):
                result = self.resolve(snap, self.api.ToolRef(call.attempt_id, call.tool_call_id))
                self.assertIs(result, call)
                self.assertEqual(result.status, status)
        for key in (('A', 'only-B'), ('C', 'k'), ('B', 'absent')):
            with self.subTest(key=key), self.assertRaises(LookupError):
                self.resolve(snap, self.api.ToolRef(*key))

    def test_05_reversed_tool_invalidates_whole_snapshot(self):
        bad = replace(self.call, tool_call_id='other', end_ms=9)
        self.assertInvalidSnapshot(replace(self.snap, tools=(self.call, bad)))
        self.assertIs(self.resolve(self.snap, self.ref), self.call)

    def test_06_duplicate_full_keys(self):
        for name, changed in (('tracks', replace(self.track, duration_ms=1100)),
                              ('utterances', replace(self.line, text='другой текст')),
                              ('tools', replace(self.call, status='timeout'))):
            original = getattr(self.snap, name)[0]
            for pair in ((original, original), (original, changed), (changed, original)):
                with self.subTest(collection=name, pair=pair):
                    self.assertInvalidSnapshot(replace(self.snap, **{name: pair}))

    def test_06_order_repeat_and_isolation(self):
        tracks = (self.track, replace(self.track, attempt_id='B'))
        lines = (self.line, replace(self.line, attempt_id='B', text='другая попытка'))
        tools = (self.call, replace(self.call, attempt_id='B', status='error'))
        for parts in product(*[(items, items[::-1]) for items in (tracks, lines, tools)]):
            with self.subTest(first=tuple(items[0].attempt_id for items in parts)):
                snap = self.api.Timeline(*parts)
                before = deepcopy((snap, self.quote, self.ref))
                self.assertIsNone(self.validate(snap))
                for _ in range(2):
                    self.assertIs(self.resolve(snap, self.quote), self.line)
                    self.assertIs(self.resolve(snap, self.ref), self.call)
                    self.assertEqual((snap, self.quote, self.ref), before)
        changed = replace(self.line, text='новый снимок')
        self.assertIs(self.resolve(replace(self.snap, utterances=(changed,)), self.quote), changed)
        self.assertIs(self.resolve(self.snap, self.quote), self.line)

    def test_07_diagnostics_omit_record_contents(self):
        marker = 'SYNTHETIC_PRIVATE_418'
        bad_call = replace(self.call, status=marker, end_ms=1)
        bad_line = replace(self.line, text=marker, end_ms=1001)
        for snap in (replace(self.snap, tools=(bad_call,)), replace(self.snap, utterances=(bad_line,))):
            for fn, args in ((self.validate, (snap,)), (self.resolve, (snap, self.ref))):
                with self.subTest(snapshot=snap, function=fn.__name__):
                    with self.assertRaises(ValueError) as caught:
                        fn(*args)
                    self.assertNotIn(marker, str(caught.exception))
                    self.assertNotIn(marker, repr(caught.exception))

    def test_07_no_raw_http_parameters(self):
        for fn, args in ((self.api.ToolCall, ('A', 'k', 0, 0, 'ok')),
                         (self.api.ToolRef, ('A', 'k')), (self.validate, (self.snap,)),
                         (self.resolve, (self.snap, self.ref))):
            for name in ('request', 'raw_request', 'headers', 'secret'):
                with self.subTest(function=fn.__name__, name=name), self.assertRaises(TypeError):
                    fn(*args, **{name: 'synthetic'})

    def test_partial_and_empty_snapshots(self):
        for tracks in ((), (replace(self.track, duration_ms=0),)):
            with self.subTest(tracks=tracks):
                snap = self.api.Timeline(tracks, (), ())
                self.assertIsNone(self.validate(snap))
                for ref in (self.quote, self.ref):
                    with self.subTest(ref=ref), self.assertRaises(LookupError):
                        self.resolve(snap, ref)

    def test_collection_format(self):
        for name in ('tracks', 'utterances', 'tools'):
            for bad in (None, list(getattr(self.snap, name)), (self.ref,)):
                with self.subTest(collection=name, value=bad):
                    self.assertInvalidSnapshot(replace(self.snap, **{name: bad}))
        self.assertInvalidSnapshot(None)

    def test_field_formats(self):
        for collection, record in (('tracks', self.track), ('utterances', self.line),
                                   ('tools', self.call), (None, self.quote), (None, self.ref)):
            for field in fields(record):
                name = field.name
                if name == 'direction':
                    invalid = ('', 'sideways', None, [])
                elif name == 'revision' or name.endswith('_ms'):
                    invalid = (-1, False, True, float(getattr(record, name)), '1', None)
                else:
                    invalid = ('', 1, None, [])
                for value in invalid:
                    with self.subTest(record=type(record).__name__, field=name, value=value):
                        bad = replace(record, **{name: value})
                        if collection is None:
                            with self.assertRaises(ValueError):
                                self.resolve(self.snap, bad)
                        else:
                            self.assertInvalidSnapshot(replace(self.snap, **{collection: (bad,)}))

    def test_wrong_reference_type(self):
        for ref in (None, self.call, self.line, ('A', 'k'), {'attempt_id': 'A'}):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.resolve(self.snap, ref)
