#!/usr/bin/env python3
"""Read a draft on stdin. Report literal signals separately from editorial judgement."""
import argparse
from collections import Counter
import json
import re
import sys
import unicodedata


# Literal examples from tells.md. The other patterns need a reader.
GROUPS = {
    "ru": {
        "opening": (2, "важно отметить|стоит подчеркнуть|следует сказать"),
        "intensifier": (5, "действительно|крайне"),
        "praise": (3, "ключевой|мощный|инновационный|поистине"),
        "era": (1, "в современном мире|в наши дни"),
        "binary": (2, "не только"),
        "intro": (1, "давайте разберёмся|итак"),
        "link": (3, "при этом|таким образом|более того"),
        "chat": (1, "надеюсь, это поможет|хотите, я распишу"),
        "tail": (3, "подчёркивая|отражая|обеспечивая"),
        "copula": (3, "является|представляет собой"),
        "source": (1, "эксперты считают|по мнению аналитиков"),
    },
    "en": {
        "em_dash": (4, "—"),
        "intensifier": (5, "really|truly"),
        "binary": (2, "it's not just"),
        "intro": (1, "here's the thing|let's dive in"),
        "stock": (2, "delve|leverage|robust|seamless"),
        "era": (1, "in today's fast-paced world"),
    },
}

FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})")
BLOCK = re.compile(r"^(?: {4}|\t| {0,3}(?:>|(?:пример|example):))", re.I)
HEADING = re.compile(r"^ {0,3}#{1,6}\s")
INLINE = re.compile(
    r"(?P<ticks>\x60+)[\s\S]*?(?P=ticks)|(?:https?://|www\.)\S+"
    r"|\[[^\]\n]*\]\([^\n]*?\)|<code\b[^>]*>[\s\S]*?</code>|<[^>\n]+>"
    r"|\$[^$\n]+\$(?!\d)|«[^»]*»|“[^”]*”|‘[^’]*’|\"[^\"\n]*\""
)


def parts(text, keep, counting=False):
    """Mark verbatim regions before splitting, so multiline spans stay intact."""
    protected = bytearray(len(text))

    def protect(start, end):
        protected[start:end] = b"\1" * (end - start)

    offset = 0
    fence = None
    for line in text.splitlines(keepends=True):
        end = offset + len(line)
        if fence:
            protect(offset, end)
            if fence.fullmatch(line):
                fence = None
        elif match := FENCE.match(line):
            mark = match[1]
            fence = re.compile(r" {0,3}" + mark[0] + "{%d,}" % len(mark) + r"\s*")
            protect(offset, end)
        elif BLOCK.match(line) or (counting and HEADING.match(line)):
            protect(offset, end)
        offset = end

    # Quotes inside code must never pair up across an ordinary paragraph.
    open_spans = list(re.finditer(rb"\x00+", protected))
    for literal in keep:
        if literal:
            for match in re.finditer(re.escape(literal), text):
                protect(*match.span())

    for span in open_spans:
        for match in INLINE.finditer(text, *span.span()):
            start, end = match.span()
            # A label may change delimiters. Preserve the wording and quoted speech.
            label = (not counting and match[0][0] in "«“‘"
                     and not text[:start].rstrip().endswith(":")
                     and re.fullmatch(r"[\w -]+", match[0][1:-1]))
            if label:
                protect(start + 1, end - 1)
            else:
                protect(start, end)

    for span in re.finditer(rb"\x01+|[^\x01]+", protected):
        start, end = span.span()
        for chunk in text[start:end].splitlines(keepends=True):
            yield bool(protected[start]), chunk


def count(text, lang, keep):
    body = "".join(re.sub(r"[^\r\n]", "\0", s) if protected else s
                   for protected, s in parts(text, keep, counting=True))
    paragraphs = [p for p in re.split(r"\n[ \t\r]*\n", body) if p.replace("\0", "").strip()]
    words = len(re.findall(r"\w+(?:[-'’]\w+)*", body))
    folded = "\0".join(paragraphs).casefold().replace("’", "'")
    hits = {}
    groups = {}
    review = []
    for group, (threshold, phrases) in GROUPS[lang].items():
        for phrase in phrases.split("|"):
            if group == "em_dash":
                hits[group] = body.count(phrase)
            else:
                pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, phrase.split())) + r"(?!\w)"
                hits[phrase] = len(re.findall(pattern, folded))
        total = hits[group] if group == "em_dash" else sum(hits[p] for p in phrases.split("|"))
        groups[group] = {"count": total, "per_1000": round(1000 * total / words, 2) if words else None}
        if words and total >= 2 and total * 1000 > threshold * words:
            review.append(group)
    return {"words": words, "paragraphs": len(paragraphs), "hits": hits,
            "groups": groups, "review": review}


KEYS = {
    "—": "-", "–": "-", "…": "...", "→": "->", "✓": "[x]", "•": "-",
    "«": '"', "»": '"', "“": '"', "”": '"', "„": '"',
    "‘": "'", "’": "'", "ʼ": "'", "\u00a0": " ", "\u202f": " ",
}
CLEAN = {"\ufeff": "", "\u200b": "", "\u00ad": ""}


def codepoint(char):
    return f"U+{ord(char):04X}"


def normalize(text, args):
    changes = Counter()
    review = Counter()
    mapping = CLEAN.copy()
    if args.mode == "keyboard":
        mapping.update(KEYS)
        mapping.update(dict.fromkeys(args.drop, ""))

    def convert(char):
        if char in mapping:
            changes[codepoint(char)] += 1
            return mapping[char]
        # Unknown symbols may carry meaning. Ask for review instead of deleting.
        if (not char.isascii() and not char.isalnum()
                and (args.mode == "keyboard" or unicodedata.category(char) == "Cf")):
            review[codepoint(char)] += 1
        return char

    result = []
    offset = 0
    for protected, chunk in parts(text, args.keep):
        line_start = offset == 0 or text[offset - 1] in "\r\n"
        offset += len(chunk)
        if not protected:
            line_end = offset == len(text) or chunk.endswith(("\n", "\r"))
            chunk = "".join(map(convert, chunk))
            # Two spaces before a Markdown newline are a hard line break.
            body = chunk.rstrip("\r\n")
            ending = chunk[len(body):]
            hard = (line_end and not args.plain and ending and body.endswith("  ")
                    and (body.strip() or not line_start))
            clean = body.rstrip(" \t") if line_end else body
            indent = len(clean) - len(clean.lstrip(" ")) if line_start else 0
            clean = clean[:indent] + re.sub(" {2,}", " ", clean[indent:])
            if hard:
                clean += "  "
            if clean != body:
                changes["spacing"] += 1
            chunk = clean + ending
        result.append(chunk)
    return "".join(result), changes, review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=["ru", "en"], default="ru")
    parser.add_argument("--keep", action="append", default=[], help="literal span to protect")
    parser.add_argument("--mode", choices=["keyboard", "print"], default="keyboard")
    parser.add_argument("--plain", action="store_true", help="no Markdown hard breaks")
    parser.add_argument("--drop", action="append", default=[], help="one reviewed decorative symbol")
    parser.add_argument("--check", action="store_true",
                        help="exit 1 for pending changes or unreviewed symbols")
    args = parser.parse_args()
    for symbol in args.drop:
        if len(symbol) != 1 or unicodedata.category(symbol) != "So":
            parser.error("--drop requires one decorative symbol")
    try:
        text = sys.stdin.buffer.read().decode("utf-8")
    except UnicodeDecodeError:
        parser.error("expected UTF-8 text on stdin")
    draft, changes, review = normalize(text, args)
    before = count(text, args.lang, args.keep)
    after = before if draft == text else count(draft, args.lang, args.keep)
    print(json.dumps({"before": before, "after": after, "text": draft,
                      "changed": changes, "review_symbols": review}, ensure_ascii=False))
    if args.check and (text != draft or review):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
