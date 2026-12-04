import os
import yt_dlp

# 預設下載影片並列出可選解析度
DOWNLOAD_DIR = "download"
COOKIE_FILE = "cookies.txt"


def build_base_opts(use_browser_cookies=False):
    opts = {
        "outtmpl": os.path.join(DOWNLOAD_DIR, "%(title)s.%(ext)s"),
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
        # 開啟瀏覽器偽裝（需要 curl_cffi），'' 表示自動選擇偽裝對象
        "extractor_args": {
            "generic": {"impersonate": [""]},
        },
        "noresume": True,
        "retries": 20,
        "fragment_retries": 20,
        "socket_timeout": 60,
        "ignoreerrors": False,
        "quiet": True,
        "no_warnings": True,
    }

    if use_browser_cookies:
        # 直接讀取 Chrome 的 cookies（運行前要先關閉 Chrome）
        opts["cookiesfrombrowser"] = ("chrome",)
    elif os.path.exists(COOKIE_FILE):
        opts["cookiefile"] = COOKIE_FILE

    return opts


def _collect_resolution_options(info):
    """從 yt-dlp 提取的 info 中整理出可選解析度列表（按高度從高到低排序）。"""
    if not info:
        return []

    # 若為播放清單/合集，取第一個有效影片條目做解析度參考
    entries = info.get("entries")
    target = info
    if isinstance(entries, list):
        target = next((e for e in entries if isinstance(e, dict)), info)

    formats = target.get("formats") or []
    # height -> 該解析度下最佳視訊/音訊組合資訊
    res_map = {}
    for f in formats:
        height = f.get("height")
        vcodec = f.get("vcodec")
        if not height or not vcodec or vcodec == "none":
            continue

        ext = f.get("ext") or "mp4"
        fps = f.get("fps")
        tbr = f.get("tbr") or f.get("vbr") or 0
        acodec = f.get("acodec")
        has_audio = bool(acodec and acodec != "none")

        label = f"{height}p"
        if fps and fps > 30:
            label += f" {int(fps)}fps"

        # 優先保留有音訊或碼率更高的同解析度條目
        prev = res_map.get(height)
        score = (1 if has_audio else 0, tbr)
        prev_score = (1 if prev and prev["has_audio"] else 0, prev["tbr"]) if prev else (-1, -1)

        if score > prev_score:
            res_map[height] = {
                "height": height,
                "label": label,
                "ext": ext,
                "tbr": tbr,
                "has_audio": has_audio,
            }

    # 按解析度從高到低排序
    return [res_map[h] for h in sorted(res_map.keys(), reverse=True)]


def _build_format_selector(selected_height=None):
    """根據使用者選擇的解析度高度產生 yt-dlp format 選擇器。"""
    if selected_height is None:
        return "bestvideo+bestaudio/best"
    # 優先匹配指定高度的視訊 + 最佳音訊，若無合併流則退回該高度最佳單檔或總體最佳
    return (
        f"bestvideo[height<={selected_height}]+bestaudio/best[height<={selected_height}]/"
        f"bestvideo+bestaudio/best"
    )


def inspect_resolutions(url, use_browser_cookies=False):
    """僅擷取影片資訊與可用解析度，不直接下載。"""
    opts = build_base_opts(use_browser_cookies)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    options = _collect_resolution_options(info)
    return info, options


def prompt_resolution(options):
    """印出可用解析度並讓使用者選擇；直接按 Enter 預設最高畫質。"""
    if not options:
        print("ℹ️  未能解析出獨立解析度清單，將預設下載最佳畫質（bestvideo+bestaudio/best）。")
        return None

    print("\n可下載的解析度選項：")
    print("  [0] 預設最高畫質（直接按 Enter 亦為此項）")
    for idx, opt in enumerate(options, start=1):
        bitrate_str = f", ~{int(opt['tbr'])}kbps" if opt["tbr"] else ""
        audio_str = "音視訊合併/內建" if opt["has_audio"] else "視訊流（將自動合併最佳音訊）"
        print(f"  [{idx}] {opt['label']}  ({opt['ext']}{bitrate_str}, {audio_str})")

    while True:
        choice = input("\n請輸入編號選擇解析度（直接按 Enter 選 [0]）: ").strip()
        if choice == "" or choice == "0":
            return None
        if choice.isdigit():
            num = int(choice)
            if 1 <= num <= len(options):
                chosen = options[num - 1]
                print(f"已選擇: {chosen['label']}")
                return chosen["height"]
        print(f"輸入無效，請輸入 0 到 {len(options)} 之間的數字，或直接按 Enter。")


def download_video(url, selected_height=None, use_browser_cookies=False):
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    opts = build_base_opts(use_browser_cookies)
    opts["quiet"] = False
    opts["no_warnings"] = False
    opts["verbose"] = True
    opts["format"] = _build_format_selector(selected_height)

    try:
        print(f"\n正在下載影片: {url}")
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info and "title" in info:
                print(f"影片標題: {info['title']}")
        print("✅ 下載完成！")
        return True
    except Exception as e:
        print(f"❌ 下載失敗: {e}")
        return False


def main():
    print("=" * 80)
    print("影片下載工具 v4（預設影片 + 解析度選擇版）")
    print("=" * 80)

    url = input("\n請輸入影片網址: ").strip()
    if not url:
        print("URL 不能為空")
        return

    # 第一步：先擷取可用解析度
    use_browser_cookies = False
    info = None
    res_options = []
    try:
        print("正在查詢可用解析度...")
        info, res_options = inspect_resolutions(url, use_browser_cookies=False)
    except Exception as e:
        print(f"⚠️  初步查詢失敗: {e}")
        print("可以改用 Chrome 的 cookies 重試查詢：")
        print("1. 先用 Chrome 正常打開這個網頁，確認能播放")
        print("2. 完全關閉 Chrome（包括後台）")
        ans = input("準備好了嗎？輸入 y 重試，其他鍵退出: ").strip().lower()
        if ans == "y":
            use_browser_cookies = True
            try:
                info, res_options = inspect_resolutions(url, use_browser_cookies=True)
            except Exception as e2:
                print(f"❌ 使用 Chrome cookies 查詢仍失敗: {e2}")
                return
        else:
            return

    if info and info.get("title"):
        print(f"影片標題: {info['title']}")

    # 第二步：讓使用者挑選解析度（預設 0 = 最高畫質）
    selected_height = prompt_resolution(res_options)

    # 第三步：執行下載
    if download_video(url, selected_height=selected_height, use_browser_cookies=use_browser_cookies):
        return

    if not use_browser_cookies:
        print("\n⚠️  下載失敗。可以改用 Chrome 的 cookies 再試一次：")
        print("1. 先用 Chrome 正常打開這個網頁，確認能播放")
        print("2. 完全關閉 Chrome（包括後台）")
        ans = input("準備好了嗎？輸入 y 重試，其他鍵退出: ").strip().lower()
        if ans == "y":
            download_video(url, selected_height=selected_height, use_browser_cookies=True)


if __name__ == "__main__":
    main()