
import os
import cv2
import torch
import torch.nn as nn
import numpy as np

from torchvision import models
import tempfile
import threading
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles


# Device configuration
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# Model configuration
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "video_bilstm_model.pth")
NUM_FRAMES = 16
INPUT_SIZE = 1280
HIDDEN_SIZE = 256
NUM_LAYERS = 2
NUM_CLASSES = 10

print("Using device:", device)



class VideoBiLSTM(nn.Module):

    def __init__(
        self,
        input_size=1280,
        hidden_size=256,
        num_layers=2,
        num_classes=10,
        dropout=0.3
    ):
        super(VideoBiLSTM, self).__init__()

        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            bidirectional=True,
            dropout=dropout
        )

        self.dropout = nn.Dropout(dropout)

        self.fc = nn.Linear(hidden_size * 2, num_classes)

    def forward(self, x):

        lstm_out, (hidden, cell) = self.lstm(x)

        forward_hidden = hidden[-2]
        backward_hidden = hidden[-1]

        combined = torch.cat(
            (forward_hidden, backward_hidden),
            dim=1
        )

        combined = self.dropout(combined)

        output = self.fc(combined)

        return output

# Load the saved checkpoint
checkpoint = torch.load(
    MODEL_PATH,
    map_location=device,
    weights_only=False
)
# Load MobileNetV2 feature extractor
mobilenet = models.mobilenet_v2(weights=None)
mobilenet.classifier = nn.Identity()

mobilenet.load_state_dict(
    checkpoint["mobilenet_state_dict"]
)

mobilenet = mobilenet.to(device)
mobilenet.eval()


# Load the trained BiLSTM model
model = VideoBiLSTM(
    input_size=checkpoint["input_size"],
    hidden_size=checkpoint["hidden_size"],
    num_layers=checkpoint["num_layers"],
    num_classes=checkpoint["num_classes"]
)

model.load_state_dict(checkpoint["model_state_dict"])

model = model.to(device)
model.eval()


# Load class mappings
class_to_idx = checkpoint["class_to_idx"]
idx_to_class = checkpoint["idx_to_class"]

print("Both models loaded successfully!")
print("Classes:", list(class_to_idx.keys()))



def extract_video_frames(video_path):

    # Open the video
    cap = cv2.VideoCapture(video_path)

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

    # Convert NumPy array to PyTorch tensor
    frames_tensor = torch.from_numpy(frames)

    # Change shape from (16, 224, 224, 3) to (16, 3, 224, 224)
    frames_tensor = frames_tensor.permute(0, 3, 1, 2)

    # Normalize pixel values between 0 and 1
    frames_tensor = frames_tensor.float() / 255.0

    # ImageNet normalization
    mean = torch.tensor(
        [0.485, 0.456, 0.406]
    ).view(1, 3, 1, 1)

    std = torch.tensor(
        [0.229, 0.224, 0.225]
    ).view(1, 3, 1, 1)

    frames_tensor = (frames_tensor - mean) / std

    return frames_tensor


def extract_video_features(frames):

    # Preprocess video frames
    frames_tensor = preprocess_frames(frames).to(device)

    # Extract features using MobileNetV2
    with torch.no_grad():

        features = mobilenet(frames_tensor)

    # Return features in NumPy format
    return features.cpu().numpy()


def predict_video(video_path):
    frames = extract_video_frames(video_path)
    features = extract_video_features(frames)
    features_tensor = torch.tensor(features, dtype=torch.float32).unsqueeze(0).to(device)

    with torch.no_grad():
        probabilities = torch.softmax(model(features_tensor), dim=1)[0]

    predicted_idx = int(torch.argmax(probabilities).item())
    scores = {idx_to_class[i]: p * 100 for i, p in enumerate(probabilities.tolist())}
    return idx_to_class[predicted_idx], scores[idx_to_class[predicted_idx]], scores


# ---------- REST API ----------
ALLOWED = [".mp4", ".avi", ".mov", ".mkv", ".webm"]
MAX_MB = 100
inference_lock = threading.Lock()  # one inference at a time
app = FastAPI(title="Video Action Recognition")


@app.get("/health")
def health():
    return {"status": "ok", "device": str(device), "formats": ALLOWED, "max_mb": MAX_MB}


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
