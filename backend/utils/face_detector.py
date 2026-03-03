"""
YOLOv8n-face ONNX face detection utility.

Pure utility — no DB, workflow, or config imports.
Uses onnxruntime-cpu + opencv only; safe to bundle in a PyInstaller .exe.

Model: backend/ai_models/yolov8n-face.onnx
  - Expects input  : [1, 3, 640, 640] float32, normalised 0-1
  - Typical output : [1, 20, 8400]  (4 bbox + 1 conf + 5 kp*3)
                  OR [1, 15, 8400]  (4 bbox + 1 conf + 5 kp*2, no kp scores)
                  OR [1,  5, 8400]  (4 bbox + 1 conf, no landmarks)
  The code auto-detects the format from the output shape.

Landmark order (when present):
  kp0 = left eye, kp1 = right eye, kp2 = nose tip,
  kp3 = mouth-left, kp4 = mouth-right
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
import onnxruntime as ort

logger = logging.getLogger(__name__)

# ── Model path ─────────────────────────────────────────────────────────────────
_DEFAULT_MODEL_PATH = Path(__file__).resolve().parent.parent / "ai_models" / "yolov8n-face.onnx"

# ── Inference constants ────────────────────────────────────────────────────────
_INPUT_SIZE = 640          # YOLOv8n default
_CONF_THRESHOLD = 0.40
_IOU_THRESHOLD  = 0.45
_MAX_FACES = 20  # practical cap — allow N-speaker detection

# Cached session (reused across calls within one process)
_session: Optional[ort.InferenceSession] = None


def _get_session(model_path: str) -> ort.InferenceSession:
    global _session
    if _session is None:
        logger.info(f"Loading face detection model: {model_path}")
        _session = ort.InferenceSession(
            model_path,
            providers=["CPUExecutionProvider"],
        )
    return _session


# ── Data classes ───────────────────────────────────────────────────────────────

@dataclass
class FaceLandmarks:
    nose_tip_x: float       # pixel X of nose tip
    nose_tip_y: float       # pixel Y of nose tip
    eye_mid_x: float        # midpoint between both eye centres (pixels)
    eye_mid_y: float        # midpoint between both eye centres (pixels)
    bbox_center_x: float    # bounding box centre X (backward compat)
    bbox_center_y: float    # bounding box centre Y (backward compat)
    confidence: float


@dataclass
class FrameFaceDetectionResult:
    faces: List[FaceLandmarks] = field(default_factory=list)  # sorted left→right by nose_tip_x
    speaker_a: Optional[FaceLandmarks] = None                 # leftmost face
    speaker_b: Optional[FaceLandmarks] = None                 # rightmost face (None if 1 speaker)
    speakers_count: int = 0
    speakers: List[FaceLandmarks] = field(default_factory=list)  # ALL N faces sorted left→right


# ── Pre/post-processing helpers ────────────────────────────────────────────────

def _letterbox(
    img: np.ndarray, new_size: int
) -> Tuple[np.ndarray, float, Tuple[int, int]]:
    """Resize with letterboxing; return (padded_img, scale, (dw, dh))."""
    h, w = img.shape[:2]
    scale = new_size / max(h, w)
    nh, nw = int(h * scale), int(w * scale)
    resized = cv2.resize(img, (nw, nh))

    dw = (new_size - nw) // 2
    dh = (new_size - nh) // 2

    padded = np.full((new_size, new_size, 3), 114, dtype=np.uint8)
    padded[dh:dh + nh, dw:dw + nw] = resized
    return padded, scale, (dw, dh)


def _nms(boxes: np.ndarray, scores: np.ndarray, iou_thr: float) -> List[int]:
    """Simple CPU NMS; returns kept indices sorted by score descending."""
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = (x2 - x1) * (y2 - y1)
    order = scores.argsort()[::-1]
    keep = []
    while order.size:
        i = order[0]
        keep.append(int(i))
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
        iou = inter / (areas[i] + areas[order[1:]] - inter + 1e-6)
        order = order[1:][iou <= iou_thr]
    return keep


def _parse_output(
    raw: np.ndarray,          # shape [1, num_features, num_anchors]
    scale: float,
    pad: Tuple[int, int],
    orig_w: int,
    orig_h: int,
) -> List[FaceLandmarks]:
    """
    Parse YOLOv8-face ONNX output into FaceLandmarks.

    Handles three output formats detected from num_features:
      >= 15 values: has 5 keypoints (x,y pairs; optional score at every 3rd value)
      == 5 or 6   : bbox + confidence only (no landmarks)
    """
    # raw: [1, F, A] → squeeze to [F, A] → transpose to [A, F]
    preds = raw[0].T                   # [num_anchors, num_features]
    num_features = preds.shape[1]

    has_landmarks = num_features >= 15
    # Stride between keypoint entries: 3 if scores present, 2 if not
    kp_stride = 3 if num_features >= 20 else 2

    # Filter by confidence
    scores = preds[:, 4]
    mask = scores > _CONF_THRESHOLD
    if not mask.any():
        return []

    preds = preds[mask]
    scores = scores[mask]

    # cx,cy,w,h → x1,y1,x2,y2
    cx, cy, bw, bh = preds[:, 0], preds[:, 1], preds[:, 2], preds[:, 3]
    x1 = cx - bw / 2
    y1 = cy - bh / 2
    x2 = cx + bw / 2
    y2 = cy + bh / 2
    boxes_raw = np.stack([x1, y1, x2, y2], axis=1)

    keep = _nms(boxes_raw, scores, _IOU_THRESHOLD)
    keep = keep[:_MAX_FACES]

    dw, dh = pad
    faces: List[FaceLandmarks] = []

    for idx in keep:
        det = preds[idx]
        conf = float(scores[idx])

        # Unpad and unscale bbox to original image coords
        bx1 = (det[0] - dw) / scale
        by1 = (det[1] - dh) / scale
        bx2 = (det[2] - dw) / scale
        by2 = (det[3] - dh) / scale

        bx1 = float(np.clip(bx1, 0, orig_w))
        by1 = float(np.clip(by1, 0, orig_h))
        bx2 = float(np.clip(bx2, 0, orig_w))
        by2 = float(np.clip(by2, 0, orig_h))

        bbox_cx = (bx1 + bx2) / 2
        bbox_cy = (by1 + by2) / 2

        if has_landmarks:
            # kp0 = left eye  (features 5,6[,7])
            # kp1 = right eye (features 5+kp_stride, 6+kp_stride[,...])
            # kp2 = nose tip  (features 5+2*kp_stride, ...)
            def _kp(kp_idx: int) -> Tuple[float, float]:
                base = 5 + kp_idx * kp_stride
                kx = (det[base]     - dw) / scale
                ky = (det[base + 1] - dh) / scale
                return float(np.clip(kx, 0, orig_w)), float(np.clip(ky, 0, orig_h))

            left_eye_x,  left_eye_y  = _kp(0)
            right_eye_x, right_eye_y = _kp(1)
            nose_x,      nose_y      = _kp(2)

            eye_mid_x = (left_eye_x + right_eye_x) / 2
            eye_mid_y = (left_eye_y + right_eye_y) / 2
        else:
            # No landmarks: estimate nose tip as bbox centre, eyes at top ~35%
            nose_x    = bbox_cx
            nose_y    = by1 + (by2 - by1) * 0.45
            eye_mid_x = bbox_cx
            eye_mid_y = by1 + (by2 - by1) * 0.30

        faces.append(FaceLandmarks(
            nose_tip_x=nose_x,
            nose_tip_y=nose_y,
            eye_mid_x=eye_mid_x,
            eye_mid_y=eye_mid_y,
            bbox_center_x=bbox_cx,
            bbox_center_y=bbox_cy,
            confidence=conf,
        ))

    return faces


# ── Public API ─────────────────────────────────────────────────────────────────

def detect_faces_in_frame(
    image_path: str,
    model_path: Optional[str] = None,
) -> FrameFaceDetectionResult:
    """
    Detect faces in a single image using YOLOv8n-face ONNX.

    Returns a FrameFaceDetectionResult with faces sorted left-to-right.
    speaker_a = leftmost, speaker_b = rightmost (None if only 1 face).
    speakers = full list of all detected faces sorted left-to-right.
    """
    resolved_model = model_path or str(_DEFAULT_MODEL_PATH)

    if not os.path.exists(resolved_model):
        logger.error(f"Face model not found: {resolved_model}")
        return FrameFaceDetectionResult()

    img = cv2.imread(image_path)
    if img is None:
        logger.warning(f"Could not load image: {image_path}")
        return FrameFaceDetectionResult()

    orig_h, orig_w = img.shape[:2]

    # Pre-process
    padded, scale, pad = _letterbox(img, _INPUT_SIZE)
    rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    blob = np.transpose(rgb, (2, 0, 1))[np.newaxis]  # [1, 3, H, W]

    # Inference
    session = _get_session(resolved_model)
    input_name = session.get_inputs()[0].name
    raw = session.run(None, {input_name: blob})[0]

    faces = _parse_output(raw, scale, pad, orig_w, orig_h)

    # Sort left-to-right by nose tip X
    faces.sort(key=lambda f: f.nose_tip_x)

    speaker_a = faces[0] if len(faces) >= 1 else None
    speaker_b = faces[-1] if len(faces) >= 2 else None

    return FrameFaceDetectionResult(
        faces=faces,
        speaker_a=speaker_a,
        speaker_b=speaker_b,
        speakers_count=len(faces),
        speakers=list(faces),
    )
