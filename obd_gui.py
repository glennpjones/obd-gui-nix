#!/usr/bin/env python3
"""Small OBD-II viewer: live engine data + stored/pending fault codes.

Usage:
    python obd_gui.py              # connect to /dev/ttyUSB0 (changeable in the UI)
    python obd_gui.py --demo       # fake data, no car needed
"""
import queue
import random
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

DEMO = "--demo" in sys.argv

if not DEMO:
    import obd

# (label, python-OBD command name, unit to display, decimals)
LIVE = [
    ("RPM", "RPM", "rpm", 0),
    ("Speed", "SPEED", "km/h", 0),
    ("Coolant temp", "COOLANT_TEMP", "°C", 0),
    ("Intake air temp", "INTAKE_TEMP", "°C", 0),
    ("Engine load", "ENGINE_LOAD", "%", 0),
    ("Throttle", "THROTTLE_POS", "%", 0),
    ("Intake pressure", "INTAKE_PRESSURE", "kPa", 0),
    ("MAF", "MAF", "g/s", 1),
    ("Short fuel trim B1", "SHORT_FUEL_TRIM_1", "%", 1),
    ("Long fuel trim B1", "LONG_FUEL_TRIM_1", "%", 1),
    ("Control module voltage", "CONTROL_MODULE_VOLTAGE", "V", 2),
    ("Adapter voltage", "ELM_VOLTAGE", "V", 2),
]


# ---------------------------------------------------------------- backends
class RealCar:
    def __init__(self, port):
        self.c = obd.OBD(port, fast=False, timeout=2)
        if not self.c.is_connected():
            raise RuntimeError(f"Status: {self.c.status()}. Is the ignition on?")
        self.supported = {cmd.name for cmd in self.c.supported_commands}
        self.supported.add("ELM_VOLTAGE")  # adapter command, always available

    def protocol(self):
        return self.c.protocol_name()

    def read(self, name):
        if name not in self.supported:
            return None
        r = self.c.query(obd.commands[name])
        if r.is_null():
            return None
        v = r.value
        return v.magnitude if hasattr(v, "magnitude") else v

    def status(self):
        r = self.c.query(obd.commands.STATUS)
        if r.is_null():
            return None
        return {"mil": r.value.MIL, "count": r.value.DTC_count}

    def dtcs(self):
        out = []
        for kind, cmd in (("Stored", obd.commands.GET_DTC),
                          ("Pending", obd.commands.GET_CURRENT_DTC)):
            r = self.c.query(cmd)
            for code, desc in (r.value or []):
                out.append((code, kind, desc))
        return out

    def clear(self):
        self.c.query(obd.commands.CLEAR_DTC)

    def close(self):
        self.c.close()


class FakeCar:
    def __init__(self, port):
        self.codes = [("P0299", "Stored", "Turbo/Super Charger Underboost"),
                      ("P2015", "Pending", "Intake Manifold Runner Position Sensor/Switch Circuit Range/Performance"),
                      ("P1234", "Stored", "")]

    def protocol(self):
        return "ISO 15765-4 (CAN 11/500) [demo]"

    def read(self, name):
        base = {"RPM": 820, "SPEED": 0, "COOLANT_TEMP": 88, "INTAKE_TEMP": 14,
                "ENGINE_LOAD": 22, "THROTTLE_POS": 15, "INTAKE_PRESSURE": 101,
                "MAF": 9.5, "SHORT_FUEL_TRIM_1": 0.8, "LONG_FUEL_TRIM_1": -2.3,
                "CONTROL_MODULE_VOLTAGE": 14.1, "ELM_VOLTAGE": 14.0}[name]
        return base * random.uniform(0.97, 1.03)

    def status(self):
        return {"mil": bool(self.codes), "count": sum(k == "Stored" for _, k, _ in self.codes)}

    def dtcs(self):
        return list(self.codes)

    def clear(self):
        self.codes = []

    def close(self):
        pass


# ---------------------------------------------------------------- worker
class Worker(threading.Thread):
    """Owns the serial connection; the GUI talks to it via queues."""

    def __init__(self, port, out):
        super().__init__(daemon=True)
        self.port, self.out = port, out
        self.jobs = queue.Queue()
        self.stop = threading.Event()
        self.live = threading.Event()

    def run(self):
        try:
            car = (FakeCar if DEMO else RealCar)(self.port)
        except Exception as e:
            self.out.put(("error", f"Could not connect: {e}"))
            return
        self.out.put(("connected", car.protocol()))
        self.jobs.put("codes")
        try:
            while not self.stop.is_set():
                try:
                    job = self.jobs.get(timeout=0.2)
                except queue.Empty:
                    job = "live" if self.live.is_set() else None
                if job == "codes":
                    self.out.put(("status", car.status()))
                    self.out.put(("codes", car.dtcs()))
                elif job == "clear":
                    car.clear()
                    self.jobs.put("codes")
                elif job == "live":
                    for _, name, _, _ in LIVE:
                        if self.stop.is_set() or not self.jobs.empty():
                            break
                        self.out.put(("value", (name, car.read(name))))
        except Exception as e:
            self.out.put(("error", f"Connection lost: {e}"))
        finally:
            car.close()
            self.out.put(("disconnected", None))


# ---------------------------------------------------------------- GUI
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("OBD viewer" + (" — DEMO" if DEMO else ""))
        self.geometry("820x560")
        self.minsize(700, 460)
        self.q = queue.Queue()
        self.worker = None

        style = ttk.Style(self)
        style.configure("Big.TLabel", font=("TkDefaultFont", 16, "bold"))
        style.configure("Mil.TLabel", font=("TkDefaultFont", 11, "bold"))

        # top bar
        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Port").pack(side="left")
        self.port = tk.StringVar(value="/dev/ttyUSB0")
        ttk.Entry(top, textvariable=self.port, width=16).pack(side="left", padx=6)
        self.btn_conn = ttk.Button(top, text="Connect", command=self.toggle_connect)
        self.btn_conn.pack(side="left")
        self.status = tk.StringVar(value="Not connected")
        ttk.Label(top, textvariable=self.status).pack(side="left", padx=12)

        body = ttk.Panedwindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # left: fault codes
        left = ttk.Labelframe(body, text="Fault codes", padding=8)
        body.add(left, weight=3)
        self.mil = tk.StringVar(value="Check engine light: –")
        self.mil_lbl = ttk.Label(left, textvariable=self.mil, style="Mil.TLabel")
        self.mil_lbl.pack(anchor="w", pady=(0, 6))
        self.tree = ttk.Treeview(left, columns=("code", "kind", "desc"), show="headings", height=10)
        for col, txt, w in (("code", "Code", 70), ("kind", "Type", 70), ("desc", "Description", 300)):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, stretch=(col == "desc"))
        self.tree.pack(fill="both", expand=True)
        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=(6, 0))
        self.btn_read = ttk.Button(btns, text="Read codes", command=lambda: self.send("codes"), state="disabled")
        self.btn_read.pack(side="left")
        self.btn_clear = ttk.Button(btns, text="Clear codes…", command=self.clear, state="disabled")
        self.btn_clear.pack(side="left", padx=6)
        ttk.Label(left, text="Codes without a description are VW-specific: search the code + 'Caddy'.",
                  foreground="gray", wraplength=420).pack(anchor="w", pady=(6, 0))
        self.detail = tk.StringVar()
        ttk.Label(left, textvariable=self.detail, wraplength=420).pack(anchor="w", pady=(4, 0))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.detail.set(
            " — ".join(str(v) for v in self.tree.item(self.tree.focus())["values"] if v)))

        # right: live data
        right = ttk.Labelframe(body, text="Live data", padding=8)
        body.add(right, weight=2)
        self.live_on = tk.BooleanVar(value=False)
        self.chk_live = ttk.Checkbutton(right, text="Update live", variable=self.live_on,
                                        command=self.toggle_live, state="disabled")
        self.chk_live.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.vals = {}
        for i, (label, name, unit, _) in enumerate(LIVE, start=1):
            ttk.Label(right, text=label).grid(row=i, column=0, sticky="w", pady=2)
            v = tk.StringVar(value="–")
            ttk.Label(right, textvariable=v, style="Big.TLabel" if name in ("RPM", "COOLANT_TEMP") else "TLabel",
                      width=12, anchor="e").grid(row=i, column=1, sticky="e", padx=(12, 0))
            self.vals[name] = v
        right.columnconfigure(1, weight=1)

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.poll)

    # -- actions
    def toggle_connect(self):
        if self.worker:
            self.worker.stop.set()
            self.btn_conn.config(state="disabled")
            return
        self.status.set("Connecting… (can take ~10 s)")
        self.btn_conn.config(state="disabled")
        self.worker = Worker(self.port.get(), self.q)
        self.worker.start()

    def send(self, job):
        if self.worker:
            self.worker.jobs.put(job)

    def toggle_live(self):
        if self.worker:
            (self.worker.live.set if self.live_on.get() else self.worker.live.clear)()

    def clear(self):
        if messagebox.askyesno(
                "Clear fault codes",
                "Clear all stored codes and turn off the check engine light?\n\n"
                "Do this with the ignition on and the engine OFF. It also resets the "
                "readiness monitors, so note the codes first — and a car with unset "
                "monitors may fail an emissions inspection until it has been driven a while."):
            self.send("clear")

    # -- messages from the worker
    def poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                getattr(self, "on_" + kind)(data)
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def on_connected(self, proto):
        self.status.set(f"Connected — {proto}")
        self.btn_conn.config(text="Disconnect", state="normal")
        for w in (self.btn_read, self.btn_clear, self.chk_live):
            w.config(state="normal")
        self.toggle_live()

    def on_disconnected(self, _):
        self.worker = None
        if not self.status.get().startswith(("Could not", "Connection lost")):
            self.status.set("Not connected")
        self.btn_conn.config(text="Connect", state="normal")
        for w in (self.btn_read, self.btn_clear, self.chk_live):
            w.config(state="disabled")

    def on_error(self, msg):
        self.status.set(msg)
        self.btn_conn.config(state="normal")
        if msg.startswith("Could not"):
            self.worker = None

    def on_status(self, st):
        if st is None:
            self.mil.set("Check engine light: unknown")
        else:
            on = "ON" if st["mil"] else "off"
            self.mil.set(f"Check engine light: {on}   ({st['count']} confirmed code(s))")
            self.mil_lbl.config(foreground="#c0392b" if st["mil"] else "#1e8449")

    def on_codes(self, codes):
        self.tree.delete(*self.tree.get_children())
        if not codes:
            self.tree.insert("", "end", values=("", "", "No fault codes"))
        for code, kind, desc in codes:
            self.tree.insert("", "end", values=(code, kind, desc or "(manufacturer-specific)"))

    def on_value(self, item):
        name, val = item
        _, _, unit, dec = next(x for x in LIVE if x[1] == name)
        self.vals[name].set("n/a" if val is None else f"{val:.{dec}f} {unit}")

    def on_close(self):
        if self.worker:
            self.worker.stop.set()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
