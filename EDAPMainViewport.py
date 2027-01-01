"""Scrollable main-window viewport for handheld displays and Windows DPI scaling.

The original notebook/widgets remain intact; a fixed tab selector provides
access even when the notebook's tab strip is outside the viewport.
"""
import sys
import tkinter as tk
from tkinter import ttk
from EDAPProgramSettings import startup_dimensions, window_preferences, store_geometry


def viewport_bars(width,height,content_width,content_height,vertical_width,horizontal_height):
    """Resolve interdependent scrollbar visibility, without oscillation."""
    vertical=horizontal=False
    for _ in range(3):
        v=content_height>max(1,height-(horizontal_height if horizontal else 0))
        h=content_width>max(1,width-(vertical_width if v else 0))
        if (v,h)==(vertical,horizontal):break
        vertical,horizontal=v,h
    return vertical,horizontal


def workarea(root, position=None):
    """Return current monitor work area in the application's window coordinates."""
    if sys.platform=="win32":
        try:
            import win32api,win32gui
            hwnd=win32gui.GetAncestor(root.winfo_id(),2)
            mon=win32api.MonitorFromPoint(position,2) if position is not None else win32api.MonitorFromWindow(hwnd,2)
            x,y,right,bottom=win32api.GetMonitorInfo(mon)["Work"]
            # Actual non-client extent where available, plus a small safety margin.
            l,t,r,b=win32gui.GetWindowRect(hwnd)
            _,_,cw,ch=win32gui.GetClientRect(hwnd)
            dw=max(16,r-l-cw)+8
            dh=max(48,b-t-ch)+8
            return x,y,right,bottom,max(1,right-x-dw),max(1,bottom-y-dh)
        except Exception:
            pass
    return 0,0,root.winfo_screenwidth(),root.winfo_screenheight(),max(1,root.winfo_screenwidth()-24),max(1,root.winfo_screenheight()-90)


class MainViewport:
    def __init__(self,root,persist=False):
        self.root=root
        self.persist=persist
        self._geometry_job=None
        self._geometry_ready=False
        self.notebook=None
        self._layout_job=None
        self._monitor_job=None
        self._area=None
        self._bars=(False,False)
        self.shell=ttk.Frame(root)
        self.shell.pack(fill="both",expand=True)
        self.navigation=ttk.Frame(self.shell,padding=(6,3))
        self.navigation.pack(fill="x")
        ttk.Label(self.navigation,text="Tab:").pack(side="left",padx=(0,5))
        self.selection=tk.StringVar()
        self.selector=ttk.Combobox(self.navigation,textvariable=self.selection,state="readonly",width=18)
        self.selector.pack(side="left",fill="x",expand=True)
        self.selector.bind("<<ComboboxSelected>>",self._select_tab)
        self.body=ttk.Frame(self.shell)
        self.body.pack(fill="both",expand=True)
        self.body.rowconfigure(0,weight=1)
        self.body.columnconfigure(0,weight=1)
        self.canvas=tk.Canvas(self.body,highlightthickness=0,borderwidth=0,width=1,height=1)
        self.canvas.grid(row=0,column=0,sticky="nsew")
        self.vertical=ttk.Scrollbar(self.body,orient="vertical",command=self.canvas.yview)
        self.horizontal=ttk.Scrollbar(self.body,orient="horizontal",command=self.canvas.xview)
        self.vertical.grid(row=0,column=1,sticky="ns")
        self.horizontal.grid(row=1,column=0,sticky="ew")
        self.vertical.grid_remove()
        self.horizontal.grid_remove()
        self.canvas.configure(yscrollcommand=self.vertical.set,xscrollcommand=self.horizontal.set)
        self.content=ttk.Frame(self.canvas)
        self.item=self.canvas.create_window(0,0,window=self.content,anchor="nw")
        self.content.bind("<Configure>",self._queue_layout,add="+")
        self.body.bind("<Configure>",self._queue_layout,add="+")
        self.canvas.bind("<Configure>",self._queue_layout,add="+")
        self.root.bind_all("<MouseWheel>",self._wheel,add="+")
        self.root.bind_all("<Shift-MouseWheel>",self._wheel_horizontal,add="+")
        self.root.bind_all("<FocusIn>",self._focus,add="+")
        self.root.bind("<Destroy>",self._destroy,add="+")
        if self.persist:self.root.bind("<Configure>",self._geometry_changed,add="+")
        self._queue_layout()

    def attach_notebook(self,notebook):
        self.notebook=notebook
        notebook.bind("<<NotebookTabChanged>>",self._tab_changed,add="+")
        self._tab_changed()

    def _tab_changed(self,event=None):
        if self.notebook is None:return
        tabs=self.notebook.tabs()
        names=[self.notebook.tab(t,"text") for t in tabs]
        self.selector.configure(values=names)
        selected=self.notebook.select()
        if selected in tabs:
            self.selector.current(tabs.index(selected))
        self.canvas.yview_moveto(0)
        self.canvas.xview_moveto(0)
        self._queue_layout()

    def _select_tab(self,event=None):
        if self.notebook is None:return
        i=self.selector.current()
        tabs=self.notebook.tabs()
        if 0<=i<len(tabs):
            self.notebook.select(tabs[i])
            self._tab_changed()

    def _queue_layout(self,event=None):
        if self._layout_job is None:
            self._layout_job=self.root.after_idle(self._layout)

    def _layout(self):
        self._layout_job=None
        w,h=self.body.winfo_width(),self.body.winfo_height()
        if w<=1 or h<=1:return
        rw,rh=self.content.winfo_reqwidth(),self.content.winfo_reqheight()
        vw,hh=self.vertical.winfo_reqwidth(),self.horizontal.winfo_reqheight()
        v,x=viewport_bars(w,h,rw,rh,vw,hh)
        if (v,x)!=self._bars:
            self._bars=(v,x)
            (self.vertical.grid if v else self.vertical.grid_remove)()
            (self.horizontal.grid if x else self.horizontal.grid_remove)()
        cw=max(rw,w-(vw if v else 0))
        ch=max(rh,h-(hh if x else 0))
        if int(float(self.canvas.itemcget(self.item,"width")))!=cw or int(float(self.canvas.itemcget(self.item,"height")))!=ch:
            self.canvas.itemconfigure(self.item,width=cw,height=ch)
        self.canvas.configure(scrollregion=(0,0,cw,ch))
        if not v:self.canvas.yview_moveto(0)
        if not x:self.canvas.xview_moveto(0)

    def _inside(self,widget):
        try:
            return widget.winfo_toplevel()==self.root and str(widget).startswith(str(self.content)+".")
        except (AttributeError,tk.TclError):
            return False

    def _wheel(self,event):
        if self._bars[0] and self._inside(event.widget) and event.widget.winfo_class() not in ("Text","Listbox","Treeview","Canvas","TCombobox","Spinbox","TSpinbox","Scale","TScale"):
            units=-int(event.delta/120) if abs(event.delta)>=120 else (-1 if event.delta>0 else 1)
            if event.delta:self.canvas.yview_scroll(units*3,"units")
            return "break"

    def _wheel_horizontal(self,event):
        if self._bars[1] and self._inside(event.widget) and event.widget.winfo_class() not in ("Text","Listbox","Treeview","Canvas","TCombobox","Spinbox","TSpinbox","Scale","TScale"):
            units=-int(event.delta/120) if abs(event.delta)>=120 else (-1 if event.delta>0 else 1)
            if event.delta:self.canvas.xview_scroll(units*3,"units")
            return "break"

    def _focus(self,event):
        if self._inside(event.widget):
            self.root.after_idle(lambda w=event.widget:self.reveal(w))

    def reveal(self,widget):
        try:
            if not self._inside(widget) or not widget.winfo_ismapped():return
            left=widget.winfo_rootx()-self.content.winfo_rootx()
            top=widget.winfo_rooty()-self.content.winfo_rooty()
            for start,length,viewport,total,view,move in (
                (left,widget.winfo_width(),self.canvas.winfo_width(),self.content.winfo_width(),self.canvas.xview,self.canvas.xview_moveto),
                (top,widget.winfo_height(),self.canvas.winfo_height(),self.content.winfo_height(),self.canvas.yview,self.canvas.yview_moveto)):
                if total<=viewport or length>viewport:continue
                offset=view()[0]*total
                if start<offset:move(max(0.,(start-4)/total))
                elif start+length>offset+viewport:move(max(0.,(start+length-viewport+4)/total))
        except tk.TclError:
            pass

    def _geometry_changed(self,event):
        if event.widget!=self.root or not self._geometry_ready:return
        if self._geometry_job is not None:self.root.after_cancel(self._geometry_job)
        self._geometry_job=self.root.after(500,self.save_geometry)

    def save_geometry(self):
        if self._geometry_job is not None:
            try:self.root.after_cancel(self._geometry_job)
            except tk.TclError:pass
            self._geometry_job=None
        if not self.persist or not self._geometry_ready:return
        try:
            if self.root.state()!="normal" or not self.root.winfo_ismapped():return
            w,h=self.root.winfo_width(),self.root.winfo_height()
            x,y=self.root.winfo_x(),self.root.winfo_y()
            if sys.platform=="win32":
                try:
                    import win32gui
                    hwnd=win32gui.GetAncestor(self.root.winfo_id(),2)
                    x,y,_,_=win32gui.GetWindowRect(hwnd)
                except Exception:pass
            if w>=100 and h>=100:store_geometry(w,h,x,y)
        except (OSError,tk.TclError):pass

    def fit_to_workarea(self,initial=False):
        self.root.update_idletasks()
        self.canvas.configure(background=ttk.Style(self.root).lookup("TFrame","background") or self.root.cget("background"))
        saved=window_preferences() if initial and self.persist else {}
        if not saved.get("remember",True):saved={}
        position=(saved["x"],saved["y"]) if isinstance(saved.get("x"),int) and isinstance(saved.get("y"),int) else None
        if initial and self.root.state()=="zoomed":self.root.state("normal")
        x,y,right,bottom,mw,mh=workarea(self.root,position)
        self._area=(x,y,right,bottom,mw,mh)
        self.root.minsize(min(320,mw),min(220,mh))
        self.root.maxsize(mw,mh)
        if initial:
            w,h=startup_dimensions(mw,mh,self.content.winfo_reqwidth()+self.vertical.winfo_reqwidth(),
                   self.content.winfo_reqheight()+self.navigation.winfo_reqheight()+self.horizontal.winfo_reqheight(),saved)
        else:
            if self.root.state()=="zoomed":
                self._queue_layout()
                return
            w=min(mw,self.root.winfo_width())
            h=min(mh,self.root.winfo_height())
        self.root.geometry("%dx%d"%(w,h))
        self.root.update_idletasks()
        if sys.platform=="win32":
            try:
                import win32gui
                hwnd=win32gui.GetAncestor(self.root.winfo_id(),2)
                l,t,r,b=win32gui.GetWindowRect(hwnd)
                px,py=position if position is not None else (l,t)
                nx=max(x,min(px,right-(r-l)))
                ny=max(y,min(py,bottom-(b-t)))
                if (nx,ny)!=(l,t):win32gui.SetWindowPos(hwnd,0,nx,ny,0,0,0x0001|0x0004|0x0010)
            except Exception:
                pass
        self._geometry_ready=True
        self._queue_layout()
        if self._monitor_job is None:self._monitor_job=self.root.after(1500,self._monitor)

    def _monitor(self):
        self._monitor_job=None
        if workarea(self.root)!=self._area:
            self.fit_to_workarea()
        if self._monitor_job is None:self._monitor_job=self.root.after(1500,self._monitor)

    def _destroy(self,event):
        if event.widget!=self.root:return
        for job in (self._layout_job,self._monitor_job,self._geometry_job):
            if job is not None:
                try:self.root.after_cancel(job)
                except tk.TclError:pass
