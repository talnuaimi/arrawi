"""Sizes in pixels on the three-unit grid, and the limits that follow from a card's size."""
import math

SIZE_NAMES = {"compact": (1, 1), "wide": (2, 1), "tall": (1, 2), "large": (2, 2), "full width": (3, 1), "full": (3, 2)}


def card_size(size):
    """(units across, units down) from (2, 1), "2x1" or a size name. Across is 1 to 3 (the grid has three units); down is 1 to 6."""
    try:
        if isinstance(size, str):
            text = size.strip().lower()
            if text in SIZE_NAMES:
                return SIZE_NAMES[text]
            size = text.split("x", 1)
        across, down = size
        across, down = int(across), int(down)
    except (TypeError, ValueError):
        across = down = None
    if across is None or not 1 <= across <= 3 or not 1 <= down <= 6:
        from .plan import ChartProblem
        raise ChartProblem(f"size={size!r} is not a card size. Use (units across, units down), such as (2, 1): 1 to 3 across and 1 to 6 down, "
                           f"or a name: {', '.join(SIZE_NAMES)}.")
    return across, down


def unit_width(style):
    return (float(style["canvas_width"]) - 2 * float(style["gap"])) / 3


def card_pixels(style, size):
    across, down = card_size(size)
    return (across * unit_width(style) + (across - 1) * float(style["gap"]),
            down * float(style["row_height"]) + (down - 1) * float(style["gap"]))


def text_lines(text, size_px, width):
    """Roughly how many lines a piece of text takes."""
    if not text:
        return 0
    return max(1, math.ceil(len(str(text)) * size_px * 0.55 / max(width, 1)))


def chart_space(style, size, title="", subtitle="", key_rows=0, note_lines=0):
    """The pixels left for the picture inside a card, after the title, subtitle, colour key and notes."""
    width, height = card_pixels(style, size)
    inset = float(style["card_inset"])
    inner = width - 2 * inset
    used = text_lines(title, style.px("card_title_size"), inner) * style.px("card_title_size") * 1.3
    used += text_lines(subtitle, style.px("card_subtitle_size"), inner) * style.px("card_subtitle_size") * 1.4
    used += 12 if (title or subtitle) else 0
    used += key_rows * (style.px("axis_label_size") + 10)
    used += note_lines * (style.px("note_size") * 1.4) + (6 if note_lines else 0)
    return max(80, round(inner)), max(60, round(height - 2 * inset - used))


def most_flat_bars(height, groups=1):
    return max(3, int(height // (21 * max(1, groups) ** 0.6)))


THIN_COLUMN = 16          # the narrowest column a date can have: the day number fits under it, with the month below


def most_date_columns(width):
    """How many date columns fit side by side when each period is kept (a month of days on a two-unit card)."""
    return max(3, int(width // THIN_COLUMN))


def most_columns(width, groups=1):
    return max(3, int(width // (34 * max(1, groups) ** 0.6)))


def panel_grid(count, width, height, header=18, min_width=110, min_height=80, gap=10):
    """(across, down, panel width, panel height) for count panels, closest to 1.6 times wider than tall, or None."""
    best = None
    for across in range(1, count + 1):
        down = math.ceil(count / across)
        panel_width = (width - gap * (across - 1)) / across
        panel_height = (height - down * header - gap * (down - 1)) / down
        if panel_width < min_width or panel_height < min_height:
            continue
        score = abs(math.log((panel_width / panel_height) / 1.6))
        if best is None or score < best[0]:
            best = (score, across, down, panel_width, panel_height)
    return None if best is None else best[1:]


def most_panels(width, height):
    """The most panels a card can hold."""
    count = 1
    while count < 30 and panel_grid(count + 1, width, height):
        count += 1
    return count


def most_point_labels(size):
    across, down = card_size(size)
    area = across * down
    return 8 if area <= 1 else 12 if area <= 2 else 20
