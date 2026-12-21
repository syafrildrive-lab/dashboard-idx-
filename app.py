import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

import pandas as pd
import pytz
import streamlit as st
import streamlit.components.v1 as components
import yfinance as yf
import google.generativeai as genai

st.set_page_config(page_title="Screener Saham Pro", layout="wide", initial_sidebar_state="expanded")

daftar_lq45 = [
    "ACES.JK", "ADRO.JK", "AKRA.JK", "AMMN.JK", "AMRT.JK", "ANTM.JK", "ARTO.JK",
    "ASII.JK", "BBCA.JK", "BBNI.JK", "BBRI.JK", "BBTN.JK", "BMRI.JK", "BRIS.JK",
    "BRPT.JK", "CPIN.JK", "EMTK.JK", "ESSA.JK", "EXCL.JK", "GGRM.JK", "GOTO.JK",
    "HRUM.JK", "ICBP.JK", "INCO.JK", "INDF.JK", "INKP.JK", "INTP.JK", "ITMG.JK",
    "KLBF.JK", "MAPI.JK", "MBMA.JK", "MDKA.JK", "MEDC.JK", "MTEL.JK", "PGAS.JK",
    "PGEO.JK", "PTBA.JK", "SIDO.JK", "SMGR.JK", "SRTG.JK", "TLKM.JK", "TOWR.JK",
    "UNTR.JK", "UNVR.JK",
]

st.markdown("""
<style>
    .card-blue { background-color: #4e73df; color: white; padding: 20px; border-radius: 10px; }
    .card-green { background-color: #1cc88a; color: white; padding: 20px; border-radius: 10px; }
    .card-yellow { background-color: #f6c23e; color: black; padding: 20px; border-radius: 10px; }
    .card-red { background-color: #e74a3b; color: white; padding: 20px; border-radius: 10px; }
    .card-title { font-size: 14px; font-weight: bold; margin-bottom: 5px; opacity: 0.9; }
    .card-value { font-size: 28px; font-weight: bold; margin: 0; }
    .card-delta { font-size: 14px; margin-top: 5px; }
    .sector-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 15px; margin-top: 15px; }
    .sector-card { background-color: #1e1e1e; color: white; padding: 15px; border-radius: 10px; border: 1px solid #333; }
    .sector-icon { font-size: 32px; text-align: center; }
    .sector-name { font-size: 11px; font-weight: bold; color: #b3b3b3; text-transform: uppercase; letter-spacing: 1px; text-align: center; }
    .sector-perf { font-size: 16px; font-weight: bold; margin-top: 5px; text-align: center; }
    .sector-pred { font-size: 10px; font-weight: bold; margin-top: 10px; color: #4e73df; text-align: center; }
    .text-green { color: #1cc88a; }
    .text-red { color: #e74a3b; }
</style>
""", unsafe_allow_html=True)

def create_card(title, value, delta, color_class):
    return f'<div class="{color_class}"><div class="card-title">{title}</div><div class="card-value">{value}</div><div class="card-delta">{delta}</div></div>'

def tick_size(harga):
    if harga < 200: return 1
    if harga < 500: return 2
    if harga < 2000: return 5
    if harga < 5000: return 10
    return 25

def bulat_tick(harga):
    t = tick_size(harga)
    return max(t, round(harga / t) * t)

@st.cache_data(ttl=300, show_spinner=False)
def ambil_batch(tickers, period="3mo"):
    hasil = {}
    tickers = tuple(tickers)
    try:
        data = yf.download(list(tickers), period=period, group_by="ticker",
                           threads=True, progress=False, auto_adjust=False)
    except Exception:
        return hasil
    if data is None or len(data) == 0:
        return hasil
    for tk in tickers:
        try:
            if len(tickers) > 1:
                df = data[tk].dropna(subset=["Close"])
            else:
                df = data.dropna(subset=["Close"])
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
            if len(df) > 0:
                hasil[tk] = df
        except Exception:
            continue
    return hasil

def hitung_indikator(df):
    if df is None or len(df) < 30:
        return None
    d = df.copy()
    d["MA20"] = d["Close"].rolling(20).mean()
    d["VolAvg20"] = d["Volume"].shift(1).rolling(20).mean()
    delta = d["Close"].diff()
    up = delta.clip(lower=0).ewm(com=13, adjust=False).mean()
    down = (-delta.clip(upper=0)).ewm(com=13, adjust=False).mean()
    rs = up / down.replace(0, float("nan"))
    d["RSI"] = (100 - (100 / (1 + rs))).fillna(100)
    arah = delta.apply(lambda x: 1 if x > 0 else (-1 if x < 0 else 0))
    d["OBV"] = (arah * d["Volume"]).cumsum()
    d["OBV_MA20"] = d["OBV"].rolling(20).mean()
    tr = pd.concat([d["High"] - d["Low"],
                    (d["High"] - d["Close"].shift()).abs(),
                    (d["Low"] - d["Close"].shift()).abs()], axis=1).max(axis=1)
    d["ATR14"] = tr.rolling(14).mean()
    hc = float(d["Close"].iloc[-1]); prev = float(d["Close"].iloc[-2])
    vol = float(d["Volume"].iloc[-1]); vol_avg = float(d["VolAvg20"].iloc[-1])
    return {
        "harga": hc, "chg": (hc - prev) / prev * 100 if prev else 0,
        "ma20": float(d["MA20"].iloc[-1]),
        "rsi": float(d["RSI"].iloc[-1]),
        "vol": vol, "vol_avg": vol_avg,
        "vr": vol / vol_avg if vol_avg else 0,
        "obv_naik": bool(d["OBV"].iloc[-1] > d["OBV_MA20"].iloc[-1]),
        "atr": float(d["ATR14"].iloc[-1]),
        "support20": float(d["Low"].tail(20).min()),
        "resist20": float(d["High"].tail(20).max()),
        "low5": float(d["Low"].tail(5).min()),
        "high5": float(d["High"].tail(5).max()),
        "tanggal": str(d.index[-1].date()),
    }

def widget_tv(symbol, height=500, tema="dark"):
    cid = "tv_" + re.sub(r"[^A-Za-z0-9]", "_", symbol)
    components.html(f"""
    <div id="{cid}"></div>
    <script src="https://s3.tradingview.com/tv.js"></script>
    <script>
    new (window['Trading' + 'View']).widget({{"width":"100%","height":{height},"symbol":"{symbol}",
      "interval":"D","timezone":"Asia/Jakarta","theme":"{tema}","style":"1","locale":"id",
      "allow_symbol_change":true,"save_image":false,"container_id":"{cid}",
      "studies":["Volume@tv-basicstudies","MASimple@tv-basicstudies"]}});
    </script>""", height=height)

tz = pytz.timezone("Asia/Jakarta")
sekarang = datetime.now(tz)
hari_ini, jam, menit = sekarang.weekday(), sekarang.hour, sekarang.minute
total_menit = jam * 60 + menit

with st.sidebar:
    if os.path.exists("profil.jpg"):
        st.image("profil.jpg", width=150)
    st.title("Dysania")
    st.markdown("---")
    st.subheader("🔑 Kunci Akses Otak")
    api_key_dysania = None
    try:
        api_key_dysania = st.secrets.get("GEMINI_API_KEY", None)
    except Exception:
        api_key_dysania = None
    if api_key_dysania:
        genai.configure(api_key=api_key_dysania)
        st.success("🧠 Otak Dysania Aktif! (Mode Flash)")
    else:
        st.error("⚠️ API Key tidak ditemukan di brankas Secrets.")
    st.markdown("---")
    st.subheader("🕒 Waktu Sistem (WIB)")
    st.write(f"**{sekarang.strftime('%A, %H:%M')}**")
    if st.button("🔄 Update Waktu", use_container_width=True):
        st.rerun()
    st.markdown("---")
    if hari_ini in (5, 6) or (hari_ini == 4 and total_menit >= 15 * 60 + 45):
        status_waktu, saran_aksi = "🟢 WAKTU EMAS (PERSIAPAN SENIN)", "Bursa tutup. Lakukan scan untuk mencari kandidat Fast Swing."
    elif hari_ini == 0 and 9 <= jam <= 11:
        status_waktu, saran_aksi = "🔵 WAKTU ENTRY (SENIN PAGI)", "Waktu eksekusi! Antre beli di area Ideal dan pasang Auto-Sell."
    elif hari_ini == 4 and total_menit < 15 * 60:
        status_waktu, saran_aksi = "🟠 HARI JUMAT (CLEARING)", "Evaluasi portofolio. Jual saham yang mandek agar cash aman."
    elif hari_ini < 4 and jam >= 16:
        status_waktu, saran_aksi = "🟡 EVALUASI HARIAN", "Bursa tutup. Pantau apakah harga hari ini menyentuh target TP."
    elif hari_ini < 5 and 9 <= jam < 16:
        status_waktu, saran_aksi = "🔴 BURSA BERJALAN", "Pasar aktif. Biarkan Auto-Order yang bekerja."
    else:
        status_waktu, saran_aksi = "⚪ BURSA BELUM BUKA", "Siapkan watchlist dan antrean sebelum jam 09:00."
    st.info(f"**Status:** {status_waktu}\n\n**Aksi:** {saran_aksi}")

st.title("📊 Dashboard Kondisi Pasar & Analisa")
st.write("Sistem Top-Down Analysis: arah IHSG berdasarkan sentimen Global dan Teknikal. Skor di bawah ini aturan sederhana, bukan prediksi teruji.")
st.caption("Bukan ajakan jual/beli, Cuma kasih kompas, kamu yang tentukan arahnya. DYOR!")
st.markdown("<br>", unsafe_allow_html=True)

makro = ambil_batch(("^JKSE", "^DJI", "IDR=X", "GC=F"), period="2mo")

def persen_harian(df):
    c = df["Close"].dropna()
    return float(c.iloc[-1]), float((c.iloc[-1] - c.iloc[-2]) / c.iloc[-2] * 100)

if len(makro) == 4:
    ihsg, p_ihsg = persen_harian(makro["^JKSE"])
    dji, p_dji = persen_harian(makro["^DJI"])
    idr, p_idr = persen_harian(makro["IDR=X"])
    gold, p_gold = persen_harian(makro["GC=F"])
    ma20_ihsg = float(makro["^JKSE"]["Close"].rolling(20).mean().iloc[-1])
    skor_dji = 1 if p_dji > 0 else -1
    skor_idr = 1 if p_idr < 0 else -1
    skor_tren = 1 if ihsg > ma20_ihsg else -1
    total_skor = skor_dji + skor_idr + skor_tren
    if hari_ini in (5, 6) or (hari_ini == 4 and jam >= 16):
        target = "SENIN DEPAN"
    elif jam >= 16:
        target = "BESOK"
    else:
        target = "HARI INI"
    c1, c2, c3, c4 = st.columns(4)
    c1.markdown(create_card("IHSG (Jakarta)", f"{ihsg:,.2f}", f"{'▲' if p_ihsg > 0 else '▼'} {p_ihsg:.2f}%", "card-blue"), unsafe_allow_html=True)
    c2.markdown(create_card("Dow Jones (AS)", f"{dji:,.0f}", f"{'▲' if p_dji > 0 else '▼'} {p_dji:.2f}%", "card-green"), unsafe_allow_html=True)
    c3.markdown(create_card("USD/IDR (Kurs)", f"Rp {idr:,.0f}", f"{'▲' if p_idr > 0 else '▼'} {p_idr:.2f}%", "card-yellow"), unsafe_allow_html=True)
    c4.markdown(create_card("Emas Global", f"${gold:,.1f}", f"{'▲' if p_gold > 0 else '▼'} {p_gold:.2f}%", "card-red"), unsafe_allow_html=True)
    st.markdown("<br>", unsafe_allow_html=True)
    alasan = (f"**Pembentuk skor {target.title()}** (skor {total_skor:+d} dari 3):\n"
              f"- Dow Jones: {p_dji:+.2f}% {'🟢' if skor_dji > 0 else '🔴'}\n"
              f"- Rupiah: {'menguat' if skor_idr > 0 else 'melemah'} {abs(p_idr):.2f}% {'🟢' if skor_idr > 0 else '🔴'}\n"
              f"- IHSG vs MA20 ({ma20_ihsg:,.0f}): {'di atas 🟢' if skor_tren > 0 else 'di bawah 🔴'}")
    if total_skor >= 2:
        st.success(f"🚀 **SKOR {target}: CENDERUNG MENGUAT**\n\n{alasan}")
    elif total_skor <= -2:
        st.error(f"⚠️ **SKOR {target}: CENDERUNG MELEMAH**\n\n{alasan}")
    else:
        st.warning(f"⚖️ **SKOR {target}: CAMPURAN / SIDEWAYS**\n\n{alasan}")
    st.subheader("📈 Chart Interaktif")
    widget_tv("IDX:COMPOSITE", height=550)
else:
    st.error("Gagal menarik data Makro. Coba refresh beberapa menit lagi.")

st.markdown("---")
st.subheader("📰 Radar Berita Spesifik (IHSG & LQ45)")

@st.cache_data(ttl=900, show_spinner=False)
def ambil_berita(kata_kunci):
    pola = re.compile(r"\b(" + "|".join(map(re.escape, kata_kunci)) + r")\b")
    req = urllib.request.Request("https://www.cnbcindonesia.com/market/rss",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        root = ET.fromstring(resp.read())
    hasil = []
    for item in root.findall(".//item"):
        judul = item.findtext("title", "")
        if pola.search(judul.upper()):
            hasil.append((judul, item.findtext("link", ""), item.findtext("pubDate", "").replace(" +0700", "")))
        if len(hasil) >= 10:
            break
    return hasil

try:
    berita = ambil_berita(tuple(["IHSG", "LQ45"] + [k.replace(".JK", "") for k in daftar_lq45]))
    if berita:
        for judul, link, waktu in berita:
            st.markdown(f"🔹 **[{judul}]({link})**\n*{waktu}*")
    else:
        st.info("Belum ada berita yang menyebut IHSG atau kode saham pantauan di judulnya.")
except Exception as e:
    st.error(f"Gagal menyedot berita: {e}")

st.markdown("---")
st.subheader("🔍 Cari Saham & Analisa AI Dysania")
st.write("Indikator dihitung dari data pasar. OBV ditampilkan apa adanya: itu volume kumulatif bertanda, bukan data broker/bandar.")

col_search, col_btn = st.columns([3, 1])
with col_search:
    ticker_input = st.text_input("Ketik Kode Saham:", placeholder="Maksimal 4 Huruf, misal: BBCA").strip().upper()
with col_btn:
    st.write(""); st.write("")
    btn_search = st.button("Bedah Saham Ini", use_container_width=True)

if btn_search and ticker_input:
    kode = ticker_input.replace(".JK", "")
    with st.spinner(f"Mengunduh data {kode}..."):
        data = ambil_batch((kode + ".JK",), period="3mo")
    ind = hitung_indikator(data.get(kode + ".JK"))
    if not ind:
        st.error("Data saham tidak ditemukan / kurang dari 30 hari. Pastikan kodenya benar.")
    else:
        trend = "🟢 UPTREND" if ind["harga"] > ind["ma20"] else "🔴 DOWNTREND"
        obv_txt = "OBV di atas MA20-nya" if ind["obv_naik"] else "OBV di bawah MA20-nya"
        rsi_txt = "🔥 Overbought" if ind["rsi"] > 70 else ("❄️ Oversold" if ind["rsi"] < 30 else "✅ Normal")
        st.markdown(f"### 🩺 Parameter Kuantitatif: **{kode}** (data {ind['tanggal']})")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Tren (MA20)", trend, f"Rp {ind['harga']:,.0f} ({ind['chg']:+.2f}%)")
        c2.metric("OBV", "📈 Naik" if ind["obv_naik"] else "📉 Turun", obv_txt, delta_color="off")
        c3.metric("Volume vs Rata2 20H", f"{ind['vr']:.2f}x", f"{ind['vol']:,.0f} vs {ind['vol_avg']:,.0f}", delta_color="off")
        c4.metric("RSI", f"{ind['rsi']:.1f}", rsi_txt, delta_color="off")
        st.caption(f"MA20 Rp {ind['ma20']:,.0f} | Support 20H Rp {ind['support20']:,.0f} | "
                   f"Resistance 20H Rp {ind['resist20']:,.0f} | ATR14 Rp {ind['atr']:,.0f}")
        st.markdown("### 🧠 Analisis AI Dysania")
        if api_key_dysania:
            prompt = f"""Anda adalah 'Dysania', asisten trader saham Indonesia yang dingin, objektif, taktis.
Data penutupan terakhir saham {kode} (tanggal {ind['tanggal']}):
- Harga: Rp {ind['harga']:,.0f} ({ind['chg']:+.2f}% hari ini)
- MA20: Rp {ind['ma20']:,.0f} (status {trend})
- Volume: {ind['vol']:,.0f}, rata-rata 20 hari sebelumnya {ind['vol_avg']:,.0f}, rasio {ind['vr']:.2f}x
- OBV: {obv_txt} (ini volume kumulatif bertanda, BUKAN data broker/bandar)
- RSI: {ind['rsi']:.1f} ({rsi_txt})
- Support 20 hari: Rp {ind['support20']:,.0f}, Resistance 20 hari: Rp {ind['resist20']:,.0f}
- Low 5 hari: Rp {ind['low5']:,.0f}, High 5 hari: Rp {ind['high5']:,.0f}, ATR14: Rp {ind['atr']:,.0f}

Tugas:
1. Sintesiskan angka di atas jadi cerita pergerakan. Sebut angkanya kalau relevan, jangan cuma label.
2. Nilai sinkron/tidak: harga vs volume vs OBV. Sebut kemungkinan bull trap / akumulasi diam-diam HANYA sebagai dugaan dari OBV, tegaskan ini bukan data bandar.
3. Beri SOP tegas: antre beli / hold / pantau / jauhi. Kalau menyebut area harga, HANYA pakai angka dari data di atas (MA20, support, resistance, low/high 5 hari). DILARANG mengarang harga, target, atau berita yang tidak ada di data.
Format: paragraf enak dibaca, bold untuk penekanan, kejam terhadap risiko."""
            with st.spinner("Dysania meracik strategi..."):
                hasil_ai = None
                for nama_model in ("gemini-2.5-flash", "gemini-1.5-flash"):
                    try:
                        model = genai.GenerativeModel(nama_model)
                        hasil_ai = model.generate_content(prompt).text
                        break
                    except Exception as e:
                        hasil_ai = f"Gagal memanggil AI ({nama_model}). Error: {e}"
                st.info(hasil_ai)
        else:
            st.warning("⚠️ Otak Dysania tertidur. Isi GEMINI_API_KEY di Secrets Streamlit.")
        widget_tv(f"IDX:{kode}", height=500, tema="light")

st.markdown("---")
st.subheader("⚙️ Mesin Screener Fast Swing")

if st.button("▶️ Mulai Pemindaian Fast Swing LQ45", use_container_width=True, type="primary"):
    with st.spinner(f"Memindai {len(daftar_lq45)} saham sekali batch..."):
        semua = ambil_batch(tuple(daftar_lq45), period="3mo")
    baris = []
    for kode_jk in daftar_lq45:
        ind = hitung_indikator(semua.get(kode_jk))
        if not ind:
            continue
        harga, ma20 = ind["harga"], ind["ma20"]
        rsi_txt = f"{'🔥' if ind['rsi'] > 70 else '❄️' if ind['rsi'] < 30 else '✅'} {ind['rsi']:.0f}"
        area = sl_txt = tp1_txt = tp2_txt = tp3_txt = "-"
        risk = "-"
        if harga > ma20 and ind["vr"] >= 1.0:
            sinyal = "🔥 BUY (MINGGUAN)"
            entry_hi = min(harga, ma20 * 1.02)
            entry_lo = min(ma20, entry_hi)
            sl = min(ind["low5"], entry_hi - ind["atr"])
            sl = max(sl, entry_hi * 0.93)
            sl = bulat_tick(min(sl, entry_hi - tick_size(entry_hi)))
            risiko = entry_hi - sl
            tp1 = bulat_tick(max(ind["high5"], entry_hi + risiko))
            tp2 = bulat_tick(max(ind["resist20"], tp1 + risiko * 0.5))
            tp3 = bulat_tick(tp2 + risiko * 0.5)
            persen_sl = (sl - entry_hi) / entry_hi * 100
            risk = "🟢 Low" if abs(persen_sl) <= 3 else "🟡 Med" if abs(persen_sl) <= 5 else "🔴 High"
            area = f"Rp {bulat_tick(entry_lo):,} - Rp {bulat_tick(entry_hi):,}"
            sl_txt = f"Rp {sl:,} ({persen_sl:.2f}%)"
            tp1_txt = f"Rp {tp1:,} (+{(tp1-entry_hi)/entry_hi*100:.2f}%)"
            tp2_txt = f"Rp {tp2:,} (+{(tp2-entry_hi)/entry_hi*100:.2f}%)"
            tp3_txt = f"Rp {tp3:,} (+{(tp3-entry_hi)/entry_hi*100:.2f}%)"
        elif harga > ma20:
            sinyal = "👀 WATCH (uptrend, volume sepi)"
        else:
            sinyal = "⚠️ DOWNTREND"
        baris.append({
            "Kode Saham": kode_jk.replace(".JK", ""), "Sinyal": sinyal,
            "Harga": harga, "Chg%": round(ind["chg"], 2), "VR": round(ind["vr"], 2),
            "RSI": rsi_txt, "OBV": "📈" if ind["obv_naik"] else "📉",
            "Risiko": risk, "Area Beli": area, "SL": sl_txt,
            "TP1": tp1_txt, "TP2": tp2_txt, "TP3": tp3_txt,
        })
    if baris:
        df = pd.DataFrame(baris)
        df_buy = df[df["Sinyal"] == "🔥 BUY (MINGGUAN)"].sort_values("VR", ascending=False)
        st.subheader("🎯 Trading Plan (Fast Swing)")
        if not df_buy.empty:
            st.dataframe(df_buy.reset_index(drop=True), use_container_width=True)
            st.info("💡 BUY tapi RSI 🔥 Overbought (>70): pertimbangkan tunda, jangan kejar harga.")
            st.markdown("### 📰 Shortcut Sentimen & Berita")
            kode_buy = list(df_buy["Kode Saham"])
            for i in range(0, len(kode_buy), 4):
                cols = st.columns(4)
                for col, nama in zip(cols, kode_buy[i:i+4]):
                    col.markdown(f"**{nama}** | [Berita](https://www.google.com/search?q=saham+{nama}+berita&tbm=nws) | [Chart](https://stockbit.com/symbol/{nama})")
        else:
            st.warning("Tidak ada emiten yang memenuhi kriteria BUY saat ini.")
        with st.expander(f"Lihat Status Seluruh {len(df)} Saham Pantauan"):
            st.dataframe(df.sort_values("VR", ascending=False).reset_index(drop=True), use_container_width=True)
    else:
        st.error("Semua data gagal ditarik. Coba lagi nanti.")

st.markdown("---")
st.subheader("🧭 Compass Sektor")
st.write("Rata-rata saham proxy tiap sektor. Persen harian dan 5 hari sama-sama rata-rata, bukan saham terakhir.")

sektor_data = {
    "TECHNOLOGY": ("💻", ["GOTO.JK", "EMTK.JK", "ARTO.JK"]),
    "ENERGY": ("🔥", ["MEDC.JK", "ADRO.JK", "PTBA.JK", "AKRA.JK"]),
    "BASIC-IND": ("🏗️", ["ANTM.JK", "INCO.JK", "MDKA.JK", "BRPT.JK"]),
    "INFRASTRUC": ("📡", ["TLKM.JK", "TOWR.JK", "EXCL.JK"]),
    "FINANCE": ("🏦", ["BBCA.JK", "BBRI.JK", "BMRI.JK", "BBNI.JK"]),
    "TRANSPORT": ("✈️", ["SMDR.JK", "ASSA.JK", "BLUE.JK"]),
    "INDUSTRIAL": ("🏭", ["UNTR.JK", "ASII.JK"]),
    "HEALTH": ("🏥", ["KLBF.JK", "MIKA.JK", "HEAL.JK"]),
    "PROPERTY": ("🏠", ["BSDE.JK", "PWON.JK", "CTRA.JK"]),
    "CYCLICAL": ("🛒", ["MAPI.JK", "ACES.JK", "ERAA.JK"]),
    "NON-CYCLICAL": ("🧴", ["UNVR.JK", "ICBP.JK", "INDF.JK", "AALI.JK"]),
}

if st.button("🧭 Hitung Compass Sektor", use_container_width=True):
    st.session_state["sektor_jalan"] = True

if st.session_state.get("sektor_jalan"):
    semua_proxy = tuple(sorted({t for _, lst in sektor_data.values() for t in lst}))
    with st.spinner("Memindai arus sektoral sekali batch..."):
        data_proxy = ambil_batch(semua_proxy, period="1mo")
    grid = '<div class="sector-grid">'
    for nama, (ikon, proxies) in sektor_data.items():
        harian, lima = [], []
        for tk in proxies:
            df = data_proxy.get(tk)
            if df is not None and len(df) >= 6:
                c = df["Close"]
                harian.append((c.iloc[-1] - c.iloc[-2]) / c.iloc[-2] * 100)
                lima.append((c.iloc[-1] - c.iloc[-6]) / c.iloc[-6] * 100)
        if not harian:
            continue
        avg_h = sum(harian) / len(harian)
        avg_5 = sum(lima) / len(lima)
        potensi = "Tinggi 🔥" if avg_5 >= 2 else "Rendah 🛡️" if avg_5 <= -1 else "Sedang ⚖️"
        warna = "text-green" if avg_h > 0 else "text-red"
        grid += (f'<div class="sector-card"><div class="sector-icon">{ikon}</div>'
                 f'<div class="sector-name">{nama}</div>'
                 f'<div class="sector-perf {warna}">{avg_h:+.2f}%</div>'
                 f'<div class="sector-pred">5 HARI: {avg_5:+.2f}% | POTENSI: {potensi}</div></div>')
    grid += "</div>"
    st.markdown(grid, unsafe_allow_html=True)
