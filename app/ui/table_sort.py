"""Click-to-sort for tables: arrow on the header, numbers by value, empty cells last, sort kept on refresh."""
import re

from ui.sort_indicator import apply_sort_arrow

_EMPTY = {"", "-", "—", "?"}
_AGE = re.compile(r"(\d+)([mhd])")
_AGE_MINUTES = {"m": 1, "h": 60, "d": 1440}
# A leading number followed by a unit, space, % or "(": 1,234 CR / 12.5% / 12.3 LY / 12/40 (30%), not 2026-12-05
_LEADING_NUMBER = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?(?=$|[\s%(/a-zA-Z])")


def _number(text):
    age = _AGE.fullmatch(text)
    if age:
        return int(age.group(1)) * _AGE_MINUTES[age.group(2)]
    match = _LEADING_NUMBER.match(text)
    return float(match.group().replace(",", "")) if match else None


def sorted_items(cells, descending):
    """Item ids from (text, item) pairs: numeric order when every filled cell is a number, else by text."""
    known = [(text.strip(), item) for text, item in cells if text.strip() not in _EMPTY]
    empty = [item for text, item in cells if text.strip() in _EMPTY]
    numbers = [_number(text) for text, _item in known]
    keys = numbers if known and None not in numbers else [text.casefold() for text, _item in known]
    order = sorted(zip(keys, (item for _text, item in known)), key=lambda pair: pair[0], reverse=descending)
    return [item for _key, item in order] + empty


class TableSorter:
    """Sorts a Treeview by the clicked header; first click ascending, next click reverses.

    Call reapply() after refilling the table so the player's chosen sort survives the refresh.
    """

    def __init__(self, tree):
        self.tree = tree
        self.column = None
        self.descending = False
        for col in tree["columns"]:
            if col != "_spacer":
                tree.heading(col, command=lambda c=col: self.sort_by(c))

    def sort_by(self, col):
        self.descending = col == self.column and not self.descending
        self.column = col
        self.reapply()

    def reapply(self):
        if self.column is None:
            return
        tree = self.tree
        cells = [(str(tree.set(item, self.column)), item) for item in tree.get_children("")]
        for index, item in enumerate(sorted_items(cells, self.descending)):
            tree.move(item, "", index)
        apply_sort_arrow(tree, self.column, self.descending)
