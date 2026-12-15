"""Akıllı Rota ve Seyahat Planlama Asistanı giriş noktası."""

from __future__ import annotations

import argparse
import os
from typing import Optional

from src.cli import run_cli
from src.web_ui import run_web_ui


def build_parser() -> argparse.ArgumentParser:
    """Komut satırı argüman ayrıştırıcısını oluşturur."""
    parser = argparse.ArgumentParser(
        description="Akıllı Rota ve Seyahat Planlama Asistanı (Web Arayüzü ve Terminal CLI)"
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--web",
        action="store_true",
        help="Modern fotoğraflı yerel/bulut Web Arayüzünü başlatır.",
    )
    mode_group.add_argument(
        "--cli",
        action="store_true",
        help="Etkileşimli Terminal (CLI) modunu başlatır.",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=os.environ.get("HOST", "127.0.0.1"),
        help="Web Arayüzü dinleme adresi (varsayılan: 127.0.0.1 veya HOST env).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8000")),
        help="Web Arayüzü için port numarası (varsayılan: 8000 veya PORT env).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Web Arayüzü başlatıldığında tarayıcıyı otomatik açma.",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> None:
    """Kullanıcı seçimine veya argümanlara göre Web Arayüzü veya CLI modunu çalıştırır."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.web:
        run_web_ui(host=args.host, port=args.port, open_browser=not args.no_browser)
        return
    if args.cli:
        run_cli()
        return

    print("=" * 64)
    print("  AKILLI ROTA VE SEYAHAT PLANLAMA ASİSTANI")
    print("=" * 64)
    print("  1) Modern Fotoğraflı Web Arayüzü (Tarayıcıda Aç)")
    print("  2) Terminal (CLI) Modu")
    print("  0) Çıkış")

    try:
        while True:
            choice = input("\nBaşlatmak istediğiniz modu seçiniz [1]: ").strip() or "1"
            if choice == "1":
                run_web_ui(host=args.host, port=args.port, open_browser=not args.no_browser)
                break
            if choice == "2":
                run_cli()
                break
            if choice == "0":
                print("Görüşmek üzere!")
                break
            print("Geçersiz seçim. Lütfen 0, 1 veya 2 giriniz.")
    except (KeyboardInterrupt, EOFError):
        print("\nÇıkış yapılıyor.")


if __name__ == "__main__":
    main()
