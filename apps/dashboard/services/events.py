"""Filter jenis kejadian untuk log di dashboard."""
from .constants import EVENT_FILTERS


def build_event_filters(active_key):
    return [
        {"key": key, "label": label, "active": key == active_key}
        for key, label in EVENT_FILTERS
    ]
