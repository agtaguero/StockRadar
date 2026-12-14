"""Qt input method selection must be local to the process and respect desktop overrides."""

import os
import unittest
from unittest.mock import patch

from radar import host45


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
