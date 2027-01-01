from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP = {
    "evaluate.py",
    "evaluate_th19.py",
    "detect/train.py",
    "detect/predict.py",
    "detect/prepare_dataset.py",
    "detect/prepare_th19.py",
    "detect/label_check.py",
    "detect/group_label.py",
    "detect/export_onnx.py",
    "geometry/measure_anchors.py",
    "geometry/layout_truth.py",
    "geometry/pattern_match.py",
    "geometry/wall_truth.py",
}
SKIP_DIRS = {"baseline"}
DATA_FILES = ["buildings.json", "defense_ranges.csv", "anchors_findthisbase.json", "anchors_th19.json",
              "th19_max_counts.json", "building_colors_th19.json", "wall_context_th19.json",
              "wall_looks_th19.npz"]
AUTOPLACE = ["audit.py", "build.py", "cam.py", "digits.py", "droid.py", "edges.py", "fast.py", "feel.py", "fill.py", "flow.py", "holes.py", "learn.py", "main.py", "nav.py",
             "pad.py", "phone.py", "place.py", "quick.py", "screen.py", "split.py", "corner.py", "tray.py", "view.py", "icons.npz", "digits.npz"]
AUTOPLACE_DIRS = ["refs", "nav"]
SAMPLES = ["th19_05.jpg", "th19_03.jpg", "th19_01.jpg"]


def sync_shell(target: Path, force: bool) -> bool:
    src_root = ROOT / "android"
    copied, kept = 0, []
    for src in sorted(p for p in src_root.rglob("*") if p.is_file()):
        rel = src.relative_to(src_root)
        dst = target / rel
        if dst.exists() and dst.read_bytes() == src.read_bytes():
            continue
        if dst.exists() and not force and dst.stat().st_mtime > src.stat().st_mtime:
            kept.append(rel.as_posix())
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        copied += 1
    print(f"安卓外壳：更新 {copied} 个文件")
    for rel in kept:
        print(f"  注意：安卓工程里的 {rel} 比本项目的新，没有覆盖。先把改动搬回 android/，或加 --force")
    return not kept


def copy_python(target: Path) -> int:
    py_dst = target / "coc_vision"
    if py_dst.exists():
        shutil.rmtree(py_dst)
    count = 0
    for src in sorted((ROOT / "coc_vision").rglob("*.py")):
        rel = src.relative_to(ROOT / "coc_vision").as_posix()
        if rel in SKIP or "__pycache__" in rel or rel.split("/")[0] in SKIP_DIRS:
            continue
        dst = py_dst / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        count += 1
    data_dst = target / "data"
    data_dst.mkdir(parents=True, exist_ok=True)
    for name in DATA_FILES:
        shutil.copyfile(ROOT / "data" / name, data_dst / name)
    return count


def copy_autoplace(target: Path) -> int:
    dst = target / "autoplace"
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    (dst / "__init__.py").write_text("", encoding="utf-8")
    names = AUTOPLACE + [f.relative_to(ROOT / "autoplace").as_posix() for d in AUTOPLACE_DIRS
                         for f in sorted((ROOT / "autoplace" / d).iterdir()) if f.suffix in (".png", ".json")]
    for name in names:
        (dst / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / "autoplace" / name, dst / name)
    return len(names)


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--force"]
    force = "--force" in sys.argv[1:]
    target = Path(args[0]) if args else ROOT / "build" / "app"
    main_dir = target / "app" / "src" / "main"
    main_dir.mkdir(parents=True, exist_ok=True)

    shell_ok = sync_shell(target, force)

    count = copy_python(main_dir / "python")
    print(f"Python 代码：{count} 个文件，数据表：{len(DATA_FILES)} 个文件")
    print(f"摆阵：{copy_autoplace(main_dir / 'python')} 个文件")

    assets = main_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name in ("detector.onnx", "detector.json", "editor.onnx", "editor.json"):
        shutil.copyfile(ROOT / "mobile_assets" / name, assets / name)
    print(f"模型：{(assets / 'detector.onnx').stat().st_size / 1e6:.1f} MB")
    walls = ROOT / "mobile_assets" / "walls.onnx"
    if walls.exists():
        shutil.copyfile(walls, assets / walls.name)
        print(f"城墙小模型：{walls.stat().st_size / 1e6:.1f} MB")

    samples = assets / "samples"
    if samples.exists():
        shutil.rmtree(samples)
    samples.mkdir(parents=True)
    for index, name in enumerate(SAMPLES, start=1):
        shutil.copyfile(ROOT / "data" / "screenshots" / name, samples / f"sample{index}.jpg")
    with open(samples / "ATTRIBUTION.txt", "w", encoding="utf-8") as f:
        f.write(
            "Sample images: the project author's own screenshots.\n"
            "The detector was pre-trained on Find This Base, 'Clash of Clans' dataset, Roboflow Universe, CC BY 4.0:\n"
            "https://universe.roboflow.com/find-this-base/clash-of-clans-vop4y\n"
            "Game artwork (c) Supercell. This app is not affiliated with Supercell.\n"
        )
    print(f"示例图：{len(list(samples.glob('*.jpg')))} 张")
    print("已同步到", target)
    return 0 if shell_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
