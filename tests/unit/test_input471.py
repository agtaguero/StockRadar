"""Qt input method selection must be local to the process and respect desktop overrides."""

import os
import unittest
from unittest.mock import patch

from radar.base import host as host45


class InputMethods(unittest.TestCase):
    def check_modules(self, expected=None, platform="linux", **settings):
        with patch.dict(os.environ, settings, clear=True), patch("sys.platform", platform):
            host45.configure_input_method()
            host45.configure_input_method()
            self.assertEqual(os.environ.get("QT_IM_MODULES"), expected)
            self.assertEqual(os.environ.get("QT_IM_MODULE"), settings.get("QT_IM_MODULE"))
            self.assertNotIn("QT_PLUGIN_PATH", os.environ)

    def test_fcitx_and_ibus(self):
        for hint in ("fcitx", "fcitx5"):
            self.check_modules("fcitx;ibus", QT_IM_MODULE=hint)
            self.check_modules("fcitx;ibus", XMODIFIERS="@im=" + hint)
            self.check_modules("fcitx;ibus", GTK_IM_MODULE=hint)
        self.check_modules("ibus", XMODIFIERS="@im=ibus")
        self.check_modules(
            "fcitx;ibus", WAYLAND_DISPLAY="wayland-1", QT_QPA_PLATFORM="xcb", XMODIFIERS="@im=fcitx"
        )

    def test_preserve_user_choice(self):
        self.check_modules()
        self.check_modules(platform="win32", QT_IM_MODULE="fcitx")
        self.check_modules("wayland;fcitx", QT_IM_MODULES="wayland;fcitx", QT_IM_MODULE="fcitx")
        for hint in ("ibus", "compose", "none", "custom", "wayland"):
            self.check_modules(QT_IM_MODULE=hint, XMODIFIERS="@im=fcitx")
        self.check_modules(WAYLAND_DISPLAY="wayland-0", XMODIFIERS="@im=fcitx")
        self.check_modules(XDG_SESSION_TYPE="wayland", GTK_IM_MODULE="fcitx")
        self.check_modules(QT_QPA_PLATFORM="wayland", XMODIFIERS="@im=ibus")
        self.check_modules("fcitx;ibus", QT_IM_MODULE="fcitx", WAYLAND_DISPLAY="wayland-0")

    def test_fcitx_without_ibus_package_uses_session_portal_only_for_qapplication(self):
        for settings in (
            {"QT_IM_MODULE": "fcitx5"},
            {"XMODIFIERS": "@im=fcitx"},
            {"GTK_IM_MODULE": "fcitx"},
            {"QT_IM_MODULES": "wayland;fcitx;ibus"},
        ):
            env = dict(DBUS_SESSION_BUS_ADDRESS="session", **settings)
            with (
                patch.dict(os.environ, env, clear=True),
                patch("sys.platform", "linux"),
                patch("shutil.which", return_value=None) as which,
            ):
                with host45.qt_input_setup():
                    self.assertEqual(
                        os.environ["QT_IM_MODULES"], settings.get("QT_IM_MODULES", "fcitx;ibus")
                    )
                    self.assertEqual(os.environ["IBUS_USE_PORTAL"], "1")
                    which.assert_called_once_with("ibus-daemon")
                self.assertEqual(dict(os.environ), env)

    def test_portal_respects_explicit_choice_native_or_regular_ibus(self):
        base = {"DBUS_SESSION_BUS_ADDRESS": "session", "XMODIFIERS": "@im=fcitx"}
        for overrides, installed, platform in (
            ({"QT_IM_MODULES": "fcitx"}, None, "linux"),
            ({"IBUS_USE_PORTAL": "custom"}, None, "linux"),
            ({"IBUS_ADDRESS_FILE": "my-file"}, None, "linux"),
            ({"IBUS_ADDRESS": "my-address"}, None, "linux"),
            ({"QT_IM_MODULE": "ibus"}, None, "linux"),
            ({"XDG_SESSION_TYPE": "wayland"}, None, "linux"),
            ({"DBUS_SESSION_BUS_ADDRESS": ""}, None, "linux"),
            ({}, "/usr/bin/ibus-daemon", "linux"),
            ({}, None, "win32"),
        ):
            env = dict(base, **overrides)
            with (
                patch.dict(os.environ, env, clear=True),
                patch("sys.platform", platform),
                patch("shutil.which", return_value=installed),
            ):
                with self.assertRaisesRegex(RuntimeError, "startup"):
                    with host45.qt_input_setup():
                        self.assertEqual(os.environ.get("IBUS_USE_PORTAL"), env.get("IBUS_USE_PORTAL"))
                        raise RuntimeError("startup")
                self.assertEqual(dict(os.environ), env)
