"""Optional Windows notification-area controller. No extra dependencies.
The native message thread only queues actions; Tk and AP operations stay on GUI thread.
"""
import logging
import queue
import threading
import webbrowser
import secrets
from pathlib import Path
import json

LOG=logging.getLogger(__name__)
class Tray:
    def __init__(self,gui):
        self.gui=gui;self.root=gui.root
        self.actions=queue.Queue(maxsize=16);self.ready=threading.Event()
        self.hwnd=None;self.thread=None;self.hidden=False;self.icon_ready=False
        self.path=Path("configs/afc_tray.json")
        try:self.start_hidden=json.loads(self.path.read_text(encoding="utf-8")).get("start_hidden") is True
        except (OSError,ValueError,AttributeError):self.start_hidden=False
        self.timer=self.root.after(250,self.poll)
        import os
        if self.start_hidden and not os.environ.get('AFC2_SLOT') and os.environ.get('AFC2_STANDBY')!='1':self.root.after(500,self.hide)
    def request(self,name):
        try:self.actions.put_nowait(name)
        except queue.Full:pass
    def start(self):
        if self.thread and self.thread.is_alive():return self.icon_ready
        self.ready.clear();self.icon_ready=False
        self.thread=threading.Thread(target=self.native,daemon=True,name="AFC-tray")
        self.thread.start()
        # Bound startup delay; no hiding until the tray icon is verified.
        self.ready.wait(.3)
        return self.icon_ready
    def hide(self):
        if not self.start():return False
        self.gui.live_vision.close()
        self.gui.live_vision.set_legacy(False)
        self.root.withdraw();self.hidden=True
        return True
    def show(self):
        self.root.deiconify();self.root.lift()
        if self.hidden and self.gui.checkboxvar['Enable CV View'].get():self.gui.live_vision.set_legacy(True)
        self.hidden=False
    def configure(self,hidden):
        from EDAPAFC import atomic_json
        atomic_json(self.path,{"start_hidden":bool(hidden)})
        self.start_hidden=bool(hidden)
    def poll(self):
        try:
            while True:
                a=self.actions.get_nowait()
                if a=="show":self.show()
                elif a=="web":
                    if self.gui.remote.http is not None:
                        webbrowser.open("http://127.0.0.1:%d/"%self.gui.remote.port)
                    else:
                        self.show();self.gui.live_vision.remote_settings()
                elif a=="stop":self.gui.stop_all_assists()
                elif a=="settings":self.show();self.gui.live_vision.remote_settings()
                elif a=="exit":
                    self.show()
                    from tkinter import messagebox
                    if messagebox.askyesno("AFC","Stop assists and exit?",parent=self.root):
                        self.gui.stop_all_assists();self.gui.close_window();return
        except queue.Empty:pass
        except Exception:LOG.exception("AFC tray action failed")
        if self.hidden and not self.icon_ready:self.show()
        self.timer=self.root.after(250,self.poll)
    def close(self):
        if self.timer:
            try:self.root.after_cancel(self.timer)
            except Exception:pass
            self.timer=None
        if self.hwnd:
            try:
                import win32gui,win32con
                win32gui.PostMessage(self.hwnd,win32con.WM_CLOSE,0,0)
            except Exception:pass
    def native(self):
        hwnd=None;icon=None;registered=False;name="AFCTray_"+secrets.token_hex(6)
        try:
            import win32gui as w,win32con as c,win32api as api
            msg=c.WM_USER+20
            taskbar=w.RegisterWindowMessage("TaskbarCreated")
            actions={100:"show",101:"web",102:"settings",103:"stop",104:"exit"}
            def add():
                w.Shell_NotifyIcon(w.NIM_ADD,(hwnd,1,w.NIF_ICON|w.NIF_MESSAGE|w.NIF_TIP,msg,icon,"Elite Dangerous Autopilot"))
                self.icon_ready=True
            def proc(h,m,wp,lp):
                if m==msg:
                    if lp==c.WM_LBUTTONDBLCLK:self.request("show")
                    elif lp==c.WM_RBUTTONUP:
                        menu=w.CreatePopupMenu()
                        try:
                            for ident,label in ((100,"Desktop öffnen"),(101,"Weboberfläche öffnen"),(102,"Web-Einstellungen"),(103,"Autopilot stoppen"),(104,"Beenden")):
                                w.AppendMenu(menu,c.MF_STRING,ident,label)
                            x,y=w.GetCursorPos()
                            try:w.SetForegroundWindow(h)
                            except Exception:pass
                            result=w.TrackPopupMenu(menu,c.TPM_RIGHTBUTTON|c.TPM_RETURNCMD,x,y,0,h,None)
                            if result in actions:self.request(actions[result])
                            w.PostMessage(h,c.WM_NULL,0,0)
                        finally:w.DestroyMenu(menu)
                    return 0
                if m==taskbar:
                    try:add()
                    except Exception:self.icon_ready=False
                    return 0
                if m==c.WM_DESTROY:
                    self.icon_ready=False
                    try:w.Shell_NotifyIcon(w.NIM_DELETE,(h,1))
                    except Exception:pass
                    w.PostQuitMessage(0);return 0
                return w.DefWindowProc(h,m,wp,lp)
            wc=w.WNDCLASS();wc.hInstance=api.GetModuleHandle(None);wc.lpszClassName=name;wc.lpfnWndProc=proc
            atom=w.RegisterClass(wc);registered=True
            hwnd=w.CreateWindow(atom,name,0,0,0,0,0,0,0,wc.hInstance,None)
            self.hwnd=hwnd
            icon=w.LoadImage(0,str(Path(__file__).resolve().parent/"AFC-Desktop-0.1.0.ico"),c.IMAGE_ICON,0,0,c.LR_LOADFROMFILE|c.LR_DEFAULTSIZE)
            add();self.ready.set()
            w.PumpMessages()
        except Exception:
            LOG.exception("AFC native tray unavailable")
        finally:
            self.icon_ready=False;self.hwnd=None;self.ready.set()
            try:
                if hwnd and w.IsWindow(hwnd):w.DestroyWindow(hwnd)
                if icon:w.DestroyIcon(icon)
                if registered:w.UnregisterClass(name,wc.hInstance)
            except Exception:pass
