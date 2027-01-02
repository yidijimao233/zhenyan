from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw

from coc_vision.detect.onnx_io import detect_with_runner
from coc_vision.schema import Detection

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_WEIGHTS = ROOT / "runs" / "th19_skin_try" / "weights" / "last.pt"
TH13_WEIGHTS = ROOT / "runs" / "findthisbase_s" / "weights" / "best.pt"

_model_cache: dict[str, object] = {}
_runner_cache: dict[str, object] = {}


def load_model(weights: str | Path = DEFAULT_WEIGHTS):
    key = str(weights)
    if key not in _model_cache:
        from ultralytics import YOLO

        _model_cache[key] = YOLO(key)
    return _model_cache[key]


def model_names(weights: str | Path = DEFAULT_WEIGHTS) -> list[str]:
    names = load_model(weights).names
    return [names[i] for i in sorted(names)]


def make_runner(weights: str | Path = DEFAULT_WEIGHTS):
    key = str(weights)
    if key not in _runner_cache:
        import torch

        device = "cuda" if torch.cuda.is_available() else "cpu"
        net = load_model(weights).model.to(device).float().eval()

        def run(array):
            with torch.inference_mode():
                out = net(torch.from_numpy(array).to(device))
            return (out[0] if isinstance(out, (tuple, list)) else out).float().cpu().numpy()

        _runner_cache[key] = run
    return _runner_cache[key]


def detect(
    image: Image.Image,
    weights: str | Path = DEFAULT_WEIGHTS,
    conf: float = 0.25,
    imgsz: int = 1280,
) -> list[Detection]:
    return detect_with_runner(image, make_runner(weights), model_names(weights), size=imgsz, conf=conf)


def look(image: Image.Image, weights: str | Path = DEFAULT_WEIGHTS, table=None):
    from coc_vision.detect.zoom import look_closely
    from coc_vision.geometry.gridfit import anchor_table_for

    names = model_names(weights)
    return look_closely(image, make_runner(weights), names, table or anchor_table_for(names))


def draw_detections(image: Image.Image, detections: list[Detection]) -> Image.Image:
    canvas = image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    for d in detections:
        draw.rectangle([d.x1, d.y1, d.x2, d.y2], outline=(255, 40, 40), width=3)
        draw.text((d.x1 + 2, d.y1 - 12), f"{d.cls} {d.conf:.2f}", fill=(255, 255, 0))
    return canvas


def main() -> None:
    parser = argparse.ArgumentParser(description="在一张截图上检测建筑")
    parser.add_argument("image")
    parser.add_argument("--weights", default=str(DEFAULT_WEIGHTS))
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--out", default=None, help="把画了框的图存到这里")
    args = parser.parse_args()

    image = Image.open(args.image)
    detections = detect(image, weights=args.weights, conf=args.conf)
    print(f"检测到 {len(detections)} 个建筑")
    for d in sorted(detections, key=lambda d: -d.conf):
        print(f"  {d.cls:24s} conf={d.conf:.2f} box=({d.x1:.0f},{d.y1:.0f},{d.x2:.0f},{d.y2:.0f})")
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        draw_detections(image, detections).save(out)
        print("已保存", out)


if __name__ == "__main__":
    main()
