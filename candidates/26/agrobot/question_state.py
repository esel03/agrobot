"""Pure conversation transitions. Effects describe work for the caller."""

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Question:
    question_id: str
    table_id: str
    item_id: str
    field: str
    source: str
    turn_id: str
    kind: str

    def __post_init__(self):
        if self.kind not in ('base', 'clarification', 'recap'):
            raise ValueError(self.kind)


@dataclass(frozen=True)
class Event:
    kind: str
    question: Question | None = None
    question_id: str | None = None
    response_id: str | None = None
    generation: int | None = None


@dataclass(frozen=True)
class Context:
    allowed: bool
    human_speaking: bool
    robot_speaking: bool
    resolved_ids: set[str]
    heard_facts: tuple[str, ...]
    expired: bool


@dataclass(frozen=True)
class Effect:
    kind: str
    question_id: str | None = None
    fact_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class Attempt:
    question_id: str
    status: str = 'selected'
    response_id: str | None = None
    generation: int | None = None
    answer_started: bool = False
    is_recap: bool = False

    def matches(self, event: Event) -> bool:
        return (self.question_id == event.question_id
                and self.response_id is not None and self.response_id == event.response_id
                and self.generation == event.generation)


@dataclass
class State:
    questions: dict[str, Question] = field(default_factory=dict)
    statuses: dict[str, str] = field(default_factory=dict)
    queue: tuple[str, ...] = ()
    active: Attempt | None = None
    history: tuple[Attempt, ...] = ()
    post_call: tuple[str, ...] = ()
    recap_used: bool = False
    expired: bool = False
    finished: bool = False
    incomplete: bool = False


_EVENTS = frozenset(('enqueue', 'select', 'commit', 'playback_started', 'playback_done',
                     'playback_aborted', 'delivery_unknown', 'processed', 'reevaluate',
                     'ack', 'finish'))


def _next(state: State) -> str | None:
    # Keep the selected question in FIFO position until commit succeeds.
    return min(state.queue, key=lambda key: state.questions[key].kind != 'clarification',
               default=None)


def _can_speak(context: Context) -> bool:
    return context.allowed and not context.human_speaking and not context.robot_speaking


def _resolve(state: State, context: Context) -> None:
    for key in state.queue:
        if key in context.resolved_ids:
            state.statuses[key] = 'resolved'
    state.queue = tuple(key for key in state.queue if key not in context.resolved_ids)


def _set_status(state: State, status: str) -> None:
    # Recaps live in active/history, outside the external question namespace.
    state.active = replace(state.active, status=status)
    if not state.active.is_recap:
        state.statuses[state.active.question_id] = status


def _release(state: State, status: str) -> None:
    _set_status(state, status)
    state.history += (state.active,)
    state.active = None


def _post_call(state: State, key: str) -> Effect:
    state.statuses[key] = 'post_call'
    state.post_call += (key,)
    return Effect('post_call', key)


def _close(state: State, context: Context) -> tuple[Effect, ...]:
    _resolve(state, context)
    effects = []
    for key in state.queue:
        if state.questions[key].kind == 'clarification':
            effects.append(_post_call(state, key))
        else:
            state.statuses[key] = 'cancelled'
    state.queue = ()
    state.finished = True
    state.incomplete = state.expired
    effects.append(Effect('finish_incomplete' if state.incomplete else 'finish'))
    return tuple(effects)


def _commit(state: State, event: Event, context: Context) -> tuple[Effect, ...]:
    active = state.active
    if (not active or active.status != 'selected' or active.question_id != event.question_id
            or event.response_id is None or event.generation is None):
        return ()
    if any((a.response_id, a.generation) == (event.response_id, event.generation)
           for a in state.history):
        return ()

    key = active.question_id
    state.active = replace(active, response_id=event.response_id, generation=event.generation)
    _resolve(state, context)
    recap = active.is_recap
    if recap:
        eligible = not state.queue and not state.recap_used and bool(context.heard_facts)
    else:
        eligible = _next(state) == key
    if state.expired or not _can_speak(context) or not eligible:
        _release(state, 'cancelled')
        if not recap:
            state.statuses[key] = 'planned' if key in state.queue else 'resolved'
        return ()

    if recap:
        state.recap_used = True
    else:
        state.queue = tuple(q for q in state.queue if q != key)
    _set_status(state, 'committed')
    return (Effect('play', key, context.heard_facts if recap else ()),)


def _delivery(state: State, event: Event, context: Context) -> tuple[Effect, ...]:
    active = state.active
    if not active or not active.matches(event):
        return ()
    key = active.question_id
    if event.kind == 'playback_started' and active.status == 'committed':
        _set_status(state, 'playing')
    elif event.kind == 'playback_done' and active.status == 'playing':
        if state.expired and not context.human_speaking:
            _release(state, 'done')
        else:
            state.active = replace(active, answer_started=context.human_speaking)
            _set_status(state, 'waiting')
            if not state.expired:
                return (Effect('wait_answer', key),)
    elif event.kind == 'processed' and active.status == 'waiting':
        _release(state, 'processed')
        _resolve(state, context)
    elif active.status in ('committed', 'playing'):
        if event.kind == 'playback_aborted':
            _release(state, 'aborted')
        elif event.kind == 'delivery_unknown':
            _release(state, 'delivery_unknown')
    return ()


def _reevaluate(state: State, event: Event, context: Context) -> None:
    key = event.question_id
    if state.statuses.get(key) not in ('aborted', 'delivery_unknown'):
        return
    last = next(a for a in reversed(state.history) if not a.is_recap and a.question_id == key)
    if not last.matches(event):
        return
    if key in context.resolved_ids:
        state.statuses[key] = 'resolved'
    else:
        state.statuses[key] = 'planned'
        # Dictionary insertion order records original arrival, not retry time.
        pending = set(state.queue)
        pending.add(key)
        state.queue = tuple(q for q in state.questions if q in pending)


def _choose(state: State, context: Context, finishing: bool) -> tuple[Effect, ...]:
    if state.active or state.expired:
        return ()
    _resolve(state, context)
    if finishing:
        if state.queue:
            return ()
        if state.recap_used or not context.heard_facts:
            return _close(state, context)
        if not _can_speak(context):
            return ()
        key = 'recap'
        previous = {a.question_id for a in state.history if a.is_recap}
        while key in state.questions or key in context.resolved_ids or key in previous:
            key += '_'
        effect = Effect('recap', key, context.heard_facts)
    else:
        key = _next(state)
        if key is None or not _can_speak(context):
            return ()
        effect = Effect('selected', key)
        state.statuses[key] = 'selected'
    state.active = Attempt(key, is_recap=finishing)
    return (effect,)


def _enqueue(state: State, question: Question, context: Context) -> tuple[Effect, ...]:
    key = question.question_id
    # Only finish can create a recap, never the external queue.
    if key in state.questions or question.kind == 'recap':
        return ()
    if state.finished and question.kind != 'clarification':
        return ()
    state.questions[key] = question
    if key in context.resolved_ids:
        state.statuses[key] = 'resolved'
    elif state.finished:
        return (_post_call(state, key),)
    else:
        state.statuses[key] = 'planned'
        state.queue += (key,)
    return ()


def step(state: State, event: Event, context: Context) -> tuple[State, tuple[Effect, ...]]:
    if event.kind not in _EVENTS:
        raise ValueError(event.kind)
    # Only the dictionaries need copying; attempts and sequences are immutable.
    state = replace(state, questions=state.questions.copy(), statuses=state.statuses.copy())
    effects = ()
    if event.kind == 'enqueue' and event.question is not None:
        effects = _enqueue(state, event.question, context)
    if state.finished:
        return state, effects

    # Speech and expiry are observations, not properties of the event carrying them.
    state.expired |= context.expired
    if state.active and state.active.status == 'waiting' and context.human_speaking:
        state.active = replace(state.active, answer_started=True)

    if event.kind in ('select', 'finish'):
        effects = _choose(state, context, event.kind == 'finish')
    elif event.kind == 'commit':
        effects = _commit(state, event, context)
    elif event.kind == 'reevaluate':
        _reevaluate(state, event, context)
    elif event.kind not in ('enqueue', 'ack'):
        effects = _delivery(state, event, context)

    if state.expired:
        active = state.active
        if active and active.status == 'selected':
            _release(state, 'cancelled')
        elif active and active.status == 'waiting' and not active.answer_started:
            _release(state, 'done')
        # Drain committed playback or an answer already in progress, even in a pause.
        if not state.active:
            effects = _close(state, context)
        else:
            _resolve(state, context)
    return state, effects
