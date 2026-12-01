"""Computer-vision clean-up for phone photos and crooked scans (OpenCV).

1. find the paper in the photo and undo the perspective (four-corner warp),
2. estimate small skew angles with a projection-profile search and straighten,
3. equalise uneven lighting (CLAHE) and remove salt-and-pepper noise.
"""
import cv2
import numpy as np
from PIL import Image


def _order(pts):
    pts = pts.reshape(4, 2).astype("float32")
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype="float32")


def find_document_quad(gray):
    """Return the 4 corners of the document if it is clearly separated from the background, else None."""
    h, w = gray.shape
    scale = 900 / max(h, w)
    small = cv2.resize(gray, (int(w * scale), int(h * scale))) if scale < 1 else gray.copy()
    scale = min(scale, 1.0)
    area = small.shape[0] * small.shape[1]
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    candidates = []
    _, otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    edges = cv2.dilate(cv2.Canny(blur, 40, 120), np.ones((5, 5), np.uint8))
    for mask in (otsu, edges):
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
            a = cv2.contourArea(c)
            if not (0.2 * area < a < 0.97 * area):
                continue
            approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
            if len(approx) == 4 and cv2.isContourConvex(approx):
                candidates.append((a, approx))
    if not candidates:
        return None
    quad = max(candidates, key=lambda t: t[0])[1]
    return _order(quad) / scale


def warp(gray, quad):
    tl, tr, br, bl = quad
    width = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
    height = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
    dst = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype="float32")
    m = cv2.getPerspectiveTransform(quad.astype("float32"), dst)
    return cv2.warpPerspective(gray, m, (width, height), flags=cv2.INTER_CUBIC, borderValue=255)


def estimate_skew(gray, limit=12.0):
    """Angle (degrees) that maximises the variance of the horizontal ink profile."""
    h, w = gray.shape
    scale = 800 / w if w > 800 else 1.0
    small = cv2.resize(gray, (int(w * scale), int(h * scale))) if scale < 1 else gray
    _, ink = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    center = (ink.shape[1] / 2, ink.shape[0] / 2)

    def score(angle):
        m = cv2.getRotationMatrix2D(center, angle, 1.0)
        rot = cv2.warpAffine(ink, m, (ink.shape[1], ink.shape[0]), flags=cv2.INTER_NEAREST)
        return float(np.var(rot.sum(axis=1)))

    if ink.mean() < 0.5:          # (almost) blank page: nothing to align on
        return 0.0
    base = score(0.0)
    coarse = max(np.arange(-limit, limit + 0.01, 1.0), key=score)
    fine = max(np.arange(coarse - 1.0, coarse + 1.01, 0.1), key=score)
    if score(fine) <= base * 1.02:  # not clearly better than leaving it alone
        return 0.0
    return round(float(fine), 2)


def rotate(gray, angle):
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(gray, m, (nw, nh), flags=cv2.INTER_CUBIC, borderValue=255)


def enhance(gray):
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    out = clahe.apply(gray)
    # only denoise when there is visible speckle, it costs a little sharpness
    noise = float(np.mean(cv2.absdiff(gray, cv2.medianBlur(gray, 3))))
    if noise > 6:
        out = cv2.medianBlur(out, 3)
    return out


def clean(pil_gray):
    """PIL grayscale in -> (PIL grayscale out, info dict)."""
    g = np.array(pil_gray)
    info = {"perspective": False, "skew": 0.0}
    quad = find_document_quad(g)
    if quad is not None:
        g = warp(g, quad)
        info["perspective"] = True
    angle = estimate_skew(g)
    if abs(angle) >= 0.3:
        g = rotate(g, angle)
        info["skew"] = angle
    g = enhance(g)
    return Image.fromarray(g), info
