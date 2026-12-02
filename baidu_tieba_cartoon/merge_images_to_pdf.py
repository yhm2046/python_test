import os
import re
import time
from PIL import Image

# 配置项，把指定路径下的图片文件合并成一个pdf文件
IMAGE_DIR = r"D:\code\1170话"
OUTPUT_PDF = r"D:\code\1170话.pdf"
SUPPORTED_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def natural_sort_key(filename: str):
    """自然排序键：将文件名中的数字转为整数，确保 1, 2, ..., 10 顺序正确"""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", filename)]


def convert_to_rgb(img: Image.Image) -> Image.Image:
    """将图片统一转为 RGB 模式（透明通道铺白底，避免保存 PDF 时报错）"""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        background = Image.new("RGB", img.size, (255, 255, 255))
        rgba_img = img.convert("RGBA")
        background.paste(rgba_img, mask=rgba_img.split()[3])
        return background
    return img.convert("RGB")


def merge_images_to_pdf(image_dir: str, output_pdf: str):
    if not os.path.isdir(image_dir):
        raise FileNotFoundError(f"找不到目录: {image_dir}")

    # 筛选并按自然顺序排序图片文件
    files = [
        f for f in os.listdir(image_dir)
        if os.path.isfile(os.path.join(image_dir, f)) and f.lower().endswith(SUPPORTED_EXTS)
    ]
    files.sort(key=natural_sort_key)

    if not files:
        print(f"目录 {image_dir} 下没有找到可合并的图片文件。")
        return

    print(f"共找到 {len(files)} 张图片，开始按顺序合并...")

    rgb_images = []
    try:
        for idx, filename in enumerate(files, start=1):
            filepath = os.path.join(image_dir, filename)
            with Image.open(filepath) as img:
                rgb_images.append(convert_to_rgb(img))
            print(f"[{idx}/{len(files)}] 已加载: {filename}")

        # 确保输出目录存在
        os.makedirs(os.path.dirname(os.path.abspath(output_pdf)), exist_ok=True)

        # 第一张图作为首页，其余依次追加
        first_img, rest_imgs = rgb_images[0], rgb_images[1:]
        first_img.save(
            output_pdf,
            "PDF",
            resolution=100.0,
            save_all=True,
            append_images=rest_imgs
        )
        print(f"PDF 合并成功: {output_pdf}")
    finally:
        for img in rgb_images:
            img.close()


def main():
    start_time = time.time()
    try:
        merge_images_to_pdf(IMAGE_DIR, OUTPUT_PDF)
    finally:
        elapsed = int(time.time() - start_time)
        minutes, seconds = divmod(elapsed, 60)
        print(f"程序运行完成，耗时{minutes}分{seconds}秒")


if __name__ == "__main__":
    main()