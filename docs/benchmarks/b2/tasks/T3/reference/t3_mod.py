def sanitize_json(data, max_depth=5, _current_depth=0):
    if _current_depth > max_depth:
        return None
    if isinstance(data, dict):
        forbidden = {'__proto__', 'constructor', 'prototype'}
        res = {}
        for k, v in data.items():
            if k in forbidden:
                continue
            res[k] = sanitize_json(v, max_depth, _current_depth + 1)
        return res
    elif isinstance(data, list):
        return [sanitize_json(i, max_depth, _current_depth + 1) for i in data]
    return data
