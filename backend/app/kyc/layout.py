"""OCR words -> positioned lines, plus label finding.

Tesseract gives words with boxes (normalised 0-1 in app/ocr.py). Documents
print a label ("Date of Birth") and its value either to the right on the same
line or *below it in the same column* (passport, driving licence). Reading
order alone gets the second case wrong ("Date of Birth  Valid Till" followed
by "12/05/2005  11/05/2045"), so value lookup here uses x positions.
"""
from dataclasses import dataclass, field


@dataclass
class Line:
    tokens: list                      # OCR token dicts, left to right
    text: str = ""
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    y1: float = 0.0
    spans: list = field(default_factory=list)   # (start, end) char span of each token in text

    @property
    def height(self) -> float:
        return max(self.y1 - self.y0, 1e-3)


def build_lines(tokens: list) -> list[Line]:
    groups: dict = {}
    for t in tokens:
        groups.setdefault(t["line"], []).append(t)
    lines = []
    for toks in groups.values():
        toks = sorted(toks, key=lambda t: t["box"][0])
        lines.append(make_line(toks))
    lines.sort(key=lambda ln: (round(ln.y0, 3), ln.x0))
    return lines


def make_line(toks: list) -> Line:
    text, spans = "", []
    for t in toks:
        if text:
            text += " "
        spans.append((len(text), len(text) + len(t["text"])))
        text += t["text"]
    xs0 = [t["box"][0] for t in toks]
    ys0 = [t["box"][1] for t in toks]
    xs1 = [t["box"][0] + t["box"][2] for t in toks]
    ys1 = [t["box"][1] + t["box"][3] for t in toks]
    return Line(toks, text, min(xs0), min(ys0), max(xs1), max(ys1), spans)


def tokens_in_span(line: Line, start: int, end: int) -> list[int]:
    return [i for i, (s, e) in enumerate(line.spans) if s < end and e > start]


@dataclass
class LabelHit:
    line_index: int
    start: int                        # char span in line.text
    end: int
    owner: object                     # FieldSpec (or None for layout-only labels)
    token_idx: list

    def x0(self, lines):
        return lines[self.line_index].tokens[self.token_idx[0]]["box"][0]


def find_labels(lines: list[Line], labelled: list) -> list[LabelHit]:
    """All label matches; where matches overlap, the longest wins.

    `labelled` = [(regex, owner)]. Longest-wins stops "Name" (label of `name`)
    from firing inside "Father's Name" or "Given Name(s)".
    """
    hits = []
    for li, line in enumerate(lines):
        found = []
        for rx, owner in labelled:
            for m in rx.finditer(line.text):
                if m.end() > m.start():
                    found.append((m.start(), m.end(), owner))
        found.sort(key=lambda f: (-(f[1] - f[0]), f[0]))
        taken = []
        for s, e, owner in found:
            if any(s < te and e > ts for ts, te, _ in taken):
                continue
            taken.append((s, e, owner))
        for s, e, owner in sorted(taken, key=lambda f: f[0]):
            idx = tokens_in_span(line, s, e)
            if idx:
                hits.append(LabelHit(li, s, e, owner, idx))
    return hits


def value_regions(lines: list[Line], hit: LabelHit, all_hits: list[LabelHit], max_lines: int = 1):
    """Where the value of a label can be: (same-line tokens, [below-lines tokens]).

    Same line: tokens after the label, up to the next label on that line.
    Below: the column under the label, from its left edge (minus a small
    tolerance) to the start of the next label on the label's line.
    """
    tol = 0.02
    line = lines[hit.line_index]
    same_line_hits = [h for h in all_hits if h.line_index == hit.line_index and h.start > hit.start]
    # Labels on the same visual row may be split into separate OCR lines:
    # treat any label whose line overlaps this one vertically as a row-mate.
    def same_row(j):
        other = lines[j]
        return min(line.y1, other.y1) - max(line.y0, other.y0) > 0.5 * min(line.height, other.height)
    label_x0 = hit.x0(lines)
    row_mates = [h for h in all_hits if h is not hit and same_row(h.line_index)
                 and lines[h.line_index].tokens[h.token_idx[0]]["box"][0] > label_x0]
    next_start = min((h.start for h in same_line_hits), default=None)
    last_tok = hit.token_idx[-1]
    same = []
    for i in range(last_tok + 1, len(line.tokens)):
        s, _ = line.spans[i]
        if next_start is not None and s >= next_start:
            break
        same.append(line.tokens[i])
    # A label token may carry the value glued on ("DOB:12/05/2005").
    tail = line.text[hit.end:line.spans[last_tok][1]].strip(" :")
    if sum(ch.isalnum() for ch in tail) >= 2:
        same.insert(0, {**line.tokens[last_tok], "text": tail})

    if same and same[-1]["text"].endswith(":") and len(same) <= 3:
        same = []                      # "Label: Other label:" - not a value
    x_start = label_x0 - tol
    x_end = min((lines[h.line_index].tokens[h.token_idx[0]]["box"][0] for h in row_mates), default=2.0) - tol
    label_lines = {h.line_index for h in all_hits}
    below, prev = [], line
    for j in range(hit.line_index + 1, len(lines)):
        cand = lines[j]
        if same_row(j):
            continue                   # a neighbour on the label's own row, not below it
        if cand.y0 - prev.y1 > 2.5 * line.height:
            break
        toks = [t for t in cand.tokens if x_start <= t["box"][0] < x_end]
        if not toks:
            continue
        if j in label_lines and any(
                h.line_index == j and x_start <= cand.tokens[h.token_idx[0]]["box"][0] < x_end for h in all_hits):
            break                      # reached the next label in this column
        below.append(toks)
        prev = cand
        if len(below) >= max_lines:
            break
    return same, below
