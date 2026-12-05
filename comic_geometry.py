def omni_canvas_size(width: int, height: int) -> tuple[int, int]:
    """Return the size of the 16:9 canvas without scaling the original artwork."""
    target_width = (height * 16 + 4) // 9
    if width <= target_width:
        return target_width, height
    return width, (width * 9 + 8) // 16
