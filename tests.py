import math, alloycalc as ac
P = {a.name: a for a in ac.default_pool()}
def near(a, b, tol=1e-6): return abs(a - b) < tol

# 1) A356: Al-20Si + Mg metal, 1 kg, 99.99 % Al
r = ac.calculate("Al", 99.99, {"Si": 7.0, "Mg": 0.35}, [P["Al-20Si"], P["Mg metal (99.9% pure)"]], 1000)
w = {c["Material"]: c["Weight (g)"] for c in r.charge}
assert r.ok and r.exact
assert near(w["Al-20Si"], 350.0, 1e-4), w
assert near(w["Mg metal (99.9% pure)"], 3.5 / 0.999, 1e-4), w
assert near(r.total_charge_g, 1000, 1e-6)
comp = {c["Element"]: c["Achieved (wt %)"] for c in r.composition}
assert near(comp["Si"], 7.0, 1e-6) and near(comp["Mg"], 0.35, 1e-6)
print("test1 ok", w)

# 2) scaling: 2.5 kg melt gives 2.5 x the weights
r2 = ac.calculate("Al", 99.99, {"Si": 7.0, "Mg": 0.35}, [P["Al-20Si"], P["Mg metal (99.9% pure)"]], 2500)
w2 = {c["Material"]: c["Weight (g)"] for c in r2.charge}
assert all(near(w2[k], 2.5 * w[k], 1e-6) for k in w)

# 3) 7075 with suggestions
t = {"Zn": 5.6, "Mg": 2.5, "Cu": 1.6, "Cr": 0.23}
chosen, notes, missing = ac.suggest("Al", t, ac.default_pool())
print("suggest 7075:", [a.name for a in chosen], missing)
r3 = ac.calculate("Al", 99.99, t, chosen, 1000)
assert r3.ok and r3.exact and not missing
assert all(c["Status"] == "OK" for c in r3.composition if c["Required (wt %)"] is not None)
assert near(sum(c["Weight (g)"] for c in r3.charge), 1000, 1e-6)

# 4) Al-5Ti-1B with Ti and B both required (ratio 5:1)
chosen, notes, missing = ac.suggest("Al", {"Ti": 0.15, "B": 0.03}, ac.default_pool())
r4 = ac.calculate("Al", 99.99, {"Ti": 0.15, "B": 0.03}, chosen, 1000)
print("suggest Ti,B:", [a.name for a in chosen], r4.exact, [c["Weight (g)"] for c in r4.charge])
assert [a.name for a in chosen] == ["Al-5Ti-1B"] and r4.exact

# 5) unwanted element is reported: Al-5Ti-1B for Ti only
r5 = ac.calculate("Al", 99.99, {"Ti": 0.15}, [P["Al-5Ti-1B"]], 1000)
assert any(c["Element"] == "B" for c in r5.composition)

# 6) base metal impurities count towards the target
r6 = ac.calculate("Al", 99.7, {"Si": 7.0}, [P["Al-20Si"]], 1000, base_impurities={"Si": 0.1})
si = [c for c in r6.composition if c["Element"] == "Si"][0]["Achieved (wt %)"]
assert near(si, 7.0, 1e-6) and r6.ok
w6 = r6.charge[1]["Weight (g)"]; assert w6 < 350

# 7) recovery: 90 % Mg recovery needs more Mg, total charge > melt weight
r7 = ac.calculate("Al", 99.99, {"Mg": 2.5}, [P["Mg metal (99.9% pure)"]], 1000, recovery={"Mg": 90})
mg = [c for c in r7.charge if "Mg" in c["Material"]][0]["Weight (g)"]
assert near(mg, 25 / 0.999 / 0.9, 1e-3), mg
assert r7.total_charge_g > 1000

# 8) impossible (target element not in any selected addition) -> not exact, reported
r8 = ac.calculate("Al", 99.99, {"Si": 7.0, "Zn": 5.0}, [P["Al-20Si"]], 1000)
assert r8.ok and not r8.exact and any(c["Status"] == "OFF" for c in r8.composition)

# 9) too many additions for target: LP finds an answer
r9 = ac.calculate("Al", 99.99, {"Cu": 4.0}, [P["Al-50Cu"], P["Al-33Cu"]], 1000)
assert r9.ok and r9.exact

# 10) non-Al base: brass
chosen, notes, missing = ac.suggest("Cu", {"Zn": 30.0}, ac.default_pool())
r10 = ac.calculate("Cu", 99.95, {"Zn": 30.0}, chosen, 1000)
print("brass:", [a.name for a in chosen], [(c['Material'], round(c['Weight (g)'], 2)) for c in r10.charge])
assert [a.name for a in chosen] == ["Zn metal (99.9% pure)"] and r10.exact

# 11) validation
assert not ac.calculate("Al", 99.99, {}, [P["Al-20Si"]], 1000).ok
assert not ac.calculate("Al", 99.99, {"Si": 7}, [], 1000).ok
assert not ac.calculate("Al", 99.99, {"Si": 7}, [P["Al-20Si"]], 0).ok
print("ALL TESTS PASSED")
