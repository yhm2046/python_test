import argparse
import json
import zipfile
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
#py .\posm2pptx.py .\quan.posm -r 张三 -o .\张三世系图.pptx
# py .\posm2pptx.py .\quan.posm -r 张三 -o .\张三世系图.pptx

def load_posm_root(posm_path: Path) -> dict:
    """从 .posm (ZIP) 中读取 ProcessOn 导图根节点"""
    with zipfile.ZipFile(posm_path, "r") as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        pos_files = [n for n in names if n.lower().endswith(".pos") and n.lower() != "meta.json"]
        raw_text = zf.read(pos_files[0]).decode("utf-8-sig", errors="ignore")
        doc = json.loads(raw_text)

    elements = doc.get("diagram", {}).get("elements", {})
    root = elements.get("root")
    if isinstance(root, dict) and ("title" in root or "children" in root):
        return root

    top_children = elements.get("children", [])
    if top_children and isinstance(top_children[0], dict):
        first = top_children[0]
        if first.get("parent") == "root":
            return {
                "title": elements.get("title") or "全氏族谱",
                "children": first.get("children", []),
            }
        return first
    raise ValueError("未能解析出树根节点")


def find_subnode_by_title(node: dict, target: str) -> dict | None:
    """按人名查找特定分支（例如只导出 '全大陞' 这一支）"""
    if (node.get("title") or "").strip() == target:
        return node
    for child in node.get("children") or []:
        found = find_subnode_by_title(child, target)
        if found:
            return found
    return None


def normalize_tree(raw_node: dict, depth: int = 0) -> dict:
    title = (raw_node.get("title") or "").strip() or ("族谱" if depth == 0 else "未命名")
    children = [
        normalize_tree(c, depth + 1)
        for c in (raw_node.get("children") or [])
        if isinstance(c, dict)
    ]
    return {"text": title, "children": children, "depth": depth}


def get_tree_stats(node: dict) -> tuple[int, int]:
    """返回 (最大深度, 叶子节点总数)"""
    if not node["children"]:
        return node["depth"], 1
    max_d = node["depth"]
    leaves = 0
    for c in node["children"]:
        cd, cl = get_tree_stats(c)
        max_d = max(max_d, cd)
        leaves += cl
    return max_d, leaves


def layout_tree_inches(
    node: dict,
    x: float,
    y_top: float,
    box_w: float,
    box_h: float,
    h_gap: float,
    v_gap: float,
) -> float:
    """计算每个节点在 PPT 幻灯片中的坐标（单位：英寸），返回当前子树底部的 y 值"""
    node["x"] = x
    node["w"] = box_w
    node["h"] = box_h

    kids = node["children"]
    if not kids:
        node["y"] = y_top
        return y_top + box_h

    cur_y = y_top
    for i, child in enumerate(kids):
        cb = layout_tree_inches(child, x + box_w + h_gap, cur_y, box_w, box_h, h_gap, v_gap)
        cur_y = cb + (v_gap if i < len(kids) - 1 else 0)

    first_center = kids[0]["y"] + box_h / 2
    last_center = kids[-1]["y"] + box_h / 2
    node["y"] = (first_center + last_center) / 2 - box_h / 2
    return max(cur_y, node["y"] + box_h)


def add_connector(slide, x1: float, y1: float, x2: float, y2: float):
    """添加 PPT 原生肘形连接线（Elbow Connector），拖动方框时连线自动跟随"""
    conn = slide.shapes.add_connector(
        MSO_CONNECTOR.ELBOW,
        Inches(x1),
        Inches(y1),
        Inches(x2),
        Inches(y2),
    )
    conn.line.color.rgb = RGBColor(107, 138, 190)  # 浅蓝色连接线
    conn.line.width = Pt(1.5)
    return conn


def draw_pptx_tree(slide, node: dict, font_pt: float):
    """递归绘制原生圆角矩形文本框与连接线"""
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]

    # 先绘制当前节点到所有子节点的连接线
    for child in node["children"]:
        cx, cy, ch = child["x"], child["y"], child["h"]
        add_connector(slide, x + w, y + h / 2, cx, cy + ch / 2)
        draw_pptx_tree(slide, child, font_pt)

    # 添加可编辑的圆角矩形框
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(x),
        Inches(y),
        Inches(w),
        Inches(h),
    )
    shape.adjustments[0] = 0.15  # 圆角弧度

    # 样式设置：白底蓝框，还原您截图里的视觉风格
    shape.fill.solid()
    if node["depth"] == 0:
        shape.fill.fore_color.rgb = RGBColor(235, 242, 252)
        shape.line.color.rgb = RGBColor(74, 114, 176)
        shape.line.width = Pt(1.75)
    else:
        shape.fill.fore_color.rgb = RGBColor(255, 255, 255)
        shape.line.color.rgb = RGBColor(143, 170, 220)
        shape.line.width = Pt(1.25)

    # 文本框内文字设置
    tf = shape.text_frame
    tf.word_wrap = False
    tf.margin_left = Inches(0.05)
    tf.margin_right = Inches(0.05)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE

    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = node["text"]
    run.font.name = "微软雅黑"
    run.font.size = Pt(font_pt)
    run.font.bold = (node["depth"] == 0)
    run.font.color.rgb = RGBColor(34, 34, 34)


def export_to_pptx(posm_file: str, output_file: str | None = None, root_name: str | None = None):
    posm_path = Path(posm_file)
    out_path = Path(output_file) if output_file else posm_path.with_suffix(".pptx")

    raw_root = load_posm_root(posm_path)
    if root_name:
        sub = find_subnode_by_title(raw_root, root_name)
        if not sub:
            raise ValueError(f"在文件中未找到名为「{root_name}」的节点")
        raw_root = sub

    tree = normalize_tree(raw_root)
    max_depth, leaf_count = get_tree_stats(tree)
    cols = max_depth + 1

    prs = Presentation()

    # 根据树的大小自动调整幻灯片画布尺寸（最大支持 56 英寸宽/高，保证 100% 清晰不挤在一起）
    margin_x, margin_y = 0.5, 0.5
    box_w = 1.25
    box_h = 0.36
    h_gap = 0.55
    v_gap = 0.14

    needed_w = margin_x * 2 + cols * box_w + max(0, cols - 1) * h_gap
    needed_h = margin_y * 2 + leaf_count * box_h + max(0, leaf_count - 1) * v_gap

    # 限制在 PowerPoint 允许的最大画布尺寸 (56 英寸) 内，如果整本族谱太大自动等比微缩
    max_ppt_inch = 54.0
    scale = 1.0
    if needed_w > max_ppt_inch or needed_h > max_ppt_inch:
        scale = min(max_ppt_inch / needed_w, max_ppt_inch / needed_h)

    box_w *= scale
    box_h *= scale
    h_gap *= scale
    v_gap *= scale
    font_pt = max(7.0, round(12.0 * scale, 1))

    slide_w = max(13.333, margin_x * 2 + cols * box_w + max(0, cols - 1) * h_gap)
    slide_h = max(7.5, margin_y * 2 + leaf_count * box_h + max(0, leaf_count - 1) * v_gap)

    prs.slide_width = Inches(min(56.0, slide_w))
    prs.slide_height = Inches(min(56.0, slide_h))

    blank_layout = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank_layout)

    # 设置与截图一致的浅灰蓝背景
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(247, 249, 252)

    layout_tree_inches(tree, margin_x, margin_y, box_w, box_h, h_gap, v_gap)
    draw_pptx_tree(slide, tree, font_pt)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out_path)
    print(f"已生成可编辑 PPT 树状图: {out_path.resolve()}")
    print(f"起点节点: 「{tree['text']}」 | 共 {cols} 代 | {leaf_count} 条末端分支 | 字号 {font_pt}pt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="将 .posm 族谱转换为原生可编辑的 .pptx 树状图")
    parser.add_argument("posm_file", help="输入的 .posm 文件路径")
    parser.add_argument("-o", "--output", help="输出的 .pptx 文件路径")
    parser.add_argument("-r", "--root", help="可选：指定某个祖先名字作为起点导出局部树状图（例如：全大陞）")
    args = parser.parse_args()

    export_to_pptx(args.posm_file, args.output, args.root)