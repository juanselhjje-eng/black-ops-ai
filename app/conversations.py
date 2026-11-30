from threading import RLock

# In-memory development store only. Replace with persistent storage before production.
_lock = RLock()
_states: dict[str, str] = {}


def get_mode(phone: str) -> str:
    with _lock:
        return _states.get(phone, "automatic")


def set_mode(phone: str, mode: str) -> str:
    if mode not in {"automatic", "human"}:
        raise ValueError("mode must be 'automatic' or 'human'")
    with _lock:
        _states[phone] = mode
    return mode
