"""tools/day_checks.py on made-up layers whose answer is known."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import cygnss_rfi as C  # noqa: E402
import day_checks as D  # noqa: E402

DAYS = [f"d{i:02d}" for i in range(24)]


def world(kind, seed=3):
    """40 main cells usually jammed, 10 Gulf cells jammed on a third of days, 300 clean cells."""
    r = np.random.default_rng(seed)
    cells = [(f"m{i}", 45 + i * .3, 30 + i * .4) for i in range(40)] + [(f"g{i}", 25.0, 50 + i) for i in range(10)] + \
            [(f"c{i}", -20.0, float(i - 150)) for i in range(300)]
    G, A = {}, {}
    for k, d in enumerate(DAYS):
        G[d], A[d] = {}, {}
        for c, la, lo in cells:
            jam = r.random() < .8 if c[0] == "m" else k % 3 == 0 if c[0] == "g" else False
            usual = .5 if c[0] == "m" else 0.0
            s = usual if kind == "average" else (.5 if jam else 0.0)
            G[d][c] = (s + r.normal(0, .1), la, lo)
            A[d][c] = (100, 30 if jam else 0)
    return G, A


def test_layer_that_only_repeats_the_average():
    o = D.check(*world("average"), DAYS, .25, 3000.)
    assert o["d1"]["cell_days"] == 80 and o["d1"]["days"] == 8
    assert o["d1"]["verdict"] == "fails" and o["d1_main"]["flagged"] > .95
    assert o["d2"]["gain"] < 0 and o["d2"]["verdict"] == "fails"
    assert abs(o["d3"]["auc"] - .5) < .05 and o["d3"]["ci"][0] < .5 < o["d3"]["ci"][1]


def test_layer_that_follows_the_day():
    o = D.check(*world("day"), DAYS, .25, 3000.)
    assert o["d1"]["verdict"] == "holds" and o["d1_same_cells_clean_days"]["flagged"] < .05
    assert o["d2"]["gain"] > .01 and o["d2"]["verdict"] == "holds"
    assert o["d3"]["auc"] > .99


def test_too_few_jammed_cell_days_is_undecided():
    G, A = world("day")
    for d in DAYS[1:]:
        for c in A[d]:
            if c[0] == "g":
                A[d][c] = (100, 0)
    o = D.check(G, A, DAYS, .25, 3000.)
    assert o["d1"]["cell_days"] == 10 and o["d1"]["verdict"] == "undecided"


def test_verdict_rules():
    s = lambda f, lo, hi: {"cell_days": 60, "days": 9, "flagged": f, "ci": [lo, hi]}
    assert [D.verdict_d1(s(*x)) for x in ((.7, .4, .9), (.7, .2, .9), (.1, .0, .3), (.1, .0, .6), (.4, .3, .6))] == \
        ["holds", "undecided", "fails", "undecided", "weakened"]
    assert [D.verdict_d2(x) for x in ([.001, .03], [-.02, .004], [-.02, .03])] == ["holds", "fails", "undecided"]


def test_day_pair_auc_matches_the_plain_auc():
    r = np.random.default_rng(1)
    a, b = np.round(r.normal(.3, 1, 90), 1), np.round(r.normal(0, 1, 400), 1)
    W, N = D.wins(a, r.integers(0, 7, 90), b, r.integers(0, 7, 400), 7)
    assert abs(D.ratio(W, N) - C.auc(a, b)) < 1e-12
    w = D.day_weights(7, 50, 3, r)
    assert w.shape == (50, 7) and (w.sum(1) == 7).all()
    assert abs(D.ratio(W, N, np.ones((1, 7)))[0] - D.ratio(W, N)) < 1e-12


def test_days_were_not_used_before():
    import swarm_checks as W
    tuned = {"2026-01-02", "2026-02-24", "2026-05-09", "2026-05-10", "2026-05-16", "2026-10-19"}
    assert not (set(D.YEAR) | set(D.DAILY)) & (tuned | set(W.HELDOUT)) and not set(D.YEAR) & set(D.DAILY)
    assert len(D.YEAR) == 23 and len(D.DAILY) == 28


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
