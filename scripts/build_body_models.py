# ruff: noqa: E702
"""Turn the HuBMAP 3D reference organs (GLB, real human scan data, CC BY 4.0) into two small files the portal can draw.

    python -I scripts/build_body_models.py <folder with the .glb files> [--inspect]

Writes web/models/body_f.bin, body_m.bin and their .json indexes. For each organ every mesh is placed with its node transforms, vertices are merged on a fine grid
(vertex clustering) until the organ fits under 60,000 points, and positions are stored as 16-bit integers with 8-bit normals. Shapes are simplified, never reshaped.
Source: HuBMAP CCF 3D Reference Object Library v1.2, https://github.com/hubmapconsortium/ccf-releases/tree/main/v1.2/models (Browne, Schlehlein, Herr II, Quardokus, Bueckle, Borner, 2022).
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "models"
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(path: Path):
    data = path.read_bytes()
    magic, version, _ = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError(f"{path.name}: not a glTF 2 binary")
    off, doc, blob = 12, None, b""
    while off < len(data):
        n, kind = struct.unpack_from("<II", data, off)
        chunk = data[off + 8: off + 8 + n]
        if kind == 0x4E4F534A:
            doc = json.loads(chunk)
        elif kind == 0x004E4942:
            blob = chunk
        off += 8 + n
    return doc, blob


def accessor(doc, blob, i):
    a = doc["accessors"][i]
    v = doc["bufferViews"][a["bufferView"]]
    dtype, k = CT[a["componentType"]], NC[a["type"]]
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    size = np.dtype(dtype).itemsize * k
    stride = v.get("byteStride") or size
    if stride == size:
        return np.frombuffer(blob, dtype, a["count"] * k, start).reshape(a["count"], k)
    raw = np.frombuffer(blob, np.uint8, stride * (a["count"] - 1) + size, start)
    rows = np.stack([raw[j: j + size] for j in range(0, stride * a["count"], stride)])
    return rows.view(dtype).reshape(a["count"], k)


def node_matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    t, q, s = n.get("translation", [0, 0, 0]), n.get("rotation", [0, 0, 0, 1]), n.get("scale", [1, 1, 1])
    x, y, z, w = q
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4); m[:3, :3] = r * np.array(s); m[:3, 3] = t
    return m


def is_vein(name: str) -> bool:
    return any(k in name.lower() for k in ("vein", "vena", "sinus"))


def triangles(path: Path, keep=lambda name: True):
    """(points, triangle indices) of the whole file, every node transform applied."""
    doc, blob = read_glb(path)
    if doc.get("extensionsRequired"):
        raise ValueError(f"{path.name}: needs {doc['extensionsRequired']}")
    pts, tris, base = [], [], 0

    def walk(i, parent):
        nonlocal base
        n = doc["nodes"][i]
        m = parent @ node_matrix(n)
        if "mesh" in n and keep(n.get("name", "")):
            for p in doc["meshes"][n["mesh"]]["primitives"]:
                if p.get("mode", 4) != 4:
                    continue
                v = accessor(doc, blob, p["attributes"]["POSITION"]).astype(float)
                v = v @ m[:3, :3].T + m[:3, 3]
                idx = accessor(doc, blob, p["indices"]).astype(np.int64).ravel() if "indices" in p else np.arange(len(v))
                pts.append(v); tris.append(idx.reshape(-1, 3) + base); base += len(v)
        for c in n.get("children", []):
            walk(c, m)

    for i in doc["scenes"][doc.get("scene", 0)]["nodes"]:
        walk(i, np.eye(4))
    return np.vstack(pts), np.vstack(tris)


def cluster(v, t, cell):
    """Merge all vertices that fall in the same grid cell (their average), drop triangles that collapse or repeat."""
    key = np.floor((v - v.min(0)) / cell).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    n = inv.max() + 1
    out = np.zeros((n, 3)); np.add.at(out, inv, v)
    out /= np.bincount(inv, minlength=n)[:, None]
    f = inv[t]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    _, first = np.unique(np.sort(f, axis=1), axis=0, return_index=True)
    f = f[np.sort(first)]
    used = np.unique(f)
    remap = np.full(n, -1); remap[used] = np.arange(len(used))
    return out[used], remap[f]


def simplify(v, t, max_points, cell):
    while True:
        out, f = cluster(v, t, cell)
        if len(out) <= max_points:
            return out, f
        cell *= 1.18


def normals(v, t):
    n = np.zeros_like(v)
    face = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    for k in range(3):
        np.add.at(n, t[:, k], face)
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]


# organ id in the portal -> (files, most points kept, starting cell in metres)
def plan(sex: str):
    s = sex.upper()
    organs = {"skin": ([f"VH_{s}_Skin"], 26000, 0.006), "heart": ([f"VH_{s}_Heart"], 9000, 0.0016), "lungs": ([f"VH_{s}_Lung"], 12000, 0.0025), "liver": ([f"VH_{s}_Liver"], 5000, 0.003),
              "pancreas": ([f"VH_{s}_Pancreas"], 3000, 0.0015), "kidneys": ([f"VH_{s}_Kidney_L", f"VH_{s}_Kidney_R"], 6000, 0.0018), "brain": ([f"Allen_{s}_Brain"], 16000, 0.0022),
              "arteries": ([f"VH_{s}_Blood_Vasculature"], 24000, 0.0015), "veins": ([f"VH_{s}_Blood_Vasculature"], 24000, 0.0015), "bones": ([f"VH_{s}_Pelvis"], 7000, 0.003),
              "hormones": (["VH_F_Ovary_L", "VH_F_Ovary_R", "VH_F_Uterus"] if s == "F" else ["VH_M_Prostate"], 5000, 0.0012)}
    return organs


def main() -> int:
    src = Path(sys.argv[1])
    inspect = "--inspect" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    for sex in ("f", "m"):
        meshes = {}
        for organ, (files, most, cell) in plan(sex).items():
            keep = {"veins": is_vein, "arteries": lambda name: not is_vein(name)}.get(organ, lambda name: True)      # the vasculature file names each vessel
            parts = [triangles(src / f"{f}.glb", keep) for f in files]
            offs = np.cumsum([0] + [len(p[0]) for p in parts[:-1]])
            v, t = np.vstack([p[0] for p in parts]), np.vstack([p[1] + o for p, o in zip(parts, offs)])
            if inspect:
                print(sex, organ, len(v), len(t), "x %.3f..%.3f y %.3f..%.3f z %.3f..%.3f" % tuple(np.ravel(np.stack([v.min(0), v.max(0)], 1))))
                continue
            meshes[organ] = simplify(v, t, most, cell)
        if inspect:
            continue
        lo = np.min([m[0].min(0) for m in meshes.values()], axis=0); hi = np.max([m[0].max(0) for m in meshes.values()], axis=0)
        centre, half = (lo + hi) / 2, float(np.max(hi - lo) / 2)
        blob, index = bytearray(), {"centre": centre.round(5).tolist(), "half": round(half, 5), "organs": {}}
        for organ, (v, t) in meshes.items():
            n = normals(v, t)
            q = np.round((v - centre) / half * 32767).astype("<i2")
            nb = np.round(n * 127).astype(np.int8)
            entry = {"points": len(v), "triangles": len(t)}
            for name, arr in (("pos", q), ("nor", nb), ("idx", t.astype("<u2"))):
                while len(blob) % 4:
                    blob.append(0)
                entry[name] = [len(blob), int(arr.size)]
                blob.extend(arr.tobytes())
            entry["min"], entry["max"] = v.min(0).round(4).tolist(), v.max(0).round(4).tolist()
            index["organs"][organ] = entry
        (OUT / f"body_{sex}.bin").write_bytes(bytes(blob))
        (OUT / f"body_{sex}.json").write_text(json.dumps(index, separators=(",", ":")), encoding="utf-8")
        print(sex, "points", sum(len(m[0]) for m in meshes.values()), "size %.2f MB" % (len(blob) / 1e6), "height", round(float(hi[1] - lo[1]), 3))
    return 0


if __name__ == "__main__":
    sys.exit(main())
