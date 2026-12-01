#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pixiv_dl.py — 按 tag 抓取 pixiv 作品原图

依赖: requests（必需）；curl_cffi（可选，过 Cloudflare 更稳）；ffmpeg（可选，合成动图）

快速开始:
    python pixiv_dl.py -t オリジナル -p 3 --dry-run      # 先看清楚抓到什么
    python pixiv_dl.py -t オリジナル -p 3                # 真下
    python pixiv_dl.py -t R-18 --mode r18 --exact -p 5   # R-18 完全匹配 tag
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse
import zipfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import requests

try:
    from curl_cffi import requests as curl_requests
    HAS_CURL_CFFI = True
except Exception:
    curl_requests = None
    HAS_CURL_CFFI = False


BASE = "https://www.pixiv.net"
REFERER = BASE + "/"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')
ILLUST_UGORIRA = 2


# ---------------------------------------------------------------- utils

def log(msg: str) -> None:
    print(msg, flush=True)


def safe_name(s, n: int = 80) -> str:
    s = BAD_CHARS.sub("_", str(s)).strip(" .")
    return s[:n] or "unnamed"


def load_cookies(path: str) -> dict:
    """同时支持 Netscape cookies.txt 与 key=value 文本。"""
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"[x] cookie 文件不存在: {p}\n"
                         f"    从浏览器插件导出 Netscape 格式，或直接写 PHPSESSID=xxx")
    out = {}
    for raw in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif line.startswith("#"):
            continue
        if "\t" in line:
            parts = line.split("\t")
            if len(parts) >= 7:
                out[parts[5]] = parts[6]
        elif "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def parse_tag_arg(v: str):
    """允许直接粘 https://www.pixiv.net/tags/xxx/artworks?blt=500"""
    qs = {}
    if v.startswith("http"):
        u = urllib.parse.urlparse(v)
        m = re.match(r"^/tags/([^/]+)/", u.path)
        if m:
            qs = {k: vals[0] for k, vals in urllib.parse.parse_qs(u.query).items()}
            return urllib.parse.unquote(m.group(1)), qs
    return v, qs


class Seen:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS works (id TEXT PRIMARY KEY, ts REAL)")
        self.db.commit()

    def has(self, iid: str) -> bool:
        return self.db.execute("SELECT 1 FROM works WHERE id=?", (iid,)).fetchone() is not None

    def add(self, iid: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO works(id, ts) VALUES(?,?)", (iid, time.time()))
        self.db.commit()

    def close(self) -> None:
        self.db.close()


# ---------------------------------------------------------------- http

def make_session(args):
    if HAS_CURL_CFFI and not args.no_impersonate:
        s = curl_requests.Session(impersonate="chrome")
        kind = "curl_cffi(chrome 指纹)"
    else:
        s = requests.Session()
        kind = "requests"
    s.headers.update({
        "User-Agent": DEFAULT_UA,
        "Referer": REFERER,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,ja;q=0.8,en;q=0.7",
    })
    ck = load_cookies(args.cookie)
    if not ck:
        log("[!] cookie 为空：只能搜到全年龄部分内容，R-18 会失败")
    for k, v in ck.items():
        # 显式绑域名，避免空 domain 的 cookie 在部分版本上不随请求发出
        s.cookies.set(k, v, domain=".pixiv.net", path="/")
    if args.proxy:
        s.proxies = {"http": args.proxy, "https": args.proxy}
    return s, kind


def get_json(s, url, params=None, retries: int = 4, timeout: int = 25):
    last = None
    for i in range(retries):
        try:
            r = s.get(url, params=params, timeout=timeout)
        except Exception as e:
            last = e
            time.sleep(2 ** i + random.random())
            continue
        if r.status_code == 200:
            try:
                j = r.json()
            except Exception:
                raise RuntimeError(f"非 JSON 响应（多半被 Cloudflare 拦）: {r.text[:160]}")
            if j.get("error"):
                raise RuntimeError(f"API error: {j}")
            return j
        if r.status_code in (429, 503):
            wait = r.headers.get("Retry-After")
            wait = int(wait) if wait and wait.isdigit() else 5 * (i + 1)
            log(f"    [429] 限速，等 {wait}s")
            time.sleep(wait + random.random())
            last = f"HTTP {r.status_code}"
            continue
        if r.status_code in (401, 403):
            raise RuntimeError(f"HTTP {r.status_code}: cookie 失效 / 被 CF 拦 / 触发验证")
        last = f"HTTP {r.status_code}"
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"请求失败 {url} -> {last}")


def download(s, url: str, path: Path, retries: int = 4, timeout: int = 90) -> str:
    if path.exists() and path.stat().st_size > 0:
        return "skip"
    path.parent.mkdir(parents=True, exist_ok=True)
    for i in range(retries):
        try:
            r = s.get(url, headers={"Referer": REFERER}, stream=True, timeout=timeout)
            if r.status_code == 200:
                tmp = path.parent / (path.name + ".part")
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 16):
                        if chunk:
                            f.write(chunk)
                os.replace(tmp, path)
                return "ok"
            if r.status_code in (429, 503):
                time.sleep(5 * (i + 1) + random.random())
                continue
            raise RuntimeError(f"HTTP {r.status_code}")
        except Exception as e:
            if i == retries - 1:
                raise RuntimeError(f"下载失败 {url}: {e}")
            time.sleep(1.5 * (i + 1))
    return "fail"


# ---------------------------------------------------------------- api

def search(s, word: str, page: int, args):
    q = {
        "word": word,
        "order": args.order,
        "mode": args.mode,
        "p": page,
        "s_mode": "s_tag_full" if args.exact else "s_tag",
        "type": "all",
        "lang": "zh",
    }
    if args.min_bookmarks:
        q["blt"] = args.min_bookmarks
    if args.since:
        q["scd"] = args.since
    if args.until:
        q["ecd"] = args.until
    url = f"{BASE}/ajax/search/artworks/{urllib.parse.quote(word, safe='')}"
    j = get_json(s, url, q)
    b = j["body"]
    im = b.get("illustManga") or b.get("illust") or {}
    items = list(im.get("data") or [])
    items += list((b.get("manga") or {}).get("data") or [])
    return items, int(im.get("lastPage") or page), int(im.get("total") or 0)


def get_pages(s, iid: str):
    return get_json(s, f"{BASE}/ajax/illust/{iid}/pages")["body"]


def save_ugoira(s, iid: str, folder: Path, args) -> int:
    try:
        meta = get_json(s, f"{BASE}/ajax/illust/{iid}/ugoira_meta")["body"]
    except Exception as e:
        log(f"  ! {iid} ugoira 元数据失败: {e}")
        return 0
    zpath = folder / f"{iid}_ugoira.zip"
    download(s, meta["originalSrc"], zpath)
    (folder / f"{iid}_ugoira_frames.json").write_text(
        json.dumps(meta["frames"], ensure_ascii=False, indent=1), encoding="utf-8")

    if not args.ffmpeg:
        return 1
    mp4 = folder / f"{iid}_ugoira.mp4"
    if mp4.exists():
        return 1
    try:
        with tempfile.TemporaryDirectory() as td:
            with zipfile.ZipFile(zpath) as z:
                z.extractall(td)
            frames = meta["frames"]
            lines = []
            for fr in frames:
                p = (Path(td) / fr["file"]).as_posix()
                lines.append(f"file '{p}'")
                lines.append(f"duration {fr['delay'] / 1000:.3f}")
            if frames:
                lines.append(f"file '{(Path(td) / frames[-1]['file']).as_posix()}'")
            lst = Path(td) / "list.txt"
            lst.write_text("\n".join(lines), encoding="utf-8")
            subprocess.run(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                 "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30", str(mp4)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except FileNotFoundError:
        log("  ! 没装 ffmpeg，跳过动图合成（zip 已保存）")
    except Exception as e:
        log(f"  ! 动图合成失败: {e}")
    return 1


# ---------------------------------------------------------------- main loop

def crawl(args) -> int:
    tag, url_qs = parse_tag_arg(args.tag)
    # URL 里的参数可以覆盖默认值
    for k, attr in (("blt", "min_bookmarks"), ("order", "order"),
                    ("mode", "mode"), ("s_mode", "exact")):
        if k in url_qs and getattr(args, attr) in (None, 0, "all", "date_d", False):
            v = url_qs[k]
            if attr == "exact":
                setattr(args, attr, v == "s_tag_full")
            elif attr in ("min_bookmarks",):
                setattr(args, attr, int(v))
            else:
                setattr(args, attr, v)

    s, kind = make_session(args)
    log(f"[*] 会话 {kind} | tag={tag!r} mode={args.mode} order={args.order} "
        f"exact={args.exact} blt={args.min_bookmarks or 0}"
        + (f" pages>={args.min_pages}" if args.min_pages else "")
        + (f" pages<={args.max_pages}" if args.max_pages else ""))

    seen = None if args.no_db else Seen(args.db)
    out_root = Path(args.out)
    stem = safe_name(tag.replace(" ", "_"))
    works_new = files_new = 0
    skipped_pages = 0

    page = 1
    last_page = args.pages
    while page <= last_page:
        if args.max_items and works_new >= args.max_items:
            log(f"[i] 已达 --max-items {args.max_items}，停止")
            break
        try:
            items, lp, total = search(s, tag, page, args)
        except Exception as e:
            log(f"[x] p{page} 搜索失败: {e}")
            break
        last_page = min(last_page, lp) if lp else last_page
        log(f"[p{page}/{last_page}] 总命中 {total}，本页 {len(items)} 条")
        if not items:
            break

        for it in items:
            if args.max_items and works_new >= args.max_items:
                break
            if it.get("isAd"):
                continue
            iid = str(it.get("id") or "")
            if not iid:
                continue
            if seen and seen.has(iid):
                continue
            tags = it.get("tags") or []
            if args.require_tags and not all(t in tags for t in args.require_tags):
                continue
            pcnt = int(it.get("pageCount") or 1)
            if args.min_pages and pcnt < args.min_pages:
                skipped_pages += 1
                continue
            if args.max_pages and pcnt > args.max_pages:
                skipped_pages += 1
                continue

            author = it.get("userName") or "unknown"
            folder = out_root / stem / safe_name(author)

            if it.get("illustType") == ILLUST_UGORIRA:
                if args.dry_run:
                    log(f"  ~ {iid} [动图] {str(it.get('title', ''))[:40]} by {author}  -> {folder}")
                    works_new += 1
                else:
                    n = save_ugoira(s, iid, folder, args)
                    files_new += n
                    works_new += 1
                    log(f"  + {iid} [动图] {str(it.get('title', ''))[:36]}  {n} 个文件")
                if seen and not args.dry_run:
                    seen.add(iid)
                time.sleep(random.uniform(args.delay_min, args.delay_max))
                continue

            try:
                pgs = get_pages(s, iid)
            except Exception as e:
                log(f"  ! {iid} 取分页失败: {e}")
                continue

            got = 0
            fails = 0
            for idx, pg in enumerate(pgs):
                url = (pg.get("urls") or {}).get("original")
                if not url:
                    continue
                ext = os.path.splitext(urllib.parse.urlparse(url).path)[1] or ".jpg"
                target = folder / f"{iid}_p{idx}{ext}"
                if args.dry_run:
                    got += 1
                    continue
                try:
                    st = download(s, url, target)
                    if st == "ok":
                        got += 1
                    elif st == "skip":
                        got += 1
                except Exception as e:
                    fails += 1
                    log(f"  ! {e}")
            if args.dry_run:
                log(f"  ~ {iid} {str(it.get('title', ''))[:40]} by {author}  {got} 页"
                    f"  -> {folder}")
            else:
                log(f"  + {iid} {str(it.get('title', ''))[:36]} by {author}  "
                    f"{got} 张{('  ' + str(fails) + ' 失败') if fails else ''}")
            works_new += 1
            files_new += got
            if seen and not args.dry_run:
                seen.add(iid)
            time.sleep(random.uniform(args.delay_min, args.delay_max))

        page += 1
        time.sleep(random.uniform(args.delay_min * 2, args.delay_max * 2))

    if seen:
        seen.close()
    if skipped_pages:
        log(f"[i] 因页数不符跳过 {skipped_pages} 个作品"
            f"（--min-pages {args.min_pages or '-'} / --max-pages {args.max_pages or '-'}）")
    log(f"[=] 完成：新作品 {works_new}，新文件 {files_new}，输出目录 {out_root.resolve()}")
    return 0


# ---------------------------------------------------------------- cli

def build_parser():
    p = argparse.ArgumentParser(
        description="按 tag 抓取 pixiv 原图",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例:
  python pixiv_dl.py -t オリジナル -p 3 --dry-run
  python pixiv_dl.py -t 女の子 --exact --min-bookmarks 1000 -p 5
  python pixiv_dl.py -t R-18 --mode r18 --since 2024-01-01 --until 2024-12-31
  python pixiv_dl.py -t 漫画 --min-pages 100 -p 50 --dry-run
  python pixiv_dl.py --tag "https://www.pixiv.net/tags/風景/artworks?blt=500"
""")
    p.add_argument("-t", "--tag", required=True, help="tag 名，或直接粘 tags 页面 URL")
    p.add_argument("-o", "--out", default="pixiv_out", help="输出根目录（默认 pixiv_out）")
    p.add_argument("-p", "--pages", type=int, default=3, help="最多翻几页（默认 3，每页约 60 条）")
    p.add_argument("--mode", default="all", choices=["all", "safe", "r18"],
                   help="all=含R18 safe=仅全年龄 r18=仅R18")
    p.add_argument("--order", default="date_d",
                   choices=["date_d", "date", "popular_d", "popular_male_d", "popular_female_d"],
                   help="排序；popular_* 需要会员")
    p.add_argument("--exact", action="store_true", help="tag 完全一致（s_tag_full）")
    p.add_argument("--min-bookmarks", type=int, default=0, help="收藏数下限，服务端过滤")
    p.add_argument("--since", default=None, help="起始日期 YYYY-MM-DD")
    p.add_argument("--until", default=None, help="结束日期 YYYY-MM-DD")
    p.add_argument("--require-tags", nargs="*", default=None, help="必须同时含有的 tag 列表")
    p.add_argument("--min-pages", type=int, default=0,
                   help="作品最少页数，如 100 只抓超过 100 页的作品（本地筛选）")
    p.add_argument("--max-pages", type=int, default=0,
                   help="作品最多页数，如 10 排除长篇（本地筛选）")
    p.add_argument("--max-items", type=int, default=0, help="本次最多处理多少个作品（0=不限）")
    p.add_argument("--cookie", default="cookies.txt", help="cookie 文件（默认 ./cookies.txt）")
    p.add_argument("--db", default="seen.sqlite3", help="已下载记录库")
    p.add_argument("--no-db", action="store_true", help="不做 id 去重")
    p.add_argument("--proxy", default=None, help="如 http://127.0.0.1:7890")
    p.add_argument("--delay-min", type=float, default=0.8, help="单作品最小间隔秒")
    p.add_argument("--delay-max", type=float, default=1.8, help="单作品最大间隔秒")
    p.add_argument("--ugoira", action="store_true", help="保存动图 zip + 帧序列")
    p.add_argument("--ffmpeg", action="store_true", help="动图合成 mp4（需 ffmpeg）")
    p.add_argument("--dry-run", action="store_true", help="只打印将要下载的内容")
    p.add_argument("--no-impersonate", action="store_true", help="禁用 curl_cffi 指纹模拟")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return crawl(args)
    except KeyboardInterrupt:
        log("\n[!] 中断")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
