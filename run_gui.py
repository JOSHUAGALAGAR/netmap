"""
Network Mapper - Desktop Application Launcher
Enterprise Network Management Tool
"""

import sys
import os
import platform

# Ensure we can import from the same directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def check_dependencies():
    """Check for required packages."""
    missing = []
    try:
        import customtkinter
    except ImportError:
        missing.append("customtkinter")

    try:
        import PIL
    except ImportError:
        missing.append("Pillow")

    if missing:
        print("=" * 60)
        print("  Network Mapper - Missing Dependencies")
        print("=" * 60)
        print()
        print(f"  The following packages are required:")
        for pkg in missing:
            print(f"    - {pkg}")
        print()
        print("  Install them with:")
        print(f"    pip install {' '.join(missing)}")
        print()
        print("  Or install all at once:")
        print("    pip install customtkinter Pillow")
        print()
        print("=" * 60)
        return False
    return True


def main():
    """Launch the Network Mapper desktop application."""
    # Set console encoding to UTF-8 for Unicode characters
    if sys.platform == "win32":
        import io
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

    # Display startup banner
    print("=" * 50)
    print("  Network Mapper - Enterprise Edition")
    print("  Desktop Application Launcher")
    print("=" * 50)
    print(f"  Python: {sys.version.split()[0]}")
    print(f"  Platform: {platform.system()} {platform.release()}")
    print()

    if not check_dependencies():
        sys.exit(1)

    try:
        from gui_app import main as app_main
        print("  Starting application...\n")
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