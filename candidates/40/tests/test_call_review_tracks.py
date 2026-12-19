"""Журнал звонков: R-125, R-126, M-18. Только синтетические снимки."""

import unittest
from copy import deepcopy


def attempt(key, **changes):
    return dict({"attempt_id": key, "call_id": "session-" + key,
                 "answered": True, "recording_state": "ready", "reason": None},
                **changes)


def samples(key, at):
    common = {"attempt_id": key, "call_id": "session-" + key,
              "turn_id": "same-turn", "at_ms": at}
    return (
        dict(common, kind="recording", id=key + "-r", ref="opaque:" + key,
             direction="inbound"),
        dict(common, kind="utterance", id=key + "-u", text="Ответ " + key,
             speaker="client"),
        dict(common, kind="marker", id=key + "-m", label="Метка " + key),
    )


class CallReviewTracksTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.call_review_tracks import select_tracks
        except ModuleNotFoundError as exc:
            if exc.name != "agrobot.call_review_tracks":
                raise
            self.fail("До DEV отсутствует agrobot/call_review_tracks.py")
        self.select = select_tracks

    def assert_track(self, track, row, status, recordings, utterances, markers):
        self.assertIsInstance(track, dict)
        self.assertEqual(set(track), {"attempt_id", "call_id", "status", "reason",
                                      "recordings", "utterances", "markers"})
        self.assertEqual(track["attempt_id"], row["attempt_id"])
        self.assertEqual(track["call_id"], row["call_id"])
        self.assertEqual(track["status"], status)
        self.assertEqual(track["reason"], row["reason"])
        for field, expected in (("recordings", recordings), ("utterances", utterances),
                                ("markers", markers)):
            with self.subTest(field=field):
                actual = track[field]
                if expected is None:
                    self.assertIsNone(actual)
                else:
                    self.assertIsInstance(actual, (tuple, list))
                    self.assertEqual(tuple(actual), expected)

    def test_t1_both_directions_and_stable_times(self):
        row = attempt("A")
        late, reply, end = samples("Z", 920)
        for item in (late, reply, end):
            item.update(attempt_id="A", call_id="session-A")
        early, first, start = samples("A", 0)
        early.update(direction="outbound", at_ms=20)
        first.update(speaker="bot", text="Начало")
        del early["turn_id"]
        middle = dict(early, id="0", ref="opaque:0", at_ms=920)
        second = dict(first, id="1", text="Ещё")
        other = dict(start, id="2", label="После начала")
        materials = [late, reply, end, first, middle, start, early, second, other]
        expected = deepcopy(((early, late, middle), (first, second, reply),
                             (start, other, end)))
        result = self.select([row], materials, ("A",))
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 1)
        self.assert_track(result[0], attempt("A"), "ready", *expected)

    def test_t2_same_turn_comparison_matches_single_tracks(self):
        rows = [attempt("A"), attempt("B")]
        a, b = samples("A", 45), samples("B", 801)
        materials = deepcopy([*a, *b])
        pair = self.select(rows, materials, ("B", "A"))
        self.assertIsInstance(pair, tuple)
        self.assertEqual(len(pair), 2)
        for index, (key, items) in enumerate((("B", b), ("A", a))):
            with self.subTest(key=key):
                self.assert_track(pair[index], attempt(key), "ready",
                                  *((item,) for item in deepcopy(items)))
                self.assertEqual(self.select(rows, materials, (key,)), (pair[index],))

    def test_t3_both_parts_of_identity_required(self):
        for mismatch in ({"attempt_id": "B"}, {"call_id": "session-B"}):
            with self.subTest(mismatch=mismatch):
                foreign = [dict(item, id="foreign-" + item["id"], **mismatch)
                           for item in samples("A", 7)]
                own = samples("A", 55)
                (track,) = self.select([attempt("A"), attempt("B")],
                                       foreign + list(deepcopy(own)), ("A",))
                self.assert_track(track, attempt("A"), "ready", *((x,) for x in own))

    def test_t4_no_answer_even_with_null_session_materials(self):
        row = attempt("A", answered=False, call_id=None, reason="busy",
                      recording_state="unavailable")
        materials = [dict(item, call_id=None, id="null-" + item["id"])
                     for item in samples("A", 2)]
        materials.extend(samples("A", 3))
        materials.extend(samples("B", 4))
        (track,) = self.select([deepcopy(row), attempt("B")], materials, ("A",))
        self.assert_track(track, row, "no_answer", None, None, ())

    def test_t5_connected_without_available_audio(self):
        for state, status in (("pending", "pending"), ("unavailable", "unavailable"),
                              ("ready", "unavailable")):
            with self.subTest(state=state):
                row = attempt("A", recording_state=state)
                audio, text, marker = samples("A", 31)
                materials = [deepcopy(text), deepcopy(marker),
                             dict(audio, id="foreign", call_id="other")]
                if state != "ready":
                    materials.append(audio)
                (track,) = self.select([deepcopy(row)], materials, ("A",))
                self.assertIn(track["recordings"], (None, (), []))
                self.assert_track(track, row, status,
                                  None if track["recordings"] is None else (),
                                  (text,), (marker,))

    def test_t6_empty_history(self):
        self.assertEqual(self.select([], [], ()), ())

    def test_t6_reject_selection_without_partial_effect(self):
        for keys, selected in (("", ("A",)), ("AB", ()), ("AB", ("X",)),
                               ("AB", ("A", "X")), ("AB", ("X", "A")),
                               ("AB", ("A", "A")), ("ABC", ("A", "B", "C"))):
            with self.subTest(history=keys, selected=selected):
                rows = [attempt(key) for key in keys]
                materials = [x for key in keys for x in samples(key, 9)]
                before = deepcopy((rows, materials))
                with self.assertRaises(ValueError):
                    self.select(rows, materials, selected)
                self.assertEqual((rows, materials), before)
                if keys:
                    (track,) = self.select(rows, materials, ("A",))
                    self.assert_track(track, attempt("A"), "ready",
                                      *((x,) for x in samples("A", 9)))

    def test_t6_reject_invalid_catalog(self):
        for extra in ([attempt("B"), attempt("B")],
                      [attempt("B"), attempt("B", call_id="different")],
                      [attempt("B", call_id=None)], [attempt("B", call_id="")],
                      [attempt("B", answered=False, reason="busy")],
                      [attempt("B", answered=False, call_id="", reason="busy")],
                      [attempt("B", answered=False, call_id=None, reason=None,
                               recording_state="unavailable")],
                      [attempt("B", answered=False, call_id=None, reason="",
                               recording_state="unavailable")]):
            with self.subTest(extra=extra):
                rows = [attempt("A"), *extra]
                materials = list(samples("A", 10))
                before = deepcopy((rows, materials))
                with self.assertRaises(ValueError):
                    self.select(rows, materials, ("A", "B"))
                self.assertEqual((rows, materials), before)

    def test_t7_projection_repeat_reverse_and_mutation(self):
        rows = [attempt(key, extra="private") for key in "AB"]
        materials = [dict(item, extra={"ignored": True})
                     for key, at in (("A", 81), ("B", 4)) for item in samples(key, at)]
        before = deepcopy((rows, materials))
        pair = self.select(rows, materials, ("A", "B"))
        self.assertEqual(len(pair), 2)
        for track, key, at in zip(pair, "AB", (81, 4)):
            self.assert_track(track, attempt(key), "ready", *((x,) for x in samples(key, at)))
        expected = deepcopy(pair)
        repeat = self.select(rows, materials, ("A", "B"))
        reverse = self.select(rows, materials, ("B", "A"))
        self.assertEqual(pair, expected)
        pair[0]["reason"] = "edited"
        for field in ("recordings", "utterances", "markers"):
            pair[0][field][0]["id"] = "edited"
        self.assertEqual(pair[1], expected[1])
        self.assertEqual((rows, materials), before)
        self.assertEqual(repeat, expected)
        self.assertEqual(reverse, expected[::-1])
        self.assertEqual(self.select(rows, materials, ("A", "B")), expected)
        self.assertEqual((rows, materials), before)
