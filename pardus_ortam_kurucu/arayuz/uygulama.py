"""Gtk.Application: uygulamanın giriş noktası."""

from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from ..i18n import _, cevirileri_baslat  # noqa: E402
from ..yollar import UYGULAMA_KIMLIGI  # noqa: E402
from .pencere import AnaPencere  # noqa: E402

EK_BICEM = b"""
.success { color: @success_color; }
.error { color: @error_color; }
.warning { color: @warning_color; }
"""


class OrtamKurucuUygulamasi(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=UYGULAMA_KIMLIGI,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.pencere: AnaPencere | None = None
        self._sahte_yardimci: bool | None = None
        self.add_main_option(
            "dil", 0, GLib.OptionFlags.NONE, GLib.OptionArg.STRING,
            _("arayüz dilini zorlar (tr, en)"), "KOD",
        )
        self.add_main_option(
            "sahte-yardimci", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
            _("yetkili yardımcı yerine benzetimi kullanır (geliştirme)"), None,
        )

    def do_command_line(self, komut_satiri: Gio.ApplicationCommandLine) -> int:
        secenekler = komut_satiri.get_options_dict().end().unpack()
        if secenekler.get("dil"):
            cevirileri_baslat(str(secenekler["dil"]))
        if secenekler.get("sahte-yardimci"):
            self._sahte_yardimci = True
        self.activate()
        return 0

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        bicem = Gtk.CssProvider()
        try:
            bicem.load_from_data(EK_BICEM)
            Gtk.StyleContext.add_provider_for_screen(
                Gtk.Window().get_screen(),
                bicem,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
        except GLib.Error:
            pass

        cikis = Gio.SimpleAction.new("cik", None)
        cikis.connect("activate", lambda *_a: self.quit())
        self.add_action(cikis)
        self.set_accels_for_action("app.cik", ["<Primary>q"])

    def do_activate(self) -> None:
        if self.pencere is None:
            self.pencere = AnaPencere(self, sahte_yardimci=self._sahte_yardimci)
        self.pencere.goster()
        self.pencere.pencere.present()


def main(argumanlar: list[str] | None = None) -> int:
    cevirileri_baslat()
    uygulama = OrtamKurucuUygulamasi()
    return uygulama.run(sys.argv if argumanlar is None else [sys.argv[0], *argumanlar])


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
