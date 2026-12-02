#!/usr/bin/env python3
"""wowmodding.net 搜索/详情/下载 CLI（纯标准库，凭据从 ~/.config/wowmodding/credentials.json 读取）。

用法:
  wowmodding.py search <关键词> [--page N] [--limit N]
  wowmodding.py file <file-id>
  wowmodding.py download <file-id> [-o 输出目录]
  wowmodding.py login
  wowmodding.py whoami
"""
import argparse
import html
import http.cookiejar
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://www.wowmodding.net"
CONFIG_DIR = Path.home() / ".config" / "wowmodding"
CONFIG_PATH = CONFIG_DIR / "credentials.json"
COOKIE_PATH = CONFIG_DIR / "session.cookies"
DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
BLOCK_TAGS = re.compile(r"<[^>]+>")


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        sys.exit(
            f"缺少凭据配置 {CONFIG_PATH}\n"
            '请创建并填入: {"email": "...", "password": "...", "user_agent": "可选"}\n'
            "然后 chmod 600 该文件。凭据严禁写入仓库。"
        )
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    for key in ("email", "password"):
        if not cfg.get(key):
            sys.exit(f"{CONFIG_PATH} 缺少字段 {key}")
    return cfg


def make_opener(cfg: dict) -> urllib.request.OpenerDirector:
    jar = http.cookiejar.MozillaCookieJar()
    if COOKIE_PATH.exists():
        try:
            jar.load(str(COOKIE_PATH), ignore_discard=True, ignore_expires=True)
        except http.cookiejar.LoadError:
            pass
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", cfg.get("user_agent") or DEFAULT_UA)]
    opener.jar = jar  # type: ignore[attr-defined]
    return opener


def save_cookies(opener: urllib.request.OpenerDirector) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    COOKIE_PATH.touch(mode=0o600)
    COOKIE_PATH.chmod(0o600)
    opener.jar.save(str(COOKIE_PATH), ignore_discard=True, ignore_expires=True)  # type: ignore[attr-defined]


def fetch(opener: urllib.request.OpenerDirector, url: str, binary: bool = False):
    time.sleep(0.4)
    try:
        resp = opener.open(url, timeout=90)
        data = resp.read()
        if binary:
            return resp, data
        return resp, data.decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code} 请求失败: {url}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        sys.exit(f"网络错误（偶发 TLS 抖动可重试）: {e}\nURL: {url}")


def strip_tags(fragment: str) -> str:
    return html.unescape(BLOCK_TAGS.sub("", fragment)).strip()


def extract_csrf(page: str) -> str:
    m = re.search(r'name="csrfKey"\s+value="([a-f0-9]+)"', page)
    if not m:
        sys.exit("页面中找不到 csrfKey，站点结构可能已变化或被风控")
    return m.group(1)


def is_logged_in(opener: urllib.request.OpenerDirector, page: str) -> bool:
    return "/logout/" in page or 'id="elUserLink"' in page


def login(opener: urllib.request.OpenerDirector, cfg: dict) -> None:
    if is_logged_in(opener, fetch(opener, BASE)[1]):
        print("会话已登录，跳过")
        return
    _, page = fetch(opener, f"{BASE}/login/")
    csrf = extract_csrf(page)
    form = urllib.parse.urlencode(
        {
            "auth": cfg["email"],
            "password": cfg["password"],
            "csrfKey": csrf,
            "remember_me": "1",
            "_processLogin": "usernamepassword",
        }
    ).encode()
    time.sleep(0.4)
    try:
        resp = opener.open(urllib.request.Request(f"{BASE}/login/", data=form), timeout=90)
        resp.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"登录 POST 失败: HTTP {e.code}")
    _, check = fetch(opener, BASE)
    if not is_logged_in(opener, check):
        err = ""
        m = re.search(r'class="ipsMessage[^"]*"[^>]*>(.*?)</', check, re.S)
        if m:
            err = strip_tags(m.group(1))[:200]
        sys.exit(f"登录失败（凭据无效或站点要求人工验证）。{err}".rstrip())
    save_cookies(opener)
    print("登录成功，会话已保存")


def cmd_search(args: argparse.Namespace) -> None:
    opener = make_opener(load_config())
    url = f"{BASE}/search/?q={urllib.parse.quote(args.query)}"
    if args.page > 1:
        url += f"&page={args.page}"
    _, page = fetch(opener, url)
    seen: dict[int, str] = {}
    for m in re.finditer(
        r"<a[^>]*href=['\"][^'\"]*files/file/(\d+)-[^'\"]*['\"][^>]*>(.*?)</a>", page, re.S
    ):
        fid, title = int(m.group(1)), strip_tags(m.group(2))
        if title and fid not in seen:
            seen[fid] = title
    items = list(seen.items())[: args.limit]
    if not items:
        print("无结果（或该页没有文件类结果）")
        return
    for fid, title in items:
        print(f"{fid}\t{title}")
    print(f"-- 共 {len(items)} 条（第 {args.page} 页）")


def cmd_file(args: argparse.Namespace) -> None:
    opener = make_opener(load_config())
    resp, page = fetch(opener, f"{BASE}/files/file/{args.file_id}-x/")
    canonical = resp.geturl()
    title = ""
    m = re.search(r"<h1[^>]*>\s*<span[^>]*ipsType_break[^>]*>(.*?)</span>", page, re.S)
    if not m:
        m = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    if m:
        title = strip_tags(m.group(1))
    if not title:
        m = re.search(r"<title>(.*?)</title>", page, re.S)
        if m:
            title = strip_tags(m.group(1))
    author = ""
    # 用「Find their other files」旁的上传者资料链接定位，避免登录态误抓自己的头部链接
    m = re.search(r"href=['\"][^'\"]*?/profile/(\d+)-([^/'\"]+)/content/\?type=downloads_file", page)
    if not m:
        m = re.search(r"href=['\"][^'\"]*?/profile/(\d+)-([^/'\"]+)", page[page.find("cDownloadsEntry") :] if "cDownloadsEntry" in page else page)
    if m:
        author = f"{html.unescape(m.group(2))} (profile {m.group(1)})"
    stats = {}
    for label in ("Downloads", "Submitted", "Updated", "File Size", "Views", "Followers"):
        sm = re.search(
            rf"<strong>{label}</strong>\s*</span>\s*<span[^>]*cFileInfoData[^>]*>(.*?)</span>",
            page,
            re.S,
        )
        if sm:
            stats[label] = strip_tags(sm.group(1))[:60]
    dl = ""
    m = re.search(r"href=['\"]([^'\"]*do=download[^'\"]*)", page)
    if m:
        dl = html.unescape(m.group(1))
    print(f"标题: {title}")
    print(f"URL: {canonical}")
    print(f"作者: {author}")
    for k, v in stats.items():
        print(f"{k}: {v}")
    print(f"下载链接: {'已找到（下载需登录态）' if dl else '(未找到)'}")
    if dl:
        print(f"  {dl[:160]}")


def resolve_filename(resp, fallback: str) -> str:
    cd = resp.headers.get("Content-Disposition", "")
    m = re.search(r"filename\*=UTF-8''([^;]+)", cd)
    if m:
        return urllib.parse.unquote(m.group(1)).strip('"')
    m = re.search(r'filename="?([^";]+)"?', cd)
    if m:
        return m.group(1).strip()
    return fallback


def cmd_download(args: argparse.Namespace) -> None:
    cfg = load_config()
    opener = make_opener(cfg)
    _, home = fetch(opener, BASE)
    if not is_logged_in(opener, home):
        login(opener, cfg)
    _, page = fetch(opener, f"{BASE}/files/file/{args.file_id}-x/")
    m = re.search(r"href=['\"]([^'\"]*do=download[^'\"]*)", page)
    if not m:
        sys.exit("文件页里没有下载链接（可能需要登录或资源已下架）")
    dl_url = html.unescape(m.group(1))
    if dl_url.startswith("//"):
        dl_url = "https:" + dl_url
    elif dl_url.startswith("/"):
        dl_url = BASE + dl_url
    resp, data = fetch(opener, dl_url, binary=True)
    canonical = resp.geturl()
    slug = re.search(r"/files/file/\d+-([^/?]+)/", canonical)
    fallback = (slug.group(1) if slug else f"file-{args.file_id}") + ".bin"
    name = resolve_filename(resp, fallback)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / name
    out.write_bytes(data)
    print(f"已保存: {out.resolve()}")
    print(f"大小: {len(data) / 1048576:.2f} MB")
    save_cookies(opener)


def cmd_login(_: argparse.Namespace) -> None:
    login(make_opener(load_config()), load_config())


def cmd_whoami(_: argparse.Namespace) -> None:
    opener = make_opener(load_config())
    _, page = fetch(opener, BASE)
    print("已登录" if is_logged_in(opener, page) else "未登录（游客）")


def main() -> None:
    p = argparse.ArgumentParser(description="wowmodding.net search & download")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--page", type=int, default=1)
    s.add_argument("--limit", type=int, default=25)
    s.set_defaults(func=cmd_search)
    s = sub.add_parser("file")
    s.add_argument("file_id", type=int)
    s.set_defaults(func=cmd_file)
    s = sub.add_parser("download")
    s.add_argument("file_id", type=int)
    s.add_argument("-o", "--outdir", default="sources/wowmodding")
    s.set_defaults(func=cmd_download)
    sub.add_parser("login").set_defaults(func=cmd_login)
    sub.add_parser("whoami").set_defaults(func=cmd_whoami)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
