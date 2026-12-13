"""Core melt-charge calculation for alloy casting (no user interface here).

Method (all weights are weights of the melt, wt % means weight percent):
  * The base metal is the balance of the melt.
  * Each selected master alloy / pure addition i has weight m_i (unknown).
  * For every required alloying element e the final amount must equal T_e * M,
    where M is the weight of the melt and T_e the required fraction:
        sum_i m_i * c_ie * r_e  +  m_base * b_e  =  T_e * M
    c_ie = fraction of e in addition i, r_e = recovery of e (share that stays in the melt),
    b_e = fraction of e already present as impurity in the base metal.
  * m_base = M - sum_i m_i * k_i, where k_i = 1 - (mass fraction of addition i lost in melting).
The equations are linear, so they are solved with linear programming (exact solution),
or non-negative least squares if no exact solution exists.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
from scipy.optimize import linprog, nnls

BASE_METALS = {"Al": "Aluminium", "Cu": "Copper", "Mg": "Magnesium", "Zn": "Zinc", "Ni": "Nickel"}
DEFAULT_PURITY = {"Al": 99.99, "Cu": 99.95, "Mg": 99.90, "Zn": 99.90, "Ni": 99.50}
ELEMENTS = ["Al", "B", "Be", "Bi", "Ca", "Co", "Cr", "Cu", "Fe", "Li", "Mg", "Mn", "Ni", "P", "Pb",
            "Sb", "Sc", "Si", "Sn", "Sr", "Ti", "V", "Zn", "Zr", "Ag"]
# Elements that dissolve slowly, so a master alloy is normally preferred to the pure metal.
HIGH_MELTING = {"Cu", "Si", "Mn", "Fe", "Ni", "Ti", "Cr", "Zr", "V", "B", "Sc", "Co"}


@dataclass
class Addition:
    """A master alloy or a pure-metal addition. comp = alloying elements (wt %)."""
    name: str
    comp: dict
    balance: str | None = None   # element that makes up the rest (None for pure additions)
    kind: str = "master"         # "master" or "pure"

    def full_comp(self) -> dict:
        d = dict(self.comp)
        if self.balance:
            d[self.balance] = d.get(self.balance, 0.0) + max(0.0, 100.0 - sum(self.comp.values()))
        return d

    def label(self) -> str:
        parts = ", ".join(f"{e} {v:g}%" for e, v in self.comp.items())
        return f"{self.name}  ({parts}{', bal. ' + self.balance if self.balance else ''})"


def _m(name, comp, balance="Al"):
    return Addition(name, comp, balance, "master")


def _p(el, purity):
    return Addition(f"{el} metal ({purity:g}% pure)", {el: purity}, None, "pure")


# Nominal compositions. Real grades differ between suppliers: use your certificate values
# (add them as a custom master alloy in the app) when accuracy matters.
MASTER_ALLOYS = [
    _m("Al-50Cu", {"Cu": 50}), _m("Al-33Cu", {"Cu": 33}), _m("Al-20Si", {"Si": 20}),
    _m("Al-10Mn", {"Mn": 10}), _m("Al-20Mn", {"Mn": 20}), _m("Al-10Fe", {"Fe": 10}), _m("Al-20Fe", {"Fe": 20}),
    _m("Al-5Ti-1B", {"Ti": 5, "B": 1}), _m("Al-10Ti", {"Ti": 10}), _m("Al-10Sr", {"Sr": 10}),
    _m("Al-20Ni", {"Ni": 20}), _m("Al-5Zr", {"Zr": 5}), _m("Al-5Cr", {"Cr": 5}), _m("Al-10Cr", {"Cr": 10}),
    _m("Al-2Sc", {"Sc": 2}), _m("Cu-15P", {"P": 15}, "Cu"),
]
PURE_METALS = [_p("Mg", 99.9), _p("Zn", 99.9), _p("Cu", 99.9), _p("Si", 99.0), _p("Sn", 99.9), _p("Ni", 99.9),
               _p("Mn", 99.7), _p("Fe", 99.5), _p("Pb", 99.9), _p("Al", 99.7)]


def default_pool() -> list[Addition]:
    return list(MASTER_ALLOYS) + list(PURE_METALS)


# Typical nominal compositions, for quick start only (check the standard you work to).
PRESETS = {
    "Al": {"A356 (Al-7Si-0.35Mg)": {"Si": 7.0, "Mg": 0.35},
           "6061": {"Mg": 1.0, "Si": 0.6, "Cu": 0.28, "Cr": 0.2},
           "7075": {"Zn": 5.6, "Mg": 2.5, "Cu": 1.6, "Cr": 0.23},
           "2024": {"Cu": 4.4, "Mg": 1.5, "Mn": 0.6}},
    "Mg": {"AZ91 (Mg-9Al-0.7Zn-0.2Mn)": {"Al": 9.0, "Zn": 0.7, "Mn": 0.2}},
    "Zn": {"Zamak 3 (Zn-4Al-0.04Mg)": {"Al": 4.0, "Mg": 0.04}},
    "Cu": {"Brass 70/30 (Cu-30Zn)": {"Zn": 30.0}, "Tin bronze (Cu-10Sn)": {"Sn": 10.0}},
    "Ni": {},
}


# ----------------------------------------------------------------------------- suggestions
def suggest(base: str, targets: dict, pool: list[Addition]):
    """Pick additions covering every target element. Returns (chosen, notes, missing)."""
    tset = set(targets)
    remaining = set(tset)
    chosen: list[Addition] = []
    notes, missing = [], []

    def unwanted(a: Addition):
        u = [e for e in a.comp if e not in tset and e != base]
        if a.balance and a.balance != base:
            u.append(a.balance)
        return u

    def key(a: Addition, rem):
        cover = [e for e in a.comp if e in rem]
        first = cover[0] if cover else None
        prefer_master = first in HIGH_MELTING
        rank = 0 if ((a.kind == "master") == prefer_master) else 1
        return (-len(cover), len(unwanted(a)), rank, -(a.comp.get(first, 0) if first else 0))

    cands = [a for a in pool if not (a.kind == "pure" and list(a.comp)[0] == base)]
    while remaining:
        usable = [a for a in cands if a not in chosen and any(e in remaining for e in a.comp)]
        if not usable:
            break
        usable.sort(key=lambda a: key(a, remaining))
        best = usable[0]
        cover = [e for e in best.comp if e in remaining]
        alt = [a.name for a in usable[1:] if any(e in cover for e in a.comp)][:3]
        u = unwanted(best)
        why = f"supplies {', '.join(cover)}"
        why += (f"; also adds {', '.join(u)} (will show in the final analysis)" if u else "; adds nothing unwanted")
        notes.append({"For element": ", ".join(cover), "Suggested": best.name, "Why": why,
                      "Other options": ", ".join(alt) if alt else "-"})
        chosen.append(best)
        remaining -= set(cover)
    missing = sorted(remaining)
    return chosen, notes, missing


# ----------------------------------------------------------------------------- calculation
@dataclass
class Result:
    ok: bool = False
    exact: bool = False
    melt_g: float = 0.0
    base_g: float = 0.0
    total_charge_g: float = 0.0
    charge: list = field(default_factory=list)       # [{"Material":..., "Weight (g)":...}]
    composition: list = field(default_factory=list)  # [{"Element", "Required %", "Achieved %", ...}]
    messages: list = field(default_factory=list)     # warnings / errors (plain text)
    unspecified_pct: float = 0.0


def calculate(base: str, purity: float, targets: dict, additions: list[Addition], melt_g: float = 1000.0,
              base_impurities: dict | None = None, recovery: dict | None = None) -> Result:
    res = Result(melt_g=float(melt_g))
    targets = {e: float(v) for e, v in targets.items() if e != base and v and v > 0}
    if melt_g <= 0:
        res.messages.append("The melt weight must be greater than zero."); return res
    if not targets:
        res.messages.append("Enter at least one alloying element with a weight % above zero."); return res
    if sum(targets.values()) >= 100:
        res.messages.append("The required alloying elements add up to 100 % or more."); return res
    if not additions:
        res.messages.append("Select at least one master alloy or addition."); return res
    if not (50 <= purity <= 100):
        res.messages.append("Base metal purity must be between 50 and 100 %."); return res

    imp = {e: v / 100 for e, v in (base_impurities or {}).items() if v and v > 0 and e != base}
    if sum(imp.values()) * 100 > 100 - purity + 1e-9:
        res.messages.append("The impurity analysis adds up to more than (100 - purity). Check the purity value.")
        return res
    rec = {e: min(max(float(v), 1.0), 100.0) / 100 for e, v in (recovery or {}).items()}
    rec[base] = 1.0
    r = lambda e: rec.get(e, 1.0)

    comps = [a.full_comp() for a in additions]
    n = len(additions)
    els = list(targets)
    k = np.array([1 - sum((1 - r(e)) * c / 100 for e, c in comp.items()) for comp in comps])
    A = np.zeros((len(els), n)); y = np.zeros(len(els))
    for j, e in enumerate(els):
        b = imp.get(e, 0.0); T = targets[e] / 100
        for i, comp in enumerate(comps):
            A[j, i] = r(e) * comp.get(e, 0.0) / 100 - b * k[i]
        y[j] = T - b
    scale = np.array([targets[e] / 100 for e in els])      # relative (percentage) error scaling
    As, ys = A / scale[:, None], y / scale

    x = None
    lp = linprog(np.ones(n), A_ub=k[None, :], b_ub=[1.0], A_eq=As, b_eq=ys, bounds=(0, None), method="highs")
    if lp.status == 0:
        x, res.exact = lp.x, True
        if n > len(els):
            res.messages.append("You selected more additions than required elements, so several answers are possible. "
                                "The result uses the smallest total weight of additions.")
    else:
        x, _ = nnls(As, ys)
        res.messages.append("The chosen additions cannot give the required composition exactly. Showing the closest "
                            "possible result. Check the 'Required vs achieved' table and add a master alloy for the "
                            "elements that are off.")
    m = x * melt_g
    base_g = melt_g - float(np.dot(k, m))
    if base_g < 0:
        res.messages.append("The additions are heavier than the melt itself. Use more concentrated master alloys.")
        return res

    # Final analysis
    tot: dict[str, float] = {}
    for mi, comp in zip(m, comps):
        for e, c in comp.items():
            tot[e] = tot.get(e, 0.0) + mi * c / 100 * r(e)
    tot[base] = tot.get(base, 0.0) + base_g * purity / 100
    for e, v in imp.items():
        tot[e] = tot.get(e, 0.0) + base_g * v
    listed = sum(tot.values())
    res.unspecified_pct = max(0.0, (melt_g - listed) / melt_g * 100)

    for e in els:
        ach = tot.get(e, 0.0) / melt_g * 100
        dev = ach - targets[e]
        res.composition.append({"Element": e, "Required (wt %)": targets[e], "Achieved (wt %)": ach,
                                "Difference": dev, "Status": "OK" if abs(dev) <= max(0.0005, 0.005 * targets[e]) else "OFF"})
    for e, v in sorted(tot.items()):
        if e in targets or e == base or v <= 1e-9:
            continue
        res.composition.append({"Element": e, "Required (wt %)": None, "Achieved (wt %)": v / melt_g * 100,
                                "Difference": None, "Status": "Not required (comes with a master alloy or the base metal)"})
    res.composition.append({"Element": f"{base} (balance)", "Required (wt %)": None,
                            "Achieved (wt %)": tot.get(base, 0.0) / melt_g * 100, "Difference": None, "Status": "Balance"})

    res.charge.append({"Material": f"{BASE_METALS.get(base, base)} base metal ({purity:g}% pure)", "Weight (g)": base_g})
    for a, mi in zip(additions, m):
        if mi > 1e-9:
            res.charge.append({"Material": a.name, "Weight (g)": float(mi)})
        else:
            res.messages.append(f"{a.name} is not needed for this composition (0 g).")
    res.base_g = base_g
    res.total_charge_g = base_g + float(m.sum())
    res.ok = True
    if any(row["Status"] == "OFF" for row in res.composition):
        res.exact = False
    return res
