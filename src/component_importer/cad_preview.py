"""Read-only renderers for EasyEDA's product drawings and colored OBJ meshes."""

from dataclasses import dataclass
import json
import math
import re
from xml.etree import ElementTree as ET

import numpy as np
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage
from PyQt6.QtSvg import QSvgRenderer


def model_id(payload: bytes) -> str:
    shapes = json.loads(payload)["result"]["packageDetail"]["dataStr"]["shape"]
    for shape in shapes:
        if isinstance(shape, str) and shape.startswith("SVGNODE~"):
            attrs = json.loads(shape.partition("~")[2]).get("attrs", {})
            uuid = attrs.get("uuid", "")
            if re.fullmatch(r"[a-fA-F0-9]{32}", uuid):
                return uuid
    return ""


# Qt SVG doesn't apply EasyEDA's CSS selectors for individual PCB layers.
# Map layer colors explicitly and pass only drawing primitives to Qt.
LAYERS = {
    "1": "#ee5549", "2": "#619cf7", "3": "#ffda50", "4": "#79da96",
    "5": "#979da8", "6": "#9b6b64", "7": "#a44991", "8": "#8f57de",
    "10": "#ee5be0", "11": "#d3d8e0", "12": "#ffffff", "19": "#6acae7",
}
PRIMITIVES = {"svg", "g", "path", "line", "circle", "ellipse", "rect", "polyline",
              "polygon", "text", "tspan"}
ATTRIBUTES = {
    "viewBox", "width", "height", "x", "y", "x1", "x2", "y1", "y2", "rx", "ry",
    "cx", "cy", "r", "d", "points", "fill", "fill-rule", "stroke", "stroke-width",
    "stroke-linecap", "stroke-linejoin", "transform", "font-size", "text-anchor",
    "opacity", "display", "visibility", "font-family", "font-weight",
}


def drawing(svg: str, footprint: bool) -> QSvgRenderer:
    if "<!" in svg or len(svg) > 2_000_000:
        raise ValueError("Invalid SVG")
    root = ET.fromstring(svg)
    if root.tag.split("}")[-1] != "svg":
        raise ValueError("Expected SVG")
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
        for child in list(node):
            tag = child.tag.split("}")[-1]
            if tag not in PRIMITIVES or (node is root and tag == "rect" and child.get("stroke") == "none"):
                node.remove(child)
        color = LAYERS.get(node.get("layerid"))
        node.attrib = {k: v for k, v in node.attrib.items()
                       if k in ATTRIBUTES and "url(" not in v.lower()}
        if color and footprint:
            node.attrib.setdefault("stroke", color)
            node.attrib.setdefault("fill", color)
    if not len(root):
        raise ValueError("Empty SVG")
    root.set("stroke-linecap", "round")
    # Use the actual geometry's bounds instead of the large variable margins
    # in the provider's viewBox, especially on small passive footprints.
    group = ET.Element("g", id="geometry")
    group.extend(list(root))
    root[:] = [group]
    renderer = QSvgRenderer()
    if not renderer.load(ET.tostring(root, encoding="utf-8")):
        raise ValueError("Unsupported SVG")
    bounds = renderer.boundsOnElement("geometry")
    if bounds.isValid() and math.isfinite(bounds.width() + bounds.height()):
        pad = max(bounds.width(), bounds.height()) * 0.045
        renderer.setViewBox(bounds.adjusted(-pad, -pad, pad, pad))
    if not renderer.viewBoxF().isValid():
        raise ValueError("Invalid drawing bounds")
    return renderer


def _expand(starts, counts):
    """Expand a list of integer spans to (span index, coordinate) arrays."""
    rows = np.repeat(np.arange(len(counts), dtype=np.int32), counts)
    offsets = starts + counts - np.cumsum(counts, dtype=np.int32)
    return rows, np.arange(len(rows), dtype=np.int32) + offsets[rows]


def _rasterize(image, depth, triangles, colors):
    """Scan-convert batches of triangles and keep the nearest surface per pixel."""
    size = image.shape[0]
    pixels = image.reshape(-1, 3)
    # Split at the middle vertex so each half has two straight edges.
    indices = np.argsort(triangles[:, :, 1], axis=1)
    ordered = np.take_along_axis(triangles, indices[:, :, None], axis=1)
    top, mid, bottom = ordered.transpose(1, 0, 2)
    for start, end in ((top, mid), (mid, bottom)):
        y0 = np.ceil(start[:, 1]).astype(np.int32)
        y1 = np.ceil(end[:, 1]).astype(np.int32)
        faces, y = _expand(y0, y1 - y0)
        if not len(y):
            continue

        def edge(a, b):
            a, b = a[faces], b[faces]
            t = ((y - a[:, 1]) / (b[:, 1] - a[:, 1]))[:, None]
            return a + t * (b - a)

        a, b = edge(start, end), edge(top, bottom)
        left = np.minimum(a[:, 0], b[:, 0])
        right = np.maximum(a[:, 0], b[:, 0])
        x0 = np.ceil(left).astype(np.int32)
        x1 = np.ceil(right).astype(np.int32)
        lines, x = _expand(x0, x1 - x0)
        if not len(x):
            continue
        t = (x - a[lines, 0]) / (b[lines, 0] - a[lines, 0])
        z = a[lines, 2] + t * (b[lines, 2] - a[lines, 2])
        position = y[lines] * size + x
        np.maximum.at(depth, position, z)
        visible = z >= depth[position]
        pixels[position[visible]] = colors[faces[lines[visible]]]


@dataclass
class Mesh:
    vertices: np.ndarray
    faces: np.ndarray
    colors: np.ndarray

    @classmethod
    def parse(cls, raw: bytes):
        vertices, faces, colors, materials = [], [], [], {}
        color = (0.53, 0.59, 0.66)
        material = b""
        for line in raw.splitlines():
            fields = line.split()
            if not fields:
                continue
            key = fields[0]
            if key in (b"v", b"Kd"):
                coords = tuple(map(float, fields[1:4]))
                if len(coords) != 3 or not all(abs(v) < 1e6 for v in coords):
                    raise ValueError("Invalid coordinates")
                if key == b"v":
                    vertices.append(coords)
                else:
                    materials[material] = coords
            elif key == b"newmtl":
                material = fields[1]
            elif key == b"usemtl":
                color = materials.get(fields[1], (0.53, 0.59, 0.66))
            elif key == b"f":
                indices = []
                if len(fields) > 1025:
                    raise ValueError("Invalid polygon")
                for item in fields[1:]:
                    index = int(item.split(b"/", 1)[0])
                    index = index - 1 if index > 0 else len(vertices) + index
                    if not 0 <= index < len(vertices):
                        raise ValueError("Invalid face")
                    indices.append(index)
                for i in range(2, len(indices)):
                    faces.append((indices[0], indices[i - 1], indices[i]))
                    colors.append(color)
            if len(faces) > 150_000 or len(vertices) > 150_000:
                raise ValueError("Preview too large")
        if not faces:
            raise ValueError("Empty model")
        return cls(np.array(vertices), np.array(faces, dtype=np.int32), np.array(colors))

    def render(self, yaw: float, tilt: float, size: int) -> QImage:
        """Orthographic view with diffuse illumination and a specular highlight."""
        angle, pitch = np.radians([yaw, tilt])
        c, s = np.cos(angle), np.sin(angle)
        u, v = np.cos(pitch), np.sin(pitch)
        rotation = np.array([[c, -s, 0], [-s*u, -c*u, v], [s*v, c*v, u]])
        view = self.vertices @ rotation.T
        low, high = view.min(axis=0), view.max(axis=0)
        view -= (low + high) / 2
        view *= 0.88 * size / max((high - low)[:2].max(), 1e-6)
        view[:, :2] += size / 2
        triangles = view[self.faces]
        a, b, c = triangles.transpose(1, 0, 2)
        normals = np.cross(b - a, c - a)
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
        normals[normals[:, 2] < 0] *= -1
        diffuse = 0.48 + 0.73 * np.maximum(0, normals @ [-0.45, -0.55, 0.70])
        shine = 0.24 * np.maximum(0, normals @ [-0.24, -0.30, 0.92]) ** 24
        colors = np.clip(255 * (self.colors * diffuse[:, None] + shine[:, None]), 0, 255)
        image = np.full((size, size, 3), [244, 247, 251], dtype=np.uint8)
        depth = np.full(size * size, -np.inf)
        # Keep temporary arrays bounded even for a large board connector.
        extents = np.ceil(np.ptp(triangles[:, :, :2], axis=1)) + 1
        work = np.cumsum(extents[:, 0] * extents[:, 1])
        if work[-1] > 120 * size * size + 1_000_000:
            raise ValueError("Mesh too complex for preview")
        start = 0
        while start < len(triangles):
            end = int(np.searchsorted(work, work[start] + 240_000))
            _rasterize(image, depth, triangles[start:end], colors[start:end])
            start = end
        return QImage(image.data, size, size, size * 3, QImage.Format.Format_RGB888).copy()


def fit_rect(source: QRectF, target: QRectF, zoom=1.0) -> QRectF:
    scale = zoom * min(target.width() / source.width(), target.height() / source.height())
    rect = QRectF(0, 0, source.width() * scale, source.height() * scale)
    rect.moveCenter(target.center())
    return rect
