"""The one mirroring step. Views ask this object where things go; no view writes "left" or "right" itself.

Arabic charts run right to left (arabic_charts: mirrored, the default): categories and time start on the right,
number axes sit on the right, bars grow from right to left, panels and keys start on the right.
With arabic_charts: numbers_left_to_right, number and time axes keep the English direction; names, keys and
panels still start on the right. Bars always grow from the side their names are on.
"""


class Direction:
    def __init__(self, lang="en", mirror_numbers=True):
        self.rtl = lang == "ar"
        self.mirror_numbers = mirror_numbers

    # which way things run along x
    @property
    def reverse_categories(self):
        return self.rtl

    @property
    def reverse_time(self):
        return self.rtl and self.mirror_numbers

    @property
    def reverse_numbers(self):
        return self.rtl and self.mirror_numbers

    @property
    def reverse_bars(self):
        return self.rtl

    # where axes go
    @property
    def start_side(self):
        return "right" if self.rtl else "left"

    @property
    def end_side(self):
        return "left" if self.rtl else "right"

    @property
    def number_axis_side(self):
        """The side of the y axis of a line, scatter or column chart."""
        return "right" if self.reverse_numbers else "left"

    @property
    def name_side(self):
        """The side of the names of flat bars."""
        return self.start_side

    # text placed after the end of a mark (a bar's number, a line's name)
    def after(self, reversed_axis, gap=6):
        return {"align": "right", "dx": -gap} if reversed_axis else {"align": "left", "dx": gap}

    def before(self, reversed_axis, gap=6):
        return {"align": "left", "dx": gap} if reversed_axis else {"align": "right", "dx": -gap}

    def order(self, items):
        """Items laid out along a row, in reading order."""
        return list(reversed(items)) if self.rtl else list(items)

    @property
    def html_dir(self):
        return "rtl" if self.rtl else "ltr"
