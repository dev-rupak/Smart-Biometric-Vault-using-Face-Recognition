import cv2
import mediapipe as mp
import time
import math
import os
import sys
import json
import subprocess
import threading
import numpy as np
import warnings
from collections import deque
from deepface import DeepFace

warnings.filterwarnings("ignore")

USER_DB          = "User_Database"
GLOBAL_THRESHOLD = 0.55 
CAM_W, CAM_H     = 320, 240
ANTISPOOF_THRESH = 10.0 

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

def calculate_ear(eye_idx, landmarks, w, h):
    pts = [(int(landmarks[i].x * w), int(landmarks[i].y * h)) for i in eye_idx]
    def d(a, b): return math.hypot(b[0]-a[0], b[1]-a[1])
    horiz = d(pts[0], pts[3])
    return 0.0 if horiz == 0 else (d(pts[1], pts[5]) + d(pts[2], pts[4])) / (2.0 * horiz)

def l2_normalize(v):
    n = np.sqrt(np.dot(v, v))
    return v / n if n > 0 else v

def embed(img_path):
    return np.array(DeepFace.represent(
        img_path         = img_path,
        model_name       = "Facenet512",
        detector_backend = "skip",
        enforce_detection= False
    )[0]['embedding'])

def texture_check(frame):
    if frame.size == 0: return 0.0, False
    var = cv2.Laplacian(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    return var, var >= ANTISPOOF_THRESH

def load_user(user_id):
    vecs, names = [], []
    mp_path = f"{USER_DB}/{user_id}/{user_id}_masters.json"
    if os.path.exists(mp_path):
        try:
            data = json.load(open(mp_path))
            for pose, meta in data.items():
                vecs.append(l2_normalize(np.array(meta["vector"])))
                names.append(pose)
        except Exception: pass
    thr = GLOBAL_THRESHOLD
    cp  = f"{USER_DB}/{user_id}/{user_id}_threshold.json"
    if os.path.exists(cp):
        try:
            cal = json.load(open(cp))
            thr = float(cal["threshold"])
        except Exception: pass
    return vecs, names, thr

print("\n" + "="*50)
print(" HIGH-SPEED KIOSK (CROP-OPTIMIZED)")
print("="*50)
print("[SYSTEM] Loading Facenet512 into RAM (~20s)...")
DeepFace.build_model("Facenet512")
print("[SYSTEM] Ready.\n")

mp_face_mesh = mp.solutions.face_mesh
face_mesh    = mp_face_mesh.FaceMesh(max_num_faces=1, refine_landmarks=True)
cam_index    = find_usb_camera()

while True:
    print("-" * 50)
    user_id = input("Next Voter — Enter ID (or 'exit'): ").strip()
    if user_id.lower() == 'exit': break

    if not os.path.exists(f"{USER_DB}/{user_id}"):
        print(f"[DENIED] User '{user_id}' not found.")
        continue

    master_vecs   = []
    master_names  = []
    threshold_box = [GLOBAL_THRESHOLD]
    ready         = threading.Event()

    def _load():
        v, n, t = load_user(user_id)
        master_vecs.extend(v)
        master_names.extend(n)
        threshold_box[0] = t
        ready.set()

    threading.Thread(target=_load, daemon=True).start()

    cap = cv2.VideoCapture(cam_index)
    cap.set(cv2.CAP_PROP_BUFFERSIZE,   1)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  CAM_W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_H)
    for _ in range(5): cap.grab()

    print("[SYSTEM] Camera ON. Look at camera and SLOWLY BLINK...")

    frame_buffer        = deque(maxlen=10)
    blink_detected      = False
    pre_blink_frame     = None
    pre_blink_landmarks = None

    while True:
        ret, frame = cap.read()
        if not ret: break

        result = face_mesh.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

        if result.multi_face_landmarks:
            for lm in result.multi_face_landmarks:
                h, w, _ = frame.shape
                ear = (
                    calculate_ear([33,160,158,133,153,144], lm.landmark, w, h) +
                    calculate_ear([362,385,387,263,373,380], lm.landmark, w, h)
                ) / 2.0

                # FIX 3: Pass landmark list by value, not reference
                frame_buffer.append((frame.copy(), list(lm.landmark)))

                # FIX 6: Clear UX Feedback showing if the JSON thread is done
                status = "[READY]" if ready.is_set() else "[Loading...]"
                sys.stdout.write(f"\rEAR: {ear:.2f}  {status}   ")
                sys.stdout.flush()

                if ear < 0.26:  
                    buf    = list(frame_buffer)
                    offset = min(6, len(buf) - 1)
                    pre_blink_frame, pre_blink_landmarks = buf[-(offset + 1)]
                    blink_detected = True
                    break

        if blink_detected: break

    cap.release()

    if not (blink_detected and pre_blink_frame is not None):
        print("\n[ERROR] Liveness failed. Try again.")
        continue

    if not ready.is_set(): ready.wait()
    
    # FIX 2: Added hard guard to prevent empty sequence crash if JSON is corrupt
    if not master_vecs:
        print("\n[ERROR] Master vectors missing or corrupt. Please re-enroll.")
        continue

    threshold = threshold_box[0]
    print(f"\n[LIVENESS PASSED] Running checks...")
    t0 = time.time()

    cropped_auth = crop_face(pre_blink_frame, pre_blink_landmarks)
    
    lap, real = texture_check(cropped_auth)
    if not real:
        print(f">>> [DENIED] Spoof detected (Laplacian: {lap:.1f}). <<<")
        print(f"[TIME] {time.time()-t0:.2f}s\n")
        continue

    uid = int(time.time() * 1000)
    tmp = f"/tmp/auth_{uid}.jpg"
    cv2.imwrite(tmp, cropped_auth)

    try:
        live_vec = l2_normalize(embed(tmp))
        dists    = [np.linalg.norm(mv - live_vec) for mv in master_vecs]
        best     = min(dists)
        pose     = master_names[dists.index(best)]

        print(f"[DEBUG] Best: {best:.3f} ({pose})  /  Limit: {threshold}")

        if best < threshold:
            print(f">>> [ACCESS GRANTED] Welcome {user_id.upper()}. <<<")
        else:
            print(f">>> [ACCESS DENIED] Biometric mismatch. <<<")

    except Exception as e: print(f"[ERROR] {e}")

    print(f"[TIME] {time.time()-t0:.2f}s\n")
    if os.path.exists(tmp): os.remove(tmp)