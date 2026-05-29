"""
Network Mapper Pro v2.0 - Desktop Application Launcher
Launches the PySide6 enterprise network management platform with CRUD-integrated topology.
"""

import sys
import os
import platform

# Ensure we can import from the parent directory
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def check_dependencies():
    """Check for required packages."""
    missing = []
    try:
        import PySide6
    except ImportError:
        missing.append("PySide6")

    try:
        import sqlalchemy
    except ImportError:
        missing.append("sqlalchemy")

    if missing:
        print("=" * 60)
        print("  Network Mapper Pro v2.0 - Missing Dependencies")
        print("=" * 60)
        print()
        print(f"  The following packages are required:")
        for pkg in missing:
            print(f"    - {pkg}")
        print()
        print("  Install them with:")
        print(f"    pip install {' '.join(missing)}")
        print()
        print("=" * 60)
        return False
    return True


def main():
    """Launch the Network Mapper Pro v2.0 PySide6 application."""
    # Set console encoding to UTF-8 for Unicode characters
    if sys.platform == "win32":
        import io
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

    # Display startup banner
    print("=" * 50)
    print("  Network Mapper Pro v2.0")
    print("  Enterprise Network Management")
    print("=" * 50)
    print(f"  Python: {sys.version.split()[0]}")
    print(f"  Platform: {platform.system()} {platform.release()}")
    print()

    if not check_dependencies():
        sys.exit(1)

    try:
        # Import and run the PySide6 main application
        from pyside6_main_app import main as app_main
        print("  Starting application with CRUD-enabled topology...\n")
        app_main()
    except KeyboardInterrupt:
        print("\n  Application closed.")
    except Exception as e:
        print(f"\n  ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()