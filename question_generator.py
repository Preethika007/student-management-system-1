import random
from fractions import Fraction
from math import gcd, comb, perm, factorial
from collections import Counter

_r = random.Random(2026)
LEVELS = ["Easy", "Medium", "Hard"]


def _n(x):
    x = round(x, 2)
    return int(x) if x == int(x) else x


def _mk(q, correct, steps, level, unit="", prefix="", spread=None):
    correct = _n(correct)
    is_int = isinstance(correct, int)
    sp = spread if spread else max(1, abs(correct) * 0.1)
    opts = {correct}
    tries = 0
    while len(opts) < 4 and tries < 500:
        tries += 1
        d = correct + _r.choice([-4, -3, -2, -1, 1, 2, 3, 4]) * sp
        d = int(round(d)) if is_int else round(d, 2)
        if d > 0:
            opts.add(d)
    opts = list(opts)
    _r.shuffle(opts)
    return {
        "q": q,
        "options": [prefix + str(o) + unit for o in opts],
        "ans": opts.index(correct),
        "steps": steps,
        "level": level,
    }


def _percent(level):
    if level == "Easy":
        p = _r.choice([5, 10, 20, 25, 50])
        n = _r.randrange(100, 1001, 20)
        ans = _n(p * n / 100)
        return _mk(f"What is {p}% of {n}?", ans,
                   [f"{p}% of {n} = ({p}/100) x {n}", f"= {p * n}/100", f"= {ans}"], level)
    if level == "Medium":
        p = _r.choice([10, 20, 25, 50])
        n = _r.randrange(40, 401, 20)
        m = _n(n * (100 + p) / 100)
        return _mk(f"A number increased by {p}% becomes {m}. What is the number?", n,
                   [f"Let the number be x. Then (100 + {p})% of x = {m}",
                    f"x = {m} x 100 / {100 + p}",
                    f"x = {n}"], level)
    while True:
        a = _r.choice([10, 20, 25, 30, 40, 50, 60])
        b = _r.choice([5, 10, 15, 20, 25])
        if a - b - a * b / 100 > 0:
            break
    mid = _n((100 + a) * (100 - b) / 100)
    net = _n(mid - 100)
    return _mk(f"The price of an item is increased by {a}% and then decreased by {b}%. "
               f"What is the net percentage increase?", net,
               ["Take the original price as 100",
                f"After {a}% increase: {100 + a}",
                f"After {b}% decrease: {100 + a} x {100 - b}/100 = {mid}",
                f"Net increase = {mid} - 100 = {net}%"], level, unit="%", spread=2)


def _profit(level):
    if level == "Easy":
        cp = _r.randrange(200, 2001, 100)
        p = _r.choice([10, 20, 25, 40])
        sp = _n(cp * (100 + p) / 100)
        return _mk(f"An article bought for Rs {cp} is sold for Rs {sp}. What is the profit %?", p,
                   [f"Profit = SP - CP = {sp} - {cp} = {_n(sp - cp)}",
                    f"Profit % = Profit / CP x 100 = {_n(sp - cp)}/{cp} x 100",
                    f"Profit % = {p}%"], level, unit="%", spread=5)
    if level == "Medium":
        cp = _r.randrange(200, 3001, 100)
        p = _r.choice([10, 15, 20, 25, 30])
        sp = _n(cp * (100 + p) / 100)
        return _mk(f"A shopkeeper buys an item for Rs {cp} and sells it at {p}% profit. "
                   f"What is the selling price?", sp,
                   [f"SP = CP x (100 + Profit%) / 100",
                    f"SP = {cp} x {100 + p} / 100",
                    f"SP = Rs {sp}"], level, prefix="Rs ", spread=max(10, int(cp / 10)))
    while True:
        d = _r.choice([20, 25, 30, 40, 50, 60, 80])
        e = _r.choice([5, 10, 15, 20, 25])
        if (100 + d) * (100 - e) > 10000:
            break
    mid = _n((100 + d) * (100 - e) / 100)
    net = _n(mid - 100)
    return _mk(f"A shopkeeper marks his goods {d}% above cost price and gives a discount of {e}%. "
               f"What is his profit %?", net,
               ["Take CP = 100",
                f"Marked price = 100 + {d} = {100 + d}",
                f"SP after {e}% discount = {100 + d} x {100 - e}/100 = {mid}",
                f"Profit % = {mid} - 100 = {net}%"], level, unit="%", spread=2)


def _interest(level):
    if level == "Easy":
        P = _r.randrange(1000, 10001, 500)
        R = _r.choice([4, 5, 6, 8, 10])
        T = _r.choice([2, 3, 4, 5])
        si = _n(P * R * T / 100)
        return _mk(f"Find the simple interest on Rs {P} at {R}% per year for {T} years.", si,
                   ["Formula: SI = P x R x T / 100",
                    f"SI = {P} x {R} x {T} / 100",
                    f"SI = Rs {si}"], level, prefix="Rs ", spread=max(10, int(si / 10)))
    if level == "Medium":
        P = _r.randrange(1000, 10001, 500)
        R = _r.choice([4, 5, 6, 8, 10, 12])
        T = _r.choice([2, 3, 4, 5])
        si = _n(P * R * T / 100)
        return _mk(f"A sum of Rs {P} earns a simple interest of Rs {si} in {T} years. "
                   f"What is the rate of interest per year?", R,
                   ["Formula: R = SI x 100 / (P x T)",
                    f"R = {si} x 100 / ({P} x {T})",
                    f"R = {R}%"], level, unit="%", spread=1)
    P = 400 * _r.randint(5, 40)
    R = _r.choice([5, 10, 20])
    A = _n(P * (100 + R) ** 2 / 10000)
    ci = _n(A - P)
    return _mk(f"Find the compound interest on Rs {P} at {R}% per year for 2 years.", ci,
               ["Amount A = P x (1 + R/100)^2",
                f"A = {P} x ({100 + R}/100)^2 = Rs {A}",
                f"CI = A - P = {A} - {P} = Rs {ci}"], level, prefix="Rs ",
               spread=max(10, int(ci / 10)))


def _speed(level):
    if level == "Easy":
        v = _r.randrange(30, 91, 5)
        t = _r.choice([2, 3, 4, 5, 6])
        d = v * t
        return _mk(f"A car covers {d} km in {t} hours. What is its average speed?", v,
                   ["Speed = Distance / Time", f"Speed = {d} / {t}", f"Speed = {v} km/h"],
                   level, unit=" km/h", spread=5)
    if level == "Medium":
        v = 18 * _r.randint(2, 8)
        t = _r.choice([4, 5, 6, 8, 10, 12, 15, 20])
        ms = v * 5 // 18
        L = ms * t
        return _mk(f"A train {L} m long crosses a pole in {t} seconds. "
                   f"What is its speed in km/h?", v,
                   [f"Speed in m/s = Length / Time = {L} / {t} = {ms} m/s",
                    "Convert m/s to km/h: multiply by 18/5",
                    f"{ms} x 18/5 = {v} km/h"], level, unit=" km/h", spread=9)
    v1 = 18 * _r.randint(2, 8)
    v2 = 18 * _r.randint(2, 8)
    t = _r.choice([4, 5, 6, 8, 10, 12, 15, 20])
    rel = (v1 + v2) * 5 // 18
    L = rel * t
    L1 = (L // 2 // 10) * 10
    L2 = L - L1
    return _mk(f"Two trains of length {L1} m and {L2} m run in opposite directions at "
               f"{v1} km/h and {v2} km/h. In how many seconds do they cross each other?", t,
               [f"Relative speed = {v1} + {v2} = {v1 + v2} km/h = {rel} m/s",
                f"Total distance = {L1} + {L2} = {L} m",
                f"Time = {L} / {rel} = {t} seconds"], level, unit=" sec", spread=2)


_TW = [(a, b) for a in range(4, 61) for b in range(4, 61)
       if a != b and (a * b) % (a + b) == 0]
_THREE = [(a, b, c) for a in range(4, 41) for b in range(a, 41) for c in range(b, 41)
          if (a * b * c) % (b * c + a * c + a * b) == 0]
_PIPE2 = [(a, c) for a in range(4, 41) for c in range(a + 1, 61)
          if (a * c) % (c - a) == 0 and a * c // (c - a) <= 100]
_PIPE3 = [(a, b, c) for a in range(4, 31) for b in range(a, 31) for c in range(4, 61)
          if c != a and c != b and b * c + a * c - a * b > 0
          and (a * b * c) % (b * c + a * c - a * b) == 0
          and a * b * c // (b * c + a * c - a * b) <= 100]


def _work(level):
    if level == "Easy":
        a, b = _r.choice(_TW)
        days = _n(a * b / (a + b))
        return _mk(f"A can finish a work in {a} days and B in {b} days. "
                   f"Working together, in how many days will they finish it?", days,
                   [f"A's 1 day work = 1/{a}, B's 1 day work = 1/{b}",
                    f"Together = 1/{a} + 1/{b} = {Fraction(1, a) + Fraction(1, b)}",
                    f"So the work takes {days} days"], level, unit=" days", spread=1)
    if level == "Medium":
        a, b = _r.choice(_TW)
        d = _n(a * b / (a + b))
        return _mk(f"A and B together finish a work in {d} days. A alone can finish it in {a} days. "
                   f"In how many days can B alone finish it?", b,
                   [f"Together 1 day work = 1/{d}, A's 1 day work = 1/{a}",
                    f"B's 1 day work = 1/{d} - 1/{a} = {Fraction(1, d) - Fraction(1, a)}",
                    f"So B alone takes {b} days"], level, unit=" days", spread=2)
    a, b, c = _r.choice(_THREE)
    total = Fraction(1, a) + Fraction(1, b) + Fraction(1, c)
    days = int(1 / total)
    return _mk(f"A, B and C can do a work alone in {a}, {b} and {c} days. "
               f"If all three work together, in how many days will they finish it?", days,
               [f"1 day work = 1/{a} + 1/{b} + 1/{c}",
                f"= {total}",
                f"So the work takes {days} days"], level, unit=" days", spread=1)


def _average(level):
    if level == "Easy":
        nums = [_r.randint(10, 50) for _ in range(4)]
        last = _r.randint(10, 50)
        last += (-(sum(nums) + last)) % 5
        nums.append(last)
        avg = sum(nums) // 5
        return _mk("Find the average of: " + ", ".join(map(str, nums)), avg,
                   [f"Sum = {' + '.join(map(str, nums))} = {sum(nums)}",
                    "Average = Sum / Count", f"= {sum(nums)} / 5 = {avg}"], level, spread=2)
    if level == "Medium":
        m = _r.randint(20, 60)
        x = ((-5 * m) % 6) + 6 * _r.randint(0, 5)
        if x == 0:
            x = 6
        a = (5 * m + x) // 6
        return _mk(f"The average of 6 numbers is {a}. If one number, {x}, is removed, "
                   f"what is the average of the remaining 5?", m,
                   [f"Sum of 6 numbers = 6 x {a} = {6 * a}",
                    f"Sum of remaining 5 = {6 * a} - {x} = {6 * a - x}",
                    f"Average = {6 * a - x} / 5 = {m}"], level, spread=2)
    n1, n2 = _r.choice([(20, 30), (10, 40), (30, 20), (40, 10), (25, 25), (15, 35)])
    a1 = _r.randint(40, 90)
    a2 = _r.randint(40, 90)
    ans = _n((n1 * a1 + n2 * a2) / (n1 + n2))
    return _mk(f"In a class of {n1 + n2} students, {n1} students have an average of {a1} marks and "
               f"the other {n2} have an average of {a2} marks. What is the class average?", ans,
               [f"Total of first group = {n1} x {a1} = {n1 * a1}",
                f"Total of second group = {n2} x {a2} = {n2 * a2}",
                f"Class average = ({n1 * a1} + {n2 * a2}) / {n1 + n2} = {ans}"], level, spread=2)


def _ratio(level):
    if level == "Easy":
        a, b = _r.choice([(2, 3), (3, 5), (1, 4), (2, 5), (3, 4), (4, 5)])
        k = _r.randrange(20, 101, 10)
        total = (a + b) * k
        return _mk(f"Rs {total} is divided between A and B in the ratio {a}:{b}. "
                   f"How much does A get?", a * k,
                   [f"Total parts = {a} + {b} = {a + b}",
                    f"Value of 1 part = {total} / {a + b} = {k}",
                    f"A's share = {a} x {k} = Rs {a * k}"], level, prefix="Rs ", spread=max(10, k))
    if level == "Medium":
        a, b = _r.choice([(2, 5), (3, 7), (4, 9), (3, 8), (5, 9)])
        k = _r.randrange(4, 21, 2)
        s = (a + b) * k
        diff = (b - a) * k
        return _mk(f"Two numbers are in the ratio {a}:{b} and their sum is {s}. "
                   f"What is the difference between them?", diff,
                   [f"Total parts = {a} + {b} = {a + b}, so 1 part = {s} / {a + b} = {k}",
                    f"Numbers are {a * k} and {b * k}",
                    f"Difference = {b * k} - {a * k} = {diff}"], level, spread=max(2, k))
    while True:
        c, d = _r.sample(range(2, 7), 2)
        m = _r.randrange(100, 501, 100)
        S = _r.randrange(500, 2001, 500)
        ia, ib = c * m + S, d * m + S
        g = gcd(ia, ib)
        if ia != ib and gcd(c, d) == 1:
            break
    a, b = ia // g, ib // g
    return _mk(f"The incomes of A and B are in the ratio {a}:{b} and their expenditures are in the "
               f"ratio {c}:{d}. If each saves Rs {S}, what is A's income?", ia,
               [f"Let incomes be {a}k and {b}k, expenses {c}m and {d}m",
                f"Savings equal: {a}k - {c}m = {b}k - {d}m = {S}",
                f"Solving gives k = {g} and m = {m}",
                f"A's income = {a} x {g} = Rs {ia}"], level, prefix="Rs ", spread=max(100, ia // 10))


def _series(level):
    if level == "Easy":
        s = _r.randint(2, 20)
        d = _r.randint(2, 9)
        t = [s + i * d for i in range(5)]
        return _mk("Find the next number: " + ", ".join(map(str, t)) + ", ?", s + 5 * d,
                   [f"Difference between numbers is always {d}", f"Next = {t[-1]} + {d} = {s + 5 * d}"],
                   level, spread=2)
    if level == "Medium":
        t0 = _r.randint(1, 10)
        d0 = _r.randint(1, 4)
        k = _r.randint(1, 3)
        t = [t0]
        for i in range(5):
            t.append(t[-1] + d0 + i * k)
        shown = t[:5]
        diffs = [shown[i + 1] - shown[i] for i in range(4)]
        nd = d0 + 4 * k
        return _mk("Find the next number: " + ", ".join(map(str, shown)) + ", ?", t[5],
                   [f"Differences: {', '.join(map(str, diffs))}",
                    f"The difference increases by {k} each time, so next difference = {nd}",
                    f"Next = {shown[-1]} + {nd} = {t[5]}"], level, spread=2)
    r = _r.choice([2, 3, 4])
    c = _r.choice([-2, -1, 1, 2, 3])
    s = _r.randint(1, 5)
    t = [s]
    for _ in range(5):
        t.append(t[-1] * r + c)
    shown = t[:5]
    sign = "+" if c > 0 else "-"
    return _mk("Find the next number: " + ", ".join(map(str, shown)) + ", ?", t[5],
               [f"Rule: each term = previous x {r} {sign} {abs(c)}",
                f"Check: {shown[0]} x {r} {sign} {abs(c)} = {shown[1]}",
                f"Next = {shown[-1]} x {r} {sign} {abs(c)} = {t[5]}"], level, spread=max(2, t[5] // 10))


def _mk_text(q, correct, wrongs, steps, level):
    opts = [correct]
    for w in wrongs:
        if w not in opts:
            opts.append(w)
    pad = 1
    while len(opts) < 4 and isinstance(correct, int):
        cand = correct + pad * _r.choice([-1, 1]) * max(1, correct // 10)
        pad += 1
        if cand > 0 and cand not in opts:
            opts.append(cand)
    opts = opts[:4]
    _r.shuffle(opts)
    return {"q": q, "options": [str(o) for o in opts], "ans": opts.index(correct),
            "steps": steps, "level": level}


def _frac_wrongs(correct):
    out = []
    tries = 0
    while len(out) < 3 and tries < 300:
        tries += 1
        n = correct.numerator + _r.randint(-2, 3)
        d = correct.denominator + _r.randint(0, 4)
        if d <= 0 or n <= 0:
            continue
        f = Fraction(n, d)
        if 0 < f < 1 and f != correct and f not in out:
            out.append(f)
    return out


def _lcmhcf(level):
    if level == "Easy":
        while True:
            g = _r.randint(2, 15)
            x, y = _r.sample(range(2, 12), 2)
            if gcd(x, y) == 1:
                break
        a, b = g * x, g * y
        return _mk(f"Find the HCF of {a} and {b}.", g,
                   [f"{a} = {g} x {x} and {b} = {g} x {y}",
                    f"{x} and {y} have no common factor", f"HCF = {g}"], level)
    if level == "Medium":
        a, b = _r.sample(range(12, 81), 2)
        h = gcd(a, b)
        l = a * b // h
        return _mk(f"Find the LCM of {a} and {b}.", l,
                   [f"HCF of {a} and {b} = {h}",
                    "LCM = (a x b) / HCF", f"LCM = {a} x {b} / {h} = {l}"], level)
    while True:
        h = _r.randint(2, 12)
        x, y = _r.sample(range(2, 12), 2)
        if gcd(x, y) == 1:
            break
    n1, n2, l = h * x, h * y, h * x * y
    return _mk(f"The HCF of two numbers is {h} and their LCM is {l}. "
               f"If one number is {n1}, what is the other number?", n2,
               ["Product of two numbers = HCF x LCM",
                f"{n1} x other = {h} x {l} = {h * l}",
                f"Other number = {h * l} / {n1} = {n2}"], level)


def _ages(level):
    if level == "Easy":
        k = _r.randint(2, 6)
        s = _r.randint(5, 20)
        total = (k + 1) * s
        return _mk(f"A father is {k} times as old as his son. The sum of their ages is "
                   f"{total} years. What is the son's age?", s,
                   [f"Let the son's age be x, then the father's age = {k}x",
                    f"{k}x + x = {total}, so {k + 1}x = {total}",
                    f"x = {s} years"], level, unit=" years", spread=2)
    if level == "Medium":
        b = _r.randint(5, 25)
        n = _r.randint(2, 10)
        m = _r.choice([2, 3, 4])
        d = (m - 1) * (b + n)
        return _mk(f"A is {d} years older than B. After {n} years, A's age will be {m} times "
                   f"B's age. What is B's present age?", b,
                   [f"Let B's present age be x, so A's age = x + {d}",
                    f"After {n} years: x + {d} + {n} = {m}(x + {n})",
                    f"{d + n} + x = {m}x + {m * n}, so {m - 1}x = {d + n - m * n}",
                    f"x = {b} years"], level, unit=" years", spread=2)
    while True:
        a, b = _r.choice([(3, 2), (4, 3), (5, 3), (5, 4), (7, 5), (5, 2), (3, 1), (7, 4)])
        k = _r.randint(2, 12)
        n = _r.choice([3, 4, 5, 6, 8, 10])
        p, q = a * k + n, b * k + n
        g = gcd(p, q)
        c, d = p // g, q // g
        if a * d - b * c > 0:
            break
    return _mk(f"The ages of A and B are in the ratio {a}:{b}. After {n} years the ratio will be "
               f"{c}:{d}. What is A's present age?", a * k,
               [f"Let the present ages be {a}k and {b}k",
                f"({a}k + {n}) / ({b}k + {n}) = {c}/{d}",
                f"{d}({a}k + {n}) = {c}({b}k + {n}), so {a * d - b * c}k = {n * (c - d)}",
                f"k = {k}, so A's age = {a} x {k} = {a * k} years"], level, unit=" years", spread=2)


def _boats(level):
    if level == "Easy":
        b = _r.randint(6, 20)
        s = _r.randint(1, 5)
        if _r.random() < 0.5:
            return _mk(f"The speed of a boat in still water is {b} km/h and the stream flows at "
                       f"{s} km/h. What is the downstream speed?", b + s,
                       ["Downstream speed = boat speed + stream speed",
                        f"= {b} + {s}", f"= {b + s} km/h"], level, unit=" km/h", spread=1)
        return _mk(f"The speed of a boat in still water is {b} km/h and the stream flows at "
                   f"{s} km/h. What is the upstream speed?", b - s,
                   ["Upstream speed = boat speed - stream speed",
                    f"= {b} - {s}", f"= {b - s} km/h"], level, unit=" km/h", spread=1)
    if level == "Medium":
        b = _r.randint(8, 24)
        s = _r.randint(1, 6)
        D, U = b + s, b - s
        if _r.random() < 0.5:
            return _mk(f"A boat goes downstream at {D} km/h and upstream at {U} km/h. "
                       f"What is the speed of the boat in still water?", b,
                       ["Still water speed = (downstream + upstream) / 2",
                        f"= ({D} + {U}) / 2", f"= {b} km/h"], level, unit=" km/h", spread=1)
        return _mk(f"A boat goes downstream at {D} km/h and upstream at {U} km/h. "
                   f"What is the speed of the stream?", s,
                   ["Stream speed = (downstream - upstream) / 2",
                    f"= ({D} - {U}) / 2", f"= {s} km/h"], level, unit=" km/h", spread=1)
    b = _r.randint(6, 16)
    s = _r.randint(1, b - 3)
    m = _r.randint(1, 3)
    dist = (b + s) * (b - s) * m
    td, tu = (b - s) * m, (b + s) * m
    return _mk(f"A boat takes {td} hours to go {dist} km downstream and {tu} hours to return the "
               f"same distance. What is the speed of the stream?", s,
               [f"Downstream speed = {dist} / {td} = {b + s} km/h",
                f"Upstream speed = {dist} / {tu} = {b - s} km/h",
                f"Stream speed = ({b + s} - {b - s}) / 2 = {s} km/h"], level, unit=" km/h", spread=1)


def _pipes(level):
    if level == "Easy":
        a, b = _r.choice(_TW)
        h = a * b // (a + b)
        return _mk(f"Pipe A can fill a tank in {a} hours and pipe B in {b} hours. If both are "
                   f"opened together, in how many hours will the tank be full?", h,
                   [f"A fills 1/{a} per hour, B fills 1/{b} per hour",
                    f"Together = 1/{a} + 1/{b} = {Fraction(1, a) + Fraction(1, b)} per hour",
                    f"Tank is full in {h} hours"], level, unit=" hours", spread=1)
    if level == "Medium":
        a, c = _r.choice(_PIPE2)
        h = a * c // (c - a)
        return _mk(f"A pipe can fill a tank in {a} hours. A leak at the bottom can empty the full "
                   f"tank in {c} hours. If both work together, in how many hours will the tank be full?", h,
                   [f"Filling = 1/{a} per hour, leak = 1/{c} per hour",
                    f"Net = 1/{a} - 1/{c} = {Fraction(1, a) - Fraction(1, c)} per hour",
                    f"Tank is full in {h} hours"], level, unit=" hours", spread=2)
    a, b, c = _r.choice(_PIPE3)
    net = Fraction(1, a) + Fraction(1, b) - Fraction(1, c)
    h = int(1 / net)
    return _mk(f"Pipes A and B can fill a tank in {a} and {b} hours. Pipe C can empty it in "
               f"{c} hours. If all three are opened together, in how many hours will the tank be full?", h,
               [f"Net per hour = 1/{a} + 1/{b} - 1/{c}",
                f"= {net}", f"Tank is full in {h} hours"], level, unit=" hours", spread=2)


def _probability(level):
    if level == "Easy":
        r, b = _r.randint(2, 9), _r.randint(2, 9)
        ans = Fraction(r, r + b)
        return _mk_text(f"A bag has {r} red and {b} blue balls. One ball is drawn at random. "
                        f"What is the probability that it is red?", ans, _frac_wrongs(ans),
                        ["Probability = favourable outcomes / total outcomes",
                         f"Favourable = {r} red balls, total = {r} + {b} = {r + b}",
                         f"Probability = {ans}"], level)
    if level == "Medium":
        if _r.random() < 0.5:
            s = _r.randint(2, 12)
            ways = 6 - abs(s - 7)
            ans = Fraction(ways, 36)
            wrongs = _frac_wrongs(ans)
            return _mk_text(f"Two fair dice are thrown together. What is the probability that the "
                            f"sum is {s}?", ans, wrongs,
                            ["Total outcomes = 6 x 6 = 36",
                             f"Ways to get sum {s} = {ways}",
                             f"Probability = {ways}/36 = {ans}"], level)
        k = _r.randint(1, 5)
        ans = Fraction(6 - k, 6)
        return _mk_text(f"A fair die is thrown once. What is the probability of getting a number "
                        f"greater than {k}?", ans, _frac_wrongs(ans),
                        ["Total outcomes = 6",
                         f"Numbers greater than {k}: {', '.join(str(i) for i in range(k + 1, 7))}, "
                         f"so {6 - k} outcomes",
                         f"Probability = {6 - k}/6 = {ans}"], level)
    r, b = _r.randint(2, 7), _r.randint(2, 7)
    n = r + b
    ans = Fraction(r * (r - 1), n * (n - 1))
    return _mk_text(f"A bag has {r} red and {b} blue balls. Two balls are drawn one after another "
                    f"without replacement. What is the probability that both are red?", ans,
                    _frac_wrongs(ans),
                    [f"P(first red) = {r}/{n}",
                     f"P(second red | first red) = {r - 1}/{n - 1}",
                     f"Both red = {r}/{n} x {r - 1}/{n - 1} = {ans}"], level)


def _pnc(level):
    if level == "Easy":
        v = _r.choice([0, 1, 2])
        if v == 0:
            n = _r.randint(4, 8)
            ans = factorial(n)
            return _mk_text(f"In how many ways can {n} different books be arranged in a row?", ans,
                            [factorial(n - 1), factorial(n + 1), n * n],
                            [f"{n} books can be arranged in {n}! ways",
                             f"{n}! = {' x '.join(map(str, range(n, 0, -1)))}", f"= {ans}"], level)
        if v == 1:
            n = _r.randint(5, 14)
            ans = perm(n, 3)
            return _mk_text(f"Three prizes (first, second, third) are given among {n} students. "
                            f"In how many ways can this be done?", ans,
                            [comb(n, 3), n * 3, perm(n, 2)],
                            [f"First prize: {n} choices, second: {n - 1}, third: {n - 2}",
                             f"Ways = {n} x {n - 1} x {n - 2}", f"= {ans}"], level)
        d = _r.randint(4, 9)
        ans = perm(d, 3)
        return _mk_text(f"How many 3-digit numbers can be formed from the digits 1 to {d} "
                        f"without repeating any digit?", ans,
                        [d ** 3, comb(d, 3), perm(d, 2)],
                        [f"Hundreds place: {d} choices, tens: {d - 1}, units: {d - 2}",
                         f"Numbers = {d} x {d - 1} x {d - 2}", f"= {ans}"], level)
    if level == "Medium":
        n = _r.randint(6, 14)
        r = _r.randint(2, 4)
        ans = comb(n, r)
        return _mk_text(f"In how many ways can a committee of {r} people be chosen from {n} people?",
                        ans, [perm(n, r), comb(n, r - 1), comb(n + 1, r)],
                        [f"Order does not matter, so use nCr = {n}C{r}",
                         f"{n}C{r} = {n}! / ({r}! x {n - r}!)", f"= {ans}"], level)
    if _r.random() < 0.5:
        word = _r.choice(["LEVEL", "BANANA", "APPLE", "SUCCESS", "LETTER", "BALLOON", "PEPPER",
                          "COMMITTEE", "MISSISSIPPI", "TOMORROW", "STATISTICS", "ENGINEERING"])
        n = len(word)
        ans = factorial(n)
        reps = [k for k in Counter(word).values() if k > 1]
        for k in reps:
            ans //= factorial(k)
        rep_text = ", ".join(f"{ch} appears {k} times" for ch, k in Counter(word).items() if k > 1)
        den = " x ".join(f"{k}!" for k in reps)
        return _mk_text(f"In how many ways can the letters of the word {word} be arranged?", ans,
                        [factorial(n), factorial(n) // 2, ans * 2],
                        [f"{word} has {n} letters, where {rep_text}",
                         f"Ways = {n}! / ({den})", f"= {ans}"], level)
    m, w = _r.randint(4, 8), _r.randint(3, 6)
    r = _r.randint(3, 4)
    k = _r.randint(1, 2)
    ans = comb(w, k) * comb(m, r - k)
    return _mk_text(f"A committee of {r} is to be formed from {m} men and {w} women, with exactly "
                    f"{k} woman. In how many ways can this be done?", ans,
                    [comb(m + w, r), comb(w, k) + comb(m, r - k), comb(m, r - k)],
                    [f"Choose {k} woman from {w}: {w}C{k} = {comb(w, k)}",
                     f"Choose {r - k} men from {m}: {m}C{r - k} = {comb(m, r - k)}",
                     f"Total = {comb(w, k)} x {comb(m, r - k)} = {ans}"], level)


_TOPICS = {
    "Percentages": _percent,
    "Profit and Loss": _profit,
    "Interest": _interest,
    "Speed and Distance": _speed,
    "Time and Work": _work,
    "Averages": _average,
    "Ratio": _ratio,
    "Number Series": _series,
    "LCM and HCF": _lcmhcf,
    "Ages": _ages,
    "Boats and Streams": _boats,
    "Pipes and Cisterns": _pipes,
    "Probability": _probability,
    "Permutation and Combination": _pnc,
}


def generate(per_level=30):
    out = {}
    for topic, fn in _TOPICS.items():
        items = []
        for level in LEVELS:
            seen, count, tries = set(), 0, 0
            while count < per_level and tries < 400:
                tries += 1
                item = fn(level)
                if item["q"] in seen:
                    continue
                seen.add(item["q"])
                items.append(item)
                count += 1
        out[topic] = items
    return out