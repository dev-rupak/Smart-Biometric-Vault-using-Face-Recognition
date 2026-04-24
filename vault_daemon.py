"""
vault_daemon.py — Pure Face Recognition Vault Bridge
Runs natively on the Arduino UNO Q Linux environment.
"""
import sys, os, time, shutil, threading, sqlite3
from arduino.app_utils import Bridge, App

# Inter-linking your existing Face modules!
import face_enrollment as fe
import face_recognition as fr

USER_DB = "Vault_Database"
os.makedirs(USER_DB, exist_ok=True)
DB_FILE = os.path.join(USER_DB, "vault_ledger.db")

_lock = threading.Lock()
_state = { "lcd1": "System Booting", "lcd2": "Please Wait", "result": "IDLE", "busy": False }
_cancel = threading.Event()

def _set(lcd1=None, lcd2=None, result=None):
    with _lock:
        if lcd1 is not None: _state["lcd1"] = lcd1[:16]
        if lcd2 is not None: _state["lcd2"] = lcd2[:16]
        if result is not None: _state["result"] = result

def _status_cb(l1, l2, beep=None): 
    _set(lcd1=l1, lcd2=l2)

def _init_db():
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS users (uid TEXT PRIMARY KEY)")
_init_db()

# --- Core Bridge Functions ---

def check_admin_exists():
    with sqlite3.connect(DB_FILE) as conn:
        res = conn.execute("SELECT 1 FROM users WHERE uid='1'").fetchone()
        return "YES" if res else "NO"

def get_user_count():
    with sqlite3.connect(DB_FILE) as conn:
        res = conn.execute("SELECT COUNT(*) FROM users").fetchone()
        return str(res[0]) if res else "0"

def enroll_face(uid):
    with _lock:
        if _state["busy"]: return "BUSY"
        _state["busy"] = True
        _state["result"] = "WORKING"
    _cancel.clear()
    
    def _run():
        try:
            _set(lcd1="Camera Active", lcd2=f"Enrolling ID:{uid}")
            ok = fe.enroll_user(uid, status_cb=_status_cb, cancel_event=_cancel)
            if ok: 
                with sqlite3.connect(DB_FILE) as conn:
                    conn.execute("INSERT OR IGNORE INTO users (uid) VALUES (?)", (str(uid),))
                _set(lcd1="Enroll Success!", lcd2=f"ID:{uid} Saved", result="SUCCESS")
            else:  
                _set(lcd1="Enroll FAILED", lcd2="Try again", result="FAILED")
        finally:
            with _lock: _state["busy"] = False

    threading.Thread(target=_run, daemon=True).start()
    return "STARTED"

def verify_face(uid):
    with _lock:
        if _state["busy"]: return "BUSY"
        _state["busy"] = True
        _state["result"] = "WORKING"
    _cancel.clear()

    def _run():
        try:
            with sqlite3.connect(DB_FILE) as conn:
                res = conn.execute("SELECT 1 FROM users WHERE uid=?", (str(uid),)).fetchone()
                if not res:
                    _set(lcd1="ID Not Found", lcd2="Access Denied", result="DENIED")
                    return

            _set(lcd1="Camera Active", lcd2="Look at Lens...")
            res = fr.recognize_user(uid, status_cb=_status_cb, cancel_event=_cancel)
            
            if res == "GRANTED":
                _set(lcd1="Face Match OK", lcd2="Unlocking...", result="GRANTED")
            else:
                _set(lcd1="Mismatch/Spoof", lcd2="Access Denied", result="DENIED")
        finally:
            with _lock: _state["busy"] = False

    threading.Thread(target=_run, daemon=True).start()
    return "STARTED"

def delete_user(uid):
    if str(uid) == "1": return "DENIED" # Cannot delete admin this way
    try:
        p = os.path.join(USER_DB, str(uid))
        if os.path.exists(p): shutil.rmtree(p)
        with sqlite3.connect(DB_FILE) as conn:
            conn.execute("DELETE FROM users WHERE uid=?", (str(uid),))
        return "OK"
    except: return "ERROR"

def full_reset():
    try:
        for u in os.listdir(USER_DB):
            if u != "vault_ledger.db" and os.path.isdir(os.path.join(USER_DB, u)):
                shutil.rmtree(os.path.join(USER_DB, u))
        with sqlite3.connect(DB_FILE) as conn:
            conn.execute("DELETE FROM users")
        return "OK"
    except: return "ERROR"

def cancel_operation():
    _cancel.set()
    _set(lcd1="Cancelled", lcd2="", result="IDLE")
    with _lock: _state["busy"] = False
    return "OK"

Bridge.provide("check_admin_exists", check_admin_exists)
Bridge.provide("get_user_count", get_user_count)
Bridge.provide("enroll_face", enroll_face)
Bridge.provide("verify_face", verify_face)
Bridge.provide("delete_user", delete_user)
Bridge.provide("full_reset", full_reset)
Bridge.provide("cancel_operation", cancel_operation)

Bridge.provide("get_lcd1", lambda: _state["lcd1"])
Bridge.provide("get_lcd2", lambda: _state["lcd2"])
Bridge.provide("get_result", lambda: _state["result"])

print("--- SMART VAULT DAEMON RUNNING ---")
def loop(): time.sleep(0.1)
App.run(user_loop=loop)
