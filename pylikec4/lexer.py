"""Tokenizer for the LikeC4 DSL."""

from __future__ import annotations

from dataclasses import dataclass

from .errors import ParseError


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    line: int
    col: int


_MULTI_SYMBOLS = ("<->", "<-", "->", "-[", "==", "!=", "**", "<=", ">=")
_SINGLE_SYMBOLS = "{}()[],:;=. *#%@+-/|<>"


def tokenize(text: str, source: str | None = None) -> list[Token]:
    """Turn LikeC4 source text into a list of tokens (always ending with EOF)."""
    tokens: list[Token] = []
    i = 0
    n = len(text)
    line = 1
    col = 1

    def error(msg: str, l: int | None = None, c: int | None = None) -> ParseError:
        return ParseError(msg, source=source, line=l or line, col=c or col)

    def advance(count: int = 1) -> None:
        nonlocal i, line, col
        for _ in range(count):
            if i >= n:
                return
            if text[i] == "\n":
                line += 1
                col = 1
            else:
                col += 1
            i += 1

    def read_string(quote: str) -> None:
        start_line, start_col = line, col
        triple = text.startswith(quote * 3, i)
        qlen = 3 if triple else 1
        advance(qlen)
        out: list[str] = []
        while i < n:
            ch = text[i]
            if triple and text.startswith(quote * 3, i):
                advance(3)
                tokens.append(Token("STRING", "".join(out), start_line, start_col))
                return
            if not triple and ch == quote:
                advance()
                tokens.append(Token("STRING", "".join(out), start_line, start_col))
                return
            if ch == "\\" and i + 1 < n:
                nxt = text[i + 1]
                mapping = {"n": "\n", "t": "\t", "r": "\r", "'": "'", '"': '"', "\\": "\\"}
                if nxt in mapping:
                    out.append(mapping[nxt])
                    advance(2)
                    continue
                out.append("\\")
                advance()
                # Keep the next character as written.
                out.append(text[i])
                advance()
                continue
            out.append(ch)
            advance()
        raise error("unterminated string", start_line, start_col)

    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            advance()
            continue
        if text.startswith("//", i):
            while i < n and text[i] != "\n":
                advance()
            continue
        if text.startswith("/*", i):
            start_line, start_col = line, col
            advance(2)
            while i < n and not text.startswith("*/", i):
                advance()
            if i >= n:
                raise error("unterminated block comment", start_line, start_col)
            advance(2)
            continue
        if ch in "'\"":
            read_string(ch)
            continue
        if ch == "#":
            start_line, start_col = line, col
            advance()
            start = i
            while i < n and (text[i].isalnum() or text[i] in "_-"):
                advance()
            if i == start:
                tokens.append(Token("SYMBOL", "#", start_line, start_col))
            else:
                tokens.append(Token("TAG", text[start:i], start_line, start_col))
            continue
        if ch.isdigit():
            start_line, start_col = line, col
            start = i
            while i < n and (
                text[i].isdigit() or (text[i] == "." and i + 1 < n and text[i + 1].isdigit())
            ):
                advance()
            tokens.append(Token("NUMBER", text[start:i], start_line, start_col))
            continue
        if ch.isalpha() or ch == "_":
            start_line, start_col = line, col
            start = i
            advance()
            while i < n:
                c = text[i]
                if c.isalnum() or c == "_":
                    advance()
                elif c == "-" and i + 1 < n and (text[i + 1].isalnum() or text[i + 1] in "_-"):
                    advance()
                else:
                    break
            tokens.append(Token("IDENT", text[start:i], start_line, start_col))
            continue
        matched = False
        for sym in _MULTI_SYMBOLS:
            if text.startswith(sym, i):
                tokens.append(Token("SYMBOL", sym, line, col))
                advance(len(sym))
                matched = True
                break
        if matched:
            continue
        if ch in _SINGLE_SYMBOLS:
            tokens.append(Token("SYMBOL", ch, line, col))
            advance()
            continue
        raise error(f"unexpected character {ch!r}")

    tokens.append(Token("EOF", "", line, col))
    return tokens
