"""Cloud permits come from the coordinator, never from the desktop latch."""
def check(root):
    return 'unarmed' if not permit() else None
def permit():
    return False
