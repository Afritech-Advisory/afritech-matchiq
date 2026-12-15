"""One loader for every data tier.

    load_match("statsbomb", event_data=..., lineup_data=..., three_sixty_data=...)  -> kloppy EventDataset
    load_match("skillcorner", meta_data=..., raw_data=...)                          -> kloppy TrackingDataset
    load_match("afritech", path)                                                    -> list[Tag]
    load_match("statsbomb360_keyframes", match_id, cache_dir)                        -> list[(event, KeyFrame)]

require(dataset, "event" | "tracking") checks the type before use.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def load_match(provider, *args, **kw):
    if provider == "afritech":
        from afritech_matchdata.tags import read_tags
        return read_tags(*args, **kw)
    if provider == "statsbomb360_keyframes":
        from afritech_matchdata import statsbomb360 as sb
        match_id, cache_dir = args
        return sb.load_keyframes(sb.fetch(match_id, cache_dir), match_id)
    from kloppy import metrica, skillcorner, statsbomb
    loaders = {"statsbomb": statsbomb.load, "skillcorner": skillcorner.load, "metrica_csv": metrica.load_tracking_csv}
    if provider not in loaders:
        raise ValueError(f"unknown provider {provider!r}; known: afritech, statsbomb360_keyframes, {', '.join(loaders)}")
    return loaders[provider](*args, **kw)


def require(dataset, kind):
    from kloppy.domain import EventDataset, TrackingDataset
    want = {"event": EventDataset, "tracking": TrackingDataset}[kind]
    if not isinstance(dataset, want):
        raise TypeError(f"expected {kind} data, got {type(dataset).__name__}")
    return dataset
