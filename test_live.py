from ultralytics import YOLO
import cv2
import mediapipe as mp
from scipy.spatial import distance as dist
from collections import deque
import numpy as np
import time

# --- CONFIGURATION ---
MODEL_PATH = 'best.pt'
DROWSY_CLASS_ID = 1      

EAR_THRESHOLD = 0.25     
YOLO_CONF_THRESH = 0.50  

# FATIGUE CONFIG
HISTORY_LEN = 40         
FATIGUE_LIMIT = 100      

# COLORS (BGR)
COL_WHITE = (255, 255, 255)
COL_GREEN = (0, 255, 127)    
COL_RED   = (50, 50, 255)    
COL_GREY  = (40, 40, 40)     
COL_DARK_GREEN = (0, 150, 50)
COL_YELLOW = (0, 255, 255)

# --- SETUP ---
mp_face_mesh = mp.solutions.face_mesh
face_mesh = mp_face_mesh.FaceMesh(max_num_faces=1, refine_landmarks=True)
model = YOLO(MODEL_PATH)

LEFT_EYE = [362, 385, 387, 263, 373, 380]
RIGHT_EYE = [33, 160, 158, 133, 153, 144]

cap = cv2.VideoCapture(0)

# --- HELPER FUNCTIONS ---
def calculate_ear(landmarks, indices, w, h):
    coords = [(int(landmarks[i].x * w), int(landmarks[i].y * h)) for i in indices]
    A = dist.euclidean(coords[1], coords[5])
    B = dist.euclidean(coords[2], coords[4])
    C = dist.euclidean(coords[0], coords[3])
    # Prevent division by zero just in case
    if C == 0: return 0.0
    return (A + B) / (2.0 * C)

# --- PHASE 1: DYNAMIC CALIBRATION ---
print("------------------------------------------------")
print("STARTING CALIBRATION. SIT NORMALLY AND LOOK AT THE SCREEN.")
print("------------------------------------------------")

calibration_ears = []
calibration_frames = 0
CALIBRATION_LIMIT = 60  # Approx 2-3 seconds

while cap.isOpened() and calibration_frames < CALIBRATION_LIMIT:
    success, frame = cap.read()
    if not success: break
    
    frame = cv2.flip(frame, 1)
    h, w, _ = frame.shape
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    
    # Text overlay
    cv2.rectangle(frame, (0,0), (w, h), (0,0,0), -1) 
    cv2.putText(frame, "CALIBRATING...", (w//2 - 100, h//2 - 20), cv2.FONT_HERSHEY_SIMPLEX, 1, COL_YELLOW, 2)
    cv2.putText(frame, "KEEP EYES OPEN & HEAD STRAIGHT", (w//2 - 180, h//2 + 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, COL_WHITE, 1)
    
    # Progress Bar
    bar_w = 300
    fill = int((calibration_frames / CALIBRATION_LIMIT) * bar_w)
    cv2.rectangle(frame, (w//2 - 150, h//2 + 60), (w//2 - 150 + fill, h//2 + 70), COL_GREEN, -1)
    
    # Measure Eyes
    mp_results = face_mesh.process(rgb_frame)
    if mp_results.multi_face_landmarks:
        for face_landmarks in mp_results.multi_face_landmarks:
            lm = face_landmarks.landmark
            l_ear = calculate_ear(lm, LEFT_EYE, w, h)
            r_ear = calculate_ear(lm, RIGHT_EYE, w, h)
            calibration_ears.append((l_ear + r_ear) / 2.0)
            
    cv2.imshow("Drowsiness Monitor", frame)
    cv2.waitKey(1)
    calibration_frames += 1

# --- CALCULATE PERSONALIZED THRESHOLDS ---
if calibration_ears:
    avg_ear = sum(calibration_ears) / len(calibration_ears)
    EAR_THRESHOLD = avg_ear * 0.80 
    print(f"CALIBRATION COMPLETE. Threshold set to: {EAR_THRESHOLD:.2f}")
else:
    print("CALIBRATION FAILED. Using default.")

# --- PHASE 2: ACTIVE MONITORING ---
drowsy_history = deque([0]*HISTORY_LEN, maxlen=HISTORY_LEN) 
fatigue_score = 0
head_tilt_counter = 0 

while cap.isOpened():
    success, frame = cap.read()
    if not success: break
    
    frame = cv2.flip(frame, 1) 
    h, w, _ = frame.shape
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    
    is_drowsy_head = False
    is_drowsy_eyes = False
    yolo_detected = False
    human_present = False # NEW: Baseline assumption is false
    
    # 1. YOLO (HEAD ANALYSIS)
    results = model(frame, verbose=False, conf=YOLO_CONF_THRESH)
    
    for r in results:
        for box in r.boxes:
            yolo_detected = True
            human_present = True # NEW: YOLO sees a head
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            cls = int(box.cls[0])
            
            if cls == DROWSY_CLASS_ID:
                head_tilt_counter += 1 
                if head_tilt_counter > 5:
                    is_drowsy_head = True
                    cv2.rectangle(frame, (x1, y1), (x2, y2), COL_RED, 2)
                else:
                    cv2.rectangle(frame, (x1, y1), (x2, y2), COL_YELLOW, 2)
            else:
                head_tilt_counter = max(0, head_tilt_counter - 1)
                cv2.rectangle(frame, (x1, y1), (x2, y2), COL_GREEN, 1)

    if not yolo_detected:
        head_tilt_counter = max(0, head_tilt_counter - 1)

    # 2. MEDIAPIPE (EYE ANALYSIS)
    mp_results = face_mesh.process(rgb_frame)
    current_ear = 0.0
    
    if mp_results.multi_face_landmarks:
        human_present = True # NEW: MediaPipe sees a face
        for face_landmarks in mp_results.multi_face_landmarks:
            lm = face_landmarks.landmark
            l_ear = calculate_ear(lm, LEFT_EYE, w, h)
            r_ear = calculate_ear(lm, RIGHT_EYE, w, h)
            current_ear = (l_ear + r_ear) / 2.0
            
            if current_ear < EAR_THRESHOLD:
                is_drowsy_eyes = True
            
            dot_color = COL_RED if is_drowsy_eyes else COL_GREEN
            for idx in LEFT_EYE + RIGHT_EYE:
                pt = lm[idx]
                cv2.circle(frame, (int(pt.x*w), int(pt.y*h)), 1, dot_color, -1)

    # 3. FATIGUE LOGIC (Only calculate if human is actually there)
    if human_present:
        frame_stress = 0
        if is_drowsy_head: frame_stress += 2
        if is_drowsy_eyes: frame_stress += 1
        
        drowsy_history.append(frame_stress)
        recent_stress = sum(drowsy_history)
        
        if recent_stress > 5:
            fatigue_score += 1.0
        else:
            fatigue_score -= 1.5
    else:
        # If no human, rapidly cool down the fatigue score
        fatigue_score -= 3.0 
        
    fatigue_score = max(0, min(fatigue_score, FATIGUE_LIMIT))

    # ---------------------------------------------------------
    # 4. DASHBOARD UI
    # ---------------------------------------------------------
    
    # --- NEW: HUMAN DETECTION BADGE (Top Center) ---
    if human_present:
        human_text = "HUMAN DETECTED"
        human_col = COL_DARK_GREEN
    else:
        human_text = "NO HUMAN"
        human_col = COL_GREY
        
    cv2.rectangle(frame, (w//2 - 100, 20), (w//2 + 100, 60), human_col, -1)
    cv2.putText(frame, human_text, (w//2 - 80, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.6, COL_WHITE, 2)

    # --- BIG STATUS INDICATOR (Top Right) ---
    status_box_w = 160
    status_box_h = 50
    status_box_x = w - status_box_w - 20
    status_box_y = 20
    
    is_in_drowsy_state = fatigue_score > (FATIGUE_LIMIT * 0.8)
    
    if not human_present:
        status_color = COL_GREY
        status_text_big = "STANDBY"
    elif is_in_drowsy_state:
        status_color = COL_RED
        status_text_big = "DROWSY"
    else:
        status_color = COL_DARK_GREEN 
        status_text_big = "AWAKE"
        
    cv2.rectangle(frame, (status_box_x, status_box_y), 
                  (status_box_x + status_box_w, status_box_y + status_box_h), 
                  status_color, -1)
    
    text_size = cv2.getTextSize(status_text_big, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)[0]
    text_x = status_box_x + (status_box_w - text_size[0]) // 2
    text_y = status_box_y + (status_box_h + text_size[1]) // 2
    cv2.putText(frame, status_text_big, (text_x, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, COL_WHITE, 2)

    # --- Debug Info (Top Left) ---
    cv2.putText(frame, f"Limit: {EAR_THRESHOLD:.2f} | Cur: {current_ear:.2f}", (10, 20), 
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, COL_WHITE, 1)
    
    # --- Fatigue Bar (Bottom) ---
    bar_x, bar_y = 30, h - 40
    bar_w = 200
    cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + 6), COL_GREY, -1)
    
    fill_pct = fatigue_score / FATIGUE_LIMIT
    fill_w = int(fill_pct * bar_w)
    
    bar_col = COL_GREEN
    if fill_pct > 0.4: bar_col = COL_WHITE
    if fill_pct > 0.8: bar_col = COL_RED
    
    cv2.rectangle(frame, (bar_x, bar_y), (bar_x + fill_w, bar_y + 6), bar_col, -1)
    cv2.putText(frame, "FATIGUE LEVEL", (bar_x, bar_y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, COL_WHITE, 1)

    cv2.imshow("Drowsiness Monitor", frame)
    if cv2.waitKey(1) & 0xFF == ord('q'): break

cap.release()
cv2.destroyAllWindows()