"""Task 3.3: GlobalMart product dashboard. Run with: streamlit run app.py"""
import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DATABASE = "globalmart"
CONTAINER = "products"
SNAPSHOT = Path(__file__).with_name("products_snapshot.parquet")
QUERY = ("SELECT c.product_id, c.category, c.brand, c.primary_metric, "
         "c.secondary_metric, c.target_label FROM c")


@st.cache_data(ttl=600, show_spinner="Loading products...")
def load_products():
    """Read Cosmos DB if its keys are set, otherwise the Parquet copy saved earlier.

    The result is cached for 10 minutes, so changing a filter does not query Cosmos DB again.
    """
    endpoint, key = os.environ.get("COSMOS_ENDPOINT"), os.environ.get("COSMOS_KEY")
    if endpoint and key:
        from azure.cosmos import CosmosClient
        container = (CosmosClient(endpoint, credential=key)
                     .get_database_client(DATABASE).get_container_client(CONTAINER))
        data = pd.DataFrame(container.query_items(QUERY, enable_cross_partition_query=True))
        if data.empty:
            raise ValueError("The Cosmos DB container has no products.")
        data.to_parquet(SNAPSHOT, index=False)  # keeps the app working after teardown
        return data, "Azure Cosmos DB"
    if SNAPSHOT.exists():
        return pd.read_parquet(SNAPSHOT), "Parquet copy exported from Cosmos DB"
    raise FileNotFoundError("Set COSMOS_ENDPOINT and COSMOS_KEY, or add products_snapshot.parquet.")


def lowest_rated(data, count=10):
    """Lowest satisfaction first. Many products tie, so the highest price breaks the tie."""
    return (data.assign(id_number=data["product_id"].astype(int))
            .sort_values(["secondary_metric", "primary_metric", "id_number"],
                         ascending=[True, False, True])
            .drop(columns="id_number").head(count))


def main():
    st.set_page_config(page_title="GlobalMart dashboard", layout="wide")
    st.title("GlobalMart product dashboard")
    try:
        products, source = load_products()
    except Exception as error:
        st.error(f"Could not load the products: {error}")
        st.stop()
    st.caption(f"Source: {source}. {len(products):,} sampled products from the Kaggle Consumer "
               "Electronics Sales dataset. Prices are in the dataset's own currency unit.")

    choice = st.sidebar.selectbox("Category", ["All"] + sorted(products["category"].unique()))
    view = products if choice == "All" else products[products["category"] == choice]

    a, b, c, d = st.columns(4)
    a.metric("Products", f"{len(view):,}")
    b.metric("Average satisfaction (1 to 5)", f"{view['secondary_metric'].mean():.2f}")
    c.metric("Average price (dataset units)", f"{view['primary_metric'].mean():,.2f}")
    d.metric("Purchase intent (% yes)", f"{view['target_label'].mean():.1%}")

    st.subheader(f"Customer satisfaction: {choice}")
    scores = (view["secondary_metric"].astype(int).value_counts()
              .reindex(range(1, 6), fill_value=0)
              .rename_axis("score").reset_index(name="products"))
    st.altair_chart(alt.Chart(scores).mark_bar().encode(
        x=alt.X("score:O", title="Satisfaction score (1 = lowest, 5 = highest)",
                axis=alt.Axis(labelAngle=0)),
        y=alt.Y("products:Q", title="Number of products"),
        tooltip=["score", "products"]), width="stretch")

    st.subheader("10 lowest-rated products")
    lowest_score = view["secondary_metric"].min()
    tied = int((view["secondary_metric"] == lowest_score).sum())
    st.caption(f"{tied} products share the lowest score of {lowest_score:.0f}. "
               "Ties are ordered by highest price.")
    table = lowest_rated(view)[["product_id", "category", "brand",
                                "secondary_metric", "primary_metric"]]
    table.columns = ["Product ID", "Category", "Brand", "Satisfaction (1 to 5)",
                     "Price (dataset units)"]
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        "Price (dataset units)": st.column_config.NumberColumn(format="%.2f")})


if __name__ == "__main__":
    main()
