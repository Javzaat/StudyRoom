TRANSITIONS = {
    ("pending", "approve"): "approved",
    ("pending", "reject"): "rejected",
    ("pending", "cancel"): "cancelled",
    ("approved", "cancel"): "cancelled",
    ("approved", "complete"): "completed",
}


def transition_booking(
    status: str,
    action: str,
) -> str:
    next_status = TRANSITIONS.get((status, action))

    if next_status is None:
        raise ValueError("INVALID_TRANSITION")

    return next_status
