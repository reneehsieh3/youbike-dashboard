"""YouBike 區域移動估計儀表板（主程式）

執行：python -m streamlit run app.py
三個頁面放在 pages/，由下面的 st.navigation 決定順序、名稱與圖示。
"""
import streamlit as st

st.set_page_config(page_title="YouBike 區域移動估計儀表板", page_icon="🚲", layout="wide")

pg = st.navigation([
    st.Page("pages/1_站點與接駁現況.py", title="站點與接駁現況", icon="🚲", default=True),
    st.Page("pages/2_區域移動.py", title="區域移動", icon="🔀"),
    st.Page("pages/3_預測模型分析.py", title="預測模型分析", icon="📈"),
])
pg.run()
