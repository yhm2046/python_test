import argparse
import json
import os
import sys
import zipfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
# 把posm文件转成png：py .\posm2png.py .\quan.posm

def load_posm_root(posm_path: Path) -> dict:
    """从 .posm (ZIP) 中读取 ProcessOn 导图根节点"""
    if not posm_path.exists():
        raise FileNotFoundError(f"找不到文件: {posm_path}")

    with zipfile.ZipFile(posm_path, "r") as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        pos_files = [n for n in names if n.lower().endswith(".pos") and n.lower() != "meta.json"]
        if not pos_files:
            raise ValueError(f"ZIP 包 {names} 中未找到 .pos 数据文件")

        raw_text = zf.read(pos_files[0]).decode("utf-8-sig", errors="ignore")
        doc = json.loads(raw_text)

    elements = doc.get("diagram", {}).get("elements", {})

    # 优先取 elements["root"]，其次取 elements["children"][0]
    root = elements.get("root")
    if isinstance(root, dict) and ("title" in root or "children" in root):
        return root

    top_children = elements.get("children")
    if isinstance(top_children, list) and top_children:
        first = top_children[0]
        if isinstance(first, dict) and first.get("parent") == "root":
            return {
                "id": "root",
                "title": elements.get("title") or "族谱",
                "children": first.get("children", []),
            }
        return first

    raise ValueError("未能从 elements 中解析出有效的树根节点")


def normalize_tree(raw_node: dict, depth: int = 0) -> dict:
    """将 ProcessOn 节点统一为 {text, children, depth}"""
    title = (raw_node.get("title") or "").strip()
    if not title:
        title = "族谱根节点" if depth == 0 else "未命名"

    raw_children = raw_node.get("children") or []
    children = [
        normalize_tree(child, depth + 1)
        for child in raw_children
        if isinstance(child, dict)
    ]
    return {
        "text": title,
        "children": children,
        "depth": depth,
    }


def count_nodes(node: dict) -> int:
    return 1 + sum(count_nodes(c) for c in node["children"])


def find_cjk_font(size: int):
    candidates = [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\simsun.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def measure_text(draw: ImageDraw.ImageDraw, text: str, font) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])


def layout_tree(
    node: dict,
    draw: ImageDraw.ImageDraw,
    font,
    x: int = 40,
    y_top: int = 40,
    h_gap: int = 60,
    v_gap: int = 12,
    pad_x: int = 14,
    pad_y: int = 8,
) -> tuple[int, int]:
    tw, th = measure_text(draw, node["text"], font)
    bw = tw + pad_x * 2
    bh = th + pad_y * 2
    node["box_w"] = bw
    node["box_h"] = bh
    node["x"] = x

    kids = node["children"]
    if not kids:
        node["y"] = y_top
        return y_top + bh, x + bw

    cur_y = y_top
    max_right = x + bw
    for i, child in enumerate(kids):
        cb, cr = layout_tree(
            child,
            draw=draw,
            font=font,
            x=x + bw + h_gap,
            y_top=cur_y,
            h_gap=h_gap,
            v_gap=v_gap,
            pad_x=pad_x,
            pad_y=pad_y,
        )
        max_right = max(max_right, cr)
        cur_y = cb + (v_gap if i < len(kids) - 1 else 0)

    c_first = kids[0]["y"] + kids[0]["box_h"] / 2
    c_last = kids[-1]["y"] + kids[-1]["box_h"] / 2
    node["y"] = int((c_first + c_last) / 2 - bh / 2)

    if node["y"] < y_top:
        shift = y_top - node["y"]
        node["y"] = y_top
        shift_subtree(node, shift)
        cur_y += shift

    return max(cur_y, node["y"] + bh), max_right


def shift_subtree(node: dict, dy: int):
    for c in node["children"]:
        c["y"] += dy
        shift_subtree(c, dy)


def draw_tree(draw: ImageDraw.ImageDraw, node: dict, font, pad_x: int = 14, pad_y: int = 8):
    x, y, w, h = node["x"], node["y"], node["box_w"], node["box_h"]

    for child in node["children"]:
        cx, cy, ch = child["x"], child["y"], child["box_h"]
        sx, sy = x + w, y + h // 2
        ex, ey = cx, cy + ch // 2
        mx = (sx + ex) // 2
        draw.line([(sx, sy), (mx, sy), (mx, ey), (ex, ey)], fill="#7F9BC7", width=2)
        draw_tree(draw, child, font, pad_x=pad_x, pad_y=pad_y)

    if node["depth"] == 0:
        fill, outline, fg = "#2F5597", "#1F3864", "#FFFFFF"
    elif node["depth"] == 1:
        fill, outline, fg = "#DCE6F2", "#5B9BD5", "#1B2A4A"
    else:
        fill, outline, fg = "#FFFFFF", "#B4C6E7", "#222222"

    draw.rounded_rectangle([x, y, x + w, y + h], radius=6, fill=fill, outline=outline, width=2)
    draw.text((x + pad_x, y + pad_y), node["text"], fill=fg, font=font)


def main():
    parser = argparse.ArgumentParser(description="将 .posm 族谱思维导图导出为 PNG 图片")
    parser.add_argument("posm_file", help="输入的 .posm 文件路径")
    parser.add_argument("-o", "--output", help="输出的 .png 路径（默认与输入文件同名）")
    parser.add_argument("-s", "--font-size", type=int, default=16, help="字号（默认 16）")
    args = parser.parse_args()

    posm_path = Path(args.posm_file)
    out_path = Path(args.output) if args.output else posm_path.with_suffix(".png")

    raw_root = load_posm_root(posm_path)
    tree = normalize_tree(raw_root, depth=0)
    total = count_nodes(tree)
    print(f"已解析根节点「{tree['text']}」，共 {total} 个节点")

    font = find_cjk_font(args.font_size)
    tmp_draw = ImageDraw.Draw(Image.new("RGB", (10, 10), "#FFFFFF"))

    margin = 40
    pad_x, pad_y = 14, 8
    bottom_y, right_x = layout_tree(
        tree,
        draw=tmp_draw,
        font=font,
        x=margin,
        y_top=margin,
        h_gap=60,
        v_gap=12,
        pad_x=pad_x,
        pad_y=pad_y,
    )

    canvas_w = max(800, right_x + margin)
    canvas_h = max(600, bottom_y + margin)

    # 族谱树通常较多，若高度较大适当控制最大画布防止内存溢出
    if canvas_h > 24000 or canvas_w > 24000:
        print(f"提示：计算画布尺寸为 {canvas_w}x{canvas_h}，建议调小 --font-size（例如 -s 12）")

    img = Image.new("RGB", (canvas_w, canvas_h), "#F7F9FC")
    draw = ImageDraw.Draw(img)
    draw_tree(draw, tree, font, pad_x=pad_x, pad_y=pad_y)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    print(f"成功生成 PNG: {out_path.resolve()}（尺寸 {canvas_w}x{canvas_h}）")


if __name__ == "__main__":
    main()