#!/usr/bin/env python3
"""
Ponto de entrada principal do Smart Video Compressor.

Mantém compatibilidade direta com `python converter.py [opções]`.
A implementação modular está organizada no pacote `video_compressor/`.
"""

from __future__ import annotations

from video_compressor.cli.app import main

if __name__ == "__main__":
    raise SystemExit(main())
