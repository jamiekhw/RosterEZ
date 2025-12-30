import streamlit as st
import pandas as pd
from ortools.sat.python import cp_model
import math
import calendar
from datetime import datetime

st.set_page_config(page_title="Nurse Roster Pro", layout="wide")
st.title("🏥 Nurse Duty Roster Matrix")

# --- SIDEBAR ---
st.sidebar.header("1. Data & Calendar")
uploaded_file = st.sidebar.file_uploader("Upload Staff Excel", type=["xlsx"])

# Automatic Month Sensitivity
current_year = datetime.now().year
month_name = st.sidebar.selectbox("Select Month", list(calendar.month_name)[1:], index=datetime.now().month-1)
month_num = list(calendar.month_name).index(month_name)
_, days_in_month = calendar.monthrange(current_year, month_num)

st.sidebar.header("2. Shift Requirements")
n_per_shift = st.sidebar.number_input("Total Nurses per Shift", min_value=1, value=3)
ic_per_shift = st.sidebar.number_input("Min. ICs per Shift", min_value=0, value=1)

if uploaded_file:
    df = pd.read_excel(uploaded_file)
    nurses = df.to_dict('records')
    num_nurses = len(nurses)
    days = range(days_in_month)
    shifts = ["A", "P", "N"] 

    if st.button(f"🚀 Generate {month_name} Roster ({days_in_month} Days)"):
        model = cp_model.CpModel()
        roster = {}
        for n in range(num_nurses):
            for d in days:
                for s in range(len(shifts)):
                    roster[(n, d, s)] = model.NewBoolVar(f'n{n}_d{d}_s{s}')

        # --- HARD CONSTRAINTS ---
        for d in days:
            for s in range(len(shifts)):
                # Daily coverage
                model.Add(sum(roster[(n, d, s)] for n in range(num_nurses)) == n_per_shift)
                # Seniority (IC)
                model.Add(sum(roster[(n, d, s)] for n in range(num_nurses) if str(nurses[n]['Seniority']) == 'IC') >= ic_per_shift)

        for n in range(num_nurses):
            # Max 1 shift per day
            for d in days:
                model.Add(sum(roster[(n, d, s)] for s in range(len(shifts))) <= 1)

            # Rule: Night shift (N) must be preceded by an Afternoon (P) or Morning (A)
            # User specifically requested: A Night shift ALWAYS after an A shift
            for d in range(1, days_in_month):
                # If N on day d, then A must be on day d-1
                # Constraint: roster(n, d, N) <= roster(n, d-1, A)
                model.Add(roster[(n, d, 2)] <= roster[(n, d-1, 0)])

            # Rule: Max 1 Night shift per week
            for d in range(days_in_month - 6):
                model.Add(sum(roster[(n, d + i, 2)] for i in range(7)) <= 1)

            # Monthly target days from Excel
            target = nurses[n].get('Target_Days_Month', 20)
            model.Add(sum(roster[(n, d, s)] for d in days for s in range(len(shifts))) <= int(target))

            # Leave Dates logic
            leave_val = nurses[n].get('Leave_Dates')
            if pd.notnull(leave_val):
                forbidden_days = [int(x.strip()) for x in str(leave_val).replace('.0', '').split(',')]
                for d_num in forbidden_days:
                    if 1 <= d_num <= days_in_month:
                        model.Add(sum(roster[(n, d_num - 1, s)] for s in range(len(shifts))) == 0)

        # --- SOLVER ---
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 60.0
        status = solver.Solve(model)

        if status == cp_model.OPTIMAL or status == cp_model.FEASIBLE:
            # --- CONSTRUCTING THE MATRIX ---
            matrix_data = []
            for n in range(num_nurses):
                row = {"Nurse Name": f"{nurses[n]['Name']} ({nurses[n]['Seniority']})"}
                for d in days:
                    shift_assigned = "O"  # Default to 'O' for Off
                    for s_idx, s_name in enumerate(shifts):
                        if solver.Value(roster[(n, d, s_idx)]):
                            shift_assigned = s_name
                    row[str(d + 1)] = shift_assigned # Just the number as string
                matrix_data.append(row)

            output_df = pd.DataFrame(matrix_data)
            
            # CSS for Color Coding shifts in the UI
            def color_shifts(val):
                if val == 'N': color = '#ff4b4b' # Red for Night
                elif val == 'A': color = '#4b9eff' # Blue for Morning
                elif val == 'P': color = '#ffa500' # Orange for Afternoon
                else: color = '#31333F' # Default text color
                return f'color: {color}; font-weight: bold;'

            st.write(f"### {month_name} {current_year} Roster")
            styled_df = output_df.set_index("Nurse Name").style.map(color_shifts)
            st.dataframe(styled_df, height=700)

            # Export
            output_df.to_excel("nurse_roster.xlsx", index=False)
            with open("nurse_roster.xlsx", "rb") as f:
                st.download_button("📥 Download Excel Matrix", data=f, file_name=f"Roster_{month_name}.xlsx")
        else:
            st.error("No feasible roster found. The 'A -> N' rule and '1 Night/Week' rule are very strict together. Try increasing staff or reducing IC requirements.")
else:
    st.info("Please upload your Excel file to start.")