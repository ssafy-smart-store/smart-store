"""Convert the pinned Open Images detector on the development PC only."""
from pathlib import Path
import hashlib
import os
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1] / "runtime"
os.environ["YOLO_CONFIG_DIR"] = str(ROOT)
os.environ["YOLO_OFFLINE"] = "True"
os.environ["YOLO_AUTOINSTALL"] = "False"

import cv2
import numpy as np
import torch
from torch import nn
from ultralytics import YOLO

SOURCE = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n-oiv7.pt"
DIGEST = "3851dfbf39ed2a076b1f39215cc22dba64eb5646f282bf964703785b0bed6a41"
CLASSES = ("Human hand", "Human foot", "Footwear", "Glove")


class Presence(nn.Module):
    def __init__(self, head, ids):
        super().__init__()
        self.i, self.f, self.type = head.i, head.f, "Presence"
        self.branches = head.cv3
        for branch in self.branches:
            conv = branch[-1]
            small = nn.Conv2d(conv.in_channels, len(ids), 1)
            small.load_state_dict({"weight": conv.weight[ids], "bias": conv.bias[ids]})
            branch[-1] = small

    def forward(self, features):
        scores = [layer(x).flatten(2) for layer, x in zip(self.branches, features)]
        return torch.cat(scores, dim=2).sigmoid()


def export():
    torch.set_num_threads(2)
    folder = ROOT / "models"
    folder.mkdir(exist_ok=True, parents=True)
    source = folder / "yolov8n-oiv7.pt"
    if not source.exists():
        with urlopen(SOURCE, timeout=60) as reply:
            raw = reply.read(8_000_000)
        if hashlib.sha256(raw).hexdigest() != DIGEST:
            raise ValueError("Unexpected checkpoint")
        source.write_bytes(raw)
    if hashlib.sha256(source.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected checkpoint")
    model = YOLO(str(source)).model.float().eval().fuse()
    labels = {name: i for i, name in model.names.items()}
    ids = [labels[name] for name in CLASSES]
    print(dict(zip(CLASSES, ids)))
    x = torch.rand((1, 3, 256, 320), generator=torch.Generator().manual_seed(1))
    with torch.no_grad():
        expected = model(x)[0][:, [4+i for i in ids], :]
        model.model[-1] = Presence(model.model[-1], ids)
        actual = model(x)
        torch.testing.assert_close(actual, expected, atol=1e-5, rtol=1e-4)
        dest = folder / "parts.onnx"
        torch.onnx.export(model, x, str(dest), opset_version=13, dynamo=False,
                          input_names=["rgb"], output_names=["parts"])
    net = cv2.dnn.readNetFromONNX(str(dest))
    net.setInput(x.numpy())
    np.testing.assert_allclose(net.forward(), expected.numpy(), atol=1e-5, rtol=1e-4)
    print(actual.shape, dest.stat().st_size, hashlib.sha256(dest.read_bytes()).hexdigest())


if __name__ == "__main__":
    export()
