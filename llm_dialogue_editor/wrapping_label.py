"""Stable wrapping for labels in width-constrained comparison columns."""


def bind_stable_wrapping(label):
    # A content-dependent requested width feeds wrapping changes back into grid.
    # Keep width negotiation independent of the text's current line breaks.
    label.configure(width=1)
    last_width = None

    def resize(event):
        nonlocal last_width
        width = int(event.width)
        if width <= 1 or width == last_width:
            return
        last_width = width
        inset = sum(label.winfo_pixels(label.cget(key))
                    for key in ("padx", "borderwidth", "highlightthickness"))
        target = max(1, width - 2 * inset)
        if label.winfo_pixels(label.cget("wraplength")) != target:
            label.configure(wraplength=target)

    label.bind("<Configure>", resize, add="+")
    return resize
