r"""Formulas written for a typesetter, as the chat window shows them and as the voice says them.

Every case but the plainest is the shape of something the brain wrote: 432 saved replies held 122 binomials, 92
intersections and 38 remainders, shown as "binom8-k", "A cap B" and "pmod13" until 2026-12-09.
"""
from __future__ import annotations

import pytest

from app.maths_text import plain_math, spoken_math
from app.speech_text import speakable


@pytest.mark.parametrize("written,shown", [
    (r"Differences $(O - I) \pmod{10}$: $-5 \equiv 5 \pmod{10}$", "Differences (O - I) (mod 10): -5 ≡ 5 (mod 10)"),
    (r"$(35+28) \bmod 13 = 11$", "(35+28) mod 13 = 11"),
    (r"there are $\binom{8-k}{k}$ ways", "there are C(8-k, k) ways"),
    (r"$P(B | A) = \frac{P(A \cap B)}{P(A)}$", "P(B | A) = (P(A ∩ B))/(P(A))"),
    (r"$\lfloor 71 / 2 \rfloor = 35$", "⌊71 / 2⌋ = 35"),
    (r"the set $(A \cup B) \setminus C$, where $D_{10} \notin A$", "the set (A ∪ B) ∖ C, where D10 ∉ A"),
    (r"$a \oplus b$ and $a \otimes b$", "a ⊕ b and a ⊗ b"),
    (r"$2^{10} = 1024$, $2^{n+1}$ and $x^2 + y^3$", "2^10 = 1024, 2^(n+1) and x² + y³"),
    (r"$\mathbf{2}$, $\boxed{719}$, $90^\circ$, $1{,}000 \times 3$", "2, 719, 90°, 1,000 × 3"),
    (r"\(x = 5\), so \[ y = \frac{1}{2} \]", "x = 5, so y = 1/2"),
    (r"$$\text{Litres needed} = \frac{\text{Total area}}{\text{Area per litre}}$$",
     "Litres needed = (Total area)/(Area per litre)"),
    (r"$$\begin{aligned} a &= 1 \\ b &= 2 \end{aligned}$$", "a = 1; b = 2"),
    (r"$\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}$", "[1 2; 3 4]"),
    (r"$f(x) = \begin{cases} x & x > 0 \\ -x & x \le 0 \end{cases}$", "f(x) = {x, x > 0; -x, x ≤ 0}"),
    (r"$S_{n-1} = a_1 + \dots + a_n$", "S_(n-1) = a1 + … + a_n"),
    (r"$\sum_{i=1}^{n} i = \frac{n(n+1)}{2}$", "Σ(i=1 to n) i = (n(n+1))/2"),
    (r"$f'(x) = \lim_{h \to 0} \frac{f(x+h) - f(x)}{h}$", "f'(x) = lim(h → 0) (f(x+h) - f(x))/h"),
    (r"$\sqrt{x^2 + 1}$, $\sqrt[3]{27} = 3$, $\log_2 8 = 3$", "√(x² + 1), ∛27 = 3, log₂ 8 = 3"),
    (r"$x \in \{1, 2, 3\}$ and $|x| \leq 5 \implies x \ge -5$", "x ∈ {1, 2, 3} and |x| ≤ 5 ⇒ x ≥ -5"),
    (r"$\hat{y} = 2\sin\theta$", "ŷ = 2 sin θ"),
])
def test_a_formula_is_shown_in_plain_characters(written, shown):
    assert plain_math(written) == shown


def test_a_mixed_number_and_a_factor_keep_their_value():
    """Dropping the layout alone turned 2½ into 21/2, and half of mv² into one over 2mv²."""
    assert plain_math(r"It takes $2\frac{1}{2}$ hours.") == "It takes 2 1/2 hours."
    assert plain_math(r"$E = \frac{1}{2}mv^2$") == "E = (1/2)mv²"
    assert plain_math(r"$\frac{\frac{a}{b}}{c}$ is $\frac{a}{bc}$") == "(a/b)/c is a/bc"


@pytest.mark.parametrize("text", [
    "It costs $5 and $10, so $5-$10 in all, or US$3 + A$4.",
    "5$, 6$ and 7$",
    r"`\(x\)` matches a bracket, and `$x^2$` is how to type it",
    r"Open C:\Users\me\left and \\server\times\share.",
    r"Set $HOME\bin and $PATH, or ${HOME}/bin:$PATH, or $a/$b.",
    r"Use \( and \) to match brackets, or \[a-z\] for a letter.",
    "No formula here.", "",
])
def test_dollars_and_backslashes_that_are_no_formula_stay_as_they_are(text):
    assert plain_math(text) == text


def test_a_price_before_a_formula_does_not_swallow_it():
    assert plain_math("It is $5, so $x = 5$ and $y = 6$.") == "It is $5, so x = 5 and y = 6."


@pytest.mark.parametrize("written,heard", [
    (r"$18 \times 7 = 126$", "18 times 7 = 126"),
    (r"there are $\binom{8}{3}$ ways", "there are 8 choose 3 ways"),
    (r"$\frac{42.1}{23} \approx 1.83$", "42.1 over 23 is about 1.83"),
    (r"It took $\approx 5$ days", "It took about 5 days"),
    (r"$P(A \cap B) \le 0.5$", "P(A and B) is at most 0.5"),
    (r"$x^2 + 2^{10} \equiv 1 \pmod{7}$", "x squared + 2 to the power 10 is congruent to 1 modulo 7"),
    (r"$\sqrt{16} = 4$", "the square root of 16 = 4"),
])
def test_a_formula_is_said_in_words(written, heard):
    assert spoken_math(written) == heard


def test_prices_in_a_list_are_said_with_their_currency_once():
    """"$10, range" was said "10, dollars range"."""
    assert speakable("It costs $5 and $10, then $1,250.50 later.") == (
        "It costs 5 dollars and 10 dollars, then 1,250 dollars later.")
