#!/usr/bin/env python3
"""打开 crawl4ai profile 登录窗口，登录/重登任意平台。

用法:
    ~/.src-code/hyperresearch/.venv/bin/python ~/.src-code/hyperresearch/scripts/login.py [--profile NAME]

默认 profile 名为 "research"（~/.crawl4ai/profiles/research）。
窗口里登录任意平台后关窗即可；脚本会显示登录前后的各平台登录态。
"""
from __future__ import annotations

import argparse
import asyncio
import pathlib
import sqlite3

# 各平台：(名称, 登录地址, 关键 cookie)
MARKERS = [
    ("Reddit",     "https://www.reddit.com/login",   ("reddit_session",)),
    ("YouTube",    "https://www.youtube.com/",       ("SID", "__Secure-1PSID")),
    ("Google",     "https://accounts.google.com/",   ("SID",)),
    ("LinkedIn",   "https://www.linkedin.com/login", ("li_at",)),
    ("Medium",     "https://medium.com/m/signin",    ("sid",)),
    ("X/Twitter",  "https://x.com/login",            ("auth_token",)),
    ("GitHub",     "https://github.com/login",       ("user_session",)),
    ("Amazon KDP", "https://kdp.amazon.com/",        ("session-id",)),
    ("Quora",      "https://www.quora.com/",         ("m-b",)),
]


def cookie_names(db: pathlib.Path) -> set[str]:
    try:
        c = sqlite3.connect(db)
        rows = c.execute("select name from cookies").fetchall()
        c.close()
        return {r[0] for r in rows}
    except Exception:
        return set()


def report(label: str, db: pathlib.Path) -> None:
    names = cookie_names(db)
    print(f"=== {label} ===")
    for platform, url, markers in MARKERS:
        hit = [m for m in markers if m in names]
        ok = "OK" if hit else "缺失"
        print(f"  {platform:11s} {ok}  {url}")
    print()


async def main() -> None:
    parser = argparse.ArgumentParser(description="登录/重登 crawl4ai profile 的平台")
    parser.add_argument("--profile", default="research", help="profile 名（默认 research）")
    args = parser.parse_args()

    profile_dir = pathlib.Path.home() / ".crawl4ai" / "profiles" / args.profile
    db = profile_dir / "Default" / "Network" / "Cookies"
    if not profile_dir.is_dir():
        raise SystemExit(f"profile 不存在: {profile_dir}（先跑 `crwl profiles create {args.profile}`）")

    report("登录前", db)

    from patchright.async_api import async_playwright

    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            no_viewport=True,
            args=["--use-mock-keychain"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        try:
            await page.goto("https://www.google.com/", wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            print("goto warning:", type(e).__name__, e)
        print("浏览器已打开。请在窗口里登录任意平台。\n", flush=True)
        print("【重要】登录成功后，在窗口里多停留 5-10 秒再关窗，让 cookie 落盘。\n", flush=True)
        try:
            await ctx.wait_for_event("close", timeout=0)
        except Exception:
            pass
        # 关窗后再等 3 秒，确保 Chromium 的延迟写盘完成
        await asyncio.sleep(3)

    report("登录后", db)
    print("完成。若某平台仍显示「缺失」，通常是登录后关窗太快，cookie 没落盘；重跑本脚本，登录后多停留几秒。")


if __name__ == "__main__":
    asyncio.run(main())
