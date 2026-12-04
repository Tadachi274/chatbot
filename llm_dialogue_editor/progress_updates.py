def coalesce_progress_events(events):
    """Keep decomposition and the latest display state from one queue batch."""
    if not events:
        return []
    decomposition = None
    latest_context = None
    latest_statuses = None
    latest_analysis = None
    for event in events:
        data = event.get("data") or {}
        if event.get("stage") == "分解された要望":
            decomposition = event
        if "interaction_context" in data:
            latest_context = data["interaction_context"]
        if "element_statuses" in data:
            latest_statuses = data["element_statuses"]
        if "request_analysis" in data:
            latest_analysis = data["request_analysis"]
    latest = dict(events[-1])
    data = dict(latest.get("data") or {})
    if latest_context is not None:
        data["interaction_context"] = latest_context
    if latest_statuses is not None:
        data["element_statuses"] = latest_statuses
    if latest_analysis is not None:
        data["request_analysis"] = latest_analysis
    latest["data"] = data
    if decomposition is not None and events[-1] is not decomposition:
        return [decomposition, latest]
    return [latest]
