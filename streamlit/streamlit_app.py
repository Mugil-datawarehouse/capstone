"""
Retail360 dashboard - Streamlit in Snowflake.
Reads ONLY from the RETAIL360.MARTS schema (dim_customers, dim_products, dim_promotions, fct_orders, fct_order_items).

Pages : Customer 360 | Sales & Revenue | Inventory Monitoring | Promotion Impact
Filters (sidebar, apply to every page where they make sense):
        date range | product category | loyalty tier | promotion
Revenue always means Completed orders only (cancelled and returned orders earn nothing).
"""
import altair as alt
import pandas as pd
import streamlit as st
from snowflake.snowpark.context import get_active_session

st.set_page_config(page_title="Retail360", page_icon=None, layout="wide")
session = get_active_session()

DB = "RETAIL360.MARTS"
TIER_ORDER = ["Gold", "Silver", "Bronze"]


# ------------------------------------------------------------------------------------------------
# Data access (cached for 10 minutes; "Reload data" in the sidebar clears the cache)
# ------------------------------------------------------------------------------------------------
def _query(sql: str, numeric=(), dates=()) -> pd.DataFrame:
    df = session.sql(sql).to_pandas()
    df.columns = [c.lower() for c in df.columns]
    for c in numeric:
        df[c] = pd.to_numeric(df[c])
    for c in dates:
        df[c] = pd.to_datetime(df[c])
    return df


@st.cache_data(ttl=600, show_spinner="Loading MARTS data...")
def load_items() -> pd.DataFrame:
    """Order lines with order-level flags and customer tier - the base table for most charts."""
    return _query(f"""
        select i.order_item_id, i.order_id, i.customer_id, i.product_id, i.promotion_id, i.product_category,
               i.order_date, i.order_month, i.order_status, i.quantity, i.line_net_amount,
               i.units_completed, i.revenue_completed,
               p.product_name,
               o.is_repeat_purchase,
               c.loyalty_tier
        from {DB}.fct_order_items i
        join {DB}.fct_orders o     on o.order_id = i.order_id
        join {DB}.dim_customers c  on c.customer_id = i.customer_id
        join {DB}.dim_products p   on p.product_id = i.product_id
    """, numeric=("quantity", "line_net_amount", "units_completed", "revenue_completed"),
        dates=("order_date", "order_month"))


@st.cache_data(ttl=600)
def load_orders() -> pd.DataFrame:
    return _query(f"""
        select o.order_id, o.customer_id, o.order_date, o.status, o.order_total, o.revenue, o.item_count, o.units,
               o.has_promotion
        from {DB}.fct_orders o
    """, numeric=("order_total", "revenue", "item_count", "units"), dates=("order_date",))


@st.cache_data(ttl=600)
def load_customers() -> pd.DataFrame:
    return _query(f"select * from {DB}.dim_customers",
                  numeric=("loyalty_score", "lifetime_value", "completed_order_count", "avg_order_value",
                           "days_since_last_purchase", "total_orders_placed", "cancelled_orders", "returned_orders"),
                  dates=("registration_date", "first_purchase_date", "last_purchase_date"))


@st.cache_data(ttl=600)
def load_products() -> pd.DataFrame:
    return _query(f"select * from {DB}.dim_products",
                  numeric=("price", "stock_quantity", "reorder_level", "units_sold_30d", "est_days_of_stock_left"))


@st.cache_data(ttl=600)
def load_promotions() -> pd.DataFrame:
    return _query(f"select * from {DB}.dim_promotions",
                  numeric=("discount_pct", "window_days", "baseline_days", "revenue_during", "units_during",
                           "revenue_outside", "units_outside", "avg_daily_revenue_during",
                           "avg_daily_revenue_baseline", "revenue_uplift_pct", "avg_daily_units_during",
                           "avg_daily_units_baseline", "units_uplift_pct"),
                  dates=("start_date", "end_date"))


def inr(x) -> str:
    return "-" if pd.isna(x) else f"INR {x:,.0f}"


def pct(x) -> str:
    return "-" if pd.isna(x) else f"{x:.1%}"


# ------------------------------------------------------------------------------------------------
# Sidebar: page + filters
# ------------------------------------------------------------------------------------------------
items_all, orders_all, cust_all = load_items(), load_orders(), load_customers()
prod_all, promo_all = load_products(), load_promotions()

st.sidebar.title("Retail360")
page = st.sidebar.radio("Page", ["Customer 360", "Sales & Revenue", "Inventory Monitoring", "Promotion Impact"])
if st.sidebar.button("Reload data"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.markdown("### Filters")
dmin, dmax = items_all["order_date"].min().date(), items_all["order_date"].max().date()
date_range = st.sidebar.date_input("Order date range", value=(dmin, dmax), min_value=dmin, max_value=dmax)
d_from, d_to = (date_range if isinstance(date_range, (list, tuple)) and len(date_range) == 2 else (dmin, dmax))
categories = st.sidebar.multiselect("Product category", sorted(prod_all["category"].unique()))
tiers = st.sidebar.multiselect("Loyalty tier", TIER_ORDER)
promo_options = {"All orders": None, "Any promotion": "ANY", "No promotion": "NONE"}
promo_options.update({f"{r.promotion_id} - {r.promotion_name}": r.promotion_id for r in promo_all.itertuples()})
promo_label = st.sidebar.selectbox("Promotion", list(promo_options))
promo_sel = promo_options[promo_label]


def filter_items(df: pd.DataFrame) -> pd.DataFrame:
    m = (df["order_date"].dt.date >= d_from) & (df["order_date"].dt.date <= d_to)
    if categories:
        m &= df["product_category"].isin(categories)
    if tiers:
        m &= df["loyalty_tier"].isin(tiers)
    if promo_sel == "ANY":
        m &= df["promotion_id"].notna()
    elif promo_sel == "NONE":
        m &= df["promotion_id"].isna()
    elif promo_sel:
        m &= df["promotion_id"] == promo_sel
    return df[m]


items = filter_items(items_all)
order_level = items.drop_duplicates("order_id")          # orders that contain at least one matching line


def kpi_row(df_items: pd.DataFrame, df_orders: pd.DataFrame):
    n_orders = len(df_orders)
    completed = (df_orders["order_status"] == "Completed")
    revenue = df_items["revenue_completed"].sum()
    aov = revenue / completed.sum() if completed.sum() else float("nan")
    cancel = (df_orders["order_status"] == "Cancelled").mean() if n_orders else float("nan")
    ret = (df_orders["order_status"] == "Returned").mean() if n_orders else float("nan")
    comp_orders = df_orders[completed]
    repeat = comp_orders["is_repeat_purchase"].astype(bool).mean() if len(comp_orders) else float("nan")
    c = st.columns(6)
    c[0].metric("Revenue", inr(revenue))
    c[1].metric("Orders", f"{n_orders:,}")
    c[2].metric("Avg order value", inr(aov))
    c[3].metric("Cancellation rate", pct(cancel))
    c[4].metric("Return rate", pct(ret))
    c[5].metric("Repeat purchase rate", pct(repeat))


# ------------------------------------------------------------------------------------------------
# Page 1 - Customer 360
# ------------------------------------------------------------------------------------------------
if page == "Customer 360":
    st.title("Customer 360")
    cust = cust_all.copy()
    if tiers:
        cust = cust[cust["loyalty_tier"].isin(tiers)]
    # customers who bought something that matches the category / promotion / date filters
    if categories or promo_sel or (d_from, d_to) != (dmin, dmax):
        cust = cust[cust["customer_id"].isin(items["customer_id"].unique())]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Customers in view", f"{len(cust):,}")
    c2.metric("Combined lifetime value", inr(cust["lifetime_value"].sum()))
    c3.metric("Avg lifetime value", inr(cust["lifetime_value"].mean()))
    top20 = cust.nlargest(max(1, len(cust) // 5), "lifetime_value")["lifetime_value"].sum()
    c4.metric("Revenue share of top 20% customers", pct(top20 / cust["lifetime_value"].sum() if len(cust) else float("nan")))

    left, right = st.columns([1, 2])
    with left:
        st.subheader("Loyalty tiers")
        by_tier = cust.groupby("loyalty_tier").agg(customers=("customer_id", "count"),
                                                   lifetime_value=("lifetime_value", "sum")).reindex(TIER_ORDER).dropna().reset_index()
        st.altair_chart(alt.Chart(by_tier).mark_bar().encode(
            x=alt.X("loyalty_tier:N", sort=TIER_ORDER, title=None), y=alt.Y("lifetime_value:Q", title="Lifetime value (INR)"),
            tooltip=["loyalty_tier", "customers", alt.Tooltip("lifetime_value:Q", format=",.0f")]), use_container_width=True)
    with right:
        st.subheader("Top customers by lifetime value")
        st.dataframe(cust.nlargest(15, "lifetime_value")[["customer_id", "customer_name", "city", "loyalty_tier", "lifetime_value",
                                                          "completed_order_count", "avg_order_value", "last_purchase_date",
                                                          "days_since_last_purchase"]],
                     hide_index=True, use_container_width=True)

    st.divider()
    st.subheader("Look up a customer")
    options = cust.sort_values("lifetime_value", ascending=False)
    label = options["customer_id"] + " - " + options["customer_name"] + " (" + options["loyalty_tier"] + ")"
    if len(options) == 0:
        st.info("No customers match the current filters.")
    else:
        choice = st.selectbox("Customer", label.tolist())
        cid = choice.split(" - ")[0]
        c = cust_all[cust_all["customer_id"] == cid].iloc[0]
        k = st.columns(5)
        k[0].metric("Lifetime value", inr(c["lifetime_value"]))
        k[1].metric("Loyalty tier", c["loyalty_tier"], help=f"Source loyalty score: {c['loyalty_score']:.0f}")
        k[2].metric("Last purchase", "-" if pd.isna(c["last_purchase_date"]) else c["last_purchase_date"].strftime("%d %b %Y"))
        k[3].metric("Days since last purchase", "-" if pd.isna(c["days_since_last_purchase"]) else f"{c['days_since_last_purchase']:.0f}")
        k[4].metric("Avg order value", inr(c["avg_order_value"]))
        st.caption(f"{c['customer_name']} - {c['city']} - {c['email']} - registered {c['registration_date']:%d %b %Y} - "
                   f"{c['completed_order_count']:.0f} completed, {c['cancelled_orders']:.0f} cancelled, {c['returned_orders']:.0f} returned orders")
        hist = orders_all[orders_all["customer_id"] == cid].sort_values("order_date", ascending=False)
        st.markdown("**Order history**")
        st.dataframe(hist[["order_id", "order_date", "status", "order_total", "item_count", "units", "has_promotion"]],
                     hide_index=True, use_container_width=True)

# ------------------------------------------------------------------------------------------------
# Page 2 - Sales & Revenue
# ------------------------------------------------------------------------------------------------
elif page == "Sales & Revenue":
    st.title("Sales & Revenue")
    kpi_row(items, order_level)
    st.divider()

    st.subheader("Revenue trend by category and month")
    trend = items.groupby(["order_month", "product_category"], as_index=False)["revenue_completed"].sum()
    st.altair_chart(alt.Chart(trend).mark_bar().encode(
        x=alt.X("yearmonth(order_month):T", title="Month"), y=alt.Y("revenue_completed:Q", title="Revenue (INR)"),
        color=alt.Color("product_category:N", title="Category"),
        tooltip=[alt.Tooltip("yearmonth(order_month):T", title="Month"), "product_category",
                 alt.Tooltip("revenue_completed:Q", format=",.0f", title="Revenue")]).properties(height=360),
        use_container_width=True)

    left, right = st.columns(2)
    with left:
        st.subheader("Average order value by month")
        m = order_level.assign(order_month=order_level["order_date"].dt.to_period("M").dt.to_timestamp())
        rev_m = items.groupby("order_month")["revenue_completed"].sum()
        cnt_m = m[m["order_status"] == "Completed"].groupby("order_month")["order_id"].nunique()
        aov = (rev_m / cnt_m).dropna().rename("aov").reset_index()
        st.altair_chart(alt.Chart(aov).mark_line(point=True).encode(
            x=alt.X("yearmonth(order_month):T", title="Month"), y=alt.Y("aov:Q", title="AOV (INR)", scale=alt.Scale(zero=False)),
            tooltip=[alt.Tooltip("aov:Q", format=",.0f")]), use_container_width=True)
    with right:
        st.subheader("Revenue by category")
        by_cat = items.groupby("product_category", as_index=False)["revenue_completed"].sum().sort_values("revenue_completed", ascending=False)
        st.altair_chart(alt.Chart(by_cat).mark_bar().encode(
            x=alt.X("revenue_completed:Q", title="Revenue (INR)"), y=alt.Y("product_category:N", sort="-x", title=None),
            tooltip=["product_category", alt.Tooltip("revenue_completed:Q", format=",.0f")]), use_container_width=True)

    st.subheader("Top-selling products")
    top_n = st.slider("Products to show", 5, 25, 10)
    top = (items.groupby(["product_id", "product_name", "product_category"], as_index=False)
                .agg(revenue=("revenue_completed", "sum"), units=("units_completed", "sum"))
                .sort_values("revenue", ascending=False).head(top_n))
    st.altair_chart(alt.Chart(top).mark_bar().encode(
        x=alt.X("revenue:Q", title="Revenue (INR)"), y=alt.Y("product_name:N", sort="-x", title=None),
        color=alt.Color("product_category:N", title="Category"),
        tooltip=["product_id", "product_name", alt.Tooltip("revenue:Q", format=",.0f"), alt.Tooltip("units:Q", format=",")]),
        use_container_width=True)
    st.dataframe(top, hide_index=True, use_container_width=True)

# ------------------------------------------------------------------------------------------------
# Page 3 - Inventory Monitoring
# ------------------------------------------------------------------------------------------------
elif page == "Inventory Monitoring":
    st.title("Inventory Monitoring")
    st.caption("Stock position from the latest batch. Units sold = Completed orders in the last 30 days of data. "
               "Date, tier and promotion filters do not apply here; the category filter does.")
    prods = prod_all if not categories else prod_all[prod_all["category"].isin(categories)]
    low = prods[prods["is_low_stock"].astype(bool)].sort_values("est_days_of_stock_left")
    high = prods[prods["is_high_demand"].astype(bool)].sort_values("units_sold_30d", ascending=False)
    both = prods[prods["is_low_stock"].astype(bool) & prods["is_high_demand"].astype(bool)]

    k = st.columns(4)
    k[0].metric("Products", f"{len(prods):,}")
    k[1].metric("LOW_STOCK", f"{len(low):,}")
    k[2].metric("HIGH_DEMAND", f"{len(high):,}")
    k[3].metric("Both - reorder urgently", f"{len(both):,}")

    cols = ["product_id", "product_name", "category", "stock_quantity", "reorder_level", "units_sold_30d",
            "est_days_of_stock_left", "stock_alert"]
    st.subheader("Low-stock alerts")
    st.caption("Stock below the reorder level, or fewer than 7 days of stock left at the current sales rate.")
    if len(low):
        st.dataframe(low[cols], hide_index=True, use_container_width=True)
    else:
        st.success("No low-stock products.")
    st.subheader("High-demand products")
    st.caption("30-day units at least 3x the average product.")
    if len(high):
        st.altair_chart(alt.Chart(high).mark_bar().encode(
            x=alt.X("units_sold_30d:Q", title="Units sold, last 30 days"), y=alt.Y("product_name:N", sort="-x", title=None),
            color=alt.Color("category:N"), tooltip=cols[:7]), use_container_width=True)
        st.dataframe(high[cols], hide_index=True, use_container_width=True)
    else:
        st.info("No high-demand products.")

    st.subheader("Stock vs reorder level")
    scatter = prods.assign(status=prods["stock_alert"])
    st.altair_chart(alt.Chart(scatter).mark_circle(size=70).encode(
        x=alt.X("reorder_level:Q", title="Reorder level"), y=alt.Y("stock_quantity:Q", title="Stock quantity"),
        color=alt.Color("status:N", title="Alert"), tooltip=cols).interactive(), use_container_width=True)

# ------------------------------------------------------------------------------------------------
# Page 4 - Promotion Impact
# ------------------------------------------------------------------------------------------------
else:
    st.title("Promotion Impact")
    st.caption("Uplift = average daily value inside the promotion window vs the 28 days before it, for the promoted category "
               "(Completed orders only). Filters: date range (promotion overlaps the range), category, promotion.")
    pr = promo_all[(promo_all["end_date"].dt.date >= d_from) & (promo_all["start_date"].dt.date <= d_to)]
    if categories:
        pr = pr[pr["applicable_category"].isin(categories)]
    if promo_sel not in (None, "ANY", "NONE"):
        pr = pr[pr["promotion_id"] == promo_sel]

    if pr.empty:
        st.info("No promotions match the current filters.")
    else:
        k = st.columns(4)
        k[0].metric("Promotions", f"{len(pr):,}")
        k[1].metric("Revenue during promotions", inr(pr["revenue_during"].sum()))
        k[2].metric("Avg revenue uplift", "-" if pr["revenue_uplift_pct"].isna().all() else f"{pr['revenue_uplift_pct'].mean():.0f}%")
        k[3].metric("Avg unit uplift", "-" if pr["units_uplift_pct"].isna().all() else f"{pr['units_uplift_pct'].mean():.0f}%")

        st.subheader("Uplift by promotion")
        metric = st.radio("Measure", ["revenue_uplift_pct", "units_uplift_pct"], horizontal=True,
                          format_func=lambda v: "Revenue uplift %" if v == "revenue_uplift_pct" else "Units uplift %")
        st.altair_chart(alt.Chart(pr).mark_bar().encode(
            x=alt.X(f"{metric}:Q", title="Uplift %"), y=alt.Y("promotion_name:N", sort="-x", title=None),
            color=alt.Color("applicable_category:N", title="Category"),
            tooltip=["promotion_id", "promotion_name", "applicable_category", "discount_pct",
                     alt.Tooltip("revenue_uplift_pct:Q", format=".1f"), alt.Tooltip("units_uplift_pct:Q", format=".1f")]).properties(
            height=max(280, 28 * len(pr))), use_container_width=True)

        st.subheader("Uplift by category")
        by_cat = pr.groupby("applicable_category", as_index=False).agg(
            promotions=("promotion_id", "count"), revenue_uplift_pct=("revenue_uplift_pct", "mean"),
            units_uplift_pct=("units_uplift_pct", "mean"), revenue_during=("revenue_during", "sum"))
        st.altair_chart(alt.Chart(by_cat).mark_bar().encode(
            x=alt.X("applicable_category:N", title=None, sort="-y"), y=alt.Y(f"{metric}:Q", title="Average uplift %"),
            tooltip=["applicable_category", "promotions", alt.Tooltip("revenue_uplift_pct:Q", format=".1f"),
                     alt.Tooltip("units_uplift_pct:Q", format=".1f")]), use_container_width=True)

        st.subheader("During vs outside the promotion window")
        st.dataframe(pr.sort_values("start_date", ascending=False)[[
            "promotion_id", "promotion_name", "applicable_category", "discount_pct", "start_date", "end_date",
            "revenue_during", "units_during", "revenue_outside", "units_outside",
            "avg_daily_revenue_during", "avg_daily_revenue_baseline", "revenue_uplift_pct", "units_uplift_pct"]],
            hide_index=True, use_container_width=True)
