import streamlit as st
from st_supabase_connection import SupabaseConnection
import plotly.express as px
from dotenv import load_dotenv
import os
import pandas as pd
from datetime import datetime, timedelta

# 1. SETUP
load_dotenv()
st.set_page_config(page_title="Muglyz Management Console", layout="wide")

# Standard Booth Rent (Adjustable)
BOOTH_RENT = 165.00 

# 2. DATA CONNECTION
conn = st.connection("supabase", type=SupabaseConnection)

@st.cache_data(ttl=600)
def get_all_data():
    h = pd.DataFrame(conn.table("history").select("*").execute().data)
    c = pd.DataFrame(conn.table("current_sales").select("*").execute().data)
    # Combined master for reporting
    full = pd.concat([h, c], ignore_index=True).drop_duplicates(subset=['inv_no', 'item_no', 'selling_price'])
    full['inv_date'] = pd.to_datetime(full['inv_date'])
    return h, c, full

df_hist, df_curr, df_full = get_all_data()

# --- LOGIC: DATE CALCULATIONS ---
today = datetime.now().date()
yesterday = today - timedelta(days=1)
this_month = today.strftime('%Y-%m')
last_month = (today.replace(day=1) - timedelta(days=1)).strftime('%Y-%m')

# --- SECTION 1: STATUS BAR (FLASH ALERT) ---
# Addressing: "Did I sell anything yesterday?"
yesterday_sales = df_full[df_full['inv_date'].dt.date == yesterday]
yesterday_qty = yesterday_sales[yesterday_sales['inv_type'] == 'Sale']['qty'].sum()

if yesterday_qty > 0:
    st.markdown(f"### 🎉 **{int(yesterday_qty)} sales yesterday!**")
else:
    # Find last sale date
    last_sale = df_full[df_full['inv_type'] == 'Sale'].sort_values('inv_date', ascending=False).iloc[0]
    days_ago = (today - last_sale['inv_date'].date()).days
    st.markdown(f"### ℹ️ No sales yesterday. Last sale was **{days_ago} days ago** ({last_sale['item_description']}).")

st.divider()

# --- SECTION 2: FINANCIALS (PROFIT & RENT) ---
# Addressing: "What profits are left after deducting booth rental?"
curr_month_df = df_full[df_full['inv_date'].dt.strftime('%Y-%m') == this_month]
gross_sales = curr_month_df[curr_month_df['inv_type'] == 'Sale']['selling_price'].sum()
# Net Check usually includes commission/fees. Rent is often a separate negative entry.
actual_net_payout = curr_month_df['net_check'].sum() 
final_profit = actual_net_payout - (BOOTH_RENT if "RentAdv" not in curr_month_df['item_description'].values else 0)

col1, col2 = st.columns([1, 1])

with col1:
    st.subheader("Financial Health")
    st.metric("Net Profit (This Month)", f"${actual_net_payout:,.2f}", 
              help="Total earnings after commission and credit fees.")
    st.metric("Take-Home After Rent", f"${final_profit:,.2f}", 
              delta=f"${final_profit}" if final_profit > 0 else "Rent not covered")

with col2:
    st.subheader("Rent Progress Bar")
    progress = min(max(actual_net_payout / BOOTH_RENT, 0.0), 1.0)
    st.progress(progress)
    st.caption(f"${actual_net_payout:,.2f} earned toward ${BOOTH_RENT:,.2f} booth rent.")

st.divider()

# --- SECTION 3 & 4: INVENTORY & TRENDS ---
c_left, c_right = st.columns(2)

with c_left:
    # Addressing: "Top 5 SKUs"
    st.subheader("Inventory: Top 5 SKUs")
    top_skus = curr_month_df[curr_month_df['inv_type'] == 'Sale'].groupby("item_no")['qty'].sum().reset_index()
    top_skus = top_skus.sort_values("qty", ascending=True).tail(5)
    
    fig_skus = px.bar(top_skus, x="qty", y="item_no", orientation='h', text="qty",
                      labels={"qty": "Units Sold", "item_no": "SKU"})
    fig_skus.update_traces(textposition='outside')
    fig_skus.update_layout(height=300, margin=dict(l=0, r=0, t=0, b=0))
    st.plotly_chart(fig_skus, use_container_width=True)

with c_right:
    # Addressing: "Month-over-Month Velocity"
    st.subheader("Sales Velocity vs. Last Month")
    
    def get_daily_velocity(month_str):
        temp = df_full[df_full['inv_date'].dt.strftime('%Y-%m') == month_str].copy()
        temp['day'] = temp['inv_date'].dt.day
        return temp.groupby('day')['selling_price'].sum().reset_index()

    v_this = get_daily_velocity(this_month)
    v_last = get_daily_velocity(last_month)
    
    v_this['Month'] = 'Current'
    v_last['Month'] = 'Previous'
    v_combined = pd.concat([v_this, v_last])
    
    fig_velocity = px.line(v_combined, x="day", y="selling_price", color="Month",
                           labels={"day": "Day of Month", "selling_price": "Daily Sales ($)"})
    fig_velocity.update_layout(height=300, legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
    st.plotly_chart(fig_velocity, use_container_width=True)

# --- SECTION 5: DATA EXPLORER ---
st.divider()
st.subheader("📂 Current Sales (Active Month)")
if not df_curr.empty:
    display_cols = ["inv_date", "item_description", "item_no", "qty", "selling_price", "net_check"]
    st.dataframe(df_curr[display_cols].sort_values("inv_date", ascending=False), use_container_width=True, hide_index=True)

with st.expander("Search All Historical Data"):
    selected_month = st.selectbox("Filter History by Month", sorted(df_full['inv_date'].dt.strftime('%Y-%m').unique(), reverse=True))
    month_data = df_full[df_full['inv_date'].dt.strftime('%Y-%m') == selected_month]
    st.dataframe(month_data, use_container_width=True)