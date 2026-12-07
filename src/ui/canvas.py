import itertools
from dataclasses import replace
import zlib
from typing import Callable, List, Optional

from PySide6.QtWidgets import (QGraphicsView, QGraphicsScene, QGraphicsItem, QGraphicsRectItem,
                               QGraphicsPathItem, QGraphicsSimpleTextItem, QGraphicsLineItem, QMenu, QInputDialog)
from PySide6.QtGui import QCursor, QBrush, QPen, QColor, QPainter, QPainterPath, QFont, QFontMetrics
from PySide6.QtCore import Qt, Signal, QPointF, QRectF, QTimer

from core.catalog import Concept, ComposedBusinessModel, Link, UI_OBJECT_SCHEMAS

# Canvas (scene) size and behaviour
CANVAS_RECT = (0, 0, 4000, 2000)  # initial x, y, width, height
EDGE_MARGIN = 300  # the canvas grows so that no module is closer than this (scene units) to one of its edges
EDGE_GROW = 600    # ...and by this much each time, so that it does not grow at every pixel while dragging
HISTORY_LIMIT = 100  # undo steps kept
ZOOM_MIN, ZOOM_MAX, ZOOM_STEP = 0.2, 3.0, 1.15  # zoom limits and factor per wheel notch (Ctrl + wheel)

TITLE_HEIGHT = 36
PORT_HEIGHT, PORT_GAP, PORT_MARGIN, PORT_PADDING = 24, 6, 10, 14
COLUMN_GAP = 30  # minimum space between the inputs and outputs columns

NODE_COLOR = "#2c3e50"
UI_OBJECT_COLOR = "#6c3483"  # UI objects (graph, table, text, image) are not concepts, so they look different

PORT_FONT = QFont()
PORT_FONT.setPointSize(8)

# Ports are colored by data type (inputs and outputs of the same type share the color).
TYPE_COLORS = {
    "str": "#2980b9", "int": "#27ae60", "float": "#16a085", "bool": "#8e44ad",
    "list": "#d35400", "dict": "#c0392b", "UploadFile": "#7f8c8d",
}
FALLBACK_COLORS = ["#b7950b", "#1f618d", "#117864", "#76448a", "#a04000", "#922b21", "#2e4053", "#af601a"]


def type_color(type_: str) -> str:
    if type_ in TYPE_COLORS:
        return TYPE_COLORS[type_]
    return FALLBACK_COLORS[zlib.crc32(type_.encode()) % len(FALLBACK_COLORS)]


def port_text(name: str, type_: str) -> str:
    return f"{name} : {type_}"


def port_width(name: str, type_: str) -> float:
    return QFontMetrics(PORT_FONT).horizontalAdvance(port_text(name, type_)) + PORT_PADDING * 2


class PortItem(QGraphicsPathItem):
    """Rounded rectangle representing one input (left) or output (right) of a concept."""
    def __init__(self, owner: "ConceptItem", name: str, type_: str, is_output: bool, x: float, y: float, width: float):
        super().__init__(owner)
        self.owner, self.name, self.type, self.is_output, self.width = owner, name, type_, is_output, width
        self.connections: List["ConnectionLine"] = []

        path = QPainterPath()
        path.addRoundedRect(0, 0, width, PORT_HEIGHT, PORT_HEIGHT / 2, PORT_HEIGHT / 2)
        self.setPath(path)
        self.setPos(x, y)
        self.setBrush(QBrush(QColor(type_color(type_))))
        self.setPen(QPen(QColor("#ecf0f1")))
        self.setToolTip(f"{name} : {type_}")
        self.setZValue(1)

        label = QGraphicsSimpleTextItem(port_text(name, type_), self)
        label.setFont(PORT_FONT)
        label.setBrush(QBrush(QColor("white")))
        label.setPos((width - label.boundingRect().width()) / 2,
                     (PORT_HEIGHT - label.boundingRect().height()) / 2)

    def anchor(self) -> QPointF:
        """Scene point where connection lines attach: right edge of outputs, left edge of inputs."""
        x = self.width if self.is_output else 0
        return self.mapToScene(QPointF(x, PORT_HEIGHT / 2))

    def can_connect_to(self, other: "PortItem") -> bool:
        """An output can feed an input of another concept when the types match and no cycle is created. The input of
        a UI object accepts the types listed for it in the catalog (Graph: dict | list, Table: list, Text: any)."""
        return (self.is_output and not other.is_output and self.owner is not other.owner and not self.owner.concept.is_ui_object
                and (other.owner.concept.accepts(self.type) if other.owner.concept.is_ui_object else self.type == other.type)
                and not other.owner.reaches(self.owner))


class ConnectionLine(QGraphicsLineItem):
    def __init__(self, source: PortItem, dest: PortItem):
        super().__init__()
        self.source, self.dest = source, dest
        pen = QPen(QColor("#27ae60"))
        pen.setWidth(3)
        self.setPen(pen)
        self.setZValue(1)  # above the concept squares (z=0) and their ports
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        source.connections.append(self)
        dest.connections.append(self)
        self.update_position()

    def update_position(self):
        a, b = self.source.anchor(), self.dest.anchor()
        self.setLine(a.x(), a.y(), b.x(), b.y())

    def detach(self):
        for port in (self.source, self.dest):
            if self in port.connections:
                port.connections.remove(self)
        if self.scene():
            self.scene().removeItem(self)


class ConceptItem(QGraphicsRectItem):
    """Square with the concept title; inputs on the left and outputs on the right as rounded rectangles."""
    def __init__(self, concept: Concept, x, y):
        super().__init__(0, 0, 10, 10)
        self.concept = concept
        self.setPos(x, y)
        self.setBrush(QBrush(QColor(UI_OBJECT_COLOR if concept.is_ui_object else NODE_COLOR)))
        self.setPen(QPen(QColor("#ecf0f1")))
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable |
                      QGraphicsItem.GraphicsItemFlag.ItemIsSelectable |
                      QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)

        title = self.title_item = QGraphicsSimpleTextItem(concept.title, self)
        title.setBrush(QBrush(QColor("white")))
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        
        self.setToolTip(f"UI object: shows the outputs linked to it as a {concept.ui_format.lower()} in the generated platform.\n"
                        f"{UI_OBJECT_SCHEMAS[concept.ui_format]}"
                        if concept.is_ui_object else f"{concept.package} / {concept.group} / {concept.name}")
        inputs = [(d.name, d.type) for d in concept.inputs]
        outputs = [(d.name, d.type) for d in concept.outputs]
        step = PORT_HEIGHT + PORT_GAP
        # Size the node to its content: each column is as wide as its longest "name : type"
        in_width = max((port_width(n, t) for n, t in inputs), default=0)
        out_width = max((port_width(n, t) for n, t in outputs), default=0)
        self._ports_width, self._out_width = in_width + out_width + COLUMN_GAP + 2 * PORT_MARGIN, out_width
        width = max(self._ports_width, title.boundingRect().width() + 2 * PORT_MARGIN)
        self.inputs = [PortItem(self, n, t, False, PORT_MARGIN, TITLE_HEIGHT + i * step, in_width)
                       for i, (n, t) in enumerate(inputs)]
        self.outputs = [PortItem(self, n, t, True, width - PORT_MARGIN - out_width, TITLE_HEIGHT + i * step, out_width)
                        for i, (n, t) in enumerate(outputs)]
        title.setPos((width - title.boundingRect().width()) / 2, 8)
        if concept.is_ui_object:
            self.inputs[0].setToolTip(UI_OBJECT_SCHEMAS[concept.ui_format])
            self.outputs[0].setToolTip("Not connectable: the result is shown in the generated platform")
        self.setRect(0, 0, width, TITLE_HEIGHT + max(len(inputs), len(outputs), 1) * step + PORT_MARGIN)

    def rename(self, label: str):
        """Shows `label` as the title of a UI object (its key, the unique id, does not change) and resizes the node."""
        self.concept = replace(self.concept, label=label.strip())
        self.title_item.setText(self.concept.title)
        width = max(self._ports_width, self.title_item.boundingRect().width() + 2 * PORT_MARGIN)
        self.title_item.setPos((width - self.title_item.boundingRect().width()) / 2, 8)
        for port in self.outputs:
            port.setX(width - PORT_MARGIN - self._out_width)
        self.setRect(0, 0, width, self.rect().height())
        for port in self.ports():
            for line in port.connections:
                line.update_position()

    def reaches(self, target: "ConceptItem") -> bool:
        """True if `target` is downstream of this concept (following output connections)."""
        seen, stack = set(), [self]
        while stack:
            item = stack.pop()
            if item is target:
                return True
            if id(item) in seen:
                continue
            seen.add(id(item))
            stack += [line.dest.owner for port in item.outputs for line in port.connections]
        return False

    def ports(self) -> List[PortItem]:
        return self.inputs + self.outputs

    def port(self, name: str, is_output: bool) -> Optional[PortItem]:
        return next((p for p in (self.outputs if is_output else self.inputs) if p.name == name), None)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for port in self.ports():
                for line in port.connections:
                    line.update_position()
            if self.scene() is not None and hasattr(self.scene(), "grow_to_fit"):
                self.scene().grow_to_fit(self.sceneBoundingRect())
        return super().itemChange(change, value)


class CanvasScene(QGraphicsScene):
    """The canvas grows (never shrinks while it is used) when a module gets closer than EDGE_MARGIN to an edge."""
    grown = Signal(float, float)  # how much it grew to the left and to the top: the view compensates it

    def grow_to_fit(self, item_rect: QRectF):
        rect = self.sceneRect()
        need = item_rect.adjusted(-EDGE_MARGIN, -EDGE_MARGIN, EDGE_MARGIN, EDGE_MARGIN)
        left = EDGE_GROW * -(-(rect.left() - need.left()) // EDGE_GROW) if need.left() < rect.left() else 0
        top = EDGE_GROW * -(-(rect.top() - need.top()) // EDGE_GROW) if need.top() < rect.top() else 0
        right = EDGE_GROW * -(-(need.right() - rect.right()) // EDGE_GROW) if need.right() > rect.right() else 0
        bottom = EDGE_GROW * -(-(need.bottom() - rect.bottom()) // EDGE_GROW) if need.bottom() > rect.bottom() else 0
        if left or top or right or bottom:
            self.setSceneRect(rect.adjusted(-left, -top, right, bottom))
            if left or top:
                self.grown.emit(left, top)


class Canvas(QGraphicsView):
    business_models_changed = Signal(list)  # List[ComposedBusinessModel]
    view_moved = Signal(int, int)  # scrollbar values (x, y) every time the visible area moves

    def __init__(self, concept_lookup: Optional[Callable[[str], Optional[Concept]]] = None):
        super().__init__()
        self.concept_lookup = concept_lookup or (lambda key: None)
        self.scene = CanvasScene(*CANVAS_RECT)
        self.scene.grown.connect(self._on_scene_grown)
        self.setScene(self.scene)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setAcceptDrops(True)
        self.setBackgroundBrush(QBrush(QColor("#34495e")))
        self.business_models: List[ComposedBusinessModel] = []
        self._drag_source: Optional[PortItem] = None
        self._drag_line: Optional[QGraphicsLineItem] = None
        self._pan_last = None  # last mouse position while panning with the middle button
        self._pending_view: Optional[tuple] = None  # a position asked before the view had its final size
        for bar in (self.horizontalScrollBar(), self.verticalScrollBar()):
            bar.valueChanged.connect(lambda _=None: self.view_moved.emit(*self.view_position()))
        self.zoom = 1.0
        self._clipboard = None  # copied modules: {"concepts": [{"key", "dx", "dy", "label"}], "connections": [(src idx, out, dst idx, in)]}
        self._batching = False  # True while many changes are applied at once: the pipelines are composed at the end
        self._history, self._history_at = [self.serialize()], 0  # snapshots of the canvas, for undo/redo

    # -- zoom and canvas size -----------------------------------------------
    def _on_scene_grown(self, left: float, top: float):
        """Growing to the left/top moves the origin of the scrollbars: scroll by the same amount to keep what is seen in place."""
        if self._pending_view is None:  # while a position is being restored it is applied afterwards
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + round(left * self.zoom))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + round(top * self.zoom))

    def set_zoom(self, zoom: float):
        zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        self.scale(zoom / self.zoom, zoom / self.zoom)
        self.zoom = zoom

    def wheelEvent(self, event):
        """Ctrl + wheel zooms around the mouse; the wheel alone scrolls as usual."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.set_zoom(self.zoom * (ZOOM_STEP if event.angleDelta().y() > 0 else 1 / ZOOM_STEP))
            event.accept()
        else:
            super().wheelEvent(event)

    # -- visible area -------------------------------------------------------
    def view_position(self) -> tuple:
        return self.horizontalScrollBar().value(), self.verticalScrollBar().value()

    def set_view_position(self, x: int, y: int):
        """Scrolls to (x, y). The scrollbar ranges only exist once the view has its size, so a position that does not
        fit yet is kept and applied when the view is shown or resized."""
        self._pending_view = (x, y)
        self._apply_pending_view()

    def _apply_pending_view(self):
        if self._pending_view is None:
            return
        x, y = self._pending_view
        self.horizontalScrollBar().setValue(x)
        self.verticalScrollBar().setValue(y)
        if self.isVisible() and self.view_position() == (x, y):
            # Qt still shifts the view when its first resize is processed, so the position is applied once more
            # on the next turn of the event loop before it is let go
            QTimer.singleShot(0, self._release_pending_view)

    def _release_pending_view(self):
        if self._pending_view is not None:
            x, y = self._pending_view
            self.horizontalScrollBar().setValue(x)
            self.verticalScrollBar().setValue(y)
            self._pending_view = None

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_pending_view()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_pending_view()

    # -- queries ----------------------------------------------------------
    def concept_items(self) -> List[ConceptItem]:
        return [i for i in self.scene.items() if isinstance(i, ConceptItem)]

    def connection_lines(self) -> List[ConnectionLine]:
        return [i for i in self.scene.items() if isinstance(i, ConnectionLine)]

    def _port_at(self, view_pos) -> Optional[PortItem]:
        return next((i for i in self.scene.items(self.mapToScene(view_pos)) if isinstance(i, PortItem)), None)

    # -- undo / redo --------------------------------------------------------
    def reset_history(self):
        """Forgets the undo steps: the canvas as it is now is the starting point (a project was loaded)."""
        self._history, self._history_at = [self.serialize()], 0

    def _commit(self):
        """Records the canvas as a new undo step if something changed since the last one."""
        state = self.serialize()
        if state == self._history[self._history_at]:
            return
        del self._history[self._history_at + 1:]  # a new change discards what could be redone
        self._history.append(state)
        self._history = self._history[-HISTORY_LIMIT:]
        self._history_at = len(self._history) - 1

    def undo(self):
        if self._history_at > 0:
            self._history_at -= 1
            self._load_state(self._history[self._history_at])

    def redo(self):
        if self._history_at < len(self._history) - 1:
            self._history_at += 1
            self._load_state(self._history[self._history_at])

    def _load_state(self, state):
        """Replaces the content of the canvas by a serialized state (the size and zoom of the canvas are kept)."""
        concepts, connections = state
        self._batching = True
        try:
            self.scene.clear()
            self._drag_source = self._drag_line = None
            for placed in concepts:
                concept = self.concept_lookup(placed["key"])
                if concept is None:
                    continue
                if placed.get("label"):
                    concept = replace(concept, label=placed["label"])
                self.add_concept(concept, placed["x"], placed["y"])
            for c in connections:
                self.connect_by_name(c["src"], c["out"], c["dst"], c["in"])
        finally:
            self._batching = False
        self.refresh_business_models()

    # -- copy / paste -------------------------------------------------------
    def copy_selection(self):
        items = [i for i in self.concept_items() if i.isSelected()]
        if not items:
            return
        x0, y0 = min(i.pos().x() for i in items), min(i.pos().y() for i in items)
        index = {id(i): n for n, i in enumerate(items)}
        self._clipboard = {
            "concepts": [{"key": i.concept.key, "dx": i.pos().x() - x0, "dy": i.pos().y() - y0, "label": i.concept.label}
                         for i in items],
            # only the connections between copied modules are copied
            "connections": [(index[id(l.source.owner)], l.source.name, index[id(l.dest.owner)], l.dest.name)
                            for l in self.connection_lines() if id(l.source.owner) in index and id(l.dest.owner) in index]}

    def paste(self):
        """Pastes the copied modules (and the connections among them) as new instances, at the mouse if it is over the canvas."""
        if not self._clipboard:
            return
        cursor = self.viewport().mapFromGlobal(QCursor.pos())
        origin = self.mapToScene(cursor if self.viewport().rect().contains(cursor) else self.viewport().rect().center())
        self.scene.clearSelection()
        created = []
        self._batching = True
        try:
            for placed in self._clipboard["concepts"]:
                concept = self.concept_lookup(placed["key"])
                if concept is None:
                    created.append(None)
                    continue
                taken = {i.concept.instance for i in self.concept_items() if i.concept.base_key == concept.base_key}
                concept = replace(concept, instance=next(n for n in itertools.count(1) if n not in taken),
                                  label=placed["label"])
                created.append(self.add_concept(concept, origin.x() + placed["dx"], origin.y() + placed["dy"]))
            for src, out, dst, inp in self._clipboard["connections"]:
                if created[src] and created[dst]:
                    self.connect_ports(created[src].port(out, True), created[dst].port(inp, False))
        finally:
            self._batching = False
        for item in created:
            if item:
                item.setSelected(True)
        self.refresh_business_models()
        self._commit()

    # -- model ------------------------------------------------------------
    def clear_canvas(self):
        self.scene.clear()
        self.scene.setSceneRect(*CANVAS_RECT)
        self.refresh_business_models()

    def add_concept(self, concept: Concept, x: float, y: float) -> ConceptItem:
        item = ConceptItem(concept, x, y)
        self.scene.addItem(item)
        self.scene.grow_to_fit(item.sceneBoundingRect())
        self.refresh_business_models()
        return item

    def connect_ports(self, source: PortItem, dest: PortItem) -> bool:
        if not source.can_connect_to(dest):
            return False
        if any(line.source is source for line in dest.connections):
            return False  # already connected; an input may be fed by several outputs (alternative pipelines)
        self.scene.addItem(ConnectionLine(source, dest))
        self.refresh_business_models()
        return True

    def connect_by_name(self, src_key: str, out_name: str, dst_key: str, in_name: str) -> bool:
        by_key = {i.concept.key: i for i in self.concept_items()}
        src, dst = by_key.get(src_key), by_key.get(dst_key)
        if not src or not dst:
            return False
        out_port, in_port = src.port(out_name, True), dst.port(in_name, False)
        return bool(out_port and in_port and self.connect_ports(out_port, in_port))

    def refresh_business_models(self):
        """A business model is a pipeline: a final concept (one whose outputs feed nothing) with everything upstream
        of it, ordered so that producers run before consumers. An input fed by several outputs is an alternative:
        each choice of one source per such input is its own business model."""
        if self._batching:
            return
        by_id = {id(i): i for i in self.concept_items() if not i.concept.is_ui_object}
        links = {}  # (src id, dst id) -> Link, for every connection between concepts
        shown = []  # links from an output to a UI object: not part of any pipeline, shown by the models having the source
        for line in self.connection_lines():
            src, dst = line.source.owner, line.dest.owner
            link = Link(src.concept, line.source.name, dst.concept, line.dest.name)
            if dst.concept.is_ui_object:
                shown.append((id(src), link))
            else:
                links[(id(src), id(dst), line.dest.name, line.source.name)] = link

        def position(k):
            return by_id[k].pos().x(), by_id[k].pos().y()

        def compose(group, chosen):
            mine = [key for key in chosen if key[1] in group]
            order, pending = [], set(group)  # topological order (the graph is acyclic by construction)
            while pending:
                ready = sorted((k for k in pending if all(key[0] not in pending for key in mine if key[1] == k)), key=position)
                order += ready
                pending -= set(ready)
            return ComposedBusinessModel([by_id[k].concept for k in order],
                                         [links[key] for k in order for key in sorted(mine) if key[1] == k],
                                         [link for src, link in shown if src in group])

        feeding = {}  # (dst id, input name) -> every link key feeding that input
        for key in links:
            feeding.setdefault((key[1], key[2]), []).append(key)

        # Inputs that can be fed by the same set of producers are the same choice (a simulator or a CSV upload for
        # the consumption data of several modules). A valid pipeline makes that choice once: it cannot take the data
        # of one module from the simulator and the data of another, in the same pipeline, from the CSV.
        alternatives = {}  # (dst id, input name) -> the set of producers that can feed it (only inputs with a choice)
        for slot, keys in feeding.items():
            if len(keys) > 1:
                alternatives[slot] = frozenset(key[0] for key in keys)

        def conflicts(links_chosen) -> bool:
            picked = {}  # set of alternatives -> producers picked from it, over every input with that set
            for key in links_chosen:
                options = alternatives.get((key[1], key[2]))
                if options is not None:
                    picked.setdefault(options, set()).add(key[0])
            return any(len(producers) > 1 for producers in picked.values())

        def expand(done, pending, chosen):
            """Yields (concepts, links) for every valid way of picking one source per fed input, upstream of `pending`."""
            if not pending:
                yield done, chosen
                return
            node = min(pending)
            inputs = [keys for (dst, _), keys in feeding.items() if dst == node]
            choices = list(itertools.product(*inputs))
            # the alternatives of a concept are its alternative producers, so every input with several sources must
            # take its source from the same producer (otherwise A.x + B.y and B.x + A.y would be extra pipelines)
            consistent = [c for c in choices if len({key[0] for key in c if len(feeding[(key[1], key[2])]) > 1}) <= 1]
            for choice in consistent or choices:
                if conflicts(chosen | set(choice)):
                    continue  # mixes two alternatives of the same data in one pipeline: not a valid pipeline
                producers = {key[0] for key in choice}
                yield from expand(done | {node}, (pending - {node}) | (producers - done - {node}), chosen | set(choice))

        # one business model per final concept (feeds nothing) and per way of reaching it from its producers
        found = []
        sinks = [k for k in sorted(by_id, key=position) if not any(key[0] == k for key in links)]
        for sink in sinks:
            for group, chosen in expand(frozenset(), {sink}, frozenset()):
                found.append(compose(set(group), chosen))
        self.business_models = found
        self.business_models_changed.emit(found)

    def serialize(self):
        """Returns (concepts, connections) in the format stored in the project file."""
        concepts = [{"key": i.concept.key, "x": i.pos().x(), "y": i.pos().y(), **({"label": i.concept.label} if i.concept.label else {})}
                    for i in self.concept_items()]
        connections = [{"src": l.source.owner.concept.key, "out": l.source.name,
                        "dst": l.dest.owner.concept.key, "in": l.dest.name} for l in self.connection_lines()]
        return concepts, connections

    # -- interaction: drag from an output port to a compatible input port -------
    def _set_targets_highlight(self, source: Optional[PortItem]):
        for item in self.concept_items():
            for port in item.inputs:
                port.setOpacity(0.35 if source and not source.can_connect_to(port) else 1.0)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:  # pan the canvas
            self._pan_last = event.pos()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        port = self._port_at(event.pos())
        if event.button() == Qt.MouseButton.LeftButton and port and port.is_output:
            self._drag_source = port
            self._drag_line = QGraphicsLineItem()
            self._drag_line.setPen(QPen(QColor("#f1c40f"), 2, Qt.PenStyle.DashLine))
            self._drag_line.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self._drag_line.setZValue(2)
            self.scene.addItem(self._drag_line)
            self._update_drag_line(event.pos())
            self._set_targets_highlight(port)
            return
        super().mousePressEvent(event)

    def _update_drag_line(self, view_pos):
        a, b = self._drag_source.anchor(), self.mapToScene(view_pos)
        self._drag_line.setLine(a.x(), a.y(), b.x(), b.y())

    def mouseMoveEvent(self, event):
        if self._pan_last is not None:
            delta = event.pos() - self._pan_last
            self._pan_last = event.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return
        if self._drag_source:
            self._update_drag_line(event.pos())
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton and self._pan_last is not None:
            self._pan_last = None
            self.viewport().unsetCursor()
            event.accept()
            return
        if self._drag_source:
            target = self._port_at(event.pos())
            self.scene.removeItem(self._drag_line)
            source, self._drag_source, self._drag_line = self._drag_source, None, None
            self._set_targets_highlight(None)
            if target:
                self.connect_ports(source, target)
                self._commit()
            return
        super().mouseReleaseEvent(event)
        self._commit()  # a module may have been moved

    def keyPressEvent(self, event):
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if ctrl and event.key() == Qt.Key.Key_Z:
            self.redo() if shift else self.undo()
        elif ctrl and event.key() == Qt.Key.Key_Y:
            self.redo()
        elif ctrl and event.key() == Qt.Key.Key_C:
            self.copy_selection()
        elif ctrl and event.key() == Qt.Key.Key_V:
            self.paste()
        elif event.modifiers() & Qt.KeyboardModifier.ControlModifier and event.key() in (
                Qt.Key.Key_0, Qt.Key.Key_Plus, Qt.Key.Key_Equal, Qt.Key.Key_Minus):
            self.set_zoom(1.0 if event.key() == Qt.Key.Key_0 else
                          self.zoom * (1 / ZOOM_STEP if event.key() == Qt.Key.Key_Minus else ZOOM_STEP))
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            for item in self.scene.selectedItems():
                if isinstance(item, ConnectionLine):
                    item.detach()
                elif isinstance(item, ConceptItem):
                    for port in item.ports():
                        for line in list(port.connections):
                            line.detach()
                    self.scene.removeItem(item)
            self.refresh_business_models()
            self._commit()
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        """Right click on a UI object: rename it."""
        item = next((i for i in self.items(event.pos()) if isinstance(i, ConceptItem)), None)
        item = item or next((i.owner for i in self.items(event.pos()) if isinstance(i, PortItem)), None)
        if item is None or not item.concept.is_ui_object:
            return
        menu = QMenu(self)
        rename = menu.addAction("Rename...")
        if menu.exec(event.globalPos()) is rename:
            name, ok = QInputDialog.getText(self, "Rename", f"Name of this {item.concept.ui_format.lower()}:", text=item.concept.title)
            if ok and name.strip():
                item.rename(name)
                self.refresh_business_models()
                self._commit()  # the name is also the title of its visualization in the generated platform

    # -- drag and drop from the concept toolbox ---------------------------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasText():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dropEvent(self, event):
        concept = self.concept_lookup(event.mimeData().text())
        event.acceptProposedAction()
        if concept is None:
            return
        # Any module can be placed as many times as wanted, each one with its own number. The instances share the
        # module's ontology, so dropping it again adds a node to the canvas but not an endpoint to the API.
        taken = {i.concept.instance for i in self.concept_items() if i.concept.base_key == concept.base_key}
        concept = replace(concept, instance=next(n for n in itertools.count(1) if n not in taken))
        pos = self.mapToScene(event.position().toPoint())
        self.add_concept(concept, pos.x(), pos.y())
        self._commit()
