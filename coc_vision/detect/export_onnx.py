from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from PIL import Image

from coc_vision.detect.predict import DEFAULT_WEIGHTS

ROOT = Path(__file__).resolve().parent.parent.parent
MOBILE_DIR = ROOT / "mobile_assets"


def drop_local_paths(path: Path) -> None:
    import onnx

    model = onnx.load(str(path))
    for row in model.metadata_props:
        if row.key == "description":
            row.value = "Ultralytics YOLO"
        elif "\\" in row.value or "/Users/" in row.value or "/home/" in row.value:
            row.value = ""
    onnx.save(model, str(path))


def export(weights: Path, size: int) -> tuple[Path, Path]:
    from ultralytics import YOLO

    model = YOLO(str(weights))
    onnx_path = Path(model.export(format="onnx", imgsz=size, simplify=False, dynamic=False, half=False))
    names = [model.names[i] for i in range(len(model.names))]

    MOBILE_DIR.mkdir(exist_ok=True)
    target = MOBILE_DIR / "detector.onnx"
    shutil.copyfile(onnx_path, target)
    drop_local_paths(target)
    meta = {
        "names": names,
        "size": size,
        "input": "images",
        "output_shape": [1, 4 + len(names), "N"],
        "source_weights": "/".join(weights.parts[-3:]),
        "license_note": "由 Ultralytics YOLO 训练和导出，受 AGPL-3.0 许可约束；训练数据为 Find This Base（CC BY 4.0），"
        "19 本模型另用作者自己的截图训练",
    }
    meta_path = MOBILE_DIR / "detector.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return target, meta_path


def normalized(layout) -> list[tuple[str, int, int]]:
    if not layout.buildings:
        return []
    min_tx = min(b.tx for b in layout.buildings)
    min_ty = min(b.ty for b in layout.buildings)
    return sorted((b.type, b.tx - min_tx, b.ty - min_ty) for b in layout.buildings)


def check_images(town_hall: int | None) -> list[Path]:
    if town_hall == 19:
        return sorted((ROOT / "data" / "screenshots").glob("th19_*.jpg"))
    from coc_vision.geometry.measure_anchors import RAW_DIR, load_labels

    return [RAW_DIR / split / name for split, name, _ in load_labels() if split == "test"]


def check(weights: Path, onnx_path: Path, meta_path: Path) -> bool:
    from coc_vision.detect.onnx_io import load_model_meta, make_onnxruntime_runner
    from coc_vision.detect.zoom import look_closely
    from coc_vision.geometry.gridfit import anchor_table_for
    from coc_vision.pipeline import recognize

    meta = load_model_meta(meta_path)
    table = anchor_table_for(meta["names"])
    run = make_onnxruntime_runner(onnx_path)
    same = total = 0
    for path in check_images(table.town_hall):
        name = path.name
        image = Image.open(path).convert("RGB")
        by_torch = recognize(image, weights=weights, table=table, with_walls=False)
        looks = look_closely(image, run, meta["names"], table, meta["size"])
        by_onnx = recognize(image, looks=looks, table=table, with_walls=False)
        a = normalized(by_torch.layout)
        b = normalized(by_onnx.layout)
        total += 1
        same += a == b
        mark = "一致" if a == b else f"不一致（只在原模型里 {len(set(a) - set(b))} 个，只在 ONNX 里 {len(set(b) - set(a))} 个）"
        print(f"  {name[:30]:30s} 原模型 {len(a):3d} 个建筑，ONNX {len(b):3d} 个：{mark}")
    print(f"{total} 张图里，阵型完全一致的有 {same} 张")
    return same == total


def main() -> int:
    parser = argparse.ArgumentParser(description="导出 ONNX 并核对")
    parser.add_argument("--weights", default=str(DEFAULT_WEIGHTS))
    parser.add_argument("--size", type=int, default=1280)
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    onnx_path, meta_path = export(Path(args.weights), args.size)
    print("已导出", onnx_path, f"（{onnx_path.stat().st_size / 1e6:.1f} MB）")
    ok = check(Path(args.weights), onnx_path, meta_path)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
