"""Native KDE Plasma StatusNotifierItem (SNI) + DBusMenu tray icon via Gio.DBus."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="i" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <method name="Activate">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="ContextMenu">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <signal name="NewIcon"/>
    <signal name="NewStatus">
      <arg name="status" type="s"/>
    </signal>
  </interface>
</node>
"""

DBUSMENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="Status" type="s" access="read"/>
    <method name="GetLayout">
      <arg name="parentId" type="i" direction="in"/>
      <arg name="recursionDepth" type="i" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="revision" type="u" direction="out"/>
      <arg name="layout" type="(ia{sv}av)" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg name="ids" type="ai" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="properties" type="a(ia{sv})" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg name="id" type="i" direction="in"/>
      <arg name="name" type="s" direction="in"/>
      <arg name="value" type="v" direction="out"/>
    </method>
    <method name="Event">
      <arg name="id" type="i" direction="in"/>
      <arg name="eventId" type="s" direction="in"/>
      <arg name="data" type="v" direction="in"/>
      <arg name="timestamp" type="u" direction="in"/>
    </method>
    <method name="AboutToShow">
      <arg name="id" type="i" direction="in"/>
      <arg name="needUpdate" type="b" direction="out"/>
    </method>
  </interface>
</node>
"""


class EclipseTray:
    """System tray icon for KDE Plasma / Wayland via org.kde.StatusNotifierItem."""

    def __init__(self, on_toggle: Callable[[], None], on_quit: Callable[[], None]) -> None:
        self._on_toggle = on_toggle
        self._on_quit = on_quit
        self._bus: Optional[Gio.DBusConnection] = None
        self._reg_ids: list[int] = []
        self._owner_id: Optional[int] = None
        self._registered = False

        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            sni_info = Gio.DBusNodeInfo.new_for_xml(SNI_XML)
            menu_info = Gio.DBusNodeInfo.new_for_xml(DBUSMENU_XML)

            rid1 = self._bus.register_object(
                "/StatusNotifierItem",
                sni_info.interfaces[0],
                self._on_sni_call,
                self._on_sni_get_prop,
                None,
            )
            rid2 = self._bus.register_object(
                "/MenuBar",
                menu_info.interfaces[0],
                self._on_menu_call,
                self._on_menu_get_prop,
                None,
            )
            self._reg_ids = [rid1, rid2]

            bus_name = self._bus.get_unique_name()
            if bus_name:
                self._bus.call_sync(
                    "org.kde.StatusNotifierWatcher",
                    "/StatusNotifierWatcher",
                    "org.kde.StatusNotifierWatcher",
                    "RegisterStatusNotifierItem",
                    GLib.Variant("(s)", (bus_name,)),
                    None,
                    Gio.DBusCallFlags.NONE,
                    2000,
                    None,
                )
                self._registered = True
        except Exception:
            self._registered = False

    @property
    def is_registered(self) -> bool:
        return self._registered

    def _on_sni_get_prop(
        self, _conn: Gio.DBusConnection, _sender: str, _path: str, _iface: str, prop: str
    ) -> Optional[GLib.Variant]:
        props = {
            "Category": GLib.Variant("s", "Hardware"),
            "Id": GLib.Variant("s", "io.github.lastmeee.Eclipse"),
            "Title": GLib.Variant("s", "Eclipse"),
            "Status": GLib.Variant("s", "Active"),
            "WindowId": GLib.Variant("i", 0),
            "IconName": GLib.Variant("s", "io.github.lastmeee.Eclipse"),
            "IconThemePath": GLib.Variant("s", str(Path.home() / ".local" / "share" / "icons" / "hicolor")),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/MenuBar"),
        }
        return props.get(prop)

    def _on_sni_call(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        method: str,
        _params: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        if method in ("Activate", "SecondaryActivate"):
            GLib.idle_add(lambda: (self._on_toggle(), False)[1])
        invocation.return_value(None)

    def _on_menu_get_prop(
        self, _conn: Gio.DBusConnection, _sender: str, _path: str, _iface: str, prop: str
    ) -> Optional[GLib.Variant]:
        if prop == "Version":
            return GLib.Variant("u", 3)
        if prop == "Status":
            return GLib.Variant("s", "normal")
        return None

    def _menu_item(self, item_id: int, props: dict[str, GLib.Variant], children: list[GLib.Variant]) -> GLib.Variant:
        return GLib.Variant("(ia{sv}av)", (item_id, props, children))

    def _on_menu_call(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        method: str,
        params: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        if method == "GetLayout":
            c_toggle = self._menu_item(
                1,
                {"label": GLib.Variant("s", "Показать / Скрыть Eclipse"), "enabled": GLib.Variant("b", True), "visible": GLib.Variant("b", True)},
                [],
            )
            c_sep = self._menu_item(
                2,
                {"type": GLib.Variant("s", "separator"), "visible": GLib.Variant("b", True)},
                [],
            )
            c_quit = self._menu_item(
                3,
                {"label": GLib.Variant("s", "Выход"), "enabled": GLib.Variant("b", True), "visible": GLib.Variant("b", True)},
                [],
            )
            root = (0, {"children-display": GLib.Variant("s", "submenu")}, [c_toggle, c_sep, c_quit])
            invocation.return_value(GLib.Variant("(u(ia{sv}av))", (1, root)))
            return
        if method == "GetGroupProperties":
            invocation.return_value(GLib.Variant("(a(ia{sv}))", ([],)))
            return
        if method == "GetProperty":
            invocation.return_value(GLib.Variant("(v)", (GLib.Variant("s", ""),)))
            return
        if method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
            return
        if method == "Event":
            item_id, event_id, _data, _ts = params.unpack()
            if event_id == "clicked":
                if item_id == 1:
                    GLib.idle_add(lambda: (self._on_toggle(), False)[1])
                elif item_id == 3:
                    GLib.idle_add(lambda: (self._on_quit(), False)[1])
            invocation.return_value(None)
            return
        invocation.return_value(None)

    def destroy(self) -> None:
        if self._bus:
            for rid in self._reg_ids:
                try:
                    self._bus.unregister_object(rid)
                except Exception:
                    pass
            self._reg_ids.clear()
