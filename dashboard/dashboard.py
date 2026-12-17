from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

# ---------------------------------------------------------------- konfigurasi
st.set_page_config(page_title="Dashboard E-Commerce", page_icon="🛒", layout="wide")

BASE_DIR = Path(__file__).parent
DEFAULT_START = pd.Timestamp("2017-01-01")
DEFAULT_END = pd.Timestamp("2018-08-31")

DELAY_LABELS = ["Tepat waktu / lebih awal", "Terlambat 1-3 hari", "Terlambat 4-7 hari", "Terlambat > 7 hari"]
SAT_LABELS = ["Tidak puas (1-2)", "Netral (3)", "Puas (4-5)"]
CLUSTER_COLORS = {
    "Bintang (volume tinggi, harga tinggi)": "#2e9e5b",
    "Penggerak volume (volume tinggi, harga rendah)": "#2a6fdb",
    "Niche premium (volume rendah, harga tinggi)": "#e07a1f",
    "Pasar kecil (volume rendah, harga rendah)": "#9a9a9a",
}


def rupiah_style(value: float) -> str:
    """Format angka mata uang Real Brasil (R$)."""
    return f"R$ {value:,.0f}"


# ---------------------------------------------------------------- data
@st.cache_data
def load_data():
    """Membaca main_data.csv (level item) dan memisahkannya menjadi data penjualan dan data keterlambatan."""
    path = BASE_DIR / "main_data.csv"
    if not path.exists():
        return None, None

    main = pd.read_csv(path, parse_dates=["order_purchase_timestamp"])

    sales = main[["order_id", "order_purchase_timestamp", "category", "price", "freight_value"]].copy()

    # Data keterlambatan: satu baris per order yang memiliki review
    delay = (
        main[main["review_score"].notna()]
        .drop_duplicates(subset="order_id")[["order_id", "order_purchase_timestamp", "delay_days", "review_score"]]
        .copy()
    )
    delay["review_score"] = delay["review_score"].astype(int)
    return sales, delay


sales_df, delay_df = load_data()
if sales_df is None:
    st.error(
        "File `main_data.csv` tidak ditemukan di folder `dashboard`. "
        "Jalankan `notebook.ipynb` sampai selesai untuk membuatnya."
    )
    st.stop()

# ---------------------------------------------------------------- sidebar (filter)
st.sidebar.title("🛒 Filter Dashboard")

min_date = sales_df["order_purchase_timestamp"].min().date()
max_date = sales_df["order_purchase_timestamp"].max().date()
default_range = (
    max(DEFAULT_START.date(), min_date),
    min(DEFAULT_END.date(), max_date),
)

date_range = st.sidebar.date_input(
    "Rentang tanggal order",
    value=default_range,
    min_value=min_date,
    max_value=max_date,
    help="Default: Jan 2017 - Agu 2018, periode dengan data yang lengkap.",
)
if not isinstance(date_range, (tuple, list)) or len(date_range) != 2:
    st.info("Pilih tanggal mulai dan tanggal akhir pada filter di sidebar.")
    st.stop()
start_date, end_date = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)

# Data terfilter tanggal
sales_period = sales_df[
    (sales_df["order_purchase_timestamp"] >= start_date) & (sales_df["order_purchase_timestamp"] < end_date)
].copy()
delay_period = delay_df[
    (delay_df["order_purchase_timestamp"] >= start_date) & (delay_df["order_purchase_timestamp"] < end_date)
].copy()

if sales_period.empty or delay_period.empty:
    st.warning("Tidak ada data pada rentang tanggal tersebut. Ubah filter di sidebar.")
    st.stop()

# Filter kategori (opsional)
category_options = (
    sales_period.groupby("category")["price"].sum().sort_values(ascending=False).index.tolist()
)
selected_categories = st.sidebar.multiselect(
    "Kategori produk (kosong = semua)",
    options=category_options,
    placeholder="Semua kategori",
    help="Filter ini berlaku untuk tab Tren Penjualan dan KPI penjualan.",
)
top_n = st.sidebar.slider("Jumlah kategori teratas yang ditampilkan", min_value=5, max_value=20, value=10)

sales_f = sales_period if not selected_categories else sales_period[sales_period["category"].isin(selected_categories)]
if sales_f.empty:
    st.warning("Tidak ada data untuk kategori yang dipilih pada periode ini.")
    st.stop()

st.sidebar.markdown("---")
st.sidebar.caption(
    f"Periode: **{date_range[0]:%d %b %Y}** s/d **{date_range[1]:%d %b %Y}**  \n"
    f"Kategori: **{'Semua' if not selected_categories else len(selected_categories)}**"
)

# ---------------------------------------------------------------- header + KPI
st.title("Dashboard Analisis E-Commerce")
st.caption("Brazilian E-Commerce Public Dataset, order berstatus *delivered*.")

with st.expander("📌 Pertanyaan bisnis (SMART)", expanded=False):
    st.markdown(
        """
**Pertanyaan 1:** Bagaimana tren jumlah order dan revenue per bulan, serta kategori produk apa saja (10 teratas) yang menyumbang revenue terbesar sepanjang periode Januari 2017 hingga Agustus 2018?

**Pertanyaan 2:** Berapa selisih rata-rata skor review antara order yang tiba tepat waktu dan yang terlambat pada periode Januari 2017 hingga Agustus 2018?

*Rentang tanggal default pada sidebar sama dengan periode pada kedua pertanyaan.*
        """
    )

total_orders = sales_f["order_id"].nunique()
total_revenue = sales_f["price"].sum()
aov = total_revenue / total_orders

delay_period["is_late"] = delay_period["delay_days"] > 0
late_pct = delay_period["is_late"].mean() * 100
avg_review = delay_period["review_score"].mean()

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Total order", f"{total_orders:,}")
c2.metric("Total revenue", rupiah_style(total_revenue))
c3.metric("Rata-rata nilai order", f"R$ {aov:,.2f}", help="Revenue (harga produk, tanpa ongkir) dibagi jumlah order.")
c4.metric("Order terlambat", f"{late_pct:.1f}%")
c5.metric("Rata-rata skor review", f"{avg_review:.2f} / 5")

st.markdown("")
tab1, tab2, tab3, tab4 = st.tabs(
    ["📈 Tren & Kategori", "🧩 Klaster Kategori", "🚚 Keterlambatan vs Review", "✅ Kesimpulan"]
)

# ================================================================ TAB 1
with tab1:
    period_text = f"{date_range[0]:%b %Y} - {date_range[1]:%b %Y}"
    st.subheader(f"Bagaimana tren order dan revenue per bulan? ({period_text})")

    monthly = (
        sales_f.assign(month=sales_f["order_purchase_timestamp"].dt.to_period("M").dt.to_timestamp())
        .groupby("month")
        .agg(total_orders=("order_id", "nunique"), revenue=("price", "sum"))
        .reset_index()
    )

    col_a, col_b = st.columns(2)
    fig_orders = px.line(monthly, x="month", y="total_orders", markers=True,
                         title="Jumlah order per bulan",
                         labels={"month": "Bulan", "total_orders": "Jumlah order"})
    fig_orders.update_traces(line_color="#2a6fdb")
    col_a.plotly_chart(fig_orders)

    fig_rev = px.line(monthly, x="month", y="revenue", markers=True,
                      title="Revenue per bulan (R$)",
                      labels={"month": "Bulan", "revenue": "Revenue (R$)"})
    fig_rev.update_traces(line_color="#e07a1f")
    col_b.plotly_chart(fig_rev)

    peak = monthly.loc[monthly["total_orders"].idxmax()]
    st.info(
        f"Bulan dengan order tertinggi: **{peak['month']:%B %Y}** "
        f"({int(peak['total_orders']):,} order, revenue {rupiah_style(peak['revenue'])})."
    )

    st.subheader(f"Kategori produk apa yang menyumbang revenue terbesar? (Top {top_n}, {period_text})")
    category_rev = (
        sales_f.groupby("category")
        .agg(total_orders=("order_id", "nunique"), revenue=("price", "sum"))
        .sort_values("revenue", ascending=False)
        .reset_index()
    )
    category_rev["revenue_share_pct"] = category_rev["revenue"] / category_rev["revenue"].sum() * 100
    top_cat = category_rev.head(top_n)

    fig_cat = px.bar(top_cat, x="revenue", y="category", orientation="h",
                     text=top_cat["revenue_share_pct"].map(lambda v: f"{v:.1f}%"),
                     labels={"revenue": "Revenue (R$)", "category": ""},
                     color="revenue", color_continuous_scale="Blues")
    fig_cat.update_layout(yaxis={"categoryorder": "total ascending"}, coloraxis_showscale=False)
    fig_cat.update_traces(textposition="outside")
    st.plotly_chart(fig_cat)

    with st.expander("Lihat tabel lengkap kategori"):
        st.dataframe(
            category_rev.rename(columns={
                "category": "Kategori", "total_orders": "Jumlah order",
                "revenue": "Revenue (R$)", "revenue_share_pct": "Kontribusi (%)",
            }).round(2),
            hide_index=True,
        )

# ================================================================ TAB 2
with tab2:
    st.subheader("Klaster kategori produk (clustering manual tanpa machine learning)")
    st.caption(
        "Kategori dikelompokkan berdasarkan volume order dan harga rata-rata per item. "
        "Batas klaster = median seluruh kategori pada periode terpilih. "
        "Tab ini memakai semua kategori (filter kategori tidak berlaku)."
    )

    cat_cluster = (
        sales_period.groupby("category")
        .agg(total_orders=("order_id", "nunique"), revenue=("price", "sum"), avg_price=("price", "mean"))
        .reset_index()
    )
    vol_thr = cat_cluster["total_orders"].median()
    price_thr = cat_cluster["avg_price"].median()

    hi_vol = cat_cluster["total_orders"] >= vol_thr
    hi_price = cat_cluster["avg_price"] >= price_thr
    cat_cluster["cluster"] = np.select(
        [hi_vol & hi_price, hi_vol & ~hi_price, ~hi_vol & hi_price],
        list(CLUSTER_COLORS.keys())[:3],
        default=list(CLUSTER_COLORS.keys())[3],
    )

    m1, m2 = st.columns(2)
    m1.metric("Batas volume order (median)", f"{vol_thr:,.0f} order")
    m2.metric("Batas harga rata-rata (median)", f"R$ {price_thr:,.2f}")

    fig_cluster = px.scatter(
        cat_cluster, x="total_orders", y="avg_price", size="revenue", color="cluster",
        hover_name="category", log_x=True, log_y=True, size_max=45,
        color_discrete_map=CLUSTER_COLORS,
        labels={"total_orders": "Jumlah order (skala log)", "avg_price": "Harga rata-rata per item, R$ (skala log)",
                "cluster": "Klaster"},
    )
    fig_cluster.add_vline(x=vol_thr, line_dash="dash", line_color="black")
    fig_cluster.add_hline(y=price_thr, line_dash="dash", line_color="black")
    fig_cluster.update_layout(legend=dict(orientation="h", yanchor="bottom", y=-0.35))
    st.plotly_chart(fig_cluster)

    col_l, col_r = st.columns(2)

    cluster_summary = (
        cat_cluster.groupby("cluster")
        .agg(jumlah_kategori=("category", "count"), total_orders=("total_orders", "sum"), revenue=("revenue", "sum"))
        .reset_index()
    )
    cluster_summary["revenue_share_pct"] = cluster_summary["revenue"] / cluster_summary["revenue"].sum() * 100
    cluster_summary = cluster_summary.sort_values("revenue", ascending=False)

    fig_share = px.bar(cluster_summary, x="revenue_share_pct", y="cluster", orientation="h",
                       color="cluster", color_discrete_map=CLUSTER_COLORS,
                       text=cluster_summary["revenue_share_pct"].map(lambda v: f"{v:.1f}%"),
                       title="Kontribusi revenue per klaster",
                       labels={"revenue_share_pct": "Kontribusi revenue (%)", "cluster": ""})
    fig_share.update_layout(showlegend=False, yaxis={"categoryorder": "total ascending"})
    fig_share.update_traces(textposition="outside")
    col_l.plotly_chart(fig_share)

    pareto = cat_cluster.sort_values("revenue", ascending=False).reset_index(drop=True)
    pareto["cum_share_pct"] = pareto["revenue"].cumsum() / pareto["revenue"].sum() * 100
    pareto["rank"] = np.arange(1, len(pareto) + 1)
    n80 = int((pareto["cum_share_pct"] < 80).sum() + 1)

    fig_pareto = px.line(pareto, x="rank", y="cum_share_pct", hover_name="category",
                         title="Kurva Pareto revenue kategori",
                         labels={"rank": "Jumlah kategori (urut revenue terbesar)", "cum_share_pct": "Kumulatif revenue (%)"})
    fig_pareto.add_hline(y=80, line_dash="dash", line_color="red")
    fig_pareto.add_vline(x=n80, line_dash="dash", line_color="red")
    col_r.plotly_chart(fig_pareto)

    st.info(f"**{n80} dari {len(pareto)} kategori ({n80 / len(pareto) * 100:.1f}%)** sudah menghasilkan 80% revenue.")

    chosen_cluster = st.selectbox("Lihat daftar kategori pada klaster:", list(CLUSTER_COLORS.keys()))
    st.dataframe(
        cat_cluster[cat_cluster["cluster"] == chosen_cluster]
        .sort_values("revenue", ascending=False)[["category", "total_orders", "avg_price", "revenue"]]
        .rename(columns={"category": "Kategori", "total_orders": "Jumlah order",
                         "avg_price": "Harga rata-rata (R$)", "revenue": "Revenue (R$)"})
        .round(2),
        hide_index=True,
    )

# ================================================================ TAB 3
with tab3:
    st.subheader("Berapa selisih rata-rata skor review order tepat waktu vs terlambat?")
    st.caption("Keterlambatan = tanggal tiba aktual lebih lambat dari tanggal estimasi. Filter tanggal berlaku, filter kategori tidak.")

    delay_period["delay_group"] = pd.cut(
        delay_period["delay_days"], bins=[-np.inf, 0, 3, 7, np.inf], labels=DELAY_LABELS
    )
    delay_period["satisfaction"] = pd.cut(
        delay_period["review_score"], bins=[0, 2, 3, 5], labels=SAT_LABELS
    )

    avg_on_time = delay_period.loc[~delay_period["is_late"], "review_score"].mean()
    avg_late = delay_period.loc[delay_period["is_late"], "review_score"].mean()

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Rata-rata skor (tepat waktu)", f"{avg_on_time:.2f}")
    k2.metric("Rata-rata skor (terlambat)", f"{avg_late:.2f}" if not np.isnan(avg_late) else "-")
    k3.metric("Selisih skor", f"{avg_on_time - avg_late:.2f} poin" if not np.isnan(avg_late) else "-")
    k4.metric("Jumlah order dianalisis", f"{len(delay_period):,}")

    group_summary = (
        delay_period.groupby("delay_group", observed=True)
        .agg(jumlah_order=("order_id", "count"), rata_rata_review=("review_score", "mean"))
        .reset_index()
    )

    drops = group_summary.set_index("delay_group")["rata_rata_review"].diff().dropna()
    if not drops.empty:
        st.info(
            f"Analisis pendukung: penurunan skor terbesar terjadi pada kelompok **{drops.idxmin()}** "
            f"({drops.min():.2f} poin dibanding kelompok sebelumnya)."
        )

    col_a, col_b = st.columns(2)
    fig_group = px.bar(group_summary, x="delay_group", y="rata_rata_review", color="rata_rata_review",
                       color_continuous_scale="RdYlGn", range_color=[1, 5],
                       text=group_summary["rata_rata_review"].map(lambda v: f"{v:.2f}"),
                       title="Rata-rata skor review per tingkat keterlambatan",
                       labels={"delay_group": "", "rata_rata_review": "Rata-rata skor review"},
                       category_orders={"delay_group": DELAY_LABELS})
    fig_group.update_layout(yaxis_range=[0, 5], coloraxis_showscale=False)
    fig_group.update_traces(textposition="outside")
    col_a.plotly_chart(fig_group)

    sat_pct = (
        pd.crosstab(delay_period["delay_group"], delay_period["satisfaction"], normalize="index") * 100
    ).reindex(index=DELAY_LABELS, columns=SAT_LABELS).dropna(how="all")
    fig_heat = px.imshow(sat_pct, text_auto=".1f", color_continuous_scale="RdYlGn", aspect="auto",
                         title="Klaster keterlambatan vs klaster kepuasan (%)",
                         labels={"x": "Klaster kepuasan", "y": "", "color": "%"})
    col_b.plotly_chart(fig_heat)

    score_dist = (
        pd.crosstab(delay_period["delay_group"], delay_period["review_score"], normalize="index") * 100
    ).reindex(DELAY_LABELS).dropna(how="all")
    score_long = score_dist.reset_index().melt(id_vars="delay_group", var_name="Skor", value_name="Persen")
    score_long["Skor"] = score_long["Skor"].astype(str)
    fig_stack = px.bar(score_long, x="delay_group", y="Persen", color="Skor", barmode="stack",
                       title="Komposisi skor review per tingkat keterlambatan (%)",
                       labels={"delay_group": "", "Persen": "Persentase order (%)"},
                       category_orders={"delay_group": DELAY_LABELS, "Skor": ["1", "2", "3", "4", "5"]},
                       color_discrete_sequence=px.colors.diverging.RdYlGn)
    st.plotly_chart(fig_stack)

    with st.expander("Lihat tabel ringkasan"):
        table = group_summary.copy()
        table["persentase_order"] = table["jumlah_order"] / table["jumlah_order"].sum() * 100
        st.dataframe(
            table.rename(columns={"delay_group": "Tingkat keterlambatan", "jumlah_order": "Jumlah order",
                                  "rata_rata_review": "Rata-rata skor", "persentase_order": "Persentase order (%)"}).round(2),
            hide_index=True,
        )

# ================================================================ TAB 4
with tab4:
    st.subheader("Kesimpulan")
    st.caption("Kesimpulan berdasarkan periode analisis Jan 2017 - Agu 2018 dan tidak berubah mengikuti filter.")
    st.markdown(
        """
**Pertanyaan 1: Tren order, revenue, dan 10 kategori teratas**
- Order tumbuh dari 750 (Januari 2017) menjadi 4.478 (Oktober 2017), lalu memuncak pada November 2017 dengan 7.288 order dan revenue R$ 987.648, bertepatan dengan Black Friday. Desember 2017 turun ke 5.513 order, kemudian sepanjang 2018 stabil di kisaran 6.000-7.000 order per bulan (revenue R$ 839 ribu - R$ 978 ribu), sehingga pertumbuhan mulai mendatar.
- 10 kategori teratas menyumbang 62,5% dari total revenue R$ 13,18 juta. Lima teratas adalah `health_beauty` (9,3%), `watches_gifts` (8,8%), `bed_bath_table` (7,8%), `sports_leisure` (7,2%), dan `computers_accessories` (6,7%). `bed_bath_table` unggul dalam jumlah order, sedangkan `watches_gifts` unggul dalam nilai per item (rata-rata sekitar R$ 199).
- Klaster *Bintang* (20 kategori) menyumbang 54,1% revenue dan klaster *Penggerak volume* (17 kategori) 39,5%, sedangkan *Niche premium* dan *Pasar kecil* hanya 6,4% gabungan. Hanya 18 dari 74 kategori (24,3%) yang dibutuhkan untuk mencapai 80% revenue.
- Promosi perlu diprioritaskan menjelang dan saat November (puncak penjualan) dan difokuskan pada kategori klaster *Bintang* dan *Penggerak volume*.

**Pertanyaan 2: Selisih rata-rata skor review order tepat waktu vs terlambat**
- Order tepat waktu rata-rata mendapat skor 4,29, sedangkan order terlambat 2,57, sehingga selisihnya 1,73 poin. Sebanyak 8,0% order terlambat dari estimasi.
- Skor rata-rata turun dari 4,29 (tepat waktu) menjadi 3,76 (terlambat 1-3 hari, turun 0,53), kemudian anjlok menjadi 2,32 pada keterlambatan 4-7 hari (turun 1,45 poin, penurunan terbesar), dan 1,73 pada keterlambatan lebih dari 7 hari.
- Porsi pelanggan tidak puas (skor 1-2) naik dari 9,2% (tepat waktu) ke 19,1% (1-3 hari), 61,3% (4-7 hari), dan 78,4% (lebih dari 7 hari). Pada kelompok lebih dari 7 hari, 68,8% review memberi bintang 1.
- ketepatan pengiriman layak menjadi prioritas perbaikan karena order terlambat mendapat skor 1,73 poin lebih rendah. Batasi keterlambatan maksimal 3 hari dari estimasi.
        """
    )
    st.subheader("Rekomendasi")
    st.markdown(
        """
1. Siapkan kapasitas logistik dan stok sebelum November (mulai Oktober): gudang, kurir mitra, dan estimasi pengiriman yang realistis.
2. Prioritaskan promosi pada klaster Bintang dan Penggerak volume. Jaga kualitas seller dan stok pada klaster *Bintang*, dan fokus promosi massal serta efisiensi logistik pada klaster *Penggerak volume*.
3. Tetapkan batas toleransi keterlambatan 3 hari dan bangun peringatan dini.** Hubungi pelanggan secara proaktif (notifikasi, voucher) untuk order yang diperkirakan terlambat lebih dari 3 hari.
4. Lanjutkan analisis ke level seller dan wilayah untuk menemukan sumber utama keterlambatan.
        """
    )
