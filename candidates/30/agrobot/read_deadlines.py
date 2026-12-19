"""Срок ожидания одного бизнес-REST чтения по виртуальным часам."""

WAIT_PHRASE = 'Секунду, уточню информацию'


class ReadDeadline:
    def __init__(self, tool_call_id: str, sent_ms: int, *, timeout_ms: int = 3000):
        if not isinstance(tool_call_id, str) or not tool_call_id:
            raise ValueError('tool_call_id must be a non-empty string')
        if type(sent_ms) is not int or sent_ms < 0:
            raise ValueError('sent_ms must be a non-negative integer')
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= 3000:
            raise ValueError('timeout_ms must be an integer from 1 to 3000')

        self._tool_call_id = tool_call_id
        self._sent_ms = sent_ms
        self._last_ms = sent_ms
        self._deadline_ms = sent_ms + timeout_ms
        self._state = 'pending'
        self._prompt_emitted = False

    @property
    def tool_call_id(self) -> str:
        return self._tool_call_id

    @property
    def deadline_ms(self) -> int:
        return self._deadline_ms

    @property
    def state(self) -> str:
        return self._state

    @property
    def prompt_emitted(self) -> bool:
        return self._prompt_emitted

    def advance(
        self, now_ms: int, *, event: str = 'tick', active: bool = True,
        speaking: bool = False,
    ) -> tuple[str, ...]:
        """Вернуть решение; prompt запрашивает связку, не подтверждая произнесение."""
        if type(now_ms) is not int or now_ms < self._last_ms:
            raise ValueError('now_ms must be a non-decreasing integer timestamp')
        if not isinstance(event, str) or event not in ('tick', 'response', 'cancel'):
            raise ValueError('unknown event')
        if type(active) is not bool or type(speaking) is not bool:
            raise ValueError('active and speaking must be booleans')

        self._last_ms = now_ms
        if self._state != 'pending':
            return ()
        if now_ms >= self._deadline_ms:
            self._state = 'timed_out'
            return ('timeout',)
        if event != 'tick':
            self._state = 'completed' if event == 'response' else 'cancelled'
            return (self._state,)
        if (active and not speaking and not self._prompt_emitted
                and now_ms - self._sent_ms > 1000):
            self._prompt_emitted = True
            return ('prompt',)
        return ()
