import os
import logging
import numpy as np
import cv2

from backend.services.ai.base import VisionService, FaceDetectionResult

logger = logging.getLogger(__name__)

# Model lives at backend/models/yolov8n-face.onnx
# Export once with: yolo export model=yolov8n-face.pt format=onnx imgsz=640
_DEFAULT_MODEL_PATH = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "ai_models", "yolov8n-face.onnx")
)

_INPUT_SIZE = 640       # YOLOv8 expects 640×640 input
_CONF_THRESHOLD = 0.40  # Minimum face confidence to keep (matches face_detector.py)
_IOU_THRESHOLD = 0.45   # NMS overlap threshold

# YOLOv8-face ONNX output shape: [1, 20, 8400]
# 20 = 4 (cx,cy,w,h) + 1 (confidence) + 15 (5 landmarks × x,y,visibility)
_LANDMARK_NAMES = ["left_eye", "right_eye", "nose", "mouth_left", "mouth_right"]


class ONNXFaceDetectionService(VisionService):
    """
    Local face detection using YOLOv8n-face exported to ONNX.
    Runs fully on CPU via onnxruntime — no API calls, no internet required.

    Model file required at: backend/ai_models/yolov8n-face.onnx
    Export command (run once, developer machine):
        yolo export model=yolov8n-face.pt format=onnx imgsz=640

    Activated via AI_VISION_PROVIDER=onnx in settings.

    NOTE: The pipeline's DETECT_FACES processor uses backend/utils/face_detector.py
    directly (bypassing the provider factory) because it needs FrameFaceDetectionResult
    with per-speaker landmarks, not the generic FaceDetectionResult this service returns.
    This service is available for general vision tasks routed through get_vision_service().
    analyze_frame() is not supported — use AI_VISION_PROVIDER=openai for that.
    """

    def __init__(self, model_path: str = _DEFAULT_MODEL_PATH):
        import onnxruntime as ort

        if not os.path.exists(model_path):
            raise FileNotFoundError(
                f"YOLOv8-face ONNX model not found at: {model_path}\n"
                "Export it with: yolo export model=yolov8n-face.pt format=onnx imgsz=640\n"
                "Then place the .onnx file at backend/models/yolov8n-face.onnx"
            )

        self.session = ort.InferenceSession(
            model_path,
            providers=["CPUExecutionProvider"],
        )
        self.input_name = self.session.get_inputs()[0].name
        logger.info("YOLOv8-face ONNX model loaded from %s", model_path)

    # ------------------------------------------------------------------
    # Preprocessing
    # ------------------------------------------------------------------

    def _preprocess(self, image_path: str):
        """
        Load image, letterbox-resize to 640×640, normalise to [0,1].

        Returns:
            tensor   — float32 ndarray [1, 3, 640, 640]
            scale    — uniform scale factor applied to original image
            pad_x    — horizontal padding added (pixels in 640-space)
            pad_y    — vertical padding added (pixels in 640-space)
            orig_w   — original image width
            orig_h   — original image height
        """
        img = cv2.imread(image_path)
        if img is None:
            raise ValueError(f"Could not read image: {image_path}")

        orig_h, orig_w = img.shape[:2]

        # Scale so the longest side fits in INPUT_SIZE, preserve aspect ratio
        scale = min(_INPUT_SIZE / orig_w, _INPUT_SIZE / orig_h)
        new_w = int(orig_w * scale)
        new_h = int(orig_h * scale)
        resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

        # Pad to exact INPUT_SIZE × INPUT_SIZE with grey (114 is YOLOv8 convention)
        pad_x = (_INPUT_SIZE - new_w) // 2
        pad_y = (_INPUT_SIZE - new_h) // 2
        canvas = np.full((_INPUT_SIZE, _INPUT_SIZE, 3), 114, dtype=np.uint8)
        canvas[pad_y : pad_y + new_h, pad_x : pad_x + new_w] = resized

        # BGR → RGB, HWC → CHW, [0,255] → [0,1], add batch dim
        tensor = canvas[:, :, ::-1].astype(np.float32) / 255.0
        tensor = tensor.transpose(2, 0, 1)
        tensor = np.expand_dims(tensor, axis=0)

        return tensor, scale, pad_x, pad_y, orig_w, orig_h

    # ------------------------------------------------------------------
    # Postprocessing
    # ------------------------------------------------------------------

    def _postprocess(self, raw_output, scale, pad_x, pad_y, orig_w, orig_h):
        """
        Decode YOLOv8-face output into face dicts with pixel coordinates.

        raw_output shape: [1, 20, 8400]
        Each prediction row: [cx, cy, w, h, conf, lm0_x, lm0_y, lm0_v, ..., lm4_x, lm4_y, lm4_v]

        Returns list of face dicts sorted left-to-right (speaker_index 1, 2, ...):
            {
                "x": float,           # bounding box center x (original pixel space)
                "y": float,           # bounding box center y
                "width": float,
                "height": float,
                "confidence": float,
                "landmarks": {
                    "left_eye": [x, y],
                    "right_eye": [x, y],
                    "nose": [x, y],
                    "mouth_left": [x, y],
                    "mouth_right": [x, y],
                },
                "speaker_index": int, # 1 = leftmost face, 2 = next, etc.
            }
        """
        preds = raw_output[0].T  # [8400, N] — N=5 (no landmarks) or N=20 (with landmarks)
        has_landmarks = preds.shape[1] >= 20

        # --- Confidence filter ---
        scores = preds[:, 4]
        mask = scores >= _CONF_THRESHOLD
        preds = preds[mask]
        scores = scores[mask]

        if len(preds) == 0:
            return []

        # --- Convert cx,cy,w,h → x1,y1,x2,y2 (still in 640-space) ---
        cx, cy, bw, bh = preds[:, 0], preds[:, 1], preds[:, 2], preds[:, 3]
        x1 = cx - bw / 2
        y1 = cy - bh / 2
        x2 = cx + bw / 2
        y2 = cy + bh / 2

        # --- NMS ---
        boxes = np.stack([x1, y1, x2, y2], axis=1).astype(np.float32)
        keep = self._nms(boxes, scores, _IOU_THRESHOLD)
        preds = preds[keep]
        scores = scores[keep]

        # --- Scale coordinates back to original image space ---
        faces = []
        for i, pred in enumerate(preds):
            # Unpad then unscale
            bx1 = (pred[0] - pad_x) / scale
            by1 = (pred[1] - pad_y) / scale
            bx2 = (pred[2] - pad_x) / scale
            by2 = (pred[3] - pad_y) / scale

            bx1 = max(0.0, min(bx1, orig_w))
            by1 = max(0.0, min(by1, orig_h))
            bx2 = max(0.0, min(bx2, orig_w))
            by2 = max(0.0, min(by2, orig_h))

            face_w = bx2 - bx1
            face_h = by2 - by1
            center_x = (bx1 + bx2) / 2
            center_y = (by1 + by2) / 2

            # Decode landmarks (only present in 20-channel model exports)
            landmarks = {}
            if has_landmarks:
                for j, name in enumerate(_LANDMARK_NAMES):
                    lm_x = (pred[5 + j * 3] - pad_x) / scale
                    lm_y = (pred[5 + j * 3 + 1] - pad_y) / scale
                    lm_x = max(0.0, min(lm_x, orig_w))
                    lm_y = max(0.0, min(lm_y, orig_h))
                    landmarks[name] = [round(float(lm_x), 1), round(float(lm_y), 1)]

            faces.append({
                "x": round(float(center_x), 1),
                "y": round(float(center_y), 1),
                "width": round(float(face_w), 1),
                "height": round(float(face_h), 1),
                "confidence": round(float(scores[i]), 4),
                "landmarks": landmarks,
            })

        # Sort left-to-right so speaker_index is spatially consistent across frames
        faces.sort(key=lambda f: f["x"])
        for idx, face in enumerate(faces):
            face["speaker_index"] = idx + 1

        return faces

    # ------------------------------------------------------------------
    # NMS
    # ------------------------------------------------------------------

    @staticmethod
    def _nms(boxes, scores, iou_threshold):
        """Pure NumPy Non-Maximum Suppression."""
        x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
        areas = (x2 - x1) * (y2 - y1)
        order = scores.argsort()[::-1]
        keep = []

        while order.size > 0:
            i = order[0]
            keep.append(i)
            xx1 = np.maximum(x1[i], x1[order[1:]])
            yy1 = np.maximum(y1[i], y1[order[1:]])
            xx2 = np.minimum(x2[i], x2[order[1:]])
            yy2 = np.minimum(y2[i], y2[order[1:]])
            inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
            iou = inter / (areas[i] + areas[order[1:]] - inter + 1e-6)
            order = order[1:][iou <= iou_threshold]

        return keep

    # ------------------------------------------------------------------
    # VisionService interface
    # ------------------------------------------------------------------

    async def detect_faces(self, image_path: str) -> FaceDetectionResult:
        tensor, scale, pad_x, pad_y, orig_w, orig_h = self._preprocess(image_path)
        outputs = self.session.run(None, {self.input_name: tensor})
        faces = self._postprocess(outputs[0], scale, pad_x, pad_y, orig_w, orig_h)

        primary_center = None
        if faces:
            # Primary = highest-confidence face (not necessarily speaker_index 1)
            primary = max(faces, key=lambda f: f["confidence"])
            primary_center = (primary["x"], primary["y"])

        logger.debug(
            "Detected %d face(s) in %s | primary_center=%s",
            len(faces), os.path.basename(image_path), primary_center,
        )
        return FaceDetectionResult(faces=faces, primary_face_center=primary_center)

    async def analyze_frame(self, image_path: str, prompt: str) -> str:
        raise NotImplementedError(
            "ONNXFaceDetectionService does not support general frame analysis. "
            "Set AI_VISION_PROVIDER=openai to use analyze_frame."
        )
