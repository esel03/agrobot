"""Последовательная обработка событий одного звонка без управления линией."""

_SILENCE_EXCLUSIONS = ('own_speech', 'api_wait', 'intra_phrase_pause')
_REVIEW_EVENTS = ('delivery_unknown', 'machine_uncertain')
_EVENTS = (
    'answered', 'question_delivered', 'machine_confirmed', 'human_speech',
    'tick', 'ended', *_SILENCE_EXCLUSIONS, *_REVIEW_EVENTS,
)


class SilenceTimers:
    def __init__(self, threshold_ms: int = 8000):
        if type(threshold_ms) is not int or not 7000 <= threshold_ms <= 10000:
            raise ValueError('threshold_ms must be an integer in [7000, 10000]')
        self._threshold_ms = threshold_ms
        self._last_ms = 0
        self._closed = False
        self._reason: str | None = None
        self._deadline_ms = 0

    def handle(
        self, event: str, now_ms: int, *, segment_start_ms: int | None = None
    ) -> str | None:
        """При равных отметках передавайте отмену до tick."""
        if not isinstance(event, str) or event not in _EVENTS:
            raise ValueError('unknown event')
        if type(now_ms) is not int or now_ms < self._last_ms:
            raise ValueError('now_ms must be a nonnegative, nondecreasing integer')
        if event == 'machine_confirmed':
            if type(segment_start_ms) is not int or not 0 <= segment_start_ms <= now_ms:
                raise ValueError('segment_start_ms must be an integer in [0, now_ms]')
        elif segment_start_ms is not None:
            raise ValueError('segment_start_ms is only valid for machine_confirmed')

        self._last_ms = now_ms
        if self._closed:
            return None

        if event == 'ended':
            self._closed = True
            self._reason = None
        elif event == 'machine_confirmed':
            self._reason = 'hangup_machine'
            self._deadline_ms = segment_start_ms + self._threshold_ms
        elif event == 'question_delivered':
            self._reason = 'hangup_silence'
            self._deadline_ms = now_ms + self._threshold_ms
        elif event in _REVIEW_EVENTS:
            self._reason = None
            return 'review'
        elif event == 'human_speech':
            self._reason = None
        elif event in _SILENCE_EXCLUSIONS:
            if self._reason == 'hangup_silence':
                self._reason = None
        elif event == 'tick' and self._reason is not None and now_ms > self._deadline_ms:
            self._closed = True
            return self._reason
        return None
