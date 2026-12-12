"""Tracking-event synchronisation through databallpy, used ONLY when a match has both.

Never fabricates a sync: with event data only, tracking data only, or video key frames only,
it returns None and says why.
"""
from __future__ import annotations


class SyncSkipped(RuntimeError):
    pass


def sync_match(tracking_path: str | None = None, event_path: str | None = None, *, provider_tracking: str = None,
               provider_events: str = None, metadata_path: str | None = None, **kw):
    """Run databallpy's synchronise_tracking_and_event_data on a match with both data types.

    Returns the synchronised databallpy Game, or raises SyncSkipped with a clear message.
    """
    if not tracking_path or not event_path:
        missing = "tracking" if not tracking_path else "event"
        raise SyncSkipped(f"no {missing} data for this match: sync skipped (we never fabricate one)")
    from databallpy import get_game  # imported here: heavy
    game = get_game(tracking_data_loc=tracking_path, tracking_metadata_loc=metadata_path,
                    tracking_data_provider=provider_tracking, event_data_loc=event_path,
                    event_data_provider=provider_events, **kw)
    if getattr(game, "tracking_data", None) is None or getattr(game, "event_data", None) is None:
        raise SyncSkipped("databallpy could not load both data types: sync skipped")
    game.synchronise_tracking_and_event_data()
    return game


def try_sync(**kw):
    """Like sync_match but returns (None, message) instead of raising."""
    try:
        return sync_match(**kw), "synchronised"
    except SyncSkipped as e:
        return None, str(e)
