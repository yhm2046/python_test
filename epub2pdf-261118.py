# -*- coding: utf-8 -*-
"""EPUB 转 PDF（尽量保留原排版）——调用 Calibre 的 ebook-convert。

使用前：先安装 Calibre（https://calibre-ebook.com ，免费）。
用法：
    python epub2pdf.py                       使用下面“设置区”里的路径
    python epub2pdf.py book.epub             转换单个文件，PDF 生成在同一目录
    python epub2pdf.py D:\\books             转换文件夹里所有 epub
    python epub2pdf.py D:\\books D:\\pdf      指定输出文件夹
"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

# ================= 设置区（按需修改）=================
INPUT_PATH = r"D:\books"       # 单个 epub 文件，或包含 epub 的文件夹
OUTPUT_DIR = r""               # 输出文件夹；留空 = 与原文件放在一起
PAPER_SIZE = "a4"              # 纸张大小：a4 / a5 / letter ...
# 页边距（毫米）。想完全按 epub 自带的边距，把 USE_DOC_MARGINS 改成 True
MARGIN_MM = 10
USE_DOC_MARGINS = False
PAGE_NUMBERS = False           # 是否在 PDF 页脚加页码
# ====================================================

CALIBRE_CANDIDATES = [
    r"C:\Program Files\Calibre2\ebook-convert.exe",
    r"C:\Program Files (x86)\Calibre2\ebook-convert.exe",
    r"D:\Calibre2\ebook-convert.exe",
    r"E:\Calibre2\ebook-convert.exe",
]


def find_ebook_convert():
    found = shutil.which("ebook-convert")
    if found:
        return found
    for p in CALIBRE_CANDIDATES:
        if Path(p).exists():
            return p
    return None


def convert_one(exe, src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        exe, str(src), str(dst),
        "--paper-size", PAPER_SIZE,
        "--embed-all-fonts",            # 嵌入字体，避免换电脑后乱码
        "--subset-embedded-fonts",
    ]
    if USE_DOC_MARGINS:
        cmd.append("--pdf-use-document-margins")
    else:
        for side in ("left", "right", "top", "bottom"):
            # Calibre 的页边距单位是“磅”，这里把毫米换算成磅
            cmd += [f"--pdf-page-margin-{side}", str(round(MARGIN_MM * 72 / 25.4))]
    if PAGE_NUMBERS:
        cmd.append("--pdf-page-numbers")
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    ok = proc.returncode == 0 and dst.exists()
    return ok, (proc.stderr or proc.stdout or "").strip().splitlines()[-1:] 


def main():
    start = time.time()
    args = sys.argv[1:]
    in_path = Path(args[0]) if len(args) >= 1 else Path(INPUT_PATH)
    out_dir = Path(args[1]) if len(args) >= 2 else (Path(OUTPUT_DIR) if OUTPUT_DIR else None)

    exe = find_ebook_convert()
    if not exe:
        print("未找到 Calibre 的 ebook-convert。请先安装 Calibre：https://calibre-ebook.com")
        return

    if in_path.is_file():
        files = [in_path]
    elif in_path.is_dir():
        files = sorted(in_path.glob("*.epub"))
    else:
        print(f"路径不存在：{in_path}")
        return
    if not files:
        print("没有找到 epub 文件")
        return

    ok_count = fail_count = 0
    for i, f in enumerate(files, 1):
        dst = (out_dir or f.parent) / (f.stem + ".pdf")
        print(f"[{i}/{len(files)}] 转换中：{f.name}")
        ok, msg = convert_one(exe, f, dst)
        if ok:
            ok_count += 1
            print(f"    完成 -> {dst}")
        else:
            fail_count += 1
            print(f"    失败：{' '.join(msg)}")

    sec = int(time.time() - start)
    print(f"运行完成，成功 {ok_count} 个，失败 {fail_count} 个，耗时{sec // 60}分{sec % 60}秒")


if __name__ == "__main__":
    main()