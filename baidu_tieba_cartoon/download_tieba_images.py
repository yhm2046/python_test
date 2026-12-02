import os
import time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
# 下载指定贴吧页面里面的所有漫画图片
TARGET_URL = "https://tieba.baidu.com/p/11248770020?see_lz=1"
SAVE_DIR = os.path.abspath("tieba_images")
os.makedirs(SAVE_DIR, exist_ok=True)


def inject_blocker_css(page):
    """屏蔽贴吧登录弹窗和视频广告遮罩层"""
    page.evaluate("""
        () => {
            if (!document.getElementById('tb-anti-popup-style')) {
                const style = document.createElement('style');
                style.id = 'tb-anti-popup-style';
                style.textContent = `
                    #tiebaCustomPassLogin,
                    .tieba-custom-pass-login,
                    .tieba-login-background,
                    .ad-content-video-wrapper,
                    [class*="ad-content"] {
                        display: none !important;
                        pointer-events: none !important;
                    }
                `;
                document.head.appendChild(style);
            }
            document.querySelectorAll('#tiebaCustomPassLogin, .tieba-custom-pass-login, .tieba-login-background').forEach(el => el.remove());
        }
    """)


def close_image_viewer(page):
    """关闭新版贴吧的 el-image-viewer 大图弹窗"""
    try:
        close_btn = page.locator(".el-image-viewer__close").first
        if close_btn.count() > 0 and close_btn.is_visible():
            close_btn.click(timeout=2000)
            time.sleep(0.4)
            return
    except Exception:
        pass

    try:
        if page.locator(".el-image-viewer__wrapper").count() > 0:
            page.keyboard.press("Escape")
            time.sleep(0.4)
    except Exception:
        pass


def scroll_and_expand_all(page):
    """缓慢滚到底部触发全部懒加载，并自动点击“展开/查看更多”按钮"""
    last_height = 0
    stable_rounds = 0
    for _ in range(60):
        page.mouse.wheel(0, 1200)
        time.sleep(0.45)
        inject_blocker_css(page)

        for text in ["展开", "查看更多", "查看全部", "点击展开"]:
            btn = page.locator(f"button:has-text('{text}'), a:has-text('{text}'), span:has-text('{text}')").first
            if btn.count() > 0 and btn.is_visible():
                try:
                    btn.click(timeout=1200)
                    time.sleep(0.6)
                except Exception:
                    pass

        curr_height = page.evaluate("document.body.scrollHeight")
        if curr_height == last_height:
            stable_rounds += 1
            if stable_rounds >= 4:
                break
        else:
            stable_rounds = 0
            last_height = curr_height

    page.evaluate("window.scrollTo(0, 0)")
    time.sleep(0.8)


def get_image_key(url: str) -> str:
    """提取图片唯一文件名用于去重"""
    if not url:
        return ""
    return os.path.basename(urlparse(url).path).lower().split("?")[0]


def mark_post_manga_images(page):
    """重新标记当前页面所有【尚未处理】的正文漫画图片"""
    return page.evaluate("""
        () => {
            document.querySelectorAll('img[data-tb-manga]').forEach(el => el.removeAttribute('data-tb-manga'));

            const allImgs = Array.from(document.querySelectorAll('img'));
            const seenKey = new Set();
            let count = 0;

            for (const img of allImgs) {
                // 核心修复：跳过已经处理过的图片，防止死循环
                if (img.getAttribute('data-tb-done') === '1') continue;

                if (img.closest(
                    '.el-image-viewer__wrapper, #tiebaCustomPassLogin, .ad-content-video-wrapper, ' +
                    '[class*="ad-content"], [class*="aside"], [class*="sidebar"], [class*="recommend"], footer'
                )) continue;

                const cls = (img.className || '').toString().toLowerCase();
                if (cls.includes('avatar') || cls.includes('head') || cls.includes('portrait') || cls.includes('icon')) continue;

                const src = (img.currentSrc || img.src || img.getAttribute('data-src') || img.getAttribute('data-original') || '');
                const lowerSrc = src.toLowerCase();

                if (!lowerSrc.includes('baidu.com/forum/') && !lowerSrc.includes('tiebapic.baidu.com')) continue;
                if (lowerSrc.includes('w%3d120%3bh%3d120') || lowerSrc.includes('smiley') || lowerSrc.includes('emoticon')) continue;

                if (img.complete && img.naturalWidth > 0 && (img.naturalWidth < 120 || img.naturalHeight < 120)) continue;

                const key = lowerSrc.split('?')[0].split('/').pop();
                if (!key || seenKey.has(key)) continue;
                seenKey.add(key);

                img.setAttribute('data-tb-manga', '1');
                count++;
            }
            return count;
        }
    """)


def mark_current_done(page):
    """将当前处理的图片打上永久完成标记 data-tb-done='1'"""
    page.evaluate("""() => {
        const el = document.querySelector('img[data-tb-manga="1"]');
        if (el) {
            el.setAttribute('data-tb-done', '1');
            el.removeAttribute('data-tb-manga');
        }
    }""")


def download_image(context, page_url, img_url, filepath):
    """使用浏览器上下文下载原图"""
    if img_url.startswith("//"):
        img_url = "https:" + img_url

    resp = context.request.get(
        img_url,
        headers={"Referer": page_url},
        timeout=25000
    )
    if not resp.ok:
        raise RuntimeError(f"HTTP {resp.status}")

    body = resp.body()
    if len(body) < 1500:
        raise RuntimeError(f"文件过小（{len(body)} 字节）")

    with open(filepath, "wb") as f:
        f.write(body)
    return len(body)


def save_from_viewer_carousel(page, context, saved_keys, saved_count):
    """在 el-image-viewer 中循环下载整个图集"""
    try:
        modal_img = page.locator(".el-image-viewer__img").first
        modal_img.wait_for(state="visible", timeout=6000)
    except Exception:
        return saved_count

    carousel_seen = set()
    next_arrow = page.locator(".el-image-viewer__next").first
    max_rounds = 30

    for _ in range(max_rounds):
        try:
            curr_src = modal_img.get_attribute("src") or ""
        except Exception:
            break

        if not curr_src:
            break

        key = get_image_key(curr_src)
        if key in carousel_seen:
            break
        carousel_seen.add(key)

        if key and key not in saved_keys:
            try:
                saved_count += 1
                filepath = os.path.join(SAVE_DIR, f"{saved_count:03d}.jpg")
                size_kb = download_image(context, page.url, curr_src, filepath) / 1024
                saved_keys.add(key)
                print(f"  -> 已保存第 {saved_count} 张 ({size_kb:.1f} KB): {filepath}")
            except Exception as e:
                print(f"  -> 下载查看器图片失败: {e}")

        if next_arrow.count() > 0 and next_arrow.is_visible():
            prev_src = curr_src
            try:
                next_arrow.click(timeout=2000)
            except Exception:
                break

            changed = False
            for _ in range(20):
                time.sleep(0.25)
                try:
                    new_src = modal_img.get_attribute("src") or ""
                    if new_src and new_src != prev_src:
                        changed = True
                        break
                except Exception:
                    break
            if not changed:
                break
        else:
            break

    return saved_count


def main():
    start_time = time.time()
    saved_keys = set()
    saved_count = 0
    page_num = 1

    # 清理旧图片
    for old_file in os.listdir(SAVE_DIR):
        if old_file.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            try:
                os.remove(os.path.join(SAVE_DIR, old_file))
            except OSError:
                pass

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel="msedge",
                headless=False,
                args=["--start-maximized"]
            )
            context = browser.new_context(no_viewport=True)
            page = context.new_page()

            print(f"正在打开（只看楼主）: {TARGET_URL}")
            page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=60000)

            input(
                "请在浏览器中确认：\n"
                "1. 关闭登录弹窗或完成验证（如果未登录导致贴吧隐藏后续楼层，请先扫码登录）；\n"
                "2. 向下滚动确认能看到后续漫画楼层后，回到此处按回车继续..."
            )

            page = context.pages[-1]
            page.bring_to_front()

            while True:
                print(f"\n=== 正在处理第 {page_num} 页 ===")
                inject_blocker_css(page)
                close_image_viewer(page)
                scroll_and_expand_all(page)

                while True:
                    count = mark_post_manga_images(page)
                    print(f"当前检测到 {count} 个未处理正文图片入口")

                    if count == 0:
                        break

                    img = page.locator('img[data-tb-manga="1"]').first
                    try:
                        thumb_src = img.get_attribute("src") or img.get_attribute("data-src") or ""
                        key = get_image_key(thumb_src)
                        if key and key in saved_keys:
                            mark_current_done(page)
                            continue

                        inject_blocker_css(page)
                        close_image_viewer(page)
                        img.scroll_into_view_if_needed(timeout=8000)
                        time.sleep(0.5)

                        new_page = None
                        try:
                            with context.expect_page(timeout=2000) as new_page_info:
                                img.click(timeout=6000)
                            new_page = new_page_info.value
                            new_page.wait_for_load_state("domcontentloaded")
                            time.sleep(0.6)
                        except PlaywrightTimeoutError:
                            pass

                        if new_page:
                            try:
                                big_img = new_page.locator("img.image_original_original, #af_img, img").first
                                big_img.wait_for(state="visible", timeout=6000)
                                img_url = big_img.get_attribute("src")
                                if img_url and get_image_key(img_url) not in saved_keys:
                                    saved_count += 1
                                    filepath = os.path.join(SAVE_DIR, f"{saved_count:03d}.jpg")
                                    size_kb = download_image(context, page.url, img_url, filepath) / 1024
                                    saved_keys.add(get_image_key(img_url))
                                    print(f"  -> 已保存第 {saved_count} 张 ({size_kb:.1f} KB): {filepath}")
                            finally:
                                new_page.close()
                        else:
                            if page.locator(".el-image-viewer__img").count() > 0:
                                saved_count = save_from_viewer_carousel(page, context, saved_keys, saved_count)
                                close_image_viewer(page)
                            elif thumb_src and get_image_key(thumb_src) not in saved_keys:
                                saved_count += 1
                                filepath = os.path.join(SAVE_DIR, f"{saved_count:03d}.jpg")
                                size_kb = download_image(context, page.url, thumb_src, filepath) / 1024
                                saved_keys.add(get_image_key(thumb_src))
                                print(f"  -> 已保存第 {saved_count} 张 (缩略图 {size_kb:.1f} KB): {filepath}")

                        mark_current_done(page)

                    except Exception as e:
                        print(f"[处理失败] 已跳过。原因: {e}")
                        inject_blocker_css(page)
                        close_image_viewer(page)
                        mark_current_done(page)

                    time.sleep(0.3)

                # 翻页
                next_btn = page.locator("a:has-text('下一页'), button:has-text('下一页'), .btn-next:not([disabled])").first
                if next_btn.count() > 0 and next_btn.is_visible():
                    inject_blocker_css(page)
                    next_btn.click(timeout=5000)
                    page.wait_for_load_state("domcontentloaded")
                    time.sleep(2.0)
                    page_num += 1
                else:
                    print(f"\n已到达最后一页，共成功保存 {saved_count} 张漫画图片！")
                    break

            browser.close()
    finally:
        elapsed = int(time.time() - start_time)
        minutes, seconds = divmod(elapsed, 60)
        print(f"代码运行完成，总共耗时 {minutes} 分 {seconds} 秒")


if __name__ == "__main__":
    main()