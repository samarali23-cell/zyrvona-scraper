import streamlit as st
import pandas as pd
import re
import requests
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor, as_completed
import streamlit.components.v1 as components

# -------------------------------------------------------
# CONFIGURATION & PAGE SETUP
# -------------------------------------------------------
st.set_page_config(
    page_title="Instagram Profile Finder",
    page_icon="🤖",
    layout="wide"
)

# ------------------ BRAND HEADER ------------------ #
def render_brand_header():
    st.markdown("""
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Roboto:wght@400;500;700&display=swap');

            .brand-card {
                background: linear-gradient(145deg, #0b0b0b, #111);
                border-radius: 20px;
                padding: 30px;
                box-shadow: 0 10px 30px rgba(0,255,136,0.2);
                text-align: center;
                margin-bottom: 25px;
                font-family: 'Roboto', sans-serif;
                transition: 0.3s;
            }
            .brand-card:hover { box-shadow: 0 12px 35px rgba(0,255,136,0.35); }
            .brand-title { color:#00FF88; font-size:3rem; font-weight:700; margin-bottom:5px; }
            .brand-subtitle { color:#aaa; font-size:1.3rem; margin-bottom:10px; }
            .brand-footer { color:#888; font-size:0.9rem; margin-top:8px; }
        </style>
        <div class="brand-card">
            <div class="brand-title">Instagram Profile Finder</div>
            <div class="brand-subtitle">AI-Powered Scraper to Find Instagram Profiles from Websites</div>
            <hr style="border:1px solid #00FF88; width:60%; margin:auto;">
            <div class="brand-footer">
                ⚡ Built by <span style="color:#00FF88; font-weight:bold;">ZYRVONA</span> — AI + Data Science for Growth
            </div>
        </div>
    """, unsafe_allow_html=True)

# ------------------ BACKEND FUNCTIONS ------------------ #
def normalize_url(url: str) -> str:
    url = url.strip()
    if not url.startswith("http"):
        url = "https://" + url
    return url

def extract_instagram_links_from_html(html: str):
    soup = BeautifulSoup(html, "html.parser")
    links = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "instagram.com" in href:
            href = href.split("?")[0]
            links.add(href)
    return list(links)

def is_instagram_profile_live(url: str) -> bool:
    try:
        response = requests.head(url, timeout=5)
        return response.status_code == 200
    except:
        return False

def scrape_instagram_urls(websites):
    results = []
    total = len(websites)
    progress_bar = st.progress(0)
    status_text = st.empty()

    def process_website(site):
        site_url = normalize_url(site)
        try:
            r = requests.get(site_url, timeout=10)
            if r.status_code == 200:
                insta_links = extract_instagram_links_from_html(r.text)
                if insta_links:
                    for link in insta_links:
                        live_status = is_instagram_profile_live(link)
                        status_tag = (
                            "<span style='color:#00FF88;font-weight:bold;'>✅ LIVE</span>"
                            if live_status else
                            "<span style='color:#FF4444;font-weight:bold;'>❌ Not Found</span>"
                        )
                        results.append({
                            "Website": f"<a href='{site_url}' target='_blank'>{site_url}</a>",
                            "Instagram URL": f"<a href='{link}' target='_blank'>{link}</a>",
                            "Raw URL": link,
                            "Status": status_tag
                        })
                else:
                    results.append({
                        "Website": f"<a href='{site_url}' target='_blank'>{site_url}</a>",
                        "Instagram URL": "—",
                        "Raw URL": "",
                        "Status": "<span style='color:orange;'>⚠️ No Instagram links found</span>"
                    })
            else:
                results.append({
                    "Website": f"<a href='{site_url}' target='_blank'>{site_url}</a>",
                    "Instagram URL": "—",
                    "Raw URL": "",
                    "Status": f"<span style='color:orange;'>⚠️ Failed to load ({r.status_code})</span>"
                })
        except Exception as e:
            results.append({
                "Website": f"<a href='{site_url}' target='_blank'>{site_url}</a>",
                "Instagram URL": "—",
                "Raw URL": "",
                "Status": f"<span style='color:red;'>❌ Error: {str(e)}</span>"
            })

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(process_website, site): site for site in websites}
        for i, future in enumerate(as_completed(futures)):
            status_text.markdown(f"🔎 **Processing:** `{futures[future]}`")
            future.result()
            progress_bar.progress((i + 1) / total)

    progress_bar.empty()
    status_text.empty()
    return results

# ------------------ FRONTEND TABLE RENDERING ------------------ #
def render_results_table(results):
    if not results:
        st.warning("No results found.")
        return

    table_html = """
    <style>
        table { width:100%; border-collapse: collapse; font-family: 'Roboto', sans-serif; margin-top:10px; }
        th { background:#111; color:#00FF88; padding:12px; text-align:left; font-size:1rem; position: sticky; top:0; z-index:2; }
        td { padding:12px; border-bottom:1px solid #333; color:#eee; font-size:0.95rem; }
        tr:hover {background: rgba(0,255,136,0.08);}
        tr:nth-child(even) {background: rgba(255,255,255,0.02);}
        .copy-btn { background: linear-gradient(90deg,#00FF88,#00DD77); color:#000; border:none; padding:5px 12px; border-radius:8px; cursor:pointer; font-size:0.8rem; transition:0.2s; }
        .copy-btn:hover { background: linear-gradient(90deg,#00DD77,#00FF88); }
    </style>
    <script>
    function copyToClipboard(text) {
        navigator.clipboard.writeText(text).then(() => {
            const toast = document.createElement("div");
            toast.innerText = "✅ Copied to clipboard!";
            toast.style.cssText = "position:fixed;bottom:20px;right:20px;background:#00FF88;color:#000;padding:10px 15px;border-radius:10px;box-shadow:0 4px 15px rgba(0,0,0,0.3);z-index:9999;font-weight:bold;";
            document.body.appendChild(toast);
            setTimeout(() => toast.remove(), 1500);
        });
    }
    </script>
    <table>
        <thead><tr><th>Website</th><th>Instagram URL</th><th>Status</th></tr></thead>
        <tbody>
    """

    for row in results:
        copy_button = f"<button class='copy-btn' onclick=\"copyToClipboard('{row['Raw URL']}')\">📋 Copy</button>" if row['Raw URL'] else ""
        table_html += f"<tr><td>{row['Website']}</td><td>{row['Instagram URL']} {copy_button}</td><td>{row['Status']}</td></tr>"

    table_html += "</tbody></table>"

    # Render using components.html for full HTML+JS support
    components.html(table_html, height=600, scrolling=True)

    # Summary section
    total_sites = len(results)
    found_links = len([r for r in results if r["Raw URL"]])
    live_links = len([r for r in results if "✅" in r["Status"]])
    st.markdown(f"""
        <div style="margin-top:20px; padding:20px; background: linear-gradient(135deg, #0b0b0b, #111); border-radius:16px; text-align:center; box-shadow: 0 6px 25px rgba(0,255,136,0.15);">
            <h4 style="color:#00FF88; margin:0;">📊 Summary</h4>
            <p style="color:#ccc; font-size:1rem;">
                Websites Scanned: <b>{total_sites}</b> | Instagram Links Found: <b>{found_links}</b> | Live Profiles: <b>{live_links}</b>
            </p>
        </div>
    """, unsafe_allow_html=True)

    # Download all links
    all_links = "\n".join([r["Raw URL"] for r in results if r["Raw URL"]])
    if all_links:
        st.download_button("📋 Copy All Instagram Links (TXT)", data=all_links, file_name="instagram_links.txt", mime="text/plain")

    # Download full CSV
    df = pd.DataFrame(results).drop(columns=["Raw URL"])
    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button("📥 Download Full Report (CSV)", data=csv, file_name="instagram_scraper_results.csv", mime="text/csv")

# ------------------ MAIN APP ------------------ #
render_brand_header()

with st.expander("📖 How It Works", expanded=True):
    st.markdown("""
        **Steps:**  
        1️⃣ Paste websites below (one per line, comma, or space-separated).  
        2️⃣ Click **Start Scraping**.  
        3️⃣ Copy links individually, or download a full CSV report.  
    """, unsafe_allow_html=True)

user_input = st.text_area("🌐 Paste websites below:", height=150, placeholder="example.com\nbrand.com\nhttps://store.com")

if st.button("🚀 Start Scraping", use_container_width=True):
    if not user_input.strip():
        st.error("⚠️ Please enter at least one website.")
    else:
        websites = list(dict.fromkeys(re.split(r"[,\s]+", user_input.strip())))  # remove duplicates
        st.info(f"🔄 Scanning {len(websites)} website(s)...")
        results = scrape_instagram_urls(websites)
        st.success("✅ Scraping completed successfully!")
        render_results_table(results)

st.caption("⚡ Built by ZYRVONA — Where AI Meets Data Science")
