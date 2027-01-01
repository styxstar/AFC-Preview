"""Persistent FC preferences, independent standby and actual input ownership."""
from __future__ import annotations

import json
import time

from AFC2Control import atomic

KEYS = {"SRS": "star_emergency", "VSS": "vss_enabled"}
NAMES = {"SRS": "SRS – Star Recovery System", "VSS": "VSS – Automatische Systemerkundung"}


class Modes:
    def __init__(self, supervisor):
        self.s = supervisor
        self.cache = {}
        self.path = supervisor.root / "afc2-autostart.json"
        self.auto = dict.fromkeys(KEYS, False)
        try:
            settings = json.loads(self.path.read_text("utf-8-sig"))
            if not isinstance(settings, dict):
                raise ValueError("Autostart-Format")
            self.auto.update({m: settings.get(m) is True for m in KEYS})
        except FileNotFoundError:
            pass
        except (ValueError, OSError) as exc:
            self.s.log("Autostart aus · " + str(exc))

    def configure_start(self, module, value):
        if module not in KEYS or type(value) is not bool:
            raise ValueError("Ungültige Autostart-Option")
        updated = {**self.auto, module: value}
        atomic(self.path, updated)
        self.auto = updated
        return module + (" · Autostart an" if value else " · Autostart aus")

    def start_services(self):
        for module, start in self.auto.items():
            if start and module in self.s.slot_ids and module not in self.s.workers:
                try:
                    if not self.installed(module):
                        raise ValueError("kein passendes Zusatzmodul")
                    self.s.start(module)
                except Exception as exc:
                    self.s.event(module + " · Autostart fehlgeschlagen · " + str(exc))

    def installed(self, module):
        if module not in self.s.slot_ids:
            return False
        try:
            if module == "VSS":
                import AFC2Survey
                return AFC2Survey.installed(self.s)
            from AFC2SRS import integrated
            return module == "SRS" and integrated(self.s.module(module))
        except (OSError, ValueError, TypeError, KeyError):
            return False

    def enabled(self, slot, module):
        config = self.s.config
        if slot not in config.sharing_slots or KEYS[module] not in config.desc(slot, True):
            return False
        revision, values = self.cache.get(slot, (None, {}))
        if revision != config.revision:
            values = config.effective(slot)
            self.cache[slot] = (config.revision, values)
        return values.get(KEYS[module]) is True

    def set(self, slot, module, value):
        if slot in self.s.updating or module not in KEYS or type(value) is not bool:
            raise ValueError("Ungültige oder gesperrte Sub-Mode-Einstellung")
        if slot not in self.s.config.sharing_slots:
            raise ValueError("Kein Navigationsmodul")
        self.s.config.edit_slot(slot, {KEYS[module]: value}, running=slot in self.s.workers)
        self.s.survey.next_policy = 0.
        self.s.event("FC-" + slot + " · " + module + (" aktiviert" if value else " deaktiviert")
                     + " · gilt für den nächsten Einsatz")
        return self.s.notice

    def ready(self, module):
        if module == "VSS":
            return self.s.survey.ready()
        return self.s.srs.ready("SRS", time.time())

    def status(self, slot, module):
        worker = self.s.workers.get(module)
        running = bool(worker and worker["proc"].poll() is None)
        owner = bool(running and self.s.active == module and self.s.broker
                     and self.s.broker.gate.owner == worker["token"])
        return dict(installed=self.installed(module), running=running,
                    ready=running and self.ready(module), enabled=self.enabled(slot, module),
                    owner=owner)

    @staticmethod
    def selected(node):
        return node and node.get("kind") == "TNotebook" and any(
            t["text"] == "Sub Mode" and t["id"] == node.get("selected") for t in node.get("tabs", ()))

    def decorate(self, slot, packet):
        """Use the FC's real notebook. Only the supervisor can edit shared preferences."""
        root = packet.get("root")
        if not packet.get("sub_modes") or not root:
            return packet
        layout = dict(manager="pack", side="top", anchor="w", fill="x", padx=12, pady=6)
        items = []
        for module, key in KEYS.items():
            info = self.status(slot, module)
            items.append(dict(kind="TCheckbutton", id="sub-mode-" + module, text=NAMES[module],
                              checked=info["enabled"], disabled=key not in self.s.config.desc(slot, True),
                              layout=layout))
            labels = ("Installiert", "Prozess", "Bereit", "Aktiviert", "Steuerung")
            text = "    ·    ".join(label + (" ja" if flag else " nein")
                                  for label, flag in zip(labels, info.values()))
            items.append(dict(kind="TLabel", id="sub-state-" + module, text=text, layout=layout))
        items.append(dict(kind="TLabel", id="sub-info", layout=layout,
                          text="FC-" + slot + " · " + self.s.config.mode
                          + " · Änderungen gelten bei der nächsten Übergabe."))
        def replace(node):
            if self.selected(node):
                return {**node, "children": [
                    dict(kind="TFrame", id="sub-modes", children=items, layout=layout)]}
            if node.get("children"):
                return {**node, "children": [replace(c) for c in node["children"]]}
            return node
        return {**packet, "root": replace(root)}
