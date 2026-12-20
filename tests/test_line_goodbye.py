"""One-way busy close. A later prohibition must still immediately reach storage."""
from unittest import TestCase
from uuid import uuid4

from agrobot.dual_free import GOODBYE
import test_dual_line_flow as fixtures


class BusyClose(TestCase):
    def setUp(self):
        run = self.run_case = fixtures.LineFlowTests()
        self.addCleanup(run.doCleanups)
        run.setUp()
        run.admit()
        self.line = run.line
        self.d = self.line.dialogue
        self.busy = dict(self.line.address, kind='final',turn_id='driver',revision=2,playback_epoch=3,
                         text='Я сейчас за рулём, говорить неудобно.')
        self.stop = dict(self.busy,turn_id='stop',revision=3,playback_epoch=4,
                         text='Пожалуйста, нам больше не звоните!')
        self.closing = dict(self.line.address,kind='goodbye',turn_id='driver',question_id=None,
                            response_id=uuid4().hex,playback_epoch=3,references=[],text=GOODBYE)

    def test_once_no_callback_or_question(self):
        self.assertTrue(self.line.final(self.busy))
        self.assertTrue(self.line.closing('driver'))
        self.assertFalse(self.line.final(self.busy))
        self.assertFalse(self.line.frame(dict(self.closing,text='А когда перезвонить?')))
        self.assertFalse(self.line.frame(dict(self.closing,turn_id='foreign')))
        self.assertTrue(self.line.frame(self.closing))
        self.assertFalse(self.line.frame(self.closing))
        ident = self.closing['response_id']
        for k in ('playback_started','playback_done'):
            self.assertTrue(self.d.playback(k,ident,ident,generation=3))
        self.assertFalse(self.line.frame(dict(self.closing,response_id=uuid4().hex)))
        self.assertFalse(self.d.changes or self.d.jobs or self.line.row)
        self.assertEqual(self.d.stopped,'busy')
        self.assertTrue(all(not r['path'] and not r['fields'] for r in self.d.deliveries))

    def test_dnc_interrupts_closing_durably(self):
        self.assertTrue(self.line.final(self.busy))
        self.assertTrue(self.line.frame(self.closing))
        ident=self.closing['response_id']
        self.assertTrue(self.d.playback('playback_started',ident,ident,generation=3))
        self.assertTrue(self.line.final(self.stop))
        self.assertFalse(self.line.final(self.stop))
        self.assertFalse(self.d.playback('playback_done',ident,ident,generation=3))
        self.assertEqual(self.d.stopped,'do_not_call')
        self.assertEqual(self.d.deliveries[-1]['kind'],'playback_aborted')
        self.assertEqual([t['turn_id'] for t in self.d.turns],['driver','stop'])
        self.assertEqual(self.run_case.db.execute(
            "SELECT count(*) FROM refusal_events WHERE kind='ban_applied'").fetchone()[0],1)
        self.assertFalse(self.d.changes or self.d.jobs or self.line.row)

    def test_dnc_alone_never_speaks(self):
        self.assertTrue(self.line.final(self.stop))
        self.assertFalse(self.line.closing('stop'))
        self.assertFalse(self.line.frame(dict(self.closing,turn_id='stop')))
        self.assertFalse(self.d.deliveries or self.d.jobs or self.line.row)
        self.assertEqual(self.d.stopped,'do_not_call')

    def test_late_statement_after_busy_cannot_reopen_survey(self):
        self.assertTrue(self.line.final(self.busy))
        self.assertTrue(self.line.final(dict(self.stop,text='Пятнадцать тысяч рублей за тонну.')))
        self.assertFalse(self.line.closing('driver') or self.line.closing('stop'))
        self.assertEqual(self.d.stopped,'busy')
        self.assertFalse(self.d.changes or self.d.jobs or self.line.row)
