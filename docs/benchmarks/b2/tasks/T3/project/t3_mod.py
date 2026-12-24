def sanitize_json(data, max_depth=5, _current_depth=0):
    # BUG: doesn't check depth or nested forbidden keys
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if k != '__proto__'}
    return data
