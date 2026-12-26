
# Render version of app.py: same trained model, run with ONNX Runtime to save memory.
import os
import cv2
import numpy as np
import onnxruntime as ort
import tempfile
import threading
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
NUM_FRAMES = 16
BATCH = 4
CLASSES = ["Basketball", "Biking", "CricketShot", "FrontCrawl", "JumpingJack",
           "Lunges", "PullUps", "PushUps", "TennisSwing", "WalkingWithDog"]

cv2.setNumThreads(1)


def load(name):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    return ort.InferenceSession(os.path.join(BASE_DIR, name), options,
                                providers=["CPUExecutionProvider"])


mobilenet = load("mobilenet.onnx")
bilstm = load("bilstm.onnx")


def extract_video_frames(video_path):

    # Open the video
    cap = cv2.VideoCapture(video_path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    if total_frames <= 0:
        cap.release()
        raise ValueError("Unable to read video.")

    # Select 16 equally spaced frames
    frame_indices = np.linspace(
        0, total_frames - 1, NUM_FRAMES, dtype=int
    )

    frames = []

    for frame_idx in frame_indices:

        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)

        success, frame = cap.read()

        if success:

            # Convert BGR to RGB
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            # Resize frame
            frame = cv2.resize(frame, (224, 224))

            frames.append(frame)

    cap.release()

    if len(frames) == 0:
        raise ValueError("No readable frames found.")

    # Pad missing frames
    while len(frames) < NUM_FRAMES:
        frames.append(frames[-1].copy())

    return np.array(frames[:NUM_FRAMES])


def preprocess_frames(frames):
    # (N, 224, 224, 3) -> (N, 3, 224, 224), scaled and ImageNet-normalized
    x = frames.transpose(0, 3, 1, 2).astype(np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 3, 1, 1)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 3, 1, 1)
    return (x - mean) / std


def predict_video(video_path):
    frames = extract_video_frames(video_path)
    features = np.concatenate([
        mobilenet.run(None, {"frames": preprocess_frames(frames[i:i + BATCH])})[0]
        for i in range(0, NUM_FRAMES, BATCH)
    ])
    logits = bilstm.run(None, {"features": features[None]})[0][0]
    exp = np.exp(logits - logits.max())
    probabilities = exp / exp.sum()

    scores = {name: float(p) * 100 for name, p in zip(CLASSES, probabilities)}
    label = CLASSES[int(probabilities.argmax())]
    return label, scores[label], scores


# ---------- REST API ----------
ALLOWED = [".mp4", ".avi", ".mov", ".mkv", ".webm"]
MAX_MB = 100
inference_lock = threading.Lock()  # one inference at a time
app = FastAPI(title="Video Action Recognition")


@app.get("/health")
def health():
    return {"status": "ok", "device": "cpu", "formats": ALLOWED, "max_mb": MAX_MB}


@app.post("/predict")
def predict(file: UploadFile = File(...)):  # sync: runs in a worker thread
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED:
        raise HTTPException(400, "Unsupported format. Use " + ", ".join(ALLOWED))
    path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            path, size = tmp.name, 0
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_MB * 1024 * 1024:
                    raise HTTPException(413, f"File is larger than {MAX_MB} MB.")
                tmp.write(chunk)
        if size == 0:
            raise HTTPException(400, "The file is empty.")
        with inference_lock:
            label, confidence, scores = predict_video(path)
        return {"success": True, "predicted_class": label,
                "confidence": confidence, "probabilities": scores}
    except HTTPException:
        raise
    except (ValueError, cv2.error):
        raise HTTPException(422, "Could not read frames from this video. Try an MP4.")
    except Exception as error:
        print("Prediction failed:", repr(error))
        raise HTTPException(500, "Prediction failed. Check the server log.")
    finally:
        if path and os.path.exists(path):
            os.remove(path)


# Mounted last so the API routes take priority
app.mount("/", StaticFiles(directory=os.path.join(BASE_DIR, "frontend"), html=True), name="frontend")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
