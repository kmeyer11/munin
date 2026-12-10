"""PyInstaller entry point. The package's __main__ uses relative imports, which a frozen script cannot."""

from munin_engine.cli import main

raise SystemExit(main())
