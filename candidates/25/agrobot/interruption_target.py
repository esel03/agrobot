"""Выбор адресата по снимку вызывающей стороны без управления выводом."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PlaybackKey:
    session_id: str
    turn_id: int
    response_id: str
    playback_epoch: int

    def __post_init__(self) -> None:
        if not isinstance(self.session_id, str) or not self.session_id:
            raise ValueError('session_id must be a non-empty string')
        if not isinstance(self.response_id, str) or not self.response_id:
            raise ValueError('response_id must be a non-empty string')
        if type(self.turn_id) is not int or self.turn_id < 0:
            raise ValueError('turn_id must be a non-negative integer')
        if type(self.playback_epoch) is not int or self.playback_epoch < 0:
            raise ValueError('playback_epoch must be a non-negative integer')


@dataclass(frozen=True)
class TargetDecision:
    target: PlaybackKey | None
    reason: str


def resolve_interruption(active: PlaybackKey | None, event: PlaybackKey) -> TargetDecision:
    if active is None:
        return TargetDecision(None, 'no_active')
    if event.session_id != active.session_id:
        return TargetDecision(None, 'foreign_session')
    if event.turn_id != active.turn_id:
        return TargetDecision(None, 'wrong_turn')
    if event.response_id != active.response_id:
        return TargetDecision(None, 'wrong_response')
    if event.playback_epoch < active.playback_epoch:
        return TargetDecision(None, 'stale_epoch')
    if event.playback_epoch > active.playback_epoch:
        return TargetDecision(None, 'future_epoch')
    return TargetDecision(active, 'match')


def accepts_event(active: PlaybackKey | None, event: PlaybackKey) -> bool:
    return resolve_interruption(active, event).target is not None
