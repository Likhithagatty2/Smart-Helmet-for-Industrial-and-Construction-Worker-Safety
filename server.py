from flask import Flask, Response, jsonify
import cv2
from ultralytics import YOLO
import mediapipe as mp
from scipy.spatial import distance as dist
from collections import deque
import numpy as np
from flask_cors import CORS  
app = Flask(__name__)
CORS(app) # Allows your Web Dashboard to fetch the JSON data

ai_state = {
    "fatigue": False,
    "human_present": False
}
# --- CONFIGURATION ---
MODEL_PATH = 'best.pt'
DROWSY_CLASS_ID = 1      
EAR_THRESHOLD = 0.25     # Initial default, will be updated by calibration
YOLO_CONF_THRESH = 0.50  
HISTORY_LEN = 40         
FATIGUE_LIMIT = 100      

# COLORS (BGR)
COL_WHITE = (255, 255, 255)
COL_GREEN = (0, 255, 127)    
COL_RED   = (50, 50, 255)    
COL_GREY  = (40, 40, 40)     
COL_DARK_GREEN = (0, 150, 50)
COL_YELLOW = (0, 255, 255)

LEFT_EYE = [362, 385, 387, 263, 373, 380]
RIGHT_EYE = [33, 160, 158, 133, 153, 144]

# Initialize Models
model = YOLO(MODEL_PATH)
mp_face_mesh = mp.solutions.face_mesh

def calculate_ear(landmarks, indices, w, h):
    coords = [(int(landmarks[i].x * w), int(landmarks[i].y * h)) for i in indices]
    A = dist.euclidean(coords[1], coords[5])
    B = dist.euclidean(coords[2], coords[4])
    C = dist.euclidean(coords[0], coords[3])
    return (A + B) / (2.0 * C) if C != 0 else 0.0

def generate_frames():
    cap = cv2.VideoCapture(0)
    face_mesh = mp_face_mesh.FaceMesh(max_num_faces=1, refine_landmarks=True)
    
    drowsy_history = deque([0]*HISTORY_LEN, maxlen=HISTORY_LEN) 
    fatigue_score = 0
    head_tilt_counter = 0
    
    # Calibration Variables
    calibration_ears = []
    calibration_frames = 0
    CALIBRATION_LIMIT = 60
    current_ear_threshold = EAR_THRESHOLD

    while True:
        success, frame = cap.read()
        if not success: break
        
        frame = cv2.flip(frame, 1)
        h, w, _ = frame.shape
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        
        # --- PHASE 1: CALIBRATION ---
        if calibration_frames < CALIBRATION_LIMIT:
            cv2.rectangle(frame, (0,0), (w, h), (0,0,0), -1) 
            cv2.putText(frame, "CALIBRATING...", (w//2 - 100, h//2 - 20), cv2.FONT_HERSHEY_SIMPLEX, 1, COL_YELLOW, 2)
            
            bar_w = 300
            fill = int((calibration_frames / CALIBRATION_LIMIT) * bar_w)
            cv2.rectangle(frame, (w//2 - 150, h//2 + 60), (w//2 - 150 + fill, h//2 + 70), COL_GREEN, -1)
            
            mp_results = face_mesh.process(rgb_frame)
            if mp_results.multi_face_landmarks:
                for face_landmarks in mp_results.multi_face_landmarks:
                    lm = face_landmarks.landmark
                    l_ear = calculate_ear(lm, LEFT_EYE, w, h)
                    r_ear = calculate_ear(lm, RIGHT_EYE, w, h)
                    calibration_ears.append((l_ear + r_ear) / 2.0)
            
            calibration_frames += 1
            if calibration_frames == CALIBRATION_LIMIT and calibration_ears:
                current_ear_threshold = (sum(calibration_ears) / len(calibration_ears)) * 0.80

        # --- PHASE 2: MONITORING ---
        else:
            is_drowsy_head = False
            is_drowsy_eyes = False
            yolo_detected = False
            human_present = False 
            
            # 1. YOLO Detection
            results = model(frame, verbose=False, conf=YOLO_CONF_THRESH)
            for r in results:
                for box in r.boxes:
                    yolo_detected = True
                    human_present = True
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    cls = int(box.cls[0])
                    
                    if cls == DROWSY_CLASS_ID:
                        head_tilt_counter += 1 
                        if head_tilt_counter > 5:
                            is_drowsy_head = True
                            cv2.rectangle(frame, (x1, y1), (x2, y2), COL_RED, 2)
                    else:
                        head_tilt_counter = max(0, head_tilt_counter - 1)
                        cv2.rectangle(frame, (x1, y1), (x2, y2), COL_GREEN, 1)

            if not yolo_detected:
                head_tilt_counter = max(0, head_tilt_counter - 1)

            # 2. MediaPipe Detection
            mp_results = face_mesh.process(rgb_frame)
            current_ear = 0.0
            if mp_results.multi_face_landmarks:
                human_present = True
                for face_landmarks in mp_results.multi_face_landmarks:
                    lm = face_landmarks.landmark
                    l_ear = calculate_ear(lm, LEFT_EYE, w, h)
                    r_ear = calculate_ear(lm, RIGHT_EYE, w, h)
                    current_ear = (l_ear + r_ear) / 2.0
                    
                    if current_ear < current_ear_threshold:
                        is_drowsy_eyes = True
                    
                    dot_color = COL_RED if is_drowsy_eyes else COL_GREEN
                    for idx in LEFT_EYE + RIGHT_EYE:
                        pt = lm[idx]
                        cv2.circle(frame, (int(pt.x*w), int(pt.y*h)), 1, dot_color, -1)

            # 3. Fatigue Logic
            if human_present:
                frame_stress = 0
                if is_drowsy_head: frame_stress += 2
                if is_drowsy_eyes: frame_stress += 1
                drowsy_history.append(frame_stress)
                
                if sum(drowsy_history) > 5:
                    fatigue_score += 1.0
                else:
                    fatigue_score -= 1.5
            else:
                fatigue_score -= 3.0 
            
            fatigue_score = max(0, min(fatigue_score, FATIGUE_LIMIT))
            ai_state["fatigue"] = (fatigue_score > (FATIGUE_LIMIT * 0.8))
            ai_state["human_present"] = human_present

            # 4. DASHBOARD UI
            # Human Badge
            h_text, h_col = ("HUMAN DETECTED", COL_DARK_GREEN) if human_present else ("NO HUMAN", COL_GREY)
            cv2.rectangle(frame, (w//2 - 100, 20), (w//2 + 100, 60), h_col, -1)
            cv2.putText(frame, h_text, (w//2 - 80, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.6, COL_WHITE, 2)

            # Status Box
            is_drowsy = fatigue_score > (FATIGUE_LIMIT * 0.8)
            if not human_present:
                s_col, s_txt = (COL_GREY, "STANDBY")
            else:
                s_col, s_txt = (COL_RED, "DROWSY") if is_drowsy else (COL_DARK_GREEN, "AWAKE")
            
            cv2.rectangle(frame, (w-180, 20), (w-20, 70), s_col, -1)
            cv2.putText(frame, s_txt, (w-160, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.8, COL_WHITE, 2)

            # Fatigue Bar
            bar_w = int((fatigue_score / FATIGUE_LIMIT) * 200)
            cv2.rectangle(frame, (30, h-40), (230, h-34), COL_GREY, -1)
            cv2.rectangle(frame, (30, h-40), (30 + bar_w, h-34), COL_RED if is_drowsy else COL_GREEN, -1)

        # 5. ENCODE
        ret, buffer = cv2.imencode('.jpg', frame)
        yield (b'--frame\r\n' b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/ai_data')
def ai_data():
    # Return the current state of the AI
    print (f"AI Data Sent: {ai_state}")
    return jsonify({
        "fatigue": ai_state["fatigue"],
        "helmet_removed": not ai_state["human_present"]
    })

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000, threaded=True)
