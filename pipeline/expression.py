"""
Background expression stream using DeepFace + OpenCV during live identity Q&A.
"""
from collections import Counter
import threading
import time
from pipeline.config_loader import init_env

init_env()

try:
    import cv2
    from deepface import DeepFace
    DEEPFACE_AVAILABLE = True
except ImportError:
    DEEPFACE_AVAILABLE = False


_STRESS_EMOTIONS = {"fear", "angry", "disgust"}


def summarize_emotion_counts(
    emotions: list[str], total_frames: int | None = None
) -> dict:
    """Aggregate raw frame emotion predictions into stress, distribution, and presence telemetry."""
    face_frames = len(emotions)
    total = total_frames if total_frames is not None else face_frames
    presence = round(face_frames / max(total, 1), 3) if total else 0.0
    if not face_frames:
        return {
            "dominant_emotion": "unknown",
            "emotion_distribution": {},
            "stress_ratio": 0.0,
            "stress_level": "UNKNOWN",
            "face_presence_ratio": presence,
            "sample_count": 0,
            "total_frames": total,
        }

    counts = Counter(emotions)
    dominant = counts.most_common(1)[0][0]
    stress_count = sum(counts.get(e, 0) for e in _STRESS_EMOTIONS)
    stress_ratio = round(stress_count / face_frames, 3)
    stress_level = (
        "HIGH" if stress_ratio >= 0.50 else "MODERATE" if stress_ratio >= 0.25 else "LOW"
    )
    dist = {k: round(v / face_frames, 3) for k, v in counts.most_common()}
    return {
        "dominant_emotion": dominant,
        "emotion_distribution": dist,
        "stress_ratio": stress_ratio,
        "stress_level": stress_level,
        "face_presence_ratio": presence,
        "sample_count": face_frames,
        "total_frames": total,
    }


def analyze_turn_expression_frames(frames_bgr: list) -> dict:
    """Analyze a list of BGR frames sampled during one mobile/desktop interview turn."""
    total_frames = len(frames_bgr)
    if total_frames == 0:
        return summarize_emotion_counts([], total_frames=0)
    if not DEEPFACE_AVAILABLE:
        return summarize_emotion_counts(["neutral"] * total_frames, total_frames=total_frames)

    emotions: list[str] = []
    for frame in frames_bgr:
        if frame is None or getattr(frame, "size", 0) == 0:
            continue
        try:
            result = DeepFace.analyze(
                frame,
                actions=["emotion"],
                detector_backend="opencv",
                enforce_detection=True,
                silent=True,
            )
            if result:
                emotions.append(str(result[0]["dominant_emotion"]).lower())
        except Exception:
            continue
    return summarize_emotion_counts(emotions, total_frames=total_frames)


class ExpressionStream:
    """Thread-safe webcam emotion monitor synced to active_turn_id."""

    def __init__(self, show_window: bool = False):
        self.active_turn_id = None
        self.log = []
        self._running = False
        self._thread = None
        self.show_window = show_window

    def start(self) -> None:
        if not DEEPFACE_AVAILABLE:
            print("  [expression] DeepFace/OpenCV unavailable — skipping stream.")
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)

    def _loop(self) -> None:
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            print("  [expression] WARNING: Cannot open webcam.")
            return

        while self._running:
            ret, frame = cap.read()
            if not ret:
                time.sleep(0.15)
                continue
            try:
                result = DeepFace.analyze(
                    frame,
                    actions=["emotion"],
                    enforce_detection=False,
                    silent=True,
                )
                label = result[0]["dominant_emotion"]
                conf = float(result[0]["emotion"][label]) / 100.0
                if self.active_turn_id:
                    self.log.append({
                        "turn_id": self.active_turn_id,
                        "emotion": label,
                        "confidence": round(conf, 3),
                        "timestamp_ms": int(time.time() * 1000),
                    })
            except Exception:
                pass

            if self.show_window:
                cv2.imshow("BEA Identity Check - Emotion Monitor", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            else:
                time.sleep(0.4)

        cap.release()
        if self.show_window:
            cv2.destroyAllWindows()

    def get_summary(self) -> dict:
        if not self.log:
            return {}
        turns: dict[str, list[str]] = {}
        for entry in self.log:
            turns.setdefault(entry["turn_id"], []).append(entry["emotion"])
        return {tid: summarize_emotion_counts(emotions) for tid, emotions in turns.items()}
