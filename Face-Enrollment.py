import cv2
import mediapipe as mp
import time
import os
import sys
import math
import json
import shutil
import subprocess
import threading
import numpy as np
import warnings
from collections import deque
from deepface import DeepFace

warnings.filterwarnings("ignore")

USER_DB           = "User_Database"
CAM_W, CAM_H      = 320, 240
IMAGES_TO_AVERAGE = 5     
CAL_SAMPLES       = 5     

CAL_MULTIPLIER    = 3.0
CAL_MAX_CAP       = 0.55  
CAL_MIN_FLOOR     = 0.50  
GRACE             = 10.0

PHASES = [
    (17,  "STRAIGHT", "Phase 1/4: Look STRAIGHT at the camera"),
    (34,  "LEFT",     "Phase 2/4: Turn head slowly to your LEFT"),
    (50,  "RIGHT",    "Phase 3/4: Turn head slowly to your RIGHT"),
]
POSE_BLOCKS = [
    ("straight",  0,  16),
    ("left",     17,  33),
    ("right",    34,  49),
]

os.makedirs(USER_DB, exist_ok=True)

def find_usb_camera():
    try:
        result = subprocess.check_output(['v4l2-ctl', '--list-devices'], text=True)
        for block in result.split('\n\n'):
            if 'USB' in block or 'FINGERS' in block:
                for line in block.split('\n'):
                    if '/dev/video' in line:
                        return int(line.strip().replace('/dev/video', ''))
    except Exception: pass
    return 0

def crop_face(frame, landmarks):
    h, w, _ = frame.shape
    xc = [int(lm.x * w) for lm in landmarks]
    yc = [int(lm.y * h) for lm in landmarks]
    x1, x2 = max(0, min(xc)), min(w, max(xc))
    y1, y2 = max(0, min(yc)), min(h, max(yc))
    pad_x, pad_y = int((x2-x1)*0.15), int((y2-y1)*0.15)
    crop = frame[max(0, y1-pad_y):min(h, y2+pad_y), max(0, x1-pad_x):min(w, x2+pad_x)]
    return crop if crop.size > 0 else frame

def get_head_pose(landmarks, w, h):
    nx  = landmarks[1].x   * w
    lx  = landmarks[234].x * w
    rx  = landmarks[454].x * w
    yaw = (nx - lx) / (rx - nx + 0.0001)
    if yaw > 2.0: return "LEFT"
    if yaw < 0.5: return "RIGHT"
    return "STRAIGHT"

def calculate_ear(eye_idx, landmarks, w, h):
    pts = [(int(landmarks[i].x * w), int(landmarks[i].y * h)) for i in eye_idx]
    def d(a, b): return math.hypot(b[0]-a[0], b[1]-a[1])
    horiz = d(pts[0], pts[3])
    return 0.0 if horiz == 0 else (d(pts[1], pts[5]) + d(pts[2], pts[4])) / (2.0 * horiz)

def l2_normalize(v):
    n = np.sqrt(np.dot(v, v))
    return v / n if n > 0 else v

def flush(cap, n=10):
    for _ in range(n): cap.grab()

def embed(img_path):
    return np.array(DeepFace.represent(
        img_path         = img_path,
        model_name       = "Facenet512",
        detector_backend = "skip", 
        enforce_detection= False
    )[0]['embedding'])

def average_vector(paths):
    vecs = []
    for p in paths:
        if not os.path.exists(p): continue
        try: vecs.append(embed(p))
        except Exception: pass
    if not vecs: return None
    return l2_normalize(np.mean(vecs, axis=0))

print("\n" + "="*50)
print(" SECURE BIOMETRIC ENROLLMENT (MAX SECURITY EDITION)")
print("="*50)

user_id     = input("\nEnter New User ID: ").strip()
user_folder = os.path.join(USER_DB, user_id)

if os.path.exists(user_folder):
    print(f"[ERROR] '{user_id}' already exists. Delete first.")
    sys.exit()

def abort(reason):
    print(f"\n[ERROR] Aborted: {reason}")
    if os.path.exists(user_folder): shutil.rmtree(user_folder)
    print("[SYSTEM] Cleaned up. Try again.")
    if 'cap' in globals() and cap.isOpened(): cap.release()
    sys.exit()

model_ready = threading.Event()
def _load_model():
    DeepFace.build_model("Facenet512")
    model_ready.set()
threading.Thread(target=_load_model, daemon=True).start()
print("\n[SYSTEM] Loading Facenet512 in background...")

mp_face_mesh = mp.solutions.face_mesh
face_mesh    = mp_face_mesh.FaceMesh(max_num_faces=1, refine_landmarks=True)
cam_index    = find_usb_camera()

cap = cv2.VideoCapture(cam_index)
cap.set(cv2.CAP_PROP_BUFFERSIZE,   1)
cap.set(cv2.CAP_PROP_FRAME_WIDTH,  CAM_W)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_H)

os.makedirs(user_folder, exist_ok=True)

count          = 0
active_phase   = None
bad_pose_start = None

print("\nStarting in 3 seconds. Do the 3 head poses as instructed.\n")
time.sleep(3)
flush(cap)

while count < 50:
    target, instruction = "", ""
    for limit, pose, inst in PHASES:
        if count < limit:
            target, instruction = pose, inst
            break

    if target != active_phase:
        active_phase   = target
        bad_pose_start = None
        print(f"\n>>> {instruction} <<<")
        flush(cap)
        time.sleep(1)
        continue

    ret, frame = cap.read()
    if not ret: continue

    result = face_mesh.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

    if not result.multi_face_landmarks:
        if bad_pose_start is None: bad_pose_start = time.time()
        left = GRACE - (time.time() - bad_pose_start)
        if left <= 0: abort("Timeout — no face detected.")
        sys.stdout.write(f"\r    No face. Move closer. {left:.1f}s left   ")
        sys.stdout.flush()
        continue

    for lm in result.multi_face_landmarks:
        h, w, _ = frame.shape
        pose    = get_head_pose(lm.landmark, w, h)
        correct = (target == "STRAIGHT" or pose == target)

        if not correct:
            if bad_pose_start is None: bad_pose_start = time.time()
            left = GRACE - (time.time() - bad_pose_start)
            if left <= 0: abort(f"Timeout — could not hold {target}.")
            sys.stdout.write(f"\r    Turn {target} (now: {pose}). {left:.1f}s left   ")
            sys.stdout.flush()
        else:
            bad_pose_start = None
            sys.stdout.write(f"\r    {instruction} — {count+1}/50       ")
            sys.stdout.flush()
            
            cropped_face = crop_face(frame, lm.landmark)
            cv2.imwrite(f"{user_folder}/{user_id}_{count}.jpg", cropped_face)
            count += 1
            time.sleep(0.03)

print(f"\n\n[SUCCESS] 50 frames captured.")

# ---------------------------------------------------------
# PHASE 2: 3-Pose Maximum Security Anti-Fraud Check
# ---------------------------------------------------------
print("\n[PHASE 4] Running 3-Pose High-Security Anti-Fraud Check...")
if not model_ready.is_set():
    model_ready.wait()

existing_users = [u for u in os.listdir(USER_DB) if u != user_id and os.path.isdir(os.path.join(USER_DB, u))]

if not existing_users:
    print("[SUCCESS] Database is empty. Proceeding.\n")
else:
    # Check all 3 primary angles (Straight, Left, Right)
    fraud_images = [
        f"{user_folder}/{user_id}_0.jpg",
        f"{user_folder}/{user_id}_17.jpg",
        f"{user_folder}/{user_id}_34.jpg"
    ]
    
    is_fraud = False
    for img_path in fraud_images:
        if not os.path.exists(img_path): continue
        live_vec = l2_normalize(embed(img_path))
        
        for existing_user in existing_users:
            master_path = os.path.join(USER_DB, existing_user, f"{existing_user}_masters.json")
            if os.path.exists(master_path):
                data = json.load(open(master_path))
                for pose, meta in data.items():
                    dist = np.linalg.norm(np.array(meta["vector"]) - live_vec)
                    if dist < 0.45: 
                        is_fraud = True
                        break
            if is_fraud: break
        if is_fraud: break

    if is_fraud:
        abort("Face already registered to another user!")
    print("[SUCCESS] Unique face verified across all 3 poses.\n")


print("\n" + "-"*50)
print(" PHASE 5/5: BLINK CALIBRATION & HEAVY MATH")
print("-"*50)
print(f" Blink {CAL_SAMPLES} times when you see EAR:.")

master_vectors = []
master_meta    = {}
master_done    = threading.Event()
master_error   = [None]

def _compute_masters():
    for pose_name, start, end in POSE_BLOCKS:
        indices   = np.linspace(start, end, IMAGES_TO_AVERAGE, dtype=int).tolist()
        img_paths = [f"{user_folder}/{user_id}_{i}.jpg" for i in indices]
        vec = average_vector(img_paths)
        if vec is None:
            master_error[0] = f"Failed to compute {pose_name} vector."
            master_done.set()
            return
        master_vectors.append(vec)
        master_meta[pose_name] = {"indices": indices, "vector": vec.tolist()}
    master_done.set()

# INSTANT TRIGGER: Background math starts exactly here, while the blink loop begins
threading.Thread(target=_compute_masters, daemon=True).start()

flush(cap)
frame_buffer = deque(maxlen=10)
cooldown     = 0
blink_frames = [] 
n            = 0

while n < CAL_SAMPLES:
    ret, frame = cap.read()
    if not ret: break

    if cooldown > 0:
        cooldown -= 1
        continue

    result = face_mesh.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    if not result.multi_face_landmarks: continue

    for lm in result.multi_face_landmarks:
        h, w, _ = frame.shape
        ear = (
            calculate_ear([33,160,158,133,153,144], lm.landmark, w, h) +
            calculate_ear([362,385,387,263,373,380], lm.landmark, w, h)
        ) / 2.0

        frame_buffer.append((frame.copy(), list(lm.landmark)))
        
        bg_status = "masters ready" if master_done.is_set() else "computing math..."
        sys.stdout.write(f"\r  Blink {n+1}/{CAL_SAMPLES} — EAR: {ear:.2f} [{bg_status}] (blink now)   ")
        sys.stdout.flush()

        if ear < 0.26:  
            buf    = list(frame_buffer)
            offset = min(6, len(buf) - 1) 
            pre_frame, pre_lm = buf[-(offset + 1)]
            
            cropped_blink = crop_face(pre_frame, pre_lm)
            blink_frames.append(cropped_blink)
            
            n += 1
            print(f"\n  [OK] Blink {n}/{CAL_SAMPLES} captured.")
            cooldown = 30
            break

cap.release()

if not master_done.is_set():
    sys.stdout.write("\n[SYSTEM] Finishing heavy math... ")
    sys.stdout.flush()
    master_done.wait()
    print("done.")

if master_error[0]: abort(master_error[0])

masters_path = os.path.join(user_folder, f"{user_id}_masters.json")
with open(masters_path, 'w') as f:
    json.dump(master_meta, f)

distances = []
for i, bf in enumerate(blink_frames):
    uid = int(time.time() * 1000) + i
    tmp = f"/tmp/cal_{uid}.jpg"
    cv2.imwrite(tmp, bf)
    try:
        live_vec = l2_normalize(embed(tmp))
        dists    = [np.linalg.norm(mv - live_vec) for mv in master_vectors]
        best     = min(dists)
        distances.append(best)
    except Exception as e: pass
    finally:
        if os.path.exists(tmp): os.remove(tmp)

if len(distances) < 2:
    thr = CAL_MIN_FLOOR
else:
    arr  = np.array(distances)
    mean = float(arr.mean())
    std  = float(arr.std())
    raw  = mean + (std * CAL_MULTIPLIER) + 0.05
    thr  = round(max(min(raw, CAL_MAX_CAP), CAL_MIN_FLOOR), 4)

with open(f"{user_folder}/{user_id}_threshold.json", 'w') as f:
    json.dump({
        "user_id"  : user_id,
        "threshold": thr,
        "mean"     : round(float(np.mean(distances)) if distances else 0, 4),
        "std"      : round(float(np.std(distances))  if distances else 0, 4)
    }, f, indent=2)

print(f"\n[DONE] '{user_id}' enrolled. Strict Threshold: {thr}")
