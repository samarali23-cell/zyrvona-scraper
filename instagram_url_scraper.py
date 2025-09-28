#!/usr/bin/env python3
"""
robust_instagram_scraper.py — ultimate Instagram URL scraper (Upgraded)

Features:
 - Playwright for dynamic pages (headless/headful) with retries and scrolls
 - Requests + BeautifulSoup fallback for static pages
 - OCR extraction from images/SVGs (Tesseract required)
 - Extracts from anchors, images, SVGs, meta tags, JSON-LD, inline JS, iframes
 - Deduplicate, canonicalize, and filter only profile links (no reels/tags)
 - **NEW:** Live verification (removes dead/broken Instagram links)
 - Saves CSV and TXT output
 - Optional debug HTML saving for troubleshooting
"""

from __future__ import annotations
import re
import time
import csv
import json
import argparse
from pathlib import Path
from typing import List, Set, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from PIL import Image
import pytesseract
from io import BytesIO

# Playwright import wrapped
PLAYWRIGHT_AVAILABLE = True
try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
except Exception:
    PLAYWRIGHT_AVAILABLE = False

# ---------------- CONFIG ----------------
DEFAULT_TIMEOUT_MS = 20000
RETRY_TIMEOUT_MS = 40000
NAV_WAIT = "networkidle"
SCROLL_REPEATS = 8
SCROLL_PAUSE = 0.5
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/140.0.7339.128 Safari/537.36")
OUTPUT_CSV = "instagram_results.csv"
OUTPUT_TXT = "instagram_results.txt"
DEBUG_DIR = "debug_htmls"

INSTAGRAM_PERMISSIVE = re.compile(r"(?:https?:)?//(?:www\.)?instagram\.com/[A-Za-z0-9._/-]{1,60}", re.I)
PROFILE_CANDIDATE_RE = re.compile(r"instagram\.com/([A-Za-z0-9._]{1,30})", re.I)
PROFILE_PATH_BLACKLIST = set(("p", "reel", "reels", "tags", "explore", "tv", "stories", "oauth", "developer"))

CONSENT_SELECTORS = [
    "button:has-text('Accept')",
    "button:has-text('I Accept')",
    "button:has-text('Agree')",
    "button:has-text('I Agree')",
    "button:has-text('Allow')",
    "button:has-text('Continue')",
    "button:has-text('Close')",
    "button:has-text('Got it')",
    "button[aria-label*='close']",
    "button[class*=cookie]",
    "button[id*=cookie]",
    "button[class*=accept]",
]

# ---------------- Helpers ----------------
def normalize_token_list(lines: List[str]) -> List[str]:
    raw = " ".join(lines).replace(",", " ")
    tokens = [t.strip() for t in raw.split() if t.strip()]
    return tokens

def build_variants(token: str) -> List[str]:
    t = token.strip().rstrip("/")
    stripped = re.sub(r"^https?://", "", t, flags=re.I).lstrip("www.")
    variants = [f"https://{stripped}/", f"https://www.{stripped}/", f"http://{stripped}/", f"http://www.{stripped}/"]
    if token.lower().startswith("http"):
        variants.insert(0, token if token.endswith("/") else token + "/")
    return variants

def canonical_profile(href: str) -> Optional[str]:
    if not href:
        return None
    href = href.strip()
    if href.startswith("//"):
        href = "https:" + href
    if not href.startswith("http"):
        href = "https://" + href
    href = href.split("?")[0].split("#")[0].rstrip("/")
    m = PROFILE_CANDIDATE_RE.search(href)
    if m:
        username = m.group(1).strip("._")
        if not (1 <= len(username) <= 30):
            return None
        first = username.split("/", 1)[0].lower()
        if first in PROFILE_PATH_BLACKLIST:
            return None
        return f"https://www.instagram.com/{username}/"
    return None

def looks_like_profile(href: str) -> bool:
    try:
        return bool(canonical_profile(href))
    except Exception:
        return False

def clean_and_filter_profiles(urls: List[str]) -> List[str]:
    out = []
    for u in urls:
        if not u:
            continue
        u = u.split("?")[0].split("#")[0].rstrip("/")
        if re.search(r"/(p|reel|reels|tv|stories)/", u, re.I):
            continue
        can = canonical_profile(u)
        if can and can not in out:
            out.append(can)
    return out

def save_debug_html(token: str, html: str) -> Optional[str]:
    try:
        Path(DEBUG_DIR).mkdir(parents=True, exist_ok=True)
        safe = re.sub(r'[^A-Za-z0-9._-]', '_', token)[:120]
        path = Path(DEBUG_DIR) / f"{safe}.html"
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        return str(path)
    except Exception:
        return None

# ---------------- OCR Extraction ----------------
def extract_instagram_from_image(url: str, verbose: bool = False) -> List[str]:
    results = []
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=10)
        if r.status_code == 200:
            img = Image.open(BytesIO(r.content))
            text = pytesseract.image_to_string(img)
            for m in INSTAGRAM_PERMISSIVE.findall(text):
                v = m
                if v.startswith("//"):
                    v = "https:" + v
                results.append(v.split("?")[0].rstrip("/"))
            if verbose and results:
                print(f"   • OCR found {len(results)} candidate(s) in image: {url}")
    except Exception:
        pass
    return results

# ---------------- HTML Extraction ----------------
def extract_from_soup(soup: BeautifulSoup, base_url: str = "", verbose: bool = False) -> List[str]:
    found: List[str] = []
    for a in soup.select("a[href]"):
        href = a.get("href") or ""
        if href.startswith("//"):
            href = "https:" + href
        if href.startswith("/"):
            href = urljoin(base_url, href)
        if "instagram.com" in href:
            found.append(href.split("?")[0].rstrip("/"))
    for tag in soup.find_all(["meta", "link"]):
        for attr in ("content", "href", "value"):
            v = tag.get(attr)
            if v and "instagram.com" in v:
                if v.startswith("//"):
                    v = "https:" + v
                if v.startswith("/"):
                    v = urljoin(base_url, v)
                found.append(v.split("?")[0].rstrip("/"))
    for img in soup.find_all("img"):
        src = img.get("src") or ""
        if src:
            found.extend(extract_instagram_from_image(urljoin(base_url, src), verbose))
    for s in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            txt = s.string or ""
            if not txt.strip():
                continue
            data = json.loads(txt)
            def walk(x):
                if isinstance(x, dict):
                    for k, v in x.items():
                        if k in ("sameAs", "url"):
                            if isinstance(v, list):
                                for it in v:
                                    if "instagram.com" in it:
                                        found.append(it.split("?")[0].rstrip("/"))
                            elif isinstance(v, str) and "instagram.com" in v:
                                found.append(v.split("?")[0].rstrip("/"))
                        else:
                            walk(v)
                elif isinstance(x, list):
                    for it in x:
                        walk(it)
            walk(data)
        except Exception:
            pass
    html = str(soup)
    for m in INSTAGRAM_PERMISSIVE.findall(html):
        v = m
        if v.startswith("//"):
            v = "https:" + v
        found.append(v.split("?")[0].rstrip("/"))
    for ifr in soup.find_all("iframe"):
        try:
            src = ifr.get("src") or ""
            if src.startswith("//"):
                src = "https:" + src
            if src.startswith("/"):
                src = urljoin(base_url, src)
            r = requests.get(src, headers={"User-Agent": USER_AGENT}, timeout=10)
            if r.status_code == 200:
                soup_ifr = BeautifulSoup(r.text, "lxml")
                found.extend(extract_from_soup(soup_ifr, src, verbose))
        except Exception:
            pass
    return clean_and_filter_profiles(found)

# ---------------- Playwright Extraction ----------------
def attempt_playwright_extract(page, base_url: str, verbose: bool = False) -> List[str]:
    html = page.content() or ""
    soup = BeautifulSoup(html, "lxml")
    found = extract_from_soup(soup, base_url, verbose)
    try:
        els = page.query_selector_all("[onclick], [data-href], [data-url], [data-link], [aria-label], img, svg, a")
        for el in els:
            for attr in ("href", "src", "alt", "title", "aria-label", "data-href", "data-url", "data-link"):
                v = el.get_attribute(attr)
                if v and "instagram" in v.lower():
                    parent = el.evaluate("node => { let p = node.closest('a'); return p ? p.href : null }")
                    if parent:
                        found.append(parent.split("?")[0].rstrip("/"))
    except Exception:
        pass
    return clean_and_filter_profiles(found)

def scrape_site_playwright(variants: List[str], timeout_ms: int, max_scrolls: int,
                           headful: bool = False, verbose: bool = False) -> List[str]:
    if not PLAYWRIGHT_AVAILABLE:
        if verbose:
            print("   Playwright not available; skipping.")
        return []
    collected: List[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headful)
        context = browser.new_context(user_agent=USER_AGENT)
        page = context.new_page()
        tried = set()
        for url in variants:
            if url in tried:
                continue
            tried.add(url)
            try:
                if verbose:
                    print(f"   → Loading: {url} (timeout={timeout_ms}ms)")
                page.goto(url, wait_until=NAV_WAIT, timeout=timeout_ms)
                for sel in CONSENT_SELECTORS:
                    try:
                        page.locator(sel).click(timeout=1500)
                        time.sleep(0.3)
                    except Exception:
                        pass
                for _ in range(max_scrolls):
                    page.mouse.wheel(0, 3000)
                    time.sleep(SCROLL_PAUSE)
                time.sleep(0.5)
                candidates = attempt_playwright_extract(page, url, verbose)
            except PlaywrightTimeoutError:
                candidates = []
            except Exception:
                candidates = []
            for c in candidates:
                if looks_like_profile(c):
                    can = canonical_profile(c)
                    if can:
                        collected.append(can)
            if collected:
                context.close()
                browser.close()
                return sorted(list(dict.fromkeys(collected)))
        context.close()
        browser.close()
    return sorted(list(dict.fromkeys(collected)))

def static_requests_scan(variants: List[str], verbose: bool = False) -> List[str]:
    collected: List[str] = []
    for url in variants:
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=10)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "lxml")
            found = extract_from_soup(soup, url, verbose)
            for c in found:
                if looks_like_profile(c):
                    can = canonical_profile(c)
                    if can:
                        collected.append(can)
            if collected:
                return sorted(list(dict.fromkeys(collected)))
        except Exception:
            continue
    return sorted(list(dict.fromkeys(collected)))

def scan_site(token: str, use_playwright: bool = True, headful: bool = False,
              verbose: bool = False, save_debug: bool = False,
              timeout_ms_first: int = DEFAULT_TIMEOUT_MS,
              timeout_ms_retry: int = RETRY_TIMEOUT_MS,
              max_scrolls: int = SCROLL_REPEATS) -> List[str]:
    variants = build_variants(token)
    try:
        quick = static_requests_scan([variants[0]], verbose)
        if quick:
            return quick
    except Exception:
        pass
    if use_playwright:
        found = scrape_site_playwright(variants, timeout_ms_first, max_scrolls, headful, verbose)
        if found:
            return found
        found = scrape_site_playwright(variants, timeout_ms_retry, max_scrolls, headful, verbose)
        if found:
            return found
    found = static_requests_scan(variants, verbose)
    if found:
        return found
    if save_debug:
        try:
            r = requests.get(variants[0], headers={"User-Agent": USER_AGENT}, timeout=10)
            if r.status_code == 200:
                save_debug_html(token, r.text)
        except Exception:
            pass
    return []

# ---------------- Verification ----------------
def verify_instagram_profiles(urls: List[str], verbose: bool = False) -> List[str]:
    verified = []
    for u in urls:
        try:
            r = requests.head(u, headers={"User-Agent": USER_AGENT}, timeout=8, allow_redirects=True)
            if r.status_code == 404:
                if verbose:
                    print(f"   ❌ Skipping dead profile: {u}")
                continue
            elif r.status_code in (301, 302):
                new_url = r.headers.get("Location")
                if new_url and "instagram.com" in new_url:
                    verified.append(new_url.split("?")[0].rstrip("/"))
                    continue
            verified.append(u)
        except Exception:
            if verbose:
                print(f"   ⚠️ Could not verify {u}, skipping.")
            continue
    return verified

# ---------------- Output ----------------
def save_outputs(rows, csv_path=OUTPUT_CSV, txt_path=OUTPUT_TXT):
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["website", "instagram_urls"])
        w.writeheader()
        for r in rows:
            w.writerow(r)
    with open(txt_path, "w", encoding="utf-8") as f:
        seen = set()
        for r in rows:
            for url in (r.get("instagram_urls") or "").split(" | "):
                u = url.strip()
                if u and u not in seen:
                    seen.add(u)
                    f.write(u + "\n")

# ---------------- CLI ----------------
def main():
    p = argparse.ArgumentParser(description="Ultimate Instagram URL scraper")
    p.add_argument("--no-playwright", action="store_true", help="Disable Playwright")
    p.add_argument("--headful", action="store_true", help="Browser visible")
    p.add_argument("--save-debug", action="store_true", help="Save debug HTML")
    p.add_argument("--verbose", action="store_true", help="Verbose logging")
    p.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_MS)
    p.add_argument("--retry-timeout", type=int, default=RETRY_TIMEOUT_MS)
    args = p.parse_args()

    print("Paste websites (lines/spaces/commas). Type DONE when finished.")
    lines = []
    while True:
        try:
            s = input()
        except EOFError:
            break
        if s.strip().lower() == "done":
            break
        lines.append(s)
    tokens = normalize_token_list(lines)
    if not tokens:
        print("No websites provided. Exiting.")
        return

    print(f"\n🔍 Detected {len(tokens)} sites:")
    for i, t in enumerate(tokens, 1):
        print(f" {i}. {t}")

    ok = input("\nProceed? (y/N): ").strip().lower()
    if ok != "y":
        print("Aborted.")
        return

    rows = []
    total = 0
    for idx, token in enumerate(tokens, 1):
        print(f"\n[{idx}/{len(tokens)}] Scraping: {token}")
        found = scan_site(token, use_playwright=not args.no_playwright,
                          headful=args.headful, verbose=args.verbose,
                          save_debug=args.save_debug)
        if found:
            unique = sorted(dict.fromkeys(found))
            unique = verify_instagram_profiles(unique, verbose=args.verbose)
            if unique:
                print(f"  ✅ Found {len(unique)} VALID profile(s):")
                for u in unique:
                    print("   -", u)
                total += len(unique)
                rows.append({"website": token, "instagram_urls": " | ".join(unique)})
            else:
                print("  ❌ All found profiles were invalid or deleted.")
                rows.append({"website": token, "instagram_urls": ""})
        else:
            print("  ❌ No Instagram profiles found.")
            rows.append({"website": token, "instagram_urls": ""})

    save_outputs(rows)
    print(f"\n✅ Done. Total VALID profiles found: {total}.")
    print(f"CSV: {OUTPUT_CSV}  TXT: {OUTPUT_TXT}")
    if args.save_debug:
        print(f"Debug HTMLs (if any) saved in: {DEBUG_DIR}")

if __name__ == "__main__":
    main()
