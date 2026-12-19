"""PRD 275–277. Наблюдения: queue/post_call — ID, statuses — ID → стадия,
active/history — попытки с question_id, response_id, generation, status.
finish выбирает сверку (recap), commit разрешает воспроизведение (play).
"""

import unittest
from copy import deepcopy


class QuestionStateTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.question_state import Context, Effect, Event, Question, State, step
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.question_state':
                raise
            self.fail('Нет agrobot/question_state.py: переходы ещё не проверены')
        self.Context, self.Event, self.Effect = Context, Event, Effect
        self.Question, self.State, self.step = Question, State, step
        self.base = self.question('base')
        self.other = self.question('other', item='lot2')
        self.unit = self.question('unit', 'clarification', field='unit')
        self.weight = self.question('weight', 'clarification', field='weight')

    def question(self, key, kind='base', item='lot1', field='price'):
        return self.Question(key, 'table', item, field, 'local', 'turn', kind)

    def send(self, state, kind, key=None, pair=None, question=None, *,
             allowed=True, human=False, robot=False, resolved=(), facts=(), expired=False):
        response, generation = pair or (None, None)
        event = self.Event(kind, question, key, response, generation)
        context = self.Context(allowed, human, robot, set(resolved), facts, expired)
        inputs = state, event, context
        before = deepcopy(inputs)
        result = self.step(*inputs)
        self.assertEqual(inputs, before, kind)
        self.assertIsInstance(result, tuple)
        new, effects = result
        self.assertIsInstance(new, self.State)
        self.assertIsInstance(effects, tuple)
        for effect in effects:
            self.assertIsInstance(effect, self.Effect)
        return new, effects

    def quiet(self, state, *args, **kwargs):
        new, effects = self.send(state, *args, **kwargs)
        self.assertEqual(effects, ())
        return new

    def ignored(self, state, *args, **kwargs):
        self.assertEqual(self.quiet(state, *args, **kwargs), state)

    def queued(self, *questions):
        state = self.State()
        for question in questions:
            state = self.quiet(state, 'enqueue', question=question)
        return state

    def select(self, state, key, **conditions):
        state, effects = self.send(state, 'select', **conditions)
        self.assertEqual(effects, (self.Effect('selected', key),))
        self.assertEqual(state.active.question_id, key)
        self.assertEqual(state.statuses[key], 'selected')
        return state

    def commit(self, state, key='base', pair=('r', 1), facts=()):
        state, effects = self.send(state, 'commit', key, pair, facts=facts)
        self.assertEqual(effects, (self.Effect('play', key, facts),))
        self.assertEqual((state.active.question_id, state.active.response_id,
                          state.active.generation), (key, *pair))
        return state

    def playing(self):
        state = self.commit(self.select(self.queued(self.base), 'base'))
        return self.quiet(state, 'playback_started', 'base', ('r', 1))

    def waiting(self, state=None):
        if state is None:
            state = self.playing()
        state, effects = self.send(state, 'playback_done', 'base', ('r', 1))
        self.assertEqual(effects, (self.Effect('wait_answer', 'base'),))
        self.assertEqual(state.statuses['base'], 'waiting')
        return state

    def closed(self, state, incomplete=False):
        self.assertTrue(state.finished)
        self.assertEqual(state.incomplete, incomplete)
        self.assertIsNone(state.active)
        self.assertFalse(state.queue)
        self.ignored(state, 'finish', facts=('new',))
        self.ignored(state, 'select')

    def test_v14_lifecycle(self):
        with self.assertRaises((AttributeError, TypeError)):
            self.base.item_id = 'changed'
        state = self.queued(self.base, self.other)
        self.assertEqual(tuple(state.queue), ('base', 'other'))
        self.assertEqual(state.statuses['base'], 'planned')
        self.ignored(state, 'enqueue', question=self.base)
        state = self.select(state, 'base')
        self.ignored(state, 'select')
        state = self.commit(state)
        self.ignored(state, 'commit', 'base', ('r', 1))
        self.ignored(state, 'processed', 'base', ('r', 1))
        state = self.quiet(state, 'playback_started', 'base', ('r', 1))
        self.assertEqual(state.statuses['base'], 'playing')
        self.ignored(state, 'select')
        state = self.waiting(state)
        self.ignored(state, 'select')
        state = self.quiet(state, 'processed', 'base', ('r', 1))
        self.assertIsNone(state.active)
        self.assertEqual(state.statuses['base'], 'processed')
        self.assertEqual(len(state.history), 1)
        self.assertEqual(state.history[0].status, 'processed')
        self.ignored(state, 'processed', 'base', ('r', 1))
        self.select(state, 'other')

    def test_v15_interruption_and_unknown_are_not_delivery(self):
        for event, status in [('playback_aborted', 'aborted'),
                              ('delivery_unknown', 'delivery_unknown')]:
            with self.subTest(event=event):
                state = self.quiet(self.playing(), event, 'base', ('r', 1))
                self.assertIsNone(state.active)
                self.assertEqual(state.statuses['base'], status)
                self.assertEqual(len(state.history), 1)
                attempt = state.history[0]
                self.assertEqual((attempt.question_id, attempt.response_id,
                                  attempt.generation, attempt.status), ('base', 'r', 1, status))
                for late in (event, 'playback_done', 'ack', 'processed'):
                    self.ignored(state, late, 'base', ('r', 1))
                self.ignored(state, 'select')

    def test_v14_reevaluate_generation(self):
        for resolved in [(), ('base',)]:
            with self.subTest(resolved=resolved):
                state = self.quiet(self.playing(), 'playback_aborted', 'base', ('r', 1))
                self.ignored(state, 'reevaluate', 'base', ('r', 0))
                state = self.quiet(state, 'reevaluate', 'base', ('r', 1), resolved=resolved)
                if resolved:
                    self.assertNotIn('base', state.queue)
                    self.ignored(state, 'select')
                    continue
                state = self.select(state, 'base')
                self.ignored(state, 'commit', 'base', ('r', 1))
                state = self.commit(state, pair=('r', 2))
                state = self.quiet(state, 'playback_started', 'base', ('r', 2))
                for late in ('playback_done', 'delivery_unknown', 'playback_aborted', 'processed'):
                    self.ignored(state, late, 'base', ('r', 1))
                state = self.quiet(state, 'playback_aborted', 'base', ('r', 2))
                self.ignored(state, 'reevaluate', 'base', ('r', 1))
                self.assertEqual([a.generation for a in state.history], [1, 2])
                state = self.quiet(state, 'reevaluate', 'base', ('r', 2))
                self.select(state, 'base')

    def test_v14_v15_order_identity_and_isolation(self):
        untouched = self.State()
        committed = self.commit(self.select(self.queued(self.base), 'base'))
        self.ignored(committed, 'playback_done', 'base', ('r', 1))
        playing = self.playing()
        self.ignored(playing, 'playback_started', 'base', ('r', 1))
        waiting = self.waiting(playing)
        self.ignored(waiting, 'playback_done', 'base', ('r', 1))
        for key, pair in [('base', ('x', 1)), ('base', ('r', 2)), ('other', ('r', 1))]:
            with self.subTest(key=key, pair=pair):
                self.ignored(committed, 'playback_started', key, pair)
                for event in ('playback_done', 'playback_aborted', 'delivery_unknown'):
                    self.ignored(playing, event, key, pair)
                self.ignored(waiting, 'processed', key, pair)
        self.assertFalse(untouched.queue or untouched.history or untouched.statuses)
        self.assertIsNone(untouched.active)
        with self.assertRaises(ValueError):
            self.send(untouched, 'invalid')

    def test_v16_busy_priority_fifo_and_resolution(self):
        for blocked in [{'human': True}, {'robot': True}, {'allowed': False}]:
            with self.subTest(blocked=blocked):
                state = self.queued(self.base, self.other)
                for q in (self.unit, self.weight):
                    state = self.quiet(state, 'enqueue', question=q, **blocked)
                state = self.quiet(state, 'select', **blocked)
                self.assertIsNone(state.active)
                self.select(state, 'unit')
                self.select(state, 'weight', resolved=('unit',))
                state = self.select(state, 'base', resolved=('unit', 'weight'))
                self.assertNotIn('unit', state.queue)
                self.assertNotIn('weight', state.queue)

    def test_v16_commit_rechecks_and_cancelled_pair(self):
        for reason in ('human', 'robot', 'allowed', 'resolved', 'priority'):
            with self.subTest(reason=reason):
                state = self.select(self.queued(self.base, self.other), 'base')
                conditions = {}
                if reason == 'priority':
                    state = self.quiet(state, 'enqueue', question=self.unit)
                else:
                    conditions[reason] = {'allowed': False, 'resolved': ('base',)}.get(reason, True)
                state = self.quiet(state, 'commit', 'base', ('r', 1), **conditions)
                self.assertIsNone(state.active)
                self.assertEqual(state.statuses['other'], 'planned')
                self.assertIn('other', state.queue)
                self.assertEqual(state.history[-1].status, 'cancelled')
                self.ignored(state, 'commit', 'base', ('r', 1))
                key = {'priority': 'unit', 'resolved': 'other'}.get(reason, 'base')
                state = self.select(state, key)
                self.ignored(state, 'commit', 'base', ('r', 1))
                self.commit(state, key, ('r', 2))

    def test_v16_late_clarification(self):
        state, effects = self.send(self.State(), 'finish')
        self.assertEqual(effects, (self.Effect('finish'),))
        self.closed(state)
        state, effects = self.send(state, 'enqueue', question=self.unit)
        self.assertEqual(effects, (self.Effect('post_call', 'unit'),))
        self.assertEqual(tuple(state.post_call), ('unit',))
        self.ignored(state, 'enqueue', question=self.unit)
        self.closed(state)

    def recap(self, state):
        facts = ('fact2', 'fact1')
        state, effects = self.send(state, 'finish', facts=facts)
        key = state.active.question_id
        self.assertEqual(effects, (self.Effect('recap', key, facts),))
        self.assertFalse(state.recap_used)
        self.ignored(state, 'finish', facts=facts)
        state = self.commit(state, key, ('review', 3), facts)
        self.assertTrue(state.recap_used)
        return self.quiet(state, 'playback_started', key, ('review', 3)), key

    def test_v17_recap_once(self):
        state = self.queued(self.base)
        self.ignored(state, 'finish', facts=('fact1',))
        for end in ('playback_aborted', 'delivery_unknown', 'playback_done'):
            with self.subTest(end=end):
                state, key = self.recap(self.State())
                pair = ('review', 3)
                if end == 'playback_done':
                    state, effects = self.send(state, end, key, pair)
                    self.assertEqual(effects, (self.Effect('wait_answer', key),))
                    state = self.quiet(state, 'processed', key, pair)
                else:
                    state = self.quiet(state, end, key, pair)
                    self.ignored(state, 'playback_done', key, pair)
                    self.ignored(state, 'ack', key, pair)
                self.assertTrue(state.recap_used)
                state, effects = self.send(state, 'finish', facts=('fact3',))
                self.assertEqual(effects, (self.Effect('finish'),))
                self.closed(state)

    def test_v17_external_id_collision(self):
        _, reserved = self.recap(self.State())
        state = self.select(self.queued(self.question(reserved)), reserved)
        state = self.commit(state, reserved)
        state = self.quiet(state, 'playback_started', reserved, ('r', 1))
        state, effects = self.send(state, 'playback_done', reserved, ('r', 1))
        self.assertEqual(effects, (self.Effect('wait_answer', reserved),))
        state = self.quiet(state, 'processed', reserved, ('r', 1))
        state, key = self.recap(state)
        self.assertNotEqual(key, reserved)
        self.assertEqual(state.statuses[reserved], 'processed')
        self.assertEqual(state.history[0].question_id, reserved)

    def test_v17_expired_without_answer(self):
        for phase in ('empty', 'before_done', 'on_done', 'after_done'):
            with self.subTest(phase=phase):
                if phase == 'empty':
                    state = self.State()
                elif phase == 'after_done':
                    state = self.waiting()
                else:
                    state = self.playing()
                if phase == 'before_done':
                    state = self.quiet(state, 'finish', expired=True, robot=True)
                    self.assertFalse(state.finished)
                if phase in ('before_done', 'on_done'):
                    state, effects = self.send(state, 'playback_done', 'base', ('r', 1),
                                               expired=phase == 'on_done')
                else:
                    state, effects = self.send(state, 'finish', expired=True, facts=('f',))
                self.assertEqual(effects, (self.Effect('finish_incomplete'),))
                self.closed(state, True)
                self.ignored(state, 'playback_done', 'base', ('r', 1))

    def test_v16_resolved_post_call_at_closure(self):
        for path in ('immediate', 'processed'):
            with self.subTest(path=path):
                state = self.State() if path == 'immediate' else self.waiting()
                state = self.quiet(state, 'enqueue', question=self.unit)
                if path == 'processed':
                    state = self.quiet(state, 'finish', human=True, expired=True)
                    self.assertFalse(state.finished or state.post_call)
                    state, effects = self.send(state, 'processed', 'base', ('r', 1), resolved=('unit',))
                else:
                    state, effects = self.send(state, 'finish', expired=True, resolved=('unit',))
                self.assertEqual(effects, (self.Effect('finish_incomplete'),))
                self.assertFalse(state.post_call)
                self.closed(state, True)

    def test_v17_expired_wait_answer_pause(self):
        for signal in ('enqueue', 'finish'):
            with self.subTest(signal=signal):
                question = self.other if signal == 'enqueue' else None
                state = self.quiet(self.waiting(), signal, human=True, question=question)
                state = self.quiet(state, 'finish', expired=True, facts=('heard',))
                self.assertFalse(state.finished)
                self.assertEqual(state.active.question_id, 'base')
                self.ignored(state, 'finish', expired=True, facts=('heard',))
                for key, pair in [('other', ('r', 1)), ('base', ('x', 1)), ('base', ('r', 0))]:
                    self.ignored(state, 'processed', key, pair)
                state, effects = self.send(state, 'processed', 'base', ('r', 1), facts=('heard',))
                self.assertEqual(effects, (self.Effect('finish_incomplete'),))
                self.assertEqual(state.statuses['base'], 'processed')
                self.closed(state, True)
                self.ignored(state, 'processed', 'base', ('r', 1))

    def test_v16_resolved_post_call_deferred_expiry(self):
        for first in ('finish', 'enqueue'):
            with self.subTest(first=first):
                state = self.waiting()
                if first == 'finish':
                    state = self.quiet(state, 'finish', human=True, expired=True)
                state = self.quiet(state, 'enqueue', question=self.unit, human=True,
                                   expired=first == 'enqueue')
                self.assertFalse(state.post_call or state.finished)
                state = self.quiet(state, 'enqueue', question=self.weight, human=True)
                self.assertFalse(state.post_call or state.finished)
                self.assertIn('unit', state.queue)
                self.assertIn('weight', state.queue)
                self.assertEqual(state.active.question_id, 'base')
                self.ignored(state, 'processed', 'base', ('r', 2))
                state, effects = self.send(state, 'processed', 'base', ('r', 1),
                                           resolved=('unit',), facts=('heard',))
                self.assertEqual(effects, (self.Effect('post_call', 'weight'),
                                           self.Effect('finish_incomplete')))
                self.assertEqual(tuple(state.post_call), ('weight',))
                self.closed(state, True)
                self.ignored(state, 'processed', 'base', ('r', 1))
                self.ignored(state, 'enqueue', question=self.weight)


class QuestionRegressionTests(unittest.TestCase):
    setUp = QuestionStateTests.setUp
    question = QuestionStateTests.question
    send = QuestionStateTests.send
    quiet = QuestionStateTests.quiet
    ignored = QuestionStateTests.ignored
    queued = QuestionStateTests.queued
    select = QuestionStateTests.select
    commit = QuestionStateTests.commit

    def test_v17_recap_id_collision(self):
        facts = ('heard',)
        pair = ('review', 3)
        for phase in ('external_first', 'selected', 'committed', 'closed'):
            with self.subTest(phase=phase):
                external = self.question('recap', 'clarification', field='unit')
                state = self.State()
                if phase == 'external_first':
                    state = self.select(self.queued(external), 'recap')
                    state = self.commit(state, 'recap')
                    state = self.quiet(state, 'playback_started', 'recap', ('r', 1))
                    state, effects = self.send(state, 'playback_done', 'recap', ('r', 1))
                    self.assertEqual(effects, (self.Effect('wait_answer', 'recap'),))
                    state = self.quiet(state, 'processed', 'recap', ('r', 1))

                state, effects = self.send(state, 'finish', facts=facts)
                key = state.active.question_id
                self.assertEqual(effects, (self.Effect('recap', key, facts),))
                if phase == 'selected':
                    state = self.quiet(state, 'enqueue', question=external)
                    state = self.quiet(state, 'commit', key, pair, facts=facts)
                    self.assertFalse(state.recap_used)
                    self.assertIsNone(state.active)
                    self.select(state, 'recap')
                    continue

                state = self.commit(state, key, pair, facts)
                if phase == 'committed':
                    state = self.quiet(state, 'enqueue', question=external)
                    self.assertEqual(state.active.status, 'committed')
                state = self.quiet(state, 'playback_started', key, pair)
                state = self.quiet(state, 'playback_aborted', key, pair)
                self.assertTrue(state.recap_used)
                if phase == 'external_first':
                    self.assertNotEqual(key, 'recap')
                    self.assertEqual([(a.question_id, a.status) for a in state.history],
                                     [('recap', 'processed'), (key, 'aborted')])
                elif phase == 'committed':
                    state = self.select(state, 'recap')
                    self.commit(state, 'recap')
                else:
                    state, effects = self.send(state, 'finish', facts=facts)
                    self.assertEqual(effects, (self.Effect('finish'),))
                    state, effects = self.send(state, 'enqueue', question=external)
                    self.assertEqual(effects, (self.Effect('post_call', 'recap'),))
                    self.assertEqual(tuple(state.post_call), ('recap',))
                    self.assertTrue(state.finished)
                    self.ignored(state, 'enqueue', question=external)

    def test_v16_reevaluate_fifo(self):
        pair = ('first', 1)
        for kind in ('base', 'clarification'):
            for end in ('playback_aborted', 'delivery_unknown'):
                with self.subTest(kind=kind, end=end):
                    first = self.question('A', kind)
                    second = self.question('B', kind, item='lot2')
                    state = self.commit(self.select(self.queued(first), 'A'), 'A', pair)
                    state = self.quiet(state, 'playback_started', 'A', pair)
                    state = self.quiet(state, 'enqueue', question=second, robot=True)
                    state = self.quiet(state, end, 'A', pair)
                    history = state.history
                    state = self.quiet(state, 'reevaluate', 'A', pair)
                    self.ignored(state, 'reevaluate', 'A', pair)
                    self.assertEqual(state.history, history)
                    self.assertCountEqual(state.queue, ('A', 'B'))
                    state = self.select(state, 'A')
                    state = self.commit(state, 'A', ('first', 2))
                    self.assertEqual(tuple(state.queue), ('B',))
                    self.assertEqual(state.statuses['B'], 'planned')
