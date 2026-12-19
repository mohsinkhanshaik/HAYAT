"""Formulas as plain characters for the chat window, and as words for the voice.

The brain writes maths for a typesetter: "$\\frac{42.1}{23} \\approx 1.83$". The window shows characters and the voice
says words, so a formula becomes "42.1/23 ≈ 1.83" or "42.1 over 23 is about 1.83". Only a dozen commands used to be
known; of 432 replies of the current brain, 122 binomials, 92 intersections and 38 remainders reached the reader as
"binom8-k", "A cap B" and "pmod13" (2026-12-09).

Prices, shell variables, file paths and inline code hold dollar signs and backslashes too, and are left alone.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

#: "$...$", "$$...$$", "\\(...\\)", "\\[...\\]".
_FORMULA = re.compile(
    r"\$\$(?P<shown>[^$]{1,900}?)\$\$|(?<![\\\d])\$(?P<inline>[^$\n]{1,300}?)(?<!\\)\$|"
    r"\\\((?P<round>.{1,300}?)\\\)|\\\[(?P<square>.{1,900}?)\\\]", re.DOTALL)
_INLINE_CODE = re.compile(r"(`+[^`\n]+`+)")

#: Signs between two things, shown with a space on either side.
_BETWEEN = {
    "times": "×", "cdot": "×", "div": "÷", "pm": "±", "mp": "∓", "ast": "*", "star": "⋆", "circ": "∘", "bullet": "•",
    "approx": "≈", "leq": "≤", "le": "≤", "leqslant": "≤", "geq": "≥", "ge": "≥", "geqslant": "≥", "neq": "≠", "ne": "≠",
    "ngtr": "≯", "nless": "≮", "lt": "<", "gt": ">", "gg": "≫", "ll": "≪", "sim": "~", "simeq": "≃", "cong": "≅",
    "equiv": "≡", "propto": "∝", "to": "→", "rightarrow": "→", "longrightarrow": "→", "leftarrow": "←",
    "leftrightarrow": "↔", "mapsto": "↦", "implies": "⇒", "Rightarrow": "⇒", "Longrightarrow": "⇒", "impliedby": "⇐",
    "Leftarrow": "⇐", "iff": "⇔", "Leftrightarrow": "⇔", "Longleftrightarrow": "⇔", "cap": "∩", "cup": "∪",
    "setminus": "∖", "smallsetminus": "∖", "in": "∈", "ni": "∋", "notin": "∉", "subset": "⊂", "subseteq": "⊆",
    "supset": "⊃", "supseteq": "⊇", "oplus": "⊕", "otimes": "⊗", "odot": "⊙", "land": "∧", "wedge": "∧", "lor": "∨",
    "vee": "∨", "mid": "|", "parallel": "∥", "perp": "⊥", "bmod": "mod", "mod": "mod",
}
#: Signs that stand for something themselves.
_SIGNS = {
    "infty": "∞", "ldots": "…", "cdots": "…", "dots": "…", "dotsc": "…", "dotsb": "…", "vdots": "⋮", "ddots": "⋱",
    "emptyset": "∅", "varnothing": "∅", "neg": "¬", "lnot": "¬", "forall": "∀", "exists": "∃", "nexists": "∄",
    "angle": "∠", "triangle": "△", "partial": "∂", "nabla": "∇", "degree": "°", "prime": "′", "ell": "ℓ", "hbar": "ħ",
    "therefore": "∴", "because": "∵", "checkmark": "✓", "square": "□", "blacksquare": "■", "qed": "∎", "Re": "Re",
    "Im": "Im", "colon": ":", "vert": "|", "lvert": "|", "rvert": "|", "Vert": "‖", "lVert": "‖", "rVert": "‖",
    "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉", "langle": "⟨", "rangle": "⟩", "lbrace": "\x01",
    "rbrace": "\x02", "sum": "Σ", "prod": "∏", "int": "∫", "iint": "∬", "oint": "∮", "bigcup": "⋃", "bigcap": "⋂",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ", "eta": "η",
    "theta": "θ", "vartheta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π",
    "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ",
    "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ",
    "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}
_FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "log", "ln",
              "lg", "exp", "max", "min", "gcd", "lcm", "lim", "sup", "inf", "det", "dim", "deg", "arg", "Pr"}
#: Layout only: a space, or nothing at all.
_SPACES = {"quad", "qquad", "enspace", "thinspace", "space", "newline"}
_NOTHING = {"left", "right", "middle", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr",
            "displaystyle", "textstyle", "scriptstyle", "limits", "nolimits", "nonumber", "notag", "hline", "cr"}
_STYLE = r"""\\(?:text(?:rm|bf|it|tt|sf|normal|color\{[^{}]*\})?|math(?:rm|bf|it|bb|cal|sf|tt|scr|frak|ord|op|bin|rel)|
    boldsymbol|bm|operatorname\*?|boxed|fbox|underline|mbox|hbox|emph|cancel|overbrace|underbrace|overline|vec|
    overrightarrow)\s*\{(?P<content>[^{}]*)\}"""
_STYLED = re.compile(_STYLE, re.VERBOSE)
_ACCENTS = {"bar": "\u0304", "hat": "\u0302", "widehat": "\u0302", "tilde": "\u0303", "widetilde": "\u0303",
            "dot": "\u0307", "ddot": "\u0308", "overline": "\u0304"}
_STRUCTURE = {"frac", "dfrac", "tfrac", "cfrac", "binom", "dbinom", "tbinom", "choose", "sqrt", "pmod", "pod", "begin",
              "end", "not", "xrightarrow", "xleftarrow", "text", "textbf", "textit", "textrm", "mathrm", "mathbf", "mathbb",
              "mathcal", "mathit", "mathsf", "operatorname", "boxed", "underline", "boldsymbol", "vec", "tag", "label",
              "overbrace", "underbrace", "stackrel", "substack"}
_KNOWN = frozenset(_BETWEEN) | frozenset(_SIGNS) | _FUNCTIONS | _SPACES | _NOTHING | frozenset(_ACCENTS) | _STRUCTURE
#: Short English words that make "5 to 10" a range of prices and not algebra.
_SHORT_WORDS = {"is", "to", "of", "or", "in", "at", "on", "an", "as", "by", "if", "it", "no", "so", "us", "we", "be",
                "do", "go", "he", "me", "my", "up", "am"}


def _inside(match: re.Match[str]) -> str:
    """What stands between the marks, whichever marks they are."""
    return next((group for group in match.groups() if group is not None), "")


def _is_math(match: re.Match[str]) -> bool:
    """Typeset maths, not two prices, two shell variables or a regular expression."""
    inner = _inside(match)
    if any(name in _KNOWN for name in re.findall(r"\\([a-zA-Z]+)", inner)) or "\\%" in inner:
        # "$HOME\left and $PATH": the closing mark of a formula has no space before it.
        return match["inline"] is None or inner[:1].isspace() == inner[-1:].isspace()
    if re.search(r"\\[a-zA-Z]", inner) or not inner.strip():
        return False
    plain = inner.strip()
    if re.fullmatch(r"[A-Za-z](?:[_^]\{?[\w+\-]{1,8}\}?)?'*", plain):       # a variable: "$x$", "$Q_{24}$"
        return True
    if match["inline"] is None and re.fullmatch(r"(?:\w-\w)+", plain):       # a class of characters, escaped: \\[a-z\\]
        return False
    words = re.findall(r"[A-Za-z]{2,}", plain)
    algebra = (re.fullmatch(r"[\w\s.,+\-*/=()\[\]<>|!'×÷−^{}:;≤≥≠≈%]+", plain) is not None
               and all(word in _FUNCTIONS or word == "mod" or len(word) == 2 and word.lower() not in _SHORT_WORDS
                       for word in words))
    if not algebra or plain[-1] in "+-*/=<(^_−×÷" or match.string[match.end():match.end() + 1].isdigit():
        return False
    if inner[:1].isspace() != inner[-1:].isspace() and match["inline"] is not None:
        return False            # "$5 and $10", "US$3 + A$4"
    return bool(re.search(r"\d", plain) and not words or re.search(r"[=+*/^_<>≤≥≠≈×÷]|\w\s*-\s*\w", plain))


def _part(value: str) -> str:
    """One side of a fraction or a power, in brackets when it is more than one number or name."""
    value = value.strip()
    return value if re.fullmatch(r"[\w.%°]+[²³′]?|\([^()]*\)|√\w+", value) else f"({value})"


def _fraction(match: re.Match[str]) -> str:
    """"2\\frac{1}{2}" is two and a half, not 21/2, and "\\frac{1}{2}mv^2" is not one over 2mv²."""
    over = f"{_part(match['top'])}/{_part(match['bottom'])}"
    before, after = match.string[:match.start()], match.string[match.end():]
    if re.search(r"\d$", before):
        return " " + over
    if re.search(r"[A-Za-z)\]]$", before) or re.match(r"\w|\(|\s*(?:[A-Za-z]|\\(?:text|math)\w*\{\w\})(?![A-Za-z])", after):
        return f"({over})"
    return over


def _environment(match: re.Match[str]) -> str:
    """A matrix, a set of cases or lines of working, on one line."""
    name = match["name"]
    rows = [row for row in match["body"].split("\x04") if row.strip()]
    if "matrix" in name or name == "array":
        return "[" + "; ".join(" ".join(cell.strip() for cell in row.split("&")) for row in rows) + "]"
    if name == "cases":
        return "\x01" + "; ".join(", ".join(cell.strip().rstrip(",") for cell in row.split("&")) for row in rows) + "\x02"
    return "\x04".join(row.replace("&", "") for row in rows)


def _sign(match: re.Match[str]) -> str:
    name = match[1]
    if name in _BETWEEN:
        return f" {_BETWEEN[name]} "
    if name in _SIGNS:
        return _SIGNS[name]
    if name in _FUNCTIONS:
        return f" {name} "
    if name in _SPACES:
        return " "
    return "" if name in _NOTHING else match[0]


def from_tex(formula: str) -> str:
    """One formula in plain characters: "\\binom{8-k}{k}" -> "C(8-k, k)"."""
    text = formula.replace("\\{", "\x01").replace("\\}", "\x02")
    text = re.sub(r"\\\\(?:\[[^\]]*\])?", "\x04", text)                     # the end of a line of working
    text = re.sub(r"\{,\}", ",", text)                                      # 1{,}000
    text = re.sub(r"\\([%$#_&])", lambda match: "\x05" if match[1] == "&" else "\x06" if match[1] == "_" else match[1], text)
    text = re.sub(r"\\[,;: ]", " ", text).replace("\\!", "").replace("\\|", "‖")
    text = re.sub(r"\\(?:left|right)\s*\.", "", text)
    text = re.sub(r"\\not\s*(?:=|\\in\b|\\equiv\b|\\subset\b)",
                  lambda match: {"=": " ≠ ", "n": " ∉ ", "v": " ≢ ", "t": " ⊄ "}[match[0][-1]], text)
    text = re.sub(r"\\(?:tag|label|hspace|vspace|phantom)\*?\s*\{[^{}]*\}", " ", text)
    text = re.sub(r"\\begin\{(?P<name>[a-zA-Z]+)\*?\}(?:\{[^{}]*\})*(?P<body>.*?)\\end\{(?P=name)\*?\}", _environment, text,
                  flags=re.DOTALL)
    text = re.sub(r"\\([a-zA-Z]+)", _sign, text)
    text = re.sub(r"\^\s*(?:\{\s*∘\s*\}|∘)\s?", "°", text)
    text = re.sub(r"\^\s*(?:\{\s*(′+)\s*\}|(′))", lambda match: match[1] or match[2], text)
    for _ in range(5):                                                      # from the inside out
        before = text
        text = re.sub(r"\\(bar|hat|widehat|tilde|widetilde|dot|ddot|overline)\s*(?:\{([^\W\d_])\}|\s([^\W\d_]))",
                      lambda match: unicodedata.normalize("NFC", (match[2] or match[3]) + _ACCENTS[match[1]]), text)
        text = _STYLED.sub(lambda match: match["content"], text)
        text = re.sub(r"\\(?:pmod|pod)\s*(?:\{([^{}]*)\}|(\w))", lambda match: f" (mod {match[1] or match[2]})", text)
        text = re.sub(r"\\[dt]?binom\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"C(\1, \2)", text)
        text = re.sub(r"\{([^{}]*)\\choose([^{}]*)\}", lambda match: f"C({match[1].strip()}, {match[2].strip()})", text)
        text = re.sub(r"\\x(?:right|left)arrow\s*\{([^{}]*)\}", r" —\1→ ", text)
        text = re.sub(r"\\sqrt\s*\[([^\]]*)\]\s*\{([^{}]*)\}",
                      lambda match: {"3": "∛", "4": "∜"}[match[1]] + _part(match[2]) if match[1] in {"3", "4"}
                      else f"{_part(match[2])}^(1/{match[1]})", text)
        text = re.sub(r"\\sqrt\s*(?:\{([^{}]*)\}|(\w))", lambda match: "√" + _part(match[1] or match[2]), text)
        text = re.sub(r"\\[dtc]?frac\s*\{(?P<top>[^{}]*)\}\s*\{(?P<bottom>[^{}]*)\}", _fraction, text)
        text = re.sub(r"\\[dt]?frac\s*(?P<top>\d)\s*(?P<bottom>\d)", _fraction, text)
        # "Σ(i=1 to n)", "∫(0 to 1)", "lim(h → 0)".
        text = re.sub(r"([Σ∏∫∬∮⋃⋂])\s*_(?:\{([^{}]*)\}|(\w))\s*(?:\^(?:\{([^{}]*)\}|(\w|∞)))?(?![_^])",
                      lambda match: f"{match[1]}({(match[2] or match[3]).strip()}"
                                    + (f" to {(match[4] or match[5]).strip()}" if match[4] or match[5] else "") + ") ", text)
        text = re.sub(r"\blim\s*_\s*\{([^{}]*)\}", lambda match: f"lim({' '.join(match[1].split())}) ", text)
        text = re.sub(r"\b(log|lg)\s*_\s*(?:\{(\d+)\}|(\d))", lambda match: match[1] + (match[2] or match[3]).translate(_LOW), text)
        text = re.sub(r"\^\s*\{([^{}\\]*)\}", lambda match: f"^{_part(match[1])}" if match[1].strip() else "", text)
        text = re.sub(r"_\s*\{(\d+)\}", r"\1", text)
        text = re.sub(r"_\s*\{([^{}\\]*)\}", lambda match: f"_{_part(match[1])}" if match[1].strip() else "", text)
        if text == before:
            break
    text = re.sub(r"\\(?:pmod|bmod|pod)\b", " mod ", text)
    text = re.sub(r"(?<=[^\W\d_])_(\d+)(?!\w)", r"\1", text)                  # "Q_1" is Q1; "a_n" stays
    text = re.sub(r"\^\(?([23])\)?(?![\d\w.])", lambda match: "²³"[int(match[1]) - 2], text)
    text = re.sub(r"[{}\\]", "", text).replace("&", " ")
    text = re.sub(r"\s*\x04\s*", "; ", text).strip(" ;")
    text = text.replace("\x01", "{").replace("\x02", "}").replace("\x05", "&").replace("\x06", "_")
    text = " ".join(text.split())
    text = re.sub(r"(?<=[(\[⌊⌈⟨{])\s+|\s+(?=[)\]⌋⌉⟩},])", "", text)
    return re.sub(rf"\b({'|'.join(sorted(_FUNCTIONS, key=len, reverse=True))}) \(", r"\1(", text)


_LOW = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def _each_formula(text: str, change: Callable[[str], str]) -> str:
    """The text with every formula put through `change`. A dollar that opens no formula may still close none: "$5, so
    $x = 5$" holds one price and one formula."""
    pieces, done, position = [], 0, 0
    while match := _FORMULA.search(text, position):
        if _is_math(match):
            pieces += [text[done:match.start()], change(_inside(match))]
            done = position = match.end()
        else:
            position = match.start() + (2 if match[0].startswith("$$") else 1)
    return "".join(pieces) + text[done:] if pieces else text


def _outside_code(text: str, change: Callable[[str], str]) -> str:
    text = str(text or "")
    if "$" not in text and "\\" not in text:
        return text
    return "".join(piece if index % 2 else _each_formula(piece, change)
                   for index, piece in enumerate(_INLINE_CODE.split(text)))


def plain_math(text: str) -> str:
    """Formulas in a reply as plain characters: "$18 \\times 7 = 126$" -> "18 × 7 = 126", "$126$" -> "126"."""
    return _outside_code(text, from_tex)


_NAMES = {letter: name for name, letter in _SIGNS.items() if "\u0370" <= letter <= "\u03ff" and not name.startswith("var")}
#: "Average ≈ 1.83" is "is about 1.83"; a formula that opens with the sign ("It took ≈ 5 days") is "about 5".
_COMPARED = {"≈": "about", "~": "about", "≤": "at most", "≥": "at least", "<": "less than", ">": "more than", "≠": "not"}
_SAID = {"×": " times ", "÷": " divided by ", "±": " plus or minus ", "∓": " minus or plus ", "→": " to ", "∞": " infinity ",
         "%": " percent", "∩": " and ", "∪": " or ", "∖": " without ", "∈": " in ", "∉": " not in ", "⇒": ", so ",
         "⇔": " exactly when ", "≡": " is congruent to ", "²": " squared", "³": " cubed", "°": " degrees",
         "…": " and so on ", "⌊": "", "⌈": "",
         "⌋": " rounded down", "⌉": " rounded up", "∧": " and ", "∨": " or ", "¬": "not ", "∫": " the integral ",
         "Σ": " the sum ", "∏": " the product ", "|": " given ", "∛": " the cube root of ", "√": " the square root of "}


def said(plain: str) -> str:
    """A formula in plain characters, in words: "42.1/23 ≈ 1.83" -> "42.1 over 23 is about 1.83"."""
    text = re.sub(r"\bC\(([^(),]+), ([^(),]+)\)", r"\1 choose \2", plain)
    text = re.sub(r"\|([^|]+)\|", r"the size of \1", text)
    text = re.sub(r"\(([^()]*)\)/\(([^()]*)\)", r"\1 over \2", text)
    text = re.sub(r"(?<=[\w).])/(?=[\w(])", " over ", text)
    text = re.sub(r"\^\(([^()]*)\)|\^(\w+)", lambda match: f" to the power {match[1] or match[2]}", text)
    text = re.sub(r"\(mod (\w+)\)", r"modulo \1", text)
    text = text.replace("_", " ")
    text = re.sub(r"(^\s*)?([≈~≤≥<>≠])", lambda match: f" {'' if match[1] is not None else 'is '}{_COMPARED[match[2]]} ", text)
    for sign, words in _SAID.items():
        text = text.replace(sign, words)
    for letter, name in _NAMES.items():
        text = text.replace(letter, f" {name} ")
    return re.sub(r"\s+([,.;:)])", r"\1", " ".join(text.split()))


def spoken_math(text: str) -> str:
    """Formulas in a reply as words, for the voice."""
    return _outside_code(text, lambda formula: said(from_tex(formula)))
