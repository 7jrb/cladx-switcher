"""Render a QML scene and put it next to a crop of a Codex reference sheet.

    python tools/design/compare.py SCENE.qml REF.png x,y,w,h OUT.png [--scale 1.0]

The scene's root Item is placed in a window the size of the crop (times --scale), rendered by
the GPU, grabbed, and saved as OUT.png: reference on top, our render below, plus a heat-map of
the per-pixel difference. Prints a 0-100 similarity score (100 = identical pixels).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[2]


def render(scene: Path, w: int, h: int, out: Path) -> None:
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"   # 1 QML px = 1 image px
    from PySide6.QtCore import QSize, QTimer, QUrl
    from PySide6.QtGui import QColor, QGuiApplication
    from PySide6.QtQuick import QQuickView

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    view = QQuickView()
    view.engine().addImportPath(str(ROOT / "qml"))
    sys.path.insert(0, str(ROOT / "app"))
    import qml_icons
    qml_icons.install(view.engine())
    view.setColor(QColor("#0B090B"))
    view.setResizeMode(QQuickView.ResizeMode.SizeViewToRootObject)
    view.setSource(QUrl.fromLocalFile(str(scene)))
    for err in view.errors():
        print("QML:", err.toString(), flush=True)
    root = view.rootObject()
    root.setWidth(w)
    root.setHeight(h)
    view.resize(min(w, 900), min(h, 700))
    view.show()
    keep = {}

    def grab() -> None:
        # grabToImage renders the item at its full size even when the window is smaller
        res = root.grabToImage(QSize(w, h))
        keep["r"] = res
        res.ready.connect(lambda: (res.image().save(str(out)), os._exit(0)))

    QTimer.singleShot(1800, grab)
    QTimer.singleShot(20000, lambda: os._exit(3))
    app.exec()


def main() -> None:
    scene, ref, crop, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
    scale = float(sys.argv[sys.argv.index("--scale") + 1]) if "--scale" in sys.argv else 1.0
    x, y, w, h = (int(v) for v in crop.split(","))
    rw, rh = int(w * scale), int(h * scale)   # display size; the scene itself renders at crop size
    ours = out.with_suffix(".ours.png")
    if "--child" in sys.argv:
        render(scene, w, h, ours)
        return
    import subprocess
    subprocess.run([sys.executable, __file__, *sys.argv[1:], "--child"], check=False, timeout=60)
    a = Image.open(ref).convert("RGB").crop((x, y, x + w, y + h)).resize((rw, rh), Image.LANCZOS)
    b = Image.open(ours).convert("RGB").resize((rw, rh), Image.LANCZOS)
    diff = ImageChops.difference(a, b)
    score = 100.0 - (sum(ImageOps.grayscale(diff).get_flattened_data()) / (rw * rh * 255.0)) * 100.0
    ga, gb = ImageOps.grayscale(a).get_flattened_data(), ImageOps.grayscale(b).get_flattened_data()
    gd = ImageOps.grayscale(diff).get_flattened_data()
    drawn = [k for k in range(len(ga)) if ga[k] > 30 or gb[k] > 30]
    honest = 100.0 - (sum(gd[k] for k in drawn) / (max(1, len(drawn)) * 255.0)) * 100.0
    heat = ImageOps.autocontrast(ImageOps.grayscale(diff)).convert("RGB")
    sheet = Image.new("RGB", (rw, rh * 3 + 66), (24, 20, 22))
    d = ImageDraw.Draw(sheet)
    for i, (img, cap) in enumerate(((a, "CODEX reference"), (b, f"OUR CODE  (drawn pixels {honest:.1f}  /  whole image {score:.1f})"), (heat, "difference"))):
        top = i * (rh + 22)
        d.text((8, top + 4), cap, fill=(240, 220, 200))
        sheet.paste(img, (0, top + 20))
    sheet.save(out)
    print(f"drawn-pixels {honest:.1f}   whole-image {score:.1f}  ->  {out}")


if __name__ == "__main__":
    main()
