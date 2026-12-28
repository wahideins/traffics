"""Pembuat berkas ONNX mungil tanpa paket `onnx`: menulis protobuf langsung.

Model hasilnya mengabaikan gambar dan selalu mengeluarkan tensor tetap bergaya YOLOv8
(1, 4+nc, N) berisi satu kendaraan. Cukup untuk menguji jalur onnxruntime sungguhan:
pemuatan sesi, praproses letterbox, dekode, dan pemetaan koordinat balik.
"""
import struct

import numpy as np


def _varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _field(num, wire, payload):
    return _varint((num << 3) | wire) + payload


def _bytes(num, data):
    return _field(num, 2, _varint(len(data)) + data)


def _str(num, text):
    return _bytes(num, text.encode())


def _int(num, value):
    return _field(num, 0, _varint(value))


def _tensor(name, dims, data_type, raw):
    body = b"".join(_int(1, d) for d in dims) + _int(2, data_type) + _str(8, name) + _bytes(9, raw)
    return body


def _value_info(name, dims):
    shape = b"".join(_bytes(1, _int(1, d)) for d in dims)  # Dimension.dim_value
    tensor_type = _int(1, 1) + _bytes(2, shape)  # elem_type=FLOAT, shape
    return _str(1, name) + _bytes(2, _bytes(1, tensor_type))


def build_constant_yolo_model(*, boxes=((320.0, 320.0, 100.0, 60.0, 2, 0.9),), nc=80, n=8400, size=640,
                              layout="v8"):
    """boxes: (cx, cy, w, h, kelas_coco, skor) pada koordinat masukan model (letterbox)."""
    if layout == "v8":
        out = np.zeros((1, 4 + nc, n), dtype=np.float32)
        for i, (cx, cy, w, h, cls, score) in enumerate(boxes):
            out[0, :4, i] = (cx, cy, w, h)
            out[0, 4 + cls, i] = score
    else:  # end-to-end (1, N, 6): x1,y1,x2,y2,skor,kelas
        out = np.zeros((1, 300, 6), dtype=np.float32)
        for i, (cx, cy, w, h, cls, score) in enumerate(boxes):
            out[0, i] = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, score, cls)

    node = _str(1, "const_out") + _str(2, "output0") + _str(3, "id0") + _str(4, "Identity")
    graph = (
        _bytes(1, node)
        + _str(2, "tiny_yolo")
        + _bytes(5, _tensor("const_out", out.shape, 1, out.tobytes()))
        + _bytes(11, _value_info("images", (1, 3, size, size)))
        + _bytes(12, _value_info("output0", out.shape))
    )
    opset = _str(1, "") + _int(2, 13)
    return _int(1, 8) + _str(2, "tests") + _bytes(7, graph) + _bytes(8, opset)


def build_constant_detr_model(*, boxes=((0.5, 0.5, 0.2, 0.1, 3, 0.9),), nc=91, q=300, size=560):
    """ONNX bergaya RF-DETR: dua keluaran konstan, `dets` (1,Q,4) cx,cy,w,h ternormalisasi dan `labels` (1,Q,C) logit.

    boxes: (cx, cy, w, h, id_kelas, skor) dengan skor dalam 0..1 (diubah ke logit).
    """
    dets = np.zeros((1, q, 4), dtype=np.float32)
    labels = np.full((1, q, nc), -10.0, dtype=np.float32)
    for i, (cx, cy, w, h, cls, score) in enumerate(boxes):
        dets[0, i] = (cx, cy, w, h)
        labels[0, i, cls] = float(np.log(score / (1 - score)))

    def node(src, dst, nid):
        return _bytes(1, _str(1, src) + _str(2, dst) + _str(3, nid) + _str(4, "Identity"))

    graph = (
        node("c_dets", "dets", "n0") + node("c_labels", "labels", "n1")
        + _str(2, "tiny_detr")
        + _bytes(5, _tensor("c_dets", dets.shape, 1, dets.tobytes()))
        + _bytes(5, _tensor("c_labels", labels.shape, 1, labels.tobytes()))
        + _bytes(11, _value_info("input", (1, 3, size, size)))
        + _bytes(12, _value_info("dets", dets.shape))
        + _bytes(12, _value_info("labels", labels.shape))
    )
    opset = _str(1, "") + _int(2, 13)
    return _int(1, 8) + _str(2, "tests") + _bytes(7, graph) + _bytes(8, opset)


def build_constant_seg_model(*, det=(320, 320, 200, 100, 2, 0.9), mask_rect=(220, 270, 420, 370), nc=80, nm=32, n=400, size=640, proto=160):
    """ONNX bergaya YOLOv8-seg: `output0` (1, 4+nc+nm, N) dan `output1` protos (1, nm, P, P), keduanya konstan.

    det: (cx, cy, w, h, id_kelas, skor) pada koordinat masukan model. mask_rect: (x1, y1, x2, y2) bagian
    yang bernilai mask (koordinat masukan model); prototipe 0 bernilai +10 di dalamnya dan -10 di luar,
    dan koefisien objek hanya memilih prototipe 0.
    """
    out0 = np.zeros((1, 4 + nc + nm, n), dtype=np.float32)
    cx, cy, w, h, cls, score = det
    out0[0, 0:4, 0] = (cx, cy, w, h)
    out0[0, 4 + cls, 0] = score
    out0[0, 4 + nc, 0] = 1.0  # koefisien prototipe 0
    protos = np.zeros((1, nm, proto, proto), dtype=np.float32)
    protos[0, 0] = -10.0
    k = proto / float(size)
    x1, y1, x2, y2 = mask_rect
    protos[0, 0, int(y1 * k):int(y2 * k), int(x1 * k):int(x2 * k)] = 10.0

    def node(src, dst, nid):
        return _bytes(1, _str(1, src) + _str(2, dst) + _str(3, nid) + _str(4, "Identity"))

    graph = (
        node("c0", "output0", "n0") + node("c1", "output1", "n1")
        + _str(2, "tiny_seg")
        + _bytes(5, _tensor("c0", out0.shape, 1, out0.tobytes()))
        + _bytes(5, _tensor("c1", protos.shape, 1, protos.tobytes()))
        + _bytes(11, _value_info("images", (1, 3, size, size)))
        + _bytes(12, _value_info("output0", out0.shape))
        + _bytes(12, _value_info("output1", protos.shape))
    )
    opset = _str(1, "") + _int(2, 13)
    return _int(1, 8) + _str(2, "tests") + _bytes(7, graph) + _bytes(8, opset)
