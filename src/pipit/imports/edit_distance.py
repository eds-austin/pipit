"""How many edits apart two words are, for near names.

Ported from Scythebill ``ui/.../util/EditDistance.java`` (optimal string alignment).
"""

from __future__ import annotations


def edits_between(first: str, second: str) -> int:
    """Letters added, dropped or changed, and swaps of two adjacent letters, one edit each."""
    before: list[int] = []
    previous = list(range(len(second) + 1))
    for i in range(1, len(first) + 1):
        current = [i]
        for j in range(1, len(second) + 1):
            distance = min(
                previous[j] + 1,
                current[j - 1] + 1,
                previous[j - 1] + (first[i - 1] != second[j - 1]),
            )
            if i > 1 and j > 1 and first[i - 1] == second[j - 2] and first[i - 2] == second[j - 1]:
                distance = min(distance, before[j - 2] + 1)
            current.append(distance)
        before, previous = previous, current
    return previous[-1]


def is_one_swap(first: str, second: str) -> bool:
    """Whether one word is the other with just two adjacent letters swapped."""
    if len(first) != len(second):
        return False
    different = [i for i in range(len(first)) if first[i] != second[i]]
    if len(different) != 2 or different[1] != different[0] + 1:
        return False
    i, j = different
    return first[i] == second[j] and first[j] == second[i]


def allowed_edits(length: int) -> int:
    """The edits a word of ``length`` letters may have and still be a misspelling."""
    if length >= 9:
        return 2
    return 1 if length >= 5 else 0
