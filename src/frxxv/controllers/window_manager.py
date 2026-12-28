"""Own the window factories, shared signals, and links for one viewer."""

from PySide6.QtCore import QObject, Qt


class WindowManager(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._signals = {}
        self._factories = {}
        self._windows = {}
        self._links = {}
        self._disconnect = {}

    def register_signals(self, signal_type):
        """Create the shared instance of a QObject signal bundle."""
        if signal_type not in self._signals:
            self._signals[signal_type] = signal_type(self)

    def signals(self, signal_type):
        return self._signals[signal_type]

    def register_type(self, kind, factory):
        if kind in self._factories:
            raise ValueError(f"Window type {kind!r} is already registered")
        self._factories[kind] = factory

    def open_window(self, kind, **options):
        if kind in self._windows:
            state = self._windows[kind]
            window = state.main_window
            if window.isMinimized():
                window.showNormal()
            else:
                window.show()
            window.raise_()
            window.activateWindow()
            return state
        return self.register_window(kind, self._factories[kind](**options))

    def register_window(self, kind, state):
        if self._windows.get(kind) is state:
            return state
        if kind in self._windows:
            raise ValueError(f"A {kind!r} window is already open")
        self._windows[kind] = state
        window = state.main_window
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        window.closed.connect(lambda: self._remove_window(kind, state))
        window.destroyed.connect(state.deleteLater)
        for roles in self._links:
            if kind in roles:
                self._connect_link(roles)
        return state

    def register_link(self, roles, connect):
        """Connect a pair of windows, with a cleanup callback for either close."""
        if roles in self._links:
            raise ValueError(f"A window link for {roles!r} is already registered")
        self._links[roles] = connect
        self._connect_link(roles)

    def _connect_link(self, roles):
        if roles not in self._disconnect and all(role in self._windows for role in roles):
            self._disconnect[roles] = self._links[roles](*(self._windows[role] for role in roles))

    def _remove_window(self, kind, state):
        if self._windows.get(kind) is not state:
            return
        self._windows.pop(kind)
        for roles in tuple(self._disconnect):
            if kind in roles:
                self._disconnect.pop(roles)()
