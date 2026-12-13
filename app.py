"""Master-alloy charge calculator (Streamlit app).  Run with:  streamlit run app.py"""
import pandas as pd
import streamlit as st
import alloycalc as ac

st.set_page_config(page_title="Master Alloy Calculator", page_icon="🧪", layout="wide")
st.title("🧪 Master Alloy Charge Calculator")
st.caption("Tells you how many grams of base metal and master alloys to melt to get the alloy composition you need.")

if "custom_alloys" not in st.session_state:
    st.session_state.custom_alloys = []

# ------------------------------------------------------------------ 1. base metal
st.subheader("1. Base metal")
c1, c2 = st.columns(2)
base = c1.selectbox("Base metal", list(ac.BASE_METALS), format_func=lambda s: f"{ac.BASE_METALS[s]} ({s})")
purity = c2.number_input("Purity of the base metal (wt %)", min_value=50.0, max_value=100.0,
                         value=ac.DEFAULT_PURITY[base], step=0.01, format="%.3f", key=f"purity_{base}",
                         help="For example 99.99 for 99.99 % pure aluminium.")
with st.expander("Optional: impurities already in the base metal (they count towards the final composition)"):
    imp_df = st.data_editor(
        pd.DataFrame({"Element": pd.Series(dtype=str), "wt %": pd.Series(dtype=float)}),
        num_rows="dynamic", key=f"imp_{base}", width="stretch",
        column_config={"Element": st.column_config.SelectboxColumn(options=ac.ELEMENTS, required=True),
                       "wt %": st.column_config.NumberColumn(min_value=0.0, max_value=10.0, format="%.4f")})

# ------------------------------------------------------------------ 2. required composition
st.subheader("2. Final composition required")
presets = ac.PRESETS.get(base, {})
choice = st.selectbox("Start from a typical alloy (optional)", ["Custom"] + list(presets),
                      help="Typical nominal values for a quick start. Check the standard you work to.")
start = presets.get(choice, {})
tdf = pd.DataFrame({"Element": list(start) or [None], "wt %": list(start.values()) or [None]})
st.caption(f"Enter only the alloying elements. {ac.BASE_METALS[base]} is the balance.")
tdf = st.data_editor(tdf, num_rows="dynamic", key=f"targets_{base}_{choice}", width="stretch",
                     column_config={"Element": st.column_config.SelectboxColumn(options=ac.ELEMENTS, required=True),
                                    "wt %": st.column_config.NumberColumn(min_value=0.0, max_value=60.0, format="%.4f")})
targets, warn = {}, []
for _, row in tdf.iterrows():
    e, v = row.get("Element"), row.get("wt %")
    if e and v and v > 0:
        if e == base:
            warn.append(f"{e} is the base metal, so it is ignored in the table (it is the balance).")
        else:
            targets[e] = targets.get(e, 0.0) + float(v)
for w in warn:
    st.warning(w)

# ------------------------------------------------------------------ 3. master alloys
st.subheader("3. Master alloys to add before casting")
with st.expander("Add your own master alloy (use your supplier's certificate values)"):
    with st.form("custom", clear_on_submit=True):
        f1, f2, f3 = st.columns([1.2, 2, 1])
        cname = f1.text_input("Name", placeholder="e.g. Al-30Mn")
        ccomp = f2.text_input("Alloying elements (wt %)", placeholder="Mn:30   or   Ti:5, B:1")
        cbal = f3.selectbox("Balance", ["(none / pure)"] + ac.ELEMENTS, index=1 + ac.ELEMENTS.index(base))
        if st.form_submit_button("Add to list"):
            try:
                comp = {}
                for part in ccomp.replace(";", ",").split(","):
                    if part.strip():
                        el, val = part.split(":")
                        el = el.strip().capitalize()
                        if el not in ac.ELEMENTS:
                            raise ValueError(f"Unknown element '{el}'.")
                        comp[el] = float(val)
                if not cname.strip() or not comp or sum(comp.values()) > 100 or min(comp.values()) <= 0:
                    raise ValueError("Give a name and element values that are above 0 and add up to 100 or less.")
                bal = None if cbal.startswith("(") else cbal
                st.session_state.custom_alloys.append(
                    ac.Addition(cname.strip(), comp, bal, "master" if bal else "pure"))
                st.success(f"Added {cname.strip()}.")
            except Exception as ex:
                st.error(f"Could not add it: {ex}")

pool = ac.default_pool() + st.session_state.custom_alloys
by_name = {a.name: a for a in pool}
mode = st.radio("How do you want to pick them?", ["I will choose the master alloys", "Suggest master alloys for my composition"],
                horizontal=True)
sig = f"{base}|{sorted(targets.items())}|{len(st.session_state.custom_alloys)}"
suggested = []
if mode.startswith("Suggest"):
    if targets:
        suggested, notes, missing = ac.suggest(base, targets, pool)
        if notes:
            st.dataframe(pd.DataFrame(notes), hide_index=True, width="stretch")
        if missing:
            st.warning(f"No addition in the list supplies {', '.join(missing)}. Add one under 'Add your own master alloy'.")
    else:
        st.info("Enter the required composition first.")
sel_key = f"sel_{'s' if suggested or mode.startswith('Suggest') else 'c'}_{sig}"
chosen_names = st.multiselect("Master alloys / additions used", [a.name for a in pool],
                              default=[a.name for a in suggested], key=sel_key,
                              format_func=lambda n: by_name[n].label())

# ------------------------------------------------------------------ 4. weight
st.subheader("4. Weight of the melt")
w1, w2 = st.columns([2, 1])
unit = w2.selectbox("Unit", ["g", "kg"])
default_w = 1000.0 if unit == "g" else 1.0
melt_in = w1.number_input("Weight of the casting / melt", min_value=0.001, value=default_w, step=default_w / 10,
                          key=f"melt_{unit}", help="1000 g (1 kg) is the default.")
melt_g = melt_in * (1000.0 if unit == "kg" else 1.0)
rec = {}
with st.expander("Optional: melting recovery of each element (for elements that burn off, e.g. Mg, Zn, Sr)"):
    st.caption("100 % means nothing is lost. If you lose 10 % of the Mg in your furnace, enter 90. "
               "Use values measured in your own furnace.")
    for e in targets:
        rec[e] = st.number_input(f"{e} recovery (%)", min_value=1.0, max_value=100.0, value=100.0, step=1.0, key=f"rec_{e}")

# ------------------------------------------------------------------ results
st.divider()
if not targets:
    st.info("Enter the required composition to see the result.")
elif not chosen_names:
    st.info("Select at least one master alloy (or choose the 'Suggest' option).")
else:
    impurities = {}
    for _, row in imp_df.iterrows():
        if row.get("Element") and row.get("wt %"):
            impurities[row["Element"]] = impurities.get(row["Element"], 0.0) + float(row["wt %"])
    res = ac.calculate(base, purity, targets, [by_name[n] for n in chosen_names], melt_g, impurities, rec)
    for msg in res.messages:
        (st.error if not res.ok else st.warning)(msg)
    if res.ok:
        st.subheader(f"Charge for a {melt_g:g} g melt")
        k1, k2, k3 = st.columns(3)
        k1.metric("Base metal", f"{res.base_g:,.2f} g")
        k2.metric("Master alloys / additions", f"{res.total_charge_g - res.base_g:,.2f} g")
        k3.metric("Total to charge", f"{res.total_charge_g:,.2f} g")
        df = pd.DataFrame(res.charge)
        df["% of charge"] = df["Weight (g)"] / res.total_charge_g * 100
        if abs(melt_g - 1000) > 1e-9:
            df["Per 1000 g melt (g)"] = df["Weight (g)"] * 1000 / melt_g
        total = {"Material": "TOTAL", "Weight (g)": df["Weight (g)"].sum(), "% of charge": df["% of charge"].sum()}
        if "Per 1000 g melt (g)" in df:
            total["Per 1000 g melt (g)"] = df["Per 1000 g melt (g)"].sum()
        df = pd.concat([df, pd.DataFrame([total])], ignore_index=True)
        fmt = {c: "{:,.2f}" for c in df.columns if c != "Material"}
        st.dataframe(df.style.format(fmt), hide_index=True, width="stretch")
        st.download_button("Download charge sheet (CSV)", df.to_csv(index=False).encode(), "charge_sheet.csv", "text/csv")

        st.subheader("Required vs achieved composition")
        cdf = pd.DataFrame(res.composition)
        st.dataframe(cdf.style.format({"Required (wt %)": "{:.4f}", "Achieved (wt %)": "{:.4f}", "Difference": "{:+.4f}"},
                                      na_rep="-"), hide_index=True, width="stretch")
        if res.exact:
            st.success("All required elements are met.")
        if res.unspecified_pct > 0.0005:
            st.caption(f"{res.unspecified_pct:.3f} wt % of the melt is unlisted impurity (from the purity of the metals used).")

with st.expander("How the calculation works and its limits"):
    st.markdown("""
**Method.** The final amount of each required element is the sum of what every master alloy brings in
(weight x its element fraction x recovery) plus what is already in the base metal. These equations are solved for the
weight of each master alloy. The base metal is the balance: melt weight minus the additions.

**Check before you pour.** Master alloy compositions in the list are nominal. Use the values on your supplier's
certificate (add them as your own master alloy). Real melts lose some metal as dross, and burn-off depends on your
furnace, temperature and holding time. Confirm the cast composition with a spectrometer or chemical analysis.
""")
